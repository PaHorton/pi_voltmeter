import asyncio
import socket
import threading
from types import SimpleNamespace

import pytest

from voltmeter.lab_app import pfeiffer_schedule
from voltmeter.pfeiffer_plugin import PfeifferPlugin


class Client:
    def __init__(self, value=1.0):
        self.value = value
        self.nodes = []
        self.closed = False
        self.error = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.closed = True

    def get_node(self, node_id):
        self.nodes.append(node_id)
        return self

    def read_value(self):
        if self.error is not None:
            raise self.error
        return self.value


def plugin(client):
    return PfeifferPlugin("opc.tcp://localhost:4840", "ns=1;s=G1_pressure",
                          "pi", "cryocooler", "pfeiffer", "pfeiffer-pressure",
                          lambda url: client)


def test_reading_is_stored_in_torr_with_native_mbar():
    client = Client(0.001)
    instrument = plugin(client)
    instrument.open()
    reading = instrument.sample()[0]
    instrument.close()
    assert client.nodes == ["ns=1;s=G1_pressure"] and client.closed
    assert reading.system_id == "cryocooler" and reading.sensor_id == "pfeiffer-pressure"
    assert reading.native_value == 0.001 and reading.native_unit == "mbar"
    assert reading.value == pytest.approx(0.00075006168)
    assert reading.unit == "Torr" and reading.quality == "good"
    assert reading.conversion == "mbar_to_torr"


@pytest.mark.parametrize("value", [None, float("nan"), float("inf"), 1e38, -1.0, True, "1"])
def test_invalid_readings_do_not_publish_a_pressure(value):
    instrument = plugin(Client(value))
    instrument.open()
    try:
        reading = instrument.sample()[0]
        assert reading.quality == "invalid" and reading.value is None
    finally:
        instrument.close()


def test_communication_error_propagates_for_runtime_reconnect():
    client = Client()
    instrument = plugin(client)
    instrument.open()
    client.error = ConnectionError("disconnected")
    with pytest.raises(ConnectionError):
        instrument.sample()
    instrument.close()
    assert client.closed


def test_schedule_validates_configuration():
    config = SimpleNamespace(id="pfeiffer", system_id="cryocooler", interval_s=1,
                             sensors={1: "pfeiffer-pressure"},
                             options={"url": "opc.tcp://localhost:4840",
                                      "node_id": "ns=1;s=G1_pressure"})
    assert pfeiffer_schedule(config, "pi").plugin.sensor_id == "pfeiffer-pressure"
    config.options["url"] = "https://localhost:4840"
    with pytest.raises(ValueError, match="opc.tcp"):
        pfeiffer_schedule(config, "pi")


def test_real_opcua_client_reads_test_server():
    asyncua = pytest.importorskip("asyncua")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    ready = threading.Event()
    stop = threading.Event()
    failures = []
    url = f"opc.tcp://127.0.0.1:{port}"

    async def serve():
        server = asyncua.Server()
        await server.init()
        server.set_endpoint(url)
        namespace = await server.register_namespace("urn:voltmeter:test")
        node = await server.nodes.objects.add_variable(
            asyncua.ua.NodeId("G1_pressure", namespace), "pressure", 0.001)
        try:
            async with server:
                ready.set()
                while not stop.is_set():
                    await asyncio.sleep(0.05)
        finally:
            del node

    def run_server():
        try:
            asyncio.run(serve())
        except Exception as exc:
            failures.append(exc)
            ready.set()

    thread = threading.Thread(target=run_server)
    thread.start()
    try:
        assert ready.wait(10)
        assert not failures
        instrument = PfeifferPlugin(url, "ns=2;s=G1_pressure", "pi", "cryocooler",
                                    "pfeiffer", "pfeiffer-pressure")
        try:
            instrument.open()
            reading = instrument.sample()[0]
            assert reading.value == pytest.approx(0.00075006168)
            assert reading.native_unit == "mbar" and reading.unit == "Torr"
        finally:
            instrument.close()
    finally:
        stop.set()
        thread.join(10)
        assert not thread.is_alive()
    assert not failures

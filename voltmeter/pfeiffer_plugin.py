"""Read a Pfeiffer pressure node over OPC UA."""
from __future__ import annotations

import logging
import math
from datetime import datetime, timezone
from typing import Any, Callable, Optional, Sequence
from urllib.parse import urlsplit

from .measurements import Measurement

log = logging.getLogger(__name__)
_MBAR_TO_TORR = 0.75006168
_TIMEOUT_S = 3.0


def _client(url: str) -> Any:
    try:
        from asyncua.sync import Client
    except ImportError as exc:
        raise ImportError("install OPC UA support with pip install '.[opcua]'") from exc
    return Client(url, timeout=_TIMEOUT_S, sync_wrapper_timeout=_TIMEOUT_S)


class PfeifferPlugin:
    def __init__(self, url: str, node_id: str, logger_id: str, system_id: str,
                 instrument_id: str, sensor_id: str,
                 client_factory: Callable[[str], Any] = _client):
        if not isinstance(url, str) or not url.strip():
            raise ValueError("Pfeiffer url must be a non-empty OPC UA endpoint")
        try:
            endpoint = urlsplit(url)
            valid_endpoint = endpoint.scheme == "opc.tcp" and endpoint.hostname and endpoint.port
        except ValueError as exc:
            raise ValueError("invalid Pfeiffer OPC UA endpoint") from exc
        if not valid_endpoint or endpoint.username or endpoint.password:
            raise ValueError("Pfeiffer url must be an opc.tcp endpoint with host and port")
        if not isinstance(node_id, str) or not node_id.strip():
            raise ValueError("Pfeiffer node_id must be a non-empty string")
        self.url, self.node_id = url, node_id
        self.logger_id, self.system_id = logger_id, system_id
        self.instrument_id, self.sensor_id = instrument_id, sensor_id
        self._factory = client_factory
        self._connection: Any = None
        self._node: Any = None

    def open(self) -> None:
        if self._connection is not None:
            raise RuntimeError("Pfeiffer plugin is already open")
        connection = self._factory(self.url)
        connection.__enter__()
        self._connection = connection
        self._node = connection.get_node(self.node_id)

    def sample(self) -> Sequence[Measurement]:
        if self._node is None:
            raise RuntimeError("Pfeiffer plugin is not open")
        raw = self._node.read_value()
        native: Optional[float] = None
        if isinstance(raw, (int, float)) and not isinstance(raw, bool) and math.isfinite(raw):
            native = float(raw)
        valid = native is not None and 0 <= native <= 1e30
        if not valid:
            log.warning("Pfeiffer %s pressure reading is invalid: %r", self.instrument_id, raw)
        return [Measurement(
            time=datetime.now(timezone.utc), logger_id=self.logger_id,
            system_id=self.system_id, instrument_id=self.instrument_id,
            sensor_id=self.sensor_id, native_value=native, native_unit="mbar",
            value=native * _MBAR_TO_TORR if valid and native is not None else None,
            unit="Torr", quality="good" if valid else "invalid",
            conversion="mbar_to_torr")]

    def close(self) -> None:
        connection, self._connection, self._node = self._connection, None, None
        if connection is not None:
            connection.__exit__(None, None, None)

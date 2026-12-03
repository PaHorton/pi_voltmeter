import asyncio
import json
from datetime import datetime, timezone
from asyncua import Client, ua

# ==============================================================================
# CONFIGURATION
# ==============================================================================
OPC_SERVER_URL = "opc.tcp://192.168.1.100:4840"
POLL_INTERVAL_SECONDS = 1.0  # Polling frequency

# Define your desired variables and their Node IDs here:
NODES_TO_LOG = {
    # Vacuum Gauge (G1)
    "pressure_mbar": "ns=1;s=G1_pressure"
}
# ==============================================================================
def mbar_to_torr(mbar):
    if mbar is None:
        return None
    return mbar * 0.75006168

def clean_value(key: str, value):
    """Sanitizes raw values (e.g., converts gauge overflow ~1e38 to None/null)."""
    if isinstance(value, float) and value > 1e30:
        return None  # Out-of-range / Cold cathode off
    return value


async def read_telemetry_loop(nodes_config: dict, url: str, poll_interval: float):
    while True:
        try:
            print(f"Connecting to OPC UA Server at {url}...")
            async with Client(url=url) as client:
                print("Connected! Starting telemetry loop...\n")

                # Resolve all node objects once
                node_objects = {
                    key: client.get_node(node_id) 
                    for key, node_id in nodes_config.items()
                }

                while True:
                    start_time = asyncio.get_event_loop().time()
                    
                    # Fetch all values concurrently in one event cycle
                    tasks = [node.read_value() for node in node_objects.values()]
                    raw_results = await asyncio.gather(*tasks, return_exceptions=True)

                    # Build telemetry record
                    telemetry = {
                        "timestamp": datetime.now(timezone.utc).isoformat()
                    }

                    for (key, _), result in zip(node_objects.items(), raw_results):
                        if isinstance(result, Exception):
                            telemetry[key] = None
                        else:
                            telemetry[key] = clean_value(key, result)

                    # --- OUTPUT ---
                    # 1. Print as formatted JSON string (easy to pipe to files/tools)
                    print(json.dumps(telemetry))

                    # 2. OPTIONAL: Insert into your database here:
                    # db.insert("vacuum_telemetry", telemetry)

                    # Maintain a consistent polling interval
                    elapsed = asyncio.get_event_loop().time() - start_time
                    await asyncio.sleep(max(0.0, poll_interval - elapsed))

        except (asyncio.CancelledError, KeyboardInterrupt):
            print("\nShutting down logger gracefully...")
            break
        except Exception as e:
            print(f"Connection lost or error occurred: {e}")
            print("Retrying in 5 seconds...\n")
            await asyncio.sleep(5)


if __name__ == "__main__":
    asyncio.run(read_telemetry_loop(NODES_TO_LOG, OPC_SERVER_URL, POLL_INTERVAL_SECONDS))

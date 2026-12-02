from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from exo.api.health import build_health_nodes
from exo.shared.types.common import NodeId
from exo.shared.types.profiling import MemoryUsage, NodeIdentity
from exo.shared.topology import Topology
from exo.shared.types.memory import Memory


def test_health_nodes_reports_online_and_offline() -> None:
    now = datetime(2026, 12, 2, 18, 0, tzinfo=timezone.utc)
    studio = NodeId("studio-id")
    air = NodeId("air-id")
    topology = Topology()
    topology.add_node(studio)
    state = SimpleNamespace(
        last_seen={
            studio: now - timedelta(seconds=5),
            air: now - timedelta(seconds=120),
        },
        topology=topology,
        node_identities={
            studio: NodeIdentity(friendly_name="Mac-1"),
            air: NodeIdentity(friendly_name="Shawns-Air"),
        },
        node_memory={
            studio: MemoryUsage(
                ram_total=Memory.from_bytes(32 * 1024**3),
                ram_available=Memory.from_bytes(8 * 1024**3),
                swap_total=Memory.from_bytes(0),
                swap_available=Memory.from_bytes(0),
            )
        },
        node_network={},
    )
    payload = build_health_nodes(state, self_node_id=studio, now=now)
    by_id = {node["id"]: node for node in payload["nodes"]}
    assert payload["online_count"] == 1
    assert payload["offline_count"] == 1
    assert by_id[str(studio)]["host"] == "Mac-1"
    assert by_id[str(studio)]["status"] == "online"
    assert by_id[str(studio)]["memory"]["ram_total_gb"] == 32.0
    assert by_id[str(air)]["status"] == "offline"
    assert payload["self"]["id"] == str(studio)

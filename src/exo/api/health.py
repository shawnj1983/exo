"""Build the GET /health/nodes payload from cluster state."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol

from exo.shared.fleet_config import FleetConfig, load_fleet_config, priority_for_node
from exo.shared.types.common import NodeId
from exo.shared.types.profiling import MemoryUsage, NodeIdentity, NodeNetworkInfo
from exo.shared.topology import Topology

# Matches the master's inactivity timeout in exo.master.main.Master._plan.
ONLINE_WINDOW = timedelta(seconds=30)


class HealthState(Protocol):
    last_seen: Mapping[NodeId, datetime]
    topology: Topology
    node_identities: Mapping[NodeId, NodeIdentity]
    node_memory: Mapping[NodeId, MemoryUsage]
    node_network: Mapping[NodeId, NodeNetworkInfo]



def _utc_now() -> datetime:
    return datetime.now(tz=timezone.utc)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _memory_payload(state: HealthState, node_id: NodeId) -> dict[str, Any] | None:
    usage = state.node_memory.get(node_id)
    if usage is None:
        return None
    return {
        "ram_total_bytes": usage.ram_total.in_bytes,
        "ram_available_bytes": usage.ram_available.in_bytes,
        "ram_total_gb": round(usage.ram_total.in_bytes / (1024**3), 2),
        "ram_available_gb": round(usage.ram_available.in_bytes / (1024**3), 2),
    }


def _addresses(state: HealthState, node_id: NodeId) -> list[str]:
    network = state.node_network.get(node_id)
    if network is None:
        return []
    return [iface.ip_address for iface in network.interfaces if iface.ip_address]


def _host(state: HealthState, node_id: NodeId) -> str:
    identity = state.node_identities.get(node_id)
    if identity is not None and identity.friendly_name and identity.friendly_name != "Unknown":
        return identity.friendly_name
    addresses = _addresses(state, node_id)
    if addresses:
        return addresses[0]
    return str(node_id)


def _status(last_seen: datetime | None, now: datetime, in_topology: bool) -> str:
    if last_seen is None:
        return "online" if in_topology else "offline"
    if now - _as_utc(last_seen) <= ONLINE_WINDOW and in_topology:
        return "online"
    if now - _as_utc(last_seen) <= ONLINE_WINDOW:
        return "online"
    return "offline"


def build_health_nodes(
    state: HealthState,
    self_node_id: NodeId | None = None,
    config: FleetConfig | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return a JSON-serializable health document for every known node."""
    fleet = config if config is not None else load_fleet_config()
    moment = now if now is not None else _utc_now()
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)

    topology_ids = set(state.topology.list_nodes())
    known_ids: set[NodeId] = set(topology_ids)
    known_ids.update(state.last_seen.keys())
    known_ids.update(state.node_identities.keys())
    known_ids.update(state.node_memory.keys())
    known_ids.update(state.node_network.keys())

    nodes: list[dict[str, Any]] = []
    for node_id in sorted(known_ids, key=str):
        last_seen = state.last_seen.get(node_id)
        identity = state.node_identities.get(node_id)
        nodes.append(
            {
                "id": str(node_id),
                "host": _host(state, node_id),
                "friendly_name": identity.friendly_name if identity is not None else None,
                "last_seen": _as_utc(last_seen).isoformat() if last_seen is not None else None,
                "memory": _memory_payload(state, node_id),
                "addresses": _addresses(state, node_id),
                "in_topology": node_id in topology_ids,
                "priority": priority_for_node(
                    node_id,
                    fleet,
                    identities=state.node_identities,
                    networks=state.node_network,
                ),
                "status": _status(last_seen, moment, node_id in topology_ids),
            }
        )

    self_payload: dict[str, Any] | None = None
    if self_node_id is not None:
        self_payload = next(
            (node for node in nodes if node["id"] == str(self_node_id)),
            {"id": str(self_node_id), "host": str(self_node_id), "status": "online"},
        )

    online = sum(1 for node in nodes if node["status"] == "online")
    return {
        "self": self_payload,
        "node_count": len(nodes),
        "online_count": online,
        "offline_count": len(nodes) - online,
        "fleet_config": str(fleet.source_path) if fleet.source_path is not None else None,
        "nodes": nodes,
    }

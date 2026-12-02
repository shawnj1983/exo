"""Fleet priority and discovery settings for Shawn's custom EXO fork.

This module is intentionally dependency-light (stdlib + existing types) so it
can be tested without compiling the Rust networking crate.
"""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from exo.shared.constants import EXO_CONFIG_HOME
from exo.shared.types.common import NodeId
from exo.shared.types.profiling import NodeIdentity, NodeNetworkInfo
from exo.shared.types.topology import Cycle

DEFAULT_PRIORITY = 50
DEFAULT_NAMESPACE = "shawn-custom"
DEFAULT_RECONNECT_INITIAL = 2.0
DEFAULT_RECONNECT_MAX = 60.0

_REPO_FLEET_TOML = Path(__file__).resolve().parents[3] / "fleet.toml"


@dataclass(frozen=True)
class FleetNode:
    id: str
    label: str
    match: tuple[str, ...]
    priority: int
    role: str = ""
    wifi: bool = False


@dataclass(frozen=True)
class FleetConfig:
    libp2p_namespace: str = DEFAULT_NAMESPACE
    bootstrap_peers: tuple[str, ...] = ()
    reconnect_initial_seconds: float = DEFAULT_RECONNECT_INITIAL
    reconnect_max_seconds: float = DEFAULT_RECONNECT_MAX
    nodes: tuple[FleetNode, ...] = field(default_factory=tuple)
    source_path: Path | None = None

    def node_by_id(self, node_id: str) -> FleetNode | None:
        for node in self.nodes:
            if node.id == node_id:
                return node
        return None


def fleet_config_candidates() -> list[Path]:
    """Search order: EXO_FLEET_CONFIG, $EXO_HOME/fleet.toml, repo fleet.toml."""
    paths: list[Path] = []
    env_path = os.environ.get("EXO_FLEET_CONFIG")
    if env_path:
        paths.append(Path(env_path).expanduser())
    paths.append(EXO_CONFIG_HOME / "fleet.toml")
    paths.append(_REPO_FLEET_TOML)
    seen: set[Path] = set()
    unique: list[Path] = []
    for path in paths:
        try:
            resolved = path.resolve()
        except OSError:
            resolved = path
        if resolved in seen:
            continue
        seen.add(resolved)
        unique.append(path)
    return unique


def find_fleet_config_path() -> Path | None:
    for path in fleet_config_candidates():
        if path.is_file():
            return path
    return None


def _as_str_tuple(value: object) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,) if value else ()
    if isinstance(value, list):
        return tuple(str(item) for item in value if str(item))
    return ()


def _parse_nodes(raw_nodes: object) -> tuple[FleetNode, ...]:
    if not isinstance(raw_nodes, list):
        return ()
    nodes: list[FleetNode] = []
    for raw in raw_nodes:
        if not isinstance(raw, dict):
            continue
        node_id = str(raw.get("id") or "")
        if not node_id:
            continue
        match = _as_str_tuple(raw.get("match"))
        try:
            priority = int(raw.get("priority", DEFAULT_PRIORITY))
        except (TypeError, ValueError):
            priority = DEFAULT_PRIORITY
        nodes.append(
            FleetNode(
                id=node_id,
                label=str(raw.get("label") or node_id),
                match=match,
                priority=priority,
                role=str(raw.get("role") or ""),
                wifi=bool(raw.get("wifi", False)),
            )
        )
    return tuple(nodes)


def load_fleet_config(path: Path | None = None) -> FleetConfig:
    chosen = path if path is not None else find_fleet_config_path()
    if chosen is None or not chosen.is_file():
        return FleetConfig()
    with chosen.open("rb") as handle:
        data = tomllib.load(handle)
    try:
        initial = float(data.get("reconnect_initial_seconds", DEFAULT_RECONNECT_INITIAL))
    except (TypeError, ValueError):
        initial = DEFAULT_RECONNECT_INITIAL
    try:
        maximum = float(data.get("reconnect_max_seconds", DEFAULT_RECONNECT_MAX))
    except (TypeError, ValueError):
        maximum = DEFAULT_RECONNECT_MAX
    namespace = str(data.get("libp2p_namespace") or DEFAULT_NAMESPACE)
    return FleetConfig(
        libp2p_namespace=namespace,
        bootstrap_peers=tuple(
            normalize_peer_addr(peer)
            for peer in _as_str_tuple(data.get("bootstrap_peers"))
        ),
        reconnect_initial_seconds=max(0.5, initial),
        reconnect_max_seconds=max(max(0.5, initial), maximum),
        nodes=_parse_nodes(data.get("nodes")),
        source_path=chosen,
    )


def normalize_peer_addr(addr: str) -> str:
    """Accept a libp2p multiaddr or host:port, including Tailscale IPv4 addresses."""
    text = addr.strip()
    if not text:
        return text
    if text.startswith("/"):
        return text
    if ":" in text and not text.startswith("["):
        host, port = text.rsplit(":", 1)
        if host and port.isdigit():
            if ":" in host and not host.startswith("/"):
                # IPv6 host:port without brackets is ambiguous; leave unchanged
                return text
            return f"/ip4/{host}/tcp/{port}"
    return text


def merge_bootstrap_peers(*groups: Sequence[str]) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for group in groups:
        for raw in group:
            peer = normalize_peer_addr(raw)
            if not peer or peer in seen:
                continue
            seen.add(peer)
            merged.append(peer)
    return merged


def apply_libp2p_namespace(namespace: str | None) -> str | None:
    """Set EXO_LIBP2P_NAMESPACE if the process has not already set it.

    Must run before the Rust swarm is created. The Rust side reads this env
    var to derive the pnet pre-shared key (see rust/networking/src/swarm.rs).
    """
    existing = os.environ.get("EXO_LIBP2P_NAMESPACE")
    if existing:
        return existing
    if not namespace:
        return None
    os.environ["EXO_LIBP2P_NAMESPACE"] = namespace
    return namespace


def _identity_tokens(
    node_id: NodeId,
    identities: Mapping[NodeId, NodeIdentity] | None,
    networks: Mapping[NodeId, NodeNetworkInfo] | None,
) -> tuple[str, ...]:
    tokens: list[str] = [str(node_id)]
    if identities is not None and node_id in identities:
        identity = identities[node_id]
        tokens.extend([identity.friendly_name, identity.model_id, identity.chip_id])
    if networks is not None and node_id in networks:
        for iface in networks[node_id].interfaces:
            tokens.extend([iface.ip_address, iface.name])
    return tuple(token for token in tokens if token)


def _matches(entry: FleetNode, tokens: Sequence[str]) -> bool:
    lowered = [token.lower() for token in tokens]
    for raw in entry.match:
        needle = raw.lower()
        if any(token == needle for token in lowered):
            return True
    return False


def priority_for_node(
    node_id: NodeId,
    config: FleetConfig,
    identities: Mapping[NodeId, NodeIdentity] | None = None,
    networks: Mapping[NodeId, NodeNetworkInfo] | None = None,
) -> int:
    tokens = _identity_tokens(node_id, identities, networks)
    matched: list[int] = [
        entry.priority for entry in config.nodes if _matches(entry, tokens)
    ]
    return min(matched) if matched else DEFAULT_PRIORITY


def cycle_priority_key(
    cycle: Cycle,
    config: FleetConfig,
    identities: Mapping[NodeId, NodeIdentity] | None = None,
    networks: Mapping[NodeId, NodeNetworkInfo] | None = None,
) -> tuple[int, int]:
    """Sort key used with max(): higher is better.

    Prefers cycles that include the best (lowest-numbered) fleet node, and
    among those, prefers cycles that avoid low-priority Wi-Fi nodes.
    """
    if not cycle.node_ids:
        return (0, 0)
    priorities = [
        priority_for_node(node_id, config, identities, networks)
        for node_id in cycle.node_ids
    ]
    best = min(priorities)
    worst = max(priorities)
    return (-best, -worst)


def rotate_cycle_for_priority(
    cycle: Cycle,
    config: FleetConfig,
    identities: Mapping[NodeId, NodeIdentity] | None = None,
    networks: Mapping[NodeId, NodeNetworkInfo] | None = None,
) -> Cycle:
    """Rotate a ring so the highest-priority node is first, preserving order."""
    if not cycle.node_ids:
        return cycle
    best_index = min(
        range(len(cycle.node_ids)),
        key=lambda index: priority_for_node(
            cycle.node_ids[index], config, identities, networks
        ),
    )
    if best_index == 0:
        return cycle
    rotated = cycle.node_ids[best_index:] + cycle.node_ids[:best_index]
    return Cycle(node_ids=rotated)

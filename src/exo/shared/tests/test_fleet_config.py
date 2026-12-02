from pathlib import Path

from exo.shared.fleet_config import (
    apply_libp2p_namespace,
    cycle_priority_key,
    load_fleet_config,
    merge_bootstrap_peers,
    normalize_peer_addr,
    priority_for_node,
    rotate_cycle_for_priority,
)
from exo.shared.types.common import NodeId
from exo.shared.types.profiling import NetworkInterfaceInfo, NodeIdentity, NodeNetworkInfo
from exo.shared.types.topology import Cycle


def test_load_repo_fleet_toml() -> None:
    config = load_fleet_config()
    assert config.libp2p_namespace == "shawn-custom"
    assert len(config.nodes) == 6
    studio = config.node_by_id("studio")
    air = config.node_by_id("air")
    assert studio is not None and studio.priority == 1
    assert air is not None and air.priority == 100 and air.wifi is True


def test_normalize_and_merge_peers() -> None:
    assert normalize_peer_addr("100.111.43.7:53913") == "/ip4/100.111.43.7/tcp/53913"
    assert (
        normalize_peer_addr("/ip4/100.111.43.7/tcp/53913/p2p/12D3KooWabc")
        == "/ip4/100.111.43.7/tcp/53913/p2p/12D3KooWabc"
    )
    merged = merge_bootstrap_peers(
        ["100.111.43.7:53913"],
        ["/ip4/100.111.43.7/tcp/53913", "/ip4/100.64.0.2/tcp/53913"],
    )
    assert merged == [
        "/ip4/100.111.43.7/tcp/53913",
        "/ip4/100.64.0.2/tcp/53913",
    ]


def test_priority_prefers_studio_and_rotates_air_last() -> None:
    config = load_fleet_config()
    studio = NodeId("studio-id")
    mini = NodeId("mini-id")
    air = NodeId("air-id")
    identities = {
        studio: NodeIdentity(friendly_name="Mac-1"),
        mini: NodeIdentity(friendly_name="Mac-2"),
        air: NodeIdentity(friendly_name="Shawns-Air"),
    }
    networks = {
        studio: NodeNetworkInfo(
            interfaces=[
                NetworkInterfaceInfo(
                    name="tailscale0",
                    ip_address="100.111.43.7",
                    interface_type="ethernet",
                )
            ]
        )
    }
    assert priority_for_node(studio, config, identities, networks) == 1
    assert priority_for_node(mini, config, identities, networks) == 10
    assert priority_for_node(air, config, identities, networks) == 100

    with_studio = Cycle(node_ids=[mini, studio])
    with_air = Cycle(node_ids=[mini, air])
    assert cycle_priority_key(with_studio, config, identities, networks) > cycle_priority_key(
        with_air, config, identities, networks
    )

    rotated = rotate_cycle_for_priority(
        Cycle(node_ids=[air, mini, studio]), config, identities, networks
    )
    # Rotation preserves ring order: [air, mini, studio] -> [studio, air, mini]
    assert rotated.node_ids == [studio, air, mini]


def test_apply_namespace_does_not_override(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("EXO_LIBP2P_NAMESPACE", raising=False)
    assert apply_libp2p_namespace("shawn-custom") == "shawn-custom"
    assert apply_libp2p_namespace("other") == "shawn-custom"
    monkeypatch.setenv("EXO_LIBP2P_NAMESPACE", "already-set")
    assert apply_libp2p_namespace("shawn-custom") == "already-set"

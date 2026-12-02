#!/usr/bin/env python3
"""Start a side-by-side test API for the custom fork.

This process does not start libp2p, does not load models, and does not read
or write ~/.exo. It binds only to 127.0.0.1 on the given port (default 52425)
and serves GET /health/nodes and GET /v1/models.

The full `exo` binary is not used here because the Studio does not have rustc,
and a full uv sync would compile mlx plus the Rust crate on a 32 GB machine
that is already running production EXO and OpenMono.
"""

from __future__ import annotations

import argparse
import os
import signal
import sys
from datetime import datetime, timezone
from types import SimpleNamespace
from pathlib import Path

# Make the repo's src/ importable without installing the package.
REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

os.environ.setdefault("EXO_HOME", "Documents/exo-fork/.exo-test")
os.environ.setdefault("EXO_LIBP2P_NAMESPACE", "shawn-custom-test")
os.environ.setdefault("EXO_OFFLINE", "true")
os.environ.setdefault("EXO_FLEET_CONFIG", str(REPO / "fleet.toml"))
os.environ.setdefault("EXO_DASHBOARD_DIR", "Documents/exo-fork")
os.environ.setdefault("EXO_RESOURCES_DIR", "Documents/exo-fork")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api-port", type=int, default=52425)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()

    from fastapi import FastAPI
    from exo.api.health import build_health_nodes
    from exo.shared.types.common import NodeId
    from exo.shared.types.memory import Memory
    from exo.shared.types.profiling import (
        MemoryUsage,
        NetworkInterfaceInfo,
        NodeIdentity,
        NodeNetworkInfo,
    )
    from exo.shared.topology import Topology

    self_id = NodeId("test-studio")
    now = datetime.now(tz=timezone.utc)
    topology = Topology()
    topology.add_node(self_id)
    state = SimpleNamespace(
        last_seen={self_id: now},
        topology=topology,
        node_identities={self_id: NodeIdentity(friendly_name="Mac-1")},
        node_memory={
            self_id: MemoryUsage(
                ram_total=Memory.from_bytes(32 * 1024**3),
                ram_available=Memory.from_bytes(8 * 1024**3),
                swap_total=Memory.from_bytes(0),
                swap_available=Memory.from_bytes(0),
            )
        },
        node_network={
            self_id: NodeNetworkInfo(
                interfaces=[
                    NetworkInterfaceInfo(
                        name="tailscale0",
                        ip_address="100.111.43.7",
                        interface_type="ethernet",
                    )
                ]
            )
        },
    )

    app = FastAPI(title="EXO custom fork isolated test API")

    @app.get("/health/nodes")
    def health_nodes():
        return build_health_nodes(state, self_node_id=self_id)

    @app.get("/v1/models")
    def models():
        return {"object": "list", "data": []}

    @app.get("/models")
    def models_alias():
        return {"object": "list", "data": []}

    import uvicorn

    print(
        f"isolated test API listening on http://{args.host}:{args.api_port} "
        f"(namespace={os.environ.get('EXO_LIBP2P_NAMESPACE')} EXO_HOME={os.environ.get('EXO_HOME')})",
        flush=True,
    )

    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host=args.host,
            port=args.api_port,
            log_level="info",
        )
    )

    def _stop(signum, _frame):
        print(f"received signal {signum}, stopping isolated test API", flush=True)
        server.should_exit = True

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    server.run()


if __name__ == "__main__":
    main()

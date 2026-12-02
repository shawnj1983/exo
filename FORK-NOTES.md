# EXO fork notes (Shawn's custom mesh)

Written 2 December 2026, America/Toronto (ET).

## Fork and local copy

- Upstream: https://github.com/exo-explore/exo
- Fork reused (not newly created): https://github.com/shawnj1983/exo
  - This fork already existed on shawnj1983 (created 29 July 2026).
  - johnstonshawn991-art had no exo fork, so no second fork was made.
  - At the time of clone, `shawnj1983/exo` `main` was identical to `exo-explore/exo` `main` (commit `a60b956`, 6 November 2026).
- Local path on the Mac Studio: `/Users/shawnjohnston/Documents/exo-fork`
- Working branch: `shawn/custom` (do not work on `main`)
- Remotes:
  - `origin` = https://github.com/shawnj1983/exo.git
  - `upstream` = https://github.com/exo-explore/exo.git

Other existing checkouts were left untouched:

- `~/exo` (origin: exo-explore/exo, last at `b5375f8` from 22 June 2026)
- `~/Documents/GitHub/exo` (origin: already shawnj1983/exo, also at `b5375f8`)

## What production is actually running

Production is **not** started from these source trees. It is the packaged app:

- App: `/Applications/EXO.app` (alias `exo` points here)
- Version: 1.0.71 (tag `v1.0.71`)
- Build commit: `fd707de30b42db4211d15da96b9052e1dc280ed1` (23 April 2026, "Add more model cards (#1970)")
- Process: `/Applications/EXO.app/Contents/Resources/exo/exo --api-port 52415`
- Ports in use: API `52415`, libp2p `53903`
- Home directory: `~/.exo` (config.toml is empty; `bootstrap.peer` exists)

The fork branch `shawn/custom` is pinned to that same tag/commit `v1.0.71` / `fd707de`. Upstream `main` is 217 commits ahead of this pin (latest looked at: `a60b956`).

**OpenMono is a different service.** `http://100.111.43.7:7474/v1` is llama-server on the Studio (`Qwen3.8-27B-Q4_K_M.gguf`), not EXO. Do not stop, restart, or reconfigure it when working on this fork.

## How to sync with upstream

```bash
cd /Users/shawnjohnston/Documents/exo-fork
git fetch upstream --tags
# Preview only; do not merge onto main. Integrate onto shawn/custom when ready:
git log --oneline HEAD..upstream/main | head
# If you later choose to rebase or merge, do it on shawn/custom, never on main,
# and never force-push or push to upstream.
```

To keep matching production EXO.app instead of latest main, stay on `v1.0.71`.

## How to run the fork beside production (do not join the live mesh)

There is **no** `--disable-discovery` flag in v1.0.71. `--offline` only skips internet model downloads; it does **not** turn off mDNS or libp2p.

Use all of the following together:

1. A private data dir, so the fork never reads or writes `~/.exo`:

   `EXO_HOME=Documents/exo-fork/.exo-test`

   On macOS, `EXO_HOME` is resolved as `Path.home() / EXO_HOME` unless the value is an absolute path. The relative value above lands at `~/Documents/exo-fork/.exo-test`.

2. A different libp2p private-network key, so pnet handshakes with production fail:

   `EXO_LIBP2P_NAMESPACE=shawn-custom-test`

   This is a real env var in `rust/networking/src/swarm.rs`. The fork's `fleet.toml` also sets `libp2p_namespace = "shawn-custom"` and applies it only if the env var is unset.

3. Different ports (production uses API 52415 and libp2p 53903):

   `--api-port 52425 --libp2p-port 53913`

4. Do not pass production bootstrap peers, and do not list production ports in `fleet.toml`.

5. Optional, to avoid downloads: `--offline --no-downloads`

6. Do not load a large model while production EXO and OpenMono are running. The Studio has 32 GB RAM and was already swapping when this was written.

Example (only after rustc is installed and a venv is created; see "Full exo binary" below):

```bash
cd /Users/shawnjohnston/Documents/exo-fork
uv venv .venv --python /Users/shawnjohnston/.local/bin/python3.13
source .venv/bin/activate
# uv sync is heavy (mlx + Rust bindings). Do not run it on this 32 GB Studio
# while production EXO and OpenMono are up, unless Shawn approves the risk.
EXO_HOME=Documents/exo-fork/.exo-test \
EXO_LIBP2P_NAMESPACE=shawn-custom-test \
EXO_OFFLINE=true \
EXO_FLEET_CONFIG=/Users/shawnjohnston/Documents/exo-fork/fleet.toml \
  exo --api-port 52425 --libp2p-port 53913 --offline --no-downloads
```

Until rustc is installed, use the isolated test API, which binds only to 127.0.0.1, starts no libp2p, and does not touch `~/.exo`:

```bash
cd /Users/shawnjohnston/Documents/exo-fork
.venv-test/bin/python scripts/run_isolated_test_api.py --api-port 52425
curl -s http://127.0.0.1:52425/health/nodes
curl -s http://127.0.0.1:52425/v1/models
# stop with Ctrl+C or SIGTERM
```

## How to roll back

- Stop only the test process (the isolated API, or the fork `exo` if it was started). Leave `/Applications/EXO.app`, llama-server on 7474, and Hermes alone.
- The production app is unchanged. Rolling back the fork is:

```bash
cd /Users/shawnjohnston/Documents/exo-fork
git checkout shawn/custom
git reset --hard v1.0.71   # only if you intend to drop local custom commits
```

Do not `git push --force`. To drop the test data dir: remove `~/Documents/exo-fork/.exo-test` only, never `~/.exo`.

## Customizations on `shawn/custom`

1. Routing and partition priority (`src/exo/shared/fleet_config.py`, hook in `src/exo/master/placement.py`). Studio (priority 1) is preferred, wired Minis next, Air last. Selected rings are rotated so the best-priority node is first.
2. Mixed wired/Wi-Fi discovery: static peer list in `fleet.toml` plus `--bootstrap-peers` / `EXO_BOOTSTRAP_PEERS`. `host:port` and Tailscale IPv4 addresses are accepted. Namespace isolation via `EXO_LIBP2P_NAMESPACE`.
3. Auto-reconnect supervisor (`src/exo/routing/reconnect.py`): detects sleep/wake (wall clock vs monotonic) and interface changes, then logs a re-announce with exponential backoff. The Rust layer already redials bootstrap and mDNS peers every 5 seconds. mDNS query interval in this tag is 1500 seconds, so a static peer list is the reliable path for the Air.
4. `GET /health/nodes` reports each node's id, host, last_seen, memory, addresses, priority, and online/offline (online if last seen within 30 seconds, matching the master's timeout).

## Key files in this tag (v1.0.71)

| Path | Purpose |
| --- | --- |
| `rust/networking/src/discovery.rs` | mDNS peer discovery and the 5-second bootstrap/mDNS redial loop |
| `rust/networking/src/swarm.rs` | libp2p swarm, pnet key, `EXO_LIBP2P_NAMESPACE` |
| `rust/exo_pyo3_bindings/src/networking.rs` | Python bindings for the swarm |
| `src/exo/routing/router.py` | Python router that wraps the networking handle |
| `src/exo/routing/reconnect.py` | Sleep/wake and network-change supervisor (custom) |
| `src/exo/shared/topology.py` | Cluster graph of nodes and connections |
| `src/exo/shared/types/topology.py` | Cycle and connection types used by placement |
| `src/exo/master/placement.py` | Chooses which nodes get a model instance |
| `src/exo/master/placement_utils.py` | Pipeline/tensor shard and layer partitioning |
| `src/exo/shared/fleet_config.py` | Fleet priority, peer list, namespace helpers (custom) |
| `src/exo/download/shard_downloader.py` | Shard downloader interface |
| `src/exo/download/impl_shard_downloader.py` | Hugging Face / local shard download implementation |
| `src/exo/worker/engines/mlx/` | MLX inference engine |
| `src/exo/api/main.py` | HTTP API, including OpenAI-compatible routes |
| `src/exo/api/adapters/chat_completions.py` | `/v1/chat/completions` adapter |
| `src/exo/api/health.py` | `GET /health/nodes` payload builder (custom) |
| `src/exo/main.py` | CLI flags and node startup |
| `fleet.toml` | Priority table and custom-mesh discovery settings |

## CLI flags verified in this source (v1.0.71)

`-q/--quiet`, `-v/--verbose`, `-m/--force-master`, `--no-api`, `--api-port` (default 52415), `--no-worker`, `--no-downloads`, `--offline`, `--no-batch`, `--bootstrap-peers` (env: `EXO_BOOTSTRAP_PEERS`), `--libp2p-port` (0 = OS-assigned), `--fast-synch` / `--no-fast-synch`.

## Full exo binary (blocked until Shawn approves)

The Studio has Python 3.13 and uv, but **no rustc/cargo/rustup**. The packaged app does not need rustc; the source tree does, because of `exo-pyo3-bindings`. Installing rustc (for example via rustup into `~/.cargo`) is a new toolchain install, and a full `uv sync` would also pull/compile mlx. That was not done: it needs Shawn's yes, and it would add CPU and memory pressure on a 32 GB machine that was already swapping with production EXO and OpenMono running.

## First recommended customization after this branch

Fill in Tailscale addresses for the five non-Studio machines in `fleet.toml` `bootstrap_peers` (custom libp2p port only, never 53903), then install rustc in a user-space rustup and do a carefully timed `uv sync` when production load is low, so the real `exo` binary can be run on 52425/53913.

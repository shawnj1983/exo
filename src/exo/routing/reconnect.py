"""Watch for sleep/wake and network changes, then re-announce the node.

The libp2p discovery layer already redials bootstrap and mDNS peers every 5
seconds (rust/networking/src/discovery.rs). This supervisor exists so a node
that slept (the MacBook Air) logs the wake, backs off, and keeps trying after
its addresses change, without requiring a manual restart.
"""

from __future__ import annotations

import socket
import time
from collections.abc import Callable, Sequence

import anyio
import psutil
from loguru import logger

from exo.shared.fleet_config import FleetConfig, load_fleet_config

SLEEP_GAP_SECONDS = 5.0


def _interface_snapshot() -> frozenset[tuple[str, str]]:
    snapshot: set[tuple[str, str]] = set()
    try:
        details = psutil.net_if_addrs()
    except Exception as exc:  # pragma: no cover - defensive
        logger.debug(f"reconnect: failed to read interfaces: {exc}")
        return frozenset()
    for name, addrs in details.items():
        for addr in addrs:
            if addr.family in (socket.AF_INET, socket.AF_INET6) and addr.address:
                snapshot.add((name, addr.address))
    return frozenset(snapshot)


def slept_since(last_wall: float, last_mono: float, minimum: float = SLEEP_GAP_SECONDS) -> bool:
    """Return True if wall time jumped ahead of monotonic time, i.e. the machine slept."""
    wall_delta = time.time() - last_wall
    mono_delta = time.monotonic() - last_mono
    return (wall_delta - mono_delta) >= minimum


class ReconnectSupervisor:
    def __init__(
        self,
        config: FleetConfig | None = None,
        bootstrap_peers: Sequence[str] = (),
        on_reconnect: Callable[[str], None] | None = None,
    ) -> None:
        self.config = config if config is not None else load_fleet_config()
        self.bootstrap_peers = list(bootstrap_peers)
        self.on_reconnect = on_reconnect
        self._delay = self.config.reconnect_initial_seconds
        self._running = True

    def stop(self) -> None:
        self._running = False

    def _emit(self, reason: str) -> None:
        logger.info(
            "EXO reconnect: {reason}. bootstrap_peers={peers} next_delay={delay:.1f}s",
            reason=reason,
            peers=self.bootstrap_peers or list(self.config.bootstrap_peers),
            delay=self._delay,
        )
        if self.on_reconnect is not None:
            self.on_reconnect(reason)
        self._delay = min(self._delay * 2, self.config.reconnect_max_seconds)

    def _reset_delay(self) -> None:
        self._delay = self.config.reconnect_initial_seconds

    async def run(self) -> None:
        last_wall = time.time()
        last_mono = time.monotonic()
        last_ifaces = _interface_snapshot()
        logger.info(
            "Reconnect supervisor started (initial={initial}s max={maximum}s)",
            initial=self.config.reconnect_initial_seconds,
            maximum=self.config.reconnect_max_seconds,
        )
        while self._running:
            await anyio.sleep(min(self._delay, 5.0))
            if not self._running:
                break
            reason: str | None = None
            if slept_since(last_wall, last_mono):
                reason = "machine woke from sleep"
            else:
                current = _interface_snapshot()
                if current != last_ifaces:
                    reason = "network addresses changed"
                    last_ifaces = current
            last_wall = time.time()
            last_mono = time.monotonic()
            if reason is not None:
                self._emit(reason)
            else:
                self._reset_delay()

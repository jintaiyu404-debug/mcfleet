"""Server status and player-count parsing."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from .config import ServerConfig
from .errors import RconError
from .rcon import RconClient
from .util import is_port_open

COLOR_CODE = re.compile(r"§.")

PLAYER_PATTERNS = (
    re.compile(r"There are (\d+) of (?:a max of )?(\d+) players online", re.IGNORECASE),
    re.compile(r"There are (\d+)/(\d+) players online", re.IGNORECASE),
    re.compile(r"(\d+)/(\d+) players online", re.IGNORECASE),
    re.compile(r"当前有\s*(\d+)\s*位玩家在线"),
    re.compile(r"有\s*(\d+)\s*位玩家在线"),
)
PLAYERS_ONLY = re.compile(r"There are (\d+) players online", re.IGNORECASE)


@dataclass(frozen=True)
class ServerStatus:
    name: str
    state: str
    port_open: bool
    players: int | None = None
    max_players: int | None = None
    rcon_ok: bool = False
    error: str | None = None

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def strip_colors(text: str) -> str:
    return COLOR_CODE.sub("", text)


def parse_player_counts(text: str) -> tuple[int | None, int | None]:
    clean = strip_colors(text or "")
    for pattern in PLAYER_PATTERNS:
        match = pattern.search(clean)
        if match:
            max_players = int(match.group(2)) if (match.lastindex or 0) >= 2 else None
            return int(match.group(1)), max_players
    match = PLAYERS_ONLY.search(clean)
    if match:
        return int(match.group(1)), None
    match = re.search(r"players online:\s*(.*)", clean, re.IGNORECASE)
    if match:
        names = [name.strip() for name in match.group(1).split(",") if name.strip()]
        return len(names), None
    return None, None


def query_status(server: ServerConfig, timeout: float = 5.0) -> ServerStatus:
    if server.port is None:
        return ServerStatus(
            name=server.name,
            state="unknown",
            port_open=False,
            error="no game port configured",
        )

    port_open = is_port_open("127.0.0.1", server.port, timeout=min(timeout, 2.0))
    if not port_open:
        return ServerStatus(name=server.name, state="stopped", port_open=False)

    if not server.rcon_port or not server.rcon_password:
        return ServerStatus(
            name=server.name,
            state="running",
            port_open=True,
            error="RCON is not configured; player count unavailable",
        )

    try:
        with RconClient(
            "127.0.0.1",
            server.rcon_port,
            server.rcon_password,
            timeout=timeout,
        ) as client:
            text = client.command("minecraft:list")
            if not text:
                text = client.command("list")
        players, max_players = parse_player_counts(text)
        return ServerStatus(
            name=server.name,
            state="running",
            port_open=True,
            players=players,
            max_players=max_players,
            rcon_ok=True,
        )
    except (OSError, RconError) as exc:  # RCON failures should not hide a running server
        return ServerStatus(
            name=server.name,
            state="running",
            port_open=True,
            error=f"RCON failed: {exc}",
        )

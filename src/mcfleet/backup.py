"""World and configuration backups."""

from __future__ import annotations

import contextlib
import tarfile
import time
from dataclasses import dataclass
from pathlib import Path

from .config import FleetConfig, ServerConfig
from .errors import BackupError, RconError
from .rcon import RconClient
from .util import timestamp

BACKUP_PATHS = (
    "world",
    "world_nether",
    "world_the_end",
    "plugins",
    "config",
    "server.properties",
    "spigot.yml",
    "paper.yml",
    "purpur.yml",
    "bukkit.yml",
    "commands.yml",
    "ops.json",
    "whitelist.json",
    "banned-players.json",
    "banned-ips.json",
)


@dataclass(frozen=True)
class BackupResult:
    name: str
    path: Path
    size_bytes: int
    entries: int
    online: bool


def create_backup(
    server: ServerConfig,
    config: FleetConfig,
    output_dir: str | Path | None = None,
    online: bool = False,
) -> BackupResult:
    if not server.directory.is_dir():
        raise BackupError(f"server directory does not exist: {server.directory}")

    backup_dir = (
        Path(output_dir).expanduser().resolve()
        if output_dir is not None
        else config.backup_dir
    )
    try:
        backup_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise BackupError(f"cannot create backup directory {backup_dir}: {exc}") from exc

    archive = backup_dir / f"{server.name}-{timestamp()}.tar.gz"
    client: RconClient | None = None
    save_disabled = False
    try:
        if online:
            if not server.rcon_port or not server.rcon_password:
                raise BackupError(f"{server.name} has no RCON configuration for --online")
            client = RconClient(
                "127.0.0.1",
                server.rcon_port,
                server.rcon_password,
                timeout=10.0,
            )
            client.connect()
            client.command("save-off")
            client.command("save-all flush")
            save_disabled = True
            time.sleep(2.0)

        added = 0
        with tarfile.open(archive, "w:gz") as tar:
            for relative in BACKUP_PATHS:
                source = server.directory / relative
                if source.exists():
                    tar.add(source, arcname=relative, recursive=True)
                    added += 1
        if added == 0:
            raise BackupError(f"nothing to back up in {server.directory}")

        with tarfile.open(archive, "r:gz") as tar:
            entries = len(tar.getnames())
        return BackupResult(
            name=server.name,
            path=archive,
            size_bytes=archive.stat().st_size,
            entries=entries,
            online=online,
        )
    except (OSError, tarfile.TarError) as exc:
        raise BackupError(f"backup failed for {server.name}: {exc}") from exc
    finally:
        if client is not None:
            if save_disabled:
                with contextlib.suppress(OSError, RconError):
                    client.command("save-on")
            client.close()

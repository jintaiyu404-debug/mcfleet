"""Plugin jar deployment with a mandatory backup of the previous jar."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from .config import FleetConfig, ServerConfig
from .errors import DeployError, RconError
from .process import restart_server
from .rcon import RconClient
from .util import sha256_file, timestamp

VALID_MODES = ("none", "reload", "restart")


@dataclass(frozen=True)
class DeployResult:
    server: str
    source: Path
    target: Path
    backup: Path | None
    mode: str
    sha256: str
    dry_run: bool = False


def deploy_jar(
    server: ServerConfig,
    config: FleetConfig,
    jar_path: str | Path,
    mode: str = "none",
    dry_run: bool = False,
) -> DeployResult:
    if mode not in VALID_MODES:
        raise DeployError(f"invalid deploy mode: {mode}")
    source = Path(jar_path).expanduser().resolve()
    if not source.is_file():
        raise DeployError(f"jar not found: {source}")
    if source.suffix.lower() != ".jar":
        raise DeployError(f"not a .jar file: {source}")

    plugins_dir = server.plugins_dir
    if not plugins_dir.is_dir():
        raise DeployError(f"plugins directory not found: {plugins_dir}")
    target = plugins_dir / source.name
    if target.resolve() == source:
        raise DeployError("source and target are the same file")

    digest = sha256_file(source)
    backup: Path | None = None
    if target.exists():
        backup = target.with_name(f"{target.name}.bak-{timestamp()}")
        if not dry_run:
            try:
                shutil.copy2(target, backup)
            except OSError as exc:
                raise DeployError(f"could not back up {target}: {exc}") from exc

    if not dry_run:
        temp = target.with_name(f".{target.name}.tmp")
        try:
            shutil.copy2(source, temp)
            os.replace(temp, target)
        except OSError as exc:
            try:
                temp.unlink()
            except OSError:
                pass
            raise DeployError(f"could not deploy {source} to {target}: {exc}") from exc
        if sha256_file(target) != digest:
            raise DeployError(f"checksum mismatch after copying to {target}")

    if not dry_run and mode == "reload":
        if not server.rcon_port or not server.rcon_password:
            raise DeployError(f"{server.name} has no RCON configuration for --reload")
        try:
            with RconClient(
                "127.0.0.1",
                server.rcon_port,
                server.rcon_password,
                timeout=10.0,
            ) as client:
                client.command("reload confirm")
        except RconError as exc:
            raise DeployError(
                f"jar deployed, but reload failed: {exc}; restart the server manually"
            ) from exc

    if not dry_run and mode == "restart":
        restart_server(server, config)

    return DeployResult(
        server=server.name,
        source=source,
        target=target,
        backup=backup,
        mode=mode,
        sha256=digest,
        dry_run=dry_run,
    )

"""Configuration loading and validation."""

from __future__ import annotations

import os
import shlex
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .errors import ConfigError


@dataclass(frozen=True)
class ServerConfig:
    name: str
    directory: Path
    port: int | None
    rcon_port: int | None
    rcon_password: str | None
    start_command: tuple[str, ...]
    stop_command: str
    start_timeout: float
    stop_timeout: float
    tags: tuple[str, ...] = ()

    @property
    def plugins_dir(self) -> Path:
        return self.directory / "plugins"


@dataclass(frozen=True)
class FleetConfig:
    path: Path
    base_dir: Path
    backup_dir: Path
    servers: Mapping[str, ServerConfig]
    default_timeout: float = 10.0


def discover_config(explicit: str | Path | None = None, env: Mapping[str, str] | None = None) -> Path:
    """Return the config path, following the documented search order."""
    env = os.environ if env is None else env
    if explicit:
        return Path(explicit).expanduser()
    if env.get("MCFLEET_CONFIG"):
        return Path(env["MCFLEET_CONFIG"]).expanduser()
    for candidate in (
        Path.cwd() / "fleet.toml",
        Path.home() / ".config" / "mcfleet" / "fleet.toml",
    ):
        if candidate.is_file():
            return candidate
    raise ConfigError(
        "no fleet config found; pass --config, set MCFLEET_CONFIG, "
        "or create ./fleet.toml"
    )


def load_config(
    explicit: str | Path | None = None,
    env: Mapping[str, str] | None = None,
) -> FleetConfig:
    env = os.environ if env is None else env
    path = discover_config(explicit, env)
    if not path.is_file():
        raise ConfigError(f"config file not found: {path}")
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"cannot read {path}: {exc}") from exc

    fleet = raw.get("fleet")
    if not isinstance(fleet, dict):
        raise ConfigError("config must contain a [fleet] table")

    base_raw = fleet.get("base_dir")
    if not isinstance(base_raw, str) or not base_raw.strip():
        raise ConfigError("[fleet].base_dir is required")
    base_dir = Path(base_raw).expanduser().resolve()
    if not base_dir.is_dir():
        raise ConfigError(f"[fleet].base_dir is not a directory: {base_dir}")

    backup_raw = fleet.get("backup_dir", str(base_dir / "backups"))
    if not isinstance(backup_raw, str) or not backup_raw.strip():
        raise ConfigError("[fleet].backup_dir must be a path")
    backup_dir = Path(backup_raw).expanduser().resolve()

    default_timeout = _positive_float(fleet.get("default_timeout", 10), "default_timeout")

    servers_raw = raw.get("servers")
    if not isinstance(servers_raw, dict) or not servers_raw:
        raise ConfigError("config must contain at least one [servers.<name>] table")

    servers: dict[str, ServerConfig] = {}
    for name, item in servers_raw.items():
        if not isinstance(item, dict):
            raise ConfigError(f"[servers.{name}] must be a table")
        servers[name] = _server_from_table(name, item, base_dir, env, default_timeout)

    return FleetConfig(
        path=path,
        base_dir=base_dir,
        backup_dir=backup_dir,
        servers=servers,
        default_timeout=default_timeout,
    )


def get_server(config: FleetConfig, name: str) -> ServerConfig:
    try:
        return config.servers[name]
    except KeyError as exc:
        known = ", ".join(sorted(config.servers)) or "(none)"
        raise ConfigError(f"unknown server: {name}; configured: {known}") from exc


def _server_from_table(
    name: str,
    item: dict[str, Any],
    base_dir: Path,
    env: Mapping[str, str],
    default_timeout: float,
) -> ServerConfig:
    dir_raw = item.get("dir")
    if not isinstance(dir_raw, str) or not dir_raw.strip():
        raise ConfigError(f"[servers.{name}].dir is required")
    if Path(dir_raw).is_absolute():
        raise ConfigError(f"[servers.{name}].dir must be relative to base_dir")
    directory = (base_dir / dir_raw).resolve()
    try:
        directory.relative_to(base_dir)
    except ValueError as exc:
        raise ConfigError(f"[servers.{name}].dir escapes base_dir: {dir_raw}") from exc

    port = _optional_port(item.get("port"), f"[servers.{name}].port")
    rcon_port = _optional_port(item.get("rcon_port"), f"[servers.{name}].rcon_port")

    password: str | None = None
    if "rcon_password_env" in item:
        env_name = item["rcon_password_env"]
        if not isinstance(env_name, str) or not env_name:
            raise ConfigError(f"[servers.{name}].rcon_password_env must be a name")
        password = env.get(env_name) or None
    elif "rcon_password" in item:
        raw_password = item["rcon_password"]
        if not isinstance(raw_password, str):
            raise ConfigError(f"[servers.{name}].rcon_password must be a string")
        password = raw_password or None

    start_command = _parse_command(
        item.get("start_command", ["bash", "start.sh"]),
        f"[servers.{name}].start_command",
    )
    stop_command = item.get("stop_command", "stop")
    if not isinstance(stop_command, str) or not stop_command.strip():
        raise ConfigError(f"[servers.{name}].stop_command must be a non-empty string")

    start_timeout = _positive_float(
        item.get("start_timeout", 120), f"[servers.{name}].start_timeout"
    )
    stop_timeout = _positive_float(
        item.get("stop_timeout", 60), f"[servers.{name}].stop_timeout"
    )
    tags_raw = item.get("tags", [])
    if not isinstance(tags_raw, list) or not all(isinstance(t, str) for t in tags_raw):
        raise ConfigError(f"[servers.{name}].tags must be a list of strings")

    return ServerConfig(
        name=name,
        directory=directory,
        port=port,
        rcon_port=rcon_port,
        rcon_password=password,
        start_command=start_command,
        stop_command=stop_command.strip(),
        start_timeout=start_timeout,
        stop_timeout=stop_timeout,
        tags=tuple(tags_raw),
    )


def _parse_command(value: Any, field: str) -> tuple[str, ...]:
    if isinstance(value, str):
        parts = shlex.split(value)
    elif isinstance(value, list) and all(isinstance(part, str) for part in value):
        parts = list(value)
    else:
        raise ConfigError(f"{field} must be a string or a list of strings")
    if not parts:
        raise ConfigError(f"{field} must not be empty")
    return tuple(parts)


def _optional_port(value: Any, field: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError(f"{field} must be an integer")
    if not 1 <= value <= 65535:
        raise ConfigError(f"{field} must be between 1 and 65535")
    return value


def _positive_float(value: Any, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{field} must be a number")
    if value <= 0:
        raise ConfigError(f"{field} must be greater than zero")
    return float(value)

"""Start, stop, and discover local Minecraft server processes."""

from __future__ import annotations

import os
import signal
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from .config import FleetConfig, ServerConfig
from .errors import ProcessError
from .rcon import RconClient
from .util import is_port_open


@dataclass(frozen=True)
class StartResult:
    name: str
    pid: int
    port_open: bool
    waited_seconds: float


def _proc_cwd(pid: int) -> Path | None:
    try:
        return Path(f"/proc/{pid}/cwd").resolve()
    except OSError:
        return None


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def find_java_pids(server_dir: Path) -> list[int]:
    """Find Java processes whose working directory is exactly server_dir."""
    pids: list[int] = []
    proc = Path("/proc")
    if not proc.is_dir():
        return pids
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if _proc_cwd(pid) != server_dir:
            continue
        try:
            cmdline = (entry / "cmdline").read_bytes().split(b"\x00")
        except OSError:
            continue
        if not cmdline:
            continue
        executable = Path(cmdline[0].decode(errors="ignore")).name.lower()
        if "java" in executable or any(part == b"-jar" for part in cmdline[:4]):
            pids.append(pid)
    return sorted(set(pids))


def _pidfile(config: FleetConfig, name: str) -> Path:
    return config.base_dir / ".mcfleet" / f"{name}.pid"


def _read_pidfile(config: FleetConfig, name: str) -> int | None:
    path = _pidfile(config, name)
    try:
        return int(path.read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return None


def _write_pidfile(config: FleetConfig, name: str, pid: int) -> None:
    path = _pidfile(config, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{pid}\n", encoding="ascii")


def _clear_pidfile(config: FleetConfig, name: str) -> None:
    try:
        _pidfile(config, name).unlink()
    except OSError:
        pass


def running_pids(server: ServerConfig, config: FleetConfig) -> list[int]:
    pids = set(find_java_pids(server.directory))
    recorded = _read_pidfile(config, server.name)
    if recorded and _pid_alive(recorded) and _proc_cwd(recorded) == server.directory:
        pids.add(recorded)
    return sorted(pid for pid in pids if _pid_alive(pid) and _proc_cwd(pid) == server.directory)


def is_running(server: ServerConfig, config: FleetConfig) -> bool:
    if server.port and is_port_open("127.0.0.1", server.port):
        return True
    return bool(running_pids(server, config))


def start_server(server: ServerConfig, config: FleetConfig) -> StartResult:
    if not server.directory.is_dir():
        raise ProcessError(f"server directory does not exist: {server.directory}")
    if is_running(server, config):
        raise ProcessError(f"{server.name} is already running")

    log_path = server.directory / "console.log"
    started = time.monotonic()
    try:
        with log_path.open("ab", buffering=0) as log:
            process = subprocess.Popen(
                list(server.start_command),
                cwd=server.directory,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                close_fds=True,
            )
    except OSError as exc:
        raise ProcessError(f"failed to start {server.name}: {exc}") from exc

    _write_pidfile(config, server.name, process.pid)
    deadline = started + server.start_timeout
    while time.monotonic() < deadline:
        if server.port and is_port_open("127.0.0.1", server.port):
            return StartResult(
                name=server.name,
                pid=process.pid,
                port_open=True,
                waited_seconds=round(time.monotonic() - started, 1),
            )
        if process.poll() is not None and not running_pids(server, config):
            _clear_pidfile(config, server.name)
            raise ProcessError(
                f"start command for {server.name} exited with code "
                f"{process.returncode}; see {log_path}"
            )
        time.sleep(0.5)

    raise ProcessError(
        f"timed out after {server.start_timeout:.0f}s waiting for {server.name}; "
        f"it may still be starting (see {log_path})"
    )


def stop_server(server: ServerConfig, config: FleetConfig) -> str:
    pids = running_pids(server, config)
    port_open = bool(server.port and is_port_open("127.0.0.1", server.port))
    if not pids and not port_open:
        _clear_pidfile(config, server.name)
        return "already stopped"

    if server.rcon_port and server.rcon_password:
        try:
            with RconClient(
                "127.0.0.1",
                server.rcon_port,
                server.rcon_password,
                timeout=5.0,
            ) as client:
                client.command(server.stop_command)
        except Exception:
            pass  # fall back to signals below

    deadline = time.monotonic() + min(server.stop_timeout, 30.0)
    while time.monotonic() < deadline:
        if not running_pids(server, config) and not (
            server.port and is_port_open("127.0.0.1", server.port)
        ):
            _clear_pidfile(config, server.name)
            return "stopped"
        time.sleep(0.5)

    pids = running_pids(server, config)
    if not pids:
        raise ProcessError(
            f"port for {server.name} is still open, but no matching Java process was found; "
            "refusing to kill an unknown process"
        )

    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    term_deadline = time.monotonic() + 10.0
    while time.monotonic() < term_deadline:
        if not running_pids(server, config):
            _clear_pidfile(config, server.name)
            return "stopped"
        time.sleep(0.5)

    for pid in running_pids(server, config):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    _clear_pidfile(config, server.name)
    return "killed"


def restart_server(server: ServerConfig, config: FleetConfig) -> StartResult:
    stop_server(server, config)
    return start_server(server, config)

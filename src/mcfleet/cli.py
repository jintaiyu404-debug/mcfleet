"""Command-line interface for mcfleet."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .backup import create_backup
from .config import FleetConfig, get_server, load_config
from .deploy import deploy_jar
from .errors import McfleetError
from .process import restart_server, start_server, stop_server
from .rcon import RconClient
from .status import query_status
from .util import format_table, human_size, is_port_open


def _common_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("-c", "--config", default=argparse.SUPPRESS, help="path to fleet.toml")
    parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="JSON output")
    parser.add_argument("-y", "--yes", action="store_true", default=argparse.SUPPRESS, help="skip confirmation")
    parser.add_argument("-n", "--dry-run", action="store_true", default=argparse.SUPPRESS, help="show actions without changing anything")
    return parser


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mcfleet",
        description="A small, safe CLI for managing a fleet of Minecraft servers.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("-c", "--config", default=None, help="path to fleet.toml")
    parser.add_argument("--json", action="store_true", default=False, help="JSON output")
    parser.add_argument("-y", "--yes", action="store_true", default=False, help="skip confirmation")
    parser.add_argument("-n", "--dry-run", action="store_true", default=False, help="show actions without changing anything")

    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    common = _common_parser()

    p = sub.add_parser("list", parents=[common], help="list configured servers")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("status", parents=[common], help="show runtime status")
    p.add_argument("name", nargs="?", help="server name (default: all)")
    p.set_defaults(func=cmd_status)

    for name, help_text, func in (
        ("start", "start a server", cmd_start),
        ("stop", "stop a server", cmd_stop),
        ("restart", "restart a server", cmd_restart),
    ):
        p = sub.add_parser(name, parents=[common], help=help_text)
        p.add_argument("name", help="server name")
        p.set_defaults(func=func)

    p = sub.add_parser("rcon", parents=[common], help="send an RCON command")
    p.add_argument("name", help="server name")
    p.add_argument("command", nargs=argparse.REMAINDER, help="command to send")
    p.set_defaults(func=cmd_rcon)

    p = sub.add_parser("backup", parents=[common], help="back up a server")
    p.add_argument("name", help="server name")
    p.add_argument("--online", action="store_true", help="use save-off/save-all flush while running")
    p.add_argument("--output", help="backup directory (default: [fleet].backup_dir)")
    p.set_defaults(func=cmd_backup)

    p = sub.add_parser("deploy", parents=[common], help="deploy a plugin jar")
    p.add_argument("name", help="server name")
    p.add_argument("jar", help="path to the plugin jar")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--reload", action="store_true", help="run RCON 'reload confirm' after copying")
    group.add_argument("--restart", action="store_true", help="restart the server after copying")
    p.set_defaults(func=cmd_deploy)

    p = sub.add_parser("doctor", parents=[common], help="check configuration and environment")
    p.set_defaults(func=cmd_doctor)

    return parser


def _confirm(args: argparse.Namespace, prompt: str) -> None:
    if getattr(args, "dry_run", False) or getattr(args, "yes", False):
        return
    if not sys.stdin.isatty():
        raise McfleetError("confirmation required; pass --yes")
    answer = input(f"{prompt} [y/N] ").strip().lower()
    if answer not in ("y", "yes"):
        raise McfleetError("cancelled")


def cmd_list(config: FleetConfig, args: argparse.Namespace) -> int:
    servers = sorted(config.servers.values(), key=lambda item: item.name)
    if getattr(args, "json", False):
        print(
            json.dumps(
                [
                    {
                        "name": server.name,
                        "dir": str(server.directory),
                        "port": server.port,
                        "rcon_port": server.rcon_port,
                        "tags": list(server.tags),
                    }
                    for server in servers
                ],
                indent=2,
            )
        )
        return 0
    rows = [
        (
            server.name,
            str(server.directory),
            server.port or "-",
            server.rcon_port or "-",
            ", ".join(server.tags) or "-",
        )
        for server in servers
    ]
    print(format_table(("NAME", "DIRECTORY", "PORT", "RCON", "TAGS"), rows))
    return 0


def cmd_status(config: FleetConfig, args: argparse.Namespace) -> int:
    if args.name:
        servers = [get_server(config, args.name)]
    else:
        servers = sorted(config.servers.values(), key=lambda item: item.name)
    statuses = [query_status(server, timeout=config.default_timeout) for server in servers]
    if getattr(args, "json", False):
        print(json.dumps({"servers": [status.as_dict() for status in statuses]}, indent=2))
        return 0
    rows = []
    for status in statuses:
        if status.players is None:
            players = "-"
        elif status.max_players is None:
            players = str(status.players)
        else:
            players = f"{status.players}/{status.max_players}"
        rows.append(
            (
                status.name,
                status.state,
                players,
                "yes" if status.port_open else "no",
                "yes" if status.rcon_ok else "no",
                status.error or "",
            )
        )
    print(
        format_table(
            ("NAME", "STATE", "PLAYERS", "PORT", "RCON", "NOTE"),
            rows,
        )
    )
    return 0


def cmd_start(config: FleetConfig, args: argparse.Namespace) -> int:
    server = get_server(config, args.name)
    result = start_server(server, config)
    suffix = f" in {result.waited_seconds}s" if result.port_open else ""
    print(f"started {server.name} (pid {result.pid}){suffix}")
    return 0


def cmd_stop(config: FleetConfig, args: argparse.Namespace) -> int:
    server = get_server(config, args.name)
    _confirm(args, f"Stop {server.name}?")
    result = stop_server(server, config)
    print(f"{server.name}: {result}")
    return 0


def cmd_restart(config: FleetConfig, args: argparse.Namespace) -> int:
    server = get_server(config, args.name)
    _confirm(args, f"Restart {server.name}?")
    stop_server(server, config)
    result = start_server(server, config)
    suffix = f" in {result.waited_seconds}s" if result.port_open else ""
    print(f"restarted {server.name} (pid {result.pid}){suffix}")
    return 0


def cmd_rcon(config: FleetConfig, args: argparse.Namespace) -> int:
    server = get_server(config, args.name)
    command = " ".join(args.command).strip()
    if not command:
        raise McfleetError("missing RCON command")
    if not server.rcon_port or not server.rcon_password:
        raise McfleetError(f"{server.name} has no RCON configuration")
    with RconClient(
        "127.0.0.1",
        server.rcon_port,
        server.rcon_password,
        timeout=config.default_timeout,
    ) as client:
        output = client.command(command)
    print(output if output else "(no output)")
    return 0


def cmd_backup(config: FleetConfig, args: argparse.Namespace) -> int:
    server = get_server(config, args.name)
    result = create_backup(server, config, output_dir=args.output, online=args.online)
    print(
        f"backup {result.name}: {result.path} "
        f"({human_size(result.size_bytes)}, {result.entries} entries"
        f"{', online' if result.online else ''})"
    )
    return 0


def cmd_deploy(config: FleetConfig, args: argparse.Namespace) -> int:
    server = get_server(config, args.name)
    mode = "reload" if args.reload else "restart" if args.restart else "none"
    if mode != "none":
        _confirm(args, f"Deploy {args.jar} to {server.name} and {mode}?")
    result = deploy_jar(
        server,
        config,
        args.jar,
        mode=mode,
        dry_run=getattr(args, "dry_run", False),
    )
    prefix = "would deploy" if result.dry_run else "deployed"
    print(f"{prefix} {result.source.name} -> {result.target}")
    if result.backup:
        print(f"backup: {result.backup}")
    print(f"sha256: {result.sha256}")
    if result.mode != "none":
        print(f"mode: {result.mode}")
    return 0


def _nearest_writable(path: Path) -> bool:
    current = path
    while not current.exists() and current != current.parent:
        current = current.parent
    return current.is_dir() and os.access(current, os.W_OK)


def cmd_doctor(config: FleetConfig, args: argparse.Namespace) -> int:
    problems = 0
    warnings = 0

    def ok(message: str) -> None:
        print(f"[ok]   {message}")

    def warn(message: str) -> None:
        nonlocal warnings
        warnings += 1
        print(f"[warn] {message}")

    def fail(message: str) -> None:
        nonlocal problems
        problems += 1
        print(f"[fail] {message}")

    print(f"mcfleet {__version__}")
    print(f"python {sys.version.split()[0]}")
    print(f"config {config.path}")
    print(f"base   {config.base_dir}")

    if sys.version_info < (3, 11):
        fail("Python 3.11 or newer is required")
    else:
        ok("Python version")

    if not config.base_dir.is_dir():
        fail(f"base_dir does not exist: {config.base_dir}")
    else:
        ok("base_dir exists")

    if _nearest_writable(config.backup_dir):
        ok(f"backup_dir is writable: {config.backup_dir}")
    else:
        fail(f"backup_dir is not writable: {config.backup_dir}")

    for server in sorted(config.servers.values(), key=lambda item: item.name):
        if not server.directory.is_dir():
            fail(f"{server.name}: directory missing: {server.directory}")
            continue
        command = server.start_command
        if command[0] in ("bash", "sh") and len(command) > 1:
            script = server.directory / command[1]
            if not script.is_file():
                fail(f"{server.name}: start script missing: {script}")
            else:
                ok(f"{server.name}: start script exists")
        elif "/" in command[0] or command[0].startswith("."):
            executable = server.directory / command[0]
            if not executable.is_file():
                fail(f"{server.name}: start command missing: {executable}")
            elif not os.access(executable, os.X_OK):
                fail(f"{server.name}: start command is not executable: {executable}")
            else:
                ok(f"{server.name}: start command exists")
        else:
            ok(f"{server.name}: start command is on PATH: {command[0]}")

        if server.port:
            if is_port_open("127.0.0.1", server.port):
                ok(f"{server.name}: port {server.port} is open")
            else:
                print(f"[info] {server.name}: port {server.port} is closed")

        if server.rcon_port and not server.rcon_password:
            warn(f"{server.name}: rcon_port set but no rcon password/env")
        elif server.rcon_port:
            if is_port_open("127.0.0.1", server.rcon_port):
                ok(f"{server.name}: rcon port {server.rcon_port} is open")
            else:
                print(f"[info] {server.name}: rcon port {server.rcon_port} is closed")

    print(f"summary: {problems} problem(s), {warnings} warning(s)")
    return 1 if problems else 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        config = load_config(getattr(args, "config", None))
        return int(args.func(config, args) or 0)
    except McfleetError as exc:
        print(f"mcfleet: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("mcfleet: interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())

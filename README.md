# mcfleet

A small, safe CLI for managing a fleet of Minecraft servers.

`mcfleet` is for people who run more than one Paper, Purpur, or Vanilla server and do not want a full web panel. It gives you one command for status, start/stop, RCON, backups, and plugin deployment.

It is intentionally boring: Python standard library only, no daemon, no database, no agent. Your servers stay where they are; `mcfleet` just talks to them.

## Why

Most small Minecraft networks end up with a pile of shell scripts:

- one script to start a server
- another to stop it
- a third to send RCON commands
- a fourth to back up worlds
- and a manual copy/paste ritual to deploy a plugin jar

`mcfleet` turns that into one config file and a few predictable commands.

## Features

- `status` across all servers, including player counts over RCON
- `start`, `stop`, and `restart` with graceful shutdown
- `rcon` for one-off commands
- `backup` with optional online save-off/save-on handling
- `deploy` a plugin jar with automatic backup and optional reload/restart
- `doctor` to catch missing directories, ports, and RCON passwords
- JSON output for scripts and dashboards
- dry-run and confirmation prompts for destructive actions

## Requirements

- Linux (process discovery uses `/proc`)
- Python 3.11+
- RCON enabled on servers where you want player counts or remote commands

## Install

```bash
git clone https://github.com/jintaiyu404-debug/mcfleet.git
cd mcfleet
python3 -m venv .venv
. .venv/bin/activate
pip install -e .
```

For development:

```bash
pip install -e ".[dev]"
pytest
ruff check .
```

## Configuration

Copy the example and edit it:

```bash
cp fleet.example.toml fleet.toml
```

`mcfleet` looks for the config in this order:

1. `--config PATH`
2. `MCFLEET_CONFIG`
3. `./fleet.toml`
4. `~/.config/mcfleet/fleet.toml`

Example:

```toml
[fleet]
base_dir = "/srv/minecraft"
backup_dir = "/srv/minecraft/backups"
default_timeout = 10

[servers.lobby]
dir = "lobby"
port = 25560
rcon_port = 25579
rcon_password_env = "MCFLEET_LOBBY_RCON_PASSWORD"
start_command = ["bash", "start.sh"]
stop_command = "stop"

[servers.survival]
dir = "survival"
port = 25567
rcon_port = 25586
rcon_password_env = "MCFLEET_SURVIVAL_RCON_PASSWORD"
```

Keep RCON passwords out of the file with `rcon_password_env`. A literal `rcon_password` is supported for local testing, but environment variables are safer.

Every server directory must be inside `base_dir`. `mcfleet` rejects `..` escapes.

## Commands

```bash
mcfleet list
mcfleet status
mcfleet status survival --json
mcfleet start survival
mcfleet stop survival --yes
mcfleet restart survival --yes
mcfleet rcon survival "list"
mcfleet backup survival
mcfleet backup survival --online
mcfleet deploy survival build/libs/MyPlugin.jar --restart --yes
mcfleet doctor
```

Use `--dry-run` to see what would happen without changing anything.

## Safety model

- No `shell=True`; commands are argv arrays.
- Server directories are confined to `base_dir`.
- `stop` only signals Java processes whose working directory is the configured server directory.
- `deploy` backs up an existing jar before replacing it and verifies the copy by SHA-256.
- `backup --online` uses `save-off` / `save-all flush` / `save-on`; it is still not a substitute for filesystem snapshots.
- Destructive actions ask for confirmation unless `--yes` is passed.

`mcfleet` is not a process supervisor. If you need automatic restarts, run it under systemd, tmux, or your existing monitor.

## Status

Early alpha. The CLI and config format may change before 1.0.

## License

MIT. See [LICENSE](LICENSE).

Not affiliated with Mojang Studios or Microsoft.

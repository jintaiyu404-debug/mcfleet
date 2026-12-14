# Contributing

Thanks for taking a look at mcfleet.

## Development setup

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
pytest
ruff check .
```

## Design rules

- Python standard library only at runtime. Keep installation boring.
- Linux first. Process discovery uses `/proc`; other platforms can be added behind a small abstraction.
- Never build shell command strings from user input. Use argv arrays.
- Any action that changes a live server must be reversible or confirmed.
- A plugin deployment must back up the existing jar first.
- Keep the CLI scriptable: stable exit codes, `--json`, and no interactive prompts when `--yes` is set.

## Pull requests

- Add a test for behavior changes.
- Update `README.md` if a command or config field changes.
- Do not commit real RCON passwords, server addresses, player data, or world files.
- Describe the failure mode you are fixing, not just the code change.

## Reporting security issues

Do not open a public issue with a real RCON password or an exploitable server address. Redact it first.

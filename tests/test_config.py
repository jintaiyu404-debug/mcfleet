import tempfile
import unittest
from pathlib import Path

from mcfleet.config import load_config
from mcfleet.errors import ConfigError


class ConfigTests(unittest.TestCase):
    def test_loads_server_and_env_password(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            backup_dir = base / "backups"
            (base / "survival").mkdir()
            (base / "survival" / "start.sh").write_text("#!/bin/sh\n", encoding="utf-8")
            config_path = base / "fleet.toml"
            config_path.write_text(
                f'''
[fleet]
base_dir = "{base}"
backup_dir = "{backup_dir}"
default_timeout = 7

[servers.survival]
dir = "survival"
port = 25567
rcon_port = 25586
rcon_password_env = "TEST_RCON_PASSWORD"
start_command = ["bash", "start.sh"]
''',
                encoding="utf-8",
            )
            config = load_config(config_path, env={"TEST_RCON_PASSWORD": "secret"})
            self.assertEqual(config.base_dir, base.resolve())
            self.assertEqual(config.default_timeout, 7.0)
            server = config.servers["survival"]
            self.assertEqual(server.directory, (base / "survival").resolve())
            self.assertEqual(server.rcon_password, "secret")
            self.assertEqual(server.start_command, ("bash", "start.sh"))

    def test_rejects_directory_escape(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            config_path = base / "fleet.toml"
            config_path.write_text(
                f'''
[fleet]
base_dir = "{base}"

[servers.evil]
dir = "../outside"
''',
                encoding="utf-8",
            )
            with self.assertRaises(ConfigError):
                load_config(config_path, env={})

    def test_requires_a_server(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            config_path = base / "fleet.toml"
            config_path.write_text(f'[fleet]\nbase_dir = "{base}"\n', encoding="utf-8")
            with self.assertRaises(ConfigError):
                load_config(config_path, env={})


if __name__ == "__main__":
    unittest.main()

import tempfile
import unittest
from pathlib import Path

from mcfleet.config import FleetConfig, ServerConfig
from mcfleet.deploy import deploy_jar


class DeployTests(unittest.TestCase):
    def _config(self, base: Path, server_dir: Path) -> tuple[FleetConfig, ServerConfig]:
        server = ServerConfig(
            name="survival",
            directory=server_dir,
            port=None,
            rcon_port=None,
            rcon_password=None,
            start_command=("bash", "start.sh"),
            stop_command="stop",
            start_timeout=30,
            stop_timeout=30,
        )
        config = FleetConfig(
            path=base / "fleet.toml",
            base_dir=base,
            backup_dir=base / "backups",
            servers={"survival": server},
        )
        return config, server

    def test_deploys_and_backs_up_previous_jar(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            server_dir = base / "survival"
            plugins = server_dir / "plugins"
            plugins.mkdir(parents=True)
            old = plugins / "Plugin.jar"
            old.write_bytes(b"old")
            source = base / "build" / "Plugin.jar"
            source.parent.mkdir()
            source.write_bytes(b"new")
            config, server = self._config(base, server_dir)
            result = deploy_jar(server, config, source)
            self.assertEqual(result.target.read_bytes(), b"new")
            self.assertIsNotNone(result.backup)
            self.assertEqual(result.backup.read_bytes(), b"old")

    def test_dry_run_does_not_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            server_dir = base / "survival"
            plugins = server_dir / "plugins"
            plugins.mkdir(parents=True)
            source = base / "Plugin.jar"
            source.write_bytes(b"new")
            config, server = self._config(base, server_dir)
            result = deploy_jar(server, config, source, dry_run=True)
            self.assertTrue(result.dry_run)
            self.assertFalse((plugins / "Plugin.jar").exists())


if __name__ == "__main__":
    unittest.main()

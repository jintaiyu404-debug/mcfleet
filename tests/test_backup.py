import tarfile
import tempfile
import unittest
from pathlib import Path

from mcfleet.backup import create_backup
from mcfleet.config import FleetConfig, ServerConfig


class BackupTests(unittest.TestCase):
    def test_creates_archive_with_world_and_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            server_dir = base / "survival"
            (server_dir / "world").mkdir(parents=True)
            (server_dir / "world" / "level.dat").write_bytes(b"level")
            (server_dir / "server.properties").write_text("online-mode=false\n", encoding="utf-8")
            (server_dir / "plugins").mkdir()
            (server_dir / "plugins" / "config.yml").write_text("x: 1\n", encoding="utf-8")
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
            result = create_backup(server, config)
            self.assertTrue(result.path.is_file())
            self.assertGreater(result.size_bytes, 0)
            with tarfile.open(result.path, "r:gz") as tar:
                names = tar.getnames()
            self.assertIn("world", names)
            self.assertIn("server.properties", names)
            self.assertIn("plugins", names)


if __name__ == "__main__":
    unittest.main()

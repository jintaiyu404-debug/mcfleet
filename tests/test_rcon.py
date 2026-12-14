import socket
import threading
import unittest

from mcfleet.rcon import RconClient, decode_packet, encode_packet, read_packet


class FakeRconServer(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.sock.listen(1)
        self.error = None

    def run(self):
        try:
            conn, _ = self.sock.accept()
            with conn:
                conn.settimeout(5)
                auth = read_packet(conn)
                conn.sendall(encode_packet(auth.request_id, 0, ""))
                command = read_packet(conn)
                conn.sendall(
                    encode_packet(
                        command.request_id,
                        0,
                        "There are 2 of 20 players online",
                    )
                )
        except Exception as exc:  # noqa: BLE001
            self.error = exc
        finally:
            self.sock.close()


class RconTests(unittest.TestCase):
    def test_packet_roundtrip(self):
        data = encode_packet(7, 2, "list")
        packet = decode_packet(data)
        self.assertEqual(packet.request_id, 7)
        self.assertEqual(packet.type, 2)
        self.assertEqual(packet.payload, "list")

    def test_client_auth_and_command(self):
        server = FakeRconServer()
        server.start()
        try:
            with RconClient("127.0.0.1", server.port, "secret", timeout=5) as client:
                response = client.command("list")
        finally:
            server.join(timeout=5)
        self.assertIsNone(server.error)
        self.assertEqual(response, "There are 2 of 20 players online")


if __name__ == "__main__":
    unittest.main()

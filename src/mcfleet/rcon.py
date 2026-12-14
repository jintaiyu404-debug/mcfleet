"""Minimal, dependency-free Minecraft RCON client."""

from __future__ import annotations

import socket
import struct
from dataclasses import dataclass
from typing import Self

from .errors import RconConnectionClosed, RconError

MAX_PACKET_SIZE = 4 * 1024 * 1024
TYPE_AUTH = 3
TYPE_COMMAND = 2
TYPE_RESPONSE = 0


@dataclass(frozen=True)
class Packet:
    request_id: int
    type: int
    payload: str


def encode_packet(request_id: int, packet_type: int, payload: str) -> bytes:
    body = (
        struct.pack("<ii", request_id, packet_type)
        + payload.encode("utf-8")
        + b"\x00\x00"
    )
    return struct.pack("<i", len(body)) + body


def decode_packet(data: bytes) -> Packet:
    if len(data) < 14:
        raise RconError("RCON packet is too short")
    length = struct.unpack("<i", data[:4])[0]
    if length != len(data) - 4:
        raise RconError("RCON packet length does not match payload")
    request_id, packet_type = struct.unpack("<ii", data[4:12])
    payload = data[12:-2].decode("utf-8", errors="replace")
    return Packet(request_id=request_id, type=packet_type, payload=payload)


def _recv_exact(sock: socket.socket, count: int) -> bytes:
    chunks: list[bytes] = []
    remaining = count
    while remaining:
        chunk = sock.recv(remaining)
        if not chunk:
            raise RconConnectionClosed("RCON connection closed unexpectedly")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def read_packet(sock: socket.socket) -> Packet:
    header = _recv_exact(sock, 4)
    length = struct.unpack("<i", header)[0]
    if length < 10 or length > MAX_PACKET_SIZE:
        raise RconError(f"invalid RCON packet length: {length}")
    body = _recv_exact(sock, length)
    return decode_packet(header + body)


class RconClient:
    """A small synchronous RCON client.

    Use as a context manager. The client intentionally has no reconnect logic:
    a failed command should be visible, not silently retried.
    """

    def __init__(
        self,
        host: str,
        port: int,
        password: str,
        timeout: float = 5.0,
        idle_timeout: float = 0.25,
    ) -> None:
        self.host = host
        self.port = port
        self.password = password
        self.timeout = timeout
        self.idle_timeout = idle_timeout
        self._sock: socket.socket | None = None
        self._next_id = 0

    def __enter__(self) -> Self:
        self.connect()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def connect(self) -> None:
        if not self.password:
            raise RconError("RCON password is empty")
        try:
            self._sock = socket.create_connection(
                (self.host, self.port), timeout=self.timeout
            )
            self._sock.settimeout(self.timeout)
            self._send(TYPE_AUTH, self.password)
            for _ in range(3):
                packet = read_packet(self._sock)
                if packet.request_id == -1:
                    raise RconError("RCON authentication failed")
                if packet.type == TYPE_RESPONSE:
                    return
            raise RconError("unexpected RCON authentication response")
        except OSError as exc:
            self.close()
            raise RconError(f"cannot connect to RCON {self.host}:{self.port}: {exc}") from exc

    def close(self) -> None:
        sock, self._sock = self._sock, None
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass

    def command(self, command: str) -> str:
        if self._sock is None:
            raise RconError("RCON client is not connected")
        request_id = self._send(TYPE_COMMAND, command)
        first = read_packet(self._sock)
        if first.request_id not in (request_id, -1):
            raise RconError("unexpected RCON response id")
        chunks = [first.payload]
        previous_timeout = self._sock.gettimeout()
        self._sock.settimeout(self.idle_timeout)
        try:
            while True:
                try:
                    packet = read_packet(self._sock)
                except (TimeoutError, RconConnectionClosed):
                    break
                if packet.type != TYPE_RESPONSE:
                    break
                chunks.append(packet.payload)
        finally:
            if self._sock is not None:
                self._sock.settimeout(previous_timeout)
        return "".join(chunks).strip()

    def _send(self, packet_type: int, payload: str) -> int:
        if self._sock is None:
            raise RconError("RCON client is not connected")
        self._next_id += 1
        request_id = self._next_id
        try:
            self._sock.sendall(encode_packet(request_id, packet_type, payload))
        except OSError as exc:
            raise RconError(f"failed to send RCON packet: {exc}") from exc
        return request_id

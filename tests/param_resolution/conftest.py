import socket

import pytest


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    original_connect = socket.socket.connect
    def connect(sock, address):
        # Windows asyncio uses a loopback socket pair internally.
        if isinstance(address, tuple) and address[0] in ("127.0.0.1", "::1"):
            return original_connect(sock, address)
        raise AssertionError("Network access is forbidden in parameter resolution tests")
    def blocked(*args, **kwargs):
        raise AssertionError("Network access is forbidden in parameter resolution tests")
    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)

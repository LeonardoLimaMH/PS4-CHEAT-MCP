import socket

import pytest

from ps4_cheat_mcp import client


def test_local_ips_skips_loopback(monkeypatch):
    """Android resolves the hostname to 127.0.0.1 only, which used to break console discovery."""
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(None, None, None, "", ("127.0.0.1", 0))])
    assert not any(ip.startswith("127.") for ip in client.local_ips())


def test_local_ips_survives_unknown_hostname(monkeypatch):
    def fail(*a, **k):
        raise socket.gaierror("unknown host")
    monkeypatch.setattr(socket, "getaddrinfo", fail)
    client.local_ips()


def test_attach_explains_privileged_port(monkeypatch):
    def deny(self, address):
        raise PermissionError(13, "Permission denied")
    monkeypatch.setattr(client.socket.socket, "bind", deny)
    with pytest.raises(client.PS4Error, match="needs root"):
        client.PS4Client("127.0.0.1").attach(1)

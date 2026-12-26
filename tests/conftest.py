import socket

import pytest
from fake_ps4 import FakePS4

from ps4_cheat_mcp import server


@pytest.fixture
def ps4(monkeypatch, tmp_path):
    fake = FakePS4()
    with socket.create_server(("127.0.0.1", 0)) as s:
        fake.debug_port = s.getsockname()[1]
    monkeypatch.setenv("PS4_MCP_PORT", str(fake.port))
    monkeypatch.setenv("PS4_MCP_DEBUG_PORT", str(fake.debug_port))
    monkeypatch.setenv("PS4_MCP_CHEATS", str(tmp_path / "cheats"))
    yield fake
    server.reset()
    if server.S.client:
        server.S.client.close()
        server.S.client = None
    fake.close()


@pytest.fixture
def game(ps4):
    server.connect("127.0.0.1")
    server.select_game()
    return ps4

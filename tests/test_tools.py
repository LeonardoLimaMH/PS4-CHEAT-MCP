import json
import struct
import time

import pytest
from fake_ps4 import CODE, HEAP
from mcp.server.mcpserver.exceptions import ToolError

from ps4_cheat_mcp import server as s
from ps4_cheat_mcp.client import PS4Client, PS4Error


def test_connect_and_select(ps4):
    assert s.connect("127.0.0.1")["running_games"] == [{"pid": 77, "name": "eboot.bin"}]
    with pytest.raises(ToolError):
        s.select_game(9)  # system process
    r = s.select_game()
    assert r["base"] == hex(CODE) and r["title_id"] == "CUSA00001"


def test_reconnects_after_server_error(ps4):
    c = PS4Client("127.0.0.1", ps4.port)
    with pytest.raises(PS4Error):
        c.maps(12345)
    assert c.version() == "1.3"
    c.close()


def test_write_verify_undo(game):
    at = hex(HEAP + 16)
    game.put(HEAP + 16, struct.pack("<i", 7))
    assert s.write_memory(at, "i32", "999")["held"]
    assert s.read_memory(at, "i32", 1)["values"] == [999]
    with pytest.raises(ToolError, match="refused"):
        s.write_memory(at, "i32", "1", expected_bytes="00 00")
    s.undo_write()
    assert s.read_memory(at, "i32", 1)["values"] == [7]


def test_unmapped_memory_is_refused(game):
    for call in (lambda: s.read_memory("0x10"), lambda: s.write_memory("0x10", "u8", "1"),
                 lambda: s.write_memory(hex(HEAP + (6 << 20) - 2), "u32", "1")):
        with pytest.raises(ToolError, match="not readable"):
            call()


def test_freeze(game):
    at = HEAP + 32
    s.freeze_value(hex(at), "i32", "50")
    game.put(at, struct.pack("<i", 1))
    time.sleep(0.6)
    assert s.read_memory(hex(at), "i32", 1)["values"] == [50]
    assert s.unfreeze() == {"frozen": [], "last_error": ""}


def test_code_tools(game):
    at = CODE + 0x200
    game.put(at, bytes.fromhex("8987 90000000 E8 11223344 4883C408 C3".replace(" ", "")))
    out = s.disassemble(hex(at), 2)
    assert out["base_offset"] == "200" and out["code"][0]["asm"] == "mov dword ptr [rdi + 0x90], eax"
    sig = s.make_signature(hex(at))
    assert sig["unique"] and "?? ?? ?? ??" in sig["signature"]
    assert s.disassemble_bytes("90 90")["code"][1]["asm"] == "nop"
    assert s.find_code_cave(64)["caves"]


def test_watchpoint_finds_instruction(game):
    at = CODE + 0x300
    game.put(at - 16, b"\x90" * 16 + bytes.fromhex("898790000000C3"))
    with pytest.raises(ToolError):
        s.debug_attach(False)
    s.debug_attach(True)
    game.hit_rips = [at + 6, at + 6]
    r = s.find_what_accesses(hex(HEAP + 64), seconds=1)["found"]
    assert r[0]["hits"] == 2 and r[0]["instruction"]["address"] == hex(at)
    assert r[0]["base_offset"] == "300" and r[0]["registers"]["rax"] == hex(1234)
    assert r[0]["xmm_f32"]["xmm1"] == 1.5
    assert game.watch is None and game.resumes == 2
    s.debug_detach()
    assert not s.S.client.debugging


def test_watchpoint_hit_limit_leaves_game_running(game):
    s.debug_attach(True)
    game.hit_rips = [CODE + 0x100] * 10
    s.find_what_accesses(hex(HEAP), seconds=5, max_hits=3)
    assert game.resumes == 3 and game.watch is None


def test_cheat_roundtrip(game, tmp_path):
    at = CODE + 0x400
    off, on = "29 87 90 00 00 00", "90 90 90 90 90 90"
    game.put(at, bytes.fromhex(off))
    patch = [{"address": hex(at), "on": on, "off": off}]
    path = s.save_cheat("01.00", "Vida infinita", patch, "Jogo")["saved"]
    data = json.load(open(path, encoding="utf-8"))
    assert data["mods"][0]["memory"] == [{"offset": "400", "on": "90" * 6, "off": "298790000000"}]
    s.toggle_cheat("01.00", "Vida infinita", True)
    assert game.rw(at, 6) == bytes.fromhex(on)
    s.toggle_cheat("01.00", "Vida infinita", False)
    assert game.rw(at, 6) == bytes.fromhex(off)
    game.put(at, b"\x01" * 6)
    with pytest.raises(ToolError, match="don't match"):
        s.toggle_cheat("01.00", "Vida infinita", True)
    with pytest.raises(ToolError, match="outside the executable"):
        s.save_cheat("01.00", "x", [{"address": hex(HEAP), "on": "00", "off": "00"}])
    with pytest.raises(ToolError):
        s.save_cheat("../../x", "x", patch)


def test_huge_memory_map_is_listed_only_once(game, monkeypatch):
    calls = []
    real = s.S.client.maps
    monkeypatch.setattr(s.S.client, "maps", lambda pid: calls.append(pid) or real(pid))
    monkeypatch.setattr(s, "MANY_REGIONS", 0)
    s.memory_map()
    s.memory_map()
    assert not calls

import struct

import numpy as np
import pytest
from fake_ps4 import CODE, DATA, HEAP
from mcp.server.mcpserver.exceptions import ToolError

from ps4_cheat_mcp import scanner, server as s
from ps4_cheat_mcp.client import Region


def test_exact_scan_narrows_across_chunks(game):
    hp, other = HEAP + 0x100, HEAP + (5 << 20)
    for a in (hp, other):
        game.put(a, struct.pack("<i", 1337))
    r = s.scan_start("i32", value=1337)
    assert [x["address"] for x in r["results"]] == [hex(hp), hex(other)]
    game.put(hp, struct.pack("<i", 1300))
    r = s.scan_next("decreased_by", 37)
    assert r["results"] == [{"address": hex(hp), "value": 1300}]


def test_unknown_float_scan(game):
    at = HEAP + 0x2468
    game.put(at, struct.pack("<f", 80.5))
    assert "results" not in s.scan_start("f32", "unknown")
    game.put(at, struct.pack("<f", 60.25))
    r = s.scan_next("decreased")
    assert r["results"] == [{"address": hex(at), "value": 60.25}]
    assert s.scan_next("unchanged")["matches"] == 1
    assert s.scan_next("equal", 60.25)["matches"] == 1


def test_scan_errors_keep_results(game):
    game.put(HEAP, struct.pack("<i", 555))
    s.scan_start("i32", value=555)
    with pytest.raises(ToolError):
        s.scan_next("equal")
    with pytest.raises(ToolError):
        s.scan_start("u8", value=300)
    with pytest.raises(ToolError):
        s.scan_start("i32", value=1, max_mb=1)
    assert s.scan_status()["matches"] == 1


@pytest.mark.parametrize("op,value,value2,expected", [
    ("not_equal", 5, None, [1, 9]), ("greater", 5, None, [9]), ("less", 5, None, [1]),
    ("between", 1, 5, [1, 5]), ("changed", None, None, [1, 9]), ("unchanged", None, None, [5]),
    ("increased", None, None, [9]), ("increased_by", 4, None, [9]), ("decreased", None, None, [1])])
def test_comparisons(op, value, value2, expected):
    t = np.dtype("<i4")
    new, old = np.array([1, 5, 9], t), np.array([5, 5, 5], t)
    assert new[scanner.compare(op, new, old, t, value, value2)].tolist() == expected


def test_pattern_across_chunk_boundary(game):
    at = HEAP + (4 << 20) - 2
    game.put(at, bytes.fromhex("DEADBEEF"))
    assert s.find_pattern("DE AD ?? EF", "data")["matches"] == [hex(at)]


def test_pointers_and_references(game):
    target = HEAP + 0x500
    game.put(DATA + 0x40, struct.pack("<Q", target - 0x20))
    assert s.find_pointers(hex(target))["pointers"] == [
        {"address": hex(DATA + 0x40), "offset_to_target": "0x20", "static": True}]
    at = CODE + 0x101
    game.put(at, b"\x48\x8b\x05" + struct.pack("<i", DATA + 0x40 - (at + 7)))
    refs = s.find_code_references(hex(DATA + 0x40))["references"]
    assert hex(at) in [r["address"] for r in refs]


def test_adjacent_regions_are_merged_and_large_ones_can_be_skipped(game):
    R = scanner.Region
    merged = scanner.merge([R("b", 0x2000, 0x3000, 0, 3), R("a", 0x1000, 0x2000, 0, 3), R("c", 0x5000, 0x6000, 0, 3)])
    assert [(r.start, r.end) for r in merged] == [(0x1000, 0x3000), (0x5000, 0x6000)]
    for a in (DATA + 8, HEAP + 8):
        game.put(a, struct.pack("<i", 777))
    r = s.scan_start("i32", value=777, max_region_kb=256)
    assert [x["address"] for x in r["results"]] == [hex(DATA + 8)]


def test_data_regions_skip_gpu_memory():
    regions = [Region("", 0x1000, 0x2000, 0, 0x3), Region("", 0x2000, 0x3000, 0, 0x33),
               Region("", 0x3000, 0x4000, 0, 0x13)]
    assert [r.start for r in scanner.data_regions(regions)] == [0x1000]
    assert len(scanner.data_regions(regions, include_all=True)) == 3

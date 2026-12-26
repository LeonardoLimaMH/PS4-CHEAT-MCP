"""Starts the real server process and talks MCP to it over stdio."""
import asyncio
import os
import struct
import sys

from fake_ps4 import HEAP
from mcp import ClientSession, StdioServerParameters, stdio_client


def test_stdio_end_to_end(ps4):
    ps4.put(HEAP + 8, struct.pack("<i", 4242))

    async def run():
        params = StdioServerParameters(command=sys.executable, args=["-m", "ps4_cheat_mcp.server"],
                                       env=dict(os.environ))
        async with stdio_client(params) as (r, w), ClientSession(r, w) as c:
            await c.initialize()
            tools = {t.name for t in (await c.list_tools()).tools}
            assert {"connect", "scan_start", "write_memory", "save_cheat"} <= tools
            for name, args in (("connect", {"ip": "127.0.0.1"}), ("select_game", {}),
                               ("scan_start", {"type": "i32", "value": 4242})):
                result = await c.call_tool(name, args)
                assert "4242" in str(result.content) or name != "scan_start"
                assert "Error" not in str(result.content), result
            assert hex(HEAP + 8) in str(result.content)
            bad = await c.call_tool("read_memory", {"address": "0x10"})
            assert "not readable" in str(bad.content)
    asyncio.run(asyncio.wait_for(run(), 40))

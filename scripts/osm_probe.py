import os, asyncio, sys, _env
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
async def main():
    p = StdioServerParameters(command="uvx", args=["--with", "mcp<2", "osm-mcp-server"])
    async with stdio_client(p) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            for a in ["600116, Porur, Chennai, India", "Porur, Chennai", "600116 India"]:
                res = await s.call_tool("geocode_address", {"address": a})
                print(repr(a), "->", repr(res)[:700])
asyncio.run(main())

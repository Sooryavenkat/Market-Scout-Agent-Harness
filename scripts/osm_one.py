import os, sys, asyncio, json, _env
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
async def main():
    p = StdioServerParameters(command=os.environ["OSM_MCP_COMMAND"], args=os.environ["OSM_MCP_ARGS"].split())
    async with stdio_client(p) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            res = await s.call_tool(sys.argv[1], json.loads(sys.argv[2]))
            print("RESULT", res.isError, str(res.content)[:600])
asyncio.run(main())

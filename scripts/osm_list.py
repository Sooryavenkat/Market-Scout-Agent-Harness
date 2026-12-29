import os, asyncio, json, _env
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
async def main():
    p = StdioServerParameters(command=os.environ["OSM_MCP_COMMAND"], args=["--with","mcp<2","osm-mcp-server"])
    async with stdio_client(p) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            t = await s.list_tools()
            for x in t.tools:
                print(x.name, json.dumps(x.inputSchema.get("properties", {}) and {k: v.get("type") for k, v in x.inputSchema["properties"].items()}), x.inputSchema.get("required"))
asyncio.run(main())

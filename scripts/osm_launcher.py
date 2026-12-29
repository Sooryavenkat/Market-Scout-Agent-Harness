"""Start osm-mcp-server with Overpass calls redirected to mirrors.

The server hardcodes https://overpass-api.de, which is unreachable on some networks and has no
setting to change it. This wrapper rewrites that host to a mirror, and on 429/5xx/connection
errors backs off and rotates to the next mirror. Override the list with OVERPASS_HOSTS (comma-separated).
"""
import asyncio
import os
import aiohttp

_HOSTS = [h.strip() for h in os.environ.get("OVERPASS_HOSTS", "overpass.kumi.systems,overpass.private.coffee").split(",") if h.strip()]
_RETRY_STATUS = {429, 502, 503, 504}
_ATTEMPTS = 6
_orig = aiohttp.ClientSession._request

async def _request(self, method, str_or_url, **kw):
    url = str(str_or_url)
    if "overpass-api.de" not in url:
        return await _orig(self, method, str_or_url, **kw)
    last_exc = None
    for i in range(_ATTEMPTS):
        host = _HOSTS[i % len(_HOSTS)]
        try:
            resp = await _orig(self, method, url.replace("overpass-api.de", host), **kw)
            if resp.status not in _RETRY_STATUS:
                return resp
            resp.release()
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            last_exc = e
        await asyncio.sleep(min(5 * (i + 1), 20))
    if last_exc:
        raise last_exc
    return await _orig(self, method, url.replace("overpass-api.de", _HOSTS[0]), **kw)

aiohttp.ClientSession._request = _request

from osm_mcp_server import main
main()

import asyncio
from contextlib import asynccontextmanager

import aiohttp

_session = None
_session_loop = None


@asynccontextmanager
async def http_session():
    global _session, _session_loop
    loop = asyncio.get_running_loop()
    if _session is None or _session.closed or _session_loop is not loop:
        _session = aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(limit=200, ttl_dns_cache=300, keepalive_timeout=30),
            cookie_jar=aiohttp.DummyCookieJar(),
        )
        _session_loop = loop
    yield _session


async def close_http_session():
    if _session is not None and not _session.closed:
        await _session.close()

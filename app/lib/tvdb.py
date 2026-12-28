import asyncio
import re

import aiohttp
from quart import current_app

from ..extensions import cache
from ..version import USER_AGENT
from .http import http_session

_API = 'https://api4.thetvdb.com/v4'
_TIMEOUT = aiohttp.ClientTimeout(total=5)
_KINDS = {'movie': 'movies', 'series': 'series'}
_CONTENT_ID = re.compile(r'tvdb:(\d+)((?::\d+)*)')
_IMDB_ID = re.compile(r'tt\d+')
_TOKEN_KEY = 'tvdb:token'
_TOKEN_TTL = 20 * 86400
_FOUND_TTL = 30 * 86400
_MISSING_TTL = 86400
_ERROR_TTL = 300


async def _login():
    async with http_session() as session:
        async with session.post(f'{_API}/login', json={'apikey': current_app.config['TVDB_API_KEY']},
                                headers={'User-Agent': USER_AGENT}, timeout=_TIMEOUT) as response:
            response.raise_for_status()
            token = (await response.json())['data']['token']
    await cache.set(_TOKEN_KEY, token, timeout=_TOKEN_TTL)
    return token


async def _get(path):
    token = await cache.get(_TOKEN_KEY)
    fresh = token is None
    if fresh:
        token = await _login()
    while True:
        async with http_session() as session:
            async with session.get(f'{_API}{path}', timeout=_TIMEOUT,
                                   headers={'User-Agent': USER_AGENT, 'Authorization': f'Bearer {token}'}) as response:
                if response.status in (400, 404):
                    return {}
                if response.status != 401 or fresh:
                    response.raise_for_status()
                    return (await response.json()).get('data') or {}
        token, fresh = await _login(), True


async def _find_imdb_id(kind, tvdb_id):
    record = await _get(f'/{kind}/{tvdb_id}/extended?short=true')
    for remote in record.get('remoteIds') or []:
        if remote.get('sourceName') == 'IMDB' and _IMDB_ID.fullmatch(remote.get('id') or ''):
            return remote['id']
    return ''


async def to_imdb_content_id(content_id, content_type):
    match = _CONTENT_ID.fullmatch(content_id or '')
    kind = _KINDS.get(content_type)
    if not match or not kind or not current_app.config.get('TVDB_API_KEY'):
        return content_id
    tvdb_id, numbers = match.groups()
    cache_key = f'tvdb:imdb:{kind}:{tvdb_id}'
    imdb_id = await cache.get(cache_key)
    if imdb_id is None:
        try:
            imdb_id = await _find_imdb_id(kind, tvdb_id)
            ttl = _FOUND_TTL if imdb_id else _MISSING_TTL
        except (aiohttp.ClientError, asyncio.TimeoutError, KeyError, TypeError, ValueError) as error:
            current_app.logger.warning(f'TVDB lookup failed for {content_id}: {type(error).__name__}: {error}')
            imdb_id, ttl = '', _ERROR_TTL
        await cache.set(cache_key, imdb_id, timeout=ttl)
    return f'{imdb_id}{numbers}' if imdb_id else content_id

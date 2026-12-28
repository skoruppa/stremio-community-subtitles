import asyncio
import re

import aiohttp
from quart import current_app
from sqlalchemy import select

from ..extensions import async_session_maker, cache
from ..models import Subtitle, UserSubtitleSelection
from ..version import USER_AGENT
from .anime_episodes import linked_content_ids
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
_STORED_KEY = 'tvdb:stored'
_STORED_TTL = 3600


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


async def _stored_tvdb_ids():
    stored = await cache.get(_STORED_KEY)
    if stored is None:
        content_ids = set()
        async with async_session_maker() as session:
            for model in (Subtitle, UserSubtitleSelection):
                content_ids.update((await session.execute(
                    select(model.content_id).where(model.content_id.like('tvdb:%')).distinct()
                )).scalars())
        titles = {}
        for content_id in content_ids:
            titles.setdefault(':'.join(content_id.split(':')[:2]), 'series' if content_id.count(':') > 1 else 'movie')
        stored = {}
        for title, content_type in sorted(titles.items()):
            stored.setdefault(await to_imdb_content_id(title, content_type), []).append(title)
        await cache.set(_STORED_KEY, stored, timeout=_STORED_TTL)
    return stored


async def stored_content_ids(content_id):
    content_ids = await linked_content_ids(content_id)
    if current_app.config.get('TVDB_API_KEY'):
        for imdb_id, *numbers in [linked.split(':') for linked in content_ids if linked.startswith('tt')]:
            titles = (await _stored_tvdb_ids()).get(imdb_id, [])
            content_ids += [':'.join((title, *numbers)) for title in titles]
    return content_ids

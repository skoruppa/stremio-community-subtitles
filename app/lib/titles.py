import asyncio
import re
import unicodedata
from itertools import zip_longest
from urllib.parse import quote

import aiohttp
from quart import current_app
from yarl import URL

from ..extensions import cache
from ..version import USER_AGENT
from .http import http_session
from .metadata import get_metadata

_CINEMETA = 'https://v3-cinemeta.strem.io'
_KITSU = 'https://kitsu.io/api/edge/anime'
_KITSU_FIELDS = 'canonicalTitle,titles,abbreviatedTitles,startDate,episodeCount,subtype,posterImage'
_TIMEOUT = aiohttp.ClientTimeout(total=6)
_SEARCH_TTL = 86400
_TITLE_TTL = 21600
_PER_KIND = 8

_TITLE_ID = re.compile(r'(?:tt\d+|(?:kitsu|mal):\d+)')
_IMDB_REFERENCE = re.compile(r'(?<![a-z0-9])(tt\d{5,})(?::(\d{1,4}):(\d{1,4}))?', re.IGNORECASE)
_ANIME_REFERENCE = re.compile(r'(?<![a-z0-9])(kitsu|mal):(\d+)(?::(\d{1,4}))?', re.IGNORECASE)
_KITSU_LINK = re.compile(r'kitsu\.(?:io|app)/(?:explore/)?anime/([\w-]+)', re.IGNORECASE)
_MAL_LINK = re.compile(r'myanimelist\.net/anime/(\d+)', re.IGNORECASE)
_GENERIC_EPISODE = re.compile(r'episode \d+', re.IGNORECASE)


def is_title_id(value):
    return bool(value) and _TITLE_ID.fullmatch(value) is not None


def split_content_id(content_id):
    parts = (content_id or '').split(':')
    title_id = parts[0] if parts[0].startswith('tt') else ':'.join(parts[:2])
    numbers = parts[1:] if parts[0].startswith('tt') else parts[2:]
    if not is_title_id(title_id) or not all(n.isdigit() for n in numbers):
        return None
    numbers = [int(n) for n in numbers]
    if not numbers:
        return title_id, None, None
    if title_id.startswith('tt'):
        if len(numbers) > 2:
            return None
        season, episode = numbers if len(numbers) == 2 else (1, numbers[0])
        return title_id, season, episode
    return (title_id, None, numbers[0]) if len(numbers) == 1 else None


def build_content_id(title_id, content_type, season=None, episode=None):
    if content_type == 'movie':
        return title_id
    if title_id.startswith('tt'):
        return f'{title_id}:{season}:{episode}'
    return f'{title_id}:{episode}'


def _words(text):
    text = unicodedata.normalize('NFKD', text or '').casefold()
    return re.findall(r'\w+', ''.join(c for c in text if not unicodedata.combining(c)))


async def _get_json(url, params=None):
    async with http_session() as session:
        async with session.get(url, params=params, headers={'User-Agent': USER_AGENT}, timeout=_TIMEOUT) as response:
            if response.status == 404:
                return {}
            response.raise_for_status()
            return await response.json(content_type=None) or {}


def _from_cinemeta(meta, content_type):
    return {
        'id': meta.get('imdb_id') or meta['id'],
        'type': content_type,
        'kind': content_type,
        'name': meta.get('name') or meta['id'],
        'alt': None,
        'year': (meta.get('releaseInfo') or '').replace('\u2013', '-').strip('-') or None,
        'poster': meta.get('poster') or None,
        'seasons': None,
        'episodes': None,
    }


def _from_kitsu(anime):
    attributes = anime['attributes']
    titles = attributes.get('titles') or {}
    name = attributes.get('canonicalTitle') or titles.get('en') or titles.get('en_jp') or f"kitsu:{anime['id']}"
    english = titles.get('en') or titles.get('en_us')
    is_movie = attributes.get('subtype') == 'movie'
    return {
        'id': f"kitsu:{anime['id']}",
        'type': 'movie' if is_movie else 'series',
        'kind': 'anime',
        'name': name,
        'alt': english if english and _words(english) != _words(name) else None,
        'year': (attributes.get('startDate') or '')[:4] or None,
        'poster': (attributes.get('posterImage') or {}).get('small'),
        'seasons': None,
        'episodes': None if is_movie else attributes.get('episodeCount'),
    }


async def _search_cinemeta(content_type, query):
    url = URL(f"{_CINEMETA}/catalog/{content_type}/top/search={quote(query, safe='')}.json", encoded=True)
    metas = (await _get_json(url)).get('metas') or []
    return [_from_cinemeta(m, content_type) for m in metas if is_title_id(m.get('imdb_id') or m.get('id'))][:_PER_KIND]


async def _search_kitsu(query):
    data = await _get_json(_KITSU, {'filter[text]': query, 'page[limit]': '15', 'fields[anime]': _KITSU_FIELDS})
    wanted = _words(query)
    found = []
    for anime in data.get('data') or []:
        attributes = anime['attributes']
        names = [attributes.get('canonicalTitle'), *(attributes.get('titles') or {}).values(),
                 *(attributes.get('abbreviatedTitles') or [])]
        if any(all(any(have.startswith(word) for have in _words(name)) for word in wanted) for name in names if name):
            found.append(_from_kitsu(anime))
    return found[:_PER_KIND]


async def _find_reference(query):
    match = _KITSU_LINK.search(query)
    if match:
        slug = match.group(1)
        if slug.isdigit():
            return f'kitsu:{slug}', None, None
        found = (await _get_json(_KITSU, {'filter[slug]': slug, 'fields[anime]': 'slug'})).get('data')
        return (f"kitsu:{found[0]['id']}", None, None) if found else None
    match = _MAL_LINK.search(query)
    if match:
        return f'mal:{match.group(1)}', None, None
    match = _ANIME_REFERENCE.search(query)
    if match:
        return f'{match.group(1).lower()}:{match.group(2)}', None, int(match.group(3)) if match.group(3) else None
    match = _IMDB_REFERENCE.search(query)
    if match:
        return match.group(1).lower(), *(int(n) if n else None for n in match.groups()[1:])
    return None


def _result_rank(title, wanted):
    names = _words(title['name']), _words(title['alt'])
    if wanted in names:
        return 0
    loose_anime = title['kind'] == 'anime' and not any(name[:len(wanted)] == wanted for name in names)
    return 2 if loose_anime else 1


async def search_titles(query):
    query = ' '.join(query.split())
    reference = await _find_reference(query)
    if reference:
        title_id, season, episode = reference
        titles = await get_titles(title_id)
        return {'results': titles, 'season': season, 'episode': episode}

    cache_key = f'titles:search:{query.casefold()}'
    results = await cache.get(cache_key)
    if results is None:
        groups = await asyncio.gather(
            _search_cinemeta('movie', query), _search_cinemeta('series', query), _search_kitsu(query),
            return_exceptions=True
        )
        failed = [g for g in groups if isinstance(g, BaseException)]
        for error in failed:
            current_app.logger.warning(f'Title search failed: {type(error).__name__}: {error}')
        if len(failed) == len(groups):
            raise failed[0]
        groups = [g for g in groups if not isinstance(g, BaseException)]
        results = [title for row in zip_longest(*groups) for title in row if title]
        results.sort(key=lambda title: _result_rank(title, _words(query)))
        if not failed:
            await cache.set(cache_key, results, timeout=_SEARCH_TTL)
    return {'results': results, 'season': None, 'episode': None}


async def _cinemeta_title(content_type, title_id):
    meta = (await _get_json(f'{_CINEMETA}/meta/{content_type}/{title_id}.json')).get('meta')
    if not meta or not meta.get('name'):
        return None
    title = _from_cinemeta({**meta, 'imdb_id': title_id}, content_type)
    if content_type == 'series':
        seasons = {}
        for video in meta.get('videos') or []:
            season, episode = video.get('season'), video.get('episode') or video.get('number')
            if season is None or not episode:
                continue
            name = video.get('name') or video.get('title') or ''
            seasons.setdefault(int(season), {})[int(episode)] = '' if _GENERIC_EPISODE.fullmatch(name) else name
        title['seasons'] = [
            {'number': season, 'episodes': sorted(episodes.items())}
            for season, episodes in sorted(seasons.items(), key=lambda s: (s[0] == 0, s[0]))
        ]
    return title


async def _metadata_title(content_type, title_id):
    meta = await get_metadata(title_id, content_type)
    if not meta or not meta.get('title'):
        return None
    return {
        'id': title_id,
        'type': content_type,
        'kind': content_type if title_id.startswith('tt') else 'anime',
        'name': meta['title'],
        'alt': None,
        'year': str(meta['year']) if meta.get('year') else None,
        'poster': meta.get('poster_url'),
        'seasons': None,
        'episodes': None,
    }


def _bare_title(content_type, title_id):
    return {
        'id': title_id, 'type': content_type, 'kind': content_type if title_id.startswith('tt') else 'anime',
        'name': title_id, 'alt': None, 'year': None, 'poster': None, 'seasons': None, 'episodes': None,
    }


async def get_titles(title_id, content_type=None):
    cache_key = f"titles:title:{title_id}:{content_type or ''}"
    cached = await cache.get(cache_key)
    if cached is not None:
        return cached

    types = [content_type] if content_type else ['series', 'movie']
    if title_id.startswith('kitsu:'):
        lookups = [_kitsu_title(title_id)]
    elif title_id.startswith('mal:'):
        types = [content_type or 'series']
        lookups = [_metadata_title(types[0], title_id)]
    else:
        lookups = [_cinemeta_title(t, title_id) for t in types]
    found = await asyncio.gather(*lookups, return_exceptions=True)
    titles = [t for t in found if t and not isinstance(t, BaseException)]
    titles = [t for t in titles if t['seasons']] or titles
    if not titles and title_id.startswith('tt'):
        found = await asyncio.gather(*[_metadata_title(t, title_id) for t in types], return_exceptions=True)
        titles = [t for t in found if t and not isinstance(t, BaseException)]
    if not titles:
        return [_bare_title(t, title_id) for t in types]
    await cache.set(cache_key, titles, timeout=_TITLE_TTL)
    return titles


async def _kitsu_title(title_id):
    anime = (await _get_json(f"{_KITSU}/{title_id.split(':')[1]}", {'fields[anime]': _KITSU_FIELDS})).get('data')
    return _from_kitsu(anime) if anime else None

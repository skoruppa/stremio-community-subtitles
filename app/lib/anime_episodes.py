import asyncio

import aiohttp
from quart import current_app

from ..extensions import cache
from ..version import USER_AGENT, VERSION
from .anime_mapping import anime_for_content_id, anime_for_imdb, mapping_for_content_id, to_provider_episode
from .http import http_session

_SIMKL_API = 'https://api.simkl.com'
_TMDB_API = 'https://api.themoviedb.org/3'
_OPENSUBTITLES_API = 'https://api.opensubtitles.com/api/v1'
_TIMEOUT = aiohttp.ClientTimeout(total=3)
_EPISODES_TTL = 86400
_SEASONS_TTL = 7 * 86400
_ERROR_TTL = 300
_PAUSE = 60
_AIR_DATE_ORDER = 1
_MAX_TITLES = 4
_MAX_ORDERS = 4
_SHORTEST_SPLIT_SEASON = 13


async def _get(url, params=None, headers=None):
    async with http_session() as session:
        async with session.get(url, params=params, timeout=_TIMEOUT,
                               headers={'User-Agent': USER_AGENT, **(headers or {})}) as response:
            if response.status == 404:
                return {}
            response.raise_for_status()
            return await response.json()


async def _remembered(key, ttl, load):
    value = await cache.get(key)
    if value is None:
        paused = f"{key.split(':')[0]}:paused"
        if await cache.get(paused):
            return []
        try:
            value = await load()
        except (aiohttp.ClientError, asyncio.TimeoutError, AttributeError, KeyError, TypeError, ValueError) as error:
            current_app.logger.warning(f'Lookup of {key} failed: {type(error).__name__} {getattr(error, "status", "")}')
            value, ttl = [], _ERROR_TTL
            if isinstance(error, (aiohttp.ClientConnectionError, asyncio.TimeoutError)):
                await cache.set(paused, True, timeout=_PAUSE)
        await cache.set(key, value, timeout=ttl)
    return value


async def _tvdb_numbers(anime):
    simkl_id, client_id = anime['simkl_id'], current_app.config.get('SIMKL_CLIENT_ID')
    if not simkl_id or not client_id:
        return []

    async def load():
        episodes = await _get(f'{_SIMKL_API}/anime/episodes/{simkl_id}', {
            'client_id': client_id, 'app-name': 'stremio-community-subtitles', 'app-version': VERSION})
        return [
            [entry['episode'], entry['tvdb']['season'], entry['tvdb']['episode']]
            for entry in episodes or []
            if entry.get('type') == 'episode' and entry.get('episode')
            and (entry.get('tvdb') or {}).get('season') and entry['tvdb'].get('episode')
        ]

    return await _remembered(f'simkl:episodes:{simkl_id}', _EPISODES_TTL, load)


def _only_one(matches):
    if len(matches) > 1:
        matches = [(anime, own) for anime, own in matches if anime['type'] == 'TV']
    return matches[0] if len(matches) == 1 else (None, None)


def _anime_at(titles, season, episode):
    fitting = [title for title in titles
               if (1 if title['season'] is None else title['season']) == season and title['episode_offset'] < episode]
    latest = max((title['episode_offset'] for title in fitting), default=0)
    return _only_one([(title, episode - latest) for title in fitting if title['episode_offset'] == latest])


async def _anime_by_tvdb(titles, season, episode):
    likely = sorted(
        (title for title in titles if title['season'] is None or 0 < title['season'] <= season),
        key=lambda title: (title['season'] or 0, title['episode_offset']), reverse=True)[:_MAX_TITLES]
    numbers = await asyncio.gather(*(_tvdb_numbers(title) for title in likely))
    return _only_one([(title, own) for title, episodes in zip(likely, numbers)
                      for own, *tvdb in episodes if tvdb == [season, episode]])


async def _opensubtitles_seasons(imdb_id):
    found = await _get(f'{_OPENSUBTITLES_API}/features', {'imdb_id': imdb_id.removeprefix('tt')},
                       {'Api-Key': current_app.config['OPENSUBTITLES_API_KEY']})
    for feature in found.get('data') or []:
        if feature['attributes'].get('feature_type') == 'Tvshow':
            return {season['season_number']: len(season['episodes'])
                    for season in feature['attributes'].get('seasons') or [] if season['season_number']}
    return {}


async def _tmdb_orders(tmdb_id):
    key = {'api_key': current_app.config['TMDB_KEY']}
    show = await _get(f'{_TMDB_API}/tv/{tmdb_id}', {**key, 'append_to_response': 'episode_groups'})
    yield {season['season_number']: season['episode_count'] for season in show.get('seasons') or []}
    groups = [group for group in (show.get('episode_groups') or {}).get('results') or []
              if group['type'] == _AIR_DATE_ORDER and group['group_count'] > 1]
    for group in groups[:_MAX_ORDERS]:
        details = await _get(f"{_TMDB_API}/tv/episode_group/{group['id']}", key)
        yield {season['order']: len(season['episodes']) for season in details.get('groups') or []}


def _same_seasons(order, expected):
    last = max(order, default=0)
    return (last > 1 and expected.get(last)
            and all(abs(order.get(season, 0) - expected.get(season, 0)) <= 1 for season in range(1, last)))


async def _season_lengths(anime):
    tmdb_id = anime['tmdb_id']
    if not tmdb_id or not current_app.config.get('TMDB_KEY') or not current_app.config.get('OPENSUBTITLES_API_KEY'):
        return []

    async def load():
        expected = await _opensubtitles_seasons(anime['imdb_id'])
        if len(expected) > 1:
            async for order in _tmdb_orders(tmdb_id):
                if _same_seasons(order, expected):
                    return [order[season] for season in range(1, max(order) + 1)]
        return []

    return await _remembered(f"anime:seasons:{anime['imdb_id']}", _SEASONS_TTL, load)


async def _in_seasons(anime, episode):
    if episode <= _SHORTEST_SPLIT_SEASON:
        return None
    for season, length in enumerate(await _season_lengths(anime), 1):
        if episode <= length:
            return season, episode
        episode -= length
    return None


async def _tvdb_numbering(anime, own):
    for number, season, episode in await _tvdb_numbers(anime):
        if number == own:
            return season, episode
    return None


async def _imdb_numbering(anime, own):
    if anime['season'] == 0:
        return None
    expected = (anime['season'] or 1, to_provider_episode(anime, own))
    found = await _tvdb_numbering(anime, own)
    if found:
        return found if found == expected or found[0] > expected[0] else None
    return expected if _anime_at(anime_for_imdb(anime['imdb_id']), *expected) == (anime, own) else None


async def _anime_by_imdb(imdb_id, season, episode):
    titles = anime_for_imdb(imdb_id)
    for anime, own in (await _anime_by_tvdb(titles, season, episode), _anime_at(titles, season, episode)):
        if anime and await _imdb_numbering(anime, own) == (season, episode):
            return anime, own
    return None, None


async def other_numberings(imdb_id, season, episode):
    titles = anime_for_imdb(imdb_id)
    if not titles or not season or not episode:
        return []
    anime, own = _anime_at(titles, season, episode)
    if anime:
        found = await _tvdb_numbering(anime, own)
        if found and found[0] > season:
            return [found]
        found = await _in_seasons(anime, episode) if season == 1 else None
        return [found] if found and found[0] > season else []
    anime, own = await _anime_by_imdb(imdb_id, season, episode)
    return [(anime['season'] or 1, to_provider_episode(anime, own))] if anime else []


async def archive_numbering(content_id, season, episode):
    anime = mapping_for_content_id(content_id)
    if anime and episode:
        season, episode = anime['season'] or 1, to_provider_episode(anime, episode)
    imdb_id = anime['imdb_id'] if anime else content_id.split(':')[0]
    return {'season': season, 'episode': episode, 'other_numberings': await other_numberings(imdb_id, season, episode)}


def _is_only_movie(anime):
    return anime['type'] == 'MOVIE' and len(anime_for_imdb(anime['imdb_id'])) == 1


async def linked_content_ids(content_id):
    source, *numbers = content_id.split(':')
    if not all(number.isdigit() for number in numbers):
        return [content_id]
    numbers = [int(number) for number in numbers]
    linked = []
    if source.startswith('tt'):
        titles = anime_for_imdb(source)
        anime, own = None, None
        if titles and len(numbers) == 2:
            anime, own = await _anime_by_imdb(source, *numbers)
        elif titles and not numbers and _is_only_movie(titles[0]):
            anime = titles[0]
    else:
        anime = anime_for_content_id(content_id)
        own = numbers[1] if len(numbers) == 2 else None
        if anime and anime['imdb_id']:
            if own:
                numbering = await _imdb_numbering(anime, own)
                if numbering and await _anime_by_imdb(anime['imdb_id'], *numbering) == (anime, own):
                    linked.append(':'.join(map(str, (anime['imdb_id'], *numbering))))
            elif _is_only_movie(anime):
                linked.append(anime['imdb_id'])
    if anime:
        suffix = f':{own}' if own else ''
        linked += [f"{name}:{anime[f'{name}_id']}{suffix}" for name in ('kitsu', 'mal') if anime[f'{name}_id']]
    return [content_id, *(linked_id for linked_id in linked if linked_id != content_id)]

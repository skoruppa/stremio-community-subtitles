import themoviedb
from .kitsu import Client as KitsuClient
from .kitsu.models import Title as KitsuTitle
import asyncio
import re
from quart import current_app
from pyMALv2.auth import Authorization
from pyMALv2.services.anime_service.anime_service import AnimeService

from ..extensions import cache

tmdb_api = themoviedb.tmdb.TMDb()


def _without_key(error):
    return re.sub(r'(api_key=)[^&\s]+', r'\1***', str(error))


def _get_tmdb_metadata(content_id, content_type):
    """
    Fetches metadata from TMDB based on IMDb ID extracted from content_id.
    Handles movies (tt...) and series (tt...:s:e or tt...:s).
    Returns a dictionary with 'title', 'poster_url', 'year', 'season', 'episode', 'id', 'id_type',
    or None if not found/not IMDb/API key missing.
    """
    tmdb_key = current_app.config.get('TMDB_KEY')
    if not tmdb_key or 'YOUR_TMDB_API_KEY' in tmdb_key:
        current_app.logger.warning("TMDB API Key not configured.")
        return None

    if not content_id or not content_id.startswith('tt'):
        current_app.logger.info(f"Content ID {content_id} is not an IMDb ID. Skipping TMDB lookup.")
        return None

    tmdb_api.key = tmdb_key
    tmdb_api.language = 'en'
    tmdb_api.adult = False

    parts = content_id.split(':')
    imdb_id = parts[0]
    season_num = None
    episode_num = None
    metadata = {
        'title': None,
        'poster_url': None,
        'year': None,
        'season': None,
        'episode': None,
        'id': imdb_id,
        'id_type': 'imdb',
        'tmdb_id': None
    }

    try:
        find_results = tmdb_api.find().by_imdb(imdb_id)

        if content_type == 'movie' and find_results.movie_results:
            movie_info = find_results.movie_results[0]
            metadata['title'] = movie_info.title
            metadata['tmdb_id'] = movie_info.id
            if movie_info.release_date and hasattr(movie_info.release_date, 'year'):
                metadata['year'] = movie_info.release_date.year
            if movie_info.poster_url():
                metadata['poster_url'] = movie_info.poster_url()
            return metadata

        elif content_type == 'series' and find_results.tv_results:
            series_info = find_results.tv_results[0]
            metadata['title'] = series_info.name
            metadata['tmdb_id'] = series_info.id
            if series_info.first_air_date and hasattr(series_info.first_air_date, 'year'):
                metadata['year'] = series_info.first_air_date.year
            if series_info.poster_url():
                metadata['poster_url'] = series_info.poster_url()

            if len(parts) >= 2:
                try:
                    season_num = int(parts[1])
                except ValueError:
                    pass
            if len(parts) == 3:
                try:
                    episode_num = int(parts[2])
                except ValueError:
                    pass
            elif len(parts) == 2:
                season_num = 1
                episode_num = int(parts[1])

            metadata['season'] = season_num
            metadata['episode'] = episode_num

            if season_num is not None and episode_num is not None and series_info.id:
                try:
                    tmdb_series_id = series_info.id
                    episode_info = tmdb_api.episode(tmdb_series_id, season_num, episode_num).details()
                    episode_title = episode_info.name
                    if episode_title:
                        metadata['title'] = f"{metadata['title']} S{season_num:02d}E{episode_num:02d} - {episode_title}"
                except Exception as ep_e:
                    current_app.logger.warning(
                        f"Could not fetch TMDB episode info for {imdb_id} S{season_num}E{episode_num}: {_without_key(ep_e)}")

            return metadata

        else:
            current_app.logger.warning(f"TMDB Find found no matching {content_type} for IMDb ID: {imdb_id}")
            return None

    except Exception as e:
        current_app.logger.error(f"Error fetching TMDB metadata for {content_id}: {_without_key(e)}")
        return None


async def _get_kitsu_metadata(content_id):
    """
    Fetches metadata from Kitsu based on Kitsu ID extracted from content_id.
    Handles anime (kitsu:ID) and specific episodes (kitsu:ID:EPISODE_NUM).
    Returns a dictionary with 'title', 'poster_url', 'year', 'season', 'episode', 'id', 'id_type',
    or None if not found/API error.
    """

    if not content_id or not content_id.startswith('kitsu:'):
        current_app.logger.info(f"Content ID {content_id} is not a Kitsu ID. Skipping Kitsu lookup.")
        return None

    parts = content_id.split(':')
    if len(parts) < 2:
        current_app.logger.warning(f"Invalid Kitsu ID format: {content_id}")
        return None

    try:
        kitsu_anime_id = parts[1]
        episode_num_str = parts[2] if len(parts) > 2 else None
        episode_num = int(episode_num_str) if episode_num_str and episode_num_str.isdigit() else None
    except ValueError:
        current_app.logger.warning(f"Invalid episode number in Kitsu ID: {content_id}")
        return None

    metadata = {
        'title': None,
        'poster_url': None,
        'year': None,
        'season': None,
        'episode': None,
        'id': kitsu_anime_id,
        'id_type': 'kitsu'
    }

    client = None
    try:
        client = KitsuClient()
        anime = await client.get_anime(kitsu_anime_id)

        if not anime:
            current_app.logger.warning(f"Kitsu anime not found for ID: {kitsu_anime_id}")
            return None

        if anime.canonical_title:
            metadata['title'] = anime.canonical_title
        elif anime.title:
            if anime.title.en_jp:
                metadata['title'] = anime.title.en_jp
            elif anime.title.en:
                metadata['title'] = anime.title.en

        if anime.poster_image("large"):
            metadata['poster_url'] = anime.poster_image("large")
        elif anime.poster_image("original"):
            metadata['poster_url'] = anime.poster_image("original")

        if anime.start_date:
            try:
                if hasattr(anime.start_date, 'year'):
                    metadata['year'] = anime.start_date.year
                elif isinstance(anime.start_date, str):
                    metadata['year'] = int(anime.start_date.split('-')[0])
            except (ValueError, IndexError, AttributeError) as e:
                current_app.logger.warning(f"Could not parse year from Kitsu start_date ('{anime.start_date}'): {e}")

        if episode_num is not None:
            metadata['episode'] = episode_num
            episodes_data = await anime.episodes
            if episodes_data:
                episode_data = next((item for item in episodes_data if item.episode_number == episode_num), None)
                ep_title = None
                if not episode_data:
                    ep_title = ''
                else:
                    if episode_data.canonical_title:
                        ep_title = episode_data.canonical_title
                    elif episode_data.title:
                        if episode_data.title.en_jp:
                            ep_title = episode_data.title.en_jp
                        elif episode_data.title.en:
                            ep_title = episode_data.title.en

                if ep_title and ep_title.lower() != metadata['title'].lower():
                    metadata['title'] = f"{metadata['title']} - Ep {episode_num} - {ep_title}"
                else:
                    metadata['title'] = f"{metadata['title']} - Episode {episode_num}"
            else:
                metadata['title'] = f"{metadata['title']} - Episode {episode_num}"
        
        return metadata

    except Exception as e:
        current_app.logger.error(f"Error fetching Kitsu metadata for {content_id}: {e}")
        return None
    finally:
        if client and hasattr(client, 'close'):
            await client.close()


async def _get_mal_metadata(content_id):
    """
    Fetches metadata from MyAnimeList based on MAL ID extracted from content_id.
    Handles anime (mal:ID) and specific episodes (mal:ID:EPISODE_NUM).
    Returns a dictionary with 'title', 'poster_url', 'year', 'season', 'episode', 'id', 'id_type',
    or None if not found/API error.
    """
    if not content_id or not content_id.startswith('mal:'):
        current_app.logger.info(f"Content ID {content_id} is not a MAL ID. Skipping MAL lookup.")
        return None

    parts = content_id.split(':')
    if len(parts) < 2:
        current_app.logger.warning(f"Invalid MAL ID format: {content_id}")
        return None

    try:
        mal_anime_id = int(parts[1])
        episode_num = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else None
    except ValueError:
        current_app.logger.warning(f"Invalid MAL ID or episode number: {content_id}")
        return None

    mal_client_id = current_app.config.get('MAL_CLIENT_ID')
    
    if not mal_client_id:
        current_app.logger.info(f"MAL_CLIENT_ID not configured, using IMDB mapping for MAL ID: {mal_anime_id}")
        # Try to get IMDB ID from anime mapping
        from ..lib.anime_mapping import get_imdb_from_mal
        result = get_imdb_from_mal(mal_anime_id)
        if result and result['imdb_id']:
            # Fetch metadata using IMDB ID instead
            imdb_content_id = result['imdb_id']
            if result['season']:
                imdb_content_id += f":{result['season']}"
            if episode_num:
                imdb_content_id += f":{episode_num}"
            return await get_metadata(imdb_content_id, 'series')
        current_app.logger.warning(f"No IMDB mapping found for MAL ID: {mal_anime_id}")
        return None

    metadata = {
        'title': None,
        'poster_url': None,
        'year': None,
        'season': None,
        'episode': None,
        'id': str(mal_anime_id),
        'id_type': 'mal'
    }

    try:
        auth = Authorization()
        auth.client_id = mal_client_id
        anime_service = AnimeService(auth)
        
        anime = await asyncio.to_thread(
            anime_service.get,
            mal_anime_id,
            fields='id,title,main_picture,alternative_titles,start_date,end_date,synopsis,mean,num_episodes,start_season'
        )

        if not anime:
            current_app.logger.warning(f"MAL anime not found for ID: {mal_anime_id}")
            return None

        if anime.alternative_titles and anime.alternative_titles.en:
            metadata['title'] = anime.alternative_titles.en
        elif anime.title:
            metadata['title'] = anime.title

        if anime.main_picture:
            if anime.main_picture.large:
                metadata['poster_url'] = anime.main_picture.large
            elif anime.main_picture.medium:
                metadata['poster_url'] = anime.main_picture.medium

        if anime.start_date:
            try:
                metadata['year'] = anime.start_date.year
            except (ValueError, AttributeError) as e:
                current_app.logger.warning(f"Could not parse year from MAL start_date: {e}")

        if episode_num is not None:
            metadata['episode'] = episode_num
            metadata['title'] = f"{metadata['title']} - Episode {episode_num}"

        return metadata

    except Exception as e:
        current_app.logger.error(f"Error fetching MAL metadata for {content_id}: {e}")
        return None


@cache.memoize(timeout=259200)
async def get_metadata(content_id, content_type=None):
    """
    Public dispatcher function to fetch metadata from various sources.
    Results are cached for 3 days to avoid hammering external APIs.
    """
    if not content_id:
        return None

    # Check cache first
    cache_key = f"metadata:{content_id}:{content_type or ''}"
    cached = await cache.get(cache_key)
    if cached is not None:
        return cached

    result = None
    if content_id.startswith('tt'):
        if not content_type:
            current_app.logger.warning(f"content_type not provided for TMDB ID {content_id}. Cannot determine if movie or series.")
            return None
        # Run sync TMDB call in thread pool to avoid blocking event loop
        result = await asyncio.to_thread(_get_tmdb_metadata, content_id, content_type)
    elif content_id.startswith('kitsu:'):
        result = await _get_kitsu_metadata(content_id)
    elif content_id.startswith('mal:'):
        result = await _get_mal_metadata(content_id)
    else:
        current_app.logger.info(f"Unsupported content_id format: {content_id}")
        return None

    if result is not None:
        # Cache for 6 hours (21600s)
        await cache.set(cache_key, result, timeout=21600)

    return result


def display_title(meta, fallback):
    title = meta.get('title') or fallback
    season, episode = meta.get('season'), meta.get('episode')
    if season is not None:
        marker = f'S{season:02d}' if episode is None else f'S{season:02d}E{episode:02d}'
        if marker not in title:
            title = f'{title} {marker}'
    return f"{title} ({meta['year']})" if meta.get('year') else title


_ANIME_IDS = ('kitsu:', 'mal:', 'anilist:', 'anidb:')
_EPISODE_TITLE = re.compile(r'(?P<name>.+?) (?:S\d+E\d+ - (?P<title>.+)|- Ep \d+ - (?P<anime_title>.+)|- Episode \d+)')


def content_kind(content_id, content_type):
    return 'anime' if content_id.startswith(_ANIME_IDS) else content_type


def _place_from_id(content_id):
    parts = content_id.split(':')
    numbers = [int(part) for part in parts[1 if content_id.startswith('tt') else 2:] if part.isdigit()]
    if len(numbers) >= 2:
        return numbers[0], numbers[1]
    return None, numbers[0] if numbers else None


def title_parts(meta, content_id):
    if not meta or not meta.get('title'):
        season, episode = _place_from_id(content_id)
        return {'name': content_id, 'year': None, 'poster': None, 'season': season, 'episode': episode, 'episode_title': None}
    name, episode_title = meta['title'], None
    found = _EPISODE_TITLE.fullmatch(name) if meta.get('episode') is not None else None
    if found:
        name = found['name']
        episode_title = found['title'] or found['anime_title']
    return {
        'name': name.removesuffix(f" ({meta.get('year')})"), 'year': meta.get('year'), 'poster': meta.get('poster_url'),
        'season': meta.get('season'), 'episode': meta.get('episode'), 'episode_title': episode_title
    }


async def get_metadata_batch(content_types):
    results = await asyncio.gather(
        *[get_metadata(content_id, content_type) for content_id, content_type in content_types.items()],
        return_exceptions=True
    )
    return {
        content_id: meta for content_id, meta in zip(content_types, results)
        if meta and not isinstance(meta, BaseException)
    }


def resize_poster(url, size):
    if not url:
        return ''
    return re.sub(r'(image\.tmdb\.org/t/p/)\w+/', rf'\g<1>{size}/', url)

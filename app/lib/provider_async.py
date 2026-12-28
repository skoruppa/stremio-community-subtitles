"""Asynchronous provider search using asyncio with result caching"""
import asyncio
import hashlib
import logging
import time
from dataclasses import asdict

try:
    import orjson
    def _json_dumps(obj):
        return orjson.dumps(obj, default=str).decode()
except ImportError:
    import json
    def _json_dumps(obj):
        return json.dumps(obj, sort_keys=True, separators=(',', ':'), default=str)

logger = logging.getLogger(__name__)


def _make_provider_cache_key(provider_name: str, search_params: dict) -> str:
    """Build a deterministic cache key for provider search results.
    
    The key is based on provider name + search params that affect results
    (imdb_id, season, episode, languages, video_hash, content_type, query).
    User-specific data (tokens) is excluded — search results are the same
    for all users searching the same content.
    """
    key_parts = {
        'p': provider_name,
        'i': search_params.get('imdb_id') or '',
        'q': search_params.get('query') or '',
        's': search_params.get('season'),
        'e': search_params.get('episode'),
        'l': sorted(search_params.get('languages') or []),
        'h': search_params.get('video_hash') or '',
        't': search_params.get('content_type') or '',
    }
    raw = _json_dumps(key_parts)
    digest = hashlib.md5(raw.encode()).hexdigest()
    return f"prov:{provider_name}:{digest}"


def _serialize_results(results):
    """Serialize SubtitleResult list to JSON-safe dicts for Redis."""
    serialized = []
    for r in results:
        try:
            serialized.append(asdict(r))
        except Exception:
            serialized.append({
                'provider_name': r.provider_name,
                'subtitle_id': r.subtitle_id,
                'language': r.language,
                'release_name': r.release_name,
                'uploader': r.uploader,
                'download_count': r.download_count,
                'rating': r.rating,
                'hearing_impaired': r.hearing_impaired,
                'ai_translated': r.ai_translated,
                'fps': r.fps,
                'forced': r.forced,
                'metadata': r.metadata,
            })
    return serialized


def _deserialize_results(data):
    """Deserialize cached dicts back to SubtitleResult objects."""
    from ..providers.base import SubtitleResult
    results = []
    for d in data:
        results.append(SubtitleResult(**d))
    return results


_ARCHIVE_TTL = 86400
_ARCHIVE_MAX_BYTES = 1024 * 1024
_RESULTS_TTL = 1800
_EMPTY_RESULTS_TTL = 300

_late_searches = set()


async def get_provider_archive(provider_name, subtitle_id, fetch):
    from ..extensions import cache

    digest = hashlib.md5(str(subtitle_id).encode()).hexdigest()
    cache_key = f"archive:{provider_name}:{digest}"
    cached = await cache.get_bytes(cache_key)
    if cached:
        return cached

    content = await fetch()
    if content and len(content) <= _ARCHIVE_MAX_BYTES and content[:4] in (b'PK\x03\x04', b'Rar!'):
        await cache.set_bytes(cache_key, content, timeout=_ARCHIVE_TTL)
    return content


async def _gather_until(tasks, soft_timeout):
    done, pending = await asyncio.wait(tasks, timeout=soft_timeout)
    while pending and not any(task.result()[1] for task in done):
        finished, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
        done |= finished
    for task in pending:
        _late_searches.add(task)
        task.add_done_callback(_late_searches.discard)
    return [task.result() for task in tasks if task in done]


async def search_providers_parallel(user, active_providers, search_params, timeout=10.0, soft_timeout=None):
    """
    Search multiple providers in parallel using asyncio.
    Results are cached per-provider for 30 minutes in Redis (5 minutes when
    empty) to avoid redundant API calls for the same content across different users.
    With soft_timeout set, slower providers are left out once that time passes and
    anything was found; they still finish in the background and fill the cache.
    
    Returns:
        Dict mapping provider_name -> list of SubtitleResult
    """
    if not active_providers:
        return {}

    from ..extensions import cache

    if search_params.get('imdb_id') and search_params.get('episode') and search_params.get('season') is None:
        search_params = {**search_params, 'season': 1}

    async def search_single_provider(provider, search_params=search_params):
        provider_start = time.time()

        # Check cache first
        cache_key = _make_provider_cache_key(provider.name, search_params)
        cached = await cache.get(cache_key)
        if cached is not None:
            elapsed = time.time() - provider_start
            logger.info(f"Provider {provider.name} cache hit ({elapsed:.3f}s)")
            return (provider.name, _deserialize_results(cached))

        # Cache miss — do the actual API call
        try:
            async with asyncio.timeout(timeout):
                results = await provider.search(user=user, **search_params)
                elapsed = time.time() - provider_start
                logger.info(f"Provider {provider.name} search completed in {elapsed:.2f}s")

                if results is not None:
                    ttl = _RESULTS_TTL if results else _EMPTY_RESULTS_TTL
                    await cache.set(cache_key, _serialize_results(results), timeout=ttl)

                return (provider.name, results)
        except asyncio.TimeoutError:
            elapsed = time.time() - provider_start
            logger.debug(f"Provider {provider.name} timeout after {elapsed:.2f}s")
            return (provider.name, [])
        except Exception as e:
            elapsed = time.time() - provider_start
            logger.debug(f"Provider {provider.name} failed after {elapsed:.2f}s: {e}")
            return (provider.name, [])

    other_params = asyncio.create_task(_params_for_other_numberings(search_params))

    async def search_numbering(provider, params):
        name, results = await search_single_provider(provider, params)
        others = await other_params
        if not others:
            return (name, _drop_other_episodes(name, results, params))
        numberings = [(p['season'], p['episode']) for p in (search_params, *others)]
        only_certain = params is not search_params and not provider.splits_anime_into_seasons
        return (name, _keep_known_episode(name, results, params, numberings, only_certain))

    async def search_other_numberings(provider):
        found = []
        for params in await other_params:
            found.extend((await search_numbering(provider, params))[1])
        return (provider.name, found)

    tasks = [asyncio.create_task(search_numbering(p, search_params)) for p in active_providers]
    tasks += [asyncio.create_task(search_other_numberings(p)) for p in active_providers]
    if soft_timeout:
        results = await _gather_until(tasks, soft_timeout)
    else:
        results = await asyncio.gather(*tasks, return_exceptions=True)

    results_by_provider = {}
    for result in results:
        if isinstance(result, Exception):
            logger.error(f"Provider exception: {result}")
            continue
        if isinstance(result, tuple) and len(result) == 2:
            provider_name, provider_results = result
            kept = results_by_provider.setdefault(provider_name, [])
            known = {r.subtitle_id for r in kept}
            kept.extend(r for r in provider_results if r.subtitle_id not in known)

    return results_by_provider


async def _params_for_other_numberings(search_params):
    from .anime_episodes import other_numberings

    try:
        numberings = await other_numberings(
            search_params.get('imdb_id'), search_params.get('season'), search_params.get('episode'))
    except Exception as e:
        logger.error(f"Looking up other episode numberings failed: {e}", exc_info=True)
        return []
    return [{**search_params, 'season': season, 'episode': episode, 'source_episode': episode}
            for season, episode in numberings]


def _drop_other_episodes(provider_name, results, search_params):
    from .release_episode import release_matches_episode, numbers_outside_episode

    results = results or []
    episode = search_params.get('episode')
    if not episode:
        return results

    season = search_params.get('season')
    source_episode = search_params.get('source_episode')
    alternate_episode = source_episode if source_episode != episode else None
    ignored_numbers = numbers_outside_episode(search_params.get('video_filename'), episode, alternate_episode)
    kept = [
        r for r in results
        if (r.metadata or {}).get('hash_match')
        or release_matches_episode(r.release_name, season, episode, ignored_numbers, alternate_episode)
    ]
    if len(kept) < len(results):
        logger.info(f"Provider {provider_name}: dropped {len(results) - len(kept)} results for other episodes than {episode}")
    return kept


def _keep_known_episode(provider_name, results, search_params, numberings, only_certain):
    from .release_episode import numbering_evidence, numbers_outside_episode

    results = results or []
    season, episode, source_episode = search_params['season'], search_params['episode'], search_params.get('source_episode')
    continuous = min(numberings)[1]
    ignored_numbers = numbers_outside_episode(search_params.get('video_filename'), source_episode, *(number for _season, number in numberings))
    evidence = [numbering_evidence(r.release_name, season, episode, continuous, source_episode, ignored_numbers) for r in results]
    if (season, episode) != numberings[0] and evidence.count('other') > evidence.count('continuous'):
        only_certain = True
    accepted = {'continuous'} if only_certain else {'continuous', 'season', 'unknown'}
    kept = [r for r, found in zip(results, evidence) if (r.metadata or {}).get('hash_match') or found in accepted]
    if len(kept) < len(results):
        logger.info(f"Provider {provider_name}: dropped {len(results) - len(kept)} results for other episodes than S{season}E{episode}")
    return kept


async def search_providers_with_fallback(user, active_providers, search_params, timeout=10.0):
    """
    Search providers and return first successful result.
    
    Returns:
        First successful result or None
    """
    if not active_providers:
        return None
    
    async def search_single_provider(provider):
        try:
            async with asyncio.timeout(timeout):
                results = await provider.search(user=user, **search_params)
                return results if results else None
        except asyncio.TimeoutError:
            logger.debug(f"Provider {provider.name} timeout")
            return None
        except Exception as e:
            logger.debug(f"Provider {provider.name} failed: {e}")
            return None
    
    tasks = [search_single_provider(p) for p in active_providers]
    
    for coro in asyncio.as_completed(tasks):
        try:
            result = await coro
            if result:
                return result
        except Exception as e:
            logger.error(f"Provider exception: {e}")
            continue
    
    return None

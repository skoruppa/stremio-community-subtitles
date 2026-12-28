from quart_babel import gettext as _
from quart import Blueprint, render_template, flash, current_app
from quart_auth import login_required, current_user
from sqlalchemy.orm import joinedload
from sqlalchemy import select
from ..models import UserActivity, Subtitle, User
from ..lib.metadata import display_title, get_metadata, title_parts
from ..lib.tvdb import stored_content_ids
from ..languages import LANGUAGE_DICT, LANGUAGE_FLAGS, likely_first
from ..extensions import async_session_maker
from .utils import get_active_subtitle_details, check_opensubtitles_token

content_bp = Blueprint('content', __name__)


def _community_entry(subtitle, activity, user_id, vote=None):
    uploader = subtitle.uploader.username if subtitle.uploader else None
    match = None
    if activity.video_hash:
        match = 'fits' if subtitle.video_hash == activity.video_hash else 'other' if subtitle.video_hash else 'nohash'
    return {
        'id': subtitle.id,
        'source': subtitle.source_type,
        'name': subtitle.version_info,
        'uploader': uploader,
        'author': subtitle.author if subtitle.author != uploader else None,
        'votes': subtitle.votes,
        'vote': vote,
        'date': subtitle.upload_timestamp,
        'match': match,
        'forced': subtitle.forced,
        'own': subtitle.is_upload and subtitle.uploader_id == user_id,
        'can_delete': subtitle.uploader_id == user_id,
        'can_vote': subtitle.is_community and subtitle.video_hash == activity.video_hash,
        'can_confirm': subtitle.source_type == 'community' and match in ('other', 'nohash'),
        'community': True
    }


def _provider_entry(provider_name, result):
    metadata = result.metadata or {}
    fits = bool(metadata.get('hash_match'))
    return {
        'id': str(result.subtitle_id),
        'source': provider_name,
        'language': result.language.lower(),
        'name': result.release_name,
        'uploader': result.uploader,
        'rating': result.rating,
        'downloads': result.download_count,
        'match': 'fits' if fits else None,
        'ai': result.ai_translated,
        'hi': result.hearing_impaired,
        'forced': result.forced,
        'url': metadata.get('url') or ''
    }


def _active_provider_entry(active, language):
    return {
        'id': str(active['provider_subtitle_id'] or active['details']['file_id']),
        'source': active['provider_name'],
        'language': language,
        'name': active['release_name'],
        'uploader': active['uploader'],
        'rating': active['rating'],
        'downloads': active['download_count'],
        'match': 'fits' if active['moviehash_match'] else None,
        'ai': active['ai_translated'],
        'hi': active['hearing_impaired'],
        'forced': active['forced'],
        'url': active['url'] or ''
    }


def _fits(entry):
    return entry['match'] == 'fits'


@content_bp.route('/content/<uuid:activity_id>')
@login_required
async def content_detail(activity_id):
    """Displays details for a specific content item based on user activity."""
    import time
    start_time = time.time()
    user_id = (current_user.auth_id)
    
    # Fetch user and check OpenSubtitles token
    async with async_session_maker() as session:
        result = await session.execute(select(User).filter_by(id=user_id))
        user = result.scalar_one_or_none()
        if user:
            await check_opensubtitles_token(user)
    
    # Fetch the specific activity ensuring it belongs to the current user
    async with async_session_maker() as session:
        result = await session.execute(
            select(UserActivity).filter_by(id=activity_id, user_id=user_id)
        )
        activity = result.scalar_one_or_none()
        if not activity:
            from quart import abort
            abort(404)

    # Parse season/episode if applicable
    season = None
    episode = None

    # Fetch metadata using the helper
    current_app.logger.debug(f"[TIMING] Activity fetched in {time.time() - start_time:.2f}s")
    metadata = await get_metadata(activity.content_id, activity.content_type)

    # Add display_title to metadata and extract season/episode
    if metadata:
        if metadata.get('season'):
            season = metadata['season']
        if metadata.get('episode'):
            episode = metadata['episode']
        metadata['display_title'] = display_title(metadata, activity.content_id)
    else:
        if activity.content_type == 'series':
            content_parts = activity.content_id.split(':')
            try:
                if activity.content_id.startswith(('kitsu:', 'mal:')):
                    if len(content_parts) == 3:
                        episode = int(content_parts[2])
                elif len(content_parts) == 3:
                    season = int(content_parts[1])
                    episode = int(content_parts[2])
                elif len(content_parts) == 2:
                    season = 1
                    episode = int(content_parts[1])
            except ValueError:
                current_app.logger.warning(f"Could not parse season/episode from content_id: {activity.content_id}")
                season = None
                episode = None

    async with async_session_maker() as session:
        result = await session.execute(select(User).filter_by(id=user_id))
        user = result.scalar_one_or_none()
        preferred_languages = user.preferred_languages if user else []
    
    languages = []

    # Fetch all available local subtitles for all preferred languages in one query
    async with async_session_maker() as session:
        result = await session.execute(
            select(Subtitle)
            .filter(
                Subtitle.content_id.in_(await stored_content_ids(activity.content_id)),
                Subtitle.language.in_(preferred_languages)
            )
            .options(joinedload(Subtitle.uploader))
            .order_by(Subtitle.votes.desc(), Subtitle.upload_timestamp.desc())
        )
        all_local_subs = result.scalars().all()

    # Skip linked copies of the same file, keeping the ones that match this video
    def matches_video(sub):
        return bool(activity.video_hash) and sub.video_hash == activity.video_hash

    local_subs = []
    seen_file_paths = set()
    for sub in sorted(all_local_subs, key=matches_video, reverse=True):
        if sub.file_path in seen_file_paths and not matches_video(sub):
            continue
        if sub.file_path:
            seen_file_paths.add(sub.file_path)
        local_subs.append(sub)

    # Determine imdb_id for provider search
    imdb_id = None
    search_query = None
    anime_mapping = None
    if activity.content_id.startswith('tt'):
        imdb_id = activity.content_id.split(':')[0]
    elif activity.content_id.startswith('kitsu:'):
        from ..lib.anime_mapping import get_imdb_from_kitsu
        kitsu_id = int(activity.content_id.split(':')[1])
        result = get_imdb_from_kitsu(kitsu_id)
        anime_mapping = result
        if result:
            imdb_id = result['imdb_id']
            if result['season']:
                season = result['season']
    elif activity.content_id.startswith('mal:'):
        from ..lib.anime_mapping import get_imdb_from_mal
        mal_id = int(activity.content_id.split(':')[1])
        result = get_imdb_from_mal(mal_id)
        anime_mapping = result
        if result:
            imdb_id = result['imdb_id']
            if result['season']:
                season = result['season']
    
    # Fallback to title search if no IMDb ID
    if not imdb_id and metadata and metadata.get('title'):
        import re
        search_query = metadata['title']
        search_query = re.split(r'\s+S\d+E\d+', search_query, flags=re.IGNORECASE)[0].strip()
        search_query = re.split(r'\s+-\s+Ep(?:isode)?\s+\d+', search_query, flags=re.IGNORECASE)[0].strip()
    
    # Single provider search for both active selection and display
    current_app.logger.debug(f"[TIMING] Metadata and prep done in {time.time() - start_time:.2f}s")
    provider_results_raw = {}
    has_providers = True
    if preferred_languages and (imdb_id or search_query):
        try:
            from ..providers.registry import ProviderRegistry
            from ..lib.provider_async import search_providers_parallel
            from ..lib.anime_mapping import to_provider_episode
            
            async with async_session_maker() as session:
                result = await session.execute(select(User).filter_by(id=user_id))
                user = result.scalar_one_or_none()
                active_providers = await ProviderRegistry.get_active_for_user(user)
            has_providers = bool(active_providers)

            search_params = {
                'imdb_id': imdb_id,
                'query': search_query,
                'video_hash': activity.video_hash,
                'languages': preferred_languages,
                'season': season,
                'episode': to_provider_episode(anime_mapping, episode),
                'source_episode': episode,
                'content_type': activity.content_type,
                'video_filename': activity.video_filename
            }
            
            provider_results_raw = await search_providers_parallel(user, active_providers, search_params, timeout=10)
            current_app.logger.debug(f"[TIMING] Provider search done in {time.time() - start_time:.2f}s")
        except Exception as e:
            current_app.logger.error(f"Error fetching provider results: {e}", exc_info=True)
            await flash(_("An error occurred while searching for subtitles."), "warning")
    
    # Determine active subtitle for each language using cached provider results
    current_app.logger.debug(f"[TIMING] Before get_active_subtitle_details in {time.time() - start_time:.2f}s")
    async with async_session_maker() as session:
        result = await session.execute(select(User).filter_by(id=user_id))
        user = result.scalar_one_or_none()
        
        for lang_code in likely_first(preferred_languages):
            active_subtitle_info = await get_active_subtitle_details(
                user,
                activity.content_id,
                activity.video_hash,
                activity.content_type,
                activity.video_filename,
                lang=lang_code,
                season=season,
                episode=episode,
                cached_provider_results=provider_results_raw
            )

            current = None
            if active_subtitle_info['type'] == 'local' and active_subtitle_info['subtitle']:
                current = _community_entry(active_subtitle_info['subtitle'], activity, int(user_id), active_subtitle_info['user_vote_value'])
            elif active_subtitle_info['provider_name']:
                current = _active_provider_entry(active_subtitle_info, lang_code)

            community = [_community_entry(sub, activity, int(user_id)) for sub in local_subs if sub.language == lang_code]
            providers = [
                _provider_entry(provider_name, result)
                for provider_name, results in provider_results_raw.items()
                for result in results if result.language.lower() == lang_code
            ]
            if current:
                group = community if current.get('community') else providers
                listed = next((entry for entry in group if (entry['source'], entry['id']) == (current['source'], current['id'])), None)
                if listed is None:
                    listed = current
                    group.append(listed)
                elif not current.get('community'):
                    current = listed
                listed['chosen'] = True

            languages.append({
                'code': lang_code,
                'name': LANGUAGE_DICT.get(lang_code, lang_code),
                'flag': LANGUAGE_FLAGS.get(lang_code, ''),
                'count': len(community) + len(providers),
                'current': current,
                'auto': active_subtitle_info['auto'],
                'community': sorted(community, key=lambda entry: (not entry['own'], not _fits(entry))),
                'providers': sorted(providers, key=lambda entry: not _fits(entry)),
                'sources': list(dict.fromkeys(entry['source'] for entry in providers))
            })

    current_app.logger.debug(f"[TIMING] After get_active_subtitle_details in {time.time() - start_time:.2f}s")

    return await render_template(
        'main/content_detail.html',
        activity=activity,
        metadata=metadata,
        title=title_parts(metadata, activity.content_id),
        languages=languages,
        has_providers=has_providers
    )




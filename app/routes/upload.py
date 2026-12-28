import asyncio
import json
import os
import re

from iso639 import Lang
from quart import Blueprint, abort, current_app, jsonify, render_template, request, url_for
from quart_auth import current_user, login_required
from quart_babel import gettext as _
from sqlalchemy import select

from ..extensions import async_session_maker
from ..languages import LANGUAGES, LANGUAGE_DICT
from ..lib.metadata import get_metadata_batch, resize_poster
from ..lib.release_episode import guess_episodes
from ..lib.titles import build_content_id, get_titles, is_title_id, search_titles, split_content_id
from ..lib.uploads import (
    ARCHIVE_EXTENSIONS, MAX_ARCHIVE_FILES, SUBTITLE_EXTENSIONS, UploadError, extension_of, language_from_name, list_archive,
    open_archive, read_archive, save_subtitle, select_subtitles
)
from ..models import User, UserActivity
from .utils import sanitize_filename

upload_bp = Blueprint('upload', __name__)

_RECENT_TITLES = 4
_RECENT_ACTIVITIES = 40
_PARALLEL_SAVES = 4


async def _get_activity(activity_id):
    async with async_session_maker() as session:
        result = await session.execute(
            select(UserActivity).filter_by(id=activity_id, user_id=current_user.auth_id)
        )
        return result.scalar_one_or_none()


def _default_language(preferred):
    for browser_language in request.accept_languages.values():
        try:
            code = Lang(browser_language.split('-')[0].strip()).pt3
        except KeyError:
            continue
        if code in preferred:
            return code
    return preferred[0] if preferred else 'eng'


def _file_stem(name):
    return os.path.splitext(re.split(r'[\\/]', name)[-1])[0]


@upload_bp.route('/content/<uuid:activity_id>/upload')
@upload_bp.route('/content/upload')
@login_required
async def upload_page(activity_id=None):
    start = None
    if activity_id:
        activity = await _get_activity(activity_id)
        if not activity:
            abort(404)
        parsed = split_content_id(activity.content_id)
        title_id, season, episode = parsed or (activity.content_id, None, None)
        start = {
            'activity': str(activity.id),
            'id': title_id,
            'type': activity.content_type if parsed else 'movie',
            'season': season,
            'episode': episode,
            'fixed': parsed is None,
            'version': _file_stem(activity.video_filename) if activity.video_filename else '',
            'back': url_for('content.content_detail', activity_id=activity.id)
        }
    elif request.args.get('content_id'):
        parsed = split_content_id(request.args['content_id'].strip())
        if parsed:
            start = {'id': parsed[0], 'type': None, 'season': parsed[1], 'episode': parsed[2]}

    async with async_session_maker() as session:
        result = await session.execute(select(User.preferred_languages).filter_by(id=current_user.auth_id))
        preferred = [code for code in result.scalar_one_or_none() or [] if code in LANGUAGE_DICT]
    return await render_template(
        'main/upload_subtitle.html', start=start, languages=LANGUAGES, preferred_languages=preferred,
        default_language=_default_language(preferred), extensions=SUBTITLE_EXTENSIONS,
        max_bytes=current_app.config['MAX_CONTENT_LENGTH']
    )


@upload_bp.route('/content/upload/recent')
@login_required
async def recent_titles():
    async with async_session_maker() as session:
        result = await session.execute(
            select(UserActivity).filter_by(user_id=current_user.auth_id)
            .order_by(UserActivity.timestamp.desc()).limit(_RECENT_ACTIVITIES)
        )
        activities = result.scalars().all()

    recent = {}
    for activity in activities:
        parsed = split_content_id(activity.content_id)
        if parsed and parsed[0] not in recent:
            recent[parsed[0]] = activity, parsed
        if len(recent) == _RECENT_TITLES:
            break
    metadata = await get_metadata_batch({title_id: activity.content_type for title_id, (activity, _p) in recent.items()})
    return jsonify([
        {
            'activity': str(activity.id),
            'id': title_id,
            'type': activity.content_type,
            'kind': activity.content_type if title_id.startswith('tt') else 'anime',
            'name': metadata[title_id]['title'],
            'year': str(metadata[title_id].get('year') or '') or None,
            'poster': resize_poster(metadata[title_id].get('poster_url'), 'w154') or None,
            'season': season,
            'episode': episode,
            'version': _file_stem(activity.video_filename) if activity.video_filename else ''
        }
        for title_id, (activity, (_id, season, episode)) in recent.items()
        if metadata.get(title_id, {}).get('title')
    ])


@upload_bp.route('/content/upload/search')
@login_required
async def search():
    query = request.args.get('q', '').strip()[:200]
    if len(query) < 2:
        return jsonify({'results': []})
    try:
        return jsonify(await search_titles(query))
    except Exception as e:
        current_app.logger.warning(f'Title search unavailable: {type(e).__name__}: {e}')
        return jsonify({'error': _('Search is not responding. Try again in a moment.')}), 502


@upload_bp.route('/content/upload/title/<title_id>')
@login_required
async def title_details(title_id):
    if not is_title_id(title_id):
        abort(404)
    content_type = request.args.get('type')
    return jsonify(await get_titles(title_id, content_type if content_type in ('movie', 'series') else None))


@upload_bp.route('/content/upload/inspect', methods=['POST'])
@login_required
async def inspect_files():
    found, errors = [], []
    for index, file in enumerate((await request.files).getlist('files')):
        name = sanitize_filename(file.filename) or 'subtitle'
        if extension_of(name) not in ARCHIVE_EXTENSIONS:
            found.append({'file': index, 'entry': None, 'name': name})
            continue
        try:
            with open_archive(file.read()) as archive:
                found += [
                    {'file': index, 'entry': entry, 'name': sanitize_filename(entry_name) or 'subtitle'}
                    for entry, entry_name in list_archive(archive)
                ]
        except UploadError as e:
            errors.append({'name': name, 'error': str(e)})
    for item, guess in zip(found, guess_episodes([item['name'] for item in found])):
        item.update(guess, language=language_from_name(item['name']), stem=_file_stem(item['name']))
    found.sort(key=lambda item: (
        item['episode'] is None, item['season'] or 0, item['episode'] or 0, item['name'].casefold()
    ))
    return jsonify({'files': found, 'errors': errors})


def _parse_items(raw, file_count):
    items = {}
    for item in json.loads(raw):
        numbers = [None if item.get(key) is None else int(item[key]) for key in ('file', 'entry', 'season', 'episode')]
        file_index, entry, season, episode = numbers
        if not 0 <= file_index < file_count or any(n is not None and not 0 <= n <= 9999 for n in numbers):
            raise ValueError('item out of range')
        items[(file_index, entry)] = season, episode
    if not 0 < len(items) <= MAX_ARCHIVE_FILES:
        raise ValueError('wrong number of items')
    return items


def _version_for(name, typed, only_one, title, season, episode):
    if only_one:
        return (typed or _file_stem(name))[:500]
    stem = _file_stem(name)
    if not typed and re.search(r'[^\W\d_]{3}', stem):
        return stem[:500]
    marker = '' if episode is None else f'S{season:02d}E{episode:02d}' if season is not None else f'- {episode:02d}'
    return ' '.join(part for part in (title, marker, typed) if part)[:500]


@upload_bp.route('/content/upload', methods=['POST'])
@login_required
async def submit():
    form = await request.form
    files = (await request.files).getlist('files')
    activity = None
    if form.get('activity'):
        try:
            activity = await _get_activity(form['activity'])
        except ValueError:
            abort(400)
        if not activity:
            abort(404)

    title_id, content_type, language = form.get('id', ''), form.get('type'), form.get('language')
    untouched_id = activity is not None and title_id == activity.content_id and split_content_id(title_id) is None
    if (not is_title_id(title_id) and not untouched_id) or content_type not in ('movie', 'series') or language not in LANGUAGE_DICT:
        abort(400)
    try:
        items = _parse_items(form.get('items', ''), len(files))
        fps = float(form['fps']) if form.get('fps') else None
        for season, episode in items.values():
            if content_type == 'series' and not untouched_id and (
                    episode is None or (season is None and title_id.startswith('tt'))):
                raise ValueError('episode missing')
    except (ValueError, TypeError, KeyError, AttributeError):
        abort(400)

    user_id = int(current_user.auth_id)
    encoding = form.get('encoding', '').strip() or None
    typed_version = form.get('version', '').strip()
    author = form.get('author', '').strip()[:100]
    title = form.get('title', '').strip()[:200]
    archives, picks, failed = {}, {}, []
    added = existing = 0

    def read_item(file_index, entry):
        if entry is None:
            return sanitize_filename(files[file_index].filename) or 'subtitle', files[file_index].read()
        if file_index not in archives:
            archives[file_index] = open_archive(files[file_index].read())
        return read_archive(archives[file_index], entry)

    limit, reading = asyncio.Semaphore(_PARALLEL_SAVES), asyncio.Lock()

    async def save_item(key, season, episode):
        async with limit:
            name = files[key[0]].filename
            try:
                async with reading:
                    name, data = await asyncio.to_thread(read_item, *key)
                extension = extension_of(name)
                if extension not in SUBTITLE_EXTENSIONS:
                    raise UploadError(_('This file type is not supported.'))
                if untouched_id:
                    content_id, stored_type = activity.content_id, activity.content_type
                else:
                    content_id, stored_type = build_content_id(title_id, content_type, season, episode), content_type
                video_hash = activity.video_hash if activity and activity.content_id == content_id else None
                subtitle_id, created = await save_subtitle(
                    user_id, content_id, stored_type, language, data, extension, video_hash=video_hash,
                    encoding=encoding, fps=fps, author=author, forced=form.get('forced') == '1',
                    version_info=_version_for(name, typed_version, len(items) == 1, title, season, episode)
                )
                return (content_id, video_hash or ''), subtitle_id, created
            except UploadError as e:
                return {'name': name, 'error': str(e)}
            except Exception as e:
                current_app.logger.error(f'Saving an uploaded subtitle failed: {e}', exc_info=True)
                return {'name': name, 'error': _('Saving failed. Please try again.')}

    for outcome in await asyncio.gather(*[save_item(key, *numbers) for key, numbers in items.items()]):
        if isinstance(outcome, dict):
            failed.append(outcome)
            continue
        key, subtitle_id, created = outcome
        picks.setdefault(key, subtitle_id)
        added += created
        existing += not created

    selected = True
    if picks:
        try:
            await select_subtitles(user_id, language, picks)
        except Exception as e:
            selected = False
            current_app.logger.error(f'Selecting uploaded subtitles failed: {e}', exc_info=True)
    return jsonify({'added': added, 'existing': existing, 'failed': failed, 'selected': selected})

import asyncio
import datetime
import hashlib
import io
import os
import re
import uuid
import zipfile

import aiofiles
import rarfile
from iso639 import Lang
from quart import current_app
from quart_babel import gettext as _
from sqlalchemy import select

from ..extensions import async_session_maker
from ..languages import LANGUAGE_DICT
from ..models import Subtitle, UserSubtitleSelection
from .subtitles import convert_to_vtt

try:
    import cloudinary
    import cloudinary.uploader
except ImportError:
    cloudinary = None

SUBTITLE_EXTENSIONS = ('srt', 'ass', 'ssa', 'sub', 'vtt', 'txt')
ARCHIVE_EXTENSIONS = ('zip', 'rar')
MAX_ARCHIVE_FILES = 500
MAX_SUBTITLE_BYTES = 15 * 1024 * 1024
MAX_ARCHIVE_BYTES = 100 * 1024 * 1024
LARGE_SUBTITLE_BYTES = 1024 * 1024

_LANGUAGE_TAG = re.compile(r'[._ \-\[(](pt-br|es[-_](?:419|la|lat|latam|mx|ar|cl|co|pe|us)|[a-z]{2,})[\])]?(?:[._ -](?:forced|sdh|cc|hi))*\.[a-z]+$', re.IGNORECASE)


class UploadError(Exception):
    pass


def extension_of(name):
    return os.path.splitext(name)[1].lower().lstrip('.')


def _language_tags():
    tags = {'pob': 'pob', 'pt-br': 'pob', 'spl': 'spl', 'latino': 'spl', 'latam': 'spl'}
    for code in LANGUAGE_DICT:
        if code in ('pob', 'spl'):
            continue
        lang = Lang(code)
        for tag in (lang.pt1, lang.pt2b, lang.pt3, lang.name.lower()):
            if tag:
                tags.setdefault(tag, code)
    return tags


_TAGS = _language_tags()


def language_from_name(name):
    match = _LANGUAGE_TAG.search(name)
    if not match:
        return None
    tag = match.group(1).lower()
    return 'spl' if tag.startswith(('es-', 'es_')) else _TAGS.get(tag)


def open_archive(data):
    try:
        archive = (rarfile.RarFile if data[:4] == b'Rar!' else zipfile.ZipFile)(io.BytesIO(data))
    except (zipfile.BadZipFile, rarfile.Error, ValueError, OSError):
        raise UploadError(_('This archive is damaged or is not a ZIP or RAR file.'))
    if sum(i.file_size or 0 for i in archive.infolist() if extension_of(i.filename) in SUBTITLE_EXTENSIONS) > MAX_ARCHIVE_BYTES:
        raise UploadError(_('The files in this archive are too large.'))
    return archive


def _entry_name(info):
    if isinstance(info, rarfile.RarInfo) or info.flag_bits & 0x800:
        return info.filename
    try:
        return info.filename.encode('cp437').decode('utf-8')
    except UnicodeError:
        return info.filename


def list_archive(archive):
    found = []
    for index, info in enumerate(archive.infolist()):
        name = _entry_name(info)
        parts = name.replace('\\', '/').split('/')
        if info.is_dir() or '__MACOSX' in parts or parts[-1].startswith('.'):
            continue
        if extension_of(name) in SUBTITLE_EXTENSIONS:
            found.append((index, name))
    subtitles = [item for item in found if extension_of(item[1]) != 'txt'] or found
    if not subtitles:
        raise UploadError(_('There are no subtitles in this archive.'))
    if len(subtitles) > MAX_ARCHIVE_FILES:
        raise UploadError(_('This archive has too many subtitles.'))
    return subtitles


def read_archive(archive, index):
    try:
        info = archive.infolist()[index]
        if (info.file_size or 0) > MAX_SUBTITLE_BYTES:
            raise UploadError(_('This file is too large.'))
        with archive.open(info) as entry:
            data = entry.read()
    except UploadError:
        raise
    except Exception as e:
        current_app.logger.warning(f'Reading archive entry failed: {type(e).__name__}: {e}')
        raise UploadError(_('This file cannot be read from the archive.'))
    return _entry_name(info), data


async def _store(content_id, data, extension):
    folder = content_id.replace(':', '_')
    name = str(uuid.uuid4())
    if current_app.config['STORAGE_BACKEND'] == 'cloudinary':
        if cloudinary is None or not cloudinary.config().api_key:
            raise UploadError(_('Server error: Cloudinary storage is not properly configured.'))
        root = current_app.config.get('CLOUDINARY_SUBTITLES_FOLDER', 'community_subtitles')
        result = await asyncio.to_thread(
            cloudinary.uploader.upload, data, public_id=f'{root}/{folder}/{name}', resource_type='raw', overwrite=True
        )
        if not result.get('public_id'):
            raise RuntimeError(f'Cloudinary upload failed: {result}')
        return result['public_id']

    os.makedirs(os.path.join(current_app.config['UPLOAD_FOLDER'], folder), exist_ok=True)
    path = os.path.join(folder, f'{name}.{extension}')
    async with aiofiles.open(os.path.join(current_app.config['UPLOAD_FOLDER'], path), 'wb') as f:
        await f.write(data)
    return path


async def save_subtitle(uploader_id, content_id, content_type, language, data, extension,
                        video_hash=None, encoding=None, fps=None, author=None, version_info=None, forced=False):
    try:
        conversion = convert_to_vtt(data, extension, encoding=encoding, fps=fps)
        vtt = await (asyncio.to_thread(asyncio.run, conversion) if len(data) > LARGE_SUBTITLE_BYTES else conversion)
    except (UnicodeError, LookupError):
        raise UploadError(_('Wrong encoding. Try automatic detection.'))
    except Exception:
        raise UploadError(_('This is not a subtitle file we can read.'))
    if '-->' not in vtt:
        raise UploadError(_('There are no subtitles in this file.'))

    vtt_data = vtt.encode('utf-8')
    vtt_hash = hashlib.sha256(vtt_data).hexdigest()
    async with async_session_maker() as session:
        result = await session.execute(select(Subtitle).filter_by(hash=vtt_hash, language=language))
        same = result.scalars().all()
    for subtitle in same:
        if subtitle.content_id == content_id and subtitle.video_hash == video_hash:
            return subtitle.id, False

    stored = [subtitle for subtitle in same if subtitle.file_path]
    if stored:
        source = next((subtitle for subtitle in stored if subtitle.source_metadata), stored[0])
        file_path = source.file_path
        source_metadata = dict(source.source_metadata) if source.source_metadata else None
    else:
        source_metadata = None
        if extension in ('ass', 'ssa'):
            source_metadata = {
                'original_format': extension,
                'original_file_path': await _store(content_id, data, extension)
            }
        file_path = await _store(content_id, vtt_data, 'vtt')

    subtitle = Subtitle(
        id=uuid.uuid4(), content_id=content_id, content_type=content_type, language=language,
        uploader_id=uploader_id, video_hash=video_hash, file_path=file_path, hash=vtt_hash,
        source_type='community', source_metadata=source_metadata,
        version_info=version_info or None, author=author or None, forced=forced
    )
    async with async_session_maker() as session:
        session.add(subtitle)
        await session.commit()
        return subtitle.id, True


async def select_subtitles(user_id, language, picks):
    async with async_session_maker() as session:
        result = await session.execute(
            select(UserSubtitleSelection).where(
                UserSubtitleSelection.user_id == user_id,
                UserSubtitleSelection.language == language,
                UserSubtitleSelection.content_id.in_({content_id for content_id, _hash in picks})
            )
        )
        existing = {(s.content_id, s.video_hash): s for s in result.scalars().all()}
        for key, subtitle_id in picks.items():
            selection = existing.get(key)
            if selection is None:
                content_id, video_hash = key
                session.add(UserSubtitleSelection(
                    user_id=user_id, content_id=content_id, video_hash=video_hash,
                    selected_subtitle_id=subtitle_id, language=language
                ))
            else:
                selection.selected_subtitle_id = subtitle_id
                selection.selected_external_file_id = None
                selection.external_details_json = None
                selection.timestamp = datetime.datetime.utcnow()
        await session.commit()

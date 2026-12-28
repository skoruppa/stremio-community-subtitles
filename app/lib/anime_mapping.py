"""Anime ID mapping using local anime-lists database"""
import json
import hashlib
import sqlite3
import os
from pathlib import Path

ANIME_LISTS_JSON = Path(__file__).parent.parent.parent / 'data' / 'anime-lists' / 'anime-list-full.json'
ANIME_DB_PATH = Path(__file__).parent.parent.parent / 'instance' / 'anime_mapping.db'

_SCHEMA_VERSION = 2

# In-memory caches — populated on first lookup, invalidated on update_database()
_kitsu_cache = {}  # kitsu_id -> {'imdb_id': str, 'season': int|None}
_mal_cache = {}    # mal_id -> {'imdb_id': str, 'season': int|None}
_imdb_cache = {}
_cache_loaded = False


def _get_json_hash():
    """Get MD5 hash of anime-list-full.json"""
    if not ANIME_LISTS_JSON.exists():
        return None
    with open(ANIME_LISTS_JSON, 'rb') as f:
        return hashlib.md5(f.read()).hexdigest()


def _init_db(path):
    """Initialize SQLite database from anime-list-full.json"""
    conn = sqlite3.connect(path)
    cursor = conn.cursor()

    cursor.execute('''
        CREATE TABLE metadata (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    ''')

    cursor.execute('''
        CREATE TABLE anime_mapping (
            kitsu_id INTEGER,
            mal_id INTEGER,
            imdb_id TEXT,
            tvdb_season INTEGER,
            episode_offset INTEGER,
            simkl_id INTEGER,
            tmdb_id INTEGER,
            type TEXT,
            PRIMARY KEY (kitsu_id, mal_id)
        )
    ''')

    return conn


def _stored_version():
    if not ANIME_DB_PATH.exists():
        return None
    conn = sqlite3.connect(ANIME_DB_PATH)
    try:
        row = conn.execute('SELECT value FROM metadata WHERE key = ?', ('version',)).fetchone()
    except sqlite3.Error:
        row = None
    finally:
        conn.close()
    return row[0] if row else None


def _load_cache():
    """Load entire mapping into memory for fast lookups."""
    global _kitsu_cache, _mal_cache, _imdb_cache, _cache_loaded
    
    if not ANIME_DB_PATH.exists():
        update_database()
    if not ANIME_DB_PATH.exists():
        _cache_loaded = True
        return
    
    conn = sqlite3.connect(ANIME_DB_PATH)
    cursor = conn.cursor()
    cursor.execute('SELECT kitsu_id, mal_id, imdb_id, tvdb_season, episode_offset, simkl_id, tmdb_id, type FROM anime_mapping')

    kitsu = {}
    mal = {}
    imdb = {}
    for row in cursor.fetchall():
        kitsu_id, mal_id, imdb_id, tvdb_season, episode_offset, simkl_id, tmdb_id, anime_type = row
        if imdb_id or (kitsu_id and mal_id):
            entry = {
                'imdb_id': imdb_id, 'season': tvdb_season, 'episode_offset': episode_offset or 0,
                'kitsu_id': kitsu_id, 'mal_id': mal_id, 'simkl_id': simkl_id, 'tmdb_id': tmdb_id, 'type': anime_type
            }
            if imdb_id:
                imdb.setdefault(imdb_id, []).append(entry)
            if kitsu_id and (imdb_id or kitsu_id not in kitsu):
                kitsu[kitsu_id] = entry
            if mal_id and (imdb_id or mal_id not in mal):
                mal[mal_id] = entry
    
    conn.close()
    _kitsu_cache = kitsu
    _mal_cache = mal
    _imdb_cache = imdb
    _cache_loaded = True


def update_database():
    """Update database if JSON file changed"""
    global _cache_loaded
    
    if not ANIME_LISTS_JSON.exists():
        return False
    
    current_hash = _get_json_hash()
    if not current_hash:
        return False
    
    version = f'{_SCHEMA_VERSION}:{current_hash}'
    if _stored_version() == version:
        # Still load cache if not loaded yet
        if not _cache_loaded:
            _load_cache()
        return False
    
    os.makedirs(ANIME_DB_PATH.parent, exist_ok=True)
    new_path = ANIME_DB_PATH.with_suffix(f'.{os.getpid()}.tmp')
    new_path.unlink(missing_ok=True)
    conn = _init_db(new_path)
    cursor = conn.cursor()

    with open(ANIME_LISTS_JSON, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    for entry in data:
        kitsu_id = entry.get('kitsu_id')
        mal_id = entry.get('mal_id')
        imdb_id = entry.get('imdb_id')
        tvdb_season = entry.get('season', {}).get('tvdb') if entry.get('season') else None
        episode_offset = entry.get('episode_offset', {}).get('tvdb') if entry.get('episode_offset') else None
        simkl_id = entry.get('simkl_id')
        tmdb_id = (entry.get('themoviedb_id') or {}).get('tv')

        # These fields can be lists in the JSON — take first value
        if isinstance(kitsu_id, list):
            kitsu_id = kitsu_id[0] if kitsu_id else None
        if isinstance(mal_id, list):
            mal_id = mal_id[0] if mal_id else None
        if isinstance(imdb_id, list):
            imdb_id = imdb_id[0] if imdb_id else None
        if isinstance(tvdb_season, list):
            tvdb_season = tvdb_season[0] if tvdb_season else None
        if isinstance(episode_offset, list):
            episode_offset = episode_offset[0] if episode_offset else None
        if isinstance(simkl_id, list):
            simkl_id = simkl_id[0] if simkl_id else None
        if isinstance(tmdb_id, list):
            tmdb_id = tmdb_id[0] if tmdb_id else None

        if kitsu_id or mal_id:
            cursor.execute(
                'INSERT OR REPLACE INTO anime_mapping (kitsu_id, mal_id, imdb_id, tvdb_season, episode_offset, simkl_id, tmdb_id, type) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                (kitsu_id, mal_id, imdb_id, tvdb_season, episode_offset, simkl_id, tmdb_id, entry.get('type'))
            )
    
    cursor.execute('INSERT INTO metadata (key, value) VALUES (?, ?)', ('version', version))
    conn.commit()
    conn.close()
    os.replace(new_path, ANIME_DB_PATH)
    
    # Invalidate and reload cache
    _cache_loaded = False
    _load_cache()
    return True


def _with_imdb(entry):
    return entry if entry and entry['imdb_id'] else None


def get_imdb_from_kitsu(kitsu_id: int):
    """Get IMDb ID and season from Kitsu ID"""
    if not _cache_loaded:
        _load_cache()
    return _with_imdb(_kitsu_cache.get(kitsu_id))


def get_imdb_from_mal(mal_id: int):
    """Get IMDb ID and season from MAL ID"""
    if not _cache_loaded:
        _load_cache()
    return _with_imdb(_mal_cache.get(mal_id))


def anime_for_imdb(imdb_id):
    if not _cache_loaded:
        _load_cache()
    return _imdb_cache.get(imdb_id, [])


def anime_for_content_id(content_id):
    prefix, _, rest = (content_id or '').partition(':')
    if prefix not in ('kitsu', 'mal'):
        return None
    try:
        anime_id = int(rest.split(':')[0])
    except ValueError:
        return None
    if not _cache_loaded:
        _load_cache()
    return (_kitsu_cache if prefix == 'kitsu' else _mal_cache).get(anime_id)


def mapping_for_content_id(content_id):
    return _with_imdb(anime_for_content_id(content_id))


def to_provider_episode(mapping, episode):
    if not mapping or episode is None:
        return episode
    shifted = episode + (mapping.get('episode_offset') or 0)
    return shifted if shifted >= 1 else episode

"""OpenSubtitles provider implementation"""
from typing import List, Dict, Optional, Any
from quart import current_app
from iso639 import Lang

from ...languages import LANGUAGE_ERRORS
from ..base import BaseSubtitleProvider, SubtitleResult, ProviderAuthError, ProviderSearchError, ProviderDownloadError, ProviderLimitError
from . import client as opensubtitles_client

_DOWNLOAD_LINK_TTL = 900
_TO_OPENSUBTITLES = {'pob': 'pt-br', 'por': 'pt-pt', 'spl': 'ea', 'zho': 'zh-cn,zh-tw'}
_FROM_OPENSUBTITLES = {'pt-br': 'pob', 'pt-pt': 'por', 'ea': 'spl', 'zh-cn': 'zho', 'zh-tw': 'zho'}


class OpenSubtitlesProvider(BaseSubtitleProvider):
    """OpenSubtitles.com subtitle provider"""
    
    name = 'opensubtitles'
    display_name = 'OpenSubtitles.com'
    badge_color = '#ffc107'
    badge_text_color = '#1a1a1a'
    requires_auth = True
    supports_search = True
    supports_hash_matching = True
    splits_anime_into_seasons = True
    
    async def authenticate(self, user, credentials: Dict[str, str]) -> Dict[str, Any]:
        """Authenticate with OpenSubtitles"""
        username = credentials.get('username')
        password = credentials.get('password')
        
        if not username or not password:
            raise ProviderAuthError("Username and password required", self.name)
        
        try:
            result = await opensubtitles_client.login(username, password, user)
            import time
            return {
                'token': result['token'],
                'base_url': result['base_url'],
                'active': True,
                'username': username,
                'password': password,  # Store for auto-refresh
                'token_timestamp': int(time.time()),
                # Clear any previous failure flags
                'credentials_invalid': False,
            }
        except opensubtitles_client.OpenSubtitlesError as e:
            raise ProviderAuthError(str(e), self.name, getattr(e, 'status_code', None))
    
    async def logout(self, user) -> bool:
        """Logout from OpenSubtitles"""
        creds = await self.get_credentials(user)
        if not creds:
            return True
        
        try:
            # Create temporary user object with old-style attributes for backward compatibility
            class TempUser:
                def __init__(self, token, base_url):
                    self.opensubtitles_token = token
                    self.opensubtitles_base_url = base_url
            
            temp_user = TempUser(creds['token'], creds['base_url'])
            await opensubtitles_client.logout(creds['token'], temp_user)
            return True
        except Exception as e:
            current_app.logger.error(f"OpenSubtitles logout error: {e}")
            return False
    
    async def is_authenticated(self, user) -> bool:
        """Check if user has valid OpenSubtitles credentials.
        This is a fast, non-blocking check — no network requests.
        Token refresh happens lazily on first actual API usage (search/download).
        
        Credentials marked as 'credentials_invalid' are skipped entirely
        until the user re-authenticates via account settings."""
        creds = await self.get_credentials(user)
        if not creds or not creds.get('active') or not creds.get('username') or not creds.get('password'):
            return False
        
        # Skip if credentials were permanently invalidated (bad username/password)
        if creds.get('credentials_invalid'):
            return False
        
        # Just check if we have a token — don't try to refresh here
        # Refresh will happen on demand in search/download methods
        if not creds.get('token'):
            return False
        
        return True
    
    async def ensure_fresh_token(self, user) -> bool:
        """Ensure token is fresh before making API calls. Call this before search/download.
        Returns True if token is valid, False if refresh failed.
        
        Persists cooldown/invalidation to DB so it survives across requests
        (critical with multiprocessing workers that don't share memory)."""
        creds = await self.get_credentials(user)
        if not creds or not creds.get('active'):
            return False
        
        # Already marked as permanently invalid — skip entirely
        if creds.get('credentials_invalid'):
            return False
        
        import time
        token_age = time.time() - creds.get('token_timestamp', 0)
        if token_age <= (46 * 3600):  # Token still fresh (< 46 hours)
            return True
        
        # Skip refresh if we recently failed (30 min cooldown, persisted to DB)
        last_fail = creds.get('_refresh_failed_at', 0)
        if time.time() - last_fail < 1800:
            return False
        
        current_app.logger.info(f"OpenSubtitles token expired (age: {token_age/3600:.1f}h), refreshing...")
        try:
            await self._refresh_token(user, creds)
            return True
        except Exception as e:
            error_str = str(e)
            if '429' in error_str:
                current_app.logger.debug(f"OpenSubtitles token refresh rate limited for user {user.id}")
            elif '401' in error_str or 'Unauthorized' in error_str:
                # Persistent auth failure — mark credentials as invalid
                current_app.logger.warning(
                    f"OpenSubtitles credentials invalid for user {user.id} — "
                    f"marking as invalid until re-auth"
                )
                creds['credentials_invalid'] = True
                await self._persist_credentials(user, creds)
                return False
            else:
                current_app.logger.warning(f"Failed to refresh OpenSubtitles token: {e}")
            
            creds['_refresh_failed_at'] = int(time.time())
            await self._persist_credentials(user, creds)
            return False
    
    async def check_token_validity(self, user) -> bool:
        """Check if OpenSubtitles token is still valid by making API request.
        Returns True if valid, False if expired/invalid."""
        if not await self.is_authenticated(user):
            return False
        
        creds = await self.get_credentials(user)
        
        # Create temp user for client
        class TempUser:
            def __init__(self, token, base_url):
                self.opensubtitles_token = token
                self.opensubtitles_base_url = base_url
        
        temp_user = TempUser(creds['token'], creds['base_url'])
        
        # Check token validity
        is_valid = await opensubtitles_client.get_user_info(temp_user)
        
        # If token is invalid (401), try to refresh and check again
        if not is_valid:
            current_app.logger.info(f"OpenSubtitles token invalid, attempting token refresh...")
            try:
                await self._refresh_token(user, creds)
                # Check again with new token
                temp_user = TempUser(creds['token'], creds['base_url'])
                return await opensubtitles_client.get_user_info(temp_user)
            except Exception as refresh_error:
                current_app.logger.error(f"Token refresh failed: {refresh_error}")
                return False
        
        return is_valid
    
    async def _refresh_token(self, user, creds: Dict[str, Any]) -> None:
        """Refresh OpenSubtitles token using stored credentials"""
        username = creds.get('username')
        password = creds.get('password')
        
        if not username or not password:
            raise ProviderAuthError("Missing stored credentials for token refresh", self.name)
        
        try:
            result = await opensubtitles_client.login(username, password, user)
            import time
            
            # Update credentials with new token
            creds['token'] = result['token']
            creds['base_url'] = result['base_url']
            creds['token_timestamp'] = int(time.time())
            # Clear any previous failure flags on success
            creds.pop('credentials_invalid', None)
            creds.pop('_refresh_failed_at', None)
            
            # Persist to DB
            await self._persist_credentials(user, creds)
            current_app.logger.info(f"OpenSubtitles token refreshed successfully for user {user.id}")
        except opensubtitles_client.OpenSubtitlesError as e:
            raise ProviderAuthError(f"Token refresh failed: {str(e)}", self.name, getattr(e, 'status_code', None))

    async def _persist_credentials(self, user, creds: Dict[str, Any]) -> None:
        """Persist credential changes to DB — works even with detached user objects.
        
        During the Stremio API hot path, the user object comes from cache and is
        not attached to any SQLAlchemy session. This method opens a fresh session
        to ensure changes actually land in the database."""
        from ...extensions import async_session_maker
        from sqlalchemy import select
        from sqlalchemy.orm.attributes import flag_modified
        try:
            async with async_session_maker() as session:
                from ...models import User
                result = await session.execute(select(User).filter_by(id=user.id))
                db_user = result.scalar_one_or_none()
                if db_user:
                    if not db_user.provider_credentials:
                        db_user.provider_credentials = {}
                    db_user.provider_credentials[self.name] = creds
                    flag_modified(db_user, 'provider_credentials')
                    await session.commit()
                    # Invalidate user token cache so other workers pick up the change
                    await User.invalidate_token_cache(db_user.manifest_token)
        except Exception as exc:
            current_app.logger.error(f"Failed to persist {self.name} credentials for user {user.id}: {exc}")
    
    async def search(
        self,
        user,
        imdb_id: Optional[str] = None,
        query: Optional[str] = None,
        languages: Optional[List[str]] = None,
        video_hash: Optional[str] = None,
        season: Optional[int] = None,
        episode: Optional[int] = None,
        content_type: Optional[str] = None,
        **kwargs
    ) -> List[SubtitleResult]:
        """Search OpenSubtitles"""
        if not await self.is_authenticated(user):
            raise ProviderSearchError("Not authenticated", self.name)
        
        # Try to refresh token, but don't block search if refresh fails
        # Old tokens often still work for search (OS only strictly requires fresh for download)
        token_fresh = await self.ensure_fresh_token(user)
        
        creds = await self.get_credentials(user)
        
        # Convert languages to OpenSubtitles format
        os_languages = self._convert_languages(languages) if languages else None
        
        # Build search params
        search_params = {}
        if imdb_id:
            search_params['imdb_id'] = imdb_id
        if query:
            search_params['query'] = query
        if os_languages:
            search_params['languages'] = os_languages
        if video_hash:
            search_params['moviehash'] = video_hash
        if season is not None:
            search_params['season_number'] = season
        if episode is not None:
            search_params['episode_number'] = episode
        if content_type:
            search_params['type'] = 'episode' if content_type == 'series' else content_type
        
        # Create temp user for backward compatibility
        class TempUser:
            def __init__(self, token, base_url):
                self.opensubtitles_token = token
                self.opensubtitles_base_url = base_url
        
        temp_user = TempUser(creds['token'], creds['base_url'])
        
        try:
            results = await opensubtitles_client.search_subtitles(**search_params, user=temp_user)
            # Pass query, season, episode for filtering when searching by title
            return self._parse_results(results, query=query, season=season, episode=episode)
        except opensubtitles_client.OpenSubtitlesError as e:
            # If auth error, try to refresh token and retry once
            if getattr(e, 'status_code', None) in (401, 403):
                current_app.logger.info(f"OpenSubtitles auth error during search, attempting token refresh...")
                try:
                    await self._refresh_token(user, creds)
                    # Retry with new token
                    temp_user = TempUser(creds['token'], creds['base_url'])
                    results = await opensubtitles_client.search_subtitles(**search_params, user=temp_user)
                    return self._parse_results(results, query=query, season=season, episode=episode)
                except Exception as refresh_error:
                    current_app.logger.error(f"Token refresh failed: {refresh_error}")
            raise ProviderSearchError(str(e), self.name, getattr(e, 'status_code', None))
    
    async def get_download_url(self, user, subtitle_id: str) -> str:
        """Get download URL for OpenSubtitles subtitle"""
        if not await self.is_authenticated(user):
            raise ProviderDownloadError("Not authenticated", self.name)
        
        from ...extensions import cache
        cache_key = f"oslink:{user.id}:{subtitle_id}"
        link = await cache.get(cache_key)
        if link:
            return link
        
        link = await self._request_download_link(user, subtitle_id)
        if link:
            await cache.set(cache_key, link, timeout=_DOWNLOAD_LINK_TTL)
        return link
    
    async def _request_download_link(self, user, subtitle_id: str) -> str:
        # Ensure token is fresh before making API call (may do network refresh)
        if not await self.ensure_fresh_token(user):
            raise ProviderDownloadError("Token expired and refresh failed", self.name)
        
        creds = await self.get_credentials(user)
        
        # Create temp user
        class TempUser:
            def __init__(self, token, base_url):
                self.opensubtitles_token = token
                self.opensubtitles_base_url = base_url
        
        temp_user = TempUser(creds['token'], creds['base_url'])
        
        try:
            result = await opensubtitles_client.request_download_link(int(subtitle_id), temp_user)
            return result.get('link')
        except opensubtitles_client.OpenSubtitlesLimitError as e:
            raise ProviderLimitError(str(e), self.name, e.status_code, e.hours)
        except opensubtitles_client.OpenSubtitlesError as e:
            # If auth error, try to refresh token and retry once
            if getattr(e, 'status_code', None) in (401, 403):
                current_app.logger.info(f"OpenSubtitles auth error during download, attempting token refresh...")
                try:
                    await self._refresh_token(user, creds)
                    # Retry with new token
                    temp_user = TempUser(creds['token'], creds['base_url'])
                    result = await opensubtitles_client.request_download_link(int(subtitle_id), temp_user)
                    return result.get('link')
                except Exception as refresh_error:
                    current_app.logger.error(f"Token refresh failed: {refresh_error}")
            raise ProviderDownloadError(str(e), self.name, getattr(e, 'status_code', None))
    
    def get_settings_template(self) -> str:
        """Get settings template path"""
        return 'providers/opensubtitles_form.html'
    
    def _convert_languages(self, languages: List[str]) -> str:
        """Convert ISO 639-3 to ISO 639-1 for OpenSubtitles"""
        converted = []
        for lang in languages:
            if lang in _TO_OPENSUBTITLES:
                converted.append(_TO_OPENSUBTITLES[lang])
            else:
                try:
                    converted.append(Lang(lang).pt1)
                except LANGUAGE_ERRORS:
                    current_app.logger.warning(f"Could not convert language {lang}")
                    converted.append(lang)
        return ','.join(converted)
    
    def _convert_from_provider_language(self, lang_code: str) -> str:
        """Convert OpenSubtitles ISO 639-1 to ISO 639-3"""
        if lang_code.lower() in _FROM_OPENSUBTITLES:
            return _FROM_OPENSUBTITLES[lang_code.lower()]
        elif len(lang_code) == 2:
            try:
                return Lang(lang_code).pt3
            except LANGUAGE_ERRORS:
                current_app.logger.warning(f"Could not convert language {lang_code} to ISO 639-3")
                return lang_code
        return lang_code
    
    def _parse_results(self, api_response: Dict, query: Optional[str] = None, season: Optional[int] = None, episode: Optional[int] = None) -> List[SubtitleResult]:
        """Parse OpenSubtitles API response to SubtitleResult objects"""
        results = []
        
        if not api_response or not api_response.get('data'):
            return results
        
        for item in api_response['data']:
            attrs = item.get('attributes', {})
            
            # Filter by parent_title when searching by query (title)
            if query:
                feature_details = attrs.get('feature_details', {})
                if feature_details:
                    parent_title = feature_details.get('parent_title', '')
                    # Check if query is in parent_title (case insensitive)
                    if parent_title and query.lower() not in parent_title.lower():
                        continue
            
            files = attrs.get('files', [])
            
            if not files:
                continue
            
            file_info = files[0]
            file_id = file_info.get('file_id')
            
            if not file_id:
                continue
            
            # Convert language from ISO 639-1 to ISO 639-3
            lang_code = attrs.get('language', '')
            lang_code = self._convert_from_provider_language(lang_code)
            
            results.append(SubtitleResult(
                provider_name=self.name,
                subtitle_id=str(file_id),
                language=lang_code,
                release_name=file_info.get('file_name'),
                uploader=attrs.get('uploader', {}).get('name'),
                download_count=attrs.get('download_count'),
                rating=attrs.get('ratings'),
                hearing_impaired=attrs.get('hearing_impaired', False),
                ai_translated=attrs.get('ai_translated', False) or attrs.get('machine_translated', False),
                fps=attrs.get('fps'),
                forced=attrs.get('foreign_parts_only', False),
                metadata={
                    'hash_match': attrs.get('moviehash_match', False),
                    'url': attrs.get('url'),
                    'original_file_id': file_id
                }
            ))
        
        return results

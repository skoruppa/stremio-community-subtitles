import asyncio
import aiohttp
from typing import List, Optional
from quart import current_app
from ..base import BaseSubtitleProvider, SubtitleResult, ProviderAuthError, ProviderDownloadError
from .client import SubSourceClient


# Language mapping: ISO 639-3 -> SubSource language names
LANGUAGE_MAP = {
    'eng': 'english',
    'pol': 'polish',
    'spa': 'spanish',
    'fra': 'french',
    'deu': 'german',
    'ita': 'italian',
    'por': 'portuguese',
    'pob': 'brazilian_portuguese',
    'rus': 'russian',
    'jpn': 'japanese',
    'zho': 'chinese',
    'kor': 'korean',
    'ara': 'arabic',
    'hin': 'hindi',
    'tur': 'turkish',
    'nld': 'dutch',
    'swe': 'swedish',
    'nor': 'norwegian',
    'dan': 'danish',
    'fin': 'finnish',
    'ces': 'czech',
    'slk': 'slovak',
    'hun': 'hungarian',
    'ron': 'romanian',
    'bul': 'bulgarian',
    'ell': 'greek',
    'heb': 'hebrew',
    'tha': 'thai',
    'vie': 'vietnamese',
    'ind': 'indonesian',
    'msa': 'malay',
    'ukr': 'ukrainian',
    'srp': 'serbian',
    'hrv': 'croatian',
    'bos': 'bosnian',
    'slv': 'slovenian',
    'est': 'estonian',
    'lav': 'latvian',
    'lit': 'lithuanian',
    'fas': 'farsi_persian',
    'pus': 'pashto',
    'urd': 'urdu',
    'ben': 'bengali',
    'mya': 'burmese',
    'cat': 'catalan',
    'eus': 'basque',
    'epo': 'espranto',
    'mkd': 'macedonian',
    'tel': 'telugu',
    'mal': 'malayalam',
    'sqi': 'albanian',
    'sin': 'sinhala',
    'mon': 'mongolian',
}


class SubSourceProvider(BaseSubtitleProvider):
    name = 'subsource'
    display_name = 'SubSource'
    badge_color = '#7647cc'
    requires_auth = True
    supports_search = True
    supports_hash_matching = False
    can_return_ass = True
    has_additional_settings = True
    returns_zip = True
    
    async def authenticate(self, user, credentials: dict) -> dict:
        """Authenticate with SubSource API"""
        api_key = credentials.get('api_key', '').strip()
        
        if not api_key:
            raise ProviderAuthError("API key is required")
        
        # Test API key with random IMDb ID to avoid rate limiting
        try:
            import random
            test_ids = ['tt0111161', 'tt0068646', 'tt0468569', 'tt0167260', 'tt0110912', 'tt0120737', 'tt0109830', 'tt0137523', 'tt1375666', 'tt0080684',
                        'tt0133093', 'tt0099685', 'tt0073486', 'tt0114369', 'tt0047478', 'tt0317248', 'tt0102926', 'tt0816692', 'tt0245429', 'tt0120815']
            test_id = random.choice(test_ids)
            
            client = SubSourceClient(api_key)
            await client.search_movie(test_id)
        except aiohttp.ClientResponseError as e:
            if e.status in (401, 403):
                raise ProviderAuthError("Invalid API key")
            current_app.logger.warning(f"SubSource API key check skipped, API returned {e.status}")
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            current_app.logger.warning(f"SubSource API key check skipped: {type(e).__name__}")
        
        return {
            'api_key': api_key,
            'active': True
        }
    
    async def logout(self, user) -> None:
        """Logout from SubSource"""
        creds = await self.get_credentials(user)
        if creds:
            creds['active'] = False
            creds['api_key'] = None
            await self.save_credentials(user, creds)
    
    async def is_authenticated(self, user) -> bool:
        """Check if user is authenticated"""
        creds = await self.get_credentials(user)
        return creds and creds.get('active') and creds.get('api_key')
    
    async def search(self, user, imdb_id: str = None, query: str = None, languages: List[str] = None, 
               season: int = None, episode: int = None, content_type: str = None, **kwargs) -> List[SubtitleResult]:
        """Search for subtitles"""
        if not imdb_id and not query:
            return []
        
        creds = await self.get_credentials(user)
        if not creds or not creds.get('api_key'):
            raise ProviderAuthError("Not authenticated")
        
        try:
            client = SubSourceClient(creds['api_key'])
            
            # Search for movie/series
            movie = await client.search_movie(imdb_id=imdb_id, query=query, season=season, content_type=content_type)
            if not movie:
                return []
            
            movie_id = movie['movieId']
            
            # Get subtitles for each language with pagination
            async def search_language(lang_code):
                results = []
                subsource_lang = LANGUAGE_MAP.get(lang_code)
                if not subsource_lang:
                    return results
                
                page = 1
                max_pages = 3  # Limit to first 3 pages
                
                while page <= max_pages:
                    response = await client.get_subtitles(movie_id, subsource_lang, page=page, limit=20)
                    
                    if not response.get('success') or not response.get('data'):
                        break
                    
                    for sub in response['data']:
                        release_info = ' '.join(sub.get('releaseInfo', []))
                        commentary = sub.get('commentary', '')
                        
                        # Filter by episode if provided
                        if episode:
                            import re
                            text_to_check = f"{release_info} {commentary}".lower()
                            
                            # Check for exact episode match with word boundaries
                            season_pattern = f'0*{season}' if season else r'\d{1,2}'
                            episode_patterns = [
                                rf'(?<![a-z0-9])s{season_pattern}[ ._-]?e0*{episode}(?!\d)',  # S01E05
                                rf'(?<![a-z0-9]){season_pattern}x0*{episode}(?!\d)',  # 1x05
                                rf'\bep{episode:03d}\b',  # Ep101
                                rf'\bep{episode:02d}\b',  # Ep01
                                rf'\bep{episode}\b',  # Ep1
                                rf'\bepisode\s+{episode}\b',  # Episode 101
                                rf'\b-\s*{episode:03d}\b',  # - 101
                                rf'\b{episode:03d}\b',  # 101 (standalone)
                                rf'\b{episode:02d}\b',  # 01 (standalone)
                            ]
                            
                            exact_match = any(re.search(pattern, text_to_check) for pattern in episode_patterns)
                            
                            if not exact_match:
                                # Check if it's in a range (e.g., "Ep1-100", "101-148")
                                range_patterns = [
                                    r'ep?(\d+)\s*-\s*e?p?(\d+)',  # Ep1-100, E01-E10
                                    r'(\d+)\s*-\s*(\d+)',  # "101 - 148"
                                ]
                                in_range = False
                                for pattern in range_patterns:
                                    for match in re.finditer(pattern, text_to_check):
                                        start = int(match.group(1))
                                        end = int(match.group(2))
                                        if start <= episode <= end:
                                            in_range = True
                                            break
                                    if in_range:
                                        break
                                
                                if not in_range:
                                    continue  # Skip this subtitle
                        
                        # Build uploader name
                        uploader = None
                        if sub.get('contributors'):
                            uploader = sub['contributors'][0].get('displayname')
                        
                        # Calculate rating (good / total)
                        rating = 0.0
                        rating_data = sub.get('rating', {})
                        if rating_data.get('total', 0) > 0:
                            rating = rating_data.get('good', 0) / rating_data['total']
                        
                        results.append(SubtitleResult(
                            subtitle_id=str(sub['subtitleId']),
                            release_name=release_info or f"SubSource {sub['subtitleId']}",
                            language=lang_code,
                            uploader=uploader,
                            rating=rating,
                            download_count=sub.get('downloads', 0),
                            hearing_impaired=sub.get('hearingImpaired', False),
                            ai_translated=False,
                            forced=sub.get('foreignParts', False),
                            provider_name=self.name,
                            metadata={
                                'movie_id': movie_id,
                                'files': sub.get('files', 1),
                                'framerate': sub.get('framerate'),
                                'production_type': sub.get('productionType'),
                                'release_type': sub.get('releaseType'),
                                'commentary': sub.get('commentary')
                            }
                        ))
                    
                    # Check if there are more pages
                    pagination = response.get('pagination', {})
                    if page >= pagination.get('pages', 1):
                        break
                    
                    page += 1
                
                return results
            
            by_language = await asyncio.gather(*[search_language(code) for code in (languages or ['eng'])])
            return [result for results in by_language for result in results]
            
        except Exception as e:
            error_msg = str(e) or type(e).__name__
            if '429' in error_msg or 'Too Many Requests' in error_msg:
                current_app.logger.debug(f"SubSource rate limited: {error_msg}")
            else:
                current_app.logger.debug(f"SubSource search failed: {error_msg}")
            raise
    
    async def get_download_url(self, user, subtitle_id: str) -> str:
        """SubSource doesn't provide direct URLs, must use download_subtitle() method"""
        # Return None to indicate that download must be handled via download_subtitle()
        return None
    
    async def download_subtitle(self, user, subtitle_id: str) -> bytes:
        """Download subtitle ZIP file"""
        creds = await self.get_credentials(user)
        if not creds or not creds.get('api_key'):
            raise ProviderAuthError("Not authenticated")
        
        try:
            client = SubSourceClient(creds['api_key'])
            return await client.download_subtitle(int(subtitle_id))
        except Exception as e:
            current_app.logger.error(f"SubSource download failed: {e}")
            raise ProviderDownloadError(f"Failed to download subtitle: {str(e)}")
    
    def get_settings_template(self) -> str:
        """Get settings template path"""
        return 'providers/subsource_form.html'

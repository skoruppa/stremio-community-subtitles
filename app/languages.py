from itertools import chain, takewhile

from iso639 import Lang
from iso639.exceptions import DeprecatedLanguageValue, InvalidLanguageValue
from quart import current_app, request

# List of languages for subtitles
# Format: (language_code, language_name) - Using ISO 639-2 codes
LANGUAGES = [
    ('eng', 'English'),
    ('pol', 'Polski'),
    ('spa', 'Español'),
    ('spl', 'Español (Latinoamérica)'),
    ('fra', 'Français'),
    ('deu', 'Deutsch'),
    ('ita', 'Italiano'),
    ('por', 'Português'),
    ('pob', 'Português (Brasil)'),
    ('rus', 'Русский'),
    ('jpn', '日本語'),
    ('zho', '中文'),  # ISO 639-2/T for Chinese
    ('kor', '한국어'),
    ('ara', 'العربية'),
    ('hin', 'हिन्दी'),
    ('tur', 'Türkçe'),
    ('nld', 'Nederlands'),
    ('swe', 'Svenska'),
    ('nor', 'Norsk'),
    ('dan', 'Dansk'),
    ('fin', 'Suomi'),
    ('ces', 'Čeština'),
    ('slk', 'Slovenčina'),
    ('hun', 'Magyar'),
    ('ron', 'Română'),
    ('bul', 'Български'),
    ('ell', 'Ελληνικά'),
    ('heb', 'עברית'),
    ('tha', 'ไทย'),
    ('vie', 'Tiếng Việt'),
    ('ind', 'Bahasa Indonesia'),
    ('msa', 'Bahasa Melayu'),    # ISO 639-2/T for Malay
    ('ukr', 'Українська'),
    ('srp', 'Српски'),
    ('hrv', 'Hrvatski'),
    ('bos', 'Bosanski'),
    ('slv', 'Slovenščina'),
    ('est', 'Eesti'),
    ('lav', 'Latviešu'),
    ('lit', 'Lietuvių'),
    ('fas', 'فارسی'),  # ISO 639-2/B for Persian (Farsi)
    ('pus', 'پښتو'),  # Pashto
    ('urd', 'اردو'),
    ('ben', 'বাংলা'),
    ('mya', 'မြန်မာ'), # ISO 639-2/T for Burmese
    ('cat', 'Català'),
    ('eus', 'Euskara'),
    ('epo', 'Esperanto'),
    ('mkd', 'Македонски'),
    ('tel', 'తెలుగు'), 
    ('mal', 'മലയാളം'),
    ('sqi', 'Shqip'),
    ('sin', 'සිංහල'),  # Sinhala (Sri Lanka)
    ('mon', 'Монгол')  # Mongolian
]

# Dictionary for quick lookups
LANGUAGE_DICT = dict(LANGUAGES)

# ISO 639-3 code → flag emoji (for UI display)
LANGUAGE_FLAGS = {
    'eng': '🇬🇧', 'pol': '🇵🇱', 'spa': '🇪🇸', 'spl': '🇲🇽', 'fra': '🇫🇷', 'deu': '🇩🇪',
    'ita': '🇮🇹', 'por': '🇵🇹', 'pob': '🇧🇷', 'rus': '🇷🇺', 'jpn': '🇯🇵',
    'zho': '🇨🇳', 'kor': '🇰🇷', 'ara': '🇸🇦', 'hin': '🇮🇳', 'tur': '🇹🇷',
    'nld': '🇳🇱', 'swe': '🇸🇪', 'nor': '🇳🇴', 'dan': '🇩🇰', 'fin': '🇫🇮',
    'ces': '🇨🇿', 'slk': '🇸🇰', 'hun': '🇭🇺', 'ron': '🇷🇴', 'bul': '🇧🇬',
    'ell': '🇬🇷', 'heb': '🇮🇱', 'tha': '🇹🇭', 'vie': '🇻🇳', 'ind': '🇮🇩',
    'msa': '🇲🇾', 'ukr': '🇺🇦', 'srp': '🇷🇸', 'hrv': '🇭🇷', 'slv': '🇸🇮',
    'est': '🇪🇪', 'lav': '🇱🇻', 'lit': '🇱🇹', 'fas': '🇮🇷', 'pus': '🇦🇫',
    'urd': '🇵🇰', 'ben': '🇧🇩', 'mya': '🇲🇲', 'cat': '🇪🇸', 'eus': '🇪🇸',
    'mkd': '🇲🇰', 'tel': '🇮🇳', 'sqi': '🇦🇱', 'sin': '🇱🇰', 'mon': '🇲🇳',
    'bos': '🇧🇦', 'mal': '🇮🇳',
}


def get_language_name(code):
    """Get language name from language code."""
    return LANGUAGE_DICT.get(code, code)


LANGUAGE_ERRORS = (DeprecatedLanguageValue, InvalidLanguageValue)
_BROWSER_CODES = {'in': 'id', 'iw': 'he', 'nb': 'no', 'nn': 'no'}
_EUROPEAN_SPANISH = ('', 'ES', 'EA', 'IC')


def subtitle_codes(tag):
    language, _, territory = tag.replace('_', '-').partition('-')
    if language == 'pt':
        return ['pob', 'por'] if territory.upper() == 'BR' else ['por', 'pob']
    if language == 'es':
        return ['spa', 'spl'] if territory.upper() in _EUROPEAN_SPANISH else ['spl', 'spa']
    try:
        return [Lang(_BROWSER_CODES.get(language, language)).pt3]
    except LANGUAGE_ERRORS:
        return []


def likely_first(codes):
    translated = {code for tag in current_app.config['LANGUAGES'] for code in subtitle_codes(tag)}
    tags = list(request.accept_languages.values())
    browser = [subtitle_codes(tag) for tag in tags]
    missing_on_site = takewhile(translated.isdisjoint, browser)
    chosen = request.cookies.get('lang', '')
    if chosen == 'es':
        chosen = next((tag for tag in tags if tag.startswith('es')), chosen)
    likely = list(chain(*missing_on_site, subtitle_codes(chosen), *browser))
    return sorted(codes, key=lambda code: likely.index(code) if code in likely else len(likely))

import re

_TAG_EXTENSION = re.compile(r'\.[a-z][a-z0-9]{1,4}$')
_CRC = re.compile(r'[\[(][0-9a-f]{8}[\])]')
_FRAME_RATE = re.compile(r'(?<![0-9])(?:23\.976?|23\.98|29\.97|59\.94|(?:24|25|30|50|60)\.000?)(?:\s*fps)?(?![0-9])')
_AUDIO_CHANNELS = re.compile(r'(?<![0-9])[257]\.[01](?![0-9])')
_CODEC = re.compile(r'[hx]\.?26[45]|\d{1,2}[ .-]?bits?')
_VERSION_SUFFIX = re.compile(r'(?<=\d)v\d(?![0-9])')
_SEPARATORS = re.compile(r'[._]+')
_RESOLUTION = re.compile(r'(?<![a-z0-9])(?:\d{3,4}[pi]|\d{3,4}x\d{3,4}|[248]k)(?![a-z0-9])')
_SEASON_EPISODE = re.compile(r'(?<![a-z0-9])s(\d{1,2})\s*e(\d{1,4})(?:\s*(?:-|~|e)\s*e?(\d{1,4}))?(?![0-9])')
_CROSS_EPISODE = re.compile(r'(?<![a-z0-9])(\d{1,2})x(\d{2,3})(?![a-z0-9])')
_NEXT_SEASON = r'\s*\d{1,2}(?!\d|\s*(?:de\s+)?ep)'
_SEASON_RANGE = rf'\d{{1,2}}(?!\d)(?:\s*[-~]{_NEXT_SEASON})?'
_SEASON_LIST = rf'\d{{1,2}}(?!\d)(?:\s*(?:[-~,&+]|si|și|and){_NEXT_SEASON})*'
_NAMED_SEASONS = re.compile(rf'(?<![a-z])(?:(?:sezoanele|seasons)\s*({_SEASON_LIST})|(?:sezonul|sezon|season)\s*({_SEASON_RANGE}))')
_SHORT_SEASONS = re.compile(r'(?<![a-z0-9])s(\d{1,2})(?!\d)(?:\s*[-~]\s*s(\d{1,2})(?!\d))?')
_FULL_SEASON = re.compile(rf'(?<![a-z])(?:sezoanele|sezonul|sezon)\s*{_SEASON_LIST}\s*complete?(?![a-z])')
_SEASON_WORD = re.compile(rf'(?<![a-z])(?:sezoanele\s*{_SEASON_LIST}|(?:season|saison|sezonul|sezon|series|part|cour|vol(?:ume)?)\s*\d+)')
_EPISODE_MARKER = re.compile(r'(?<![a-z])(?:(?:episode|episodio|odcinek|odc|folge|ep)\s*|e|#)(\d{1,4})(?![0-9])')
_RANGE = re.compile(r'(?<![a-z0-9])(\d{1,4})\s*[-~]\s*(\d{1,4})(?![a-z0-9])')
_NUMBER = re.compile(r'(?<![a-z0-9])(\d{1,4})(?![a-z0-9])')


def _normalize(name):
    name = name.strip().lower()
    name = _TAG_EXTENSION.sub('', name)
    name = _CRC.sub(' ', name)
    name = _FRAME_RATE.sub(' ', name)
    name = _AUDIO_CHANNELS.sub(' ', name)
    name = _CODEC.sub(' ', name)
    name = _VERSION_SUFFIX.sub('', name)
    name = _SEPARATORS.sub(' ', name)
    return _RESOLUTION.sub(' ', name)


def _season_episodes(name):
    episodes = []
    for season, first, last in _SEASON_EPISODE.findall(name):
        first = int(first)
        last = int(last) if last else first
        episodes.append((int(season), first, max(first, last)))
    for season, episode in _CROSS_EPISODE.findall(name):
        episodes.append((int(season), int(episode), int(episode)))
    return episodes


def release_seasons(name):
    if not name:
        return set()
    name = _normalize(name)
    seasons = {season for season, _, _ in _season_episodes(name)}
    for first, last in _SHORT_SEASONS.findall(name):
        seasons.update(range(int(first), int(last or first) + 1))
    for season_list, season_range in _NAMED_SEASONS.findall(name):
        for part in re.split(r'[,&+]|si|și|and', season_list or season_range):
            first, *rest = [int(n) for n in re.findall(r'\d+', part)]
            seasons.update(range(first, (rest[-1] if rest else first) + 1))
    return seasons


def _bare_episode_numbers(name):
    name = _SEASON_WORD.sub(' ', name)
    ranges = []

    def take_range(match):
        first, last = int(match.group(1)), int(match.group(2))
        if first < last:
            ranges.append((first, last))
            return ' '
        return match.group(0)

    name = _RANGE.sub(take_range, name)
    numbers = {int(n) for n in _EPISODE_MARKER.findall(name)}
    numbers.update(int(n) for n in _NUMBER.findall(name))
    return numbers, ranges


def _is_year(number):
    return 1900 <= number <= 2099


def numbers_outside_episode(video_filename, *episodes):
    if not video_filename:
        return set()
    name = _normalize(video_filename)
    if _season_episodes(name):
        name = _SEASON_EPISODE.sub(' ', name)
        name = _CROSS_EPISODE.sub(' ', name)
    numbers, _ = _bare_episode_numbers(name)
    return {n for n in numbers if n not in episodes}


def _segment_matches(segment, season, episode, ignored_numbers, alternate_episode):
    name = _normalize(segment)
    labelled = _season_episodes(name)
    comparable = [
        (first, last)
        for release_season, first, last in labelled
        if season is None or release_season == season
    ]
    if comparable:
        return any(first <= episode <= last for first, last in comparable)
    if labelled or season not in (None, 1) or _FULL_SEASON.search(name):
        return True

    numbers, ranges = _bare_episode_numbers(name)
    accepted = {episode, alternate_episode} - {None}
    if accepted & numbers or any(first <= ep <= last for ep in accepted for first, last in ranges):
        return True
    meaningful = {n for n in numbers if n not in ignored_numbers and not _is_year(n)}
    return not meaningful and not ranges


def _numbering_evidence(segment, season, episode, continuous, source_episode, ignored_numbers):
    name = _normalize(segment)
    labelled = _season_episodes(name)
    numbers, ranges = _bare_episode_numbers(_CROSS_EPISODE.sub(' ', _SEASON_EPISODE.sub(' ', name)))
    spans = [(first, last) for _season, first, last in labelled] + ranges
    if continuous in numbers or any(first <= continuous <= last for first, last in spans):
        return 'continuous'
    if any(labelled_season == season and first <= episode <= last for labelled_season, first, last in labelled):
        return 'season'
    if labelled:
        return 'other'
    if {episode, source_episode} & numbers or any(first <= episode <= last for first, last in ranges):
        return 'season'
    if ranges or any(n not in ignored_numbers and not _is_year(n) for n in numbers):
        return 'other'
    return 'unknown'


def numbering_evidence(release_name, season, episode, continuous, source_episode=None, ignored_numbers=frozenset()):
    found = {_numbering_evidence(segment, season, episode, continuous, source_episode, ignored_numbers)
             for segment in (release_name or '').split(';') if segment.strip()} or {'unknown'}
    return next(evidence for evidence in ('continuous', 'season', 'unknown', 'other') if evidence in found)


def release_matches_episode(release_name, season, episode, ignored_numbers=frozenset(), alternate_episode=None):
    if not release_name or not episode:
        return True
    segments = [s for s in release_name.split(';') if s.strip()] or [release_name]
    return any(_segment_matches(s, season, episode, ignored_numbers, alternate_episode) for s in segments)


_DASH_NUMBER = re.compile(r'(?:^|\s)-\s*(\d{1,4})(?![a-z0-9])')
_TRAILING_NUMBER = re.compile(r'-\s*(\d{1,4})\s*(?:$|[\[(])')
_LEADING_NUMBER = re.compile(r'\s*(\d{1,4})(?![a-z0-9])')


def _unlabelled_season(folder, filename):
    for name in (filename, folder):
        seasons = release_seasons(name)
        if len(seasons) == 1:
            return seasons.pop()
    return None


def _pick_unlabelled_episode(name, numbers, column):
    marked = _EPISODE_MARKER.findall(name)
    if marked:
        return int(marked[0])
    if column is not None:
        return numbers[column]
    if len(numbers) == 1:
        return numbers[0]
    found = _TRAILING_NUMBER.search(name) or _LEADING_NUMBER.match(name) or _DASH_NUMBER.search(name)
    return int(found.group(1)) if found else None


def guess_episodes(paths):
    guesses = [None] * len(paths)
    unlabelled = {}
    for index, path in enumerate(paths):
        folder, _, filename = path.replace('\\', '/').rpartition('/')
        name = _normalize(filename)
        labelled = _season_episodes(name)
        if labelled:
            guesses[index] = {'season': labelled[0][0], 'episode': labelled[0][1], 'labelled': True}
            continue
        season = _unlabelled_season(folder, filename)
        name = _SHORT_SEASONS.sub(' ', _SEASON_WORD.sub(' ', name))
        numbers = [int(n) for n in _NUMBER.findall(name) if not _is_year(int(n))]
        unlabelled[index] = season, name, numbers

    column = None
    lengths = {len(numbers) for _, _, numbers in unlabelled.values()}
    if len(unlabelled) > 1 and len(lengths) == 1 and lengths != {0}:
        columns = list(zip(*(numbers for _, _, numbers in unlabelled.values())))
        spread = [len(set(values)) for values in columns]
        if max(spread) > 1:
            column = spread.index(max(spread))

    for index, (season, name, numbers) in unlabelled.items():
        guesses[index] = {'season': season, 'episode': _pick_unlabelled_episode(name, numbers, column), 'labelled': False}
    return guesses

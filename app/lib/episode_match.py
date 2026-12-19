"""Season/episode markers in subtitle file names."""
import os
import re

# "S02E01", "s2.e1", "s02_e01" or "2x01" in a file name. The left guard keeps
# "1920x1080" and "x264" from reading as season x episode.
_SEASON_EPISODE_RE = re.compile(
    r'(?:^|[^a-z0-9])s(\d{1,2})[ ._-]?e(\d{1,3})(?!\d)'
    r'|(?:^|[^a-z0-9])(\d{1,2})x(\d{1,3})(?!\d)',
    re.IGNORECASE,
)


def parse_season_episode(name: str):
    """(season, episode) from an explicit SxxEyy / NxNN marker, else None."""
    match = _SEASON_EPISODE_RE.search(os.path.basename(name))
    if not match:
        return None
    season, episode = (match.group(1), match.group(2)) if match.group(1) else (match.group(3), match.group(4))
    return int(season), int(episode)


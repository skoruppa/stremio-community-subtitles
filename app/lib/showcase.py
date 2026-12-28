import random
import re

_TITLES = {
    'movie': [
        ('tt1375666', 'Inception', 2010), ('tt0816692', 'Interstellar', 2014), ('tt6751668', 'Parasite', 2019),
        ('tt8946378', 'Knives Out', 2019), ('tt15239678', 'Dune: Part Two', 2024), ('tt0133093', 'The Matrix', 1999),
    ],
    'series': [
        ('tt5753856', 'Dark', 2017), ('tt11280740', 'Severance', 2022), ('tt0903747', 'Breaking Bad', 2008),
        ('tt3581920', 'The Last of Us', 2023), ('tt7366338', 'Chernobyl', 2019), ('tt4574334', 'Stranger Things', 2016),
    ],
    'anime': [
        ('tt0388629', 'One Piece', 1999), ('tt13706018', 'Spy x Family', 2022), ('tt2560140', 'Attack on Titan', 2013),
        ('tt0213338', 'Cowboy Bebop', 1998), ('tt0877057', 'Death Note', 2006), ('tt21209876', 'Solo Leveling', 2024),
    ],
}


def _slide(kind, title_id, name, year, providers):
    season = 1 if kind == 'series' else None
    episode = None if kind == 'movie' else random.randint(1, 5 if kind == 'series' else 12)
    marker = {'movie': f'{year}', 'series': f'S01E{episode or 0:02d}', 'anime': f'E{episode or 0:02d}'}[kind]
    dotted = '.'.join(re.findall(r'\w+', name))
    return {
        'kind': kind, 'name': name, 'year': year, 'season': season, 'episode': episode,
        'poster': f'https://images.metahub.space/poster/small/{title_id}/img',
        'chosen': f'{dotted}.{marker}.1080p.WEB-DL',
        'others': list(zip((f'{dotted}.{marker}.720p.WEBRip', f'{dotted}.{marker}.1080p.BluRay'), providers)),
    }


def random_slides(providers, per_kind=2):
    picked = [(kind, *title) for kind, titles in _TITLES.items() for title in random.sample(titles, per_kind)]
    random.shuffle(picked)
    return [_slide(*title, random.sample(providers, min(2, len(providers)))) for title in picked]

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

_SCENES = {
    'auto': [
        [('community', 'fits'), ('provider', None), ('provider', 'ai')],
        [('provider', 'fits'), ('community', None), ('provider', None)],
        [('provider', 'fits'), ('provider', 'hi'), ('provider', None)],
    ],
    'manual': [
        [('own', None), ('provider', None), ('provider', None)],
        [('provider', None), ('community', None), ('provider', 'ai')],
        [('community', None), ('provider', 'hi'), ('provider', None)],
    ],
}
_RELEASES = ['2160p.WEB-DL', '1080p.WEB-DL', '1080p.BluRay', '1080p.WEBRip', '720p.WEBRip']


def _slide(title, picked, scene, all_results, providers):
    kind, title_id, name, year = title
    season = 1 if kind == 'series' else None
    episode = None if kind == 'movie' else random.randint(1, 5 if kind == 'series' else 12)
    marker = {'movie': f'{year}', 'series': f'S01E{episode or 0:02d}', 'anime': f'E{episode or 0:02d}'}[kind]
    release = '.'.join([*re.findall(r'\w+', name), marker])
    sources = iter(random.sample(providers, len(scene)))
    subtitles = [
        {'name': f'{release}.{quality}', 'source': next(sources) if source == 'provider' else source, 'label': label}
        for (source, label), quality in zip(scene, random.sample(_RELEASES, len(scene)))
    ]
    return {
        'kind': kind, 'name': name, 'year': year, 'season': season, 'episode': episode, 'picked': picked,
        'all_results': all_results,
        'poster': f'https://images.metahub.space/poster/small/{title_id}/img',
        'chosen': subtitles[0], 'others': subtitles[1:],
    }


def random_slides(providers):
    titles = [(kind, *title) for kind, options in _TITLES.items() for title in random.sample(options, 2)]
    random.shuffle(titles)
    auto, manual = (random.sample(scenes, len(scenes)) for scenes in _SCENES.values())
    scenes = [(picked, scene) for pair in zip(auto, manual) for picked, scene in zip(_SCENES, pair)]
    start = random.choice((0, 2))
    return [
        _slide(title, picked, scene, (index + start) % 4 in (0, 3), providers)
        for index, (title, (picked, scene)) in enumerate(zip(titles, scenes))
    ]

(() => {
    const config = JSON.parse(document.getElementById('uploadConfig').textContent);
    const text = config.text;
    const $ = (id) => document.getElementById(id);
    const MAX_OPTIONS = 4000;
    const MAX_BOXES = 60;

    let results = null;
    let kind = 'all';
    let query = '';
    let searchTimer = null;
    let searchRequest = null;
    let title = null;
    let context = {};
    let details = null;
    let files = [];
    let rows = [];
    let season = null;
    let seasonNumbers = [];
    let lastSeason = null;
    let loadId = 0;

    const fill = (template, values) => template.replace(/\{(\w+)\}/g, (match, key) => values[key] ?? match);
    const show = (id, visible) => { $(id).hidden = !visible; };

    const el = (tag, props = {}, ...children) => {
        const node = document.createElement(tag);
        for (const [key, value] of Object.entries(props)) {
            if (key === 'text') node.textContent = value;
            else if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
            else if (value !== null && value !== undefined) node.setAttribute(key, value);
        }
        node.append(...children.filter(Boolean));
        return node;
    };

    const poster = (item, size) => {
        const box = el('span', {class: `poster poster-${size}`, 'aria-hidden': 'true'}, el('i', {class: 'fas fa-film'}));
        if (item.poster) {
            const image = el('img', {alt: '', decoding: 'async', onerror: () => image.remove()});
            image.src = item.poster;
            box.append(image);
        }
        return box;
    };

    const placeOf = (item) => {
        if (item.episode === null || item.episode === undefined) return '';
        return fill(item.season === null || item.season === undefined ? text.episode : text.seasonEpisode, item);
    };

    const heading = (item, className) => {
        const node = el('span', {class: className, text: item.name.replace(` (${item.year})`, '')});
        if (item.year) node.append(' ', el('span', {class: 'title-year', text: `(${item.year})`}));
        return node;
    };

    const describe = (item) => {
        const parts = [];
        const seasons = (item.seasons || []).filter((entry) => entry.number > 0).length;
        if (seasons) parts.push(fill(text.seasons, {n: seasons}));
        if (item.episodes) parts.push(fill(text.episodes, {n: item.episodes}));
        if (item.alt) parts.push(item.alt);
        return parts.join(' \u00b7 ');
    };

    const kindTag = (item) => el('span', {class: `tag tag-${item.kind}`, text: text.kinds[item.kind]});
    const summary = (item) => el('span', {class: 'tags muted'}, kindTag(item), describe(item));

    const request = async (url, options = {}) => {
        let response;
        try {
            response = await fetch(url, {...options, headers: {Accept: 'application/json', ...options.headers}});
        } catch (error) {
            if (error.name === 'AbortError') throw error;
            throw new Error(text.offline);
        }
        const isJson = (response.headers.get('Content-Type') || '').includes('application/json');
        const data = isJson ? await response.json() : null;
        if (!response.ok || !isJson) throw new Error(data?.error || text.failed);
        return data;
    };

    const post = (url, body) => request(url, {method: 'POST', body, headers: {'X-CSRFToken': config.csrf}});

    const showErrors = (messages) => {
        $('uploadErrors').replaceChildren(...messages.map((message) => el('div', {text: message})));
        show('uploadErrors', messages.length > 0);
    };

    const renderResults = () => {
        const searching = query.length >= 2;
        show('uploadRecent', !searching && $('uploadRecent').querySelector('button') !== null);
        const found = (results?.results || []).filter((item) => kind === 'all' || item.kind === kind).slice(0, 12);
        show('uploadResults', searching && found.length > 0);
        $('uploadResults').replaceChildren(...found.map((item) => el('button', {
            type: 'button', class: 'upload-result', onclick: () => pick(item, {season: results.season, episode: results.episode})
        },
            poster(item, 'md'),
            el('span', {class: 'upload-result-body'},
                el('span', {class: 'upload-result-name'}, heading(item, 'upload-name'), summary(item)),
                el('span', {class: 'id-chip', text: item.id})
            )
        )));
        const empty = searching && results && !found.length;
        if (empty) {
            $('uploadMessage').textContent = results.error || fill(results.results.length ? text.nothingOfKind : text.nothing, {query});
        }
        show('uploadMessage', Boolean(empty));
    };

    const search = async () => {
        searchRequest?.abort();
        const current = searchRequest = new AbortController();
        show('uploadSearching', true);
        try {
            results = await request(`${config.urls.search}?q=${encodeURIComponent(query)}`, {signal: current.signal});
        } catch (error) {
            if (error.name === 'AbortError') return;
            results = {results: [], error: error.message};
        }
        if (current !== searchRequest) return;
        show('uploadSearching', false);
        renderResults();
    };

    const loadRecent = async () => {
        try {
            const recent = await request(config.urls.recent);
            $('uploadRecent').querySelector('.upload-recent').replaceChildren(...recent.map((item) => el('button', {
                type: 'button', class: 'upload-recent-item', onclick: () => pick(item, item)
            },
                poster(item, 'sm'),
                el('span', {class: 'names'},
                    heading(item, 'fw-semibold d-block'),
                    el('span', {class: 'muted', text: placeOf(item) || text.kinds[item.kind]})
                )
            )));
            renderResults();
        } catch (error) {
            show('uploadRecent', false);
        }
    };

    const renderTitle = () => {
        const place = placeOf(context);
        $('uploadTitle').replaceChildren(
            poster(title, 'lg'),
            el('div', {class: 'names'},
                el('h2', {}, heading(title, '')),
                el('div', {class: 'title-place'}, kindTag(title), place && ' ', place && el('span', {text: place}))
            ),
            el('div', {class: 'names title-card-info'},
                context.file && el('span', {class: 'id-chip file-chip', title: context.file}, el('i', {class: 'fas fa-film', 'aria-hidden': 'true'}), context.file),
                el('span', {class: 'tags muted'}, describe(title), el('span', {class: 'id-chip', text: title.id}),
                    context.hash && el('span', {class: 'id-chip'}, el('i', {class: 'fas fa-hashtag', 'aria-hidden': 'true'}), context.hash))
            ),
            el('button', {type: 'button', class: 'btn btn-outline-warning', onclick: reset},
                el('i', {class: 'fas fa-pen', 'aria-hidden': 'true'}), text.changeTitle)
        );
        show('uploadTitle', true);
        const isMovie = title.type === 'movie';
        $('uploadDropTitle').textContent = isMovie ? text.dropMovie : text.dropSeries;
        $('uploadDropHint').textContent = isMovie ? text.hintMovie : text.hintSeries;
    };

    const loadDetails = async (id, type) => {
        const query = type ? `?type=${type}` : '';
        return request(config.urls.title.replace('TITLE_ID', encodeURIComponent(id)) + query);
    };

    const pick = (item, place = {}) => {
        title = item;
        context = {
            season: place.season ?? null, episode: place.episode ?? null,
            activity: place.activity || null, version: place.version || '',
            file: place.file || '', hash: place.hash || '', fixed: Boolean(place.fixed)
        };
        clearFiles();
        show('uploadSearch', false);
        show('uploadDone', false);
        show('uploadDrop', true);
        renderTitle();
        window.scrollTo({top: 0});
        details = null;
        if (!context.fixed && title.type === 'series') {
            const current = title;
            details = loadDetails(title.id, title.type).then(([full]) => {
                if (title === current && full) {
                    title = Object.assign(current, {seasons: full.seasons, episodes: full.episodes ?? current.episodes});
                    renderTitle();
                }
            }).catch(() => {});
        }
    };

    const reset = () => {
        history.replaceState(null, '', config.urls.page);
        title = null;
        clearFiles();
        for (const id of ['uploadTitle', 'uploadDrop', 'uploadDone']) show(id, false);
        show('uploadSearch', true);
        $('uploadQuery').value = query = '';
        results = null;
        renderResults();
        $('uploadQuery').focus();
        if (!$('uploadRecent').querySelector('button')) loadRecent();
    };

    const clearFiles = () => {
        loadId += 1;
        files = [];
        rows = [];
        $('uploadFiles').value = '';
        show('uploadForm', false);
        show('uploadReading', false);
        showErrors([]);
    };

    const isSeries = () => title.type === 'series' && !context.fixed;
    const hasSeasons = () => isSeries() && title.id.startsWith('tt');
    const seasonsOf = (list) => [...new Set(list.map((row) => row.season).filter((n) => n !== null))].sort((a, b) => a - b);

    const knownEpisodes = (number) => {
        if (hasSeasons()) {
            const found = (title.seasons || []).find((entry) => entry.number === number);
            return new Map(found ? found.episodes : []);
        }
        return new Map(Array.from({length: title.episodes || 0}, (_, i) => [i + 1, '']));
    };

    const seasonsInPlay = () => {
        if (!hasSeasons()) return [null];
        const used = [...new Set(chosen().map((row) => row.number))].sort((a, b) => a - b);
        return used.length || season === 'auto' ? used : [season];
    };

    const seasonName = (number) => number === 0 ? text.specials : fill(text.season, {season: number});
    const picksSeason = () => season === 'auto';

    const contentId = (key) => [title.id, ...key.split(':').filter((part) => part !== '')].join(':');
    const chosen = () => rows.filter((row) => row.key !== null);

    const assign = () => {
        const language = $('uploadLanguage').value;
        const languages = new Set(rows.map((row) => row.language).filter(Boolean));
        const mixed = languages.size > 1 && languages.has(language);
        const fromNames = season === 'auto' && seasonsOf(rows).length > 1;
        for (const row of rows) {
            if (row.touched) continue;
            row.otherLanguage = mixed && row.language !== null && row.language !== language;
            row.key = null;
            row.number = fromNames ? row.season ?? lastSeason : lastSeason;
            if (row.otherLanguage) continue;
            if (!isSeries()) {
                row.key = chosen().length ? null : '';
                continue;
            }
            if (rows.length === 1 && context.episode !== null) {
                row.key = `${row.number ?? ''}:${context.episode}`;
                continue;
            }
            if (row.episode === null || (fromNames && row.season === null)) continue;
            const known = knownEpisodes(row.number);
            if (row.labelled || !known.size || known.has(row.episode)) row.key = `${row.number ?? ''}:${row.episode}`;
        }
    };

    const change = (row, episode) => {
        row.key = episode === null ? null : `${row.number ?? ''}:${episode}`;
        row.touched = true;
        row.otherLanguage = false;
        refresh();
    };

    const episodeField = (row) => {
        const label = fill(text.episodeFor, {name: row.name});
        const episodes = [...knownEpisodes(row.number).keys()];
        const own = row.key === null ? '' : row.key.split(':')[1];
        if (!episodes.length || episodes.length * rows.length > MAX_OPTIONS) {
            const input = el('input', {type: 'number', min: 0, max: 9999, class: 'form-control upload-episode', 'aria-label': label});
            input.value = own;
            input.addEventListener('input', () => change(row, input.value === '' ? null : Number(input.value)));
            return input;
        }
        if (own !== '' && !episodes.includes(Number(own))) episodes.push(Number(own));
        const select = el('select', {class: 'form-select upload-episode', 'aria-label': label},
            el('option', {value: '', text: text.skip}),
            ...episodes.sort((a, b) => a - b).map((episode) => el('option', {value: episode, text: fill(text.episode, {episode})}))
        );
        select.value = own;
        select.addEventListener('change', () => change(row, select.value === '' ? null : Number(select.value)));
        return select;
    };

    const seasonField = (row) => {
        const select = el('select', {class: 'form-select upload-row-season', 'aria-label': fill(text.seasonFor, {name: row.name})},
            ...seasonNumbers.map((number) => el('option', {value: number, text: seasonName(number)})));
        select.value = row.number;
        select.addEventListener('change', () => {
            const episode = row.key === null ? row.episode : Number(row.key.split(':')[1]);
            row.number = Number(select.value);
            change(row, episode);
            const field = episodeField(row);
            row.field.replaceWith(field);
            row.field = field;
        });
        return select;
    };

    const renderRows = () => {
        $('uploadTable').classList.toggle('has-seasons', picksSeason());
        $('uploadRows').replaceChildren(...rows.map((row) => {
            row.field = episodeField(row);
            row.note = el('div', {class: 'upload-note'});
            row.caption = el('span', {class: 'muted upload-caption'});
            return el('tr', {},
                el('td', {}, el('div', {class: 'upload-file', text: row.name}), row.note),
                el('td', {}, el('div', {class: 'upload-pick'}, picksSeason() && seasonField(row), row.field, row.caption))
            );
        }));
        refresh();
    };

    const renderCoverage = () => {
        const covered = new Set(chosen().map((row) => row.key));
        $('uploadCoverage').replaceChildren(...seasonsInPlay().map((number) => {
            const known = [...knownEpisodes(number).keys()];
            if (!known.length || rows.length < 2) return null;
            const has = known.filter((episode) => covered.has(`${number ?? ''}:${episode}`));
            const label = has.length === known.length ? text.complete : fill(text.coverage, {n: has.length, total: known.length});
            const prefix = seasonsInPlay().length > 1 ? `${seasonName(number)}: ` : '';
            return el('div', {class: 'mb-3'},
                el('div', {class: 'fw-semibold mb-2', text: prefix + label}),
                known.length <= MAX_BOXES && el('div', {class: 'upload-boxes', 'aria-hidden': 'true'}, ...known.map((episode) => el('span', {
                    class: has.includes(episode) ? 'is-covered' : '', text: episode
                })))
            );
        }).filter(Boolean));
    };

    const refresh = () => {
        const ready = chosen();
        if (isSeries()) {
            const counts = {};
            for (const row of ready) counts[row.key] = (counts[row.key] || 0) + 1;
            for (const row of rows) {
                const duplicate = row.key !== null && counts[row.key] > 1;
                const unknown = row.key === null && !row.touched && !row.otherLanguage;
                row.note.textContent = duplicate ? text.duplicate
                    : row.key !== null ? contentId(row.key)
                    : row.otherLanguage ? text.otherLanguage : row.touched ? text.skipped : text.unknownEpisode;
                row.note.classList.toggle('warning', duplicate || unknown);
                row.note.classList.toggle('is-id', row.key !== null && !duplicate);
                row.field.classList.toggle('is-unknown', unknown);
                const [number, episode] = (row.key ?? ':').split(':');
                row.caption.textContent = episode ? knownEpisodes(number === '' ? null : Number(number)).get(Number(episode)) || '' : '';
            }
            renderCoverage();
            $('uploadSummary').textContent = fill(text.matched, {n: ready.length, total: rows.length});
        } else {
            $('uploadSummary').textContent = text.ready;
        }
        $('uploadSubmitLabel').textContent = isSeries() && rows.length > 1 ? `${text.upload} (${ready.length})` : text.upload;
        $('uploadSubmit').disabled = !ready.length;
        const skipped = isSeries() ? rows.length - ready.length : 0;
        $('uploadSkipped').textContent = fill(text.skippedFiles, {n: skipped});
        show('uploadSkipped', skipped > 0);
    };

    const renderSeason = () => {
        const inFiles = seasonsOf(rows);
        const known = (title.seasons || []).map((entry) => entry.number);
        const first = known.includes(1) || !known.length ? 1 : known[0];
        season = null;
        lastSeason = null;
        if (hasSeasons()) {
            if (rows.length === 1 && context.season !== null) season = context.season;
            else if (inFiles.length > 1) season = 'auto';
            else season = inFiles[0] ?? context.season ?? first;
            lastSeason = season === 'auto' ? first : season;
        }
        show('uploadSeasonBox', hasSeasons());
        if (!hasSeasons()) return;
        seasonNumbers = [...new Set([...known, ...inFiles, season === 'auto' ? first : season])].sort((a, b) => (a === 0) - (b === 0) || a - b);
        const options = seasonNumbers.map((number) => el('option', {value: number, text: seasonName(number)}));
        if (rows.length > 1 && seasonNumbers.length > 1) options.unshift(el('option', {value: 'auto', text: text.severalSeasons}));
        $('uploadSeason').replaceChildren(...options);
        $('uploadSeason').value = season;
    };

    const renderFiles = () => {
        $('uploadArchive').textContent = files.length === 1 ? files[0].name : fill(text.files, {n: files.length});
        const single = rows.length === 1;
        $('uploadVersion').value = single ? context.version || rows[0].stem : '';
        $('uploadVersion').placeholder = single ? '' : text.versionPlaceholder;
        $('uploadVersionHint').textContent = single ? text.versionOne : text.versionMany;
        show('uploadSeries', isSeries());
        show('uploadMovieFile', !isSeries() && !single);
        $('uploadForm').classList.toggle('is-wide', !isSeries());
        renderSeason();
        assign();
        if (isSeries()) {
            renderRows();
        } else {
            $('uploadMovieSelect').replaceChildren(...rows.map((row, index) => el('option', {value: index, text: row.name})));
            $('uploadMovieSelect').value = rows.findIndex((row) => row.key !== null);
            $('uploadVersion').value = context.version || chosen()[0]?.stem || '';
            $('uploadVersionHint').textContent = text.versionOne;
            refresh();
        }
        show('uploadDrop', false);
        show('uploadForm', true);
    };

    const addFiles = async (list) => {
        const picked = [...list];
        if (!picked.length || !title) return;
        clearFiles();
        const current = loadId;
        const wrong = picked.find((file) => !['zip', 'rar', ...config.extensions].includes(file.name.split('.').pop().toLowerCase()));
        if (wrong) return showErrors([fill(text.wrongType, {name: wrong.name})]);
        if (picked.reduce((sum, file) => sum + file.size, 0) > config.maxBytes - 65536) {
            return showErrors([fill(text.tooLarge, {size: Math.floor(config.maxBytes / 1048576)})]);
        }
        show('uploadReading', true);
        const body = new FormData();
        for (const file of picked) {
            body.append('files', /\.(?:zip|rar)$/i.test(file.name) ? file : new File([], file.name), file.name);
        }
        try {
            const [found] = await Promise.all([post(config.urls.inspect, body), details]);
            if (current !== loadId) return;
            showErrors(found.errors.map((item) => `${item.name}: ${item.error}`));
            if (!found.files.length) return;
            files = picked;
            rows = found.files.map((row) => ({...row, key: null, touched: false}));
            renderFiles();
        } catch (error) {
            if (current === loadId) showErrors([error.message]);
        } finally {
            if (current === loadId) show('uploadReading', false);
        }
    };

    const submit = async (event) => {
        event.preventDefault();
        const ready = chosen();
        if (!ready.length || $('uploadSubmit').disabled) return;
        const body = new FormData($('uploadForm'));
        const used = [...new Set(ready.map((row) => row.file))];
        for (const index of used) body.append('files', files[index], files[index].name);
        body.append('id', title.id);
        body.append('type', context.fixed ? 'movie' : title.type);
        body.append('title', title.name);
        if (context.activity) body.append('activity', context.activity);
        body.append('items', JSON.stringify(ready.map((row) => {
            const [number, episode] = (row.key || ':').split(':').map((part) => part === '' ? null : Number(part));
            return {file: used.indexOf(row.file), entry: row.entry, season: number, episode};
        })));
        showErrors([]);
        $('uploadSubmit').disabled = true;
        show('uploadSending', true);
        $('uploadSubmitLabel').textContent = text.uploading;
        try {
            renderDone(await post(config.urls.submit, body), ready);
        } catch (error) {
            showErrors([error.message]);
            $('uploadErrors').scrollIntoView({block: 'center'});
        } finally {
            show('uploadSending', false);
            refresh();
        }
    };

    const renderDone = (outcome, ready) => {
        const saved = outcome.added + outcome.existing;
        $('uploadDoneIcon').className = `fas ${saved ? 'fa-circle-check' : 'fa-circle-exclamation'}`;
        $('uploadDoneTitle').textContent = saved ? text.done : text.doneNothing;
        const counts = [['added', outcome.added], ['existing', outcome.existing], ['notAdded', outcome.failed.length]]
            .filter(([, n]) => n > 0).map(([key, n]) => fill(text[key], {n})).join(' \u00b7 ');
        $('uploadDoneText').replaceChildren(
            el('span', {class: 'd-block fw-semibold', text: counts}),
            saved > 0 && el('span', {text: outcome.selected ? text.selected : text.notSelected}) || ''
        );
        $('uploadFailed').replaceChildren(...outcome.failed.map((item) => el('li', {text: `${item.name}: ${item.error}`})));
        show('uploadFailed', outcome.failed.length > 0);
        const wholeSeason = hasSeasons() && ready.length > 1;
        $('uploadAgainLabel').textContent = wholeSeason ? text.nextSeason : text.nextFile;
        clearFiles();
        show('uploadDone', true);
        window.scrollTo({top: 0});
    };

    $('uploadQuery').addEventListener('input', () => {
        query = $('uploadQuery').value.trim();
        clearTimeout(searchTimer);
        if (query.length < 2) {
            searchRequest?.abort();
            searchRequest = null;
            show('uploadSearching', false);
            results = null;
            renderResults();
            return;
        }
        searchTimer = setTimeout(search, 250);
    });
    $('uploadFilters').addEventListener('click', (event) => {
        const button = event.target.closest('button');
        if (!button) return;
        kind = button.dataset.kind;
        for (const other of $('uploadFilters').children) other.setAttribute('aria-pressed', other === button);
        renderResults();
    });
    $('uploadFiles').addEventListener('change', (event) => addFiles(event.target.files));
    for (const type of ['dragenter', 'dragover', 'dragleave', 'drop']) {
        document.addEventListener(type, (event) => {
            if (!title || !event.dataTransfer?.types.includes('Files')) return;
            event.preventDefault();
            $('uploadDrop').classList.toggle('is-over', type === 'dragenter' || type === 'dragover');
            if (type === 'drop' && !$('uploadSending').hidden) return;
            if (type === 'drop' && $('uploadDone').hidden) {
                const dropped = [...event.dataTransfer.files];
                show('uploadDrop', true);
                addFiles(dropped);
            }
        });
    }
    $('uploadChangeFiles').addEventListener('click', () => {
        clearFiles();
        show('uploadDrop', true);
    });
    $('uploadSeason').addEventListener('change', (event) => {
        season = event.target.value === 'auto' ? 'auto' : Number(event.target.value);
        if (season !== 'auto') lastSeason = season;
        if (season !== 'auto' || seasonsOf(rows).length > 1) {
            for (const row of rows) row.touched = false;
            assign();
        }
        if (rows.length === 1 && context.season !== season && rows[0].episode !== null) rows[0].key = `${season}:${rows[0].episode}`;
        renderRows();
    });
    $('uploadMovieSelect').addEventListener('change', (event) => {
        rows.forEach((row, index) => { row.key = index === Number(event.target.value) ? '' : null; row.touched = true; });
        if (!context.version) $('uploadVersion').value = chosen()[0].stem;
        refresh();
    });
    $('uploadLanguage').addEventListener('change', () => {
        if (!isSeries() || !rows.length) return;
        assign();
        renderRows();
    });
    $('uploadForm').addEventListener('submit', submit);
    $('uploadAgain').addEventListener('click', () => {
        context = {...context, season: null, episode: null, activity: null, version: '', file: '', hash: ''};
        show('uploadDone', false);
        show('uploadDrop', true);
        renderTitle();
    });
    $('uploadOther').addEventListener('click', reset);

    const start = config.start;
    if (start) {
        const placeholder = {
            id: start.id, type: start.type || 'series', kind: start.id.startsWith('tt') ? start.type || 'series' : 'anime', name: start.id
        };
        if (start.fixed) {
            pick(placeholder, start);
        } else {
            title = placeholder;
            context = {season: start.season, episode: start.episode, file: start.file, hash: start.hash};
            renderTitle();
            loadDetails(start.id, start.type).catch(() => [placeholder]).then(([full]) => pick(full, start));
        }
    } else {
        loadRecent();
        $('uploadQuery').focus();
    }
})();

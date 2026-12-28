(() => {
    const page = document.querySelector('[data-activity]');
    const storageKey = `scs-language:${page.dataset.activity}`;
    const tabs = [...page.querySelectorAll('#languageTabs button')];
    const panels = [...page.querySelectorAll('[data-language-panel]')];

    const showLanguage = (code) => {
        for (const tab of tabs) tab.setAttribute('aria-pressed', tab.dataset.language === code);
        for (const panel of panels) panel.hidden = panel.dataset.languagePanel !== code;
    };

    for (const tab of tabs) {
        tab.addEventListener('click', () => {
            showLanguage(tab.dataset.language);
            sessionStorage.setItem(storageKey, tab.dataset.language);
        });
    }
    const saved = sessionStorage.getItem(storageKey);
    if (tabs.some((tab) => tab.dataset.language === saved)) showLanguage(saved);

    for (const panel of panels) {
        const filters = [...panel.querySelectorAll('[data-filter]')];
        const more = panel.querySelector('[data-more]');
        const list = panel.querySelector('[data-limit]');
        let source = '';
        let expanded = false;

        const render = () => {
            for (const filter of filters) filter.setAttribute('aria-pressed', filter.dataset.filter === source);
            for (const group of panel.querySelectorAll('[data-group]')) {
                group.hidden = source !== '' && (group.dataset.group === 'community') !== (source === 'community');
            }
            if (!list) return;
            const rows = [...list.children];
            const found = rows.filter((row) => !source || row.dataset.source === source);
            const shown = new Set(found.filter((row, index) => expanded || index < Number(list.dataset.limit) || row.classList.contains('is-chosen')));
            for (const row of rows) row.hidden = !shown.has(row);
            panel.querySelector('[data-total]').textContent = found.length;
            more.hidden = shown.size === found.length;
            more.querySelector('span').textContent = more.dataset.more.replace('{n}', found.length - shown.size);
        };

        for (const filter of filters) {
            filter.addEventListener('click', () => {
                source = filter.dataset.filter;
                expanded = false;
                render();
            });
        }
        more?.addEventListener('click', () => {
            const next = list.querySelector('li[hidden]');
            expanded = true;
            render();
            next?.querySelector('button')?.focus();
        });
    }
})();

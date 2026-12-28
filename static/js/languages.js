(() => {
    for (const field of document.querySelectorAll('select[data-languages]')) {
        const chips = document.createElement('ul');
        const picker = document.createElement('select');
        const autosave = field.form.id === 'languageForm';
        const submit = field.form.querySelector('[type="submit"]');
        chips.className = 'chips plain-list mb-3';
        picker.className = 'form-select';
        picker.id = `${field.id}-picker`;
        picker.setAttribute('aria-label', field.dataset.languages);

        const change = (option, selected) => {
            option.selected = selected;
            render();
            picker.focus();
            if (autosave) field.form.requestSubmit();
        };

        const render = () => {
            chips.replaceChildren(...[...field.selectedOptions].map((option) => {
                const chip = document.createElement('li');
                const remove = document.createElement('button');
                remove.type = 'button';
                remove.innerHTML = '<i class="fas fa-xmark" aria-hidden="true"></i>';
                remove.setAttribute('aria-label', field.dataset.remove.replace('{name}', option.text));
                remove.addEventListener('click', () => change(option, false));
                chip.append(option.text, remove);
                return chip;
            }));
            picker.replaceChildren(new Option(field.dataset.languages, ''),
                ...[...field.options].filter((option) => !option.selected).map((option) => new Option(option.text, option.value)));
        };

        picker.addEventListener('change', () => {
            if (picker.value) change([...field.options].find((option) => option.value === picker.value), true);
        });
        render();
        field.hidden = true;
        field.before(chips, picker);
        const label = document.querySelector(`label[for="${field.id}"]`);
        if (label) label.htmlFor = picker.id;
        if (autosave) submit.hidden = true;
        if (field.classList.contains('is-invalid')) picker.classList.add('is-invalid');
    }
})();

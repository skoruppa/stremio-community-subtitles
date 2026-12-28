// Common utility functions

/**
 * Show a Bootstrap toast notification
 * @param {string} message - The message to display
 * @param {string} category - Bootstrap color category (success, danger, info, warning)
 */
function showToast(message, category = 'success') {
    const toast = document.createElement('div');
    toast.className = `toast align-items-center text-white bg-${category} border-0`;
    toast.setAttribute('role', 'alert');
    toast.setAttribute('aria-live', 'assertive');
    toast.setAttribute('aria-atomic', 'true');
    toast.innerHTML = '<div class="d-flex"><div class="toast-body"></div><button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast" aria-label="Close"></button></div>';
    toast.querySelector('.toast-body').textContent = message;
    toast.addEventListener('hidden.bs.toast', () => toast.remove());
    document.querySelector('.toast-container').append(toast);
    new bootstrap.Toast(toast).show();
}

(() => {
    const locale = document.documentElement.lang || 'en';

    const dayOf = (date) => new Date(date.getFullYear(), date.getMonth(), date.getDate());

    const describeTime = (date, withTime) => {
        const days = Math.round((dayOf(date) - dayOf(new Date())) / 86400000);
        const day = days > -2
            ? new Intl.RelativeTimeFormat(locale, {numeric: 'auto'}).format(Math.min(days, 0), 'day')
            : date.toLocaleDateString(locale, {
                day: 'numeric', month: 'long', year: date.getFullYear() === new Date().getFullYear() ? undefined : 'numeric'
            });
        return withTime && days > -2 ? `${day}, ${date.toLocaleTimeString(locale, {hour: 'numeric', minute: '2-digit'})}` : day;
    };

    for (const node of document.querySelectorAll('time[data-when]')) {
        const date = new Date(node.dateTime);
        node.title = date.toLocaleString(locale);
        node.textContent = describeTime(date, node.dataset.when === 'time');
    }

    document.addEventListener('submit', (event) => {
        const question = event.target.dataset.confirm;
        if (question && !window.confirm(question)) event.preventDefault();
    });

    for (const button of document.querySelectorAll('[data-copy]')) {
        const [icon, label] = button.children;
        const idle = [icon.className, label.textContent];
        let timer = null;
        const show = (className, text, done) => {
            icon.className = className;
            label.textContent = text;
            button.classList.toggle('btn-success', done);
            button.classList.toggle('btn-outline-info', !done);
        };
        button.addEventListener('click', async () => {
            const field = document.querySelector(button.dataset.copy);
            field.select();
            try {
                await navigator.clipboard.writeText(field.value);
            } catch (error) {
                document.execCommand('copy');
            }
            show('fas fa-check', button.dataset.copied, true);
            clearTimeout(timer);
            timer = setTimeout(() => show(...idle, false), 2000);
        });
    }
})();

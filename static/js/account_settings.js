// Account settings page functionality
(() => {
    const settings = document.getElementById('settings');
    const {url, csrf, saved, failed} = settings.dataset;

    settings.addEventListener('change', async (event) => {
        const toggle = event.target;
        toggle.disabled = true;
        try {
            const response = await fetch(url, {
                method: 'POST',
                headers: {'Content-Type': 'application/json', 'X-CSRFToken': csrf},
                body: JSON.stringify({[toggle.dataset.setting]: toggle.checked})
            });
            if (!response.ok || !(await response.json()).success) throw new Error(response.status);
            showToast(saved, 'success');
        } catch (error) {
            console.error('Error:', error);
            toggle.checked = !toggle.checked;
            showToast(failed, 'danger');
        } finally {
            toggle.disabled = false;
        }
    });

    const username = document.getElementById('confirmUsername');
    username.addEventListener('input', () => {
        document.getElementById('confirmDeleteBtn').disabled = username.value !== username.dataset.expected;
    });
})();

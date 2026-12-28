// Voting functionality for subtitles
function initVoting(csrfToken, voteUrlTemplate, messages) {
    const paint = (container, value) => {
        container.dataset.currentVote = value;
        for (const [type, vote, color] of [['up', 1, 'success'], ['down', -1, 'danger']]) {
            const button = container.querySelector(`[data-vote-type="${type}"]`);
            button.classList.toggle(`btn-${color}`, value === vote);
            button.classList.toggle(`btn-outline-${color}`, value !== vote);
            button.setAttribute('aria-pressed', value === vote);
        }
    };

    const vote = async (button) => {
        const container = button.closest('[data-subtitle-id]');
        if (container.dataset.busy) return;
        container.dataset.busy = 'true';
        const type = button.dataset.voteType;
        const before = Number(container.dataset.currentVote);
        try {
            const response = await fetch(voteUrlTemplate.replace('SUBTITLE_ID', container.dataset.subtitleId).replace('VOTE_TYPE', type), {
                method: 'POST',
                headers: {'Content-Type': 'application/x-www-form-urlencoded', 'X-Requested-With': 'XMLHttpRequest'},
                body: new URLSearchParams({csrf_token: csrfToken})
            });
            if (!response.ok) throw new Error(response.status);
            const data = await response.json();
            const now = data.removed ? 0 : type === 'up' ? 1 : -1;
            for (const same of document.querySelectorAll(`[data-subtitle-id="${container.dataset.subtitleId}"]`)) {
                paint(same, now);
                same.querySelector('[data-vote-count]').textContent = data.votes;
            }
            if (data.removed) showToast(messages.removed, 'info');
            else showToast(before === 0 ? messages.recorded : messages.updated, 'success');
        } catch (error) {
            console.error('Error:', error);
            showToast(messages.error, 'danger');
        } finally {
            delete container.dataset.busy;
        }
    };

    for (const button of document.querySelectorAll('.vote-btn')) {
        button.addEventListener('click', () => vote(button));
    }
}

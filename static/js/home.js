(() => {
    const showcase = document.getElementById('showcase');
    const slides = [...showcase.querySelectorAll('.showcase-slide')];
    const dots = [...showcase.querySelectorAll('.showcase-dots > span')];
    const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
    const canHover = matchMedia('(hover: hover)').matches;
    let shown = 0;
    let timer;

    const next = () => {
        shown = (shown + 1) % slides.length;
        slides.forEach((slide, index) => {
            const depth = (index - shown + slides.length) % slides.length;
            slide.dataset.depth = depth;
            slide.classList.toggle('is-gone', depth === slides.length - 1);
            dots[index].classList.toggle('is-on', depth === 0);
        });
    };

    const play = () => {
        clearInterval(timer);
        if (still) return;
        timer = setInterval(() => {
            if (!document.hidden && !(canHover && showcase.matches(':hover'))) next();
        }, 5000);
    };

    showcase.addEventListener('click', () => {
        next();
        play();
    });
    play();
})();

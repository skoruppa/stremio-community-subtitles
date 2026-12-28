(() => {
    const showcase = document.getElementById('showcase');
    const slides = [...(showcase?.children || [])];
    if (slides.length < 2 || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    let shown = 0;
    setInterval(() => {
        if (document.hidden || showcase.matches(':hover')) return;
        slides[shown].classList.remove('is-shown');
        shown = (shown + 1) % slides.length;
        slides[shown].classList.add('is-shown');
    }, 5000);
})();

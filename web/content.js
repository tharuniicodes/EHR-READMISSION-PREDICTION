(async () => {
    try {
        const res = await fetch('content.json', { cache: 'no-store' });
        if (!res.ok) return;
        const data = await res.json();

        const setText = (id, value) => {
            const el = document.getElementById(id);
            if (!el || typeof value === 'undefined') return;
            el.textContent = value;
        };

        setText('hero-title', data.hero?.title);
        setText('hero-subtitle', data.hero?.subtitle);

        setText('overview-goal', data.overview?.goal);
        setText('overview-data', data.overview?.data);
        setText('overview-deliverable', data.overview?.deliverable);

        setText('prep-cleaning', data.preprocessing?.cleaning);
        setText('prep-features', data.preprocessing?.features);
        setText('prep-splits', data.preprocessing?.splits);

        setText('limitations-text', data.limitations);

        setText('api-signup', data.api?.signup);
        setText('api-login', data.api?.login);
        setText('api-predict', data.api?.predict);
    } catch (err) {
        // keep default copy
    }
})();

// Professional Scrolling Animations
document.addEventListener('DOMContentLoaded', () => {
    // Add hover lift to visually actionable or distinct cards
    const cards = document.querySelectorAll('.card, .stat-card, .metric-card, .plot-card, .table-card, .hero-card');
    cards.forEach(card => card.classList.add('hover-lift'));

    // Select elements to animate smoothly into view
    const animatedElements = document.querySelectorAll('.section-title, .section-subtitle, .card, .stat-card, .metric-card, .plot-card, .table-card, .bar-row');

    // Group elements by parent to dynamically stagger their entrances
    const containers = new Set();
    animatedElements.forEach(el => {
        el.classList.add('animate-on-scroll');
        if (el.parentElement) {
            containers.add(el.parentElement);
        }
    });

    // Apply ascending transition delays to grouped children for cascade effect
    containers.forEach(container => {
        const children = container.querySelectorAll('.animate-on-scroll');
        children.forEach((child, idx) => {
            const delayClass = `delay-${Math.min((idx) * 100, 500)}`;
            if (idx > 0) child.classList.add(delayClass);
        });
    });

    // Fire entrance transitions precisely when crossing view threshold
    const observer = new IntersectionObserver((entries, obs) => {
        entries.forEach(entry => {
            if (entry.isIntersecting) {
                entry.target.classList.add('is-visible');
                // Unobserve after animating layout to avoid re-triggering and maximize performance
                obs.unobserve(entry.target);
            }
        });
    }, { threshold: 0.1, rootMargin: '0px 0px -40px 0px' });

    document.querySelectorAll('.animate-on-scroll').forEach(el => observer.observe(el));
});

(() => {
    const urlParams = new URLSearchParams(window.location.search);
    const tokenParam = urlParams.get('token');
    if (tokenParam && !localStorage.getItem('token')) {
        localStorage.setItem('token', tokenParam);
    }
    const token = localStorage.getItem('token');
    if (!token) return;

    document.querySelectorAll('a[href$=".html"]').forEach((link) => {
        const href = link.getAttribute('href');
        if (!href || href.includes('login.html') || href.includes('signup.html')) return;
        const url = new URL(href, window.location.origin);
        if (!url.searchParams.get('token')) {
            url.searchParams.set('token', token);
            link.setAttribute('href', url.pathname + url.search);
        }
    });
})();

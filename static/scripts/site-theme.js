(() => {
    const form = document.getElementById('export-code');
    const link = document.getElementById('open-export');
    if (link && /^#[a-f0-9]{64}$/.test(location.hash)) {
        link.href = '/account-data' + location.hash;
        link.hidden = false;
        history.replaceState(null, '', location.pathname);
    }
    if (location.pathname === '/account-data' && /^#[a-f0-9]{64}$/.test(location.hash)) {
        if (form) {
            form.elements.proof.value = location.hash.slice(1);
            form.hidden = false;
        }
        history.replaceState(null, '', location.pathname);
    }
    if (document.querySelector('meta[name="nx-private"]')) {
        const cover = () => { document.documentElement.hidden = true; };
        window.addEventListener('pagehide', cover);
        window.addEventListener('pageshow', event => {
            if (event.persisted) {
                cover();
                location.replace(location.pathname + location.search);
            }
        });
        if (location.protocol === 'file:') cover();
    }
    const system = matchMedia('(prefers-color-scheme: dark)');
    function current() {
        return document.cookie.match(/(?:^|;\s*)ph_theme=(light|dark)(?:;|$)/)?.[1]
            || (system.matches ? 'dark' : 'light');
    }
    function save(mode) {
        document.cookie = 'ph_theme=' + mode + '; Path=/; Max-Age=31536000; SameSite=Lax'
            + (location.protocol === 'https:' ? '; Secure' : '');
    }
    function paint(button, dark) {
        const label = dark ? 'Switch to light mode' : 'Switch to dark mode';
        button.innerHTML = window.PortfolioUI.workspaceIcon(dark ? 'sun' : 'moon');
        button.setAttribute('aria-label', label);
        button.title = label;
    }
    window.NexoviaTheme = {current, save, paint};
    const toggle = document.querySelector('[data-page-theme]');
    if (!toggle) return;
    function update() {
        const mode = current();
        const prefix = document.body.classList.contains('feature-page') ? 'feature-theme-' : '';
        document.body.classList.remove(prefix + 'light', prefix + 'dark', 'auto');
        document.body.classList.add(prefix + mode);
        paint(toggle, mode === 'dark');
    }
    toggle.addEventListener('click', () => {
        save(current() === 'dark' ? 'light' : 'dark');
        update();
    });
    update();
    system.addEventListener('change', update);
    window.addEventListener('pageshow', update);
})();

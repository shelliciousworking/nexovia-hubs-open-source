(() => {
    const copy = document.getElementById('copy-summary');
    if (copy) {
        copy.addEventListener('click', async () => {
            const field = document.getElementById('summary-link');
            try {
                await navigator.clipboard.writeText(field.value);
                copy.textContent = 'Copied';
            } catch {
                field.select();
                copy.textContent = 'Select Copy on your device';
            }
        });
        return;
    }
    const status = document.getElementById('read-status');
    const page = document.getElementById('summary-page');
    async function read() {
        const token = location.hash.slice(1);
        page.hidden = true;
        status.hidden = false;
        status.textContent = 'Opening group summary…';
        try {
            if (!/^[a-f0-9]{64}$/.test(token)) throw Error();
            const response = await fetch('/sharing/read', {
                headers: {'X-Share-Read':token}, credentials:'omit', cache:'no-store'
            });
            if (!response.ok) throw Error();
            const data = await response.json();
            if (location.hash.slice(1) !== token) return;
            for (const key of ['title','summary']) {
                document.getElementById('read-'+key).textContent = data[key];
            }
            page.hidden = false;
            status.hidden = true;
        } catch {
            status.textContent = 'This summary is unavailable. Check the full link or ask the group owner for a current one.';
        }
    }
    window.addEventListener('hashchange',read);
    window.addEventListener('pageshow',read);
    window.addEventListener('pagehide',() => { page.hidden = true; });
})();

(() => {
    const form = document.getElementById('staff-account-search');
    const results = document.getElementById('staff-search-results');
    if (!form || !results) return;
    const input = form.elements.q;
    const row = document.getElementById('staff-search-row');
    let timer;
    let active;
    async function search() {
        clearTimeout(timer);
        active?.abort();
        const q = input.value.trim();
        if (!q) {
            results.replaceChildren();
            return;
        }
        active = new AbortController();
        const signal = active.signal;
        try {
            const response = await fetch('/api/staff-account-search?' + new URLSearchParams({q}), {signal, cache: 'no-store'});
            if (!response.ok) throw new Error('Search unavailable');
            const {items} = await response.json();
            if (signal.aborted) return;
            const nodes = items.map(({id, name}) => {
                const node = row.content.cloneNode(true);
                node.querySelector('[name="target"]').value = id;
                node.querySelector('strong').textContent = name;
                node.querySelector('small').textContent = id;
                return node;
            });
            results.replaceChildren(...(nodes.length ? nodes : ['No matching accounts.']));
        } catch (error) {
            if (!signal.aborted) results.textContent = 'Account search is temporarily unavailable.';
        }
    }
    input.addEventListener('input', () => {
        active?.abort();
        clearTimeout(timer);
        timer = setTimeout(search, 120);
    });
    form.addEventListener('submit', event => {
        event.preventDefault();
        search();
    });
})();

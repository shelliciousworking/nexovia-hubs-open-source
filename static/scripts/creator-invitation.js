(async () => {
    const key = new URLSearchParams(location.hash.slice(1)).get('invite');
    if (!key || !/^[A-Za-z0-9_-]{43}$/.test(key)) return;
    const field = document.getElementById('access-key');
    const status = document.getElementById('creator-invitation-status');
    const form = field.form;
    try {
        const response = await fetch('/create-account/invite/check', {
            method: 'POST',
            body: new URLSearchParams({key, csrf: form.elements.csrf.value}),
            cache: 'no-store'
        });
        if (!response.ok) throw new Error('Verification unavailable');
        const result = await response.json();
        if (!result.expires) {
            status.textContent = 'This invitation has expired or was already used. Ask the issuer for a new one.';
            return;
        }
        field.type = 'hidden';
        field.value = key;
        const expires = new Date(result.expires * 1000).toLocaleString();
        status.textContent = 'Invitation attached. Complete signup by ' + expires + '. Keep the link private.';
        document.getElementById('activate-from-invitation').disabled = false;
        history.replaceState(null, '', location.pathname + location.search);
    } catch (error) {
        status.textContent = 'We could not check this invitation. Try refreshing the page.';
    }
})();

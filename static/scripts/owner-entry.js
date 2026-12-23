// Verify the saved fragment before sending the sign-in form to this browser.
(() => {
    const key = new URLSearchParams(location.hash.slice(1)).get('key');
    history.replaceState(null, '', location.pathname);
    if (!key || !/^[A-Za-z0-9_-]{32,128}$/.test(key)) {
        location.replace('/');
        return;
    }
    const form = document.querySelector('form');
    form.elements.namedItem('entry').value = key;
    form.submit();
})();

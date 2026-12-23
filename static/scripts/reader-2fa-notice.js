(() => {
    const notice = document.getElementById('reader-2fa-notice');
    if (notice && typeof notice.showModal === 'function') notice.showModal();
})();

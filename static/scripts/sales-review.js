(() => {
    const dialog = document.getElementById('sales-review-prompt');
    if (!dialog || typeof dialog.showModal !== 'function') return;
    fetch('/api/sales-review-prompt', {cache:'no-store'}).then(response => response.ok ? response.json() : null)
        .then(data => {
            if (!data?.review) return;
            dialog.querySelector('[data-review-title]').textContent = data.review.title;
            dialog.querySelector('[data-review-link]').href = '/sales/inquiries?thread=' +
                encodeURIComponent(data.review.thread) + '#purchase-review';
            dialog.showModal();
        }).catch(() => {});
})();

(() => {
    const list = document.querySelector('#sale-messages');
    const composer = document.querySelector('#sale-chat-compose');
    const status = document.querySelector('#sale-chat-status');
    if (!list || !composer) return;

    async function refresh() {
        try {
            if (document.hidden) return;
            const query = new URLSearchParams({thread: list.dataset.thread, view: 'messages', after: list.dataset.after});
            const response = await fetch('/sales/inquiries?' + query, {cache: 'no-store'});
            if (!response.ok) throw new Error();
            const {messages, writable} = await response.json();
            for (const message of messages) {
                const article = document.createElement('article');
                const author = document.createElement('strong');
                const text = document.createElement('p');
                author.textContent = message.own ? 'You' : list.dataset.peer;
                text.textContent = message.body;
                article.append(author, text);
                list.append(article);
                list.dataset.after = String(message.id);
            }
            if (!writable) {
                composer.hidden = true;
                status.textContent = 'Replies are closed. Refresh this page to see the latest purchase status.';
                return;
            }
            composer.hidden = false;
            status.textContent = '';
        } catch {
            status.textContent = 'Reconnecting to sales chat…';
        } finally {
            if (!composer.hidden) window.setTimeout(refresh, 5000);
        }
    }

    window.setTimeout(refresh, 5000);
})();

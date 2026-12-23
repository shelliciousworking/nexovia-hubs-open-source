(() => {
    const link=document.querySelector('[data-sales-alert]');
    let busy=false;
    async function refresh() {
        if (!link || document.hidden || busy) return;
        busy=true;
        try {
            const response=await fetch('/sales/inquiries?view=alerts',{cache:'no-store'});
            if (!response.ok) { link.hidden=true;delete link.dataset.count;return; }
            const {unread}=await response.json();
            link.hidden=!unread;
            link.dataset.count=String(unread);
            link.textContent=unread===1?'1 unread sales conversation':unread+' unread sales conversations';
        } catch { /* Retry when the tab is visible again. */ }
        finally { busy=false; }
    }
    refresh();
    window.setInterval(refresh,60000);
    document.addEventListener('visibilitychange',refresh);
})();

(() => {
    'use strict';
    const pattern=/\b(?:buy\.stripe\.com|checkout\.stripe\.com|paypal\.me|paypal\.com\/(?:ncp\/payment|paypalme|pay|invoice)|square\.link|pay\.sumup\.com|tikkie\.me|cash\.app|venmo\.com|revolut\.me)(?:[/:?#]|\b)|https?:\/\/[^\s/]+\/(?:checkout|payment|pay)(?:[/?#]|\b)/i;
    const message='Payment links belong in the payment box. Open the listing, course or commission. If its box is empty, do not pay using a link sent elsewhere.';
    const exempt='script,style,textarea,input,select,[data-payment-notice],[data-payment-field],[data-reviewed-payments]';
    function warn(target) {
        if(!target.parentElement || target.nextElementSibling?.hasAttribute('data-payment-notice'))return;
        const note=document.createElement('small');
        note.dataset.paymentNotice='';note.setAttribute('role','note');note.textContent=message;
        note.style.display='block';target.after(note);
    }
    function guard(link) {
        if(link.closest(exempt)||!pattern.test(link.getAttribute('href')||''))return;
        link.removeAttribute('href');link.removeAttribute('target');
        link.setAttribute('aria-disabled','true');warn(link);
    }
    function inspect(node) {
        const parent=node.nodeType===Node.ELEMENT_NODE?node:node.parentElement;
        if(!parent||!parent.isConnected||parent.closest(exempt))return;
        if(node.nodeType===Node.TEXT_NODE) {
            if(pattern.test(node.data))warn(parent.closest('a,p,li,label,td,div')||parent);
            return;
        }
        if(parent.matches('a[href]'))guard(parent);
        parent.querySelectorAll('a[href]').forEach(guard);
        const walker=document.createTreeWalker(parent,NodeFilter.SHOW_TEXT);
        while(walker.nextNode()){
            const text=walker.currentNode;
            if(pattern.test(text.data)&&!text.parentElement.closest(exempt))warn(text.parentElement.closest('a,p,li,td,div')||text.parentElement);
        }
    }
    document.addEventListener('click',event=>{
        const link=event.target.closest?.('a[href]');
        if(link&&!link.closest(exempt)&&pattern.test(link.getAttribute('href'))){
            event.preventDefault();event.stopImmediatePropagation();guard(link);
        }
    },true);
    document.addEventListener('input',event=>{
        const input=event.target;
        if(!input.matches('textarea,input[type=text],input[type=url],input:not([type])')||
            input.matches('[data-payment-field],[data-payment-url]')||input.closest('[data-reviewed-payments]'))return;
        if(pattern.test(input.value))warn(input);
        else if(input.nextElementSibling?.hasAttribute('data-payment-notice'))input.nextElementSibling.remove();
    });
    inspect(document.body);
    new MutationObserver(records=>{
        for(const record of records) {
            if(record.type==='attributes'){if(record.target.matches('a[href]'))guard(record.target);}
            else if(record.type==='characterData')inspect(record.target);
            else for(const node of record.addedNodes)inspect(node);
        }
    }).observe(document.body,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['href']});
})();

(() => {
    const selector='input[type="password"][autocomplete="current-password"],input[type="password"][autocomplete="new-password"]';
    function attach(input){
        if(input.dataset.hasEye)return;
        input.dataset.hasEye='1';
        const button=document.createElement('button');
        button.type='button';
        button.className='password-eye';
        button.setAttribute('aria-controls',input.id);
        button.innerHTML='<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/></svg>';
        function update(){
            const visible=input.type==='text';
            button.setAttribute('aria-label',visible?'Hide password':'Show password');
            button.setAttribute('aria-pressed',String(visible));
            button.title=button.getAttribute('aria-label');
        }
        button.onclick=()=>{input.type=input.type==='password'?'text':'password';update();};
        update();
        input.after(button);
    }
    function scan(root){
        if(root.nodeType!==1)return;
        if(root.matches(selector))attach(root);
        root.querySelectorAll(selector).forEach(attach);
    }
    scan(document.body);
    const modal=document.getElementById('modal-body');
    if(modal)new MutationObserver(records=>records.forEach(record=>record.addedNodes.forEach(scan))).observe(modal,{childList:true,subtree:true});
})();

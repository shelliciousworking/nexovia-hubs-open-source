for (const form of document.querySelectorAll('form[data-remove-device]')) {
    form.addEventListener('submit', event => {
        if (!confirm('Remove the ' + form.dataset.removeDevice + ' passkey from Nexovia Hub, including synced copies?')) event.preventDefault();
    });
}
for (const form of document.querySelectorAll('form[data-passkey]')) {
    const button = form.querySelector('[data-key-button]');
    const primary = form.dataset.passkey === 'primary';
    const status = form.querySelector(primary ? '[data-passkey-status]' : '[role=status]');
    const create = form.dataset.passkey === 'create';
    if (primary && form.querySelector('[data-email-hint]')) {
        const input = form.elements.username;
        const fields = form.querySelector('[data-password-fields]');
        const submit = form.querySelector('[data-password-submit]');
        const original = form.getAttribute('action');
        const update = () => {
            const email = input.value.includes('@');
            fields.style.display = email ? 'none' : 'contents';
            fields.querySelectorAll('input').forEach(field => {field.disabled = email;});
            form.querySelector('[data-email-hint]').hidden = !email;
            form.setAttribute('action', email ? '/sign-in/email' : original);
            submit.textContent = email ? 'Send confirmation code' : 'Sign in';
            submit.name = email ? 'action' : '';
            submit.value = email ? 'send' : '';
        };
        input.addEventListener('input', update);
        input.addEventListener('change', update);
        window.addEventListener('pageshow', update);
        update();
    }
    const parser = create ? 'parseCreationOptionsFromJSON' : 'parseRequestOptionsFromJSON';
    if (!window.PublicKeyCredential?.[parser] || !PublicKeyCredential.prototype.toJSON) continue;
    if (button) button.disabled = false;
    const hint = primary ? status.textContent : '';
    status.textContent = hint;
    if (!primary) form.addEventListener('submit', event => {
        if (event.submitter?.value !== 'passkey-remove' || !confirm('Remove your current passkey?')) event.preventDefault();
    });
    if (!button) continue;
    button.onclick = async () => {
        if (!(primary ? form.elements.username.reportValidity() : form.reportValidity())) return;
        button.disabled = true;
        status.textContent = 'Check your device for a prompt.';
        try {
            const start = new URLSearchParams({csrf: form.elements.csrf.value, action: create ? 'passkey-start-add' : 'passkey-start'});
            if (create && form.elements.namedItem('slot')) start.set('slot', form.elements.namedItem('slot').value);
            if (form.elements.username) start.set('username', form.elements.username.value);
            const result = await fetch(form.getAttribute('action'), {method:'POST', body:start, redirect:'error', cache:'no-store'});
            if (!result.ok) throw new Error();
            const publicKey = PublicKeyCredential[parser]((await result.json()).publicKey);
            const key = await navigator.credentials[create ? 'create' : 'get']({publicKey});
            if (primary) form.elements.password.disabled = true;
            for (const [name,value] of Object.entries({credential:JSON.stringify(key.toJSON()),action:create?'passkey-add':'passkey-login'})) {
                const input = document.createElement('input');
                Object.assign(input,{type:'hidden',name,value});
                form.append(input);
            }
            HTMLFormElement.prototype.submit.call(form);
        } catch {
            if (primary) form.elements.password.disabled = false;
            status.textContent = 'Passkey cancelled or unavailable. Try your usual sign-in method. ' + hint;
            button.disabled = false;
        }
    };
}

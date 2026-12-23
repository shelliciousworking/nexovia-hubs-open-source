// Stage the selected fields in the portfolio editor. Its Save and Cancel controls
// continue to govern the complete profile, including edits made before import.
window.prepareLinkedInImport = async function (container, api, applyFields) {
    const status = document.createElement('p');
    status.setAttribute('role', 'status');
    status.textContent = 'Checking LinkedIn connection…';
    container.append(status);
    try {
        const state = await api('/api/external-identity/linkedin');
        if (!container.isConnected) return;
        if (!state.configured || !state.connected || !state.profile) {
            status.textContent = state.configured
                ? 'Connect LinkedIn in Manage External Apps to import your name and photo.'
                : 'LinkedIn import will be available when platform setup is complete.';
            return;
        }
        status.textContent = 'Choose fields to copy into this profile. Review your changes before saving.';
        const profile = state.profile;
        const display = [...profile.display].slice(0, 32).join('');
        function choice(text) {
            const label = document.createElement('label');
            const checkbox = document.createElement('input');
            checkbox.type = 'checkbox';
            label.className = 'toggle-row';
            label.append(checkbox, document.createTextNode(text));
            container.append(label);
            return checkbox;
        }
        const name = choice('Name · ' + display);
        const picture = profile.avatar ? choice('Use LinkedIn profile photo') : null;
        if (picture) {
            const preview = document.createElement('img');
            preview.width = preview.height = 48;
            preview.alt = 'Selected LinkedIn photo';
            preview.referrerPolicy = 'no-referrer';
            preview.hidden = true;
            container.append(preview);
            picture.addEventListener('change', () => {
                if (picture.checked) preview.src = profile.avatar;
                preview.hidden = !picture.checked;
            });
        }
        const apply = document.createElement('button');
        apply.type = 'button';
        apply.className = 'btn btn-surface btn-sm';
        apply.textContent = 'Apply selected fields';
        apply.disabled = true;
        container.addEventListener('change', () => { apply.disabled = !name.checked && !picture?.checked; });
        apply.onclick = () => {
            applyFields(name.checked ? display : null, picture?.checked ? profile.avatar : null);
            status.textContent = 'Selected fields applied to the editor. Save to keep them.';
            name.checked = false;
            if (picture) picture.checked = false;
            apply.disabled = true;
        };
        container.append(apply);
    } catch (error) {
        status.textContent = error.message || 'LinkedIn is unavailable.';
    }
};

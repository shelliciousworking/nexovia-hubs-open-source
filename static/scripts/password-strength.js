(() => {
    const tools = document.getElementById('activation-password-tools');
    if (!tools) return;

    const password = document.getElementById('new-pass');
    const confirmPassword = document.getElementById('confirm-pass');
    const username = document.getElementById('new-user');
    const display = document.getElementById('display');
    const meter = document.getElementById('password-strength');
    const label = document.getElementById('password-strength-label');
    const generate = document.getElementById('generate-password');
    const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_';
    const common = /^(?:password|wachtwoord|welkom|welcome|qwerty|azerty|letmein|123456|iloveyou|nexovia)(?:[0-9!@#$._-]*)$/i;
    const predictable = /(?:0123|1234|2345|3456|4567|5678|6789|abcd|bcde|qwerty|azerty|asdf)/i;
    const labels = ['Enter a password', 'Weak', 'Fair', 'Good', 'Strong'];

    function estimate(value) {
        if (!value) return 0;
        const length = Array.from(value).length;
        const folded = value.toLowerCase();
        const matchesAccount = [username.value, display.value].some(name => {
            const plain = name.trim().toLowerCase();
            return plain.length >= 4 && folded.includes(plain);
        });
        if (length < password.minLength || common.test(value) || /^(?:(.{1,6})\1+|\d+)$/u.test(value)) return 1;
        const variety = [/\p{Lu}/u, /\p{Ll}/u, /\p{N}/u, /[^\p{L}\p{N}\s]/u]
            .reduce((count, pattern) => count + Number(pattern.test(value)), 0);
        const unique = new Set(folded).size;
        if (matchesAccount || predictable.test(folded) || /(.)\1{3}/u.test(folded) || unique < 6) return 2;
        if ((length >= 20 && unique >= 10) || (length >= 16 && unique >= 10 && variety >= 3)) return 4;
        return length >= 15 || (length >= 12 && variety >= 3) ? 3 : 2;
    }

    function update() {
        const strength = estimate(password.value);
        meter.value = strength;
        meter.dataset.strength = String(strength);
        label.textContent = labels[strength];
    }

    for (const input of [password, username, display]) {
        input.addEventListener('input', update);
        input.addEventListener('change', update);
    }
    generate.disabled = typeof globalThis.crypto?.getRandomValues !== 'function';
    generate.addEventListener('click', () => {
        const bytes = globalThis.crypto.getRandomValues(new Uint8Array(24));
        // The alphabet has exactly 64 symbols, so every symbol is equally likely.
        const candidate = Array.from(bytes, byte => alphabet[byte & 63]).join('');
        password.value = candidate;
        confirmPassword.value = candidate;
        meter.value = 4;
        meter.dataset.strength = '4';
        label.textContent = 'Strong. Generated and filled in both fields';
    });
    tools.hidden = false;
    update();
})();

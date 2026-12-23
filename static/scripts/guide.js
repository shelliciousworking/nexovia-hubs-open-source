// Progressive enhancement only. The complete steps stay readable without scripts.
function openTeamGuide() {
    const entry = document.getElementById(location.hash.slice(1));
    if (!entry?.matches('details.template-guide-entry')) return;
    entry.open = true;
    entry.scrollIntoView({block: 'start'});
}
window.addEventListener('hashchange', openTeamGuide);
openTeamGuide();

for (const card of document.querySelectorAll('.practice-card')) {
    const steps = [...card.querySelectorAll('[data-action]')];
    const controls = card.querySelector('.practice-controls');
    const status = controls.querySelector('[role=status]');
    const next = controls.querySelector('[data-next]');
    const reset = controls.querySelector('[data-reset]');
    let index = 0;

    function display() {
        const done = index === steps.length;
        steps.forEach((step, position) => {
            step.hidden = !done && position !== index;
            step.value = position + 1;
        });
        const progress = done ? '' : 'Step ' + (index + 1) + ' of ' + steps.length + '. ';
        status.textContent = progress + (index ? steps[index - 1].dataset.result : 'Try the first step.');
        next.textContent = done ? 'Try again' : steps[index].dataset.action;
        reset.hidden = !index || done;
    }

    next.addEventListener('click', () => {
        index = (index + 1) % (steps.length + 1);
        display();
    });
    reset.addEventListener('click', () => {
        index = 0;
        display();
        next.focus();
    });
    display();
    controls.hidden = false;
}

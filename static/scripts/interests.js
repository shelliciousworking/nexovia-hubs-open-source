(() => {
    const icons = {
        art: 'art', development: 'users', engineering: 'tools', music: 'music',
        general: 'folder', education: 'book', professional: 'case'
    };
    function bind(group) {
        const all = group.querySelector('[data-all-interests]');
        const options = [...group.querySelectorAll('input[name="focus"]')];
        const branches = [...group.querySelectorAll('[data-interest-group]')].map(element => ({
            parent: element.querySelector('[data-interest-parent]'),
            children: [...element.querySelectorAll('[data-interest-child]')]
        }));
        group.querySelectorAll('[data-interest-icon]').forEach(span => {
            span.innerHTML = window.PortfolioUI.workspaceIcon(icons[span.dataset.interestIcon]);
        });
        const sync = () => {
            for (const {parent, children} of branches) {
                if (parent.checked) children.forEach(child => { child.checked = true; });
                parent.indeterminate = !parent.checked && children.some(child => child.checked);
            }
            if (all) all.checked = !options.some(input => input.checked);
        };
        group.addEventListener('change', event => {
            if (event.target === all) options.forEach(input => { input.checked = false; });
            for (const {parent, children} of branches) {
                if (event.target === parent) children.forEach(child => { child.checked = parent.checked; });
                if (children.includes(event.target) && parent.checked) parent.checked = false;
            }
            sync();
        });
        sync();
        return sync;
    }
    window.NexoviaInterests = {bind};
    document.querySelectorAll('.interest-options').forEach(bind);
})();

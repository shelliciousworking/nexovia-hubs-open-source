(() => {
    'use strict';

    function allowed(portfolio, action) {
        return !portfolio.privateActions?.includes(action);
    }

    function create({api, esc, openModal, showToast, uid, refreshNotifications}) {
        const route = '/api/job-applications';
        const post = data => api(route, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)});
        const statuses = {new:'New', reviewing:'Reviewing', shortlisted:'Shortlisted', declined:'Declined', closed:'Closed', withdrawn:'Withdrawn'};

        function edit(portfolio, save) {
            let positions = (portfolio.jobs?.positions || []).map(position => ({...position}));
            const body = openModal({
                title: 'Job settings',
                wide: true,
                bodyHTML: '<label class="toggle-row"><span>Show that I’m seeking work</span><input type="checkbox" data-seeking></label><div data-positions></div><button type="button" class="btn btn-surface" data-add-position>Add position</button>',
                onSave: () => {
                    read();
                    if (positions.some(position => !position.title.trim())) {
                        showToast('Give every position a title.');
                        return false;
                    }
                    return save({seeking: body.querySelector('[data-seeking]').checked, positions});
                }
            });
            const list = body.querySelector('[data-positions]');
            const add = body.querySelector('[data-add-position]');
            body.querySelector('[data-seeking]').checked = !!portfolio.jobs?.seeking;

            function read() {
                list.querySelectorAll('[data-position]').forEach((row, index) => {
                    for (const field of row.querySelectorAll('[data-field]')) {
                        positions[index][field.dataset.field] = field.value.trim();
                    }
                });
            }

            function draw() {
                list.innerHTML = positions.map((position, index) => `<section class="card job-position-editor" data-position>
                    <h3>Position ${index+1}</h3>
                    <label>Title<input class="input" data-field="title" maxlength="120" value="${esc(position.title)}"></label>
                    <label>Location or work arrangement<input class="input" data-field="location" maxlength="120" value="${esc(position.location)}"></label>
                    <label>Description<textarea class="input" data-field="description" rows="3" maxlength="2000">${esc(position.description)}</textarea></label>
                    <label>Visibility and status<select class="input" data-field="status">
                        ${Object.entries({private:'Private draft',open:'Open for applications',closed:'Public, applications closed'}).map(([key,label]) =>
                            `<option value="${key}" ${position.status===key?'selected':''}>${label}</option>`).join('')}
                    </select></label>
                    <button type="button" class="btn btn-surface" data-remove="${index}">Remove position</button>
                </section>`).join('');
                add.disabled = positions.length >= 20;
                list.querySelectorAll('[data-remove]').forEach(button => button.onclick = () => {
                    read();
                    positions.splice(Number(button.dataset.remove), 1);
                    draw();
                });
            }

            add.onclick = () => {
                if (positions.length >= 20) return;
                read();
                positions.push({id: uid(), title: '', location: '', description: '', status: 'private'});
                draw();
                list.lastElementChild.querySelector('[data-field=title]').focus();
            };
            draw();
        }

        function apply(portfolio, position) {
            const body = openModal({
                title: 'Apply for ' + position.title,
                bodyHTML: `<p>Share a short note about your experience and interest. Keep addresses, identity documents, payment details, and other sensitive information out of your application.</p>
                    <label>Application note<textarea class="input" rows="5" maxlength="2000" data-application-note></textarea></label>
                    <label class="toggle-row"><span>Share my display name and application note with the listing owner</span><input type="checkbox" data-consent></label>`,
                saveLabel: 'Send application',
                onSave: async () => {
                    const message = body.querySelector('[data-application-note]').value.trim();
                    const consent = body.querySelector('[data-consent]').checked;
                    if (!message || !consent) {
                        showToast('Add a note and confirm who can see it.');
                        return false;
                    }
                    await post({action: 'apply', portfolio: portfolio.id, position: position.id, message, consent});
                    showToast('Application sent.');
                }
            });
        }

        function render(section, portfolio, {editable, signedIn, owns, publicView, title, save}) {
            const jobs = portfolio.jobs || {seeking: false, positions: []};
            const positions = jobs.positions.filter(position => editable || position.status !== 'private');
            section.innerHTML = `<div class="section-head"><h3>${esc(title)}</h3>
                ${editable?'<button type="button" class="btn btn-surface" data-jobs-edit>Job settings</button>':''}
                ${owns&&editable?'<button type="button" class="btn btn-surface" data-jobs-manage>Application requests</button>':''}</div>
                ${jobs.seeking?'<p class="badge badge-accent">Seeking work</p>':''}
                <div class="job-position-grid">${positions.map(position => `<article class="card job-position">
                    <h4>${esc(position.title)}</h4><small>${esc(position.location)}</small>
                    <p>${esc(position.description)}</p>
                    ${publicView&&position.status==='open'&&allowed(portfolio,'apply')&&!owns
                        ? signedIn?`<button type="button" class="btn btn-primary" data-apply="${esc(position.id)}">Apply</button>`:'<a class="btn btn-surface" href="/sign-in">Sign in to apply</a>'
                        : `<small>${{open:'Open',closed:'Applications closed',private:'Private draft'}[position.status]}</small>`}
                </article>`).join('')}</div>
                ${!positions.length&&!jobs.seeking?'<p>No positions listed.</p>':''}`;
            section.querySelector('[data-jobs-edit]')?.addEventListener('click', () => edit(portfolio, save));
            section.querySelector('[data-jobs-manage]')?.addEventListener('click', () => manage(false, portfolio.id));
            section.querySelectorAll('[data-apply]').forEach(button => button.onclick = () => {
                const position = positions.find(item => item.id === button.dataset.apply);
                if (position) apply(portfolio, position);
            });
        }

        async function manage(mine = false, portfolio = '') {
            const url = route + (mine ? '?mine=1' : portfolio ? '?portfolio='+encodeURIComponent(portfolio) : '');
            const body = openModal({
                title: mine ? 'My job applications' : 'Job application requests',
                wide: true,
                bodyHTML: '<label>Filter by portfolio or position<input class="input" type="search" data-job-search></label><div data-job-inbox aria-live="polite">Loading applications…</div>'
            });
            const search = body.querySelector('[data-job-search]');
            const list = body.querySelector('[data-job-inbox]');
            let items = [];
            async function reload() {
                try {
                    items = (await api(url)).items;
                    draw();
                } catch (error) {
                    list.textContent = error.message;
                }
            }
            function draw() {
                const term = search.value.trim().toLowerCase();
                const visible = window.PortfolioUI.rankedSearch(items,term,item=>[item.position_title,item.portfolio_title,item.name].join(' '));
                list.innerHTML = visible.map(item => `<article class="card job-position" data-job-id="${esc(item.id)}">
                    <h3>${esc(item.position_title)}</h3>
                    <small>${esc(item.portfolio_title)}${item.name?' · '+esc(item.name):''}</small>
                    <p>${esc(item.message)}</p>
                    <span class="badge">${esc(statuses[item.status]||item.status)}</span>
                    ${!mine&&item.status!=='withdrawn'?`<label>Review status<select class="input" data-job-status>
                        ${Object.entries(statuses).filter(([key])=>key!=='withdrawn').map(([key,label])=>`<option value="${key}" ${key===item.status?'selected':''}>${label}</option>`).join('')}
                    </select></label>`:''}
                    ${mine&&item.status!=='withdrawn'?'<button type="button" class="btn btn-surface" data-job-withdraw>Withdraw</button>':''}
                    ${!mine&&['closed','withdrawn','declined'].includes(item.status)?'<button type="button" class="btn btn-surface" data-job-delete>Delete</button>':''}
                </article>`).join('') || '<p>No matching applications.</p>';
                list.querySelectorAll('[data-job-id]').forEach(card => {
                    const item = visible.find(entry => entry.id === card.dataset.jobId);
                    async function update(action, status) {
                        const buttons = card.querySelectorAll('button,select');
                        buttons.forEach(input => input.disabled = true);
                        try {
                            await post({action, status, id: item.id, revision: item.revision});
                            await reload();
                            refreshNotifications();
                        } catch (error) {
                            showToast(error.message);
                            await reload();
                        } finally {
                            buttons.forEach(input => input.disabled = false);
                        }
                    }
                    const select = card.querySelector('[data-job-status]');
                    if (select) select.onchange = () => update('status', select.value);
                    card.querySelector('[data-job-withdraw]')?.addEventListener('click', () => {
                        if (confirm('Withdraw this application and remove its note?')) update('withdraw');
                    });
                    card.querySelector('[data-job-delete]')?.addEventListener('click', () => {
                        if (confirm('Delete this application?')) update('delete');
                    });
                });
            }
            search.oninput = () => { if (items.length) draw(); };
            await reload();
        }

        return {edit, render, manage};
    }

    window.NexoviaJobs = Object.freeze({allowed, create});
})();

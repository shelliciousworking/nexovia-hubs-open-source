// Walkthrough state belongs to this editor session, never to the shared draft.
(() => {
    const host = document.getElementById('portfolio-walkthrough');
    const launch = document.getElementById('editor-guide-button');
    if (!host || !launch) return;
    const guides = JSON.parse(host.dataset.examples || '{}');
    // A worked example stays separate from the creator's own draft fields.
    const samples = {
        art: 'Night Market — Three ink sketches of street vendors after dark.',
        music: 'Room Sessions — Acoustic demos for a band looking for a guitarist.',
        writer: 'Night Shift — A station clerk meets the same passenger every midnight.',
        'creator-team': 'Studio Sundays — How our illustrators and editors make a monthly zine.',
        creator: 'One Minute Meals — Short cooking videos for students.',
        engineering: 'Smart Planter — Testing a soil sensor that waters herbs on a balcony.',
        professional: 'Faster Check-ins — How I simplified registration for our local club.',
        'professional-team': 'Library Refresh — From visitor interviews to a new floor plan.',
        group: 'Neighbourhood Garden — Meet the volunteers growing food together.',
        sales: 'Paper Studio — Handmade notebooks in three sizes.',
        'job-application': 'Studio Assistant — My editing samples and availability.',
        education: 'Kitchen Science — Three experiments for a first chemistry lesson.',
        'ftc-team': 'Robot Build Log — How our team tested three different grippers.',
        'frc-team': 'Quick service - compare two drivetrains and show how your pit team reduced repair time.',
        'fll-team': 'Mission lab - show a research question, a prototype and one change after feedback.',
        photography: 'After the Rain — City portraits reflected in puddles.',
        researcher: 'Urban Heat — Comparing shaded and sunny streets in July.',
        freelancer: 'Podcast Editing — Hear the same interview before and after editing.',
        designer: 'Corner Café — One visual identity across menus, cups and signs.',
        'software-developer': 'Bus Board — A web app that shows the next three departures.',
        resume: 'Junior Illustrator — A selection of editorial commissions and skills.',
        architect: 'Courtyard House — Floor plans exploring daylight on a narrow plot.',
        consultant: 'Shorter Queues — A practical review of a cafe lunchtime service.',
        videographer: 'Festival Reel — Sixty seconds of live performances I filmed.',
        journalist: 'The Last Bus — Reporting on how night workers get home.',
        'game-developer': 'Tiny Trails — A puzzle game built around one movement rule.',
        hobbyist: 'Balcony Birds — A year of sketches from my window.',
        craftsman: 'Oak Stool — From rough timber to a hand-finished seat.',
        'product-designer': 'One-Handed Bottle — How grip tests changed the lid.',
        business: 'Local Repairs — Bicycle services and how to book a visit.',
        nonprofit: 'Books for All — How volunteers run our neighbourhood library.',
        publisher: 'Spring Catalogue — New fiction with sample chapters for bookshops.',
        animator: 'First Flight — A young bird jumps from storyboard to final cut.',
        mangaka: 'Moon Courier — Read the opening pages of my adventure manga.',
        student: 'Bridge Challenge — What I learned testing paper structures.',
        blank: 'First Steps — One project from rough sketch to finished piece.'
    };
    const sessions = new Map();
    const start = (id, length, example=0) => sessions.set(id, {example, step:0, open:true, detailed:length==='detailed'});
    function render({portfolio, editable, visible, label, title, preview, modules, esc, icon}) {
        const name = window.PortfolioCreation.templateName(portfolio.template);
        const guide = guides[name];
        const id = portfolio.id;
        const enabled = editable && !!guide;
        launch.hidden = !enabled;
        host.hidden = true;
        host.replaceChildren();
        if (!enabled) return;
        const current = sessions.get(id);
        const reveal = () => {
            document.body.classList.remove('mobile-sidebar-open');
            document.getElementById('main-pane').scrollTo({top:0,behavior:'instant'});
            host.querySelector('h3')?.focus({preventScroll:true});
        };
        launch.onclick = () => {
            if (!current) start(id);
            else current.open = true;
            redraw();
            reveal();
        };
        const redraw = () => render({portfolio,editable,visible,label,title,preview,modules,esc,icon});
        if (!current?.open) return;
        host.hidden = false;
        const [description, examples] = guide;
        const preferred = {art:'artworks',music:'music',education:'resources','job-application':'jobs',
            creator:'projects','creator-team':'projects',student:'projects',engineering:'projects'}[portfolio.template];
        const firstCustom = portfolio.customSections?.find(s => visible.includes(s.id))?.id;
        const target = [preferred, firstCustom, 'projects'].find(key => key && visible.includes(key));
        const team = portfolio.kind==='group';
        const jump = key => {
            const section = document.getElementById('sec-'+key);
            if (!section) return modules();
            section.tabIndex = -1;
            section.focus({preventScroll:true});
            const back = document.createElement('button');
            back.type='button';
            back.className='btn btn-sm btn-surface guide-return';
            back.textContent='Back to walkthrough';
            back.onclick=()=>{back.remove();reveal();};
            document.querySelectorAll('.guide-return').forEach(button=>button.remove());
            section.before(back);
            back.scrollIntoView({block:'start',behavior:'instant'});
        };
        const example = examples[current.example];
        const sample = samples[portfolio.template] || samples.blank;
        const [sampleTitle,subtitle] = sample.split(' — ');
        const bio = team ? 'We made “'+sampleTitle+'” together. I planned the first version and my teammates tested it.' :
            'I made “'+sampleTitle+'” to try a new approach. Here you can see my first attempt and what I changed.';
        const hint = (selector, text) => {
            const field = document.querySelector('#modal-body '+selector);
            if(!field)return;
            field.placeholder = text;
            const note=document.createElement('small');
            note.className='guide-field-example';
            note.textContent='Example · '+text;
            field.after(note);
        };
        function editTitle(){
            title();
            hint('#epm-title',sampleTitle);
            hint('#epm-sub',subtitle);
        }
        function editProfile(){
            const profile = document.querySelector('#sec-about [data-edit-prof], #sec-about #btn-add-prof');
            if(team||!profile?.isConnected)return jump('about');
            profile.click();
            hint('#pr-role',team?'Project lead':name);
            hint('#pr-bio',bio);
        }
        const steps = [
            ['Give your portfolio a clear title', 'Choose an example below. Use Edit title to enter a name and a short subtitle. Save your changes before continuing.', 'Edit title', editTitle, sample],
            [team?'Introduce the team':'Tell readers about yourself', team?'Explain what your team is building and who does what. Check with teammates before sharing names.':'Write two sentences about what you make and what you contributed. You can edit this later with the pencil beside your profile.', team?'Go to '+label('about'):'Edit profile', editProfile, bio],
            ['Add one piece of work', description, target?'Go to '+label(target):'Add module', ()=>jump(target),'For “'+example+'”, start with a single piece called “'+sampleTitle+'”.'],
            ['Check the visitor view', 'Switch to Preview and check the phone and desktop layouts. Return to Edit to make changes. Use Publish only when you are ready and have checked your audience.', 'Preview', preview]
        ];
        if(current.detailed){
            steps.splice(2,0,['Set the scene', 'Open Edit banner. Choose a background that keeps the title readable. Save, then check the result at the top of your draft.', 'Edit banner', ()=>document.getElementById('btn-edit-banner')?.click(), 'For “'+sampleTitle+'”, try a plain dark background and a light title.']);
            steps.splice(4,0,
                ['Explain one decision', 'Return to your work and use its description or a text module to tell readers what changed and why.',target?'Go to '+label(target):'Add module',()=>jump(target),'I tried two versions of “'+sampleTitle+'”. I chose the second because the main idea was easier to see.'],
                ['Add supporting material','Choose Add module, search for a module and give it a clear name. Keep it private until you are ready to share it.','Add module',()=>modules(),'Search for Custom module and name it “Behind the scenes”. Describe your first attempt.'],
                ['Arrange your sections','In the sidebar, choose Edit and open the options beside a section. Try Rename or Move up. Restore removed built-in sections through Add module.','Edit sections',()=>{
                    const edit=document.getElementById('nav-edit');
                    if(edit.getAttribute('aria-pressed')!=='true')edit.click();
                    if(document.getElementById('sidebar').getBoundingClientRect().left<0)document.body.classList.add('mobile-sidebar-open');
                    edit.focus();
                },'Move '+label('about')+' below your work so visitors see “'+sampleTitle+'” first.']
            );
        }
        const [heading, text, action, handle, tip] = steps[current.step];
        const last = current.step===steps.length-1;
        host.innerHTML = `<header><span>${icon('book')}${esc(name)} · Step ${current.step+1} of ${steps.length}</span>
            <button type="button" class="btn btn-sm btn-surface" data-guide-pause>Pause</button></header>
            <div class="guide-track" aria-hidden="true">${steps.map((_,i)=>`<span class="${i<=current.step?'filled':''}"></span>`).join('')}</div>
            <h3 tabindex="-1">${esc(heading)}</h3><p>${esc(text)}</p>
            ${tip?`<small class="guide-field-example">Example · ${esc(tip)}</small>`:''}
            ${current.step===0?`<label>Walkthrough<select class="select" data-guide-length><option>Quick · 4 steps</option><option ${current.detailed?'selected':''}>Detailed · 8 steps with examples</option></select></label><label>Choose a project to try<select class="select" data-guide-example>${examples.map((value,i)=>`<option value="${i}" ${current.example===i?'selected':''}>${esc(value)}</option>`).join('')}</select></label>`:`<small>Example · ${esc(example)}</small>`}
            <footer><button type="button" class="btn btn-surface" data-guide-go>${icon(last?'eye':current.step?'folder':'edit')}${esc(action)}</button>
            ${current.step?'<button type="button" class="btn btn-surface" data-guide-back>Back</button>':''}
            <button type="button" class="btn btn-primary" data-guide-next>${last?'Finish':'Next step'}</button></footer>`;
        const length = host.querySelector('[data-guide-length]');
        if(length)length.onchange=()=>{current.detailed=length.selectedIndex===1;redraw();reveal();};
        const select = host.querySelector('[data-guide-example]');
        if (select) select.onchange=()=>{current.example=select.selectedIndex;};
        host.querySelector('[data-guide-go]').onclick=handle;
        const move = direction => {
            current.step+=direction;
            if (current.step===steps.length) sessions.delete(id);
            redraw();
            if (!host.hidden) reveal();
        };
        const back = host.querySelector('[data-guide-back]');
        if (back) back.onclick=()=>move(-1);
        host.querySelector('[data-guide-next]').onclick=()=>move(1);
        host.querySelector('[data-guide-pause]').onclick=()=>{current.open=false;redraw();};
        document.querySelectorAll('.guide-return').forEach(button=>button.remove());
    }
    window.PortfolioWalkthrough={start,render};
})();

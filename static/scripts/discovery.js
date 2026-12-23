(() => {
    'use strict';

    const normalizeSearch=value=>String(value??'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();

    let blockedWords=(document.body.dataset.blockedSearchWords||'').split(' ').filter(Boolean);
    function setLanguageTerms(words){blockedWords=words;}
    function blockedQuery(value) {
        const words=String(value).normalize('NFKC').replace(/[\u200b-\u200d\u2060\ufeff]/g,'').toLowerCase().match(/[\p{L}\p{N}_]+/gu)||[];
        const query=' '+words.join(' ')+' ';
        return blockedWords.some(term=>query.includes(' '+term.replace(/[^\p{L}\p{N}_]+/gu,' ')+' '));
    }

    function searchTerms(value) {
        return normalizeSearch(value).trim().split(/\s+/).filter(Boolean);
    }

    // Published snapshots are replaced on refresh. Editable drafts can change in place.
    const publicTextIndex = new WeakMap();

    function searchText(pf, jobs, cache) {
        if (cache && publicTextIndex.has(pf)) return publicTextIndex.get(pf);
        const fields = [pf.banner?.title, pf.banner?.subtitle, pf.category, pf.creatorDisplayName];
        for (const project of pf.projects || []) {
            fields.push(project.title, project.description);
            for (const block of project.blocks || []) fields.push(block.title, block.text);
        }
        for (const profile of pf.profiles || []) fields.push(profile.name, profile.role);
        for (const job of jobs?.positions || []) {
            if (job.status !== 'private') fields.push(job.title, job.location, job.description);
        }
        const text = normalizeSearch(fields.filter(Boolean).join(' '));
        if (cache) publicTextIndex.set(pf, text);
        return text;
    }

    function filterPortfolios(portfolios, {terms, selectedCategories, special, hubFilter, creationDates, sort, categoryOf, interestsOf, publicSnapshot = false}) {
        const query=terms.join(' ');
        const ranks=new Map();
        const filtered = portfolios.filter(pf => {
            if (hubFilter === 'individual' && pf.kind === 'group') return false;
            if (hubFilter === 'group' && pf.kind !== 'group') return false;
            if (selectedCategories.length && !(interestsOf?.(pf) || [categoryOf(pf)]).some(key => selectedCategories.includes(key))) return false;
            if (special.includes('supporter') && !pf.supporter) return false;
            if (special.includes('donor') && !pf.donor) return false;
            const hidden = pf.hiddenSections || [];
            const book=['writer','mangaka'].includes(pf.template);
            if(special.includes('books')&&!book)return false;
            if(special.includes('pages')&&!(book&&pf.modules?.art&&!hidden.includes('artworks')&&pf.artworks?.length))return false;
            if(special.includes('research')&&pf.template!=='researcher')return false;
            if(special.includes('featured')&&!pf.showcased&&!pf.showcasedProjects)return false;
            if(special.includes('verified')&&!pf.verifiedCreator&&!pf.verifiedProfession)return false;
            const projects = pf.projects || [];
            if (special.includes('open') && !(pf.modules?.commissions && !hidden.includes('commissions') && pf.commissions?.status === 'open')) return false;
            if (special.includes('active') && (hidden.includes('projects') || !projects.some(p => !['completed','archived'].includes(p.status)))) return false;
            if (special.includes('completed') && (hidden.includes('archive') || !projects.some(p => ['completed','archived'].includes(p.status)))) return false;
            const jobs = hidden.includes('jobs') ? null : (pf.jobs ?? (pf.template === 'job-application' ? {seeking:true} : null));
            if (special.includes('seeking') && !jobs?.seeking) return false;
            if (special.includes('hiring') && (pf.privateActions?.includes('apply') || !jobs?.positions?.some(job => job.status === 'open'))) return false;
            if (!terms.length) return true;
            const text = searchText(pf, jobs, publicSnapshot);
            const rank=window.PortfolioUI.searchRank(query,text,true);
            if(!Number.isFinite(rank))return false;
            ranks.set(pf,rank);
            return true;
        });
        if(sort==='name')filtered.sort((a,b)=>(a.banner.title||'').localeCompare(b.banner.title||''));else if(sort==='new'||sort==='old')filtered.sort((a,b)=>{const x=Date.parse(creationDates[a.id]||''),y=Date.parse(creationDates[b.id]||'');return !Number.isFinite(x)?(Number.isFinite(y)?1:0):!Number.isFinite(y)?-1:(sort==='new'?y-x:x-y);});
        if(query)filtered.sort((a,b)=>ranks.get(a)-ranks.get(b));
        return filtered;
    }

    function recentlyAdded(portfolios, now=Date.now()) {
        const cutoff=now-3*24*60*60*1000;
        return portfolios.map(portfolio=>[portfolio,Date.parse(portfolio.discoverRecentAt)])
            .filter(([,date])=>date>=cutoff&&date<=now)
            .sort(([a,dateA],[b,dateB])=>dateB-dateA||a.id.localeCompare(b.id))
            .map(([portfolio])=>portfolio);
    }

    function updateShelfControls(row) {
        const track=row.querySelector('.discovery-track');
        const controls=row.querySelector('.discovery-row-controls');
        if(!track||!controls)return;
        const end=track.scrollWidth-track.clientWidth;
        controls.querySelector('[data-shelf-page="-1"]').disabled=track.scrollLeft<=2;
        controls.querySelector('[data-shelf-page="1"]').disabled=track.scrollLeft>=end-2;
    }

    function bindShelfNavigation(row) {
        const track=row.querySelector('.discovery-track');
        if(!track)return;
        const cards=[...track.querySelectorAll('.hub-card')];
        row.querySelectorAll('[data-shelf-page]').forEach(button=>button.onclick=()=>{
            const positions=cards.map(card=>card.offsetLeft-cards[0].offsetLeft);
            const first=positions.reduce((nearest,offset,index)=>
                Math.abs(offset-track.scrollLeft)<Math.abs(positions[nearest]-track.scrollLeft)?index:nearest,0);
            const visible=Number(getComputedStyle(track).getPropertyValue('--discovery-columns'))||1;
            const requested=first+Number(button.dataset.shelfPage)*visible;
            const target=Math.min(positions.length-1,Math.max(0,requested));
            const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
            track.scrollTo({left:positions[target],behavior:reduced?'instant':'smooth'});
        });
        track.addEventListener('scroll',()=>updateShelfControls(row),{passive:true});
        updateShelfControls(row);
        requestAnimationFrame(()=>{if(row.isConnected)updateShelfControls(row);});
    }

    function refreshShelfControls(root=document) {
        root.querySelectorAll('[data-discovery-row]').forEach(updateShelfControls);
    }

    window.addEventListener('resize',()=>refreshShelfControls());

    function discoveryRows(portfolios, categoryOf, focus=[]) {
        const rows = new Map([
            ['Portfolios', []], ['Creators', []], ['Businesses & professionals', []],
            ['Education', []], ['Teams', []]
        ]);
        for (const portfolio of portfolios) {
            if(portfolio.discoverySections?.length){
                const matches=focus.length?portfolio.discoverySections.filter(key=>focus.some(choice=>key===choice||key.startsWith(choice+'/')||choice.startsWith(key+'/'))):portfolio.discoverySections;
                const sections=new Set(matches.map(key=>({professional:'Businesses & professionals',education:'Education',art:'Creators',music:'Creators'})[key.split('/')[0]]||(portfolio.kind==='group'?'Teams':'Portfolios')));
                for(const section of sections) rows.get(section).push(portfolio);
                continue;
            }
            const category = categoryOf(portfolio);
            let section = 'Portfolios';
            if (category === 'Professional' || category === 'Business & Professional') section = 'Businesses & professionals';
            else if (category === 'Education') section = 'Education';
            else if (['Art & Creative', 'Music & Audio'].includes(category) || portfolio.template === 'creator') section = 'Creators';
            else if (portfolio.kind === 'group') section = 'Teams';
            rows.get(section).push(portfolio);
        }
        return [...rows].filter(([, items]) => items.length);
    }

    function bindControls({renderHub, setFilter, setLayout}) {
        const filterPanel=document.getElementById('hub-filter-panel'),filterButton=document.getElementById('hub-filter-open');
        function toggleFilters(open){filterPanel.classList.toggle('hidden',!open);filterButton.setAttribute('aria-expanded',String(open));}
        filterButton.onclick=()=>toggleFilters(filterPanel.classList.contains('hidden'));
        const closeFilters=()=>{toggleFilters(false);filterButton.focus();};
        document.getElementById('hub-filter-done').onclick=closeFilters;
        document.getElementById('hub-filter-close').onclick=closeFilters;
        document.addEventListener('keydown',e=>{if(e.key==='Escape'&&(filterPanel.contains(document.activeElement)||document.activeElement===filterButton)&&!filterPanel.classList.contains('hidden'))closeFilters();});
        const filterInputs=Array.from(filterPanel.querySelectorAll('input:not([data-session-only]),select'));
        const ignore=document.getElementById('hub-ignore-preferences');
        try{ignore.checked=sessionStorage.getItem('discover-ignore-preferences')==='1';}catch(error){}
        ignore.addEventListener('change',()=>{
            try{sessionStorage.setItem('discover-ignore-preferences',ignore.checked?'1':'0');}catch(error){}
        });
        function filterKey(input){
            return input.id||(input.dataset.searchCategory!==undefined?'category-'+input.dataset.searchCategory:'status-'+input.dataset.searchSpecial);
        }
        function saveFilters(){
            try{localStorage.setItem('hub-search-filters-v2',JSON.stringify(Object.fromEntries(filterInputs.map(input=>[
                filterKey(input),input.type==='checkbox'?input.checked:input.value
            ]))));}catch(error){}
        }
        try{
            let saved=JSON.parse(localStorage.getItem('hub-search-filters-v2')||'null');
            if(!saved){
                const previous=JSON.parse(localStorage.getItem('hub-search-filters-v1')||'null');
                const keys=['hub-sort','category-0','category-1','category-2','category-3','category-4','status-open','status-active','status-completed','hub-people-friends'];
                if(Array.isArray(previous))saved=Object.fromEntries(keys.map((key,i)=>[key,previous[i]]));
            }
            if(saved)filterInputs.forEach(input=>{
                const value=saved[filterKey(input)];
                if(input.type==='checkbox')input.checked=value===true;
                else if([...input.options].some(option=>option.value===value))input.value=value;
            });
        }catch(error){}
        const syncInterests=window.NexoviaInterests.bind(document.getElementById('discover-interest-groups'));
        filterPanel.addEventListener('change',()=>{saveFilters();renderHub();});
        const directory=document.getElementById('home-verified-directory');
        directory.onchange=()=>{
            setFilter(directory.value?'people':'global');
            renderHub();
            document.getElementById('hub-search-start').scrollIntoView({
                behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth',
                block:'start'
            });
        };
        document.getElementById('hub-filter-reset').onclick=()=>{
            directory.value='';
            ignore.checked=false;
            try{sessionStorage.removeItem('discover-ignore-preferences');}catch(error){}
            filterInputs.forEach(input=>{if(input.type==='checkbox')input.checked=false;else input.value='default';});
            syncInterests();
            setFilter('global');
            saveFilters();
            renderHub();
        };
        const hubSearch=document.getElementById('hub-search');
        hubSearch.addEventListener('input',()=>{renderHub();document.getElementById('hub-cards').scrollLeft=0;});
        document.querySelectorAll('#hub-filter-tabs [data-hub-filter]').forEach(btn => {
            btn.onclick = () => { if(btn.dataset.hubFilter!=='people')directory.value=''; setFilter(btn.dataset.hubFilter); renderHub(); };
        });
        document.querySelectorAll('#hub-layout-tabs [data-hub-layout]').forEach(btn => {
            btn.onclick = () => { setLayout(btn.dataset.hubLayout); renderHub(); };
        });
        document.getElementById('btn-hub-slide-left').onclick = () => {
            document.getElementById('hub-cards').scrollBy({ left: -440, behavior: 'smooth' });
        };
        document.getElementById('btn-hub-slide-right').onclick = () => {
            document.getElementById('hub-cards').scrollBy({ left: 440, behavior: 'smooth' });
        };
    }

    window.PortfolioDiscovery = Object.freeze({searchTerms, blockedQuery, setLanguageTerms, filterPortfolios, recentlyAdded, discoveryRows, bindShelfNavigation, refreshShelfControls, bindControls});
})();

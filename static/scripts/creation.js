(function () {
    'use strict';
    const sections=[
        {key:'creative',label:'Creative',icon:'art'},
        {key:'professional',label:'Professional',icon:'case'},
        {key:'education',label:'Education',icon:'book'},
        {key:'challenges',label:'Challenges',icon:'star'},
    ];
    const specialtyPresets=[
        ["photography", "creative", "image", "Photography", "Photo series, client work and shoots.", ["Photo series", "Selected shoots"]],
        ["researcher", "education", "book", "Researcher", "Research, publications and methods.", ["Research interests", "Papers and datasets", "Methods"]],
        ["freelancer", "professional", "case", "Freelancer", "Services, case studies and availability.", ["Services", "Case studies", "Availability"]],
        ["designer", "creative", "art", "Designer", "Visual systems, design work and process.", ["Selected design work", "Design process"]],
        ["software-developer", "professional", "terminal", "Developer", "Applications, code and technical decisions.", ["Software projects", "Code samples", "Open source", "Technical notes"]],
        ["resume", "professional", "person", "Résumé", "Experience, skills and education.", ["Experience", "Education", "Skills and credentials"]],
        ["architect", "professional", "folder", "Architect", "Built projects, concepts and site studies.", ["Built projects", "Concepts", "Site studies"]],
        ["consultant", "professional", "case", "Consultant", "Practice areas, outcomes and engagements.", ["Practice areas", "Client outcomes", "Engagements"]],
        ["videographer", "creative", "video", "Videographer", "Showreels, productions and services.", ["Showreel", "Productions", "Services"]],
        ["journalist", "creative", "edit", "Journalist", "Reporting, bylines and beats.", ["Selected reporting", "Bylines", "Coverage areas"]],
        ["game-developer", "creative", "terminal", "Creative Developer", "Software, experiments and code samples.", ["Projects and prototypes", "Code samples", "Development notes"]],
        ["hobbyist", "creative", "folder", "Hobbyist", "Personal interests and projects in progress.", ["My interests", "Works in progress"]],
        ["craftsman", "creative", "tools", "Craftsman", "Handmade work, techniques and materials.", ["Handmade work", "Materials and process"]],
        ["product-designer", "professional", "art", "Product Designer", "Product case studies, research and prototypes.", ["Case studies", "User research", "Prototypes"]],
        ["business", "professional", "case", "Business Profile", "Introduce your business, services and people.", ["Business services", "Our work", "Contact"]],
        ["nonprofit", "professional", "users", "Nonprofit", "Programs, impact and ways to get involved.", ["Mission and programs", "Impact", "Get involved"]],
        ["publisher", "professional", "book", "Publisher", "A publishing catalogue and creator discovery.", ["Catalogue", "Submissions and guidelines", "About the imprint"]],
        ["animator", "creative", "video", "Animator", "Animation, storyboards and showreels.", ["Animation reel", "Storyboards"]],
        ["mangaka", "creative", "art", "Manga Artist", "Manga projects, samples and process.", ["Manga samples", "Current projects"]],
    ].map(([key,section,icon,name,description,modules])=>({key,section,icon,name,description,modules}));
    const templates=[
        {key:'art',section:'creative',icon:'art',name:'Art & Creative',description:'Artwork, timelapses and commissions.'},
        {key:'music',section:'creative',icon:'recorder',name:'Music & Audio',description:'Audio tracks, projects and commissions.'},
        {key:'writer',section:'creative',icon:'edit',name:'Writer',description:'Writing samples, published work and current drafts.'},
        {key:'creator-team',section:'creative',icon:'users',name:'Creator Team',description:'Shared projects, media and updates for a creative team.',team:true},
        {key:'creator',section:'creative',icon:'video',name:'Creator',description:'Featured media, projects and external links.'},
        {key:'engineering',section:'creative',icon:'tools',name:'Engineering & Maker',description:'Build logs, projects, certificates and tasks.'},
        {key:'professional',section:'professional',icon:'case',name:'Professional',description:'Structured project documentation.'},
        {key:'professional-team',section:'professional',icon:'users',name:'Professional Team',description:'A shared workspace for project teams.',team:true},
        {key:'group',section:'professional',icon:'terminal',name:'Development Team',description:'Team workspace with a terminal-style banner.',team:true},
        {key:'sales',section:'professional',icon:'case',name:'Sales Catalogue',description:'Display items and bundles, list EUR prices and receive private enquiries.'},
        {key:'job-application',section:'professional',icon:'person',name:'Job Application',description:'Show that you’re seeking work, or list positions and manage applications.'},
        {key:'education',section:'education',icon:'book',name:'Education',description:'A class workspace for resources, projects and tasks.',team:true},
        {key:'ftc-team',section:'challenges',icon:'tools',name:'FIRST Tech Challenge',description:'Team engineering portfolio, match history and reviewed awards.',team:true},
        {key:'ftc-archive',section:'challenges',icon:'book',name:'FTC season archive',description:'Free personal portfolio for past seasons. Record a team number without claiming it.'},
        {key:'frc-team',section:'challenges',icon:'tools',name:'FIRST Robotics Competition',description:'Experimental FRC team workspace for robot systems, strategy and impact.',team:true},
        {key:'fll-team',section:'challenges',icon:'tools',name:'FIRST LEGO League',description:'Experimental FLL workspace for projects, robot missions and Core Values.',team:true},
        ...specialtyPresets,
        {key:'student',section:'education',icon:'student',name:'Student',description:'An individual portfolio for coursework, projects and certificates.'},
    ];
    const blank={key:'blank',icon:'file',name:'Blank',description:'Start with an empty portfolio.'};

    const roboticsCode=key=>['ftc-team','frc-team','fll-team'].includes(key)?key.slice(0,3).toUpperCase():'';
    function caseStudyItems(){
        return ['Challenge','My role','Process','Outcome'].map(title=>({title,text:'',url:''}));
    }

    function portfolioArtwork(template){
        const specialty=specialtyPresets.find(preset=>preset.key===template);
        if(["writer","photography","journalist","videographer","designer","craftsman","animator","mangaka","education","researcher"].includes(template))return template;
        if(['game-developer','software-developer'].includes(template))return 'group';
        if(template==='product-designer')return 'product-designer';
        if(specialty)return {creative:'art',professional:'professional',education:'education'}[specialty.section];
        if(template==='creator-team')return 'creator';
        if(roboticsCode(template)||template==='ftc-archive')return 'engineering';
        if(template==='student')return '';
        if(template==='writer')return 'writer';
        if(['job-application','sales'].includes(template))return 'professional';
        return ['art','engineering','music','group','creator','education'].includes(template)?template:'';
    }

    function discoveryCategory(portfolio){
        const byTemplate={'creator-team':'Art & Creative',art:'Art & Creative',music:'Music & Audio',engineering:'Engineering & Maker','ftc-team':'Engineering & Maker','ftc-archive':'Engineering & Maker','frc-team':'Engineering & Maker','fll-team':'Engineering & Maker',writer:'Art & Creative',
                          education:'Education',student:'Education',professional:'Professional',
                          'professional-team':'Professional','job-application':'Professional'};
        const specialty=specialtyPresets.find(preset=>preset.key===portfolio.template);
        if(specialty)return {creative:'Art & Creative',professional:'Professional',education:'Education'}[specialty.section];
        return byTemplate[portfolio.template]||(portfolio.kind==='group'?'Development Team':'General');
    }

        function createDefaultPortfolio(template, overrides, uid) {
            const isWriter = template==='writer';
            const isDevelopment = template==='group';
            const isPhotography = template==='photography';
            const hiring = template==='job-application' && overrides.jobMode==='hiring';
            const specialty=specialtyPresets.find(preset=>preset.key===template);
            const moduleNames=isPhotography?['Selected shoots']:isWriter?['Writing samples','Publications']:
                (specialty?.modules||[]).filter(title=>title!=='Case studies');
            const writingSections=moduleNames.map(title=>({id:'custom_'+uid(),title,private:false,items:[],...(title==='Code samples'?{format:'code'}:{})}));
            if(template==='researcher'||template==='architect'){
                const dataset=template==='researcher';
                writingSections.push({id:'custom_'+uid(),title:dataset?'Dataset versions':'Drawing revisions',private:true,items:[],
                    revisionKind:dataset?'dataset':'drawing',versions:[]});
            }
            if(['freelancer','consultant'].includes(template)){
                writingSections.unshift({id:'custom_'+uid(),title:'Case study',private:true,items:caseStudyItems()});
            }
            if(roboticsCode(template)||template==='ftc-archive'){
                writingSections.unshift({id:'custom_'+uid(),title:template==='ftc-archive'?'FTC season archive':roboticsCode(template)+' team portfolio',private:false,items:[],
                    ftcTeam:{number:overrides.teamNumber,season:'',summary:'',pdf:'',participations:0,history:'',matches:'',allowDownload:false}});
            }
            if(template==='resume'){
                writingSections.unshift({id:'custom_'+uid(),title:'Résumé PDF',private:false,items:[],document:{file:'',allowDownload:false}});
            }
            if(isDevelopment){
                writingSections.unshift(
                    {id:'custom_'+uid(),title:'Milestones',private:true,items:[],
                        engineering:{kind:'gantt',rows:[],downloads:false,hidePrices:true}},
                    {id:'custom_'+uid(),title:'Release notes',private:true,items:[]}
                );
            }
            const workflow = {writer:'book',mangaka:'book',videographer:'showreel',animator:'animation',
                designer:'visual-design','product-designer':'product-design',freelancer:'client-brief'}[template];
            if(workflow){
                const library=window.NexoviaCreativeLibrary;
                writingSections.unshift({id:'custom_'+uid(),title:library.labels[workflow],private:true,items:[],
                    creativeWork:library.empty(workflow)});
            }
            if(isPhotography){
                writingSections.unshift({id:'custom_'+uid(),title:'Photo gallery',private:true,items:[],
                    photoGallery:{layout:'grid',width:1200,height:800,photos:[]}});
            }
            const isProfessional = ['professional','professional-team','job-application','sales'].includes(template);
            const isLearning = ['education','student'].includes(template);
            const isCandidate = template==='job-application';
            const isGroup = templates.some(item=>item.key===template && item.team);
            const isArt = template === 'art';
            const isMusic = template === 'music';
            const isCreator = ['creator','creator-team'].includes(template);
            const isBlank = template === 'blank' || isDevelopment || isCreator || isProfessional || isLearning || isWriter || Boolean(specialty);

            const catMap = {
                education:'Education', student:'Education', 'job-application':'Professional',
                writer:'Art & Creative',
                engineering: 'Engineering & Maker',
                art: 'Art & Creative',
                music: 'Music & Audio',
                group: 'Development Team',
                'creator-team':'Creator Team', creator: 'Content Creator', professional:'Professional', 'professional-team':'Professional Team',
                blank: 'General'
            };

            const presetMap = {
                engineering: 'terracotta',
                art: 'sunset',
                music: 'midnight',
                group: 'ocean',
                creator: 'sunset',
                blank: 'slate'
            };

            return {
                id: uid(),
                kind: isGroup ? 'group' : 'individual',
                template,
                ...(template==='resume'?{resumeAudience:overrides.resumeAudience||'unlisted'}:{}),
                status: overrides.status || 'active',
                category: overrides.category || catMap[template] || specialty?.name || 'Portfolio',
                memberPortfolioIds: overrides.memberPortfolioIds || [],
                banner: {
                    visible: true,
                    type: 'blend',
                    preset: presetMap[template] || 'terracotta',
                    image: '',
                    imagePos: 'center',
                    size: 'standard',
                    
                    title: overrides.title || (specialty?specialty.name+' Portfolio':'') || ({'creator-team':'Our Creator Team',writer:'Writing Portfolio',education:'Class Workspace',student:'Student Portfolio','job-application':hiring?'Hiring Portfolio':'Application Portfolio',sales:'Sales Catalogue'}[template]) || (isGroup ? 'Our Development Team' : isArt ? 'My Art Studio' : isMusic ? 'My Music & Productions' : isCreator ? 'My Creator Portfolio' : 'My Engineering Portfolio'),
                    subtitle: overrides.subtitle || specialty?.description || ({writer:'Writing samples, publications and work in progress.',education:'Class projects, resources and tasks.',student:'Coursework, projects and learning milestones.','job-application':hiring?'Open positions and information for applicants.':'Selected work, experience and credentials.',group:'Repository, milestones, tasks and releases.'}[template]) || (isGroup ? 'Building smart software, hardware, and creative projects together.' : 'Projects, progress, updates, and milestones all in one place.')
                },
                settings: {
                    themeMode: isProfessional||isLearning||isWriter||specialty?'light':'blend',
                    dark: false,
                    compact: false,
                    color1: isLearning?'#315B59':isWriter?'#70503a':isProfessional?'#304B64':isArt ? '#D946EF' : isMusic ? '#7C3AED' : isGroup ? '#2B6CB0' : '#C85A32',
                    color2: isLearning?'#315B59':isWriter?'#70503a':isProfessional?'#304B64':isArt ? '#F97316' : isMusic ? '#38BDF8' : isGroup ? '#38B2AC' : '#3A6B7C'
                },
                modules: {
                    certs: template === 'engineering' || isGroup || isLearning || isCandidate,
                    resources: isLearning,
                    art: isArt || isCreator || isWriter || template==='mangaka',
                    music: isMusic || isCreator,
                    commissions: isArt || isMusic,
                    jobs: isCandidate,
                    todos: !isBlank || isDevelopment || isCreator || isLearning
                },
                ...(isCandidate?{jobs:{seeking:!hiring,positions:hiring&&overrides.positionTitle?[{id:uid(),title:overrides.positionTitle,location:'',description:'',status:'private'}]:[]}}:{}),
                finance: [], resources: [], financePrivate: true, resourcesPrivate: true,
                todoSettings: { private: true },
                customTitles: {},
                hiddenSections: isWriter||template==='mangaka'?['community','artworks']:['community'], customSections: writingSections,
                sectionOrder: ['about', 'projects', 'artworks', 'music', 'certs', 'commissions', 'jobs', 'goals', 'upcoming', 'todos', 'interests', 'archive', 'finance', 'resources', 'community', 'courses', ...writingSections.map(section=>section.id)],
                bioStats: {
                    enabled: true,
                    mode: 'auto',
                    autoKeys: ['avgProgress', 'activeProjects', 'completedProjects', 'updatesCount'],
                    customItems: [
                        { id: uid(), label: 'Projects', value: '5', autoKey: 'activeProjects' },
                        { id: uid(), label: 'Progress', value: '75%', autoKey: 'avgProgress' }
                    ]
                },
                profiles: isGroup ? [] : [{
                    id: uid(),
                    name: overrides.ownerName || 'Your Name',
                    role: specialty?.name || (isWriter ? 'Writer' : isCandidate ? (hiring?'Hiring team':'Candidate') : isLearning ? 'Student' : isArt ? 'Digital Artist & Animator' : isMusic ? 'Music Producer & Sound Designer' : isCreator ? 'Content Creator' : 'Maker & Engineer'),
                    bio: isLearning||isCandidate||isWriter||specialty?'':'Welcome to my portfolio! Here I track my active projects, experiments, and finished creations.',
                    avatar: '',
                    links: isLearning||isCandidate||isWriter||specialty?[]:[
                        { id: uid(), label: 'GitHub', url: 'https://github.com', icon: 'github' }
                    ]
                }],
                projects: isDevelopment && (overrides.firstProject||overrides.repository) ? [{
                    id:uid(),title:overrides.firstProject||overrides.repository,description:'',
                    progress:0,status:'active',assignee:'',cover:'',links:[],logs:[],onlinePublic:false,
                    blocks:overrides.repository?[{id:uid(),type:'github',title:'Repository',
                        text:overrides.repository,private:true,color:'#648C83',media:[]}]:[]
                }] : isBlank ? [] : [{
                    id: uid(),
                    title: isArt ? 'Character Concept Series' : isMusic ? 'Ambient Synth EP' : 'Autonomous Robot Arm v2',
                    description: 'First prototype and iterations with step-by-step documentation.',
                    progress: 65,
                    status: 'active',
                    assignee: '',
                    cover: '',
                    links: [{ id: uid(), label: 'Live Demo', url: 'https://example.com', icon: 'demo' }],
                    logs: [{ id: uid(), date: new Date().toISOString().slice(0, 10), note: 'Base frame and initial tests completed successfully!', media: '', mediaName: '' }]
                }],
                goals: isBlank ? [] : [{ id: uid(), title: 'Launch first major showcase online', note: 'Including photo and video breakdown.', done: false }],
                upcoming: isBlank ? [] : [{ id: uid(), title: 'Test new version', timeline: 'Next month', note: 'Improved enclosure and firmware.' }],
                interests: isBlank ? [] : (isArt ? ['Digital Painting', '2D Animation', 'Timelapses'] : isMusic ? ['Sound Design', 'Synthwave', 'Mixing'] : ['Robotics', '3D Printing', 'Programming']),
                todos: isBlank ? [] : [{ id: uid(), text: 'Upload photo of the latest prototype', priority: 'high', done: false, projectId: '', assignee: '', note: '' }],
                certs: [],
                artworks: [],
                musicTracks: [],
                commissions: {
                    status: 'open',
                    pendingLimit: 50,
                    currency: '€',
                    contactEmail: '',
                    terms: isDevelopment||isLearning||isCandidate?'':'50% upfront, 50% upon delivery. Includes 2 revision rounds.',
                    tiers: isDevelopment||isLearning||isCandidate?[]:[
                        { id: uid(), name: 'Basic Package', price: 35, turnaround: '3–5 days', description: 'Clean result for smaller commissions.' },
                        { id: uid(), name: 'Extended Package', price: 85, turnaround: '1–2 weeks', description: 'Full production including source files.' }
                    ],
                    addons: isDevelopment?[]:[
                        { id: uid(), name: 'Rush delivery (48h)', price: 20 },
                        { id: uid(), name: 'Commercial use', price: 30 }
                    ]
                }
            };
        }


    function open({starter,api,ftcPilot=false,reportNumber,personalOnly=false,openModal,workspaceIcon,esc,statuses,saveCreation,focusFor,canCreateExamples=false}){
        const preset=[...templates,blank].find(t=>t.name===starter?.build&&(!ftcPilot||t.key!=='ftc-team')&&(!personalOnly||!t.team));
        const example=preset&&['0','1','2'].includes(starter.example)?Number(starter.example):0;
        let fields={guide:preset&&['quick','detailed'].includes(starter.tutorial)?starter.tutorial:false,title:'',subtitle:'',category:'',ownerName:'',status:'active',jobMode:'candidate',positionTitle:'',firstProject:'',repository:'',teamNumber:'',resumeAudience:''};

        function swatch(template){
            return `<span class="creation-swatch" data-creation-theme="${portfolioArtwork(template.key)}" data-swatch="${template.key}">${workspaceIcon(template.icon)}</span>`;
        }
        function card(template){
            return `<button type="button" class="template-card" data-tpl="${template.key}">
                ${swatch(template)}
                <span class="creation-template-copy"><strong>${template.name}</strong><small>${template.description}</small></span>
            </button>`;
        }
        function chooseTemplate(focusKey){
            const body=openModal({title:'New Creation',wide:true,bodyHTML:`
                <p class="creation-step"><strong>Step 1 of 2</strong> · Choose a template</p>
                <input class="input" type="search" data-find-template aria-label="Search templates" placeholder="Find a template, e.g. FTC or photography">
                <p hidden data-empty-templates role="status">No templates found. Try a shorter search.</p>
                <div class="creation-browser">
                    <nav class="creation-rail" aria-label="Jump to a template category">
                        ${sections.map(item=>`<button type="button" class="btn btn-surface" data-creation-section="${item.key}">
                            ${workspaceIcon(item.icon)}<span>${item.label}</span>
                        </button>`).join('')}
                    </nav>
                    <div class="creation-library" tabindex="0" role="region" aria-label="All templates">
                        ${sections.map(item=>`<section class="creation-library-${item.key}" aria-labelledby="creation-heading-${item.key}" data-creation-group="${item.key}">
                            <h3 id="creation-heading-${item.key}" tabindex="-1">${item.label}</h3>
                            ${item.key==='professional'?'<div class="creation-kind" role="group" aria-label="Professional workspace type">'+['All','Individual','Team'].map((name,i)=>'<button type="button" class="btn btn-surface" aria-pressed="'+(i===0)+'" data-creation-kind="'+name.toLowerCase()+'">'+name+'</button>').join('')+'</div>':''}
                            ${(['education','challenges'].includes(item.key)?[null]:[false,true]).map(team=>{
                                const matches=templates.filter(t=>(!ftcPilot||t.key!=='ftc-team')&&(!personalOnly||!t.team)&&t.section===item.key && (team===null||!!t.team===team));
                                return matches.length?'<div data-template-kind="'+(team?'team':'individual')+'">'+(team===null?'':'<h4>'+(team?'Teams':'Individual portfolios')+'</h4>')+'<div class="template-grid creation-grid">'+matches.map(card).join('')+'</div></div>':'';
                            }).join('')}
                        </section>`).join('')}
                        <div class="creation-blank-row"><button type="button" class="btn btn-surface creation-blank" data-tpl="blank">
                            ${workspaceIcon('file')} Start blank
                        </button></div>
                    </div>
                </div>`});
            const library=body.querySelector('.creation-library');
            const professional=library.querySelector('[data-creation-group="professional"]');
            professional.querySelectorAll('[data-creation-kind]').forEach(button=>button.onclick=()=>{
                const kind=button.dataset.creationKind;
                for(const other of professional.querySelectorAll('[data-creation-kind]'))other.setAttribute('aria-pressed',String(other===button));
                for(const group of professional.querySelectorAll('[data-template-kind]'))group.hidden=!group.querySelector('[data-tpl]:not([hidden])') || (kind!=='all' && kind!==group.dataset.templateKind);
            });
            const shortcuts=[...body.querySelectorAll('[data-creation-section]')];
            const groups=[...library.querySelectorAll('[data-creation-group]')];
            const search=body.querySelector('[data-find-template]');
            function filterTemplates(){
                const words=search.value.toLowerCase().trim().split(/\s+/);
                let found=false;
                for(const group of groups){
                    for(const tile of group.querySelectorAll('[data-tpl]')){
                        const terms=(tile.dataset.tpl+' '+tile.textContent+' '+group.querySelector('h3').textContent).toLowerCase();
                        tile.hidden=!words.every(word=>terms.includes(word));
                    }
                    for(const row of group.querySelectorAll('[data-template-kind]')) row.hidden=!row.querySelector('[data-tpl]:not([hidden])');
                    group.hidden=!group.querySelector('[data-tpl]:not([hidden])');
                    if(!group.hidden)found=true;
                }
                for(const btn of professional.querySelectorAll('[data-creation-kind]'))btn.setAttribute('aria-pressed',String(btn.dataset.creationKind==='all'));
                body.querySelector('[data-empty-templates]').hidden=found;
                library.scrollTop=0;
                updatePosition();
            }
            search.oninput=filterTemplates;
            function updatePosition(){
                const top=library.getBoundingClientRect().top+14;
                const visible=groups.filter(g=>!g.hidden);
                let current=visible[0];
                for(const group of visible){
                    if(group.getBoundingClientRect().top<=top)current=group;
                }
                if(library.scrollHeight>library.clientHeight+4
                        && library.scrollTop+library.clientHeight>=library.scrollHeight-4)current=visible.at(-1);
                for(const button of shortcuts){
                    if(button.dataset.creationSection===current?.dataset.creationGroup)button.setAttribute('aria-current','location');
                    else button.removeAttribute('aria-current');
                }
            }
            function scrollToTemplate(target,behavior){
                const top=target.getBoundingClientRect().top-library.getBoundingClientRect().top+library.scrollTop-6;
                library.scrollTo({top,behavior});
            }
            shortcuts.forEach(button=>{
                button.onclick=()=>{
                    if(search.value){search.value="";filterTemplates();}
                    const target=groups.find(group=>group.dataset.creationGroup===button.dataset.creationSection);
                    if(!target)return;
                    const heading=target.querySelector('h3');
                    heading.focus({preventScroll:true});
                    scrollToTemplate(target,matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth');
                };
            });
            library.addEventListener('scroll',updatePosition,{passive:true});
            body.querySelectorAll('[data-tpl]').forEach(button=>{
                button.onclick=()=>details(templates.find(template=>template.key===button.dataset.tpl)||blank);
                if(button.dataset.tpl===focusKey){
                    scrollToTemplate(button,'instant');
                    button.focus({preventScroll:true});
                }
            });
            updatePosition();
        }

        function details(template){
            const archive=template.key==='ftc-archive';
            const code=archive?'FTC':roboticsCode(template.key);
            const currentFTC=template.key==='ftc-team';
            const body=openModal({
                title:'New Creation',
                bodyHTML:`
                    <p class="creation-step"><strong>Step 2 of 2</strong> · Add details</p>
                    <div class="creation-selected">
                        ${swatch(template)}
                        <div><strong>${template.name}</strong><small>${template.team?'Team workspace':'Individual portfolio'}</small></div>
                        <button type="button" class="btn btn-surface" data-creation-back>Change template</button>
                    </div>
                    <div class="field"><label for="np-title">${template.team?'Team name':'Portfolio title'} *</label><input class="input" id="np-title" required value="${esc(fields.title)}"></div>
                    ${canCreateExamples?`<label class="walkthrough-choice"><input type="checkbox" id="np-example" ${fields.staffExample?'checked':''}><span><strong>Example portfolio</strong><small>Show how this template works. Use fictional details. Save a draft first, then choose Publish globally to show it in Discover with an Example label.</small></span></label>`:''}
                    <label class="walkthrough-choice"><input type="checkbox" id="np-guide" ${fields.guide?'checked':''}><span><strong>Guide me through this template</strong><small>Choose a short or detailed walkthrough in your own draft.</small></span></label>
                    <label class="field" id="np-length-field" ${fields.guide?'':'hidden'}>Walkthrough length
                        <select class="select" id="np-length"><option value="quick">Quick · 4 steps</option><option value="detailed" ${fields.guide==='detailed'?'selected':''}>Detailed · 8 steps with examples</option></select>
                    </label>
                    <details class="creation-extras"><summary>More details · optional</summary>
                    <div class="field"><label for="np-sub">Subtitle (optional)</label><input class="input" id="np-sub" value="${esc(fields.subtitle)}"></div>
                    <div class="field-row">
                        <div class="field"><label for="np-owner">${template.team?'Lead name':'Owner name'} (optional)</label><input class="input" id="np-owner" value="${esc(fields.ownerName)}"></div>
                        <div class="field"><label for="np-status">Status</label><select class="select" id="np-status">
                            ${Object.entries(statuses).map(([key,status])=>`<option value="${key}" ${fields.status===key?'selected':''}>${esc(status.label)}</option>`).join('')}
                        </select></div>
                    </div>
                    <div class="field"><label for="np-cat">Category label (optional)</label><input class="input" id="np-cat" placeholder="Use the template category" value="${esc(fields.category)}"></div>
                    </details>
                    ${currentFTC?'<div class="card"><strong>Before you start</strong><p>Have your team number ready. For verification later, prepare an official team page and team email. An optional team Discord username can speed up contact. Keep contact details out of your portfolio.</p><small>One current team per maker. Publish while we review. Only approval reserves the number and marks your team verified, helping visitors spot imitators.</small></div>':''}
                    ${archive?'<p>Record a past season without claiming a number. This free archive counts as one personal portfolio. Matching verified teams link automatically when public if you are a current member or maker.</p>':''}
                    ${code?'<div class="field"><label for="np-team-number">'+code+' team number</label><input class="input" id="np-team-number" inputmode="numeric" pattern="[1-9][0-9]{0,5}" maxlength="6" required value="'+esc(fields.teamNumber)+'">'+(currentFTC?'<button type="button" class="btn btn-xs btn-surface" data-claim-help hidden>Is this wrong? Contact us</button><small role="status" data-ftc-check></small>':'')+'<small>'+(code==='FTC'?'':'One portfolio per number in this program. Experimental template. ')+'<a href="/guide#guide-'+code+'" target="_blank" rel="noopener">Read the team guide</a></small></div>':''}
                    ${template.key==='resume'?'<div class="field"><label for="np-resume-audience">Who can view your résumé after you publish?</label><select class="select" id="np-resume-audience" required><option value="">Choose an audience</option><option value="unlisted" '+(fields.resumeAudience==='unlisted'?'selected':'')+'>Invite only · anyone with your private sharing link</option><option value="public" '+(fields.resumeAudience==='public'?'selected':'')+'>Public · anyone can find it</option></select></div>':''}
                    ${template.key==='job-application'?`
                        <div class="field"><label for="np-job-mode">What are you here to do?</label>
                        <select class="select" id="np-job-mode"><option value="candidate">Look for work</option>
                            <option value="hiring" ${fields.jobMode==='hiring'?'selected':''}>Hire for an open role</option></select></div>
                        <div class="field" data-hiring-position ${fields.jobMode==='hiring'?'':'hidden'}>
                            <label for="np-position">First position title (optional)</label>
                            <input class="input" id="np-position" maxlength="120" value="${esc(fields.positionTitle)}">
                            <small>Starts private. Add details before opening applications.</small></div>`:''}
                    ${template.key==='group'?`
                        <div class="field"><label for="np-project">First project name (optional)</label>
                            <input class="input" id="np-project" maxlength="120" value="${esc(fields.firstProject)}"></div>
                        <div class="field"><label for="np-repo">Public GitHub repository (optional)</label>
                            <input class="input" id="np-repo" maxlength="141" placeholder="owner/repository" value="${esc(fields.repository)}">
                            <small>The repository module starts private. You can also add it later.</small></div>`:''}
                    <p class="creation-step">Your creation starts as a private draft.${focusFor(template.key)?` Content identity · ${esc(focusFor(template.key))}. You can change it in Publishing settings.`:''}</p>`,
                saveLabel:'Create & Open',
                onSave:async()=>{
                    rememberFields();
                    if(!fields.title){
                        body.querySelector('#np-title').reportValidity();
                        return false;
                    }
                    for(const id of ['team-number','resume-audience']){
                        const control=body.querySelector('#np-'+id);
                        if(control&&!control.reportValidity())return false;
                    }
                    return saveCreation(template.key,{
                        staffExample:fields.staffExample,
                        title:fields.title,subtitle:fields.subtitle||undefined,
                        category:fields.category||undefined,ownerName:fields.ownerName||undefined,
                        status:fields.status,memberPortfolioIds:[], jobMode:fields.jobMode,positionTitle:fields.positionTitle,
                        firstProject:fields.firstProject,repository:fields.repository,teamNumber:fields.teamNumber,resumeAudience:fields.resumeAudience
                    },body.querySelector('[data-creation-back]'),fields.guide&&{length:fields.guide,example:preset===template?example:0});
                }
            });
            function rememberFields(){
                const value=id=>body.querySelector('#np-'+id)?.value.trim();
                fields={staffExample:canCreateExamples&&body.querySelector('#np-example').checked,guide:body.querySelector('#np-guide').checked?value('length'):false,title:value('title'),subtitle:value('sub'),category:value('cat'),
                        ownerName:value('owner'),status:value('status'),
                        jobMode:value('job-mode')??fields.jobMode,positionTitle:value('position')??fields.positionTitle,
                        firstProject:value('project')??fields.firstProject,repository:value('repo')??fields.repository,teamNumber:value('team-number')??fields.teamNumber,resumeAudience:value('resume-audience')??fields.resumeAudience};
            }
            if(currentFTC){
                const input=body.querySelector('#np-team-number'),status=body.querySelector('[data-ftc-check]'),help=body.querySelector('[data-claim-help]');
                input.setAttribute('aria-describedby',status.id='ftc-number-status');
                help.onclick=()=>reportNumber(input.value);
                let timer,version=0;
                input.oninput=()=>{
                    clearTimeout(timer);
                    const check=++version,number=input.value;
                    help.hidden=true;input.setCustomValidity('');status.textContent='';
                    if(!input.validity.valid)return;
                    status.textContent='Checking number…';
                    timer=setTimeout(async()=>{
                        try{
                            const result=await api('/api/ftc-number?number='+encodeURIComponent(number));
                            if(check!==version||!body.contains(input))return;
                            status.textContent=result.taken?'Taken · verified FTC team #'+number:'No verified claim yet. You can continue.';
                            input.setCustomValidity(result.taken?'This number is taken. Ask the team for an invitation or contact us.':'');
                            help.hidden=!result.taken;
                        }catch(e){if(version===check)status.textContent='Could not check now. We’ll check again when you save.';}
                    },350);
                };
                input.oninput();
            }
            body.querySelector('#np-guide').onchange=e=>{body.querySelector('#np-length-field').hidden=!e.target.checked;};
            const jobMode=body.querySelector('#np-job-mode');
            if(jobMode)jobMode.onchange=()=>{body.querySelector('[data-hiring-position]').hidden=jobMode.value!=='hiring';};
            body.querySelector('[data-creation-back]').onclick=()=>{
                rememberFields();
                chooseTemplate(template.key);
            };
            body.querySelector('#np-title').focus({preventScroll:true});
        }
        if(preset)details(preset);else chooseTemplate();
    }
    window.PortfolioCreation=Object.freeze({roboticsCode,templateName:key=>templates.find(t=>t.key===key)?.name||blank.name,createDefaultPortfolio,portfolioArtwork,discoveryCategory,caseStudyItems,open});
})();

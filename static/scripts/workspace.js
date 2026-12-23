    (() => {
        const STORAGE_KEY = 'portfolio_hub_v4';
        const privatePreview = document.body.dataset.privatePreview === '1';
        const accountSettingsPath = document.querySelector('#storage-attention a')?.getAttribute('href') || '/account-settings';

        const BANNER_PRESETS = {
            terracotta: 'linear-gradient(135deg, #2A2520 0%, #5B3829 55%, #C85A32 100%)',
            ocean: 'linear-gradient(135deg, #102A43 0%, #2B6CB0 55%, #38B2AC 100%)',
            sunset: 'linear-gradient(135deg, #4A154B 0%, #B83280 52%, #F97316 100%)',
            midnight: 'linear-gradient(135deg, #0F172A 0%, #3B0764 55%, #7C3AED 100%)',
            forest: 'linear-gradient(135deg, #14261C 0%, #276749 55%, #48BB78 100%)',
            slate: 'linear-gradient(135deg, #1E293B 0%, #334155 55%, #64748B 100%)'
        };

        const ACCENT_PRESETS = [
            ['#C85A32', '#3A6B7C'],
            ['#2B6CB0', '#38B2AC'],
            ['#D946EF', '#F97316'],
            ['#7C3AED', '#38BDF8'],
            ['#2E7D52', '#84A98C'],
            ['#E07A5F', '#F2CC8F']
        ];

        const PORTFOLIO_STATUSES = {
            active: {
                label: 'Active',
                icon: 'check',
                badgeClass: 'badge-success',
                hubStyle: 'background:rgba(36, 114, 72, 0.90); color:#fff; border-color:rgba(255,255,255,0.28);'
            },
            upcoming: {
                label: 'Upcoming',
                icon: 'clock',
                badgeClass: 'badge-warn',
                hubStyle: 'background:rgba(168, 109, 24, 0.90); color:#fff; border-color:rgba(255,255,255,0.28);'
            },
            dropped: {
                label: 'Dropped',
                icon: 'close',
                badgeClass: 'badge-danger',
                hubStyle: 'background:rgba(176, 52, 38, 0.90); color:#fff; border-color:rgba(255,255,255,0.28);'
            },
            closed: {
                label: 'Closed',
                icon: 'lock',
                badgeClass: 'badge',
                hubStyle: 'background:rgba(38, 40, 46, 0.88); color:#fff; border-color:rgba(255,255,255,0.28);'
            }
        };

        function getPortfolioStatusMeta(status) {
            return PORTFOLIO_STATUSES[status] || PORTFOLIO_STATUSES.active;
        }

        const STRINGS = {
            editBanner: 'Edit banner', add: '+ Add', edit: 'Edit',
            delete: 'Delete', save: 'Save', cancel: 'Cancel', close: 'Close',
            chooseImage: 'Choose image', chooseMedia: 'Choose media (img/video/mp3)',
            about: 'About Me', team: 'Team Members', projects: 'Active Projects',
            archive: 'Completed / Archive', goals: 'Goals', upcoming: 'Upcomings',
            interests: 'Interests & Skills', todos: 'To-do List',
            certs: 'Certificates & Studies', artworks: 'Art & Timelapses',
            music: 'Music & Audio', commissions: 'Commissions',
            completed: 'Completed', archived: 'Archived', reopen: '↩ Reopen',
            finish: 'Finish', archiveBtn: 'Archive', moveArchive: 'Move to archive',
            noItems: 'Nothing added yet.', requiredField: 'Please enter a title or name first.',
            saved: 'Saved!', deleted: 'Deleted.'
        };

        const {SOCIAL_ICON_LABELS, renderSocialIcon, detectIconFromUrl, esc, safeUrl, workspaceIcon} = window.PortfolioUI;
        const {renderExternalLinks, toggleYouTubePlayer,
                 openIntegrationPolicies, openPrivateYouTubeAnalytics, openExternalApps} =
            window.PortfolioIntegrations.create({api, esc, safeUrl, renderSocialIcon, openModal, showToast, onProfileImported:()=>{refreshDiscovery().catch(()=>{});}});
        const {openBugReports, openSupport, openSupporterInfo} =
            window.PortfolioHelpdesk.create({api, esc, openModal, closeModal, setOnlineMenu, showToast, refreshTeamUnread});

        const portfolioJobs=window.NexoviaJobs.create({
            api,esc,openModal,showToast,uid,refreshNotifications:()=>refreshTeamUnread(true)
        });
        const actionAvailable=window.NexoviaJobs.allowed;
        const {openVerification,openStoragePlans}=window.NexoviaWorkspaceTools.create({
            api,esc,openModal,showToast,refreshStorage:()=>refreshStorageIndicators()
        });
        const publicScopes=['global','featured','individual','group','favourites'];

        /* ================= HELPERS ================= */
        function uid() {
            return 'id_' + Array.from(crypto.getRandomValues(new Uint8Array(16)), x => x.toString(16).padStart(2, '0')).join('');
        }

        function t(key) {
            return STRINGS[key] || key;
        }

        function copyToClipboard(text) {
            try {
                const ta = document.createElement('textarea');
                ta.value = text;
                ta.style.position = 'fixed';
                ta.style.opacity = '0';
                document.body.appendChild(ta);
                ta.select();
                const ok = document.execCommand('copy');
                document.body.removeChild(ta);
                if (ok) {
                    showToast('Request copied!');
                    return;
                }
            } catch (e) { /* fall back */ }
            if (navigator.clipboard && navigator.clipboard.writeText) {
                navigator.clipboard.writeText(text)
                    .then(() => showToast('Request copied!'))
                    .catch(() => showToast('Copy failed.'));
            } else {
                showToast('Copy failed.');
            }
        }

        let toastTimer = null;
        function showToast(msg) {
            const el = document.getElementById('toast');
            if (!el) return;
            el.textContent = msg;
            el.classList.add('show');
            clearTimeout(toastTimer);
            toastTimer = setTimeout(() => el.classList.remove('show'), 2500);
        }

        function detectMediaKind(src, name) {
            const s = String(src || '');
            const n = String(name || '').toLowerCase();
            if (s.includes('/video/') || s.startsWith('data:video/') || /\.(mp4|webm|mov|m4v)$/i.test(n)) return 'video';
            if (s.includes('/audio/') || s.startsWith('data:audio/') || /\.(mp3|wav|ogg|m4a|flac)$/i.test(n)) return 'audio';
            if (s.includes('/pdf/') || s.startsWith('data:application/pdf') || /\.pdf$/i.test(n)) return 'pdf';
            return 'image';
        }

        function formatTime(sec) {
            if (!isFinite(sec) || sec < 0) return '0:00';
            const m = Math.floor(sec / 60);
            const s = Math.floor(sec % 60);
            return m + ':' + (s < 10 ? '0' : '') + s;
        }

        let pendingFileReads = 0;
        async function readMediaFile(file, opts = {}) {
            if(file&&/\.mov$/i.test(file.name))showToast("Converting MOV to MP4; keep this tab open");
            if (!file) return null;
            pendingFileReads++;
            try {
                await sessionTouch("upload");
                const form = new FormData(); form.append('file', file); if(appData?.kind==='group'&&appData.id)form.append('team',appData.id);
                const r = await api('/api/media', {method:'POST', body:form});
                return {data:r.url, name:file.name, kind:r.kind};
            } catch(e) { showToast(e.message); throw e; }
            finally { pendingFileReads--; if(!pendingFileReads){sessionTouch("finish").catch(()=>{});refreshStorageIndicators();} }
        }

        /* ================= DEFAULT DATA & TEMPLATES ================= */
        function createDefaultPortfolio(template='engineering',overrides={}){
            return window.PortfolioCreation.createDefaultPortfolio(template,overrides,uid);
        }

        function portfolioArtwork(template){
            return window.PortfolioCreation.portfolioArtwork(template);
        }

        function openNewCreation(starter){
            if(!owner&&!collaborator)return;
            window.PortfolioCreation.open({api,ftcPilot,personalOnly:firstMember||pilotMember,reportNumber:number=>openSupport(false,{subject:'FTC #'+number+' team claim review',body:'Please check FTC #'+number+'. Official team link and context: '}),canCreateExamples:owner||canCreateExamples,starter,openModal,workspaceIcon,esc,statuses:PORTFOLIO_STATUSES,saveCreation,focusFor:template=>focusOptions[templateFocus[template]]});
        }

        async function saveCreation(template,fields,back,guide=false){
            const {staffExample,...details}=fields;
            const pf=normalizePortfolio(createDefaultPortfolio(template,details));
            const exampleHeaders=staffExample?{'X-Example-Portfolio':pf.id}:{};
            if(creationBusy)return false;
            creationBusy=true;
            saveGeneration++;
            const button=document.getElementById('modal-save-btn');
            back.disabled=button.disabled=true;
            button.textContent='Saving…';
            try{
                await flushSave();
                if(template==='group' && fields.repository){
                    await api('/api/github-repository?repo='+encodeURIComponent(fields.repository));
                }
                if(collaborator){
                    const saved=await api('/api/own-portfolio',{
                        method:'PUT',headers:{'Content-Type':'application/json',...exampleHeaders},
                        body:JSON.stringify({portfolio:pf,revision:'new'})
                    });
                    portfolioRoles[pf.id]='Admin';
                    portfolioRevisions[pf.id]=saved.revision;
                }else if(owner){
                    const saved=await api('/api/draft',{
                        method:'PUT',headers:{'Content-Type':'application/json','X-Draft-Revision':draftRevision,...exampleHeaders},
                        body:JSON.stringify({...hubData,activeId:pf.id,portfolios:[...hubData.portfolios,pf]})
                    });
                    draftRevision=saved.revision;
                    portfolioMeta=saved.metadata||portfolioMeta;
                }else{
                    throw Error('Sign in to create a portfolio');
                }
                if(staffExample)portfolioMeta[pf.id]={...portfolioMeta[pf.id],example:true};
                if(pf.kind==='group')rememberTeamDraft(pf,pf);
                hubData.portfolios.push(pf);
                ownedIds.push(pf.id);
                hubFilter='mine';
                creationBusy=false;
                closeModal();
                if(guide)window.PortfolioWalkthrough?.start(pf.id,guide.length,guide.example);
                try{openPortfolioById(pf.id);}
                catch(error){
                    console.error(error);
                    setView('hub');
                    showToast('Saved, but the editor could not open: '+error.message);
                    return false;
                }
                showToast(pf.kind==='group'?'Team created and saved':'Portfolio created and saved');
                return false;
            }catch(error){
                if(error.reason==='team_number_taken'){
                    const code=window.PortfolioCreation.roboticsCode(template);
                    const number=pf.customSections.find(s=>s.ftcTeam)?.ftcTeam.number;
                    const modal=openModal({title:'Team number already registered',bodyHTML:
                        '<p>Another portfolio uses '+esc(code)+' #'+esc(number)+'. If it belongs to your team, ask an admin for an invitation. Otherwise report the number and include an official team link for review.</p>'+
                        '<button type="button" class="btn btn-primary" data-dispute>Report this claim</button>'});
                    modal.querySelector('[data-dispute]').onclick=()=>openSupport(false,{subject:code+' #'+number+' team claim review',body:'Please check the claim for '+code+' #'+number+'. Official team link and context: '});
                }else showToast('Creation failed: '+error.message);
                return false;
            }finally{
                creationBusy=false;
                saveGeneration++;
                back.disabled=button.disabled=false;
                button.textContent='Create & Open';
                scheduleSync(1);
            }
        }

        function normalizePortfolio(raw) {
            const base = createDefaultPortfolio('blank');
            const m = Object.assign({}, base, raw || {});
            if (!PORTFOLIO_STATUSES[m.status]) m.status = 'active';
            m.banner = Object.assign({}, base.banner, (raw && raw.banner) || {});
            m.settings = Object.assign({}, base.settings, (raw && raw.settings) || {});
            if (!['blend', 'light', 'dark'].includes(m.settings.themeMode)) {
                m.settings.themeMode = m.settings.dark ? 'dark' : 'blend';
            }
            m.modules = Object.assign({}, base.modules, (raw && raw.modules) || {});
            m.todoSettings = Object.assign({}, base.todoSettings, (raw && raw.todoSettings) || {});
            m.customTitles = Object.assign({}, (raw && raw.customTitles) || {});
            m.bioStats = Object.assign({}, base.bioStats, (raw && raw.bioStats) || {});
            m.commissions = Object.assign({}, base.commissions, (raw && raw.commissions) || {});
            m.profiles = Array.isArray(m.profiles) ? m.profiles : [];
            m.projects = Array.isArray(m.projects) ? m.projects : [];
            m.goals = Array.isArray(m.goals) ? m.goals : [];
            m.upcoming = Array.isArray(m.upcoming) ? m.upcoming : [];
            m.interests = Array.isArray(m.interests) ? m.interests : [];
            m.todos = Array.isArray(m.todos) ? m.todos : [];
            m.certs = Array.isArray(m.certs) ? m.certs : [];
            m.artworks = Array.isArray(m.artworks) ? m.artworks : [];
            m.musicTracks = Array.isArray(m.musicTracks) ? m.musicTracks : [];
            m.courses = Array.isArray(m.courses) ? m.courses : [];
            m.finance = Array.isArray(m.finance) ? m.finance : [];
            m.resources = Array.isArray(m.resources) ? m.resources : [];
            m.financePrivate = m.financePrivate !== false;
            m.resourcesPrivate = m.resourcesPrivate !== false;
            m.memberPortfolioIds = Array.isArray(m.memberPortfolioIds) ? m.memberPortfolioIds : [];

            const requiredOrder = ['about', 'projects', 'artworks', 'music', 'certs', 'commissions', 'jobs', 'goals', 'upcoming', 'todos', 'interests', 'archive', 'finance', 'resources', 'community', 'courses'];
            m.hiddenSections=Array.isArray(m.hiddenSections)?m.hiddenSections.filter(key=>key!=='about'):[];
            m.customSections=Array.isArray(m.customSections)?m.customSections:[];
            requiredOrder.push(...m.customSections.map(s=>s.id));
            const existing = Array.isArray(m.sectionOrder) ? m.sectionOrder.filter(k => requiredOrder.includes(k)) : [];
            requiredOrder.forEach(k => { if (!existing.includes(k)) existing.push(k); });
            m.sectionOrder = existing;
            return m;
        }

        /* ================= STATE & STORAGE ================= */
        let hubData = null;
        let appData = null;
        let currentView = 'editor'; // 'hub' | 'editor'
        let isVisitorMode = false;
        let isLockedExport = false;
        let exportPin = null;
        let favouriteIds=new Set(),favouriteBusy=false; let hubFilter = 'global'; let discoveryData=[],ownedIds=[],visibilityModes={},publicViewing=false;
        let discoverySignature='',discoveryBusy=false,creationDates={};
        const worldNote=document.getElementById('world-growth-note');
        try {
            const started=sessionStorage.getItem('nexovia-session-start')||String(Date.now());
            sessionStorage.setItem('nexovia-session-start',started);
            fetch('/api/world-growth',{cache:'no-store'}).then(response=>response.ok?response.json():null).then(result=>{
                const stamp=result?.announcement;
                if(stamp && Number(started)>=stamp*1000 && sessionStorage.getItem('nexovia-world-seen')!==String(stamp)){
                    worldNote.hidden=false;
                    sessionStorage.setItem('nexovia-world-seen',String(stamp));
                }
            }).catch(()=>{});
            worldNote.querySelector('button').onclick=()=>{worldNote.hidden=true;};
        }catch(error){}
        let preferredFocus=[],focusOptions={},templateFocus={},interestTemplates={},reportCategories={};
        let ftcTeams=[],ftcTargets=[],ftcFirst=true,sponsorTeams=[],firstPrograms=[],firstBadges=[],firstMember=false,ftcPilot=false,pilotMember=false;
        async function refreshDiscovery(){if(discoveryBusy)return;discoveryBusy=true;try{
            const workspace=owner||collaborator;
            const [d,v]=await Promise.all([
                api(workspace?'/api/workspace-discovery':'/api/discovery'),
                workspace?api('/api/visibility'):{owned:[],modes:{}}
            ]);
            ftcPilot=!!d.pilot;pilotMember=!!d.pilotMember;
            const pilotLink=document.getElementById('pilot-link');
            if(pilotLink)pilotLink.hidden=!(ftcPilot&&(owner||pilotMember));
            firstPrograms=d.firstPrograms||[];firstBadges=d.firstBadges||[];firstMember=!!d.firstMember;
            sponsorTeams=d.sponsorTeams||[];ftcTeams=d.ftcTeams||[];ftcTargets=d.ftcTargets||[];
            const f={ids:d.favourites||[]};
            creationDates=d.dates??(await api('/api/creation-dates')).dates??{};
            window.PortfolioDiscovery.setLanguageTerms(d.language_terms||[]);preferredFocus=d.preferences||[];focusOptions=d.focus||{};templateFocus=d.templates||{};interestTemplates=d.interest_templates||{};reportCategories=d.report_categories||{};window.renderSponsors?.(d.sponsors||[]);const signature=JSON.stringify([firstPrograms,firstBadges,firstMember,sponsorTeams,ftcTeams,ftcTargets,d.portfolios,v.owned.slice().sort(),v.modes,f.ids.slice().sort(),creationDates,preferredFocus,window.PortfolioDiscovery.recentlyAdded(d.portfolios).map(p=>p.id)]);if(signature===discoverySignature)return;discoveryData=d.portfolios.map(normalizePortfolio);ownedIds=v.owned;visibilityModes=v.modes;favouriteIds=new Set(f.ids);if(currentView==='hub'&&!portfolioTransitionRunning&&document.getElementById('modal-overlay').classList.contains('hidden')&&Date.now()-lastActivity>1200){const y=window.scrollY;renderHub();window.scrollTo(0,y);discoverySignature=signature;}else if(currentView!=='hub')discoverySignature=signature;}finally{discoveryBusy=false;}}

        let refreshClicks=[],refreshBlockedUntil=0,manualRefreshBusy=false;
        function refreshCountdown(b,until){const tick=()=>{const left=Math.max(0,Math.ceil((until-Date.now())/1000));b.disabled=left>0;b.textContent=left?'Refresh in '+left+'s':'Refresh';if(!left)clearInterval(timer);};const timer=setInterval(tick,250);tick();}
        async function manualRefresh(){const b=document.getElementById('manual-refresh'),now=Date.now();if(manualRefreshBusy||now<refreshBlockedUntil)return;refreshClicks=refreshClicks.filter(t=>now-t<30000);if(refreshClicks.length>=3){refreshBlockedUntil=now+30000;b.disabled=true;refreshCountdown(b,refreshBlockedUntil);return;}refreshClicks.push(now);manualRefreshBusy=true;b.disabled=true;b.textContent='Refreshing…';try{await flushSave();await loadInitialData();await refreshDiscovery();setView('hub');showToast('Refreshed');}catch(e){showToast(e.message);}finally{manualRefreshBusy=false;refreshCountdown(b,Date.now()+2000);}}
        document.getElementById('manual-refresh').onclick=manualRefresh;
        function hubSource(){if(hubFilter==='favourites')return discoveryData.filter(p=>favouriteIds.has(p.id));if(hubFilter==='featured')return discoveryData.filter(p=>p.showcased||p.showcasedProjects);return publicScopes.includes(hubFilter)?discoveryData:hubData.portfolios.filter(p=>hubFilter==='mine'?ownedIds.includes(p.id):true);}
        let hubLayout = 'grid';
        let artFilter = 'all';
        let todoFilter = 'all';
        let isBannerCollapsed = false;
        let bannerExpandedHeight = 0;
        let bannerExpandTimer = null;
        const openLogProjects = new Set();
        const openCertPreviews = new Set();

        // In-memory audio registry (avoids duplicating large Base64 MP3 strings in DOM)
        const audioSrcRegistry = new Map();
        const audioEngine = {
            el: new Audio(),
            activeId: null,
            play(id, src) {
                if (this.activeId === id && this.el.getAttribute("src") === src) {
                    if (this.el.paused) this.el.play().catch(e => showToast("Audio: " + e.message));
                    else this.el.pause();
                } else {
                    this.activeId = id;
                    this.el.src = src;
                    this.el.play().catch(e => showToast("Audio: " + e.message));
                }
                updateAllAudioUI();
            }
        };
        audioEngine.el.addEventListener('timeupdate', updateAllAudioUI);
        audioEngine.el.addEventListener('loadedmetadata', updateAllAudioUI);
        audioEngine.el.addEventListener('error', () => { const e = audioEngine.el.error; if (e) showToast('Audio load failed (' + e.code + '): ' + (e.message || 'Check media URL')); });
        audioEngine.el.addEventListener('ended', () => { audioEngine.activeId = null; updateAllAudioUI(); });
        audioEngine.el.addEventListener('play', updateAllAudioUI);
        audioEngine.el.addEventListener('pause', updateAllAudioUI);

        let portfolioMeta = {};
        let scopedSaveBusy=false, creationBusy=false, saveGeneration=0, pendingSaves=0;
        let portfolioRoles={},portfolioRevisions={},editableProjects={},managerRole=false,canCreateExamples=false;
        let verifiedCreator=false;
        let draftRevision='empty', collaborator=false, collaboratorEdit=false, collaboratorProjects={}, collaboratorName='', collabBusy=false;
        let owner = false, csrf = '', saveQueue = Promise.resolve(), saveTimer, dirty = false;
        function uploadWithProgress(form,headers){
            const file=form.get('file');
            let panel=document.getElementById('upload-progress-panel');
            if(!panel){panel=document.createElement('section');panel.id='upload-progress-panel';panel.setAttribute('aria-label','File uploads');document.body.append(panel);}
            const item=document.createElement('div');item.className='upload-progress-item';
            const name=document.createElement('strong');name.textContent=file?.name||'File';
            const status=document.createElement('small');status.setAttribute('role','status');status.textContent='Preparing upload…';
            const bar=document.createElement('progress');bar.max=100;bar.setAttribute('aria-label','Upload progress');
            item.append(name,status,bar);panel.append(item);
            const mb=n=>(n/1000000).toFixed(2)+' MB';
            return new Promise((resolve,reject)=>{
                const xhr=new XMLHttpRequest();let finished=false;
                const finish=(error,data)=>{if(finished)return;finished=true;item.classList.toggle('upload-failed',!!error);status.textContent=error?error.message:'Upload complete';if(!error)bar.value=100;else bar.removeAttribute('value');setTimeout(()=>{item.remove();if(!panel.childElementCount)panel.remove();},error?9000:2500);error?reject(error):resolve(data);};
                xhr.upload.addEventListener('progress',e=>{if(finished)return;if(e.lengthComputable&&e.total>0){const pct=Math.min(100,Math.floor(e.loaded/e.total*100));bar.value=pct;status.textContent=pct+'% · '+mb(e.loaded)+' / '+mb(e.total)+' sent';}else{bar.removeAttribute('value');status.textContent=mb(e.loaded)+' sent';}});
                xhr.upload.addEventListener('load',()=>{if(finished)return;bar.value=100;status.textContent=/\.mov$/i.test(file?.name||'')?'100% sent · Converting and storing video…':'100% sent · Processing and storing…';});
                xhr.addEventListener('load',()=>{let data;try{data=JSON.parse(xhr.responseText);}catch(e){finish(Error('Upload failed (HTTP '+xhr.status+')'));return;}if(xhr.status>=200&&xhr.status<300)finish(null,data);else finish(Error(data.error||'Upload failed (HTTP '+xhr.status+')'));});
                xhr.addEventListener('error',()=>finish(Error('Upload failed: network error')));xhr.addEventListener('abort',()=>finish(Error('Upload interrupted')));xhr.addEventListener('timeout',()=>finish(Error('Upload timed out')));
                try{xhr.open('POST','/api/media');for(const [key,value] of Object.entries(headers))xhr.setRequestHeader(key,value);xhr.send(form);}catch(e){finish(e);}
            });
        }
        let policyPrompt=null;
        async function requestPolicyAcceptance(){
            if(policyPrompt)return policyPrompt;
            policyPrompt=(async()=>{
                const response=await fetch('/api/platform-policy',{cache:'no-store',credentials:'same-origin'});
                if(!response.ok)throw Error('Could not load platform terms');
                const policy=await response.json();if(policy.accepted)return true;
                return await new Promise(resolve=>{
                    const dialog=document.createElement('dialog');dialog.className='platform-policy-dialog';
                    const title=document.createElement('h2');title.textContent='Platform terms & privacy notice';dialog.append(title);
                    const version=document.createElement('p');version.textContent='Version '+policy.version;dialog.append(version);
                    const content=document.createElement('div');content.className='platform-policy-scroll';
                    const preview=document.createElement('p');preview.textContent='Review the platform terms and privacy notice before accepting. All sections are available below.';content.append(preview);
                    const details=document.createElement('details'),summary=document.createElement('summary');summary.textContent='Show more — full policy ('+policy.sections.length+' sections)';details.append(summary);
                    for(const [heading,body] of policy.sections){const t=document.createElement('h3'),p=document.createElement('p');t.textContent=heading;p.textContent=body;details.append(t,p);}details.addEventListener('toggle',()=>{summary.textContent=details.open?'Show less':'Show more — full policy ('+policy.sections.length+' sections)';});content.append(details);dialog.append(content);
                    const label=document.createElement('label'),check=document.createElement('input');check.type='checkbox';label.append(check,document.createTextNode(' I agree to the platform terms and acknowledge the privacy notice.'));dialog.append(label);
                    const error=document.createElement('p');error.setAttribute('role','alert');dialog.append(error);
                    const actions=document.createElement('div');actions.className='platform-policy-actions';const cancel=document.createElement('button'),accept=document.createElement('button');cancel.textContent='Not now';accept.textContent='Accept and continue';cancel.className='btn btn-surface';accept.className='btn policy-accent';accept.disabled=true;actions.append(cancel,accept);dialog.append(actions);
                    let done=false;const finish=value=>{if(done)return;done=true;dialog.close();dialog.remove();resolve(value);};cancel.onclick=()=>finish(false);dialog.addEventListener('cancel',e=>{e.preventDefault();finish(false);});check.onchange=()=>{accept.disabled=!check.checked;};
                    async function saveCookieChoice(choice){
                        accept.disabled=cancel.disabled=true;
                        try{
                            const response=await fetch('/schools/cookie-preferences',{
                                method:'POST',
                                body:new URLSearchParams({csrf,choice,inline:'1'})
                            });
                            if(!response.ok)throw Error('Cookie preference could not be saved. Try again.');
                            finish(true);
                        }catch(e){error.textContent=e.message;accept.disabled=cancel.disabled=false;}
                    }
                    accept.onclick=async()=>{
                        accept.disabled=true;
                        try{
                            const r=await fetch('/api/platform-policy',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:JSON.stringify({version:policy.version,accepted:true})});
                            if(!r.ok)throw Error('Acceptance could not be saved. Try again.');
                            if(!(await r.json()).offer_cookies){finish(true);return;}
                            const heading=document.createElement('h2');
                            heading.textContent='Cookie preferences';
                            const copy=document.createElement('p');
                            copy.textContent='Allow optional cookies to fill in your sign-in name on this browser. You still need your password and any required verification.';
                            dialog.replaceChildren(heading,copy,error,actions);
                            accept.textContent='Allow sign-in autofill';
                            cancel.textContent='Necessary cookies only';
                            accept.onclick=()=>saveCookieChoice('allow');
                            cancel.onclick=()=>saveCookieChoice('decline');
                            accept.disabled=false;
                        }catch(e){error.textContent=e.message;accept.disabled=!check.checked;}
                    };
                    document.body.append(dialog);dialog.showModal();
                });
            })();try{return await policyPrompt;}finally{policyPrompt=null;}
        }
        async function policyFetch(url,opts){
            let r=await fetch(url,opts);
            if(r.status===428){const d=await r.clone().json().catch(()=>({}));if(d.policy_required&&await requestPolicyAcceptance())r=await fetch(url,opts);}
            return r;
        }
        async function api(url, opts = {}) {
            if (window.NexoviaTraffic?.paused) throw Object.assign(Error('Activity is temporarily paused. Try again when traffic settles.'),{status:503,reason:'traffic'});
            const headers = {...opts.headers};
            if (opts.method && opts.method !== 'GET') headers['X-CSRF-Token'] = csrf;
            if(url==='/api/media'&&opts.method==='POST'&&opts.body instanceof FormData)return uploadWithProgress(opts.body,headers);
            const r = await policyFetch(url, {...opts, headers, credentials:'same-origin', cache:'no-store'});
            let data;try{data=await r.json();}catch(e){throw Error('Server response unavailable (HTTP '+r.status+')');}
            if (r.status===503 && ['traffic','suspected_flood'].includes(data.reason)) window.NexoviaTraffic?.show(data.reason);
            if (!r.ok && data.language_review && /^\/publication-language\/[A-Za-z0-9_-]+$/.test(data.language_review)){
                openModal({title:'Review the wording before sharing',bodyHTML:`<p>${esc(data.error)}</p><a class="btn btn-surface" href="${esc(data.language_review)}">Explain the wording or report a false match</a>`});
            }
            if (!r.ok) throw Object.assign(Error(data.error || 'Request failed (HTTP '+r.status+')'),{status:r.status,reason:data.reason,remaining:data.remaining});
            if (r.headers.get('X-Portfolio-Protection-Expired')==='1') {
                setTimeout(()=>showToast('Portfolio changed. Report-abuse protection ended. Automated holds can apply again, and the portfolio is awaiting review.'),0);
            }
            return data;
        }
        function status(t) { document.getElementById('online-status').textContent=t; }
        function offlineLabel(deadline) {
            const remaining=Math.ceil((deadline*1000-Date.now())/60000);
            if(remaining<=0)return 'Offline';
            const hours=Math.floor(remaining/60),minutes=remaining%60;
            return 'Goes offline in '+(hours?hours+'h ':'')+minutes+'m';
        }

        function offlineMarkup(deadline) {
            if(!Number.isSafeInteger(deadline)||deadline<=0||deadline>8640000000000)return '';
            const date=new Date(deadline*1000);
            return `<time class="portfolio-offline-countdown" data-offline-deadline="${deadline}" datetime="${date.toISOString()}" title="${esc(date.toLocaleString())}">${offlineLabel(deadline)}</time>`;
        }

        setInterval(()=>{
            if(!document.hidden)document.querySelectorAll('[data-offline-deadline]').forEach(label=>{
                label.textContent=offlineLabel(Number(label.dataset.offlineDeadline));
            });
        },15000);

        function metadataMarkup(p) {
            const m=portfolioMeta[p.id]||{};
            const date=v=>v?esc(new Date(v).toLocaleString()):'Unknown';
            return `<span class="publication-label">${m.published===true?'● Published':m.published===false?(m.offline_at?'○ Offline':'○ Private'):'Status not loaded'}</span>${offlineMarkup(m.offline_at)}<span>Created: ${date(m.created_at)}</span><span>Last updated: ${date(m.updated_at)}</span>`;
        }
        function refreshMetadataLabels() {
            document.querySelectorAll('[data-portfolio-metadata]').forEach(el=>{const p=hubData.portfolios.find(x=>x.id===el.dataset.portfolioMetadata);if(p)el.innerHTML=metadataMarkup(p);});
        }
        async function refreshPortfolioMetadata() {
            if (!owner&&!collaborator) return;
            try {portfolioMeta=await api('/api/portfolio-metadata');refreshMetadataLabels();}catch(e){portfolioMeta={};refreshMetadataLabels();showToast('Could not load publication status');}
        }
        let engagement = {};
        function engagementMarkup(p, interactive=false) {
            const st=engagement[p.id]||{}, s=p.settings||{}, edit=owner&&!isVisitorMode;
            if(!actionAvailable(p,'reactions'))return '';
            const views=s.showViews!==false, likes=s.showLikes!==false;
            const countLabel=(count,label)=>{
                const total=Number(count||0);
                return `${total.toLocaleString()} ${label}${total===1?'':'s'}`;
            };
            return `<div class="engagement-row" data-engagement="${esc(p.id)}" data-interactive="${interactive?1:0}">${views||edit?`<span>${countLabel(st.views,'view')}${!views?' (private)':''}</span>`:''}${likes||edit?`<span>${countLabel(st.likes,'like')}${!likes?' (private)':''}</span>`:''}${interactive&&!owner&&(!privatePreview||collaborator)&&!ownedIds.includes(p.id)?`<button type="button" class="btn btn-surface btn-sm" data-engage-like="${esc(p.id)}" aria-pressed="${!!st.liked}">${st.liked?'♥ Liked':'♡ Like'}</button>`:''}</div>`;
        }
        function refreshEngagementMarkup(id) {
            document.querySelectorAll('[data-engagement]').forEach(el=>{if(el.dataset.engagement!==id)return;const p=appData?.id===id?appData:hubData.portfolios.find(x=>x.id===id)||discoveryData.find(x=>x.id===id);if(p)el.outerHTML=engagementMarkup(p,el.dataset.interactive==='1');});
        }
        async function engage(id,action) {
            if(owner||privatePreview&&!collaborator)return;
            try {const update=await api('/api/engagement',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({portfolio:id,action})});if(update.tracked!==false){engagement[id]=update;refreshEngagementMarkup(id);}}catch(e){if(action!=='view')showToast(e.message);}
        }
        document.addEventListener('click',e=>{const b=e.target.closest('[data-engage-like]');if(!b)return;e.stopPropagation();if(b.disabled)return;b.disabled=true;const id=b.dataset.engageLike;engage(id,engagement[id]?.liked?'unlike':'like').finally(()=>{b.disabled=false;});});

        let syncConfig={enabled:true,active:15,idle:60,idle_after:120,cache:10,retry_max:300},syncRevision='',syncTimer,syncBusy=false,syncErrors=0,lastActivity=Date.now(),pendingPublic=null;
        function scheduleSync(seconds){clearTimeout(syncTimer);if(!document.hidden&&navigator.onLine)syncTimer=setTimeout(liveSync,seconds*1000);}
        function applyPendingPublic(){
            if(owner||collaborator||!pendingPublic||currentView!=='hub'||portfolioTransitionRunning||!document.getElementById('modal-overlay').classList.contains('hidden')||document.activeElement?.matches('input,textarea,select,button'))return;
            const next=pendingPublic;pendingPublic=null;const cards=document.getElementById('hub-cards');const x=cards?.scrollLeft||0,y=window.scrollY;
            refreshDiscovery().catch(()=>{});hubData=next;hubData.portfolios=(hubData.portfolios||[]).map(normalizePortfolio);appData=hubData.portfolios.find(p=>p.id===appData?.id)||hubData.portfolios[0]||createDefaultPortfolio('blank');renderHub();if(cards)cards.scrollLeft=x;window.scrollTo(0,y);
        }
        async function syncCollaborator(){if(collabBusy||creationBusy||pendingSaves||dirty)return;const generation=saveGeneration;collabBusy=true;try{const r=await fetch('/api/state?revision='+encodeURIComponent(draftRevision)+(currentView==='editor'&&appData?.kind==='group'?'&metadata=1':''),{cache:'no-store'});if(r.status===403){status('Session ended — sign in again');return;}if(!r.ok)return;const d=await r.json();if(generation!==saveGeneration||creationBusy||pendingSaves||dirty)return;if(!d.collaborator){status('Session ended');return;}document.getElementById('platform-inbox').classList.toggle('hidden',!d.manager);if(d.roles){portfolioRoles=d.roles;if(currentView==='editor'&&!isVisitorMode&&portfolioRoles[appData.id]!=='Admin'){isVisitorMode=true;isLockedExport=true;renderAll();}}document.getElementById('finance-workspace')?.classList.toggle('hidden',!d.finance);managerRole=!!d.manager;canCreateExamples=!!d.can_create_examples;verifiedCreator=!!d.verified_creator;document.getElementById('management-dashboard').classList.toggle('hidden',!managerRole);document.body.classList.toggle('management-manager',managerRole);if(currentView==='hub'&&!dirty)status(collaboratorName+' • '+(managerRole?'Website Manager':verifiedCreator?'Verified Creator':'Creator'));if(d.editable)editableProjects=d.editable;if(d.data&&d.revision!==draftRevision&&!dirty&&!scopedSaveBusy&&currentView==='hub'&&!portfolioTransitionRunning&&document.getElementById('modal-overlay').classList.contains('hidden')&&!document.activeElement?.matches('input,textarea,select')){hubData=d.data;hubData.portfolios=hubData.portfolios.map(normalizeDraftPortfolio);appData=hubData.portfolios.find(p=>p.id===appData?.id)||hubData.portfolios[0]||createDefaultPortfolio('blank');draftRevision=d.revision;portfolioRevisions=d.portfolio_revisions||{};collaboratorProjects=d.projects;renderHub();}else if(d.revision!==draftRevision)status('Remote changes available — return to hub or reload');}catch(e){status('Connection interrupted');}finally{collabBusy=false;}}
        function requestProjectLock(portfolio,project,action,lease) {
            if(!action) return api('/api/project-edit-lock?'+new URLSearchParams({portfolio,project}));
            return api('/api/project-edit-lock',{method:'POST',headers:{'Content-Type':'application/json'},
                body:JSON.stringify({portfolio,project,action,lease})});
        }

        let openingTeamProject=false;
        async function beginTeamProject(portfolio,project) {
            if(openingTeamProject)return null;
            openingTeamProject=true;
            const source=appData;
            try {
                await flushSave();
                const result=await requestProjectLock(portfolio,project,'acquire');
                if(appData!==source || currentView!=='editor' || publicViewing) {
                    requestProjectLock(portfolio,project,'release',result.lease).catch(()=>{});
                    return null;
                }
                return {...result,portfolio};
            } catch(error) {
                showToast(error.message);
                return null;
            } finally { openingTeamProject=false; }
        }

        function trackTeamProjectEdit(field,edit) {
            const overlay=document.getElementById('modal-overlay');
            const args=[edit.portfolio,edit.project.id];
            let refreshing=false;
            const detach=()=>{
                observer.disconnect();
                clearInterval(timer);
                window.removeEventListener('pagehide',leave);
                document.removeEventListener('visibilitychange',refresh);
            };
            const leave=()=>{
                detach();
                if(edit.finished || edit.saving)return;
                fetch('/api/project-edit-lock',{method:'POST',keepalive:true,credentials:'same-origin',
                    headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},
                    body:JSON.stringify({portfolio:args[0],project:args[1],action:'release',lease:edit.lease})
                }).catch(()=>{});
            };
            async function refresh() {
                if(document.hidden || refreshing || edit.saving || edit.finished)return;
                refreshing=true;
                try { await requestProjectLock(...args,'refresh',edit.lease); }
                catch(error) { if([403,404,423].includes(error.status)) { detach(); showToast(error.message); } }
                finally { refreshing=false; }
            }
            const timer=setInterval(refresh,60000);
            const observer=new MutationObserver(()=>{
                if(!field.isConnected || overlay.classList.contains('hidden'))leave();
            });
            observer.observe(overlay,{attributes:true,attributeFilter:['class'],childList:true,subtree:true});
            window.addEventListener('pagehide',leave);
            document.addEventListener('visibilitychange',refresh);
        }

        async function teamProjectLocks(portfolio,project) {
            try {
                const state=await requestProjectLock(portfolio,project);
                const body=openModal({title:'Project edit locks',bodyHTML:`
                    <p role="status">${state.on_hold?'This project is on moderation hold.':state.editing?'An editor has this project open.':state.protected?'This project is locked while its editor is away.':'This project is available to edit.'}</p>
                    <p>The away lock stays on until you or a team admin removes it. Readers keep their existing access.</p>
                    <div class="team-action-row">
                        ${!state.protected&&!state.editing&&!state.on_hold?'<button class="btn btn-primary" data-project-lock-action="protect">Lock while away</button>':''}
                        ${state.protected&&state.can_unlock?'<button class="btn btn-primary" data-project-lock-action="unprotect">Remove away lock</button>':''}
                        ${state.editing&&state.admin?'<button class="btn btn-surface" data-project-lock-action="clear">End active edit</button>':''}
                    </div>`});
                body.querySelectorAll('[data-project-lock-action]').forEach(button=>button.onclick=async()=>{
                    const action=button.dataset.projectLockAction;
                    if(action==='clear'&&!confirm('End the active edit? The editor may still have unsaved changes.'))return;
                    button.disabled=true;
                    try {
                        await requestProjectLock(portfolio,project,action);
                        await teamProjectLocks(portfolio,project);
                    } catch(error) { showToast(error.message); }
                    finally { button.disabled=false; }
                });
            } catch(error) { showToast(error.message); }
        }

        async function changeProject(project,change) {
            if(appData.kind!=='group'){
                change(project);saveData();renderAll();return true;
            }
            const edit=await beginTeamProject(appData.id,project.id);
            if(!edit){renderAll();return false;}
            const fresh=edit.project;
            change(fresh);
            if(await saveFullTeamProject(edit,fresh))return true;
            requestProjectLock(edit.portfolio,fresh.id,'release',edit.lease).catch(()=>{});
            renderAll();return false;
        }

        function copyProjectText(title,description) {
            const url=URL.createObjectURL(new Blob([title+'\n'+description],{type:'text/plain'}));
            const link=document.createElement('a');
            link.href=url; link.download='unsaved-project.txt'; link.click();
            setTimeout(()=>URL.revokeObjectURL(url),1000);
        }

        async function editCollaboratorProject(p) {
            if(publicViewing)return;
            const pid=appData.id;
            const team=appData.kind==='group';
            const edit=team?await beginTeamProject(pid,p.id):null;
            if(team&&!edit)return;
            const source=edit?.project||p;
            const revision=edit?.revision||collaboratorProjects[pid]?.[p.id];
            const body=openModal({title:'Edit project',bodyHTML:`
                <div class="field"><label for="cp-title">Title</label><input class="input" id="cp-title" maxlength="120" value="${esc(source.title)}"></div>
                <div class="field"><label for="cp-desc">Description</label><textarea class="textarea" id="cp-desc" maxlength="20000">${esc(source.description||'')}</textarea></div>
                <p>${edit?'You have the edit lock. Saving or closing frees the project.':'Your role can edit the title and description.'}</p>`,
                extraButtons:'<button type="button" class="btn btn-surface" id="cp-copy">Download unsaved text</button>',
                onSave:async()=>{
                    if(edit?.saving)return false;
                    if(edit)edit.saving=true;
                    const title=body.querySelector('#cp-title').value.trim(),description=body.querySelector('#cp-desc').value;
                    try {
                        const result=await api('/api/collaboration',{method:'PUT',headers:{'Content-Type':'application/json'},
                            body:JSON.stringify({portfolio:pid,project:p.id,revision,title,description,lease:edit?.lease})});
                        if(edit)edit.finished=true;
                        p.title=title;p.description=description;
                        collaboratorProjects[pid][p.id]=result.revision;
                        renderAll();showToast('Project saved');
                    } catch(error) { showToast(error.message);return false; }
                    finally { if(edit)edit.saving=false; }
                }});
            const title=body.querySelector('#cp-title'),description=body.querySelector('#cp-desc');
            document.getElementById('cp-copy').onclick=()=>copyProjectText(title.value,description.value);
            if(edit)trackTeamProjectEdit(title,edit);
        }

        async function saveFullTeamProject(edit,project) {
            if(edit.saving)return false;
            edit.saving=true;
            try {
                const result=await api('/api/own-portfolio',{method:'PUT',headers:{'Content-Type':'application/json'},
                    body:JSON.stringify({portfolio:edit.portfolio,project:edit.project.id,project_edit:project,
                        revision:edit.revision,lease:edit.lease})});
                edit.finished=true;
                const current=hubData.portfolios.find(p=>p.id===edit.portfolio);
                if(current)Object.assign(current,normalizeDraftPortfolio(result.portfolio));
                portfolioRevisions[edit.portfolio]=result.revision;
                if(draftRevision===result.previous_draft_revision)draftRevision=result.draft_revision;
                status('Draft saved');renderAll();
                showToast(project?'Project saved':'Project deleted');
                return true;
            } catch(error) { showToast(error.message);return false; }
            finally { edit.saving=false; }
        }

        async function liveSync(){
            if(syncBusy||document.hidden||!navigator.onLine)return;if(collaborator){await syncCollaborator();await syncTeamDraft().catch(()=>{});if(currentView==='hub'&&publicScopes.includes(hubFilter)&&!document.activeElement?.matches('input,textarea,select')&&document.getElementById('modal-overlay').classList.contains('hidden'))await refreshDiscovery().catch(()=>{});scheduleSync(currentView==='hub'?1.5:3);return;}syncBusy=true;const wasOwner=owner;
            try{const d=await api('/api/sync?revision='+encodeURIComponent(syncRevision));if(owner!==wasOwner)return;syncConfig=d.settings||syncConfig;syncErrors=0;
                if(d.owner===owner&&d.counts){for(const [id,st] of Object.entries(d.counts)){const old=engagement[id]||{};if(old.views!==st.views||old.likes!==st.likes){engagement[id]={liked:old.liked,...st};refreshEngagementMarkup(id);}}}
                if(owner&&d.owner&&d.revision&&d.revision!==draftRevision&&!dirty&&!pendingSaves&&!creationBusy){if(currentView==='hub'&&!portfolioTransitionRunning&&document.getElementById('modal-overlay').classList.contains('hidden')){const g=saveGeneration;const fresh=await api('/api/state');if(g===saveGeneration&&!dirty&&!pendingSaves&&!creationBusy&&currentView==='hub'&&fresh.owner&&document.getElementById('modal-overlay').classList.contains('hidden')){hubData=fresh.data||hubData;hubData.portfolios=hubData.portfolios.map(normalizeDraftPortfolio);draftRevision=fresh.revision;appData=hubData.portfolios.find(p=>p.id===appData?.id)||hubData.portfolios[0]||createDefaultPortfolio('blank');renderHub();}}else if(appData?.kind!=='group')status('Remote draft changed — reload before editing');}if(!owner&&d.data){pendingPublic=d.data;syncRevision=d.revision;}applyPendingPublic();if(currentView==='hub'&&document.getElementById('modal-overlay').classList.contains('hidden')&&!document.activeElement?.matches('input,textarea,select'))await refreshDiscovery().catch(()=>{});
            }catch(e){syncErrors++;}finally{if(owner)await syncTeamDraft().catch(()=>{});syncBusy=false;const base=syncConfig.enabled?(Date.now()-lastActivity>syncConfig.idle_after*1000?syncConfig.idle:syncConfig.active):300;scheduleSync((syncErrors?Math.max(base,Math.min(syncConfig.retry_max,base*Math.pow(2,Math.min(syncErrors,5)))):base)*(1+Math.random()*.15));}
        }
        async function openSyncSettings(){try{const d=await api('/api/sync-settings');const fields=[['active','Active interval (seconds)',2,300],['idle','Idle interval (seconds)',15,900],['idle_after','Idle after (seconds)',30,1800],['cache','Server cache (seconds)',5,120],['retry_max','Maximum retry delay (seconds)',60,900]];const body=openModal({title:'Live sync settings',bodyHTML:`<label><input type="checkbox" id="sync-enabled" ${d.enabled?'checked':''}> Enable live synchronization</label>${fields.map(([k,label,min,max])=>`<div class="field"><label>${label}</label><input class="input" type="number" id="sync-${k}" min="${min}" max="${max}" value="${d[k]}"></div>`).join('')}<p>Hidden tabs pause. Disabled clients check settings occasionally. Published structural changes are deferred until returning to the hub.</p>`,onSave:async()=>{const q={enabled:body.querySelector('#sync-enabled').checked};for(const [k] of fields)q[k]=Number(body.querySelector('#sync-'+k).value);syncConfig=await api('/api/sync-settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(q)});scheduleSync(1);showToast('Sync settings saved');}});}catch(e){showToast(e.message);}}
        async function openAnalytics(id){try{const d=await api('/api/analytics?portfolio='+encodeURIComponent(id));const pf=hubData.portfolios.find(p=>p.id===id);const max=Math.max(1,...d.daily.map(x=>x.views));openModal({title:'Analytics — '+(pf?.banner?.title||'Portfolio'),wide:true,bodyHTML:`<div class="grid-2"><div class="card"><strong>${d.views}</strong> total daily unique views</div><div class="card"><strong>${d.likes}</strong> current likes</div></div><h3>Last 30 days (UTC)</h3><div style="display:flex;align-items:end;gap:3px;height:130px;border-bottom:1px solid var(--border)">${d.daily.map(x=>`<div title="${esc(x.date)}: ${x.views}" style="flex:1;background:var(--accent);height:${x.views/max*100}%;min-height:1px"></div>`).join('')}</div><p>${d.daily.reduce((n,x)=>n+x.views,0)} views in the last 30 days</p><details><summary>Daily counts</summary>${d.daily.map(x=>`<div>${esc(x.date)}: ${x.views}</div>`).join('')}</details><small>Views count one browser session per UTC day; not verified unique people. Owner activity excluded.</small>`});}catch(e){showToast(e.message);}}
        ['pointerdown','keydown','scroll','touchstart'].forEach(event=>document.addEventListener(event,()=>{lastActivity=Date.now();},{passive:true,capture:true}));
        document.addEventListener('visibilitychange',()=>{if(document.hidden)clearTimeout(syncTimer);else scheduleSync(1);});window.addEventListener('online',()=>scheduleSync(1));window.addEventListener('offline',()=>clearTimeout(syncTimer));
        function reportAccount(target,publicToken=false,category='profile'){const b=openModal({title:'Report account',bodyHTML:'<p>Describe the issue for private moderation review. Reports do not automatically restrict an account.</p><textarea class="textarea" id="ar-reason" maxlength="2000"></textarea>',onSave:async()=>{try{await api('/api/account-reports',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'report',...(publicToken?{public_token:target}:{target}),category,reason:b.querySelector('#ar-reason').value})});showToast('Report submitted');return true;}catch(e){showToast(e.message);return false;}}});}
        async function openAccountReports(previewId=''){try{const preview=typeof previewId==='string'&&!!previewId;const d=await api('/api/account-reports'+(preview?'?preview='+encodeURIComponent(previewId):''));const b=openModal({title:preview?'Moderation preview':'Account moderation',wide:true,bodyHTML:`${preview?'<p>Read-only preview of this account’s flags and reports in the moderation queue.</p><button class="btn btn-surface" id="moderation-preview-back">Back to Manage account</button>':owner?'<button class="btn btn-surface" id="all-accounts-search">Account & staff management</button>':''}<h3>Flagged accounts</h3><p>Concurrent session conflicts only. A flag does not freeze an account.</p><input class="inp" id="flag-search" placeholder="Search account name, username or User ID"><div id="flag-results"></div><h3>Reported accounts</h3>${d.items.map(x=>`<div class="card"><strong>${esc(x.name)}</strong> · ${x.frozen?'Existing hold':'Pending review'}<p>${esc(x.reason)}</p><small>Account case · ${esc(x.case_ref)}</small>${preview?'':caseLinks('Account',x.case_ref)}${preview?'':`<button class="btn btn-surface" data-release="${esc(x.target)}">Resolve reports / release existing hold</button>`}</div>`).join('')||'<p>No open account reports.</p>'}`});const draw=()=>{const q=b.querySelector('#flag-search').value.toLowerCase();b.querySelector('#flag-results').innerHTML=[true,false].map(p=>`<h4>${p?'Pending review':'Resolved flags'}</h4>${(d.flagged||[]).filter(x=>x.pending===p&&(matchesModerationSearch(q,[x.name,x.username].join(' '))||String(x.target).toLowerCase().includes(q))).map(x=>`<div class="card"><strong>${esc(x.name)}</strong> · ${esc(x.username)}<p><small>${esc(x.target)}</small></p><p>Current conflicts: ${x.attempts} · Total: ${x.total} · Flags: ${x.flags}</p><small>Last detected: ${esc(new Date(x.last*1000).toLocaleString())}</small>${p&&!preview?`<button class="btn btn-surface" data-resolve-flag="${esc(x.target)}">Resolve flag</button>`:''}</div>`).join('')||'<p>None.</p>'}`).join('');b.querySelectorAll('[data-resolve-flag]').forEach(x=>x.onclick=()=>run('resolve_flag',x.dataset.resolveFlag));};const run=async(action,target)=>{if(!confirm('Confirm review action?'))return;try{await api('/api/account-reports',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,target})});openAccountReports();}catch(e){showToast(e.message);}};b.querySelector('#flag-search').oninput=draw;if(preview)b.querySelector('#moderation-preview-back').onclick=()=>ownerAccountDetail(previewId);draw();b.querySelectorAll('[data-release]').forEach(x=>x.onclick=()=>run('release',x.dataset.release));}catch(e){showToast(e.message);}}

        document.getElementById('management-dashboard').onclick=()=>{setOnlineMenu(false);openManagementDashboard();};
        let managementTab='Overview';
        const managementLabels={active_people:'Active users · last 5 min',creators:'Creators',verified_creators:'Verified creators',verified_professions:'Verified professions',browsing_accounts:'Browsing accounts',accounts:'Access keys',cases:'Open moderation cases',deletions:'Planned deletions',portfolios:'Portfolios',published:'Published portfolios',reports:'Account reports',teams:'Teams'};
        let inlinePanel=null,inlineStack=[],inlineTitle='';
        async function openAuditLogOriginal(before=null){try{const d=await api('/api/audit-log'+(before===null?'':'?before='+before));const b=openModal({title:'Audit log',wide:true,bodyHTML:`<p class="comm-empty">Read-only security and account activity. Access to this log is recorded.</p><div class="audit-list">${d.items.map(e=>`<div class="card"><strong>${esc(e.event)}</strong><small>${esc(new Date(e.at*1000).toLocaleString())} · Account ${esc(e.account)}</small></div>`).join('')||'<p>No activity.</p>'}</div><div class="row"><button class="btn btn-surface" id="audit-new">Latest</button>${d.more?'<button class="btn btn-surface" id="audit-older">Older events</button>':''}</div>`});b.querySelector('#audit-new').onclick=()=>openAuditLog();const older=b.querySelector('#audit-older');if(older)older.onclick=()=>openAuditLog(d.items.at(-1).id);}catch(e){showToast(e.message);}}
        async function openAuditLog(before=null){await openAuditLogOriginal(before);if(!owner)return;const body=inlinePanel?.querySelector('.management-inline-body')||document.getElementById('modal-body');if(!body.querySelector('.audit-list'))return;const btn=document.createElement('button');btn.className='btn btn-surface';btn.textContent='Clean old audit entries';body.prepend(btn);btn.onclick=async()=>{const days=Number(prompt('Delete entries older than 30, 90 or 365 days','90'));if(![30,90,365].includes(days)||prompt('Type CLEAN LOG to confirm')!=='CLEAN LOG')return;try{await api('/api/audit-log',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({days,confirm:'CLEAN LOG'})});openAuditLog();}catch(e){showToast(e.message);}};}
        async function openAuthIncidents(){
          const b=openModal({title:'Authentication security incidents',wide:true,bodyHTML:'<p>Confirmed compromise hides the account’s work and opens email recovery. Review unresolved recovery after 30 days.</p><div id="incident-list">Loading…</div>'});
          const root=b.querySelector('#incident-list');
          async function load(){try{const d=await api('/api/auth-incidents');root.innerHTML=d.items.map((x,i)=>`<section class="card" style="padding:12px;margin:8px 0"><strong>${esc(x.name)}</strong><p>${esc(x.kid)} · ${x.failures} threshold failures · ${esc(x.restriction)} · Priority: ${esc(x.priority)} · ${x.resolved?'Resolved':'Unresolved'}</p><p>Last incident: ${esc(new Date(x.updated*1000).toLocaleString())}${x.last_success?' · Later verification: '+esc(new Date(x.last_success*1000).toLocaleString()):''}${x.due?(x.restriction==='recovering'?' · Review due: ':' · Deletion due: ')+esc(new Date(x.due*1000).toLocaleString()):''}</p>${(x.kid==='owner'?['resolve']:['recover','reset','lift','blacklist','corrupt','resolve']).map(a=>`<button class="btn btn-surface" data-i="${i}" data-a="${a}">${esc(({recover:'Confirm compromise and open recovery',reset:'Reset credentials',lift:'Lift restriction',blacklist:'Blacklist',corrupt:'Confirm corrupted (14 days)',resolve:'Resolve report'})[a])}</button>`).join(' ')}</section>`).join('')||'<p>No incidents.</p>';root.querySelectorAll('[data-a]').forEach(btn=>btn.onclick=async()=>{const a=btn.dataset.a,x=d.items[Number(btn.dataset.i)];if(!confirm('Confirm '+a+' for '+x.name+'?'))return;btn.disabled=true;try{const r=await api('/api/auth-incidents',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({kid:x.kid,action:a,confirm:a==='corrupt'?'CORRUPT':''})});if(r.key)prompt('Copy the new single account activation key securely. Lift quarantine separately after identity verification.',r.key);await load();refreshTeamUnread(true);}catch(e){showToast(e.message);btn.disabled=false;}});}catch(e){root.textContent=e.message;}}load();
        }
        async function openAuthenticationActivity(){
          const b=openModal({title:'Authentication activity',wide:true,bodyHTML:`<p>Server-side 2FA attempts · Last 30 days · Up to 10,000 records</p><div style="display:flex;gap:8px;flex-wrap:wrap"><input class="input" id="auth-query" placeholder="Account name or ID"><select class="input" id="auth-result"><option value="">All results</option><option value="success">Successful</option><option value="failed">Failed</option><option value="limited">Rate limited</option></select><button class="btn btn-surface" id="auth-refresh">Search / refresh</button></div><div id="auth-events" style="overflow-x:auto"></div><div style="display:flex;gap:8px;align-items:center"><button class="btn btn-surface" id="auth-prev">Previous</button><span id="auth-page"></span><button class="btn btn-surface" id="auth-next">Next</button></div>`});
          let page=0,seq=0;const el=id=>b.querySelector('#'+id);
          async function load(){const n=++seq;try{const d=await api('/api/authentication-activity?'+new URLSearchParams({page:String(page),q:el('auth-query').value,result:el('auth-result').value}));if(n!==seq)return;el('auth-events').innerHTML=d.events.length?`<table style="width:100%;text-align:left;border-spacing:8px"><thead><tr><th>Time</th><th>Account</th><th>Action</th><th>Result</th><th>Method</th></tr></thead><tbody>${d.events.map(e=>`<tr><td>${esc(new Date(e.at*1000).toLocaleString())}</td><td>${esc(e.name)}<br><small>${esc(e.kid)}</small></td><td>${esc(e.context)}</td><td>${esc(e.result)}</td><td>${esc(e.method)}</td></tr>`).join('')}</tbody></table>`:'<p>No matching attempts.</p>';el('auth-page').textContent='Page '+(page+1);el('auth-prev').disabled=page===0;el('auth-next').disabled=!d.more;}catch(e){if(n===seq)el('auth-events').textContent=e.message;}}
          el('auth-refresh').onclick=()=>{page=0;load();};el('auth-result').onchange=()=>{page=0;load();};el('auth-prev').onclick=()=>{if(page>0){page--;load();}};el('auth-next').onclick=()=>{page++;load();};load();
        }

        function openTestingCentre(){
            const box=openModal({title:'Testing centre',wide:true,bodyHTML:
                '<p>Check drafts, project permissions, invite capacity, reporting and file signatures. Notification tests use your saved preferences to simulate delivery failures. Expected failures should pass. No mail is sent and no test files are stored.</p>'+
                '<label>Fresh authenticator code <input inputmode="numeric" autocomplete="off" type="password" maxlength="6" placeholder="6 digits"></label> '+
                '<div class="testing-actions"><button class="btn btn-primary" type="button" data-suite="all">Run all checks</button>'+
                '<button class="btn btn-surface" type="button" data-suite="vault">Vault Security Test</button></div>'+
                '<p class="muted">Vault only uses temporary sample records and simulated mail. It does not check live files or your own offline keys.</p>'+
                '<p role="status"></p><div class="testing-output"></div>'});
            const input=box.querySelector('input'), buttons=box.querySelectorAll('button[data-suite]');
            const status=box.querySelector('[role=status]'), output=status.nextElementSibling;
            for(const start of buttons)start.onclick=async()=>{
                const suite=start.dataset.suite;
                const code=input.value.trim();
                input.value='';
                if(!/^[0-9]{6}$/.test(code)){status.textContent='Enter six digits.';return;}
                buttons.forEach(b=>b.disabled=true);
                status.textContent=suite==='vault'?'Checking the sample vault…':'Running checks…';
                output.replaceChildren();
                try{
                    const report=await api('/api/owner-checks',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({code,suite})});
                    const rows=report.checks;
                    const summary=document.createElement('p');
                    summary.textContent=suite==='vault'?`Vault Security Test · ${report.resources.elapsed_ms} ms`:`${report.resources.fixture_bytes} fixture bytes · ${report.resources.sqlite_allocated_bytes} bytes allocated by SQLite · ${report.resources.elapsed_ms} ms`;
                    output.append(summary);
                    for(const [scenario, timings] of Object.entries(report.resources.signup_timings_ms || {})){
                        const row=document.createElement('p');
                        row.textContent=scenario.replaceAll('_',' ')+': '+timings.map(ms=>ms+' ms').join(' / ');
                        output.append(row);
                    }
                    const examples=document.createElement('details');
                    const label=document.createElement('summary');label.textContent='Example moderation and reported messages';examples.append(label);
                    Object.values(report.examples).forEach(message=>{const p=document.createElement('p');p.textContent=message;examples.append(p);});
                    if(suite==='all')output.append(examples);
                    status.textContent=rows.filter(r=>r.passed).length+' of '+rows.length+' passed | Run '+report.run;
                    const save=document.createElement('button'), clear=document.createElement('button');
                    save.className=clear.className='btn btn-surface';
                    save.textContent='Export JSON';
                    clear.textContent='Delete report';
                    save.onclick=()=>{
                        const link=document.createElement('a');
                        link.href=URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:'application/json'}));
                        link.download='checks-'+report.run+'.json';
                        link.click();
                        setTimeout(()=>URL.revokeObjectURL(link.href),1000);
                    };
                    clear.onclick=()=>{output.replaceChildren();status.textContent='Report deleted.';};
                    const frame=document.createElement('div'), table=document.createElement('table');
                    frame.className='testing-table-frame';
                    frame.tabIndex=0;
                    frame.setAttribute('role','region');
                    frame.setAttribute('aria-label','Test results');
                    table.className='testing-table';
                    const headings=['Account / area','Check','Expected','Actual','Result'];
                    const format=(v,action)=>Array.isArray(v)?v.join(', '):typeof v==='boolean'?(action.startsWith('Edit project ')?(v?'Allow':'Deny'):(v?'Yes':'No')):String(v);
                    const header=table.createTHead().insertRow(), body=table.createTBody();
                    headings.forEach(heading=>{
                        const cell=document.createElement('th');
                        cell.scope='col';
                        cell.textContent=heading;
                        header.append(cell);
                    });
                    for(const check of rows){
                        const row=body.insertRow();
                        row.classList.toggle('testing-failure',!check.passed);
                        [check.account,check.action,format(check.expected,check.action),format(check.actual,check.action),check.passed?'Pass':'Fail'].forEach((value,i)=>{
                            const cell=row.insertCell();
                            cell.dataset.label=headings[i];
                            cell.textContent=value;
                        });
                    }
                    const actions=document.createElement('div');
                    actions.className='testing-actions';
                    actions.append(save,clear);
                    frame.append(table);
                    output.append(actions,frame);
                }catch(e){status.textContent=e.message;}
                finally{buttons.forEach(b=>b.disabled=false);}
            };
        }

        async function openOwnerActivity(){
            const body=openModal({title:'Owner activity',wide:true,bodyHTML:
                '<p>History of owner actions that write to the server. The latest 5,000 are kept.</p>'+
                '<div class="owner-activity-controls"><label><input type="checkbox" data-errors> Errors only</label>'+
                '<button type="button" class="btn btn-surface" data-refresh>Refresh</button></div>'+
                '<p role="status"></p><div data-list></div>'+
                '<button type="button" class="btn btn-surface" data-more hidden>Load older events</button>'});
            const status=body.querySelector('[role=status]');
            const list=body.querySelector('[data-list]');
            const more=body.querySelector('[data-more]');
            const refresh=body.querySelector('[data-refresh]');
            const failures=body.querySelector('[data-errors]');
            let cursor=null;
            async function load(append=false){
                refresh.disabled=more.disabled=failures.disabled=true;
                status.textContent='Loading activity?';
                const query=new URLSearchParams({failures:failures.checked?'1':'0'});
                if(append&&cursor!==null)query.set('before',cursor);
                try{
                    const result=await api('/api/owner-activity?'+query);
                    if(!append)list.replaceChildren();
                    for(const row of result.items){
                        const entry=document.createElement('article');
                        entry.className='owner-activity-entry';
                        const title=document.createElement('strong');
                        title.textContent=row.operation;
                        const outcome=document.createElement('span');
                        outcome.className=row.status>=400?'owner-activity-error':'';
                        outcome.textContent=(row.status>=400?'Failed ? ':'Completed ? ')+'HTTP '+row.status;
                        const time=document.createElement('small');
                        time.textContent=new Date(row.at*1000).toLocaleString()+' ? '+row.method;
                        entry.append(title,outcome,time);
                        if(row.detail){
                            const detail=document.createElement('p');
                            detail.textContent=row.detail;
                            entry.append(detail);
                        }
                        list.append(entry);
                    }
                    cursor=result.items.at(-1)?.id??null;
                    more.hidden=!result.more;
                    status.textContent=list.childElementCount?'':'No activity matches this view.';
                }catch(error){status.textContent=error.message;}
                finally{refresh.disabled=more.disabled=failures.disabled=false;}
            }
            refresh.onclick=()=>load();
            failures.onchange=()=>load();
            more.onclick=()=>load(true);
            await load();
        }

        async function openOwnerEmail(){try{
            const url=new URL(location.href);
            const reveal=url.searchParams.get('reveal-email')==='1';
            if(reveal){url.searchParams.delete('reveal-email');history.replaceState(null,'',url.pathname+url.search+url.hash);}
            const d=await api('/api/owner-email'+(reveal?'?reveal=1':''));
            const hiddenAddress=(key)=>d.config['has_'+key]?'Verified email on file':'Not configured';
const b=openModal({title:'Email & notifications',bodyHTML:`<p>${d.configured?'Mail provider configured':'Mail provider not configured'}. Verify again in <a href="/two-factor?return=dashboard&amp;tab=${encodeURIComponent(managementTab)}&amp;panel=owner-email">Two-factor authentication</a> before making changes.</p><label>Address type<select class="input" id="oe-kind"><option value="both">Security and backups</option><option value="security">Security</option><option value="backup">Backup</option></select></label><p id="oe-current">Security: ${esc(d.config.security||hiddenAddress('security'))}<br>Backup: ${esc(d.config.backup||hiddenAddress('backup'))}</p>${d.config.security||d.config.backup?'<button class="btn btn-surface" type="button" id="oe-hide">Hide email addresses</button>':d.config.has_security||d.config.has_backup?'<a class="btn btn-surface" href="/two-factor?return=account-email">Show email with 2FA</a>':''}<label>New address<input class="input" type="email" id="oe-address"></label><button class="btn btn-surface" id="oe-request">Send verification token</button><label>Verification token<input class="input" id="oe-token" autocomplete="off"></label><button class="btn btn-primary" id="oe-confirm">Confirm change</button><p id="oe-feedback" role="status"></p><hr><h3>Email connection test</h3><p id="et-status">Loading…</p><button class="btn btn-surface" id="et-send" disabled>Send one test email</button><label>Test token<input class="input" id="et-token" autocomplete="off"></label><button class="btn btn-primary" id="et-confirm" disabled>Confirm receipt</button><p id="et-feedback" role="status"></p><hr>${[['recovery','Recovery code used'],['backup_completed','Backup generated'],['backup_failed','Backup failed']].map(([k,l])=>`<label><input type="checkbox" data-oe="${k}" ${(d.config.events||[]).includes(k)?'checked':''}> ${l}</label>`).join('')}<button class="btn btn-primary" id="oe-save">Save preferences</button>`});b.querySelector('#oe-hide')?.addEventListener('click',openOwnerEmail);const send=async(action)=>{const feedback=b.querySelector('#oe-feedback');feedback.textContent='Working?';try{await api('/api/owner-email',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,kind:b.querySelector('#oe-kind').value,address:b.querySelector('#oe-address').value,token:b.querySelector('#oe-token').value,events:[...b.querySelectorAll('[data-oe]:checked')].map(x=>x.dataset.oe)})});if(action==='confirm'){b.querySelector('#oe-token').value='';const fresh=await api('/api/owner-email');const summary=b.querySelector('#oe-current');summary.replaceChildren('Security: '+(fresh.config.security||'Not configured'),document.createElement('br'),'Backup: '+(fresh.config.backup||'Not configured'));}feedback.textContent=action==='request'?'Verification token sent. Check your inbox.':'Saved.';}catch(e){feedback.textContent=e.message;}};for(const [id,action] of [['request','request'],['confirm','confirm'],['save','preferences']])b.querySelector('#oe-'+id).onclick=()=>send(action);const refreshTest=async()=>{const t=await api('/api/owner-email-test');const labels={available:'One test available',sending:'Sending',pending:'Awaiting receipt',verified:'Delivery verified',expired:'Expired — next release only',failed:'Delivery failed — next release only'};b.querySelector('#et-status').textContent=labels[t.status]||t.status;b.querySelector('#et-send').disabled=t.status!=='available';b.querySelector('#et-confirm').disabled=t.status!=='pending';if(t.status==='pending'){const deadline=Date.now()+Math.max(0,t.expires-t.server_time)*1000;const tick=()=>{if(!b.isConnected||b.querySelector('#et-confirm').disabled)return;const left=Math.max(0,Math.ceil((deadline-Date.now())/1000));b.querySelector('#et-status').textContent='Awaiting receipt · '+left+' seconds';if(left)setTimeout(tick,1000);else refreshTest().catch(e=>showToast(e.message));};tick();}};const testAction=async(action)=>{const feedback=b.querySelector('#et-feedback');feedback.textContent='Working?';b.querySelector('#et-send').disabled=true;b.querySelector('#et-confirm').disabled=true;try{await api('/api/owner-email-test',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,token:b.querySelector('#et-token').value})});feedback.textContent=action==='send'?'Test email sent.':'Delivery verified.';}catch(e){feedback.textContent=e.message;}finally{await refreshTest().catch(e=>showToast(e.message));}};b.querySelector('#et-send').onclick=()=>testAction('send');b.querySelector('#et-confirm').onclick=()=>testAction('confirm');await refreshTest();}catch(e){showToast(e.message);}}
async function openCheckoutSettings(){
            /* billing:start */
            try{
                const data=await api('/api/owner-checkout');
                const body=openModal({title:'Stripe payment links',bodyHTML:`<p>Verify <a href="/two-factor?return=dashboard&amp;tab=${encodeURIComponent(managementTab)}&amp;panel=checkout-settings">2FA</a> again before saving. Donation checkout uses a Stripe Payment Link. Plans use monthly Stripe subscriptions. Configure monthly price IDs and a billing portal in Railway before enabling checkout.</p><div class="card"><strong>Payment publication</strong><p>${data.published?'Payments are published.':'Earliest launch: June 1, 2027, Netherlands time.'}</p>${data.published?'':'<label class="toggle-row"><input type="checkbox" data-launch-ready> Business disclosures, tax, withdrawal and Stripe onboarding are complete.</label><button class="btn btn-primary" data-publish-payments>Publish payments once</button>'}</div><p>Payment alerts: ${data.webhook_configured?'Webhook signing configured':'Webhook signing secret required'} · ${data.pending} awaiting email</p>${data.donation_approved?'':'<p>One-time support checkout requires Stripe approval for Nexovia Hub’s specific setup.</p>'}<label>Checkout<select class="input" data-payment-kind>${['donation','basic','pro','creator','business','world'].map(k=>`<option value="${k}">${k}</option>`).join('')}</select></label><p data-checkout-state role="status"></p><label>Stripe Payment Link URL<input class="input" data-payment-url maxlength="220"></label><label>Stripe Payment Link ID<input class="input" data-payment-id maxlength="100" placeholder="plink_…"></label><label class="toggle-row"><input type="checkbox" data-billing-ready> I have checked Stripe approval, business disclosures, refunds, and cancellation for this checkout.</label><button class="btn btn-primary" data-payment-save>Save link with recent 2FA</button>`});
                const kind=body.querySelector('[data-payment-kind]'),url=body.querySelector('[data-payment-url]'),id=body.querySelector('[data-payment-id]');
                const ready=body.querySelector('[data-billing-ready]');
                const publish=body.querySelector('[data-publish-payments]');
                if(publish)publish.onclick=async()=>{try{await api('/api/owner-checkout',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'publish',legal_ready:body.querySelector('[data-launch-ready]').checked})});await openCheckoutSettings();}catch(error){showToast(error.message);}};
                const state=body.querySelector('[data-checkout-state]');const save=body.querySelector('[data-payment-save]');
                kind.onchange=()=>{url.closest('label').hidden=kind.value!=='donation';id.closest('label').hidden=kind.value!=='donation';save.textContent=kind.value==='donation'?'Save donation link':data.enabled.includes(kind.value)?'Disable plan checkout':'Enable plan checkout';url.value=data.links[kind.value]?.url||'';id.value=data.links[kind.value]?.provider_id||'';ready.checked=false;state.textContent=kind.value!=='donation'&&!data.monthly_configured.includes(kind.value)?'Monthly Stripe configuration is missing':data.published&&(kind.value==='donation'?data.links[kind.value]?.active:data.enabled.includes(kind.value))?'Checkout configured for visitors':'Customer checkout unavailable';};kind.onchange();
                body.querySelector('[data-payment-save]').onclick=async()=>{
                    try{
                        const selected=kind.value;
                        if(selected!=='donation'){const enabled=!data.enabled.includes(selected);await api('/api/owner-checkout',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'plan-ready',kind:selected,enabled,legal_ready:ready.checked})});data.enabled=enabled?[...data.enabled,selected]:data.enabled.filter(key=>key!==selected);kind.onchange();showToast('Plan checkout updated');return;}
                        await api('/api/owner-checkout',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({kind:selected,url:url.value.trim(),provider_id:id.value.trim(),legal_ready:ready.checked})});
                        data.links[selected]={url:url.value.trim(),provider_id:id.value.trim(),active:!!url.value.trim()&&!url.value.trim().split('/').pop().startsWith('test_')};kind.onchange();showToast('Payment link saved');
                    }catch(error){showToast(error.message);}
                };
            }catch(error){showToast(error.message);}
            /* billing:end */
        }
        async function openProviderSecurity(filter=''){
            try{
                const {hacked,providers}=await api('/api/provider-status');
                const body=openModal({title:'External provider security',bodyHTML:`
                    <p>Mark a provider hacked after confirming a compromise. This pauses its connections across Nexovia Hub. Verify <a href="/two-factor?return=dashboard&amp;tab=${encodeURIComponent(managementTab)}&amp;panel=provider-security">2FA</a> before changing a hold.</p>
                    <label>Find a provider<input class="input" type="search" data-provider-search placeholder="Search by name or status" value="${esc(filter)}"></label>
                    <div class="management-provider-list" tabindex="0" role="region" aria-label="External providers">
                        ${providers.map(({id,label})=>`<div class="management-provider-row" data-provider-row>
                            <span><strong>${esc(label)}</strong><small>${hacked.includes(id)?'Hacked · connections paused':'No incident hold'}</small></span>
                            <button type="button" class="btn ${hacked.includes(id)?'btn-surface':'btn-danger'}" data-provider="${esc(id)}">${hacked.includes(id)?'Restore connection':'Mark hacked'}</button>
                        </div>`).join('')}
                    </div><p data-provider-empty hidden>No matching providers.</p>`});
                const search=body.querySelector('[data-provider-search]');
                const applyFilter=()=>{
                    const terms=search.value.trim().toLowerCase().split(/\s+/);
                    const rows=[...body.querySelectorAll('[data-provider-row]')];
                    for(const row of rows){
                        const text=row.querySelector('span').textContent.toLowerCase();
                        row.hidden=!matchesModerationSearch(terms.join(' '),text);
                    }
                    body.querySelector('[data-provider-empty]').hidden=rows.some(row=>!row.hidden);
                };
                search.oninput=applyFilter;
                applyFilter();
                body.querySelectorAll('[data-provider]').forEach(button=>button.onclick=async()=>{
                    const provider=button.dataset.provider;
                    const label=button.closest('[data-provider-row]').querySelector('strong').textContent;
                    if(!confirm((hacked.includes(provider)?'Restore connections for ':'Pause all Nexovia connections for ')+label+'?'))return;
                    button.disabled=true;
                    try{
                        await api('/api/owner-provider-status',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({provider,hacked:!hacked.includes(provider)})});
                        if(body.isConnected)await openProviderSecurity(search.value);
                    }catch(error){showToast(error.message);}
                    finally{button.disabled=false;}
                });
            }catch(error){showToast(error.message);}
        }
        // A report may move to the dashboard's back stack. Pause polling while detached.
        class HostingEstimate extends HTMLElement {
            connectedCallback(){
                this.refresh();
            }
            disconnectedCallback(){
                clearTimeout(this.timer);
                this.controller?.abort();
            }
            async refresh(){
                clearTimeout(this.timer);
                if(!this.isConnected)return;
                if(document.hidden||!this.getClientRects().length){
                    this.timer=setTimeout(()=>this.refresh(),5000);
                    return;
                }
                const controller=this.controller=new AbortController();
                const timeout=setTimeout(()=>controller.abort(),12000);
                const status=this.querySelector('[data-live-status]');
                const content=this.querySelector('[data-live-summary]');
                try{
                    const item=await api('/api/owner-costs?live=1',{signal:controller.signal});
                    if(!this.isConnected||this.controller!==controller)return;
                    this.latest=null;
                    if(this.dataset.period&&this.dataset.period!==item.period){
                        content.replaceChildren();
                        status.textContent='Select the current month for live usage.';
                        return;
                    }
                    this.latest=item;
                    const usd=(v,digits=2)=>'$'+Number(v).toFixed(digits);
                    const row=(label,value)=>`<div style="display:flex;flex-wrap:wrap;justify-content:space-between;gap:4px 12px"><span>${label}</span><strong>${value}</strong></div>`;
                    const ref=item.reference;
                    const rows=[];
                    if(item.load){
                        const percent=v=>v==null?'&mdash;':v>0&&v<0.01?'&lt;0.01%':v.toLocaleString(undefined,{maximumFractionDigits:2})+'%';
                        rows.push(row('Web load &middot; last 30s','CPU '+percent(item.load.cpu)+' &middot; RAM '+percent(item.load.ram)),
                            '<small>Average of available samples against each replica limit. A dash means no reading.</small>');
                    }
                    if(ref){
                        rows.push(row('Current Railway bill',usd(ref.current_bill)),
                            row('Railway bill forecast',usd(ref.projected_bill)),
                            row('Metered usage',usd(ref.usage)),
                            row('Railway usage forecast',usd(ref.projected_usage)),
                            ...(ref.plan==='hobby' ? [
                                row('Hobby forecast before credits',usd(ref.hobby_estimate)),
                                ...(ref.credits_applied==null?[]:[row('Credits applied to bill',usd(ref.credits_applied))]),
                                ...(ref.credit_balance==null?[]:[row('Remaining credit balance',usd(ref.credit_balance))]),
                                '<small>Hobby includes the first $5 of monthly usage. The bill above already reflects applied credits. Taxes may apply.</small>'
                            ] : []),
                            `<p>Workspace snapshot · ${esc(ref.captured.slice(0,16).replace('T',' '))} UTC. Billing cycle ${esc(ref.start.slice(0,10))} to ${esc(ref.end.slice(0,10))}. Check Railway for newer figures.</p>`);
                    }
                    if(ref?.storage){
                        const s=ref.storage;
                        const size=n=>n>=1e9?(n/1e9).toFixed(3)+' GB':(n/1e6).toFixed(2)+' MB';
                        rows.push('<h4>Storage at this snapshot</h4>',
                            row('Media bucket',size(s.media)),row('Database recovery bucket',size(s.recovery)),
                            row('Combined bucket space left',size(s.bucket_free)+' / '+size(s.bucket_limit)),
                            row('Database disk left',size(Math.max(0,s.db_size-s.db_used))+' / '+size(s.db_size)),
                            row('Website disk left',size(Math.max(0,s.web_size-s.web_used))+' / '+size(s.web_size)),
                            '<small>Disks are separate. Bucket space is shared and billed by usage. This is capacity, not free credit or a user allowance.</small>');
                    }
                    if(item.ready){
                        rows.push(row('Web compute · last '+item.seconds+'s',usd(item.recent,6)),
                            row('Sampled web compute · '+esc(item.period),usd(item.sampled,6)),
                            `<small>Recent average · ${item.cpu} vCPU · ${item.ram} GiB RAM</small>`,
                            `<p>Local estimates cover ${item.coverage}% of this month so far. Only sampled CPU and memory count. Missing time is left out. These amounts are not extra charges.</p>`);
                    }
                    content.innerHTML=rows.join('');
                    status.textContent=item.ready?'Local samples updated '+new Date(item.at*1000).toLocaleTimeString()+' · every 30s':'Waiting for fresh usage samples…';
                }catch(error){
                    if(this.controller!==controller)return;
                    this.latest=null;
                    content.replaceChildren();
                    status.textContent='Estimate unavailable. Retrying shortly.';
                }finally{
                    clearTimeout(timeout);
                    if(this.isConnected&&this.controller===controller)this.timer=setTimeout(()=>this.refresh(),30000);
                }
            }
        }
        customElements.define('hosting-estimate',HostingEstimate);
async function openOwnerCosts(selectedMonth){
            try{
                const data=await api('/api/owner-costs'+(selectedMonth?'?period='+encodeURIComponent(selectedMonth):''));
                const money=cents=>new Intl.NumberFormat(undefined,{style:'currency',currency:'USD'}).format(cents/100);
                const current=data.items?.find(row=>row.period===data.month);
                const euro=cents=>new Intl.NumberFormat(undefined,{style:'currency',currency:'EUR'}).format(cents/100);
                const railway=data.railway;
                const actual=value=>{
                    if(value==null)return 'Unavailable';
                    const usd=Number(value);
                    const rate=Number(railway?.fx?.usd_per_eur);
                    return money(usd*100)+(rate>0?' · '+euro(usd/rate*100):'');
                };
                const costRows=railway?.services?.map(service=>`<tr><th scope="row">${esc(service.name)}</th>
                    <td>${actual(service.cpuDollars)}</td><td>${actual(service.memoryDollars)}</td><td>${actual(service.egressDollars)}</td>
                    <td>${actual(service.volumeDollars)}</td><td>${actual(service.backupDollars)}</td><td>${actual(service.totalDollars)}</td></tr>`).join('')||'';
                const railwayReport=railway?`<p>Billing period ${esc(railway.start.slice(0,10))} to ${esc(railway.end.slice(0,10))}.
                    Service snapshot ${esc(railway.captured.slice(0,16).replace('T',' '))} UTC.</p>
                    <p><strong>${actual(railway.usage)}</strong> in measured project service usage.
                    ${railway.current_bill==null?'':`Workspace bill ${actual(railway.current_bill)} as of ${esc((railway.bill_captured||railway.captured).slice(0,10))}. Projected workspace bill ${actual(railway.projected_bill)}.`} ${railway.hard_limit==null?'':`Railway usage hard limit ${actual(railway.hard_limit)} as of that snapshot.`}</p>
                    ${railway.fx?`<small>EUR equivalents use the ECB reference rate dated ${esc(railway.fx.day)}.</small>`:''}
                    <div class="table-wrap" role="region" aria-label="Railway service costs" tabindex="0" style="overflow:auto">
                    <table><thead><tr><th>Service</th><th>CPU</th><th>RAM</th><th>Transfer</th><th>Volumes</th><th>Backups</th><th>Usage total</th></tr></thead><tbody>${costRows}</tbody></table></div>
                    <p>Service figures use Railway’s metered usage at its published rates.</p>`:'<p>No Railway usage snapshot has been imported.</p>';
                const livePanel=`<hosting-estimate class="card" style="display:block;margin-block:12px" data-period="${esc(data.report?.period||'')}">
                    <h3>Hosting usage · USD</h3>
                    <small data-live-status>Reading recent activity…</small>
                    <div data-live-summary></div>
                    <small>Live samples never change recorded bills or balances.</small>
                </hosting-estimate>`;
                if(data.read_only){openModal({title:'Hosting costs',bodyHTML:livePanel+railwayReport});return;}
                const report=data.report;
                const allocation=data.allocation;
                const gb=n=>(n/1e9).toLocaleString(undefined,{maximumFractionDigits:4})+' GB';
                const allocationPanel=allocation?`<section class="card"><h3>Media allocations</h3>
                    <p><strong>${gb(allocation.paused?0:allocation.headroom)}</strong> available to assign under site rules.</p>
                    <p>${gb(allocation.reserved)} reserved of ${gb(allocation.limit)} allowed. ${allocation.paused?'New uploads are paused.':''}</p>
                    <small>Current when opened. Reservations can include unused space. Check the bucket snapshot separately.</small></section>`:'';
                const reportRows=[
                    ['Recorded payments',report.gross],['Estimated processing fees (3.5%)',-report.fees],
                    ['Confirmed refunds',-report.refunds],['Manual income adjustments',report.revenue_adjustment],
                    ['Net recorded revenue',report.net_revenue],['Railway billing',report.railway],
                    ['Manual expenses',report.cost_adjustment],['Total recorded expenses',report.costs],
                    ['Recorded balance',report.balance],['Planned malware scanning',report.planned_scanning],
                    ['Balance including planned scanning',report.forecast_balance]
                ];
                const reportTable=reportRows.map(([label,value])=>
                    `<tr><th scope="row">${label}</th><td>${value==null?'Railway bill or exchange rate needed':euro(value)}</td></tr>`).join('');
                const body=openModal({title:'Hosting costs',bodyHTML:`<h3>Monthly cost report</h3>
                    <label>Report month<input class="input" type="month" data-report-month value="${esc(report.period)}"></label>
                    ${livePanel}
                    ${report.period===data.month?allocationPanel:''}
                    <table><tbody>${reportTable}</tbody></table>
                    <button class="btn btn-surface" type="button" data-export-spending>Download monthly report</button>
                    <p>Processing fees are an estimate. Use a manual adjustment for extra refund fees or differences on your statement. Undated legacy refunds total ${euro(report.undated_refunds)} and stay outside the monthly calculations.</p>
                    <form data-spend>
                    <label>Adjustment type<select class="input" name="category"><option value="cost">Expense</option><option value="revenue">Income</option><option value="malware">Planned malware scanning</option></select></label>
                    <label>Amount (EUR)<input class="input" type="number" step="0.01" min="-100000" max="100000" required name="amount"></label>
                    <p>Enter a positive amount to add to the total or a negative amount to subtract. Planned scanning appears in the forecast until you record an actual expense.</p>
                    <button class="btn btn-primary" type="submit">Add adjustment</button></form>
                    <h3>Railway billing</h3>${railwayReport}
                    <details><summary>Refresh service snapshot</summary>
                    <p>Paste the JSON from <code>railway usage projects --project &lt;project&gt; --json</code>.</p>
                    <label>Railway usage JSON<textarea class="input" data-railway-usage maxlength="256000"></textarea></label>
                    <button class="btn btn-surface" type="button" data-import-railway>Import usage</button></details>
                    <h3>Manual monthly outlook</h3><p><strong>${euro(data.net_plan_mrr)}</strong> in active plans after estimated 3.5% processing · ${data.active_subscribers} paying accounts</p><p><strong>${data.estimate===null?'No estimate entered':euro(data.estimate)}</strong> estimated monthly hosting · <strong>${data.estimate===null?'No comparison yet':euro(Math.abs(data.net_plan_mrr-data.estimate))+' '+(data.net_plan_mrr>=data.estimate?'above':'below')+' estimated costs'}</strong></p><p>Active plan revenue is an estimate based on listed prices.</p><label>Estimated monthly hosting cost (EUR)<input class="input" type="number" step="0.01" min="0" max="100000" data-hosting-estimate value="${data.estimate===null?'':(data.estimate/100).toFixed(2)}"></label><button class="btn btn-surface" data-estimate-save>Save estimate</button><h3>Railway usage snapshots</h3><p>Record older billing totals here if needed.</p><p><strong>${current?money(current.cents):'No entry'} this month</strong> · ${money(data.total)} recorded total</p><p><a href="https://railway.com/dashboard" target="_blank" rel="noopener">Open Railway dashboard</a></p><label>Billing month<input class="input" type="month" data-cost-period value="${esc(data.month)}"></label><label>Usage to date (USD)<input class="input" type="number" step="0.01" min="0" max="100000" data-cost-value value="${current?(current.cents/100).toFixed(2):''}"></label><button class="btn btn-primary" data-cost-save>Record monthly amount</button><div class="hosting-cost-list">${data.items.map(row=>`<p><time>${esc(row.period)}</time> <strong>${money(row.cents)}</strong></p>`).join('')}</div>`});
                body.querySelector('[data-report-month]').onchange=event=>{
                    if(event.target.value)openOwnerCosts(event.target.value);
                };
                body.querySelector('[data-export-spending]').onclick=()=>{
                    const lines=['Month,Item,Amount (EUR),Local estimate (USD),Railway snapshot (USD)',...reportRows.map(([label,value])=>
                        `${report.period},${label},${value==null?'':(value/100).toFixed(2)},,`)];
                    const live=body.querySelector('hosting-estimate')?.latest;
                    if(live?.period===report.period){
                        if(live.ready)lines.push(`${report.period},Sampled web compute through ${new Date(live.at*1000).toISOString()},,${live.sampled},`);
                        const ref=live.reference;
                        if(ref)for(const [key,label] of [['usage','Metered usage'],['projected_usage','Usage forecast'],['current_bill','Current bill'],['projected_bill','Bill forecast']]){
                            lines.push(`${ref.start.slice(0,10)} to ${ref.end.slice(0,10)},Railway ${label} as of ${ref.captured},,,${ref[key]}`);
                        }
                    }
                    const url=URL.createObjectURL(new Blob([lines.join('\r\n')],{type:'text/csv;charset=utf-8'}));
                    const download=document.createElement('a');
                    download.href=url;
                    download.download=`nexovia-monthly-report-${report.period}.csv`;
                    download.click();
                    setTimeout(()=>URL.revokeObjectURL(url),1000);
                };
                body.querySelector('[data-spend]').onsubmit=async event=>{
                    event.preventDefault();
                    const form=event.currentTarget,fields=new FormData(form),button=form.querySelector('button');
                    button.disabled=true;
                    try{
                        await api('/api/owner-costs',{method:'POST',headers:{'Content-Type':'application/json'},
                            body:JSON.stringify({action:'spend-adjustment',period:report.period,category:fields.get('category'),cents:Math.round(Number(fields.get('amount'))*100)})});
                        await openOwnerCosts(report.period);
                    }catch(error){showToast(error.message);button.disabled=false;}
                };
                body.querySelector('[data-import-railway]').onclick=async event=>{
                    const button=event.currentTarget;
                    const usage=body.querySelector('[data-railway-usage]').value.trim();
                    if(!usage)return;
                    button.disabled=true;
                    try{
                        await api('/api/owner-costs',{method:'POST',headers:{'Content-Type':'application/json'},
                            body:JSON.stringify({action:'import-railway',usage})});
                        await openOwnerCosts();
                    }catch(error){showToast(error.message);button.disabled=false;}
                };
                const estimate=body.querySelector('[data-hosting-estimate]');
                const estimateButton=body.querySelector('[data-estimate-save]');
                estimateButton.onclick=async()=>{
                    if(!estimate.value||!estimate.reportValidity())return;
                    estimateButton.disabled=true;
                    try{await api('/api/owner-costs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'estimate',cents:Math.round(Number(estimate.value)*100)})});await openOwnerCosts();}
                    catch(error){showToast(error.message);estimateButton.disabled=false;}
                };
                const amount=body.querySelector('[data-cost-value]');
                const period=body.querySelector('[data-cost-period]');
                const save=body.querySelector('[data-cost-save]');
                period.onchange=()=>{const row=data.items.find(item=>item.period===period.value);amount.value=row?(row.cents/100).toFixed(2):'';};
                save.onclick=async()=>{
                    if(!period.value||!amount.value||!amount.reportValidity())return;
                    save.disabled=true;
                    try{await api('/api/owner-costs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({period:period.value,cents:Math.round(Number(amount.value)*100)})});await openOwnerCosts();}
                    catch(error){showToast(error.message);save.disabled=false;}
                };
            }catch(error){showToast(error.message);}
        }
document.getElementById('hub-moderation-open').onclick=()=>openManagementDashboard('Overview',owner?'':'moderation-queues',true);
        function matchesModerationSearch(query,text){
            return Number.isFinite(window.PortfolioUI.searchRank(query,text));
        }

async function openManagementDashboard(tab='Overview',returnPanel='',home=false,previewRole=''){try{
            const d=await api('/api/management-dashboard'+(previewRole?'?preview='+encodeURIComponent(previewRole):''));
            const preview=d.preview===true;
            const previewLabel=d.preview_role==='manager'?'Website manager':'Moderator';
            const tabs=['Overview','Accounts',...(d.owner?['Activity','Storage','Server','Settings']:[])];
            const audienceKeys=['active_people','creators','verified_creators','verified_professions','browsing_accounts'];
            const stats=(entries)=>`<div class="management-stats">${entries.map(([key,value])=>
                `<div class="management-stat"><small>${esc(managementLabels[key]||key)}</small><strong${key==='active_people'?' data-active-people':''}>${value}</strong></div>`
            ).join('')}</div>`;
            const counts=Object.entries(d.counts);
            const audience=audienceKeys.filter(key=>Object.hasOwn(d.counts,key)).map(key=>[key,d.counts[key]]);

            const managementIcons={
                finance:'stats','checkout-settings':'card-pay','provider-security':'shield','server-monitor-button':'server-pulse',
                sponsors:'banknote','online-sync':'maintenance','account-moderation':'shield','creator-verification':'shield',
                'platform-inbox':'shield','moderation-portfolios':'file','access-manage':'key','reader-manage':'users',
                'planned-deletions':'clock','paid-storage':'storage','owner-activity':'clock','authentication-activity':'shield',
                'audit-log':'file','owner-email':'bell','testing-centre':'bug','owner-maintenance':'server',
                'account-quotas':'storage','online-backup':'download'
            };
            const tabIcons={Overview:'grid',Activity:'clock',Accounts:'users',Storage:'storage',Server:'server',Settings:'gear'};
            const managementLabel=(label,icon)=>'<span class="management-action-label">'+actionIcon(icon)
                +'<span class="management-action-text">'+esc(label)+'</span></span>';
            const groups={
                Overview:d.school_only?[['school-approval','School applications','school'],['owner-costs','Hosting costs','stats']]:d.owner?[['creator-applications','Creator account applications','person'],['illegal-content-reports','Illegal content reports','shield'],['school-approval','School applications','school'],...(privatePreview?[]:[['finance','Finance']]),['sponsors','Sponsors']]:d.hosting_usage?[['owner-costs','Hosting costs','stats']]:[],
                Accounts:d.school_only?[['access-manage','Access keys & invitations']]:[['feature-requests','Feature requests','chat'],['public-website-reviews','Public website reviews','star'],['website-reviews','Private website feedback','chat'],['bug-reports','Bug reports','bug'],
                    ['message-reports','Reported messages','chat'],['showcase-reviews','Showcase requests','star'],
                    ['customer-review-reports','Customer review reports','star'],['ftc-awards','FIRST award reviews','file'],
                    ...(d.owner?[['support-queue','Open support requests','chat'],['ban-appeals','Account appeals','shield']]:[]),
                    ['account-moderation','Account moderation'],['profile-safeguards','Profile safeguards','shield'],['offer-reviews','Offer publication reviews','coin'],['moderation-account-history','Search report history','search'],['external-sales','External sales proof','case'],['creator-requests','Creator verification requests','shield'],...(d.school_approval&&!d.owner?[['school-approval','School applications','school']]:[]),['platform-inbox','Moderation cases & reports'],
                    ['moderation-portfolios','Review portfolios'],['team-limit-requests','Team limit requests','users'],['creator-verification','Creator verification'],['professional-reviews','Professional verification','shield'],['payment-reviews','Payment link reviews','shield'],
                    ...(!d.owner&&d.security_review?[['access-manage','Access keys & invitations']]:[]),...(d.owner?[['age-safety-review','Age and parental controls','shield'],['access-manage','Access keys & invitations'],...(privatePreview?[]:[['reader-manage','Browsing accounts','users']]),
                                 ['planned-deletions','Planned deletions']]:[])],
                Activity:[['owner-activity','Owner activity log'],['authentication-activity','Authentication activity'],['audit-log','Security and account audit log']],
                Storage:[['storage-capacity','Storage allocation','storage'],['owner-costs','Hosting costs','stats'],['manage-schools','Manage schools','school'],['account-quotas','Account quota overrides'],
                         ...(privatePreview?[]:[['paid-storage','Paid storage assignments']]),['online-backup','Database backup']],
                Server:[['owner-maintenance','Server management'],['server-monitor-button','Server diagnostics'],['online-sync','Synchronization settings']],
                Settings:[...(privatePreview?[]:[['checkout-settings','Stripe payment links']]),['provider-security','External provider security'],['testing-centre','Testing centre'],['security-overview','Download security overview','shield'],['owner-email','Email & notifications']]
            };
            const queueGroups=[
                ['Support & feedback','chat',['support-queue','feature-requests','bug-reports','website-reviews','public-website-reviews']],
                ['Safety & reports','flag',['platform-inbox','illegal-content-reports','account-moderation','message-reports','customer-review-reports','ban-appeals','authentication-activity']],
                ['Applications & verification','shield',['creator-applications','school-approval','creator-requests','professional-reviews','team-limit-requests','ftc-awards']],
                ['Publishing & sales','file',['publication-language','showcase-reviews','offer-reviews','payment-reviews','external-sales','product-photos']]
            ];
            const queueActions=Object.fromEntries(Object.values(groups).flat().map(action=>[action[0],action]));
            if(!d.school_only){
                queueActions['publication-language']=['publication-language','Publication language reviews','shield'];
                queueActions['product-photos']=['product-photos','Product photo moderation','image'];
            }
            if(d.owner)groups.Accounts.push(['chat-word-filter','Chat word filter','shield']);
            const queueIds=new Set(queueGroups.flatMap(([, ,ids])=>ids));
            for(const section of tabs)groups[section]=groups[section].filter(([id])=>!queueIds.has(id)&&id!=='moderation-account-history'&&id!=='security-overview');
            const hasQueues=queueGroups.some(([, ,ids])=>ids.some(id=>queueActions[id]));
            if(hasQueues)groups.Overview.unshift(['moderation-queues','Requests & reports','inbox']);
            if(d.security_review)groups[d.owner?'Settings':'Overview'].push(['security-review','Security checks','shield']);
            const actionLabel=([id,label,icon])=>managementLabel(label,icon||managementIcons[id]||'file');
            const actionMarkup=action=>{
                const [id]=action;
                return '<button type="button" class="btn btn-surface management-action" data-dashboard-action="'+id+'">'+actionLabel(action)
                    +'<span class="management-action-arrow" aria-hidden="true">›</span></button><div class="management-inline" data-inline="'+id+'" hidden></div>';
            };
            inlinePanel=null;inlineStack=[];inlineTitle='';managementTab=tab;const markup=`<div class="management-board"><div class="management-search"><label>Quick search moderation<input class="input" type="search" data-dashboard-search placeholder="Search reports, requests or dashboard tools" maxlength="80" autocomplete="off"></label><div class="management-queue-list" data-dashboard-search-results hidden></div></div><nav class="management-nav" aria-label="Management sections">${tabs.map(t=>`<button type="button" class="btn btn-surface" data-jump="${t}">${managementLabel(t,tabIcons[t]||'file')}${t==='Accounts'?`<span class="badge management-moderation-count" aria-label="Moderation: ${Number(d.counts.cases)} open cases">Moderation${d.counts.cases?' · '+Number(d.counts.cases):''}</span>`:''}</button>`).join('')}
                ${d.owner?'<button type="button" class="btn btn-surface" data-preview-role="moderator">'+managementLabel('Preview as moderator','eye')+'</button><button type="button" class="btn btn-surface" data-preview-role="manager">'+managementLabel('Preview as website manager','eye')+'</button>':''}${preview?'<button type="button" class="btn btn-surface" data-exit-moderator-preview>'+managementLabel('Back to owner dashboard','reset')+'</button>':''}${d.owner?' <button type="button" class="btn btn-surface" id="dashboard-verify-2fa">'+managementLabel('Verify owner 2FA','shield')+'</button><a class="btn btn-surface" href="/two-factor?passkey=1">'+managementLabel('Passkey','key')+'</a>':''}<button type="button" class="btn btn-surface" id="dashboard-refresh">${managementLabel('Refresh','reset')}</button></nav><div class="management-content">${preview?'<p class="badge">'+previewLabel+' preview (read only)</p>':''}${tabs.map(t=>`<section class="management-section" data-section="${t}"><h3>${t}</h3>${t==='Overview'?`${audience.length?stats(audience):''}${stats(counts.filter(([key])=>!audienceKeys.includes(key)))}`:''}${(groups[t]||[]).map(actionMarkup).join('')}</section>`).join('')}</div></div>`;
            const host=document.getElementById('home-moderation');
            const b=home?host:openModal({title:'Management workspace',wide:true,bodyHTML:markup});
            if(home){
                managementActive=true;
                host.hidden=false;
                host.innerHTML='<header class="home-moderation-head"><h2 id="home-moderation-title">Moderation dashboard</h2><button class="btn btn-surface" type="button" data-home-moderation-close>Close dashboard</button></header>'+markup;
                host.querySelector('[data-home-moderation-close]').onclick=()=>{
                    if(!confirmEditorClose())return;
                    inlinePanel=null;inlineStack=[];managementActive=false;host.hidden=true;host.replaceChildren();
                    document.getElementById('hub-moderation-open').focus();
                };
                host.scrollIntoView({block:'start'});
            }
            const selectSection=name=>{

                managementTab=tabs.includes(name)?name:'Overview';
                if(inlinePanel&&!inlinePanel.closest('[data-section="'+managementTab+'"]')){
                    inlinePanel.hidden=true;
                    inlinePanel.replaceChildren();
                    inlinePanel=null;
                    inlineStack=[];
                    inlineTitle='';
                }
                b.querySelectorAll('[data-section]').forEach(section=>{section.hidden=section.dataset.section!==managementTab;});
                b.querySelectorAll('[data-jump]').forEach(button=>{
                    if(button.dataset.jump===managementTab)button.setAttribute('aria-current','true');
                    else button.removeAttribute('aria-current');
                });
            };
            b.querySelectorAll('[data-jump]').forEach(button=>button.onclick=()=>selectSection(button.dataset.jump));
            const queueRoutes={"profile-safeguards": "/management/profile-safeguards", "offer-reviews": "/management/offer-reviews", "moderation-account-history": "/management/account-history", "external-sales": "/management/sales-counts", "creator-requests": "/management/creator-verification", "public-website-reviews": "/management/website-reviews", "showcase-reviews": "/showcase", "customer-review-reports": "/sales/review-queue", "ftc-awards": "/management/ftc-awards", "school-approval": "/schools/provision", "payment-reviews": "/management/payment-links", "professional-reviews": "/management/professions", "paid-storage": accountSettingsPath, "publication-language": "/management/publication-language", "product-photos": "/sales/photo-queue", "security-review": "/management/security", "security-overview": "/management/security-overview"};
            const runAction=(id,panel)=>{
                if(preview){
                    const label=queueActions[id]?.[1]||panel.previousElementSibling.querySelector('.management-action-text').textContent;
                    renderInlineModal({title:label,bodyHTML:'<p>Actions are disabled in this read-only preview.</p>'});
                    return;
                }
                if(queueRoutes[id]){
                    const route=id==='security-review'?queueRoutes[id]+'?tab='+encodeURIComponent(managementTab):queueRoutes[id];
                    return openManagementPage(route,queueActions[id]?.[1]||(id==='security-overview'?'Download security overview':'Security checks'),Object.values(queueRoutes));
                }
                if(id==='manage-schools')return openManagementPage('/schools/manage','Manage schools',['/schools/manage','/schools/provision']);
                if(id==='storage-capacity')openStorageCapacity();else if(id==='owner-activity')openOwnerActivity();else if(id==='testing-centre')openTestingCentre();else if(id==='owner-email')openOwnerEmail();else if(id==='owner-maintenance')openServerMaintenance();else if(id==='audit-log')openAuditLog();else if(id==='authentication-activity')openAuthenticationActivity();
                else if(id==='access-manage')manageAccessKeys();
                else if(id==='chat-word-filter')openChatWordFilter();
                else if(id==='account-moderation')openAccountReports();
                else if(id==='feature-requests')openSupport(true,null,false,'feature-requests');
                else if(id==='website-reviews')openSupport(true,null,false,'website-reviews');
                else if(id==='team-limit-requests')openModerationPortfolios(true,'',true);
                else if(id==='support-queue')openSupport(true,null,false,'support');
                else if(id==='bug-reports')openBugReports(true);
                else if(id==='message-reports')openMessageReports();
                else if(id==='ban-appeals')openLifecycle();
                else if(id==='creator-applications')openSupport(true,null,false,'creator');
                else if(id==='illegal-content-reports')openSupport(true,null,false,'illegal-content');
                else if(id==='age-safety-review')location.assign('/age-safety');
                else if(id==='reader-manage')openBrowsingPanel(panel);
                else if(id==='creator-verification')openVerification();
                else if(id==='finance')document.getElementById('finance-workspace')?.click();
                else if(id==='sponsors')location.href='/sponsors';
                else if(id==='owner-costs')openOwnerCosts();
                else if(id==='checkout-settings')openCheckoutSettings();
                else if(id==='provider-security')openProviderSecurity();
                else if(id==='online-sync')openSyncSettings();
                else document.getElementById(id)?.click();
            };
            const showQueues=()=>{
                const body=renderInlineModal({title:'Requests & reports',bodyHTML:
                    '<label>Find a request or report type<input class="input" type="search" data-queue-filter placeholder="Search request or report types"></label>'
                    +'<details class="card"><summary>Privacy request guidance</summary>'
                    +'<ul><li>Direct eligible individual creators to Download my data in Account &amp; security. Route requests for extra records, school or business data, or sign-in help to the privacy form.</li>'
                    +'<li>Keep identity checks in the authorised review. Never ask for a password, authenticator code, email download code or a copy of the ZIP.</li>'
                    +'<li>For a suspected harmful file, record the page link and approximate time. Escalate it for review. Do not download the file, request an attachment or promise that it was scanned.</li>'
                    +'<li>Escalate school closure requests. Verify the authorised representative through the registered school email and a call to an independently verified school number before proceeding.</li>'
                    +'<li>For missing or retained files, check publication, shared work, recovery and backup status before explaining what remains. Keep private records out of general case notes.</li></ul></details>'
                    +(d.security_review?'<button class="btn btn-surface" type="button" data-report-history>'+managementLabel('Search records by account or reference','search')+'</button>':'')
                    +'<div class="management-queue-list" tabindex="0" role="region" aria-label="Request and report types">'
                    +queueGroups.map(([group,icon,ids])=>{
                        const actions=ids.map(id=>queueActions[id]).filter(Boolean);
                        return actions.length?'<section data-queue-group><h4>'+managementLabel(group,icon)+'</h4>'+actions.map(action=>
                            '<button type="button" class="btn btn-surface management-action" data-dashboard-action="'+action[0]+'" data-queue-type>'+actionLabel(action)+'<span class="management-action-arrow" aria-hidden="true">›</span></button>'
                        ).join('')+'</section>':'';
                    }).join('')+'</div><p data-no-queues hidden>No matching request or report type.</p>'});
                const search=body.querySelector('[data-queue-filter]');
                search.oninput=()=>{
                    const term=search.value.trim();
                    body.querySelectorAll('[data-queue-group]').forEach(group=>{
                        group.querySelectorAll('[data-queue-type]').forEach(button=>{
                            button.hidden=!matchesModerationSearch(term,group.querySelector('h4').textContent+' '+button.querySelector('.management-action-text').textContent+' '+button.dataset.dashboardAction);
                        });
                        group.hidden=!group.querySelector('[data-queue-type]:not([hidden])');
                    });
                    body.querySelector('[data-no-queues]').hidden=!!body.querySelector('[data-queue-group]:not([hidden])');
                };
                body.querySelector('[data-report-history]')?.addEventListener('click',()=>runAction('moderation-account-history',inlinePanel));
                body.querySelectorAll('[data-queue-type]').forEach(button=>button.onclick=()=>runAction(button.dataset.dashboardAction,inlinePanel));
                renderModerationBadges(preview?d.moderation:notificationData.moderation||d.moderation,b);
                search.focus({preventScroll:true});
            };
            b.querySelectorAll('[data-inline]').forEach(panel=>{
                const id=panel.dataset.inline;
                panel.previousElementSibling.onclick=()=>{
                    if(inlinePanel===panel&&!panel.hidden){if(confirmEditorClose())closeInlinePanel();return;}
                    if(inlinePanel){
                        if(!confirmEditorClose())return;
                        inlinePanel.hidden=true;
                        inlinePanel.replaceChildren();
                    }
                    inlinePanel=panel;inlineStack=[];inlineTitle='';panel.hidden=false;panel.textContent='Loading…';
                    if(id==='moderation-queues')showQueues();else return runAction(id,panel);
                };
            });
            const rootButton=b.querySelector('[data-dashboard-action="moderation-queues"]');
            if(rootButton)rootButton.dataset.queueIds=[...queueIds].join(' ');
            const search=b.querySelector('[data-dashboard-search]');
            const results=b.querySelector('[data-dashboard-search-results]');
            const searchActions=tabs.flatMap(section=>[
                {action:[section,section,tabIcons[section]],section},
                ...groups[section].map(action=>({action,section,tool:true}))
            ]);
            for(const [section,,ids] of queueGroups){
                for(const id of ids){
                    if(queueActions[id])searchActions.push({action:queueActions[id],section,queue:true});
                }
            }
            if(d.security_review)searchActions.push({action:['moderation-account-history','Search report history','search'],section:'Requests & reports',queue:true});
            const renderSearch=()=>{
                const query=search.value.trim();
                results.hidden=!query;
                if(!query){results.replaceChildren();return;}
                const choices=searchActions.filter(({action,section})=>matchesModerationSearch(query,[action[0],action[1],section].join(' '))).slice(0,12);
                results.innerHTML=choices.map(({action,section},index)=>
                    '<button type="button" class="btn btn-surface management-action" data-dashboard-result="'+index+'">'+actionLabel(action)
                    +'<small>'+esc(section)+'</small></button>').join('')||'<p role="status">No matching dashboard tools.</p>';
                results.querySelectorAll('[data-dashboard-result]').forEach(button=>button.onclick=()=>{
                    if(!confirmEditorClose())return;
                    const match=choices[Number(button.dataset.dashboardResult)];
                    search.value='';renderSearch();
                    if(match.queue){
                        selectSection('Overview');
                        if(inlinePanel?.dataset.inline==='moderation-queues'){
                            inlineTitle='';inlineStack=[];showQueues();
                        }else rootButton?.click();
                        if(match.action[0]==='moderation-account-history')inlinePanel?.querySelector('[data-report-history]')?.click();
                        else inlinePanel?.querySelector('[data-queue-type][data-dashboard-action="'+match.action[0]+'"]')?.click();
                    }else{
                        selectSection(match.section);
                        if(match.tool){
                            const action=b.querySelector('[data-dashboard-action="'+match.action[0]+'"]');
                            if(action?.nextElementSibling!==inlinePanel)action?.click();
                        }
                    }
                });
            };
            search.oninput=renderSearch;
            search.onkeydown=event=>{
                if(event.key==='Enter'||event.key==='ArrowDown'){
                    event.preventDefault();
                    const first=results.querySelector('button');
                    if(event.key==='Enter')first?.click();else first?.focus();
                }else if(event.key==='Escape'&&search.value){
                    event.preventDefault();event.stopPropagation();search.value='';renderSearch();
                }
            };
            selectSection(tab);
            b.querySelector('.management-board').classList.toggle('management-preview',preview);
            renderModerationBadges(d.moderation,b);
            b.querySelectorAll('[data-preview-role]').forEach(button=>button.onclick=()=>
                openManagementDashboard('Overview','moderation-queues',home,button.dataset.previewRole));
            b.querySelector('[data-exit-moderator-preview]')?.addEventListener('click',()=>openManagementDashboard('Overview','',home));
            b.querySelector('#dashboard-refresh').onclick=()=>openManagementDashboard(managementTab,'',home,previewRole);
            const verify=b.querySelector('#dashboard-verify-2fa');
            if(verify)verify.onclick=()=>confirmOwnerVerification(managementTab);
            if(returnPanel==='moderation-queues')rootButton?.click();
            if(returnPanel==='manage-schools'&&d.owner)b.querySelector('[data-dashboard-action="manage-schools"]')?.click();
            if(returnPanel==='school-approval'){
                b.querySelector('[data-dashboard-action="moderation-queues"]')?.click();
                b.querySelector('[data-queue-type][data-dashboard-action="school-approval"]')?.click();
            }
            if(returnPanel==='security-review'||returnPanel==='security-overview'){
                await b.querySelector('[data-dashboard-action="security-review"]')?.onclick();
                if(returnPanel==='security-overview'&&inlinePanel)await runAction('security-overview');
            }
            const panels={'account-keys':manageAccessKeys,'owner-email':openOwnerEmail,'provider-security':openProviderSecurity,'checkout-settings':openCheckoutSettings,'chat-word-filter':()=>b.querySelector('[data-dashboard-action="chat-word-filter"]')?.click(),'storage-capacity':()=>b.querySelector('[data-dashboard-action="storage-capacity"]')?.click()};
            if(Object.hasOwn(panels,returnPanel)&&(d.owner||returnPanel==='account-keys'&&d.security_review))await panels[returnPanel]();
        }catch(e){showToast(e.message);}}
        function addQueueRecordFilter(body){
            const rows=[...body.querySelectorAll('article,.card,tbody tr')].filter(row=>
                !row.parentElement.closest('article,.card')&&!row.matches('form,section'));
            if(!rows.length)return;
            const search=document.createElement('label');
            search.textContent='Search items on this page';
            const input=document.createElement('input');
            input.type='search';input.className='input';input.placeholder='ID, account or text';
            search.append(input);
            const empty=document.createElement('p');empty.hidden=true;empty.textContent='No matching items on this page.';
            body.prepend(search,empty);
            const entries=rows.filter(row=>!row.hidden).map(row=>[row,(row.textContent+' '+[...row.querySelectorAll('input[type="hidden"]')].filter(field=>
                /^(id|kid|pid|account|report|item|application)$/.test(field.name)).map(field=>field.value).join(' ')).toLowerCase()]);
            input.oninput=()=>{
                const query=input.value.trim().toLowerCase();
                entries.forEach(([row,searchText])=>row.classList.toggle('management-filtered',!matchesModerationSearch(query,searchText)));
                empty.hidden=entries.some(([row])=>!row.classList.contains('management-filtered'));
            };
        }
        let managementPageRequest=0;
        async function openManagementPage(path,title,paths,options){
            const panel=inlinePanel;
            if(!panel)return;
            const generation=++managementPageRequest;
            const current=()=>panel?.isConnected&&inlinePanel===panel&&generation===managementPageRequest;
            const allowed=url=>url.origin===location.origin&&(paths.includes(url.pathname)||
                /^\/management\/professions\/account\/[\w-]+$/.test(url.pathname));
            try {
                const url=new URL(path,location.origin);
                if(!allowed(url))return;
                const response=await fetch(url,{...options,headers:{'X-Dashboard-Panel':'1'},cache:'no-store'});
                if(!current())return;
                const page=new URL(response.url);
                if(!response.ok&&page.pathname==='/schools/manage'){
                    const errorPage=new DOMParser().parseFromString(await response.text(),'text/html');
                    throw Error(errorPage.querySelector('main [role=alert]')?.textContent||'Could not update school storage.');
                }
                if(!response.ok&&response.status!==403)throw Error('Could not load this view ('+response.status+').');
                if(!allowed(page))throw Error('Reopen the dashboard or verify your sign-in again.');
                if(response.ok&&response.headers.get('Content-Disposition')?.includes('attachment')){
                    if(url.pathname!=='/management/security-overview')throw Error('Unexpected attachment.');
                    const href=URL.createObjectURL(await response.blob());
                    if(current()){
                        const link=document.createElement('a');
                        link.href=href;link.download='nexovia-hub-security-overview.md';link.click();
                        openManagementPage(url,title,paths);
                    }
                    setTimeout(()=>URL.revokeObjectURL(href),30000);
                    return;
                }
                const doc=new DOMParser().parseFromString(await response.text(),'text/html');
                if(!current())return;
                const main=doc.querySelector('main');
                if(!main||(!response.ok&&!main.querySelector('.account-panel')))throw Error('This view requires staff access or recent two-factor verification.');
                const pageTitle=main.querySelector('h1')?.textContent.trim()||title;
                main.querySelectorAll('script,.feature-breadcrumb,.school-nav,h1').forEach(node=>node.remove());
                const body=renderInlineModal({title:pageTitle,bodyHTML:''});
                body.classList.add('management-page');
                body.replaceChildren(...main.childNodes);
                for(const link of body.querySelectorAll('a[href]')){
                    const raw=link.getAttribute('href');
                    const next=new URL(raw,page);
                    if(raw.startsWith('#'))continue;
                    if(!['http:','https:','mailto:'].includes(next.protocol)){link.removeAttribute('href');continue;}
                    if(next.origin===location.origin&&next.pathname==='/'&&(next.searchParams.has('management')||next.searchParams.has('review_moderation'))){
                        link.closest('p')?.remove();
                        if(link.isConnected)link.remove();
                        continue;
                    }
                    if(next.origin===location.origin&&next.pathname==='/two-factor'){
                        if(['/management/security','/management/security-overview','/schools/manage','/schools/provision'].includes(page.pathname))next.searchParams.set('dashboard','1');
                    }else if(allowed(next)){
                        next.searchParams.delete('from');
                        link.onclick=event=>{event.preventDefault();openManagementPage(next,pageTitle,paths);};
                    }else if(next.pathname!=='/two-factor'||next.origin!==location.origin){
                        link.target='_blank';link.rel='noopener noreferrer';
                    }
                    link.href=next.href;
                }
                for(const button of body.querySelectorAll('form button:not([class]),form input[type="submit"]:not([class])'))button.classList.add('btn','btn-surface');
                for(const form of body.querySelectorAll('form')){
                    form.onsubmit=async event=>{
                        event.preventDefault();
                        if(form.dataset.sending)return;
                        const button=event.submitter;
                        const target=new URL(button?.getAttribute('formaction')||form.getAttribute('action')||page.href,page);
                        if(!allowed(target))return;
                        const data=new FormData(form,button||undefined);
                        const method=(button?.getAttribute('formmethod')||form.method).toUpperCase();
                        const payload=form.enctype==='multipart/form-data'?data:new URLSearchParams(data);
                        if(method==='GET')target.search=new URLSearchParams(data);
                        form.dataset.sending='1';
                        try{
                            await openManagementPage(target,pageTitle,paths,method==='POST'?{method,body:payload}:undefined);
                            if(method==='POST')refreshTeamUnread(true);
                        }finally{delete form.dataset.sending;}
                    };
                }
                if(panel.dataset.inline==='moderation-queues'&&page.pathname!=='/management/account-history')addQueueRecordFilter(body);
                if(page.pathname==='/management/security'){
                    const status=body.querySelector('#fresh');
                    try{
                        const info=await api('/api/security-review');
                        if(!body.isConnected)return;
                        status.textContent='Updated '+new Date().toLocaleTimeString();
                        body.querySelector('#advisories').textContent=info.reviewed?'Last checked '+new Date(info.reviewed*1000).toLocaleDateString():'No review recorded';
                        body.querySelector('#dependency-alerts').textContent=info.advisories.status;
                        body.querySelector('#dependency-list').replaceChildren(...info.advisories.items.map(item=>{
                            const li=document.createElement('li');li.textContent=item;return li;
                        }));
                        body.querySelector('#traffic').textContent=(info.traffic?.active??0)+' requests running · '+info.limited+' requests rate-limited since restart';
                    }catch{if(status)status.textContent='Security status unavailable. Reopen this view to retry.';}
                }
            }catch(error){
                if(current()){
                    if(!inlineTitle||inlineTitle==='Requests & reports'){
                        const body=renderInlineModal({title,bodyHTML:'<p role="alert"></p>'});
                        body.querySelector('p').textContent=error.message;
                    }else showToast(error.message);
                }
            }
        }
        async function openBrowsingPanel(panel, form=null){
            const url='/management/browsing-accounts?panel=1';
            try {
                const response=await fetch(url,form?{method:'POST',body:new URLSearchParams(new FormData(form))}:{});
                if(!response.ok) throw Error(response.status===403?'Owner verification is required.':'Account action failed ('+response.status+').');
                const doc=new DOMParser().parseFromString(await response.text(),'text/html');
                const content=doc.querySelector('[data-reader-management]');
                if(!content) throw Error('Reopen the dashboard and verify your session.');
                if(!panel.isConnected || inlinePanel!==panel)return;
                const body=renderInlineModal({title:'Browsing accounts',bodyHTML:content.outerHTML});
                const search=body.querySelector('[data-reader-search]');
                search.hidden=false;
                search.oninput=()=>{
                    const q=search.value.trim().toLowerCase();
                    body.querySelectorAll('details').forEach(row=>row.hidden=!row.dataset.readerSearchKey.toLowerCase().includes(q)&&!matchesModerationSearch(q,row.dataset.readerName));
                };
                body.querySelectorAll('form').forEach(f=>f.onsubmit=e=>{
                    e.preventDefault();
                    if(f.querySelector('button').disabled)return;
                    f.querySelector('button').disabled=true;
                    openBrowsingPanel(panel,f);
                });
            } catch(error){showToast(error.message);if(form?.isConnected)form.querySelector('button').disabled=false;}
        }
        function closeInlinePanel(){if(!inlinePanel)return;managementPageRequest++;if(inlineStack.length){const prev=inlineStack.pop();inlinePanel.replaceChildren(...prev.nodes);inlineTitle=prev.title;inlinePanel.querySelector('[data-queue-filter]')?.focus({preventScroll:true});renderModerationBadges(notificationData.moderation);return;}inlinePanel.hidden=true;inlinePanel.replaceChildren();inlinePanel=null;inlineTitle='';}
        function renderInlineModal({title,bodyHTML,onSave,saveLabel,extraButtons}){const panel=inlinePanel;if(inlineTitle&&inlineTitle!==title)inlineStack.push({title:inlineTitle,nodes:[...panel.childNodes]});inlineTitle=title;panel.innerHTML=`<div class="management-inline-head"><strong>${esc(title)}</strong><button class="btn btn-surface" data-inline-back>${inlineStack.length?'Back':'Collapse'}</button></div><div class="management-inline-body">${bodyHTML}</div><div class="management-inline-foot">${extraButtons||''}${onSave?`<button class="btn btn-primary" id="modal-save-btn">${esc(saveLabel||t('save'))}</button>`:''}</div>`;panel.querySelector('[data-inline-back]').onclick=()=>{if(confirmEditorClose())closeInlinePanel();};const save=panel.querySelector('#modal-save-btn');if(save)save.onclick=async()=>{try{if(pendingFileReads)return;const result=await onSave();if(result!==false&&save.isConnected)closeInlinePanel();}catch(e){showToast(e.message);}};const body=panel.querySelector('.management-inline-body');if(panel.dataset.inline==='moderation-queues'&&inlineStack.length&&bodyHTML)addQueueRecordFilter(body);return body;}
        async function platformInbox(){try{const d=await api('/api/platform');const body=openModal({title:'Moderation workspace',wide:true,bodyHTML:`<button class="btn btn-surface" id="account-reports">Account reports</button><button class="btn btn-surface" id="message-reports">Message reports</button><button class="btn btn-surface" id="moderation-reviews">All review queues</button>${d.owner?'<button class="btn btn-surface" id="manager-settings">Account & staff management</button>':''}${d.owner?'<button class="btn btn-surface" id="clean-solved">Clean solved portfolio cases</button>':''}<div class="moderation-board">${['Needs attention','Under inspection','Case solved'].map((label,i)=>`<section><h3>${label}</h3>${d.cases.filter(c=>(c.resolved?2:c.handler&&c.until>Date.now()/1000?1:0)===i).map(c=>`<div class="card"><strong>Case #${c.id} · ${esc(c.category_label)}</strong>${c.priority?'<span class="badge">Priority review</span>':''}${c.held?'<span class="badge">Public access paused</span>':''}<p>${esc(c.portfolio)} · ${c.report_count||0} unique pending reporters${c.flagged?' · Priority review':''}${c.protected?' · Protected case':''}</p><p>${esc(c.reason)}</p>${c.resolved?'':caseLinks('Portfolio',c.id)}<small>${c.resolved?'Resolved':c.handler&&c.until>Date.now()/1000?'Claimed by '+esc(c.handler_name):'Unclaimed'}</small>${c.resolved?'':`<div class="row">${['claim','release','resolve','mark_sensitive',...(d.permissions.includes('remove')?[...(c.owns_hold?['restore_public',...(d.can_protect?['restore_protected']:[])]:c.held?[]:['hold_public']),'remove']:[])].map(a=>`<button class="btn btn-surface" data-case="${c.id}" data-action="${a}">${({claim:'Claim',release:'Release claim',resolve:'Resolve',mark_sensitive:'Mark adult only',hold_public:'Pause public access',restore_public:'Restore public access',restore_protected:'Restore and protect against report abuse',remove:'Remove portfolio'})[a]}</button>`).join('')}</div>`}</div>`).join('')||'<p>No cases.</p>'}</section>`).join('')}</div>`});const clean=body.querySelector('#clean-solved');if(clean)clean.onclick=async()=>{if(prompt('Type CLEAN CASES to remove resolved portfolio cases')!=='CLEAN CASES')return;try{await api('/api/platform',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'clean_solved',confirm:'CLEAN CASES'})});platformInbox();}catch(e){showToast(e.message);}};body.querySelector('#account-reports').onclick=openAccountReports;body.querySelector('#message-reports').onclick=openMessageReports;body.querySelector('#moderation-reviews').onclick=()=>{
            if(inlinePanel?.dataset.inline==='moderation-queues'){closeInlinePanel();return;}
            openManagementDashboard('Overview','moderation-queues');
        };body.querySelectorAll('[data-case]').forEach(b=>b.onclick=async()=>{const confirmation=({remove:'Remove this portfolio from public and team access?',mark_sensitive:'Restrict this portfolio to verified adults?',hold_public:'Temporarily pause public access? The draft will stay available.',restore_public:'Restore public access to the saved publication?'})[b.dataset.action];if(confirmation&&!confirm(confirmation))return;const reason=b.dataset.action==='restore_protected'?prompt('Why was this report abusive or retaliatory?'):null;if(b.dataset.action==='restore_protected'&&!reason?.trim())return;try{await api('/api/platform',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:b.dataset.action,id:Number(b.dataset.case),confirm:true,reason})});platformInbox();}catch(e){showToast(e.message);}});const m=body.querySelector('#manager-settings');if(m)m.onclick=ownerAccountSearch;}catch(e){showToast(e.message);}}
        function reportPortfolio(pid){
            const categories=Object.keys(reportCategories).length?reportCategories:{other:'Other policy issue'};
            const body=openModal({title:'Report portfolio',bodyHTML:
                '<label>Reason<select class="input" id="report-category">'+Object.entries(categories).map(([key,label])=>`<option value="${esc(key)}" ${key==='other'?'selected':''}>${esc(label)}</option>`).join('')+
                '</select></label><label>Where does the issue appear?<textarea class="textarea" id="report-reason" maxlength="2000" placeholder="For example, the name of the section or project"></textarea></label><p>Leave out passwords, private contact details, and copies of harmful material. Reports go to the moderation team.</p>',
                saveLabel:'Send report',
                onSave:async()=>{try{
                    await api('/api/platform',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'report',portfolio:pid,category:body.querySelector('#report-category').value,reason:body.querySelector('#report-reason').value})});
                    showToast('Report submitted');
                }catch(error){showToast(error.message);return false;}}
            });
        }
        document.getElementById('security-policy').onclick=()=>location.assign('/server-management');
        let lastTouch=0,idleWarning=null,idleEnding=false,touchTimer=null;
        let idleSchedule=null,idleReading=false,idleRequest=0,idleWrites=0;
        function closeIdleWarning(){
            if(!idleWarning)return;
            idleWarning.close();idleWarning.remove();idleWarning=null;
        }
        function applyIdleSchedule(data,version){
            if(version!==idleRequest)return;
            const now=Date.now();
            const toLocal=value=>value===null?null:now+(value-data.server_time)*1000;
            idleSchedule={warning:toLocal(data.warning_at),expires:toLocal(data.expires_at),
                defaultMinutes:data.default_minutes??12,maxMinutes:data.max_minutes??30};
            if(idleSchedule.warning===null||idleSchedule.warning>now)closeIdleWarning();
        }
        async function refreshIdleSchedule(){
            if(!owner&&!collaborator||idleEnding||idleReading||idleWrites||window.NexoviaTraffic?.paused)return;
            idleReading=true;
            const version=++idleRequest;
            try{applyIdleSchedule(await api('/api/session-activity'),version);}
            catch(error){if(error.status===403&&version===idleRequest&&!pendingFileReads)endIdle();}
            finally{idleReading=false;}
        }
        async function sessionTouch(action='touch',nextMinutes){
            if(!owner&&!collaborator||idleEnding||action==='touch'&&idleWrites)return;
            const version=++idleRequest;
            idleWrites++;
            try{
                applyIdleSchedule(await api('/api/session-activity',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,next_check_minutes:nextMinutes})}),version);
                lastTouch=Date.now();
            }finally{idleWrites--;}
        }
        function humanActivity(event){
            if(!event.isTrusted||idleWarning||idleEnding||(!owner&&!collaborator))return;
            const elapsed=Date.now()-lastTouch;
            const touch=()=>sessionTouch().catch(error=>{if(error.status===403&&!pendingFileReads)endIdle();});
            clearTimeout(touchTimer);
            if(elapsed>=15000)touch();
            else touchTimer=setTimeout(()=>{if(!idleWarning&&!idleEnding)touch();},15000-elapsed);
        }
        ['pointerdown','keydown','wheel','touchstart'].forEach(name=>document.addEventListener(name,humanActivity,{passive:true}));
        document.addEventListener('visibilitychange',()=>{if(!document.hidden)refreshIdleSchedule();});
        setInterval(()=>{if(!document.hidden)refreshIdleSchedule();},20000);
        async function endIdle(inactive=true){if(idleEnding)return;idleEnding=true;try{await flushSave();}catch(e){try{const blob=new Blob([JSON.stringify(hubData)],{type:'application/json'});const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download='private-draft-recovery.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}catch(_){} }try{await api(owner?'/api/logout':'/access-logout',{method:'POST'});}catch(e){}dirty=false;location.href=(owner?'/':'/sign-in')+(inactive?'?reason=inactivity':'');}
        setInterval(()=>{
            if(!idleSchedule||idleEnding||pendingFileReads||document.hidden||window.NexoviaTraffic?.paused)return;
            const now=Date.now();
            if(idleSchedule.expires===null)return;
            if(now>=idleSchedule.expires){refreshIdleSchedule();return;}
            if(now<idleSchedule.warning)return;
            if(!idleWarning){
                const d=document.createElement('dialog');
                d.className='idle-warning';
                d.setAttribute('aria-labelledby','idle-warning-title');
                const {defaultMinutes,maxMinutes}=idleSchedule;
                d.innerHTML='<h2 id="idle-warning-title">Are you still here?</h2><p>The next inactivity check is in '+defaultMinutes+' minutes by default.</p>'
                    +'<label class="toggle-row"><input type="checkbox" data-idle-custom> Set a custom time</label>'
                    +'<label data-idle-custom-field hidden>Minutes before next check<input class="input" type="number" min="1" max="'+maxMinutes+'" step="1" value="'+defaultMinutes+'" required data-idle-minutes></label>'
                    +'<p>'+maxMinutes+' minutes max for your own security during inactivity.</p><p data-idle-countdown></p><p data-idle-error role="status"></p>'
                    +'<button class="btn btn-primary" type="button" data-stay>Stay signed in</button> <button class="btn btn-surface" type="button" data-end>Sign out</button>';
                document.body.append(d);
                idleWarning=d;
                d.addEventListener('cancel',event=>event.preventDefault());
                const custom=d.querySelector('[data-idle-custom]');
                const minutes=d.querySelector('[data-idle-minutes]');
                const customField=d.querySelector('[data-idle-custom-field]');
                custom.onchange=()=>{
                    customField.hidden=!custom.checked;
                    if(custom.checked)minutes.focus();
                };
                const stay=d.querySelector('[data-stay]');
                stay.onclick=async()=>{
                    if(custom.checked&&!minutes.reportValidity())return;
                    stay.disabled=true;
                    try{await sessionTouch('confirm',custom.checked?minutes.valueAsNumber:undefined);}
                    catch(error){
                        if(error.status===403)endIdle();
                        else d.querySelector('[data-idle-error]').textContent=error.status===400?error.message:'Could not confirm. Check your connection and try again.';
                    }finally{stay.disabled=false;}
                };
                d.querySelector('[data-end]').onclick=()=>endIdle(false);
                d.showModal();
            }
            const seconds=Math.max(0,Math.ceil((idleSchedule.expires-now)/1000));
            idleWarning.querySelector('[data-idle-countdown]').textContent='Signing out in '+Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0');
        },1000);
        async function openRecycle(){try{const d=await api('/api/recycle-bin');const b=openModal({title:'Recycle bin',bodyHTML:`<p>Deleted portfolios can be restored privately within seven days. Team memberships and conversations are not restored.</p>${d.can_empty&&d.items.length?'<button class="btn btn-surface" style="color:#b84b4b" id="empty-recycle">Empty recycle bin</button>':''}${d.items.map(x=>`<div class="card"><strong>${esc(x.title)}</strong><small>Deleted ${esc(new Date(x.deleted*1000).toLocaleString())}</small><button class="btn btn-surface" data-restore="${esc(x.id)}">Restore draft</button><button class="btn btn-surface" style="color:#b84b4b" data-purge="${esc(x.id)}">Delete permanently</button></div>`).join('')||'<p>No deleted portfolios.</p>'}`});const purge=(action,id)=>{const m=openModal({title:action==='empty'?'Empty recycle bin':'Delete permanently',bodyHTML:'<p>This removes the recovery snapshot permanently. Backups and history may retain data. Type DELETE to confirm.</p><input class="input" id="purge-confirm" autocomplete="off">',saveLabel:'Delete permanently',onSave:async()=>{if(m.querySelector('#purge-confirm').value!=='DELETE')return false;try{await api('/api/recycle-bin',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,id,confirm:'DELETE'})});openRecycle();return false;}catch(e){showToast(e.message);return false;}}});};const empty=b.querySelector('#empty-recycle');if(empty)empty.onclick=()=>purge('empty');b.querySelectorAll('[data-purge]').forEach(x=>x.onclick=()=>purge('purge',x.dataset.purge));b.querySelectorAll('[data-restore]').forEach(x=>x.onclick=async()=>{try{await api('/api/recycle-bin',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:x.dataset.restore})});await loadInitialData();await refreshDiscovery();setView('hub');openRecycle();}catch(e){showToast(e.message);}});}catch(e){showToast(e.message);}}
        async function openStorageOverview(){
            try{
                const [q,t]=await Promise.all([api('/api/account-quota'),api('/api/team-limits')]);
                const bar=(used,max)=>`<progress style="width:100%" max="${Math.max(1,max)}" value="${Math.min(used,max)}"></progress>`;
                const countLimit=value=>value>=10000?'Unlimited':String(value);
                const reservation=(id,used,maximum,amount)=>{
                    const min=Math.ceil(used/storageUnits.MB),max=Math.floor(maximum/storageUnits.MB);
                    return `<form data-reserve-team="${esc(id)}">
                        <label>${id?'Team allocation':'Keep for personal files'} in MB
                        <input class="input" type="number" min="${min}" max="${max}" step="1" value="${amount==null?'':amount/storageUnits.MB}" placeholder="Flexible"></label>
                        <small>${min<=max?min+'–'+max+' MB available.':'No whole MB available.'} Free files or lower another allocation to make more room. Clear to return to flexible sharing.</small>
                        <button class="btn btn-surface" type="submit">Save reservation</button></form>`;
                };
                const combined=t.combined?`<h3>Combined storage</h3><div class="card">
                    <p>${storageText(t.combined)}</p>${bar(t.combined.used,t.combined.limit)}
                    <p>${storageAmount(t.combined.free)} available outside reservations. Protect space for yourself first. Flexible teams share only the remainder. A fixed team allocation reserves space and caps that team’s uploads.</p>
                    ${reservation('',t.combined.personal,t.combined.personal_max,t.combined.protected||null)}</div>`:'';
                const teamCards=t.teams.map(team=>{
                    const form=Object.hasOwn(team,'reserved')?reservation(team.id,team.used,team.reserve_max,team.reserved):'';
                    return `<div class="card"><strong>${esc(team.title)}</strong><p>${storageText({used:team.used,limit:team.limit*storageUnits.MB})}</p>${bar(team.used,team.limit*storageUnits.MB)}${form}</div>`;
                }).join('');
                const b=openModal({title:'Personal storage',wide:true,bodyHTML:`
                    <a class="btn btn-primary" href="${accountSettingsPath}">Account &amp; storage settings</a>
                    <button class="btn btn-surface" data-personal-backups>Portfolio backups</button>
                    ${combined}<h3>Personal storage</h3>${q.accounts.map(x=>`<div class="card"><strong>${esc(x.name)}</strong><p>${storageText(x)}</p>${bar(x.used,x.limit)}</div>`).join('')}
                    <h3>Team storage</h3>${teamCards||'<p>No teams</p>'}
                    <h3>Account limits</h3>${q.upload_limits.override_mb!==null?'<p>Owner override · '+Number(q.upload_limits.override_mb)+' MB per file</p>':''}${q.upload_limits.label?'<span class="badge">'+esc(q.upload_limits.label)+'</span>':''}<p>${Object.entries(q.upload_limits.limits).map(([kind,limit])=>esc(kind.toUpperCase())+' '+(limit?limit+' MB':'disabled')).join(' · ')}</p><p>Teams joined · ${countLimit(t.limits.memberships)} / Teams created · ${countLimit(t.limits.created)}</p>`});
                for(const form of b.querySelectorAll('[data-reserve-team]')){
                    form.onsubmit=async event=>{
                        event.preventDefault();
                        const input=form.querySelector('input');
                        const button=form.querySelector('button');
                        button.disabled=true;
                        try{
                            await api('/api/team-reservation',{method:'POST',headers:{'Content-Type':'application/json'},
                                body:JSON.stringify({team:form.dataset.reserveTeam,personal:!form.dataset.reserveTeam,mb:input.value===''?null:input.valueAsNumber})});
                            await openStorageOverview();
                            refreshStorageIndicators();
                            showToast('Reservation saved');
                        }catch(error){showToast(error.message);}
                        finally{button.disabled=false;}
                    };
                }
            }catch(error){showToast(error.message);}
        }
        async function openAccountSecurity(){try{const d=await api('/api/account-credentials');const b=openModal({title:'Account & security',bodyHTML:`<p>${d.configured?'Change your login details.':'Activate password login. Your account data stays unchanged; your access key stops working for sign-in.'}</p><label>Username<input class="input" id="as-user" autocomplete="username" maxlength="40" value="${esc(d.username)}"></label>${d.configured?'<label>Current password<input class="input" id="as-current" type="password" autocomplete="current-password" maxlength="128"></label>':''}<label>New password<input class="input" id="as-password" type="password" autocomplete="new-password" minlength="12" maxlength="128"></label><label>Confirm password<input class="input" id="as-confirm" type="password" autocomplete="new-password" maxlength="128"></label><small>Use at least 12 characters. Save your password in a password manager. Contact the Owner for an account reset if needed.</small>`,saveLabel:d.configured?'Save login details':'Activate password login',onSave:async()=>{const password=b.querySelector('#as-password').value;if(password!==b.querySelector('#as-confirm').value){showToast('Passwords do not match');return false;}try{await api('/api/account-credentials',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:b.querySelector('#as-user').value.trim(),password,current:b.querySelector('#as-current')?.value||''})});showToast('Login details saved');}catch(e){showToast(e.message);return false;}}});}catch(e){showToast(e.message);}}
        document.getElementById('account-security').onclick=()=>{
            setOnlineMenu(false);
            const googleLink=document.body.dataset.googleSigninAvailable==='1'
                ? `<a class="btn btn-surface" href="/account/google-sign-in">${actionIcon('shield')} Google sign-in</a>` : '';
            openModal({title:'Account & security',bodyHTML:`
                <div class="row"><a class="btn btn-primary" href="/two-factor?passkey=1">${actionIcon('key')} Set up or manage passkey</a>
                <a class="btn btn-surface" href="/two-factor">Two-factor authentication</a></div>
                ${owner ? `<p><button class="btn btn-surface" id="owner-security-email">${actionIcon('bell')} Security email &amp; notifications</button></p>` : `<div class="row">
                    <a class="btn btn-surface" href="/account-settings?section=email">${actionIcon('bell')} Add or change email</a>
                    ${googleLink}
                    <a class="btn btn-surface" href="/account/sso">GitHub sign-in</a>
                    <button class="btn btn-surface" id="credential-settings">Change login details</button>
                    <a class="btn btn-surface" href="/account-data">${actionIcon('download')} Download my data</a>
                    <a class="btn btn-danger" href="/account-deletion">Issue an account deletion</a>
                </div>`}`});
            document.getElementById('credential-settings')?.addEventListener('click',openAccountSecurity);
            document.getElementById('owner-security-email')?.addEventListener('click',openOwnerEmail);
        };
        let quickReturn=null;
        function quickActions(queryText=''){
            quickReturn=null;
            if(!owner&&!collaborator)return;
            const drawer=document.getElementById('online-drawer');
            const drawerIcons={
                'drawer-edit':'edit','personal-workspace':'person','manage-external-apps':'attach',
                'online-requests':'case','owner-verify':'shield','draft-recovery':'download','management-dashboard':'grid',
                'platform-inbox':'shield','moderation-portfolios':'eyeoff','access-manage':'key','planned-deletions':'trash',
                'online-storage':'storage','team-notifications':'inbox','account-quotas':'storage','team-limits':'users',
                'creator-insights':'chart','security-policy':'server','drawer-friend-add':'users',
                'account-security':'shield','online-publish':'globe','online-backup':'download','portable-portfolios':'archive',
                'online-logout':'logout','public-update-log':'file','public-support':'chat','sidebar-supporter':'heart',
                'btn-hub-theme':'sun','drawer-policy-overview':'file','age-safety-link':'shield','showcase-link':'star','server-monitor-button':'server-pulse'
            };
            const ignoreDuplicates=id=>['team-notifications','online-requests'].includes(id);
            const returnToHub=async(action)=>{
                const previous=quickReturn;quickReturn=null;
                closeModal();
                const resume=()=>{
                    setOnlineMenu(false,false);quickReturn=previous;
                    action();
                };
                if(currentView==='hub')resume();
                else await closePortfolioAnimated(resume);
            };
            const navigate=async id=>{
                if(id==='btn-hub-theme'){
                    document.getElementById(id).click();
                    quickReturn=null;
                    const themeAction=drawerActions.find(action=>action.id===id);
                    themeAction.label=document.getElementById(id).getAttribute('aria-label');
                    themeAction.icon=hubData.dark?'sun':'moon';
                    draw();
                    input.focus({preventScroll:true});
                    return;
                }
                await returnToHub(()=>{
                    const target=document.getElementById(id);
                    if(target.matches('a')||['manual-refresh','hub-filter-open','hub-workspace','hub-creations','btn-hub-theme','online-logout','creator-insights'].includes(id))quickReturn=null;
                    target.click();
                });
            };
            const discover=async scope=>{
                await returnToHub(()=>{
                    quickReturn=null;hubFilter=scope;
                    renderHub();
                    document.getElementById('hub-search').focus();
                });
            };
            const drawerActions=[...drawer.querySelectorAll('button[id],a[id]')].filter(button=>
                drawerIcons[button.id]&&!ignoreDuplicates(button.id)&&!button.closest('.hidden,[hidden]')&&
                getComputedStyle(button).display!=='none'&&!button.disabled
            ).map(button=>({
                label:button.id==='btn-hub-theme'?(hubData.dark?'Switch to light mode':'Switch to dark mode'):(button.getAttribute('aria-label')||button.textContent.trim()),
                aliases:button.id==='btn-hub-theme'?'light dark theme mode':button.id==='manage-external-apps'?'analytics youtube streaming workspace integration policy':undefined,
                id:button.id,icon:button.id==='btn-hub-theme'?(hubData.dark?'sun':'moon'):drawerIcons[button.id],run:()=>navigate(button.id)
            }));
            const workspace=[
                ['New Creation','plus',()=>navigate('btn-hub-new-creation')],
                ['My workspace','folder',()=>navigate('hub-workspace')],
                ['My creations','art',()=>navigate('hub-creations')],
                ['Find portfolios','search',()=>discover('global')],
                ['Featured Showcase','star',()=>discover('featured')],
                ['Find teams','users',()=>discover('group')],
                ['Find people','person',()=>discover('people')],
                ['Favourites','heart',()=>discover('favourites')],
                ['Search filters','filters',()=>navigate('hub-filter-open')],
                ['Refresh results','reset',()=>navigate('manual-refresh')],
                ['Edit profile','edit',()=>openPersonalProfile('',true)],
                ['User safety & privacy','shield',openSafety],
                ['Recycle bin','trash',openRecycle]
            ].map(([label,icon,run])=>({label,icon,run}));
            const support=inboxSections().find(section=>section.label==='Help & reporting');
            const review=owner||managerRole?[{label:'Requests & reports',aliases:'moderation reviews sales ratings product reports',icon:'inbox',run:()=>openManagementDashboard('Overview','moderation-queues')}]:[];
            const management=owner?[
                ['Account moderation','users',openAccountReports],
                ['Authentication activity','shield',openAuthenticationActivity],
                ['Owner activity','clock',openOwnerActivity],
                ['Audit log','file',()=>openAuditLog()],
                ['Testing centre','bug',openTestingCentre],
                ['Email & notifications','bell',openOwnerEmail],
                ['Server management','server',openServerMaintenance],
                ['Database backup','download',()=>navigate('online-backup')]
            ].map(([label,icon,run])=>({label,icon,run})):[];
            const groups=[
                {label:'Workspace',actions:workspace},
                {label:'Navigation & account',actions:drawerActions},
                {label:'Inbox & chats',actions:[
                    {label:'Open inbox',icon:'inbox',run:openInbox},
                    ...inboxSections().filter(section=>section.label!==support.label).flatMap(section=>section.actions)
                ]},
                support,
                {label:'Management',actions:[...review,...management]}
            ];
            setOnlineMenu(false,false);
            document.body.classList.remove('mobile-sidebar-open');
            const filter=document.getElementById('hub-filter-panel');
            filter.classList.add('hidden');
            document.getElementById('hub-filter-open').setAttribute('aria-expanded','false');
            if(!document.getElementById('modal-overlay').classList.contains('hidden')){
                if(!confirmEditorClose())return;
                managementStack=[];
                managementActive=false;
                inlinePanel=null;
                closeModal();
            }
            const b=openModal({title:'Quick Search',bodyHTML:'<input class="input" type="search" id="qa-search" placeholder="Search actions" aria-label="Search actions"><div id="qa-results"></div>'});
            const input=b.querySelector('#qa-search'),out=b.querySelector('#qa-results');
            function draw(){
                const query=input.value.trim().toLowerCase();
                const sections=groups.map(({label,actions})=>({label,actions:window.PortfolioUI.rankedSearch(actions,query,action=>action.label+' '+(action.aliases||''))})).filter(section=>section.actions.length);
                out.innerHTML=sections.map(({label,actions})=>`<section class="quick-actions-group"><h3>${esc(label)}</h3>
                    <div class="comm-inbox">${actions.map((action,index)=>`<button type="button" class="btn ${action.id==='online-logout'?'btn-danger':'btn-surface'}" data-quick-index="${index}">
                        ${actionIcon(action.icon)}${esc(action.label)}</button>`).join('')}</div></section>`).join('')||'<p>No matching actions.</p>';
                [...out.children].forEach((section,group)=>section.querySelectorAll('[data-quick-index]').forEach(button=>{
                    button.onclick=()=>{quickReturn=input.value;setOnlineMenu(false,false);sections[group].actions[Number(button.dataset.quickIndex)].run();};
                }));
            }
            input.value=typeof queryText==='string'?queryText:'';input.oninput=draw;
            draw();
            input.focus({preventScroll:true});
        }
        document.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'&&(owner||collaborator)){e.preventDefault();quickActions();}});
        const teamCapacityCache=new Map();
        const teamCapacityLoading=new Set();

        function teamCapacityText(capacity) {
            if(!capacity)return 'Loading team size…';
            return capacity.members+' / '+capacity.limit+' members'+
                (capacity.pending?' · '+capacity.pending+' reserved by invitations':'');
        }

        function displayTeamCapacity(pid,capacity) {
            teamCapacityCache.set(pid,{capacity,at:Date.now()});
            const counter=document.getElementById('editor-team-capacity');
            if(counter?.dataset.team===pid)counter.textContent=teamCapacityText(capacity);
        }

        async function refreshTeamCapacity(pid,force=false) {
            const cached=teamCapacityCache.get(pid);
            if(teamCapacityLoading.has(pid)||(!force&&cached&&Date.now()-cached.at<20000))return;
            teamCapacityLoading.add(pid);
            try {
                const capacity=await api('/api/team-member-limit?'+new URLSearchParams({portfolio:pid}));
                displayTeamCapacity(pid,capacity);
            } catch(error) {
                const counter=document.getElementById('editor-team-capacity');
                if(!cached&&counter?.dataset.team===pid)counter.textContent='Team size unavailable';
            } finally {teamCapacityLoading.delete(pid);}
        }

        async function openTeamLimitRequest(pid,atLimit=false) {
            try {
                const capacity=await api('/api/team-member-limit?'+new URLSearchParams({portfolio:pid}));
                displayTeamCapacity(pid,capacity);
                const body=openModal({title:atLimit?'Team member limit reached':'Request a higher team limit',
                    bodyHTML:`<p>${esc(teamCapacityText(capacity))}</p>
                        ${capacity.request_pending?'<p role="status">Your team already has a request awaiting moderation.</p>':
                            capacity.can_request?'<label class="field">Requested total members<input class="input" id="team-limit-wanted" type="number" step="1" min="'+(capacity.limit+1)+'" max="10000" value="'+(capacity.limit+1)+'"></label><label class="field">Why do you need more space?<textarea class="textarea" id="team-limit-reason" maxlength="500" rows="3"></textarea></label>':'<p>Ask a team admin to request more space.</p>'}`,
                    saveLabel:'Send request',onSave:capacity.request_pending||!capacity.can_request?null:async()=>{
                        const wanted=body.querySelector('#team-limit-wanted');
                        if(!wanted.checkValidity()){wanted.reportValidity();return false;}
                        const reason=body.querySelector('#team-limit-reason').value.trim();
                        if(!reason){showToast('Explain why the team needs more space.');return false;}
                        try{
                            await api('/api/team-member-limit',{method:'POST',headers:{'Content-Type':'application/json'},
                                body:JSON.stringify({portfolio:pid,action:'request',limit:Number(wanted.value),reason})});
                            showToast('Request sent to moderation');return true;
                        }catch(error){showToast(error.message);return false;}
                    }});
            }catch(error){showToast(error.message);}
        }

        async function editModerationTeamLimit(pid) {
            try {
                const capacity=await api('/api/team-member-limit?'+new URLSearchParams({portfolio:pid}));
                if(!capacity.can_manage)return;
                const body=openModal({title:'Team member limit',bodyHTML:`
                    <p>${esc(teamCapacityText(capacity))}</p>
                    ${capacity.request?`<p><strong>Requested total: ${capacity.request.requested}</strong></p><p style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(capacity.request.reason)}</p><button class="btn btn-surface" type="button" id="decline-team-limit">Decline request</button>`:''}
                    <label class="field">Maximum members<input class="input" id="moderation-team-limit-value" type="number" min="1" max="10000" step="1" value="${capacity.request?.requested??capacity.limit}"></label>
                    <p>Leave blank to restore the default of 10. Lowering the limit keeps current members.</p>`,
                    saveLabel:'Save limit',onSave:async()=>{
                        const input=body.querySelector('#moderation-team-limit-value');
                        if(!input.checkValidity()){input.reportValidity();return false;}
                        try{
                            const saved=await api('/api/team-member-limit',{method:'POST',headers:{'Content-Type':'application/json'},
                                body:JSON.stringify({portfolio:pid,action:'set',limit:input.value===''?null:Number(input.value),
                                    expected_limit:capacity.limit,request_id:capacity.request?.id??null})});
                            displayTeamCapacity(pid,saved);
                            refreshTeamUnread(true).catch(()=>{});
                            showToast(saved.request_pending?'Limit saved. The request is still open.':'Team member limit saved');
                            return true;
                        }catch(error){showToast(error.message);return false;}
                    }});
                const decline=body.querySelector('#decline-team-limit');
                if(decline)decline.onclick=async()=>{
                    if(!confirm('Decline this team limit request?'))return;
                    decline.disabled=true;
                    try{
                        await api('/api/team-member-limit',{method:'POST',headers:{'Content-Type':'application/json'},
                            body:JSON.stringify({portfolio:pid,action:'decline',expected_limit:capacity.limit,request_id:capacity.request?.id})});
                        refreshTeamUnread(true).catch(()=>{});
                        closeModal();
                        showToast('Request declined');
                    }catch(error){showToast(error.message);}
                    finally{decline.disabled=false;}
                };
            }catch(error){showToast(error.message);}
        }

        const mentorWarning='Team mentors only. This one-hour link is for the named verified adult. They can view and edit assigned projects. Sharing it with a minor or using it to bypass permissions breaks our rules and can lead to suspension.';
        const pilotHelp='<div class="card"><strong>Supervised FTC pilot</strong><p>Only existing accounts can join, after the coach approves. Use team chat for robot work. Your coach can read group messages. Keep personal information private.</p><a class="btn btn-surface" href="/ftc-pilot">Supervision &amp; approvals</a></div>';
        const teamHelp='<details class="creation-extras"><summary>Team management guide</summary><p>Invite a known account or give a new teammate a private activation key. Choose Edit assigned projects to control what a member can edit. Make Team Admin gives full team management rights.</p><p>Use Team position for a job like Driver or Programmer. This changes neither the username nor permissions.</p></details>';
        async function openTeamInvitations(pid='',mentorId=''){try{const d=await api('/api/team-invitations'+(pid?'?portfolio='+encodeURIComponent(pid):''));const access=pid?await api('/api/portfolio-access?portfolio='+encodeURIComponent(pid)):null;if(mentorId){
                d.items=d.items.filter(i=>i.id===mentorId&&i.incoming&&i.role==='Mentor');
                if(!d.items.length)return showToast('This invitation is unavailable. Check your account or ask the team for a new link.');
            }
            const supervised=ftcPilot&&access?.program==='FTC';if(d.capacity)displayTeamCapacity(pid,d.capacity);const b=openModal({title:pid?'Team members & invitations':'Team invitations',wide:true,bodyHTML:`${access?`${supervised?pilotHelp:teamHelp}<p>${esc(teamCapacityText(d.capacity))}</p><button class="btn btn-surface btn-xs" type="button" id="request-team-capacity">Request more member slots</button><h3>Current members</h3>${access.members.map(m=>`<div class="card"><strong>${esc(m.name)}</strong> · ${esc(m.role)} · ${presenceHTML(m.presence)} ${esc(m.position||'')} ${access.manage?'<button type="button" class="btn btn-surface btn-xs" data-position="'+esc(m.id)+'">Team position</button>':''} ${access.manage&&['Member','Collaborator','Outside Collaborator','Mentor'].includes(m.role)?`<div><small>${m.projects.length} assigned projects</small> <button class="btn btn-surface btn-xs" data-assign-member="${esc(m.id)}">Edit assigned projects</button></div>`:''}${m.can_promote?`<button type="button" class="btn btn-surface btn-xs" data-promote-admin="${esc(m.id)}">Make Team Admin</button>`:""}${!m.creator?`<button class="btn btn-ghost" data-remove="${esc(m.id)}">Remove</button>`:''}</div>`).join('')}${supervised?'':`<h3>Activate a new account</h3>${access.program?'<p>New '+esc(access.program)+' collaborators join this team. They can share three personal portfolios globally with text and links, without file storage. Team verification adds member badges. Keep activation links private.</p>':''}<input class="input" id="team-key-label" placeholder="Account label"><select class="input" id="team-key-preset"><option value="collaborator">Collaborator</option><option value="readonly">Read-only</option></select><button class="btn btn-surface" id="team-key-create">Generate activation key</button><div id="team-key-result"></div>`}<h3>Invite a known account</h3><select class="select" id="invite-target"><option value="">Choose account</option>${d.contacts.map(x=>`<option value="${esc(x.id)}">${esc(x.name)}</option>`).join('')}</select><select class="select" id="invite-role"><option>Member</option>${supervised?'':`<option>Outside Collaborator</option>${access.program?'<option value="Mentor">Mentor · verified adult only</option>':''}<option value="Admin">Team Admin</option>`}</select><p>Assigned projects</p>${access.projects.map(x=>`<label><input type="checkbox" data-invite-project="${esc(x.id)}"> ${esc(x.title)}</label>`).join('')}<button class="btn btn-primary" id="invite-send">Send invitation</button>`:''}<h3>Pending invitations</h3>${d.items.filter(x=>!pid||x.portfolio===pid).map(x=>`<div class="card"><strong>${esc(x.title)}</strong><p>${esc(x.role)} · ${x.projects.length} assigned projects · ${esc(x.sender)}</p>${x.incoming?`<button class="btn btn-primary" data-invite-action="accept" data-id="${esc(x.id)}">Accept</button><button class="btn btn-surface" data-invite-action="decline" data-id="${esc(x.id)}">Decline</button>`:`<button class="btn btn-surface" data-invite-action="cancel" data-id="${esc(x.id)}">Cancel invitation</button>`}</div>`).join('')||'<p>No pending invitations.</p>'}<button class="btn btn-surface" id="invite-back">Back to chats</button>`});const send=async q=>{try{
                if(q.role==='Mentor'||(q.action==='accept'&&d.items.some(i=>i.id===q.id&&i.role==='Mentor'))){
                    if(!confirm(mentorWarning))return;
                    q.confirmed=true;
                }
                const answer=await api('/api/team-invitations',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(q)});
                if(answer.mentor_link){
                    const panel=openModal({title:'Mentor invitation sent',bodyHTML:'<p>'+esc(mentorWarning)+'</p><input class="input" aria-label="Private mentor link" readonly><button class="btn btn-primary">Copy mentor link</button>'});
                    panel.querySelector('input').value=answer.mentor_link;
                    panel.querySelector('button').onclick=()=>copyToClipboard(answer.mentor_link);
                    return;
                }
                showToast('Invitation updated');openTeamInvitations(pid);}catch(e){if(e.reason==='team_capacity'&&pid&&q.action==='send')openTeamLimitRequest(pid,true);else showToast(e.message);}};b.querySelector('#invite-back').onclick=openInbox;
            const roleSelect=b.querySelector('#invite-role');
            if(roleSelect)roleSelect.onchange=()=>b.querySelector('#invite-send').textContent=roleSelect.value==='Mentor'?'Create mentor link':'Send invitation';
            b.querySelectorAll('[data-position]').forEach(btn=>btn.onclick=()=>{
                const m=access.members.find(x=>x.id===btn.dataset.position);
                const panel=openModal({title:'Team position',bodyHTML:'<label>Job on this team<input class="input" maxlength="120" placeholder="Driver"></label><p>This does not change the account name or permissions. Clear the field to remove the position.</p>',onSave:async()=>{
                    try{
                        await api('/api/portfolio-access',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({portfolio:pid,kid:m.id,action:'position',position:panel.querySelector('input').value})});
                        closeModal();await openTeamInvitations(pid);
                    }catch(e){showToast(e.message);}
                    return false;
                }});
                panel.querySelector('input').value=m.position||'';
            });
            const limitRequest=b.querySelector('#request-team-capacity');
            if(limitRequest)limitRequest.onclick=()=>openTeamLimitRequest(pid);
            b.querySelectorAll('[data-promote-admin]').forEach(button=>{
                button.onclick=async()=>{
                    const member=access.members.find(item=>item.id===button.dataset.promoteAdmin);
                    if(!member || !confirm('Give '+member.name+' (account ending '+member.id.slice(-6)+') administrator access to this team?'))return;
                    button.disabled=true;
                    try{
                        await api('/api/portfolio-access',{method:'POST',headers:{'Content-Type':'application/json'},
                            body:JSON.stringify({portfolio:pid,kid:member.id,action:'promote-admin'})});
                        showToast(member.name+' is now a Team Admin');
                        await openTeamInvitations(pid);
                    }catch(error){showToast(error.message);}
                    finally{button.disabled=false;}
                };
            });
            b.querySelectorAll('[data-assign-member]').forEach(btn=>btn.onclick=()=>{const m=access.members.find(x=>x.id===btn.dataset.assignMember);if(!m)return;const panel=openModal({title:'Assigned projects — '+m.name,bodyHTML:`<p>Only selected projects may be edited by this member. Clearing all selections removes project editing access.</p>${access.projects.map(j=>`<label class="toggle-row">${esc(j.title)}<input type="checkbox" data-assigned="${esc(j.id)}" ${m.projects.includes(j.id)?'checked':''}></label>`).join('')||'<p>No projects available.</p>'}`,onSave:async()=>{try{await api('/api/portfolio-access',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({portfolio:pid,kid:m.id,action:'assign-projects',projects:[...panel.querySelectorAll('[data-assigned]:checked')].map(x=>x.dataset.assigned)})});showToast('Assignments saved');closeModal();openTeamInvitations(pid);return false;}catch(e){showToast(e.message);return false;}}});});b.querySelectorAll('[data-invite-action]').forEach(x=>x.onclick=()=>send({action:x.dataset.inviteAction,id:x.dataset.id}));const keyBtn=b.querySelector('#team-key-create');if(keyBtn)keyBtn.onclick=async()=>{try{const k=await api('/api/team-activation-key',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({portfolio:pid,label:b.querySelector('#team-key-label').value,preset:b.querySelector('#team-key-preset').value})});const result=b.querySelector('#team-key-result');result.textContent=k.key;result.style.overflowWrap='anywhere';
                if(access.program&&b.querySelector('#team-key-preset').value==='collaborator'){
                    const copy=document.createElement('button');copy.className='btn btn-surface';copy.textContent='Copy private team activation link';
                    copy.onclick=()=>copyToClipboard('https://nexovia.example/create-account/invite#invite='+encodeURIComponent(k.key));result.append(copy);
                }
                keyBtn.disabled=true;}catch(e){if(e.reason==='team_capacity')openTeamLimitRequest(pid,true);else showToast(e.message);}};const button=b.querySelector('#invite-send');if(button)button.onclick=()=>{const target=b.querySelector('#invite-target').value;if(!target){if(d.capacity.members+d.capacity.pending>=d.capacity.limit)openTeamLimitRequest(pid,true);else showToast('Choose an account to invite.');return;}send({action:'send',portfolio:pid,target,role:b.querySelector('#invite-role').value,projects:[...b.querySelectorAll('[data-invite-project]:checked')].map(x=>x.dataset.inviteProject)});};b.querySelectorAll('[data-remove]').forEach(x=>x.onclick=async()=>{if(!confirm('Remove this member?'))return;try{await api('/api/portfolio-access',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({portfolio:pid,kid:x.dataset.remove,action:'remove'})});openTeamInvitations(pid);}catch(e){showToast(e.message);}});}catch(e){showToast(e.message);}}
        async function openLifecycle(){try{const d=await api('/api/lifecycle');const b=openModal({title:'Ownership & account notices',wide:true,bodyHTML:`${d.notices.map(n=>`<div class="card"><strong>${esc(n.title)}</strong><p>Team hidden. Please contact the website administration to arrange an ownership transfer.</p><p>Retention deadline: ${esc(new Date(n.due*1000).toLocaleString())}</p></div>`).join('')}<h3>Ownership transfer</h3><select id="life-pid">${d.owned.map(p=>`<option value="${esc(p.id)}">${esc(p.title)}</option>`).join('')}</select><input id="life-target" placeholder="Recipient User ID"><button class="btn btn-primary" id="life-send">Request transfer</button>${d.requests.map(r=>`<div class="card">${esc(r.title)} ${r.incoming?`<button data-life="accept" data-id="${esc(r.id)}">Accept</button><button data-life="decline" data-id="${esc(r.id)}">Decline</button>`:`<button data-life="cancel" data-id="${esc(r.id)}">Cancel</button>`}</div>`).join('')}${owner?`<h3>Ban appeals</h3>${d.appeals.map(a=>`<div class="card"><p>${esc(a.kid)} · ${esc(a.status)}</p><p>${esc(a.body)}</p>${a.status==='pending'?`<button data-life="approve" data-kid="${esc(a.kid)}">Approve</button><button data-life="reject" data-kid="${esc(a.kid)}">Reject</button>`:''}</div>`).join('')}`:''}`});const send=async q=>{try{await api('/api/lifecycle',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(q)});openLifecycle();}catch(e){showToast(e.message);}};b.querySelector('#life-send').onclick=()=>send({action:'send',portfolio:b.querySelector('#life-pid').value,target:b.querySelector('#life-target').value.trim()});b.querySelectorAll('[data-life]').forEach(x=>x.onclick=()=>{if(confirm('Confirm '+x.dataset.life+'?'))send({action:x.dataset.life,id:x.dataset.id,kid:x.dataset.kid});});}catch(e){showToast(e.message);}}
        function actionIcon(icon){
            return `<span class="ui-icon" aria-hidden="true">${workspaceIcon(icon)}</span>`;
        }

        function inboxSections(){
            const action=(id,label,icon,run)=>({id,label,icon,run});
            return [
                {label:'Conversations',actions:[
                    action('inbox-chats','Chats','chat',()=>openTeamChat()),
                    action('inbox-staff','Staff conversations','shield',()=>location.assign('/staff-contact')),
                    action('inbox-sales','Sales requests & enquiries'+(Number(document.querySelector('[data-sales-alert]')?.dataset.count)?' ('+document.querySelector('[data-sales-alert]').dataset.count+' unread)':''),'case',()=>location.assign('/sales/inquiries')),
                    ...(!owner?[action('inbox-friends','Friend requests','users',()=>openSocial('requests')),
                                {...action('inbox-contacts','Manage contacts','person',()=>openSocial('friends')),aliases:'blocked accounts friends'}]:[])
                ]},
                {label:'Teams, work & account',actions:[
                    action('inbox-invites','Team invitations','users',()=>openTeamInvitations()),
                    action('inbox-announcements','Team notifications','bell',()=>openTeamNotifications()),
                    action('inbox-commissions','Commission requests','case',openRequests),
                    action('inbox-briefs','Client enquiries','chat',()=>location.assign('/client-briefs')),
                    action('inbox-job-requests','Manage jobs','case',()=>{
                        const jobs=openModal({title:'Manage jobs',bodyHTML:'<div class="support-actions"><button class="btn btn-surface" data-job-direction="sent">My job applications</button><button class="btn btn-surface" data-job-direction="received">Received applications</button></div>'});
                        jobs.querySelectorAll('[data-job-direction]').forEach(button=>button.onclick=()=>portfolioJobs.manage(button.dataset.jobDirection==='sent'));
                    }),
                    action('inbox-lifecycle','Ownership & account notices','file',openLifecycle),
                    ...(owner?[action('inbox-incidents','Authentication security incidents','shield',openAuthIncidents)]:[])
                ]},
                {label:'Help & reporting',actions:[
                    action('inbox-bugs',owner||managerRole?'Bug reports':'Report a bug','bug',()=>openBugReports(!!(owner||managerRole))),
                    action('inbox-support',owner?'Support requests':'See pending support requests','chat',()=>openSupport(owner,null,!owner)),
                    action('inbox-website-review','Review Nexovia Hub','star',()=>location.assign('/reviews/write'))
                ]}
            ];
        }

        function openInbox(){
            const sections=inboxSections();
            const b=openModal({title:'Inbox & chats',bodyHTML:sections.map(({label,actions},index)=>
                `<section class="inbox-section ${index===sections.length-1?'inbox-help':''}"><h3>${esc(label)}</h3>
                    <div class="comm-inbox">${actions.map(action=>`<button type="button" class="btn btn-surface" id="${action.id}">
                        ${actionIcon(action.icon)}${esc(action.label)}</button>`).join('')}</div></section>`).join('')});
            for(const section of sections){
                for(const action of section.actions)b.querySelector('#'+action.id).onclick=action.run;
            }
            renderNotificationCounts();
            refreshTeamUnread(true);
        }

        async function openSafety(){try{const d=await api('/api/social-safety');const b=openModal({title:'Friend request preferences',bodyHTML:`<label>Friend requests<select class="input" id="safety-policy"><option value="none" ${d.policy==='none'?'selected':''}>No one</option><option value="everyone" ${d.policy==='everyone'?'selected':''}>Everyone</option><option value="team" ${d.policy==='team'?'selected':''}>Shared team members</option><option value="code" ${d.policy==='code'?'selected':''}>Known contacts with code</option>${d.policy==='both'?'<option value="both" selected>Teams and code (previous setting)</option>':''}</select></label><h3>User Safety Policy v${d.required_version}</h3><p>Respect privacy and boundaries. No harassment, spam, discrimination, harmful content or sharing sensitive personal information. Chats are text only. Reported messages may be reviewed by authorized moderators. Misuse may result in account restrictions.</p><label><input type="checkbox" id="safety-agree" ${d.version===d.required_version?'checked':''}> I have read and agree to the User Safety Policy.</label>`,onSave:async()=>{if(!b.querySelector('#safety-agree').checked){showToast('Accept the policy first');return false;}await api('/api/social-safety',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({policy:b.querySelector('#safety-policy').value,accept:true})});showToast('Safety settings saved');}});}catch(e){showToast(e.message);}}

        async function openSocialContact(target,back=openSocial){try{const d=await api('/api/social?contact=1&target='+encodeURIComponent(target));const actions=d.account_status&&d.account_status!=='Active'?(d.state==='blocked'?['unblock']:['friend','incoming','outgoing'].includes(d.state)?['remove']:[]):d.state==='friend'?[...(d.chat_allowed?['chat']:[]),'remove','block','report']:d.state==='incoming'?['accept','remove','block','report']:d.state==='outgoing'?['remove','block']:d.state==='blocked'?['unblock']:d.state==='available'?[...(d.can_request?['request']:[]),'block']:[];const labels={chat:'Open chat',remove:d.state==='friend'?'Remove friend':'Cancel / decline request',block:'Block',accept:'Accept request',request:'Send friend request',unblock:'Unblock',report:'Report account'};const b=openModal({title:d.name,bodyHTML:`<button class="btn btn-ghost" id="contact-back">Back</button><div class="mini-account">${miniAvatar(d.name,d.profile)}<div><strong>${esc(d.name)}</strong><small>${esc(d.profile?.headline||'')}</small></div></div><p>${esc(target)} · ${esc(d.age||'')} · ${esc(d.state)}</p><button class="btn btn-surface" id="contact-profile" ${d.account_status&&d.account_status!=='Active'?'disabled':''}>View profile</button><div class="row">${actions.map(a=>`<button class="btn btn-surface" data-contact-action="${a}">${labels[a]}</button>`).join('')}</div><small>Blocking stops private communication, not shared team messages or moderation.</small>`});b.querySelector('#contact-back').onclick=back;b.querySelector('#contact-profile').onclick=()=>openPersonalProfile(target);b.querySelectorAll('[data-contact-action]').forEach(x=>x.onclick=async()=>{const action=x.dataset.contactAction;if(action==='report'){reportAccount(target);return;}if(action==='chat'){openDirectChat(target,d.name);return;}if(action==='block'&&!confirm('Block private communication with this account?'))return;if(action==='remove'&&!confirm('Remove this connection or request?'))return;try{await socialSend({target,action});if(action==='remove')back();else openSocialContact(target,back);}catch(e){showToast(e.message);}});}catch(e){showToast('Contact unavailable.');}}
        async function openContactCodes(mode='add',prefill=''){if(!collaborator||owner){showToast('Sign in with a creator account first');return;}try{const d=await api('/api/contact-code');let safety=await api('/api/social-safety');const b=openModal({title:'Friends & preferences',bodyHTML:`<section class="card"><label for="cc-search">Find a person by display name or account ID</label><input class="input" type="search" id="cc-search" minlength="2" placeholder="Enter at least two characters"><div id="cc-results" aria-live="polite"></div></section><p>Share codes or links privately with people you already know. Single use, valid for 24 hours. Both accounts must accept the safety policy.</p><div class="friend-policy-summary"><strong>Friend request preferences</strong><p data-contact-preference>${esc(safety.version!==safety.required_version?'Accept the safety policy before sending or accepting requests.':({everyone:'Anyone with a social account can send a request.',none:'Requests disabled: nobody can send you requests.',team:'Requests from shared team members only.',code:'Requests from known contacts with a code only.',both:'Requests from shared teams and known contacts with a code.'}[safety.policy]||'Requests disabled.'))}</p><button class="btn btn-surface" id="cc-preferences">Change preferences</button></div><div class="contact-share-actions"><button class="btn btn-surface" id="cc-create">Create private invite</button><button type="button" class="btn btn-surface" id="cc-quick">Share a one-hour friend link</button><button class="btn btn-surface" id="cc-revoke" ${d.active?'':'hidden'}>Revoke active code</button></div><div id="cc-output"></div><label>Contact code or private invite link<input class="input" id="cc-input" autocomplete="off" maxlength="2048"></label><button class="btn btn-primary" id="cc-send">Send friend request</button><button class="btn btn-surface" id="cc-back">Back to requests</button>`});const input=b.querySelector('#cc-input');input.value=prefill;
            const search=b.querySelector('#cc-search'),results=b.querySelector('#cc-results');
            let timer,version=0;
            search.oninput=()=>{
                const query=search.value.trim(),current=++version;
                clearTimeout(timer);
                results.replaceChildren();
                if(query.length<2)return;
                timer=setTimeout(async()=>{
                    try{
                        const found=await api('/api/social?search='+encodeURIComponent(query));
                        if(current!==version||!results.isConnected)return;
                        results.innerHTML=found.people.map(person=>`<article class="card"><button type="button" class="btn btn-ghost" data-person-id="${esc(person.id)}">${miniAvatar(person.name,person.profile)} ${esc(person.name)}</button> <small style="overflow-wrap:anywhere">${esc(person.id)} · ${esc(person.age)}</small>${person.can_request?` <button type="button" class="btn btn-surface btn-xs" data-add-person="${esc(person.id)}">Add friend</button>`:''}</article>`).join('')||'<p>No matching accounts.</p>';
                    }catch(error){if(current===version)results.textContent=error.message;}
                },220);
            };
            results.onclick=async event=>{
                const view=event.target.closest('[data-person-id]'),add=event.target.closest('[data-add-person]');
                if(view)openSocialContact(view.dataset.personId,()=>openContactCodes());
                if(add){
                    add.disabled=true;
                    try{await socialSend({action:'request',target:add.dataset.addPerson});add.textContent='Request sent';}
                    catch(error){add.disabled=false;showToast(error.message);}
                }
            };
            let preferencePrompt=null;
            async function enableCodeRequests(){
                if(preferencePrompt)return preferencePrompt;
                if(safety.contact_restricted){showToast('Parental contact protections are active.');return false;}
                if(['code','both','everyone'].includes(safety.policy)&&safety.version===safety.required_version)return true;
                const modal=document.createElement('dialog');
                modal.className='platform-policy-dialog';
                modal.setAttribute('aria-labelledby','code-preference-heading');
                const requiresPolicy=safety.version!==safety.required_version;
                modal.innerHTML=`<h2 id="code-preference-heading">Enable friend invites?</h2>
                    <p>Allow people you know to send requests using a private code or invite link.</p>
                    <form><label>Friend request preferences<select class="input" name="policy">
                    <option value="code">Known contacts with code</option><option value="everyone">Everyone</option>
                    </select></label>${requiresPolicy?`<p>Respect privacy and boundaries. Harassment, spam and sharing sensitive information are prohibited. Reported messages may be reviewed by staff.</p><label><input type="checkbox" required> I accept the User Safety Policy (version ${esc(safety.required_version)}).</label>`:''}
                    <p role="alert"></p><div class="platform-policy-actions"><button type="button" class="btn btn-surface" data-cancel>Keep current settings</button><button type="submit" class="btn btn-primary">Enable and continue</button></div></form>`;
                const form=modal.querySelector('form');
                form.elements.policy.value='code';
                preferencePrompt=new Promise(resolve=>{
                    const finish=accepted=>{modal.close();modal.remove();resolve(accepted);};
                    modal.querySelector('[data-cancel]').onclick=()=>finish(false);
                    modal.addEventListener('cancel',e=>{e.preventDefault();finish(false);});
                    form.onsubmit=async e=>{
                        e.preventDefault();
                        const submit=form.querySelector('[type=submit]');
                        submit.disabled=true;
                        try{
                            safety=await api('/api/social-safety',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({policy:form.elements.policy.value,accept:true})});
                            b.querySelector('[data-contact-preference]').textContent=safety.policy==='everyone'?'Anyone with a social account can send a request.':'Requests from known contacts with a code only.';
                            finish(true);
                        }catch(error){modal.querySelector('[role=alert]').textContent=error.message;submit.disabled=false;}
                    };
                    document.body.append(modal);
                    modal.showModal();
                });
                try{return await preferencePrompt;}finally{preferencePrompt=null;}
            }
            async function withCodePreferences(operation){
                if(!await enableCodeRequests())return;
                try{return await operation();}
                catch(error){
                    if(error.reason!=='contact_preferences_required')throw error;
                    safety=await api('/api/social-safety');
                    if(await enableCodeRequests())return operation();
                }
            }
const send=async(action)=>api('/api/contact-code',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action})});const generate=async()=>{const btn=b.querySelector('#cc-create');btn.disabled=true;try{const x=await withCodePreferences(()=>send('create'));if(!x)return;const out=b.querySelector('#cc-output');out.replaceChildren();const code=document.createElement('p');code.textContent=x.code;out.append(code);const link=new URL('https://nexovia.example/');link.hash='friend='+x.code;for(const [label,value] of [['Copy code',x.code],['Copy invite link',link.href]]){const copy=document.createElement('button');copy.className='btn btn-surface';copy.textContent=label;copy.onclick=()=>copyToClipboard(value);out.append(copy);}b.querySelector('#cc-revoke').hidden=false;}catch(e){showToast(e.message);}finally{btn.disabled=false;}};b.querySelector('#cc-create').onclick=generate;
b.querySelector('#cc-quick').onclick=async()=>{
    if(!confirm('Anyone with this link and an eligible account can become your friend. It works once for one hour and replaces your last invite. Share it with someone you know.'))return;
    try{
        const result=await send('quick');
        if(!result)return;
        const url='https://nexovia.example/#connect='+result.code;
        const copy=document.createElement('button');copy.className='btn btn-surface';copy.textContent='Copy one-hour friend link';copy.onclick=()=>copyToClipboard(url);
        b.querySelector('#cc-output').replaceChildren(copy);b.querySelector('#cc-revoke').hidden=false;
    }catch(error){showToast(error.message);}
};
b.querySelector('#cc-revoke').onclick=async()=>{try{await send('revoke');openContactCodes('add');}catch(e){showToast(e.message);}};b.querySelector('#cc-preferences').onclick=openSafety;b.querySelector('#cc-send').onclick=async()=>{const btn=b.querySelector('#cc-send');btn.disabled=true;try{let code=input.value.trim();if(!/^[A-Za-z0-9_-]{32}$/.test(code)){const u=new URL(code);if(u.origin!==location.origin)throw Error('Invalid invite link');code=new URLSearchParams(u.hash.slice(1)).get('friend')||'';}if(!/^[A-Za-z0-9_-]{32}$/.test(code))throw Error('Invalid contact code');if(!await withCodePreferences(()=>socialSend({action:'request_code',code})))return;showToast('Friend request sent');openSocial('requests');}catch(e){showToast(e.message);}finally{btn.disabled=false;}};b.querySelector('#cc-back').onclick=()=>openSocial('requests');if(mode==='share')generate();else if(prefill&&!safety.contact_restricted)enableCodeRequests();}catch(e){showToast(e.message);}}
        async function openFriendInvite(){
            const quick=new URLSearchParams(location.hash.slice(1)).get('connect');
            if(quick && /^[A-Za-z0-9_-]{32}$/.test(quick)){
                if(!collaborator||owner){showToast('Sign in to your creator account, then open this link again.');return;}
                let person;
                try{person=await api('/api/social',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'preview_quick_friend',code:quick})});}catch(error){showToast(error.message);return;}
                const b=openModal({title:'Add a friend?',bodyHTML:'<p>Add <strong>'+esc(person.name)+'</strong> as a friend? Continue only if you know who sent this link. They will be able to contact you.</p><button class="btn btn-primary" type="button" data-confirm-friend>Add friend</button>'});
                const accept=b.querySelector('[data-confirm-friend]');
                accept.onclick=async()=>{accept.disabled=true;try{await socialSend({action:'quick_friend',code:quick});history.replaceState(null,'',location.pathname+location.search);openSocial('requests');showToast('Friend added');}catch(error){showToast(error.message);}finally{accept.disabled=false;}};
                return;
            }
            const code=new URLSearchParams(location.hash.slice(1)).get('friend');if(!code||!/^[A-Za-z0-9_-]{32}$/.test(code))return;if(!collaborator||owner){showToast('Sign in with your creator account, then reopen the private invite link');return;}history.replaceState(null,'',location.pathname+location.search);openContactCodes('add',code);}

        async function openSocial(tab="friends"){try{const d=await api('/api/social');const b=openModal({title:tab==='friends'?'Manage contacts':tab==='requests'?'Friend requests':'Chats',wide:true,bodyHTML:`<p>Text only. Reported messages may be reviewed by the Owner and authorized moderators. Do not share sensitive personal information.</p><button class="btn btn-surface" id="social-back">Back to chats</button>${tab==='chats'?'<button class="btn btn-surface" id="social-teams">Team chats</button>':''}${tab==='requests'&&!owner?'<button class="btn btn-surface" id="known-contacts">Find people or use an invite</button>':''}<h3>${tab==='chats'?'Direct chats':tab==='friends'?'Friends':tab==='requests'?'Friend requests':'Blocked accounts'}</h3>${d.people.filter(p=>tab==='requests'?p.state!=='friend':p.state==='friend').map(p=>`<div class="card comm-contact-row"><button class="chat-author" data-social-profile="${esc(p.id)}">${miniAvatar(p.name,p.profile)} ${esc(p.name)}</button> · ${esc(p.state)} · ${esc(p.age||'')} · <small>${esc(p.id)}</small> ${p.account_status&&p.account_status!=='Active'?`<small class="badge">${esc(p.account_status)}</small>`:''} ${p.unread?'('+p.unread+' unread)':''}<div class="row">${(p.account_status&&p.account_status!=='Active'?['remove']:p.state==='friend'?[...(p.chat_allowed?['chat']:[]),'remove','block','report']:p.state==='incoming'?['accept','remove','block','report']:p.state==='outgoing'?['remove','block']:['request','block']).map(a=>`<button class="btn btn-surface btn-xs" data-social="${a}" data-target="${esc(p.id)}">${a==='remove'?(p.state==='friend'?'Remove friend':'Cancel / decline'):a==='chat'?'Open chat':a==='block'?'Block':a==='accept'?'Accept request':a==='request'?'Send request':a}</button>`).join('')}</div></div>`).join('')||'<p class="comm-empty">No contacts in this view.</p>'}${tab==='friends'?`<section class="blocked-contacts"><h3>Blocked accounts</h3>${d.blocked.map(p=>`<p>${esc(p.name)} <button class="btn btn-surface btn-xs" data-social="unblock" data-target="${esc(p.id)}">Unblock</button></p>`).join('')||'<p>No blocked accounts.</p>'}</section>`:''}`});b.querySelector('#social-back').onclick=()=>openTeamChat();const known=b.querySelector('#known-contacts');if(known)known.onclick=openContactCodes;const teams=b.querySelector('#social-teams');if(teams)teams.onclick=()=>openTeamChat();b.querySelectorAll('[data-social-profile]').forEach(x=>x.onclick=()=>openSocialContact(x.dataset.socialProfile,()=>openSocial(tab)));b.querySelectorAll('[data-social]').forEach(x=>x.onclick=async()=>{const target=x.dataset.target,action=x.dataset.social;if(action==='chat'){openDirectChat(target,d.people.find(p=>p.id===target).name);return;}if(action==='remove'&&!confirm('Remove this connection or request?'))return;try{await socialSend({target,action});openSocial(tab);}catch(e){showToast(e.message);}});}catch(e){showToast(e.message);}}
        async function socialSend(q){
            contactsUntil=0;
            const send=()=>api('/api/social',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(q)});
            try{return await send();}
            catch(error){
                if(q.action!=='accept'||error.reason!=='adult_consent_required')throw error;
                if(!confirm(error.message))throw Error('Friend request left pending.');
                return send({...q,adult_contact_confirmed:true});
            }
        }
        async function openDirectChat(target,name){return openTeamChat('dm:'+target);}
        async function openChatWordFilter(){
            try{
                const rules=await api('/api/chat-word-filter');
                const b=openModal({title:'Chat word filter',wide:true,bodyHTML:`
                    <p>Choose when a word or phrase should be blocked. Repeated use is counted per sender and conversation over 30 seconds. Changes require recent two-factor verification.</p>
                    <a class="btn btn-surface" href="/two-factor?return=dashboard&amp;tab=Accounts&amp;panel=chat-word-filter">${actionIcon('shield')}Verify again</a>
                    <form id="chat-filter-form"><label>Word or phrase<input class="input" id="chat-filter-term" maxlength="60" required></label>
                    <label>When to filter<select class="input" id="chat-filter-context"><option value="always">Always block</option><option value="adults-only">Allow between verified adults</option><option value="repeat">Block repeated use</option></select></label>
                    <button class="btn btn-primary" type="submit">${actionIcon('plus')}Add to filter</button></form>
                    <form id="chat-repeat-form"><label>Global repetition limit<input class="input" id="chat-repeat-limit" type="number" min="2" max="12" value="${rules.repeat_limit}" required></label><button class="btn btn-surface" type="submit">Save repetition limit</button></form>
                    <p id="chat-filter-feedback" role="status"></p><h3>Custom list</h3><div id="chat-filter-list"></div>
                    ${[['Always blocked',rules.abuse],['Only in direct chats between verified adults',rules.adults_only],['Blocked with a support message',rules.support],['Blocked only when repeated by default',rules.repeat_words]].map(([label,words])=>
                        `<details><summary>${esc(label)}</summary><p>${esc(words.join(', '))}</p></details>`).join('')}`});
                const list=b.querySelector('#chat-filter-list'), form=b.querySelector('#chat-filter-form'), input=b.querySelector('#chat-filter-term');
                const feedback=b.querySelector('#chat-filter-feedback');
                const context=b.querySelector('#chat-filter-context'),limit=b.querySelector('#chat-repeat-limit');
                const labels={always:'Always blocked','adults-only':'Verified adults only',repeat:'Repeated use only'};
                const render=contexts=>{
                    list.innerHTML=Object.entries(contexts).map(([word,mode])=>`<div class="team-action-row"><span>${esc(word)} · ${esc(labels[mode])}</span>
                        <button class="btn btn-surface btn-xs" data-remove-filter-term="${esc(word)}" type="button">Remove</button></div>`).join('')||'<p>No custom words added.</p>';
                };
                let saving=false;
                const save=async(action,term)=>{
                    if(saving)return;
                    saving=true;
                    try{
                        const updated=await api('/api/chat-word-filter',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,term,context:context.value,repeat_limit:limit.valueAsNumber})});
                        if(action==='add')input.value='';
                        render(updated.contexts);
                        limit.value=updated.repeat_limit;
                        feedback.textContent=action==='add'?'Word rule saved.':action==='settings'?'Repetition limit saved.':'Removed from the custom list.';
                    }catch(error){feedback.textContent=error.message;}
                    finally{saving=false;}
                };
                form.onsubmit=event=>{event.preventDefault();save('add',input.value);};
                b.querySelector('#chat-repeat-form').onsubmit=event=>{event.preventDefault();save('settings');};
                list.onclick=event=>{const button=event.target.closest('[data-remove-filter-term]');if(button)save('remove',button.dataset.removeFilterTerm);};
                render(rules.contexts);
            }catch(error){showToast(error.message);}
        }

        function showChatLanguageNotice(room,error){
            if(!['chat_warning','chat_restriction','chat_support'].includes(error.reason)){
                showToast(error.message);
                return;
            }
            const notice=room.querySelector('#chat-language-notice');
            const support=error.reason==='chat_support';
            const restricted=error.reason==='chat_restriction';
            notice.querySelector('h3').textContent=support?'Are you okay?':restricted?'Account restricted':'Chat language warning';
            notice.querySelector('p').textContent=support
                ? 'If this is about how you’re feeling, you deserve support. Tell someone you trust, such as a parent, teacher, friend or counsellor. If you might hurt yourself soon or are in immediate danger, call your local emergency number.'
                : error.message;
            notice.querySelector('a').hidden=!restricted;
            notice.hidden=false;
            notice.focus();
        }

        function openModerationReviews(){
            if(!owner&&!managerRole)return;
            const groups=[
                ['Content',['Portfolio reports','flag',platformInbox],['Publication language reviews','shield','/management/publication-language'],['Featured showcase','star','/showcase'],['Sensitive posts','shield','/sensitive-posts']],
                ['Accounts & messages',['Account reports','users',openAccountReports],['Reported messages','chat',openMessageReports],...(owner?[['Chat word filter','shield',openChatWordFilter]]:[]),['Creator verification','person',openVerification],['Professional verification','shield','/management/professions']],
                ['Marketplace',['Payment link reviews','shield','/management/payment-links'],['Sales review reports','star','/sales/review-queue'],['Product photo moderation','image','/sales/photo-queue']]
            ];
            const body=openModal({title:'Moderation reviews',bodyHTML:groups.map(([group,...actions],index)=>
                `<section class="inbox-section"><h3>${esc(group)}</h3><div class="comm-inbox">${actions.map(([label,icon,target],i)=>
                    typeof target==='string'
                        ?`<a class="btn btn-surface" href="${esc(target)}">${actionIcon(icon)}${esc(label)}</a>`
                        :`<button type="button" class="btn btn-surface" data-review-section="${index}-${i}">${actionIcon(icon)}${esc(label)}</button>`
                ).join('')}</div></section>`
            ).join('')});
            body.querySelectorAll('[data-review-section]').forEach(button=>{
                const [group,index]=button.dataset.reviewSection.split('-').map(Number);
                button.onclick=()=>groups[group][index+1][2]();
            });
        }

        async function openMessageReports(){try{const d=await api('/api/message-reports');const b=openModal({title:'Reported messages',wide:true,bodyHTML:d.items.map(m=>`<div class="card"><strong>${esc(m.sender)}</strong><p>${esc(m.body)}</p><small>Chat #${m.id} · Reported by ${esc(m.reporter)}: ${esc(m.reason)}</small>${caseLinks('Chat',m.id)}<button class="btn btn-surface" data-resolve-message="${m.id}">Resolve</button></div>`).join('')||'<p>No open message reports.</p>'});b.querySelectorAll('[data-resolve-message]').forEach(x=>x.onclick=async()=>{try{await api('/api/message-reports',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:Number(x.dataset.resolveMessage)})});openMessageReports();}catch(e){showToast(e.message);}});}catch(e){showToast(e.message);}}
        function chatIdentityMarkup(name,avatar,shortId){
            return `<span class="chat-identity">${miniAvatar(name,{avatar})}<span class="chat-name">${esc(name)}</span>
                ${shortId?`<small class="chat-short-id" title="Chat identifier">#${esc(shortId)}</small>`:''}</span>`;
        }

        let contactsPromise=null,contactsUntil=0;
        function chatContacts(){
            if(!contactsPromise||Date.now()>=contactsUntil){
                contactsUntil=Date.now()+30000;
                contactsPromise=api('/api/social?friends_only=1').catch(error=>{contactsPromise=null;throw error;});
            }
            return contactsPromise;
        }
        function conversationUrl(id){
            if(id.startsWith('review:')||id.startsWith('offer:'))return '/api/private-room?room='+encodeURIComponent(id);
            if(id==='staff:moderation')return '/api/moderation-chat';
            return '/api/team-chat?portfolio='+encodeURIComponent(id);
        }
        function caseLinks(kind,ref){
            return ['Reporter','Respondent'].map(side=>`<button type="button" class="btn btn-surface btn-sm" data-review-room="${esc([kind,side,ref].join('|'))}">${workspaceIcon('chat')} Message ${side.toLowerCase()}</button>`).join('');
        }
        document.addEventListener('click',e=>{
            const button=e.target.closest('[data-review-room]');
            if(button)openTeamChat('',button.dataset.reviewRoom);
        });
        async function openTeamChat(pid='',caseKey=''){try{const [list,social]=await Promise.all([api('/api/team-notifications'),owner?{people:[]}:chatContacts()]);if(caseKey){
                const found=list.special?.find(r=>r.case?.join('|')===caseKey);
                if(!found)return showToast('This participant is unavailable or the review is closed.');
                pid=found.id;
            }
            const teams=[...(list.special||[]).map(t=>({...t,kind:'private'})),...(owner||managerRole?[{id:'staff:moderation',title:'Moderation chat',kind:'staff'}]:[]),...list.teams.map(t=>({...t,kind:'team'})),...social.people.filter(p=>p.state==='friend').map(p=>({id:'dm:'+p.id,title:p.name,kind:'dm',unread:p.unread,avatar:p.profile?.avatar,short_id:p.short_id}))];const b=openModal({title:'Chats',wide:true,bodyHTML:`<div class="chat-room"><nav class="chat-nav" aria-label="Team chats"><button class="btn btn-ghost" id="tc-back" hidden>Back to chats</button><strong>Conversations</strong><a class="btn btn-surface" href="/sales/inquiries">${actionIcon('case')} Sales chats &amp; requests</a><div data-sale-rooms></div><input class="input" id="chat-search" placeholder="Search contacts">${owner?'':`<button class="btn btn-surface" id="chat-requests">${actionIcon('users')}Friend requests</button><button class="btn contact-manage-action" id="chat-contacts">${actionIcon('person')}Manage contacts</button>`}<select class="input" id="chat-select" aria-label="Select team">${teams.map(t=>`<option value="${esc(t.id)}">${esc(t.title)}</option>`).join('')}</select>${[ ...(list.special?.length?[['private','Private notices & reviews']]:[]),...(owner||managerRole?[['staff','Moderation']]:[]),['dm','People'],['team','Teams'] ].map(([kind,label])=>`<strong class="chat-category">${label}</strong>${teams.filter(t=>t.kind===kind).map(t=>`<button class="btn btn-surface" data-chat-room="${esc(t.id)}">${kind==='dm'?chatIdentityMarkup(t.title,t.avatar,t.short_id):esc(t.title)}</button>`).join('')||'<small>No conversations</small>'}`).join('')}</nav><div class="chat-main"><button class="btn btn-surface mobile-chat-back" id="mobile-chat-back" type="button">← Back to conversations</button><small>Team messages are visible to authorized team members and the website Owner, including for moderation. Do not share sensitive personal information.</small><div class="chat-toolbar"><strong id="chat-title">Select a team</strong><button class="btn btn-surface btn-xs" id="tc-refresh">Refresh</button><button class="btn btn-surface btn-xs" id="tc-toggle" hidden></button></div><div class="chat-messages" id="chat-messages" aria-live="polite">No team selected.</div><section class="card chat-language-notice" id="chat-language-notice" aria-live="polite" tabindex="-1" hidden><h3></h3><p></p><div class="team-action-row"><a class="btn btn-surface" href="/ban-appeal" hidden>Appeal restriction</a><button type="button" class="btn btn-surface">Dismiss</button></div></section><div class="chat-compose"><textarea class="textarea" id="tc-body" maxlength="1000" rows="3" placeholder="Write a message…"></textarea><div class="chat-compose-actions"><small id="chat-countdown"></small><button class="btn btn-primary" id="tc-post" disabled>Send</button></div></div></div></div>`});const room=b.querySelector('.chat-room'),messages=room.querySelector('#chat-messages'),input=room.querySelector('#tc-body'),post=room.querySelector('#tc-post'),refresh=room.querySelector('#tc-refresh'),toggle=room.querySelector('#tc-toggle'),select=room.querySelector('#chat-select');const salesNav=room.querySelector('[data-sale-rooms]');const languageNotice=room.querySelector('#chat-language-notice');languageNotice.querySelector('button').onclick=()=>{languageNotice.hidden=true;if(!input.disabled)input.focus();else room.querySelector('#mobile-chat-back').focus();};
            api('/sales/inquiries?view=chats').then(({chats})=>{
                for(const chat of chats){
                    const link=document.createElement('a');
                    link.className='btn btn-surface';
                    link.href='/sales/inquiries?thread='+encodeURIComponent(chat.id);
                    link.textContent=chat.title;
                    salesNav.append(link);
                }
            }).catch(()=>{});
            let active='',deadline=0,refreshUntil=0,busy=false,disabled=true,chatSuspended=false,seq=0,lastHTML='',drafts={},clicks=[];const alive=()=>room.isConnected&&!document.getElementById('modal-overlay').classList.contains('hidden');const tick=()=>{const left=Math.max(0,Math.ceil((deadline-Date.now())/1000)),wait=Math.max(0,Math.ceil((refreshUntil-Date.now())/1000));room.querySelector('#chat-countdown').textContent=disabled?(active.startsWith('offer:')?'Read-only notices':'Chat unavailable'):left?(chatSuspended?'Chat sending paused for '+Math.ceil(left/60)+' min':'Send available in '+left+'s'):'Ready to send';post.disabled=busy||disabled||left>0||!input.value.trim();refresh.disabled=busy||wait>0||!active;refresh.textContent=wait?'Refresh in '+wait+'s':'Refresh';input.disabled=disabled;};const load=async()=>{if(!active||busy||!alive())return;const id=active,n=++seq;try{const dm=id.startsWith('dm:');const d=await api(dm?'/api/social?target='+encodeURIComponent(id.slice(3)):conversationUrl(id));if(dm){d.disabled=false;d.manage=false;d.items=d.items.map(x=>({...x,author:x.own?'You':teams.find(t=>t.id===id).title,account:'owner',remove:false})).reverse();}if(!alive()||n!==seq||id!==active)return;disabled=d.disabled;chatSuspended=!!d.chat_suspended;deadline=Date.now()+d.remaining*1000;toggle.hidden=!d.manage;toggle.textContent=d.disabled?'Enable chat':'Disable chat';const html=[...d.items].reverse().map(x=>`<article class="chat-message ${x.own?'is-own':''}"><header><strong>${x.own||x.account==='owner'?chatIdentityMarkup(x.author,x.avatar,x.short_id):`<button type="button" class="chat-author" data-chat-account="${esc(x.account)}">${chatIdentityMarkup(x.author,x.avatar,x.short_id)}</button>`}</strong><small>${esc(new Date(x.created*1000).toLocaleString())}${x.edited?' · Edited':''}</small></header><p>${esc(x.body)}</p>${x.own&&!x.edited&&!d.disabled&&!d.private_room?`<button class="btn btn-ghost btn-xs" data-tc-edit="${x.id}">Edit once</button>`:''}${dm&&!x.own?`<button class="btn btn-ghost btn-xs" data-unified-report="${x.id}">Report</button>`:''}${x.remove?`<button class="btn btn-ghost btn-xs" data-tc-delete="${x.id}">Delete</button>`:''}</article>`).join('')||(id.startsWith('review:')?'<p>Private review with Nexovia Hub moderation. A report is not a decision. Explain your experience without sharing passwords or personal details. Other participants cannot see this conversation.</p>':id.startsWith('offer:')?'<p>Confirmed sponsor enquiries will appear here. Email verification does not establish identity.</p>':'<p>No messages yet.</p>');if(html!==lastHTML){const bottom=messages.scrollHeight-messages.scrollTop-messages.clientHeight<80;messages.innerHTML=html;if(bottom||!lastHTML)messages.scrollTop=messages.scrollHeight;lastHTML=html;if(!document.hidden&&(!matchMedia('(max-width: 700px)').matches||room.classList.contains('conversation-open'))){if(dm)await socialSend({target:id.slice(3),action:'read'});else if(d.items.length)await api(conversationUrl(id),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'read',last:Math.max(...d.items.map(x=>x.id))})});refreshTeamUnread(true);}}tick();}catch(e){if(n!==seq||!alive())return;disabled=true;toggle.hidden=true;messages.textContent='Chat unavailable. Access may have changed.';lastHTML='';tick();}};const switchRoom=id=>{if(busy||!teams.some(t=>t.id===id))return;if(active)drafts[active]=input.value;active=id;room.classList.add('conversation-open');seq++;input.value=drafts[id]||'';disabled=true;deadline=0;lastHTML='';messages.textContent='Loading…';toggle.hidden=true;select.value=id;const conversation=teams.find(t=>t.id===id);room.querySelector('#chat-title').innerHTML=conversation.kind==='dm'?chatIdentityMarkup(conversation.title,conversation.avatar,conversation.short_id):esc(conversation.title);room.querySelectorAll('[data-chat-room]').forEach(x=>x.setAttribute('aria-pressed',String(x.dataset.chatRoom===id)));tick();load();};const send=async q=>{if(busy||!active)return;busy=true;seq++;tick();try{if(active.startsWith('dm:'))await socialSend({...q,target:active.slice(3)});else await api(conversationUrl(active),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(q)});if(q.action==='post'){input.value='';drafts[active]='';}}catch(e){if(e.remaining){deadline=Date.now()+e.remaining*1000;chatSuspended=e.reason==='chat_speed_suspended';}showChatLanguageNotice(room,e);}finally{busy=false;await load();tick();}};room.querySelectorAll('[data-chat-room]').forEach(x=>x.onclick=()=>switchRoom(x.dataset.chatRoom));room.querySelector('#tc-back').hidden=true;room.querySelector('#mobile-chat-back').onclick=()=>{room.classList.remove('conversation-open');room.querySelector('#chat-search').focus({preventScroll:true});};room.querySelector('#chat-search').oninput=e=>room.querySelectorAll('[data-chat-room]').forEach(x=>x.hidden=!matchesModerationSearch(e.target.value,x.textContent));if(!owner){room.querySelector('#chat-requests').onclick=()=>openSocial('requests');room.querySelector('#chat-contacts').onclick=()=>openSocial('friends');}select.onchange=()=>switchRoom(select.value);input.oninput=tick;post.onclick=()=>send({action:'post',body:input.value});toggle.onclick=()=>send({action:'toggle'});messages.onclick=e=>{const edit=e.target.closest('[data-tc-edit]');if(edit){const body=prompt('Edit message (one edit per message)',edit.closest('article').querySelector('p').textContent);if(body?.trim())send({action:'edit',id:Number(edit.dataset.tcEdit),body});return;}const report=e.target.closest('[data-unified-report]');if(report){const reason=prompt('Reason for reporting');if(reason)send({action:'report',id:Number(report.dataset.unifiedReport),reason});return;}const contact=e.target.closest('[data-chat-account]');if(contact){openSocialContact(contact.dataset.chatAccount,()=>openTeamChat(active));return;}const x=e.target.closest('[data-tc-delete]');if(x&&confirm('Delete message?'))send({action:'delete',id:Number(x.dataset.tcDelete)});};refresh.onclick=()=>{const now=Date.now();clicks=clicks.filter(t=>now-t<30000);refreshUntil=now+(clicks.length>=3?30000:2000);if(clicks.length<3){clicks.push(now);load();}tick();};const timer=setInterval(()=>{if(!alive()){clearInterval(timer);clearInterval(poll);return;}tick();},250),poll=setInterval(()=>{if(alive()&&!document.hidden)load();},5000);if(teams.length&&(pid||!matchMedia('(max-width: 700px)').matches)){switchRoom(teams.some(t=>t.id===pid)?pid:teams[0].id);if(!pid)room.classList.remove('conversation-open');}else tick();renderNotificationCounts();refreshTeamUnread(true);}catch(e){showToast(e.message);}}

        let notificationData={rooms:{},announcements:{},friends:0,invites:0,lifecycle:0},notificationBusy=false,notificationAt=0;
        const countSum=o=>Object.values(o||{}).reduce((a,b)=>a+Number(b||0),0);
        function countBadge(el,n){if(!el)return;let b=el.querySelector(':scope > .notification-count');if(!b){b=document.createElement('span');b.className='notification-count';el.append(b);}b.hidden=!n;b.textContent=n>99?'99+':String(n);b.setAttribute('aria-label',n+' pending notifications');}
        const moderationTones={
            'feature-requests':'feedback','public-website-reviews':'feedback','website-reviews':'feedback','support-queue':'feedback','team-limit-requests':'feedback',
            'bug-reports':'technical','publication-language':'publication','product-photos':'publication',
            'platform-inbox':'safety','message-reports':'safety','account-moderation':'safety',
            'illegal-content-reports':'safety','authentication-activity':'safety','ban-appeals':'safety',
            'school-approval':'verification','creator-applications':'verification','creator-requests':'verification',
            'professional-reviews':'verification',
            'showcase-reviews':'publication','payment-reviews':'publication','external-sales':'publication',
            'customer-review-reports':'publication','offer-reviews':'publication','ftc-awards':'publication'
        };
        function renderModerationBadges(queues={},root=document){
            countBadge(document.getElementById('management-dashboard'), countSum(queues));
            const section=root.querySelector('[data-jump="Accounts"] .management-moderation-count');
            if(section){
                const total=countSum(queues);
                section.textContent=total?total+' open':'Moderation';
                section.setAttribute('aria-label',total+' open moderation items');
            }
            for(const button of root.querySelectorAll('[data-dashboard-action]')){
                if(root===document&&button.closest('.management-preview'))continue;
                const id=button.dataset.dashboardAction, tone=moderationTones[id];
                if(id==='moderation-queues'){
                    countBadge(button.querySelector('.management-action-label'),button.dataset.queueIds?.split(' ').reduce((n,key)=>n+Number(queues[key]||0),0)||0);
                    continue;
                }
                if(!tone||!Object.hasOwn(queues,id))continue;
                const label=button.querySelector('.management-action-label');
                countBadge(label,queues[id]);
                const badge=label.querySelector(':scope > .notification-count');
                badge.classList.add('management-queue-count');
                badge.dataset.queueTone=tone;
                badge.setAttribute('aria-label',queues[id]+' open');
                badge.title=queues[id]+' open '+label.textContent.replace(badge.textContent,'').toLowerCase().trim();
            }
        }
        function renderNotificationCounts(){renderModerationBadges(notificationData.moderation);const d=notificationData, inbox=countSum(d.announcements)+d.invites+d.lifecycle+(d.jobs||0)+(d.briefs||0)+(d.incidents||0)+(d.commissions||0)+(d.support||0)+(d.bugs||0),chats=countSum(d.rooms)+d.friends;for(const [id,n] of Object.entries({'team-notifications':inbox+chats,'inbox-bugs':d.bugs||0,'inbox-support':d.support||0,'inbox-incidents':d.incidents||0,'inbox-commissions':d.commissions||0,'inbox-job-requests':d.jobs||0,'inbox-briefs':d.briefs||0,'inbox-chats':countSum(d.rooms),'inbox-friends':d.friends,'team-chat-shortcut':chats,'sidebar-chats':inbox+chats,'editor-inbox-menu':inbox+chats,'online-menu-toggle':inbox+chats,'inbox-lifecycle':d.lifecycle,'inbox-invites':d.invites,'inbox-announcements':countSum(d.announcements),'chat-requests':d.friends}))countBadge(document.getElementById(id),n);document.querySelectorAll('[data-chat-room]').forEach(e=>countBadge(e,d.rooms[e.dataset.chatRoom]||0));document.querySelectorAll('[data-tn-team]').forEach(e=>countBadge(e,d.announcements[e.dataset.tnTeam]||0));}
        async function refreshTeamUnread(force=false){if(document.hidden||(!owner&&!collaborator)||notificationBusy||(!force&&Date.now()-notificationAt<10000))return;notificationBusy=true;try{notificationData=await api('/api/notification-counts');notificationAt=Date.now();renderNotificationCounts();
                const stat=document.querySelector('[data-active-people]');
                if(owner && stat?.getClientRects().length){
                    const active=await api('/api/server-active-users');
                    if(stat.isConnected)stat.textContent=String(active.total);
                }
            }catch(e){}finally{notificationBusy=false;}}
        setInterval(()=>refreshTeamUnread(),30000);
        document.addEventListener('visibilitychange',()=>{if(!document.hidden)refreshTeamUnread(true);});
        async function openTeamNotifications(pid=''){try{const url='/api/team-notifications'+(pid?'?portfolio='+encodeURIComponent(pid):'');const d=await api(url);const b=openModal({title:pid?'Team announcements':'Team notifications',wide:true,bodyHTML:pid?`<button class="btn btn-ghost" id="tn-back">All teams</button><button class="btn btn-surface" id="tn-chat">Team chat</button>${d.items.map(x=>`<div class="card"><strong>${esc(x.author)}</strong><small> ${esc(new Date(x.created*1000).toLocaleString())}</small><p style="white-space:pre-wrap">${esc(x.body)}</p>${d.manage?`<button class="btn btn-ghost" data-tn-delete="${x.id}">Remove</button>`:''}</div>`).join('')||'<p>No announcements.</p>'}${d.manage?'<textarea class="textarea" id="tn-text" maxlength="1000" placeholder="Team announcement"></textarea><button class="btn btn-primary" id="tn-post">Post announcement</button>':''}`:d.teams.map(x=>`<button class="btn btn-surface" data-tn-team="${esc(x.id)}">${esc(x.title)}</button>`).join('')||'<p>No teams.</p>'});const send=q=>api(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(q)});if(pid){await send({action:'read',last:Math.max(0,...d.items.map(x=>x.id))});refreshTeamUnread();}renderNotificationCounts();refreshTeamUnread(true);b.querySelectorAll('[data-tn-team]').forEach(x=>x.onclick=()=>openTeamNotifications(x.dataset.tnTeam));const chat=b.querySelector('#tn-chat');if(chat)chat.onclick=()=>openTeamChat(pid);const back=b.querySelector('#tn-back');if(back)back.onclick=()=>openTeamNotifications();const post=b.querySelector('#tn-post');if(post)post.onclick=async()=>{try{await send({action:'post',body:b.querySelector('#tn-text').value});openTeamNotifications(pid);}catch(e){showToast(e.message);}};b.querySelectorAll('[data-tn-delete]').forEach(x=>x.onclick=async()=>{if(confirm('Remove announcement?'))try{await send({action:'delete',id:Number(x.dataset.tnDelete)});openTeamNotifications(pid);}catch(e){showToast(e.message);}});}catch(e){showToast(e.message);}}
        document.getElementById('creator-insights').onclick=()=>{setOnlineMenu(false);location.assign('/creator-insights');};
        document.getElementById('team-limits').onclick=()=>owner?location.assign('/server-management#storage'):openStorageOverview();
        let storageIndicatorBusy=false;
        const storageUnits={MB:1e6,GB:1e9,TB:1e12,PB:1e15};
        function storageAmount(bytes){
            const unit=Object.keys(storageUnits).reverse().find(key=>bytes>=storageUnits[key])||'MB';
            return new Intl.NumberFormat(undefined,{maximumFractionDigits:3}).format(bytes/storageUnits[unit])+' '+unit;
        }
        function storageText(x){
            return storageAmount(x.used)+(x.limit===null?'':' / '+storageAmount(x.limit)+' · '+storageAmount(Math.max(0,x.limit-x.used))+' left');
        }
        function allocationDetails(data){
            return '<p><strong>'+storageAmount(data.reserved)+'</strong> allocated of '+storageAmount(data.limit)
                +' distributable. Assigned cap: '+data.percent+'% of '+storageAmount(data.capacity)+'.</p><p><strong>'
                +storageAmount(data.headroom)+'</strong> left to allocate.'
                +(data.over?' <strong>'+storageAmount(data.over)+' above the allocation cap.</strong>':'')+'</p>';
        }
        async function openStorageCapacity(){
            const url='/api/storage-capacity';
            try{
                const initial=await api(url);
                const sizeField=(id,label,bytes,required=true)=>{
                    const unit=Object.keys(storageUnits).reverse().find(key=>{
                        const divisor=storageUnits[key];
                        return bytes>=divisor&&bytes%(divisor/1e6)===0;
                    })||'MB';
                    return '<div class="management-capacity-fields"><label>'+label+'<input class="input" type="text" inputmode="decimal" maxlength="17" id="sc-'+id
                        +'" value="'+(bytes==null?'':(bytes/storageUnits[unit]).toFixed(6).replace(/\.?0+$/,''))+'"'+(required?' required':'')+'></label><label>Unit<select class="input" id="sc-'+id+'-unit">'
                        +Object.keys(storageUnits).map(key=>'<option'+(key===unit?' selected':'')+'>'+key+'</option>').join('')+'</select></label></div>';
                };
                const body=openModal({title:'Storage allocation',wide:true,bodyHTML:
                    '<div class="card"><h3>Media allocations</h3><div data-allocation-media></div></div>'
                    +'<div class="card"><h3>World capacity</h3><div data-allocation-world role="status"></div></div>'
                    +'<div class="card"><h3>Raising caps</h3>'
                    +'<p>Each estimate uses the available budget for one change at a time. Raising several limits would share that same budget. Accounts, pending invitations and reserved plans are included.</p>'
                    +'<div data-allocation-defaults></div></div>'
                    +'<p data-allocation-pause role="status"></p>'
                    +'<details><summary>Change capacity or allocation percentage</summary>'
                    +'<p>Set the assigned media ceiling and the maximum storage your hosting budget can support. Allocations use at most 90% of the host ceiling. Changes require your owner password, recent 2FA and email confirmation.</p>'
                    +'<a class="btn btn-surface" href="/two-factor?return=dashboard&amp;tab=Storage&amp;panel=storage-capacity">Verify 2FA</a>'
                    +'<form data-capacity-change>'+sizeField('media','Assigned media ceiling',initial.media.capacity)
                    +sizeField('host','Host storage ceiling',initial.media.host_capacity,false)
                    +'<label>Allocation cap (%)<input class="input" type="number" id="sc-percent" min="1" max="100" step="1" value="'+initial.media.percent+'" required></label>'
                    +'<label><input id="sc-emergency" type="checkbox"> Emergency decrease and pause new uploads and messages</label>'
                    +'<label data-capacity-reason hidden>Reason for emergency<textarea class="input" id="sc-reason" minlength="10" maxlength="300"></textarea></label>'
                    +(initial.paused?'<label><input id="sc-resume" type="checkbox"> Resume uploads and messages if capacity is sufficient</label>':'')
                    +'<label>Owner password<input class="input" id="sc-password" type="password" maxlength="1024" autocomplete="current-password" required></label>'
                    +'<button class="btn btn-primary" type="submit">Send verification code</button></form>'
                    +'<form data-capacity-confirm hidden><p data-capacity-reference></p><label>Eight-digit verification code<input class="input" id="sc-code" inputmode="numeric" pattern="[0-9]{8}" maxlength="8" autocomplete="one-time-code" required></label>'
                    +'<button class="btn btn-primary" type="submit">Verify and apply limits</button></form><p data-capacity-feedback role="status"></p></details>'});
                const dollars=new Intl.NumberFormat(undefined,{style:'currency',currency:'USD'});
                const paint=data=>{
                    const {media,world}=data;
                    const host=media.host_capacity===null?'Host ceiling not set.':('Host ceiling: '+storageAmount(media.host_capacity)
                        +' · 90% target: '+storageAmount(media.host_target)+'.');
                    const message=data.paused?'Storage changes are paused.':media.host_capacity===null?'Set the host ceiling to check readiness.'
                        :world.ready?'There is room for another World subscription.':'Short by '+storageAmount(world.gap)+' under the current limits.';
                    body.querySelector('[data-allocation-world]').innerHTML='<p><strong>'+esc(message)+'</strong></p><p>Assigned media ceiling: '
                        +storageAmount(media.capacity)+' · Assigned budget: '+storageAmount(media.assigned_limit)+'. '+esc(host)+'</p>'
                        +'<p>Projected commitments with one more World subscription: <strong>'+storageAmount(world.projected)
                        +'</strong>. '+(media.growth_unlocked?'The global increase is already active.':'Includes the first World increase for all eligible plans.')+'</p>'
                        +(data.funding?'<p>Estimated storage supported by active plans: '+storageAmount(data.funding.funded_bytes)+'.</p>':'')
                        +(world.funding?'<p><strong>Funding estimate: '+(world.funding.fits?'Fits':'Falls short')+'.</strong> One more World subscription would support '
                            +storageAmount(world.funding.funded_bytes)+'. Filling the projected allocation would cost '
                            +dollars.format(world.funding.storage_cents/100)+' per month in bucket storage.</p>'
                            :'<p>Funding estimate unavailable. Import a current Railway usage snapshot.</p>')
                        +'<p>The funding estimate updates when subscriptions change. It allows for the existing hosting bill, estimated payment fees, and a 10% margin for transfer and performance. It excludes tax adjustments. The funding estimate also respects the Railway usage hard limit when it appears in the billing snapshot. The configured host ceiling controls checkout.</p>';
                    body.querySelector('[data-allocation-media]').innerHTML=allocationDetails(data.media)
                        +'<p>'+data.media.pending+' pending invitations · room for '+data.media.creator_slots+' standard or '+data.media.verified_slots+' verified creator accounts at default quotas.</p>';
                    const defaultLabels={standard_personal:'Free · personal storage',
                        standard_shared:'Free · shared team storage', verified_pool:'Verified Creator · combined storage'};
                    const planLabels={personal:'Personal storage',shared:'Shared team storage',combined:'Combined storage'};
                    const exactAmount=mb=>{
                        const bytes=mb*storageUnits.MB;
                        const amount=storageAmount(bytes);
                        return bytes<storageUnits.TB?amount:amount+' ('+mb.toLocaleString()+' MB)';
                    };
                    const estimate=(label,row)=>'<p><strong>'+esc(label)+'</strong><br>Current default: '+exactAmount(row.current_mb)
                        +(row.recipients?' · '+row.recipients.toLocaleString()+' in this estimate<br>'
                            +(row.increase_mb?'Can add '+exactAmount(row.increase_mb)+' each, up to <strong>'+exactAmount(row.max_mb)+'</strong> per account.':'No room for an increase of 1 MB per account.')
                            :' · 0 in this estimate<br>Potential increase: <strong>Undefined</strong>')+'</p>';
                    const plans=(data.media.plan_estimates||[]).map(plan=>'<h4>'+esc(plan.name)+'</h4>'
                        +Object.entries(plan.allowances).map(([id,row])=>estimate(planLabels[id],row)).join('')).join('');
                    body.querySelector('[data-allocation-defaults]').innerHTML=Object.entries(data.media.default_estimates)
                        .map(([id,row])=>estimate(defaultLabels[id],row)).join('')+plans;

                    body.querySelector('[data-allocation-pause]').textContent=data.paused?'Emergency pause active. Existing content remains available.':'';
                };
                paint(initial);
                const timer=setInterval(async()=>{
                    if(!body.isConnected){clearInterval(timer);return;}
                    if(document.hidden)return;
                    try{paint(await api(url));}catch{}
                },15000);
                const field=id=>body.querySelector('#sc-'+id);
                const form=body.querySelector('[data-capacity-change]'),verify=body.querySelector('[data-capacity-confirm]');
                const feedback=body.querySelector('[data-capacity-feedback]');
                const send=async payload=>api(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
                field('emergency').onchange=()=>{
                    body.querySelector('[data-capacity-reason]').hidden=!field('emergency').checked;
                    field('reason').required=field('emergency').checked;
                    if(field('emergency').checked&&field('resume'))field('resume').checked=false;
                };
                form.onsubmit=async event=>{
                    event.preventDefault();
                    const button=form.querySelector('button');
                    button.disabled=true;
                    try{
                        const result=await send({action:'request',media_amount:field('media').value.trim(),media_unit:field('media-unit').value,
                            host_amount:field('host').value.trim(),host_unit:field('host-unit').value,
                            percent:field('percent').valueAsNumber,
                            emergency:field('emergency').checked,resume:!!field('resume')?.checked,reason:field('reason').value,password:field('password').value});
                        field('password').value='';
                        verify.dataset.reference=result.reference;
                        verify.hidden=false;
                        verify.querySelector('[data-capacity-reference]').textContent='Match request '+result.reference+' in your email.';
                        field('code').focus();
                        feedback.textContent='Verification code sent.';
                    }catch(error){feedback.textContent=error.message;}
                    finally{button.disabled=false;}
                };
                verify.onsubmit=async event=>{
                    event.preventDefault();
                    const button=verify.querySelector('button');
                    button.disabled=true;
                    try{
                        paint(await send({action:'confirm',reference:verify.dataset.reference,code:field('code').value}));
                        verify.hidden=true;
                        field('code').value='';
                        feedback.textContent='Storage limits updated.';
                        await openStorageCapacity();
                    }catch(error){feedback.textContent=error.message;}
                    finally{button.disabled=false;}
                };
            }catch(error){showToast(error.message);}
        }

        async function refreshStorageIndicators(){const el=document.getElementById('editing-storage');const editing=currentView==='editor'&&!isVisitorMode&&(owner||collaborator);if(!editing)el.classList.add('hidden');if(storageIndicatorBusy||(!owner&&!collaborator)||document.hidden)return;storageIndicatorBusy=true;const pid=editing?appData.id:'';try{const d=await api('/api/storage-indicators'+(pid?'?portfolio='+encodeURIComponent(pid):''));const global=document.getElementById('online-storage'),personal=document.getElementById('account-quota-label');global.classList.toggle('hidden',!d.owner&&!d.manager);global.textContent=d.global?'Global storage · '+storageText(d.global):'Global storage · unavailable';personal.textContent=d.personal?'Personal storage · '+storageText(d.personal):'Personal storage';const attention=document.getElementById('storage-attention'),warning=d.plan_attention;attention.classList.toggle('hidden',!warning);if(warning){const mb=bytes=>(bytes/1e6).toFixed(1)+' MB';attention.querySelector('span').textContent='Personal '+mb(warning.personal)+' / '+mb(warning.personal_limit)+' after change · teams '+mb(warning.team)+' / '+mb(warning.team_limit)+' · review by '+new Date(warning.review_at*1000).toLocaleDateString();}if(d.editing&&currentView==='editor'&&!isVisitorMode&&appData.id===pid){el.textContent=d.editing.label+' · '+storageText(d.editing);el.classList.remove('hidden');}else el.classList.add('hidden');}catch(e){el.classList.add('hidden');}finally{storageIndicatorBusy=false;}}
        async function managerStorage(){try{const d=await api('/api/storage-indicators');if(!d.global)throw Error('Storage unavailable');openModal({title:'Global storage',bodyHTML:`<p>${esc(storageText(d.global))}</p><progress max="${d.global.limit}" value="${Math.min(d.global.used,d.global.limit)}" style="width:100%"></progress><p>Read-only global media usage. Only the Owner can change the storage limit or migrate files.</p>`});}catch(e){showToast(e.message);}}
        setInterval(refreshStorageIndicators,60000);
        document.addEventListener('click',e=>{if(e.target.closest('[data-personal-backups]'))openPortableBackups();if(e.target.id==='quota-cleanup')openMediaCleanup();});
        async function openMediaCleanup(){try{await flushSave();const d=await api('/api/media-cleanup');const ready=d.files.filter(x=>x.ready);const b=openModal({title:'Unused media cleanup',wide:true,bodyHTML:`<p>Files referenced by saved drafts, published content, quarantine or project history are protected. Unused files must remain unused for at least 10 minutes after discovery. Save all open edits before deleting.</p><p>${d.files.length} unused files · ${(d.files.reduce((n,x)=>n+x.size,0)/1e6).toFixed(2)} MB</p><p>${ready.length} eligible for permanent deletion.</p><button class="btn btn-surface" id="cleanup-refresh">Refresh</button> <button class="btn btn-surface" id="cleanup-delete" ${ready.length?'':'disabled'}>Delete eligible files</button>${owner?` <button class="btn btn-surface" id="cleanup-force" ${d.files.length?'':'disabled'}>Delete unused files now</button>`:''}`});b.querySelector('#cleanup-refresh').onclick=openMediaCleanup;const force=b.querySelector('#cleanup-force');if(force)force.onclick=async()=>{if(prompt('Skip the waiting period for unused media? Referenced files remain protected. Type DELETE to confirm.')!=='DELETE')return;force.disabled=true;try{let count=0;for(let i=0;i<d.files.length;i+=20){const r=await api('/api/media-cleanup',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({names:d.files.slice(i,i+20).map(x=>x.name),force:true,confirm:'DELETE'})});count+=r.deleted.length;}showToast(count+' files deleted');refreshStorageIndicators();await openMediaCleanup();}catch(e){showToast(e.message);force.disabled=false;}};b.querySelector('#cleanup-delete').onclick=async()=>{if(!confirm('Permanently delete eligible unused files? This cannot be undone.'))return;b.querySelector('#cleanup-delete').disabled=true;let count=0,failed=0;try{for(let i=0;i<ready.length;i+=20){const result=await api('/api/media-cleanup',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({names:ready.slice(i,i+20).map(x=>x.name)})});count+=result.deleted.length;failed+=result.failed.length;}showToast(count+' deleted; '+failed+' retained');refreshStorageIndicators();await openMediaCleanup();}catch(e){showToast(e.message);}};}catch(e){showToast(e.message);}}
        async function openAccountQuotas(){
            try{
                const d=await api('/api/account-quota');
                const b=openModal({title:'Personal storage',bodyHTML:'<a class="btn btn-primary" href="'+accountSettingsPath+'">Account &amp; storage settings</a> <button class="btn btn-surface" data-personal-backups>Portfolio backups</button> <button class="btn btn-surface" id="quota-cleanup">Unused media cleanup</button>'+
                    d.accounts.map(x=>`<div class="field" data-quota-row><strong>${esc(x.name)}</strong><p data-quota-usage>${storageText(x)}</p>${d.owner?`<label>Custom personal storage (MB)<input class="input" type="number" min="0" max="${d.override_max_mb}" data-quota-input value="${x.override_mb??''}" placeholder="Use default"></label><button class="btn btn-surface" data-quota-save="${esc(x.id)}">Save storage limit</button>`:''}</div>`).join('')
                });
                b.querySelectorAll('[data-quota-save]').forEach(button=>button.onclick=async()=>{
                    const row=button.closest('[data-quota-row]'), input=row.querySelector('[data-quota-input]');
                    if(!input.reportValidity())return;
                    const mb=input.value===''?null:input.valueAsNumber;
                    button.disabled=true;
                    try{
                        const saved=await api('/api/account-quota',{method:'POST',headers:{'Content-Type':'application/json'},
                            body:JSON.stringify({account:button.dataset.quotaSave,mb})});
                        const account=d.accounts.find(x=>x.id===button.dataset.quotaSave);
                        row.querySelector('[data-quota-usage]').textContent=storageText({...account,limit:saved.limit});
                        const capacity=b.querySelector('[data-quota-capacity]');
                        if(capacity)api('/api/storage-capacity').then(data=>{if(capacity.isConnected)capacity.innerHTML=allocationDetails(data.media);}).catch(()=>{});
                        showToast(mb===null?'Default storage restored':'Storage limit saved');
                        refreshStorageIndicators();
                    }catch(e){showToast(e.message);}finally{button.disabled=false;}
                });
            }catch(e){showToast(e.message);}
        }
        document.getElementById('drawer-friend-add').onclick=()=>{setOnlineMenu(false);openContactCodes('add');};document.getElementById('sidebar-chats').onclick=openInbox;for(const id of ['drawer-quick-search','sidebar-quick-search'])document.getElementById(id).onclick=()=>quickActions();
        const chatShortcut=document.createElement('button');chatShortcut.className='btn btn-surface';chatShortcut.id='team-chat-shortcut';chatShortcut.textContent='Chats';chatShortcut.style.display='';document.getElementById('team-notifications').after(chatShortcut);chatShortcut.onclick=()=>{setOnlineMenu(false);openTeamChat();};
        document.getElementById('editor-inbox-menu').onclick=()=>openInbox();document.getElementById('sidebar-chats').onclick=()=>openInbox();document.getElementById('sidebar-chats').textContent='Inbox & chats';const inboxIcon='<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M4 4h16l2 10v6H2v-6L4 4Z M2 14h6l2 3h4l2-3h6"/></svg>';document.getElementById('team-notifications').innerHTML=inboxIcon+' Inbox & chats';document.getElementById('team-notifications').onclick=()=>{setOnlineMenu(false);openInbox();};document.getElementById('account-quotas').onclick=()=>{setOnlineMenu(false);if(owner)openAccountQuotas();else openStorageOverview();};
        function libraryCard(x){const b=x.banner||{},color=(v,f)=>/^#[0-9a-f]{6}$/i.test(v||'')?v:f;const gradient=(b.type==='preset'&&Object.prototype.hasOwnProperty.call(BANNER_PRESETS,b.preset)?BANNER_PRESETS[b.preset]:null)||`linear-gradient(135deg,${color(b.color1,'#C85A32')},${color(b.color2,'#3A6B7C')})`;const image=typeof b.image==='string'&&(/^(https:\/\/|\/media\/image\/)/i.test(b.image))?b.image:'';return `<button type="button" class="library-banner-card" data-library="${esc(x.id)}"><div class="hub-card-banner" style="background:${esc(gradient)}">${b.type==='image'&&image?`<img class="library-banner-image" src="${esc(image)}" alt="" loading="lazy">`:''}<div class="library-banner-title"><strong>${esc(x.title)}</strong>${b.subtitle?`<small>${esc(b.subtitle)}</small>`:''}</div></div><div class="library-banner-meta">${esc(x.role||(x.kind==='group'?'Team':'Portfolio'))}${x.featured?' · Featured':''}${typeof x.published==='boolean'?(x.published?' · Published':' · Draft'):''}</div></button>`;}
        function miniAvatar(name,p={}){const url=p.avatar||'';return `<span class="account-avatar">${(/^\/media\/image\/[a-f0-9]{40}\.(jpg|jpeg|png|webp|gif)$/.test(url)||/^https:\/\/cdn\.discordapp\.com\/avatars\/[0-9]{17,20}\/(?:a_)?[a-f0-9]{32}\.png\?size=256$/.test(url))?`<img src="${esc(url)}" alt="" referrerpolicy="no-referrer">`:esc(String(name||'?').slice(0,2).toUpperCase())}</span>`;}
        async function changeAvatar(file,field="avatar"){if(!file||file.size>10000000||!file.type.startsWith('image/')){showToast('Choose an image up to 10 MB');return;}pendingFileReads++;try{await sessionTouch('upload');const form=new FormData();form.append('file',file);form.append('avatar','1');const r=await api('/api/media',{method:'POST',body:form});await api('/api/profile-'+field,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({[field]:r.url})});openPersonalProfile('',true);}catch(e){showToast(e.message);}finally{pendingFileReads--;if(!pendingFileReads)sessionTouch('finish').catch(()=>{});}}
function profileAccent(p){return validColor(p.theme)||'#3A6B7C';}
function profileThemeStyle(p){
    const bg=profileAccent(p);
    const contrast=window.PortfolioUI.colorContrast(bg);
    return `--profile-accent:${bg};--profile-ink:${contrast.ink};--profile-outline:${contrast.halo}`;
}


function personalBanner(p){return /^\/media\/image\/[a-f0-9]{40}\.(jpg|jpeg|png|webp|gif)$/.test(p.banner||'')?`<img class="personal-banner" src="${esc(p.banner)}" alt="Profile banner" loading="lazy">`:'';}
        async function openContentPreferences(){
            try{
                const data=await api('/api/content-preferences');
                const body=openModal({title:'Content preferences',
                    bodyHTML:'<p>Pick a whole category or open Topics to choose specific interests.</p><div class="interest-options">'+
                        document.getElementById('discover-interest-groups').innerHTML+
                        '<label><input type="checkbox" data-all-interests> No preference</label></div>',
                    saveLabel:'Save preferences',
                    onSave:async()=>{
                        const preferences=Array.from(body.querySelectorAll('input[name=focus]:checked'),input=>input.value);
                        try{
                            const saved=await api('/api/content-preferences',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({preferences})});
                            preferredFocus=saved.preferences;
                            document.getElementById('hub-ignore-preferences').checked=false;
                            try{sessionStorage.removeItem('discover-ignore-preferences');}catch(error){}
                            if(currentView==='hub')renderHub();
                            showToast('Content preferences saved');
                        }catch(error){showToast(error.message);return false;}
                    }
                });
                body.querySelectorAll('.interest-options [hidden]').forEach(element=>{element.hidden=false;});
                body.querySelectorAll('.interest-options details').forEach(element=>{element.open=false;});
                body.querySelectorAll('input[name=focus]').forEach(input=>{input.checked=data.preferences.includes(input.value);});
                window.NexoviaInterests.bind(body.querySelector('.interest-options'));
            }catch(error){showToast(error.message);}
        }
        async function openPersonalProfile(account='',edit=false){try{const d=await api('/api/personal-profile'+(account?'?account='+encodeURIComponent(account):''));renderPersonalProfile(d,{account,edit});}catch(e){showToast(e.message);}}
        function renderPersonalProfile(d,{account='',edit=false,publicToken=''}={}){const p=d.profile;const b=openModal({title:d.editable?'My profile & library':d.name,wide:true,bodyHTML:`<div class="card personal-profile-header" style="${profileThemeStyle(p)}">${personalBanner(p)}<header class="profile-preview-title"><div class="mini-account">${miniAvatar(d.name,p)}<h3>${esc(d.name)}</h3></div>
        ${d.editable&&!edit?`<button type="button" class="btn btn-surface" id="pp-edit">${actionIcon('edit')}Edit profile</button>`:''}</header>${p.pronouns?'<span class="badge">'+esc(p.pronouns)+'</span>':''}${d.special_trusted?'<span class="badge special-trusted-badge">Special Trusted User</span>':''}${(d.professions||[]).map(role=>`<span class="badge ${role.verified?'badge-success':''}">${esc(role.verified?(role.certified?'Certified ':'Verified ')+role.name+(role.reviewed?' · '+role.reviewed:''):role.name+' · self-declared')}</span>`).join(' ')}${d.editable?'<a class="btn btn-surface" href="/professions">My professions</a>':''}${d.business?`<p><span class="badge">${d.business.verified?'Verified business':'Business profile'}</span> · ${esc(d.business.products)} public listings · ${esc(d.business.sold)} public confirmed sales</p>`:''}${d.editable&&d.account!=='owner'?`<p>${esc(d.age)} · <a href="/age-safety">Edit birthday &amp; age verification</a></p>`:''}${d.sponsored?'<p><span class="badge">Sponsor</span></p>':''}${d.editable&&!edit?'<button type="button" class="btn btn-surface" id="pp-focus">Content preferences</button>':''}${!publicToken&&(d.editable||owner)?`<p><small>User ID: ${esc(d.account)}</small> ${presenceHTML(d.presence)}</p>`:''}${d.editable&&edit?`<label class="upload-btn">Change profile photo (max 10 MB)<input type="file" id="pp-avatar" accept="image/jpeg,image/png,image/webp,image/gif"></label>${p.avatar?'<button class="btn btn-surface" id="pp-avatar-remove">Remove photo</button>':''}`:''}${d.editable&&d.plan&&!privatePreview?`<a class="badge" href="${accountSettingsPath}">${esc(d.plan==='creator'?'Pro Creator':d.plan)} plan${d.plan!=='free'?' · Subscribed · Supporter':''}</a>`:''}${d.editable&&edit?`<section class="profile-editor-fields"><h3>Profile settings</h3><label class="upload-btn">Change profile banner (max 10 MB)<input type="file" id="pp-banner" accept="image/jpeg,image/png,image/webp,image/gif"></label>${p.banner?'<button class="btn btn-surface" id="pp-banner-remove">Remove banner</button>':''}<div class="field"><label for="pp-theme">Profile theme</label><input type="color" id="pp-theme" value="${profileAccent(p)}"><small data-profile-contrast aria-live="polite">${window.PortfolioUI.colorContrast(profileAccent(p)).ratio.toFixed(2)}:1 text contrast</small></div><div class="field"><label for="pp-headline">Headline</label><input class="input" id="pp-headline" maxlength="120" value="${esc(p.headline)}"></div><div class="field"><label for="pp-bio">Biography</label><textarea class="textarea" id="pp-bio" maxlength="2000">${esc(p.bio)}</textarea></div><div class="field"><label for="pp-skills">Skills and interests</label><textarea class="textarea" id="pp-skills" maxlength="500">${esc(p.skills)}</textarea></div><div class="field"><label for="pp-pronouns">Pronouns (optional)</label><select class="select" id="pp-pronouns"><option value="">Prefer not to say</option>${['she/her','he/him','they/them','other'].map(value=>`<option value="${value}" ${p.pronouns===value?'selected':''}>${value==='other'?'Other':value}</option>`).join('')}</select><label for="pp-visibility">Profile visibility</label><select class="select" id="pp-visibility">${['private','team','public'].map(v=>`<option ${p.visibility===v?'selected':''}>${v}</option>`).join('')}</select></div><label><input id="pp-business" type="checkbox" ${p.business?'checked':''}> Business profile · show my public listing and sales counts</label><label><input id="pp-show-support" type="checkbox" ${p.show_support?'checked':''}> Show supporter recognition on my public creations</label><details class="profile-feature-settings"><summary>Featured portfolios</summary>${d.library.map(x=>`<label class="toggle-row">${esc(x.title)}<input type="checkbox" data-feature="${esc(x.id)}" ${x.featured?'checked':''}></label>`).join('')}</details></section><div class="profile-save-row"><button class="btn btn-primary" id="pp-save">Save profile</button><button class="btn btn-surface" id="pp-cancel">Cancel</button></div>`:`<p>${esc(p.headline)}</p><p style="white-space:pre-wrap">${esc(p.bio)}</p><small>${esc(p.skills)}</small>`}</div><details class="card" open><summary>Portfolio folder (${d.library.length})</summary><div class="library-banner-grid">${d.library.slice().sort((a,b)=>Number(b.featured)-Number(a.featured)).map(libraryCard).join('')||'<p>No visible portfolios.</p>'}</div></details>${d.teams.length?'<h3>My teams</h3>'+'<div class="library-banner-grid">'+d.teams.map(libraryCard).join('')+'</div>':''}${d.editable?`<button class="btn btn-surface" id="pp-safety">Safety & Privacy</button><button class="btn btn-surface" id="pp-recycle">Recycle bin</button>`:''}`});b.querySelectorAll('[data-library]').forEach(x=>x.onclick=()=>{const id=x.dataset.library;openPortfolioReference(id,d.editable);});addProfileActions(b,d,category=>reportAccount(publicToken||d.account,Boolean(publicToken),category));if(d.editable&&!edit){const connections=document.createElement('section');connections.className='card';connections.innerHTML='<h3>Connected platforms</h3><p role="status">Loading connections…</p>';b.querySelector('.personal-profile-header').after(connections);const list=connections.querySelector('p');api('/api/my-connected-platforms').then(result=>{list.textContent=result.items.map(item=>item.provider+' · '+item.label).join(' • ')||'No connected platforms yet.';}).catch(()=>{list.textContent='Connections could not load.';});}if(account&&!d.editable&&(owner||collaborator)){const contact=document.createElement('button');contact.className='btn btn-surface';contact.textContent='Friendship & blocking';contact.onclick=()=>openSocialContact(account);b.prepend(contact);}const focusButton=b.querySelector('#pp-focus');if(focusButton)focusButton.onclick=openContentPreferences;const editButton=b.querySelector('#pp-edit');if(editButton)editButton.onclick=()=>openPersonalProfile('',true);const themeInput=b.querySelector('#pp-theme');if(themeInput){const preview=()=>{const header=b.querySelector('.personal-profile-header');const bg=validColor(themeInput.value);if(header&&bg){header.style.setProperty('--profile-accent',bg);const contrast=window.PortfolioUI.colorContrast(bg);header.style.setProperty('--profile-ink',contrast.ink);header.style.setProperty('--profile-outline',contrast.halo);header.querySelector('[data-profile-contrast]').textContent=contrast.ratio.toFixed(2)+':1 text contrast';}};themeInput.addEventListener('input',preview);themeInput.addEventListener('change',preview);}const banner=b.querySelector('#pp-banner');if(banner)banner.onchange=()=>changeAvatar(banner.files[0],'banner');const br=b.querySelector('#pp-banner-remove');if(br)br.onclick=async()=>{try{await api('/api/profile-banner',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({banner:''})});openPersonalProfile('',true);}catch(e){showToast(e.message);}};const av=b.querySelector('#pp-avatar');if(av)av.onchange=()=>changeAvatar(av.files[0]);const ar=b.querySelector('#pp-avatar-remove');if(ar)ar.onclick=async()=>{try{await api('/api/profile-avatar',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({avatar:''})});openPersonalProfile('',true);}catch(e){showToast(e.message);}};const recycle=b.querySelector('#pp-recycle');if(recycle)recycle.onclick=openRecycle;const safety=b.querySelector('#pp-safety');if(safety)safety.onclick=openSafety;const cancel=b.querySelector('#pp-cancel');if(cancel)cancel.onclick=()=>openPersonalProfile();const save=b.querySelector('#pp-save');if(save)save.onclick=async()=>{try{await api('/api/personal-profile',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({theme:b.querySelector('#pp-theme').value,headline:b.querySelector('#pp-headline').value,bio:b.querySelector('#pp-bio').value,skills:b.querySelector('#pp-skills').value,pronouns:b.querySelector('#pp-pronouns').value,visibility:b.querySelector('#pp-visibility').value,business:b.querySelector('#pp-business').checked,show_support:b.querySelector('#pp-show-support').checked,featured:[...b.querySelectorAll('[data-feature]:checked')].map(x=>x.dataset.feature)})});refreshDrawerProfile();openPersonalProfile();}catch(e){showToast(e.message);}};}
        async function renderAccountMembers(sec,pid){const host=sec.querySelector('[data-account-members]');if(!host)return;try{const d=await api('/api/team-presentation?portfolio='+encodeURIComponent(pid));if(!host.isConnected||appData.id!==pid)return;host.innerHTML=d.members.map(m=>`<div class="card profile-card"><div class="profile-top"><div class="profile-avatar">${esc(m.name.slice(0,2).toUpperCase())}</div><div class="profile-meta"><h4>${m.profile?`<button class="btn btn-ghost" data-person="${esc(m.id)}">${esc(m.name)}</button>`:esc(m.name)}</h4><small>${esc(m.role)}</small><p>${esc(m.responsibility)}</p>${m.reason?`<p>${esc(m.reason)}</p>`:''}${m.portfolio&&(!publicViewing||actionAvailable(appData,'references'))?`<button type="button" class="link-chip" data-portfolio-reference="${esc(m.portfolio.id)}">${esc(m.portfolio.title)}</button>`:''}${(owner||collaborator)?`<button class="btn btn-ghost btn-xs" data-report-account="${esc(m.id)}">Report</button>`:''}${d.manage?`<button class="btn btn-ghost btn-xs" data-present="${esc(m.id)}">Edit presentation</button>`:''}</div></div></div>`).join('');host.querySelectorAll('[data-report-account]').forEach(x=>x.onclick=()=>reportAccount(x.dataset.reportAccount));host.querySelectorAll('[data-portfolio-reference]').forEach(x=>x.onclick=()=>openPortfolioReference(x.dataset.portfolioReference));host.querySelectorAll('[data-person]').forEach(x=>x.onclick=()=>openPersonalProfile(x.dataset.person));host.querySelectorAll('[data-present]').forEach(x=>x.onclick=async()=>{const m=d.members.find(m=>m.id===x.dataset.present);let lib=[];try{lib=(await api('/api/personal-profile?account='+encodeURIComponent(m.id))).library.filter(p=>p.published);}catch(e){}const b=openModal({title:'Member presentation',bodyHTML:`<div class="field"><label>Responsibility</label><input class="input" id="mp-resp" maxlength="120" value="${esc(m.responsibility)}"></div><div class="field"><label>Reason for selection (team only)</label><textarea class="textarea" id="mp-reason" maxlength="500">${esc(m.reason)}</textarea></div><div class="field"><label>Relevant published portfolio</label><select class="select" id="mp-link"><option value="">None</option>${lib.map(p=>`<option value="${esc(p.id)}" ${m.portfolio?.id===p.id?'selected':''}>${esc(p.title)}</option>`).join('')}</select></div>`,onSave:async()=>{try{await api('/api/team-presentation?portfolio='+encodeURIComponent(pid),{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({account:m.id,data:{responsibility:b.querySelector('#mp-resp').value,reason:b.querySelector('#mp-reason').value,portfolio:b.querySelector('#mp-link').value}})});renderAccountMembers(sec,pid);}catch(e){showToast(e.message);return false;}}});});}catch(e){host.textContent='';}}

        async function refreshDrawerProfile(){
            const visibility=document.getElementById('drawer-profile-visibility');
            visibility.hidden=true;
            if(!owner&&!collaborator)return;
            try{
                const {profile}=await api('/api/personal-profile?summary=1');
                const label={public:'Public profile',team:'Team-only profile',private:'Private profile'}[profile.visibility]||'Private profile';
                visibility.textContent=' · '+label;
                visibility.hidden=false;
            }catch{}
        }
        document.getElementById('manage-external-apps').onclick=()=>{setOnlineMenu(false);openExternalApps();};
        document.getElementById('personal-workspace').onclick=()=>{setOnlineMenu(false);openPersonalProfile();};
        async function openPortfolioAccess(pid){if(hubData.portfolios.find(p=>p.id===pid)?.kind==='group')return openTeamInvitations(pid);try{await flushSave();const d=await api('/api/portfolio-access?portfolio='+encodeURIComponent(pid));const eligible=(d.role==='Owner'?d.accounts:d.members.filter(m=>m.role==='Collaborator')).filter(m=>!d.members.some(x=>x.id===m.id&&x.creator));const b=openModal({title:'Team members & access',wide:true,bodyHTML:`<p>Your role: <strong>${esc(d.role)}</strong></p><h3>Current members</h3>${d.members.map(m=>`<div class="card assignment-member"><strong>${esc(m.name)}</strong><span class="badge">${esc(m.role)}</span>${m.role==='Collaborator'?`<small>${m.projects.length} assigned projects</small>`:''}${d.manage&&!m.creator&&(d.role==='Owner'||m.role==='Collaborator')?`<button class="btn btn-surface btn-xs" data-edit-member="${esc(m.id)}">Edit assignment</button><button class="btn btn-ghost btn-xs" data-remove-member="${esc(m.id)}">Remove</button>`:''}</div>`).join('')||'<p>No assigned accounts.</p>'}${d.manage&&eligible.length?`<div class="assignment-form"><h3 id="pa-heading">Assign an account</h3><label>1. Select account<select class="select" id="pa-account"><option value="">Choose an account</option>${eligible.map(m=>`<option value="${esc(m.id)}">${esc(m.name)}${d.members.some(x=>x.id===m.id)?' (member)':''}</option>`).join('')}</select></label><label>2. Permission role<select class="select" id="pa-role"><option>Collaborator</option>${d.role==='Owner'?'<option>Admin</option>':''}</select></label><p id="pa-help">Collaborators can edit assigned project titles and descriptions. Admins can manage the team workspace.</p><div id="pa-projects"><strong>3. Assign projects</strong><p><button class="btn btn-ghost btn-xs" id="pa-all">Select all</button> <button class="btn btn-ghost btn-xs" id="pa-none">Clear</button></p>${d.projects.map(p=>`<label class="toggle-row">${esc(p.title)}<input type="checkbox" data-pa-project="${esc(p.id)}"></label>`).join('')||'<p>No projects yet.</p>'}</div><button class="btn btn-primary" id="pa-save" disabled>Save assignment</button></div>`:d.manage?'<p>No eligible accounts. The Owner authorizes new members.</p>':''}`});const send=async q=>{try{await api('/api/portfolio-access',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({portfolio:pid,...q})});openPortfolioAccess(pid);}catch(e){showToast(e.message);}};b.querySelectorAll('[data-remove-member]').forEach(x=>x.onclick=()=>{if(confirm('Remove access? Existing contributions remain.'))send({kid:x.dataset.removeMember,action:'remove'});});const account=b.querySelector('#pa-account');if(!account)return;const role=b.querySelector('#pa-role'),save=b.querySelector('#pa-save'),checks=[...b.querySelectorAll('[data-pa-project]')];const update=()=>{b.querySelector('#pa-projects').hidden=role.value==='Admin';save.disabled=!account.value;};account.onchange=()=>{const m=d.members.find(x=>x.id===account.value);role.value=m&&m.role==='Team Admin'?'Admin':'Collaborator';checks.forEach(x=>x.checked=!!m?.projects.includes(x.dataset.paProject));update();};role.onchange=update;b.querySelector('#pa-all').onclick=()=>checks.forEach(x=>x.checked=true);b.querySelector('#pa-none').onclick=()=>checks.forEach(x=>x.checked=false);b.querySelectorAll('[data-edit-member]').forEach(x=>x.onclick=()=>{account.value=x.dataset.editMember;account.onchange();account.scrollIntoView({block:'center',behavior:'smooth'});});save.onclick=()=>send({kid:account.value,role:role.value,projects:role.value==='Admin'?[]:checks.filter(x=>x.checked).map(x=>x.dataset.paProject)});update();}catch(e){showToast(e.message);}}

        async function projectHistory(p,before=null){try{if(owner||collaborator)await flushSave();const pid=appData.id;const d=await api('/api/project-history?portfolio='+encodeURIComponent(pid)+'&project='+encodeURIComponent(p.id)+(before?'&before='+before:''));const fmt=v=>v===undefined||v===null?'—':typeof v==='string'?v:JSON.stringify(v,null,2);const b=openModal({title:'Revision history',wide:true,bodyHTML:`<div class="card"><strong>${esc(p.title)}</strong><p>${d.held?'On hold — collaborator edits blocked':'Open for authorized editing'}</p>${d.owner?`<button class="btn btn-surface" data-history="${d.held?'release':'hold'}">${d.held?'Release hold':'Put on hold'}</button>`:''}</div><div style="display:flex;flex-direction:column;gap:12px;border-left:2px solid var(--border);padding-left:14px;margin:16px 0">${d.events.map(e=>`<article class="card"><div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:8px"><strong>Revision #${e.id} · ${esc(e.display||'Account')}</strong><small>${new Date(e.at*1000).toLocaleString()}</small></div><p>${e.changes.length} changed field(s)</p>${e.changes.map(c=>`<details><summary>${esc(c.field)}</summary><div class="grid-2"><div><small>Before</small><pre style="white-space:pre-wrap;overflow-wrap:anywhere;max-height:240px;overflow:auto">${esc(fmt(c.before))}</pre></div><div><small>After</small><pre style="white-space:pre-wrap;overflow-wrap:anywhere;max-height:240px;overflow:auto">${esc(fmt(c.after))}</pre></div></div></details>`).join('')}${d.owner?`<div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px"><button class="btn btn-surface" data-history="revert" data-event="${e.id}" ${e.revertible?'':'disabled'}>Undo this revision</button><button class="btn btn-surface" data-history="restore" data-event="${e.id}">Restore this version</button></div>`:''}</article>`).join('')||'<p>No recorded edits yet.</p>'}</div><div style="display:flex;gap:8px">${before?'<button class="btn btn-surface" id="history-latest">Latest</button>':''}${d.more?'<button class="btn btn-surface" id="history-older">Older revisions</button>':''}<button class="btn btn-surface" id="history-refresh">Refresh history</button></div>`});const older=b.querySelector('#history-older'),latest=b.querySelector('#history-latest');if(older)older.onclick=()=>projectHistory(p,d.events.at(-1).id);if(latest)latest.onclick=()=>projectHistory(p);b.querySelector('#history-refresh').onclick=()=>projectHistory(p,before);b.querySelectorAll('[data-history]').forEach(x=>x.onclick=async()=>{const action=x.dataset.history;if(!confirm(action==='restore'?'Restore this entire project version? Later project changes will be replaced, but retained in history.':'Apply this action?'))return;try{await api('/api/project-history',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({portfolio:pid,project:p.id,action,id:Number(x.dataset.event||0),revision:d.revision})});if(['restore','revert'].includes(action)){await loadInitialData();setView('hub');showToast('Revision saved');}else projectHistory(p,before);}catch(e){showToast(e.message);}});}catch(e){showToast(e.message);}}
        function showIssuedKey(body,key,label){const host=body.querySelector('#ak-secret');host.replaceChildren();const text=document.createElement('p');text.textContent='New invitation for '+label+'. Share it privately with the intended recipient.';const input=document.createElement('input');input.className='input';input.readOnly=true;input.value=key;const copy=document.createElement('button');copy.className='btn btn-surface';copy.textContent='Copy key';copy.onclick=async()=>{try{await navigator.clipboard.writeText(key);}catch(e){input.select();document.execCommand('copy');}};const save=document.createElement('button');save.className='btn btn-surface';save.textContent='Download key record';save.onclick=()=>{if(!confirm('This file contains a live login credential. Keep it private and do not upload it to GitHub.'))return;const url=URL.createObjectURL(new Blob([JSON.stringify({account:label,key,issued:new Date().toISOString()},null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='private-access-key.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};host.append(text,input,copy,save);const link=document.createElement('button');link.type='button';link.className='btn btn-surface';link.innerHTML=actionIcon('link')+' Copy invitation link';link.onclick=()=>copyToClipboard('https://nexovia.example/create-account/invite#invite='+encodeURIComponent(key));host.append(link);host.scrollIntoView({block:'nearest'});}
        document.getElementById('planned-deletions').onclick=()=>openPlannedDeletions();
        async function openPlannedDeletions(){try{const d=await api('/api/planned-deletions');const b=openModal({title:'Planned deletions',wide:true,bodyHTML:`<p>Deleted accounts cannot sign in. Orphaned teams are hidden for 30 days. Please contact the website administration to arrange an ownership transfer. Shared projects are preserved.</p><label>Default retention days<input type="number" min="1" max="365" id="pd-days" value="${d.days}"></label><button class="btn btn-surface" id="pd-save">Save default</button>${d.accounts.map(x=>`<div class="card"><strong>${esc(x.label)}</strong><p>Deletion due ${esc(new Date(x.due*1000).toLocaleString())}</p><button class="btn btn-surface" data-extend="${esc(x.kid)}">Reset deadline</button><button class="btn btn-surface" data-force-account="${esc(x.kid)}">Delete now</button>${x.portfolios.map(p=>`<p>${esc(p.title)} · ${p.team?'Needs attention — team ownership':'Planned deletion'}</p>${p.team?`<select data-target="${esc(p.id)}"><option value="owner">Owner</option>${d.targets.map(t=>`<option value="${esc(t.id)}">${esc(t.name)}</option>`).join('')}</select><button class="btn btn-surface" data-transfer="${esc(p.id)}" data-kid="${esc(x.kid)}">Transfer ownership</button>`:''}`).join('')}</div>`).join('')}`});const send=async q=>{try{await api('/api/planned-deletions',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(q)});openPlannedDeletions();}catch(e){showToast(e.message);}};b.querySelector('#pd-save').onclick=()=>send({action:'settings',days:Number(b.querySelector('#pd-days').value)});b.querySelectorAll('[data-force-account]').forEach(x=>x.onclick=()=>{if(prompt('Permanently delete this account’s remaining owned portfolios and teams now? Type DELETE to confirm.')==='DELETE')send({action:'force',kid:x.dataset.forceAccount,confirm:'DELETE'});});b.querySelectorAll('[data-extend]').forEach(x=>x.onclick=()=>send({action:'extend',kid:x.dataset.extend,days:Number(b.querySelector('#pd-days').value)}));b.querySelectorAll('[data-transfer]').forEach(x=>x.onclick=()=>{if(confirm('Transfer team ownership?'))send({action:'transfer',kid:x.dataset.kid,portfolio:x.dataset.transfer,target:[...b.querySelectorAll('[data-target]')].find(t=>t.dataset.target===x.dataset.transfer).value});});}catch(e){showToast(e.message);}}
        function presenceHTML(v){const state=['active','inactive','offline'].includes(v)?v:'offline';return `<span style="display:inline-flex;align-items:center;gap:6px"><span style="width:9px;height:9px;border-radius:50%;background:${({active:'#36a269',inactive:'#d6a52b',offline:'#92979f'})[state]}"></span>${state}</span>`;}
        function activationLabel(key){return (key.account_created?'Account created':'Account not created')+' · '+(key.activation_used?'Key used':key.activation_expired?'Unused key expired':'Unused key · expires '+new Date(key.activation_expires*1000).toLocaleString());}
        async function manageAccessKeys(){try{const d=await api('/api/access-keys');const body=openModal({title:'Accounts & invitations',wide:true,bodyHTML:`<p>Issue a single-use invitation for each approved creator. Team access is assigned separately.</p><div class="card account-capacity">
<div><strong>Enabled accounts</strong><p id="ak-count">${d.active_accounts}${d.max_active_accounts===null?' | No cap':' of '+d.max_active_accounts}</p><small>Activated accounts count while offline. Unused invitations do not count. Lowering the cap leaves existing accounts enabled.</small></div>
${owner?'<p><a href="/server-management#storage">Manage the account cap</a> · <a href="/two-factor?return=access-keys">Verify 2FA and return here</a></p>':'<p><a href="/two-factor?return=access-keys">Verify 2FA to change access</a></p>'}</div>${d.capacity?'<div class="card" data-key-allocation>'+allocationDetails(d.capacity)+'</div>':''}<div class="field"><label for="ak-label">Invitation name</label><input id="ak-label" class="input" maxlength="100"></div><label class="toggle-row"><input type="checkbox" id="ak-adult"> Adult account label (requires recent 2FA)</label><div class="field"><label>Login allowance (blank = unlimited)</label><input id="ak-limit" class="input" type="number" min="1" max="100000"></div><div class="field"><label>Activation validity (hours)<input class="input" type="number" id="ak-activation-hours" min="1" max="720" value="24" required></label></div><div class="field"><label for="ak-hours">Session hours (1–24)</label><input id="ak-hours" class="input" type="number" min="1" max="24" step="1" value="8" required></div><div class="field"><label>Expiration date (optional)</label><input id="ak-expiry" class="input" type="date"></div><div class="field"><label>Account preset</label><select class="input" id="ak-preset"><option value="creator">Creator — create portfolios and teams</option>${owner?'<option value="special_creator">Verified Creator (requires recent 2FA)</option>':''}<option value="collaborator">Collaborator — assigned projects</option><option value="readonly">Read-only — no editing</option></select><small>Team access is assigned separately through invitations.</small></div><button class="btn btn-primary" id="ak-create">Issue invitation</button><div id="ak-secret" style="overflow-wrap:anywhere"></div><button class="btn btn-surface" id="ak-refresh">Refresh key list</button><hr><details><summary>Public browsing keys · ${(d.public_keys||[]).filter(k=>k.status==='Activated').length} / ${d.public_cap}</summary>${(d.public_keys||[]).map(k=>`<p>${esc(k.email)} · ${esc(k.status)}</p>`).join('')||'No browsing keys issued.'}</details><h3>Creator and staff keys</h3><input class="input" id="ak-search" placeholder="Search name or User ID">${d.keys.map(k=>`<div class="card" data-account-name="${esc([k.label,k.display].join(' '))}" data-account-search="${esc([k.id,k.label,k.display||''].join(' ').toLowerCase())}"><strong>${esc(k.label)}</strong><p><small>User ID: ${esc(k.id)}</small></p><div data-presence="${esc(k.id)}">${presenceHTML(k.presence)}</div><p data-ak-activation="${esc(k.id)}">${activationLabel(k)}</p><p data-ak-status="${esc(k.id)}">${esc(k.display||'Not registered')} · Moderation: ${esc(k.account_status==='Active'?'Normal':k.account_status||k.status)} · ${k.used}/${k.allowance??'Unlimited'} logins · ${k.sessions} sessions</p><small>Created ${esc(new Date(k.created*1000).toLocaleString())} · Last login ${k.last_login?esc(new Date(k.last_login*1000).toLocaleString()):'Never'}</small><div style="display:flex;flex-wrap:wrap;gap:6px">${[...(k.account_created?['rotate']:['reactivate-key']),'settings','terminate','reset-name',k.edit_projects?'read-only':'allow-edit','suspend','activate','ban','revoke',...(owner?['delete']:[])].map(a=>`<button class="btn btn-surface btn-xs" data-ak-action="${a}" data-ak-id="${esc(k.id)}">${a}</button>`).join('')}</div></div>`).join('')}<details><summary>Security activity</summary>${d.events.map(e=>`<p>${esc(new Date(e.at*1000).toLocaleString())} · ${esc(e.event)} · ${esc(e.kid.slice(0,8))}</p>`).join('')}</details>`});const send=q=>api('/api/access-keys',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(q)});
        body.querySelector('#ak-search').oninput=e=>body.querySelectorAll('[data-account-search]').forEach(x=>x.hidden=!x.dataset.accountSearch.includes(e.target.value.trim().toLowerCase())&&!matchesModerationSearch(e.target.value,x.dataset.accountName));const refreshKeys=async()=>{if(!body.isConnected)return;try{const fresh=await api('/api/access-keys');if(!body.isConnected)return;const allocation=body.querySelector('[data-key-allocation]');if(allocation&&fresh.capacity)allocation.innerHTML=allocationDetails(fresh.capacity);body.querySelector('#ak-count').textContent=fresh.active_accounts+(fresh.max_active_accounts===null?' | No cap':' of '+fresh.max_active_accounts);for(const k of fresh.keys){const pr=body.querySelector('[data-presence="'+k.id+'"]');if(pr)pr.innerHTML=presenceHTML(k.presence);const activation=body.querySelector('[data-ak-activation="'+k.id+'"]');if(activation)activation.textContent=activationLabel(k);const el=body.querySelector('[data-ak-status="'+k.id+'"]');if(el)el.textContent=(k.display||'Not registered')+' · '+(k.account_status||k.status)+' · '+k.used+'/'+(k.allowance??'Unlimited')+' logins · '+k.sessions+' sessions';}}catch(e){}};body.querySelector('#ak-refresh').onclick=()=>manageAccessKeys();const timer=setInterval(()=>{if(!body.isConnected){clearInterval(timer);return;}if(!document.hidden)refreshKeys();},15000);body.querySelector('#ak-create').onclick=async()=>{try{const expiry=body.querySelector('#ak-expiry').value;const r=await send({action:'create',preset:body.querySelector('#ak-preset').value,edit_projects:body.querySelector('#ak-preset').value!=='readonly',label:body.querySelector('#ak-label').value,allowance:body.querySelector('#ak-limit').value?Number(body.querySelector('#ak-limit').value):null,hours:Number(body.querySelector('#ak-hours').value),activation_hours:body.querySelector('#ak-activation-hours').valueAsNumber,adult:body.querySelector('#ak-adult').checked,expires:expiry?Date.parse(expiry+'T23:59:59')/1000:null,portfolios:[]});showIssuedKey(body,r.key,body.querySelector('#ak-label').value);body.querySelector('#ak-create').disabled=true;refreshKeys();}catch(e){showToast(e.message);}};body.querySelectorAll('[data-ak-action]').forEach(b=>b.onclick=async()=>{const k=d.keys.find(x=>x.id===b.dataset.akId);if(b.dataset.akAction==='settings'){const m=openModal({title:'Account settings',bodyHTML:`<div class="field"><label>Account label</label><input class="input" id="as-label" value="${esc(k.label)}"></div><div class="field"><label>Total login allowance (blank unlimited; used ${k.used})</label><input class="input" type="number" min="1" max="100000" id="as-limit" value="${k.allowance??''}"></div><div class="field"><label>Future session duration</label><input class="input" id="as-hours" type="number" min="1" max="24" step="1" value="${k.hours}" required></div>`,onSave:async()=>{try{await send({action:'settings',id:k.id,label:m.querySelector('#as-label').value,allowance:m.querySelector('#as-limit').value?Number(m.querySelector('#as-limit').value):null,hours:Number(m.querySelector('#as-hours').value)});setTimeout(()=>manageAccessKeys(),100);return true;}catch(e){showToast(e.message);return false;}}});return;}if(b.dataset.akAction==='delete'){
                const dialog=openModal({title:'Delete account',saveLabel:'Delete account',bodyHTML:'<p>This ends sign-in and schedules cleanup of owned work. We email the reason to the verified account address, when available.</p><label>Reason for closure<select class="input" data-delete-reason><option value="administrative">Administrative closure</option><option value="requested">Account holder requested closure</option><option value="sales">Confirmed sales or scam violation</option><option value="conduct">Confirmed content or conduct violation</option><option value="privacy">Confirmed privacy or credential-sharing violation</option></select></label>',onSave:async()=>{
                    try{await send({action:'delete',id:k.id,reason:dialog.querySelector('[data-delete-reason]').value});setTimeout(()=>manageAccessKeys(),100);return true;}
                    catch(e){showToast(e.message);return false;}
                }});return;
            }if(!confirm(b.dataset.akAction==='rotate'?'Reset this account login, disable its current password and issue a new access key? Active sessions end. Login usage is preserved.':b.dataset.akAction+' this key?'))return;try{const hours=b.dataset.akAction==='reactivate-key'?prompt('Replacement activation validity in hours (1–720)','24'):null;if(b.dataset.akAction==='reactivate-key'&&hours===null)return;const r=await send({action:b.dataset.akAction,id:b.dataset.akId,...(hours!==null?{activation_hours:Number(hours)}:{})});if(r.key){showIssuedKey(body,r.key,k.label);refreshKeys();return;}manageAccessKeys();}catch(e){showToast(e.message);}});}catch(e){showToast(e.message);}}
        async function waitForFirstPortfolio(){
            const cover=document.querySelector('#hub-view:not(.hidden) [data-card-cover]');
            if(!cover)return;
            const urls=[cover.dataset.cardImage,cover.querySelector('img')?.src].filter(Boolean);
            if(!urls.length)return;
            let timer;
            try{
                await Promise.race([
                    Promise.allSettled(urls.map(url=>{const img=new Image();img.src=url;return img.decode();})),
                    new Promise(resolve=>{timer=setTimeout(resolve,4500);})
                ]);
            }finally{clearTimeout(timer);}
        }
        async function loadInitialData() {
            const result = await api('/api/state');
            const parentalNotice = document.getElementById('hub-parental-notice');
            if (parentalNotice) parentalNotice.hidden = !result.parental_restricted;
            owner=result.owner; collaborator=!!result.collaborator;document.getElementById('finance-workspace')?.classList.toggle('hidden',!owner&&!result.finance);verifiedCreator=!!result.verified_creator;if(!owner&&!collaborator&&['mine','workspace','favourites'].includes(hubFilter))hubFilter='global';portfolioRoles=result.roles||{};portfolioRevisions=result.portfolio_revisions||{};editableProjects=result.editable||{};managerRole=!!result.manager;canCreateExamples=!!result.can_create_examples;document.getElementById('hub-moderation-open').classList.toggle('hidden',!owner&&!managerRole);document.getElementById('management-dashboard').classList.toggle('hidden',!owner&&!managerRole);document.body.classList.toggle('management-owner',owner);document.body.classList.toggle('management-manager',!owner&&managerRole);document.getElementById('moderation-portfolios').classList.toggle('hidden',!owner&&!managerRole);document.getElementById('platform-inbox').classList.toggle('hidden',!result.owner&&!result.manager);collaboratorEdit=!!result.edit;collaboratorProjects=result.projects||{};collaboratorName=result.display||''; csrf=result.csrf;draftRevision=result.revision;syncRevision="";pendingPublic=null;
            isLockedExport=!owner; isVisitorMode=!owner;
            hubData=result.data || {title:'Nexovia Hub',subtitle:'Projects and creative work',dark:false,portfolios:[]};
            teamBaselines.clear();
            hubData.portfolios=(hubData.portfolios || []).map(normalizeDraftPortfolio);
            appData=hubData.portfolios.find(p=>p.id===hubData.activeId)||hubData.portfolios[0]||createDefaultPortfolio('blank');
            currentView='hub';
            document.getElementById('access-login').classList.toggle('hidden',owner||collaborator);
            document.getElementById('hub-people-friends').closest('label').hidden=privatePreview&&!owner&&!collaborator;document.getElementById('access-manage').classList.toggle('hidden',!owner);document.getElementById('planned-deletions').classList.toggle('hidden',!owner);
            document.getElementById('team-notifications').classList.toggle('hidden',!owner&&!collaborator);document.getElementById('drawer-contact-quick').classList.toggle('hidden',!collaborator||owner);document.getElementById('drawer-edit').classList.toggle('hidden',!owner&&!collaborator);document.getElementById('drawer-quick-search').classList.toggle('hidden',!owner&&!collaborator);document.getElementById('team-chat-shortcut').classList.toggle('hidden',!owner&&!collaborator);document.getElementById('account-quotas').classList.toggle('hidden',!owner&&!collaborator);document.getElementById('team-limits').classList.toggle('hidden',!owner&&!collaborator);document.getElementById('creator-insights').classList.toggle('hidden',!verifiedCreator);document.getElementById('security-policy').classList.toggle('hidden',!owner);refreshIdleSchedule();
            document.getElementById('portable-portfolios').classList.add('hidden');document.getElementById('personal-workspace').classList.toggle('hidden',!owner&&!collaborator);document.getElementById('manage-external-apps').classList.toggle('hidden',!owner&&!collaborator);refreshDrawerProfile();document.getElementById('account-security').classList.toggle('hidden',!collaborator&&!owner);
            document.getElementById('online-logout').classList.toggle('hidden',!owner&&!collaborator);
            document.getElementById('online-backup').classList.toggle('hidden',!owner);
            document.getElementById('online-storage').classList.toggle('hidden',owner||!managerRole);refreshStorageIndicators();
            document.getElementById('owner-verify').classList.toggle('hidden',!owner);
            document.getElementById('online-requests').classList.toggle('hidden',!owner);
            document.getElementById('online-publish').classList.toggle('hidden',!owner&&!collaborator);
            status(owner?'Owner • draft':collaborator?collaboratorName+' • '+(managerRole?'Website Manager':verifiedCreator?'Verified Creator':'Creator'):'Public view');
            if(owner||collaborator)refreshTeamUnread(true);
            if(owner||collaborator) await refreshPortfolioMetadata();
            try{engagement=await api('/api/engagement');}catch(e){engagement={};}
            if(collaborator)chatContacts().catch(()=>{});
        }
        const teamBaselines=new Map();
        const layoutLocks=new Map();
        const sameDraftValue=(a,b)=>a===b||JSON.stringify(a)===JSON.stringify(b);
        const draftClone=value=>JSON.parse(JSON.stringify(value));
        const layoutLocked=()=>appData?.kind==='group'&&layoutLocks.get(appData.id)===true;

        function rememberTeamDraft(raw,view) {
            if(raw.kind==='group')teamBaselines.set(raw.id,{raw:draftClone(raw),view:draftClone(view)});
            return view;
        }

        function normalizeDraftPortfolio(raw) {
            return rememberTeamDraft(raw,normalizePortfolio(draftClone(raw)));
        }

        function teamDraftChanges(before,after,raw) {
            const changes=[];
            const dictionary=value=>value!==null&&typeof value==='object'&&!Array.isArray(value);
            const keyed=items=>Array.isArray(items)&&items.every(item=>dictionary(item)&&typeof item.id==='string')&&
                new Set(items.map(item=>item.id)).size===items.length;
            function compare(oldValue,newValue,expected,path) {
                if(sameDraftValue(oldValue,newValue))return;
                if(dictionary(oldValue)&&dictionary(newValue)&&dictionary(expected)){
                    for(const key of new Set([...Object.keys(oldValue),...Object.keys(newValue)])){
                        if((!path.length&&['id','kind','onlinePublic'].includes(key))||key==='__proto__')continue;
                        compare(oldValue[key],newValue[key],Object.hasOwn(expected,key)?expected[key]:undefined,[...path,key]);
                    }
                    return;
                }
                if(keyed(oldValue)&&keyed(newValue)&&keyed(expected)){
                    const oldIds=oldValue.map(item=>item.id),newIds=newValue.map(item=>item.id);
                    const retained=oldIds.filter(id=>newIds.includes(id));
                    if(sameDraftValue(retained,newIds.filter(id=>oldIds.includes(id)))){
                        for(const id of new Set([...oldIds,...newIds])){
                            const previous=oldValue.find(item=>item.id===id);
                            const item=newValue.find(item=>item.id===id);
                            const prior=expected.find(item=>item.id===id);
                            const anchor=!previous&&!prior&&item?newIds.slice(newIds.indexOf(id)+1).find(next=>retained.includes(next)):undefined;
                            if(anchor)changes.push({path:[...path,{id}],after:item,insert_before:anchor});
                            else compare(previous,item,prior,[...path,{id}]);
                        }
                        return;
                    }
                }
                changes.push({path,before:expected,after:newValue});
            }
            compare(before,after,raw,[]);
            return changes;
        }

        function applyLocalDraftChanges(raw,changes) {
            const next=draftClone(raw);
            for(const change of changes){
                const path=change.path;
                let target=next;
                for(const key of path.slice(0,-1)){
                    target=Array.isArray(target)?target.find(item=>item.id===key.id):target[key];
                }
                const key=path.at(-1),value=change.after;
                if(Array.isArray(target)){
                    const index=target.findIndex(item=>item.id===key.id);
                    if(index<0){
                        const anchor=target.findIndex(item=>item.id===change.insert_before);
                        target.splice(anchor<0?target.length:anchor,0,value);
                    }
                    else if(value===undefined)target.splice(index,1);
                    else target[index]=value;
                }else if(value===undefined)delete target[key];
                else target[key]=value;
            }
            return next;
        }

        const canRefreshTeam=()=>!dirty&&!pendingSaves&&!creationBusy&&!openingTeamProject&&!workspaceEditing&&
            !portfolioTransitionRunning&&document.getElementById('modal-overlay').classList.contains('hidden')&&
            !document.querySelector('.layout-stage.editing')&&
            !document.activeElement?.matches('input,textarea,select,[contenteditable="true"]');

        async function syncTeamDraft() {
            if(currentView!=='editor'||publicViewing||appData?.kind!=='group'||!(owner||portfolioRoles[appData.id]))return;
            const source=appData,generation=saveGeneration;
            refreshTeamCapacity(source.id);
            const query=canRefreshTeam()?{revision:portfolioRevisions[source.id]||''}:{status:'1'};
            const result=await api('/api/team-draft?'+new URLSearchParams({portfolio:source.id,...query}));
            if(appData!==source||currentView!=='editor')return;
            const lockChanged=Boolean(layoutLocks.get(source.id))!==result.layout_locked;
            layoutLocks.set(source.id,result.layout_locked);
            if(result.portfolio&&generation===saveGeneration&&canRefreshTeam()){
                Object.assign(source,normalizeDraftPortfolio(result.portfolio));
                portfolioRevisions[source.id]=result.revision;
                renderAll();
            }else if(lockChanged){
                if(document.querySelector('.layout-stage.editing'))renderAll();
                else renderSidebar();
            }
        }

        async function saveTeamDraft(target,snapshot) {
            const baseline=teamBaselines.get(target);
            const changes=teamDraftChanges(baseline.view,snapshot,baseline.raw);
            if(!changes.length)return;
            const saved=await api('/api/own-portfolio',{method:'PUT',headers:{'Content-Type':'application/json'},
                body:JSON.stringify({portfolio:target,changes})});
            const current=hubData.portfolios.find(p=>p.id===target);
            teamBaselines.set(target,{view:snapshot,raw:applyLocalDraftChanges(baseline.raw,changes)});
            if(current&&sameDraftValue(current,snapshot)&&
                document.getElementById('modal-overlay').classList.contains('hidden')&&!workspaceEditing){
                Object.assign(current,normalizeDraftPortfolio(saved.portfolio));
                portfolioRevisions[target]=saved.revision;
                if(current===appData)renderAll();
            }
            if(draftRevision===saved.previous_draft_revision)draftRevision=saved.draft_revision;
        }

        function canEditPortfolio(){return !isVisitorMode&&hubData.portfolios.includes(appData)&&(owner||(collaborator&&portfolioRoles[appData.id]==='Admin'));}
        function saveData() {
            if (publicViewing||(!owner&&!collaborator) || isVisitorMode || !hubData.portfolios.includes(appData)) return;
            if(collaborator&&portfolioRoles[appData.id]!=='Admin')return;
            hubData.activeId=appData.id; saveGeneration++; dirty=true; status('Unsaved draft');
            clearTimeout(saveTimer); saveTimer=setTimeout(flushSave,350);
        }
        function flushSave() {
            clearTimeout(saveTimer);
            if (!dirty) return saveQueue;
            const target=appData.id;const snapshot=JSON.stringify(appData);const body=JSON.stringify(hubData); dirty=false;pendingSaves++;saveGeneration++;
            saveQueue=saveQueue.catch(()=>{}).then(async()=>{
                try { if(teamBaselines.has(target)){await saveTeamDraft(target,JSON.parse(snapshot));status(dirty?'Unsaved draft':'Draft saved');return;} if(collaborator){scopedSaveBusy=true;const saved=await api('/api/own-portfolio',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({portfolio:JSON.parse(snapshot),revision:portfolioRevisions[target]||'new'})});portfolioRevisions[target]=saved.revision;status('Draft saved');return;} const saved=await api('/api/draft',{method:'PUT',headers:{'Content-Type':'application/json','X-Draft-Revision':draftRevision},body}); draftRevision=saved.revision; if(saved.metadata){portfolioMeta=saved.metadata;refreshMetadataLabels();} status(dirty?'Unsaved draft':'Draft saved'); }
                catch(e) {dirty=true;status(e.message);document.getElementById('draft-recovery').classList.remove('hidden');if(e.message.startsWith('Draft changed elsewhere')){showToast('Conflict: download your local draft before refreshing');document.getElementById('draft-recovery').classList.remove('hidden');}throw e;}finally{scopedSaveBusy=false;pendingSaves--;saveGeneration++;}
            });
            saveQueue.catch(()=>{}); return saveQueue;
        }
        window.addEventListener('beforeunload',e=>{if(dirty||pendingSaves||creationBusy||(collaborator&&document.getElementById('cp-title')&&!document.getElementById('modal-overlay').classList.contains('hidden'))){e.preventDefault();e.returnValue='';}});
        document.getElementById('moderation-portfolios').onclick=()=>openModerationPortfolios();
        async function openModerationPortfolios(all=true,query="",limitsOnly=false){try{const d=await api('/api/moderation-portfolios'+(limitsOnly?'?team_limits=1':''));const b=openModal({title:limitsOnly?'Team limit requests':'Portfolio moderation',wide:true,bodyHTML:`<p>Opening a draft for review does not publish it.</p><p><a class="btn btn-surface" href="/management/browsing-portfolios">Review browsing portfolios</a></p><label><input type="checkbox" id="mod-all" ${all?'checked':''}> Include published portfolios</label><label>Search title, portfolio ID, account name or User ID<input class="input" id="mod-search" autocomplete="off" value="${esc(query)}"></label><p id="mod-count" aria-live="polite"></p>${d.portfolios.map(p=>`<div class="card" data-mod-row="${esc(p.id)}"><strong>${esc(p.title)}</strong><p>${p.report_count||0} unique pending reporters${p.flagged?' · Priority review':''}${p.protected?' · Protected case':''}</p><p>${esc(p.creator)}${p.username?` · @${esc(p.username)}`:""}${p.legacy?' · Legacy / missing owner':''} · ${p.kind==='group'?'Team':'Portfolio'} · ${p.published?'Published':'Private / unpublished'}</p><p style="overflow-wrap:anywhere;font-size:12px">Portfolio ID: ${esc(p.id)}<br>User ID: ${esc(p.creator_id||'')}</p><button class="btn btn-surface" data-mod-pf="${esc(p.id)}">Review draft</button></div>`).join('')||'<p>No matching portfolios.</p>'}`});const filter=()=>{query=b.querySelector('#mod-search').value;all=b.querySelector('#mod-all').checked;const terms=query.toLowerCase().trim().split(/\s+/).filter(Boolean);let count=0;const byId=new Map(d.portfolios.map(p=>[p.id,p]));b.querySelectorAll('[data-mod-row]').forEach(el=>{const p=byId.get(el.dataset.modRow);const text=[p.title,p.id,p.creator,p.creator_id,p.username].join(' ').toLowerCase();const visible=(all||!p.published)&&matchesModerationSearch(terms.join(' '),text);el.hidden=!visible;el.style.display=visible?'':'none';if(visible)count++;});b.querySelector('#mod-count').textContent=count+' matching portfolios';};b.querySelector('#mod-all').onchange=filter;b.querySelector('#mod-search').oninput=filter;filter();b.querySelectorAll('[data-mod-pf]').forEach(x=>x.onclick=async()=>{try{const r=await api('/api/moderation-portfolios?portfolio='+encodeURIComponent(x.dataset.modPf));const p=r.portfolio;const refs=new Set();function walk(v){if(typeof v==='string'&&/^\/media\/[a-z]+\/[a-f0-9]{40}\.[a-z0-9]+$/.test(v))refs.add(v);else if(v&&typeof v==='object')Object.values(v).forEach(walk);}walk(p);const body=openModal({title:p.banner?.title||'Portfolio review',wide:true,bodyHTML:`<p>${r.published?'Published (reviewing saved draft)':'Private / unpublished'}</p><p>${esc(p.banner?.subtitle||'')}</p><p>${r.report_count||0} unique pending reporters${r.flagged?' · Priority review':''}${r.protected?' · Protected case':''}</p>${r.team_capacity?'<button class="btn btn-surface" id="mod-team-limit">Edit team member limit</button>':''}${r.can_protect?`<button class="btn btn-surface" id="mod-protection">${r.protected?'Remove protection':'Apply protection'}</button>`:''}${(p.projects||[]).map(q=>`<div class="card"><strong>${esc(q.title)}</strong><p style="white-space:pre-wrap">${esc(q.description||'')}</p></div>`).join('')}<details><summary>Full saved draft</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(JSON.stringify(p,null,2))}</pre></details><details><summary>Referenced media (${refs.size})</summary>${[...refs].map(u=>`<p><a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(u)}</a></p>`).join('')}</details>${r.can_remove?'<button class="btn btn-surface" style="color:#b84b4b" id="mod-remove">Remove portfolio for moderation</button>':''}${r.can_force?'<button class="btn btn-surface" style="color:#b84b4b" id="mod-force">Owner override — Force delete</button>':''}<button class="btn btn-surface" id="mod-back">Back to list</button>`});const capacityEdit=body.querySelector('#mod-team-limit');if(capacityEdit)capacityEdit.onclick=()=>editModerationTeamLimit(p.id);const protection=body.querySelector('#mod-protection');if(protection)protection.onclick=()=>{const dialog=openModal({title:r.protected?'Remove protection':'Apply protection',bodyHTML:'<label>Private reason<textarea class="textarea" id="protection-reason" maxlength="1000"></textarea></label><p>Protection does not prevent legitimate manual moderation.</p>',saveLabel:'Save protection',onSave:async()=>{const reason=dialog.querySelector('#protection-reason').value.trim();if(!reason){showToast('Enter a reason');return false;}try{await api('/api/platform',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'protection',portfolio:p.id,enabled:!r.protected,reason})});await refreshDiscovery();await openModerationPortfolios(all,query);return false;}catch(e){showToast(e.message);return false;}}});};const remove=body.querySelector('#mod-remove');if(remove)remove.onclick=()=>{const dialog=openModal({title:'Moderation removal',bodyHTML:`<p>Remove <strong>${esc(p.banner?.title||'Portfolio')}</strong> from draft and public access. A private quarantine copy is retained.</p><label>Reason<textarea class="textarea" id="mr-reason" maxlength="1000"></textarea></label><label>Type DELETE to confirm<input class="input" id="mr-confirm" autocomplete="off"></label>`,saveLabel:'Remove portfolio',onSave:async()=>{const reason=dialog.querySelector('#mr-reason').value.trim(),confirm=dialog.querySelector('#mr-confirm').value;if(!reason||confirm!=='DELETE'){showToast('Enter a reason and type DELETE');return false;}try{await api('/api/moderation-portfolios',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({portfolio:p.id,revision:r.revision,reason,confirm})});showToast('Portfolio removed and quarantined');await openModerationPortfolios(all,query);return false;}catch(e){showToast(e.message);return false;}}});};const force=body.querySelector('#mod-force');if(force)force.onclick=()=>{const dialog=openModal({title:'Owner override',bodyHTML:`<p>Remove the latest saved version of this portfolio without creator approval, even if it changed after review. A private quarantine copy is retained.</p><label>Reason<textarea class="textarea" id="force-reason" maxlength="1000"></textarea></label><label>Type FORCE DELETE<input class="input" id="force-confirm" autocomplete="off"></label>`,saveLabel:'Force delete',onSave:async()=>{const reason=dialog.querySelector('#force-reason').value.trim(),confirm=dialog.querySelector('#force-confirm').value;if(!reason||confirm!=='FORCE DELETE'){showToast('Enter a reason and type FORCE DELETE');return false;}try{await api('/api/moderation-portfolios',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({portfolio:p.id,force:true,reason,confirm})});await loadInitialData();await refreshDiscovery();setView('hub');showToast('Portfolio force removed');await openModerationPortfolios(all,query);return false;}catch(e){showToast(e.message);return false;}}});};body.querySelector('#mod-back').onclick=()=>openModerationPortfolios(all,query,limitsOnly);}catch(e){showToast(e.message);}});}catch(e){showToast(e.message);}}
        let publicationSaveBusy=false;
        async function savePublishedPortfolio(pid){if(publicationSaveBusy)return;publicationSaveBusy=true;const button=document.getElementById('editor-publish');button.disabled=true;try{await flushSave();const generation=saveGeneration;const d=await api('/api/my-publication');const p=d.portfolios.find(x=>x.id===pid);if(!p||!p.published)throw Error('Portfolio is no longer published or you are not its owner');if(dirty||pendingSaves||generation!==saveGeneration)throw Error('Changes are still being saved; try again');const r=await api('/api/my-publication',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({portfolio:pid,action:'save',revision:p.revision})});portfolioRevisions[pid]=r.revision;draftRevision=r.draft_revision;showToast('Published changes saved');}catch(e){showToast(e.message);}finally{publicationSaveBusy=false;button.disabled=false;}}
        const publicationAudiences={public:'Everyone on Discover',unlisted:'Anyone with the link',members:'Team members only',private:'Private'};
        const publishLabels={public:'Publish globally',unlisted:'Publish by link',members:'Publish for team',private:'Save private snapshot'};
        function publicationAudiencePicker(portfolio,preferred){
            const resume=portfolio.template==='resume';
            const options=resume?['','public','unlisted','private']:
                portfolio.kind==='group'?['public','members','private']:['public','unlisted','private'];
            const current=options.includes(portfolio.visibility)?portfolio.visibility:'private';
            const selected=resume?portfolio.resume_audience||'':
                options.includes(preferred)?preferred:(portfolio.published?current:'public');
            const pilot=ftcPilot&&portfolio.template==='ftc-team';
            const labels=resume?{'':'Choose an audience',public:'Public · anyone can find it',
                unlisted:'Invite only · anyone with your sharing link',private:'Private snapshot'}:pilot?{...publicationAudiences,public:'Verified FTC network · coach review'}:publicationAudiences;
            return `${pilot?'<p>Only the team summary goes to the coach. Public sharing needs a separate request in FTC pilot.</p>':''}<label class="field">Who can see it?
                <select class="input" data-mp-audience="${esc(portfolio.id)}">${options.map(mode=>`<option value="${mode}" ${mode===selected?'selected':''}>${labels[mode]}</option>`).join('')}</select>
            </label>`;
        }

        function publicationRecentChoice(portfolio){
            return `<div data-mp-recent-row="${esc(portfolio.id)}">
                <label class="toggle-row">
                    <span>Show in Recently added <small>Available for public work. Republishing keeps its original date.</small></span>
                    <input type="checkbox" data-mp-recent="${esc(portfolio.id)}" ${portfolio.recent_opt_in?'checked':''}>
                </label>
                ${portfolio.published&&portfolio.visibility==='public'?'<button class="btn btn-surface btn-xs" data-mp-save-recent type="button">Save Recently added setting</button>':''}
            </div>`;
        }

        function publicationSectionPicker(portfolio, labels, groups){
            return `<details class="publication-sections"${portfolio.sections.length?' open':''}>
                <summary>Discover sections</summary>
                <p>Choose categories or topics for this portfolio. Leave all clear to use its content identity automatically. Only globally published work appears in Discover.</p>
                ${Object.entries(groups).map(([parent,topics])=>`<fieldset><legend>${esc(labels[parent])}</legend>
                    ${[[parent,'Entire category'],...Object.entries(topics)].map(([key,label])=>`<label class="toggle-row"><input type="checkbox" data-mp-section="${esc(portfolio.id)}" value="${esc(key)}" ${portfolio.sections.includes(key)?'checked':''}>${esc(label)}</label>`).join('')}
                </fieldset>`).join('')}
            </details>`;
        }

        async function myPublication(onlyId="", afterPublish=null, preferredAudience=null){if(typeof onlyId!=="string")onlyId="";try{await flushSave();const d=await api('/api/my-publication');if(onlyId){d.portfolios=d.portfolios.filter(p=>p.id===onlyId);if(!d.portfolios.length){showToast('Only the portfolio owner can publish');return;}}const b=openModal({title:onlyId?(d.portfolios[0].published?'Publishing & visibility':'Publish portfolio'):'My publication manager',wide:true,bodyHTML:`${onlyId?'':`<p>${d.portfolios.filter(p=>p.published).length} published / ${d.portfolios.length} owned</p>`}<button class="btn btn-surface" id="mp-unpublish-all" ${d.portfolios.some(p=>p.published)?'':'disabled'}>Unpublish all my portfolios & teams</button>${d.portfolios.map(p=>`<div class="card"><strong>${esc(p.title)}</strong>${!p.published&&!p.offline_at?` <button class="btn btn-surface btn-xs" style="color:#b84b4b" data-mp-delete="${esc(p.id)}">Delete draft</button>`:''}<p>${p.published?'Published · '+esc(publicationAudiences[p.visibility]||'Private'):p.offline_at?'Offline · draft retained':'Draft'}</p>${offlineMarkup(p.offline_at)}${p.protected?'<p role="status">Protected against report abuse. Editing ends this protection and sends the portfolio for review. Automated holds can then apply again.</p>':''}${p.safety_review?'<p role="status">Public access is paused while this portfolio is reviewed.</p>':''}${publicationAudiencePicker(p,preferredAudience)}${publicationRecentChoice(p)}${publicationSectionPicker(p,d.focus,d.interest_groups)}<div class="publication-focus"><p role="status" class="${p.focus.eligible?'':'focus-issue'}"><strong>${p.focus.eligible?'Eligible to publish':'Preference mismatch'}</strong>${p.focus.issues.map(issue=>`<br>${esc(issue)}`).join('')}</p><label>Content identity <select class="input" data-mp-identity="${esc(p.id)}">${Object.entries(d.focus).map(([key,label])=>`<option value="${esc(key)}" ${p.focus.identity===key?'selected':''}>${esc(label)}</option>`).join('')}</select></label><div><button type="button" class="btn btn-surface" data-mp-save-identity="${esc(p.id)}">Save identity</button> <button type="button" class="btn btn-surface" data-open-mp-draft="${esc(p.id)}">Open draft</button></div></div>${p.projects.length?'<p>Choose projects to include</p>':''}${p.projects.map(x=>`<label class="toggle-row">${esc(x.title)} · ${x.published?'Published':'Private'}<input type="checkbox" data-mp-pf="${esc(p.id)}" data-mp-project="${esc(x.id)}" ${x.published?'checked':''}></label>`).join('')}<p class="muted">${p.commission_review==='pending'?'Commission offer pending review':p.commission_review==='declined'?'Commission offer declined':p.commission_review==='approved'?'Commission offer approved':''}</p><button class="btn btn-primary" data-mp-publish="${esc(p.id)}" ${p.focus.eligible&&!p.safety_review?'':'disabled'}>Publish</button>${p.published?`<button class="btn btn-surface" data-mp-unpublish="${esc(p.id)}">Unpublish</button>`:''}</div>`).join('')||'<p>No owned portfolios yet.</p>'}${owner?'<button class="btn btn-surface" id="mp-emergency">Global emergency unpublish</button>':''}`});const run=async(pid,action)=>{const p=d.portfolios.find(x=>x.id===pid);const audience=[...b.querySelectorAll('[data-mp-audience]')].find(input=>input.dataset.mpAudience===pid).value;const recent=[...b.querySelectorAll('[data-mp-recent]')].find(input=>input.dataset.mpRecent===pid);if(action==='publish'&&!audience)return;if(!confirm((action==='publish'?(ftcPilot&&p.template==='ftc-team'&&audience==='public'?'Submit for coach review':publishLabels[audience]):'Unpublish')+' “'+p.title+'”?'))return;try{const selected=[...b.querySelectorAll('[data-mp-project]:checked')].filter(x=>x.dataset.mpPf===pid).map(x=>x.dataset.mpProject);const r=await api('/api/my-publication',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({portfolio:pid,action,projects:selected,revision:p.revision,...(action==='publish'?{visibility:audience,...(audience==='public'?{recent_opt_in:recent.checked}:{}),sections:[...b.querySelectorAll('[data-mp-section]:checked')].filter(input=>input.dataset.mpSection===pid).map(input=>input.value)}:{})})});portfolioRevisions[pid]=r.revision;draftRevision=r.draft_revision;const local=hubData.portfolios.find(x=>x.id===pid);if(local){local.onlinePublic=action==='publish';if(action==='publish'){local.discoverySections=r.sections;if(local.template==='resume'&&audience!=='private')local.resumeAudience=audience;}local.projects.forEach(x=>x.onlinePublic=action==='publish'&&selected.includes(x.id));}if(r.visibility)visibilityModes[pid]=r.visibility;await refreshDiscovery().catch(()=>{});showToast(r.commission_review==='pending'?'Saved. Your commission offer is pending review.':action==='unpublish'?'Unpublished':ftcPilot&&d.portfolios.some(p=>p.id===pid&&p.template==='ftc-team')?'Summary submitted for FTC network review. Public sharing is separate.':audience==='public'?'Published globally':audience==='private'?'Private snapshot saved':'Published');if(currentView==='hub')renderHub();else if(appData.id===pid)renderAll();if(action==='publish'&&afterPublish){closeModal();await afterPublish();}else await myPublication(onlyId,afterPublish);}catch(e){showToast(e.message);}};b.querySelectorAll('[data-open-mp-draft]').forEach(button=>button.onclick=()=>openPortfolioReference(button.dataset.openMpDraft,true));b.querySelectorAll('[data-mp-save-identity]').forEach(button=>button.onclick=async()=>{const p=d.portfolios.find(x=>x.id===button.dataset.mpSaveIdentity);const select=[...b.querySelectorAll('[data-mp-identity]')].find(input=>input.dataset.mpIdentity===p.id);try{const result=await api('/api/my-publication',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({portfolio:p.id,action:'identity',revision:p.revision,focus:select.value})});const local=hubData.portfolios.find(x=>x.id===p.id);if(local)local.contentFocus=result.focus.identity;portfolioRevisions[p.id]=result.revision;draftRevision=result.draft_revision;myPublication(onlyId,afterPublish,preferredAudience);}catch(error){showToast(error.message);}});b.querySelectorAll('[data-mp-delete]').forEach(x=>x.onclick=()=>deleteOwnedPortfolio(x.dataset.mpDelete,true));b.querySelectorAll('[data-mp-publish]').forEach(button=>{
                const audience=[...b.querySelectorAll('[data-mp-audience]')].find(input=>input.dataset.mpAudience===button.dataset.mpPublish);
                const recentRow=[...b.querySelectorAll('[data-mp-recent-row]')].find(row=>row.dataset.mpRecentRow===button.dataset.mpPublish);
                const update=()=>{
                    const pilot=ftcPilot&&d.portfolios.some(p=>p.id===button.dataset.mpPublish&&p.template==='ftc-team');
                    button.textContent=pilot&&audience.value==='public'?'Submit for coach review':publishLabels[audience.value]||'Choose an audience';
                    button.disabled=!audience.value||button.dataset.publishBlocked==='true';
                    recentRow.hidden=pilot||audience.value!=='public';
                    if(pilot)recentRow.querySelector('input').checked=false;
                    recentRow.querySelector('input').disabled=recentRow.hidden;
                };
                button.dataset.publishBlocked=String(button.disabled);
                const saveRecent=recentRow.querySelector('[data-mp-save-recent]');
                if(saveRecent)saveRecent.onclick=async()=>{
                    const p=d.portfolios.find(item=>item.id===button.dataset.mpPublish);
                    const checkbox=recentRow.querySelector('input');
                    saveRecent.disabled=true;
                    try{
                        const result=await api('/api/my-publication',{method:'POST',headers:{'Content-Type':'application/json'},
                            body:JSON.stringify({portfolio:p.id,revision:p.revision,action:'recent-setting',recent_opt_in:checkbox.checked})});
                        p.recent_opt_in=result.recent_opt_in;
                        await refreshDiscovery().catch(()=>{});
                        showToast('Recently added setting saved');
                    }catch(error){showToast(error.message);}
                    finally{saveRecent.disabled=false;}
                };
                audience.addEventListener('change',update);update();
                button.onclick=()=>run(button.dataset.mpPublish,'publish');
            });b.querySelectorAll('[data-mp-unpublish]').forEach(x=>x.onclick=()=>run(x.dataset.mpUnpublish,'unpublish'));b.querySelector('#mp-unpublish-all').onclick=async()=>{if(!confirm('Unpublish all your portfolios and teams? Drafts will be preserved.'))return;try{const r=await api('/api/my-publication',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'unpublish_all'})});draftRevision=r.draft_revision;Object.assign(portfolioRevisions,r.revisions);for(const p of hubData.portfolios)if(Object.prototype.hasOwnProperty.call(r.revisions,p.id)){p.onlinePublic=false;for(const x of p.projects)x.onlinePublic=false;}if(currentView==='hub')renderHub();showToast('All owned portfolios unpublished');myPublication();}catch(e){showToast(e.message);}};const emergency=b.querySelector('#mp-emergency');if(emergency)emergency.onclick=()=>publishOnline();if(onlyId){b.querySelector('#mp-unpublish-all').hidden=true;if(emergency)emergency.hidden=true;}}catch(e){showToast(e.message);}}
        async function publishOnline() {
            if (!owner) return;
            try {
                await flushSave();
                const pub=await api('/api/publication');
                const live=new Map(pub.portfolios.map(p=>[p.id,p]));
                const date=v=>v?esc(new Date(v).toLocaleString()):'Unknown / not recorded';
                const actions=[];
                const removeButton=(scope,p,j)=>{const i=actions.push({scope,portfolio:p?.id,project:j?.id})-1;return `<button type="button" class="btn btn-surface" data-unpublish="${i}">Unpublish ${scope}</button>`;};
                const rows=hubData.portfolios.map(p=>{
                    const current=live.get(p.id); const js=new Set((current?.projects||[]).map(j=>j.id));
                    return `<div class="field"><label><input type="checkbox" data-publish-pf="${esc(p.id)}" ${current?'checked':''}> ${esc(p.banner.title)} — ${current?'Published':'Private'}</label>${current?removeButton('portfolio',p):''}${p.projects.map(j=>`<div style="padding-left:20px"><label><input type="checkbox" data-publish-project="${esc(j.id)}" data-parent="${esc(p.id)}" ${js.has(j.id)?'checked':''}> ${esc(j.title)} — ${js.has(j.id)?'Published':'Private'}</label>${js.has(j.id)?removeButton('project',p,j):''}</div>`).join('')}</div>`;
                }).join('');
                const removed=pub.portfolios.map(p=>{
                    const draft=hubData.portfolios.find(x=>x.id===p.id);
                    if(!draft) return `<p>${esc(p.title)} — Published (not in draft) ${removeButton('portfolio',p)}</p>`;
                    return p.projects.filter(j=>!draft.projects.some(x=>x.id===j.id)).map(j=>`<p>${esc(j.title)} — Published (not in draft) ${removeButton('project',p,j)}</p>`).join('');
                }).join('');
                const body=openModal({title:'Global emergency unpublish',wide:true,bodyHTML:`<p>Last publication: ${date(pub.published_at)}<br>Last public change: ${date(pub.updated_at)}</p><p>${pub.pending?'Draft changes may not be published yet.':'Saved draft matches last publication.'}</p><p>Emergency controls remove existing public content. Use My publication manager to publish your own portfolios.</p>${rows}${removed}${pub.portfolios.length?removeButton('all'):''}`,saveLabel:'Publish now',onSave:null,unusedSave:async()=>{
                    const ids=new Set([...body.querySelectorAll('[data-publish-pf]:checked')].map(e=>e.dataset.publishPf));
                    const projects=[...body.querySelectorAll('[data-publish-project]:checked')];
                    hubData.portfolios.forEach(p=>{p.onlinePublic=ids.has(p.id);p.projects.forEach(j=>j.onlinePublic=projects.some(e=>e.dataset.parent===p.id&&e.dataset.publishProject===j.id));});
                    dirty=true; await flushSave(); await api('/api/publish',{method:'POST'}); await refreshPortfolioMetadata(); status('Published'); showToast('Public site updated');
                }});
                body.querySelectorAll('[data-unpublish]').forEach(btn=>btn.onclick=async()=>{
                    const action=actions[Number(btn.dataset.unpublish)];
                    if(!confirm('Unpublish '+action.scope+'? Your private draft and media will remain.')) return;
                    btn.disabled=true;
                    try {
                        await flushSave(); const unpublished=await api('/api/unpublish',{method:'POST',headers:{'Content-Type':'application/json','X-Draft-Revision':draftRevision},body:JSON.stringify(action)});draftRevision=unpublished.revision;
                        hubData.portfolios.forEach(p=>{if(action.scope==='all'||(action.scope==='portfolio'&&p.id===action.portfolio))p.onlinePublic=false;if(action.scope==='project'&&p.id===action.portfolio)p.projects.forEach(j=>{if(j.id===action.project)j.onlinePublic=false;});});
                        await refreshPortfolioMetadata(); status('Public access removed'); showToast('Unpublished'); closeModal(); await publishOnline();
                    }catch(e){showToast(e.message);btn.disabled=false;}
                });
            }catch(e){showToast(e.message);}
        }

        /* ================= THEME & MODE ================= */
        const BLEND_CSS_PROPS = [
            '--bg', '--bg-image', '--sidebar-bg', '--modal-bg',
            '--surface', '--surface-alt', '--surface-hover',
            '--text', '--text-muted', '--border', '--border-strong',
            '--accent', '--accent-2', '--accent-soft', '--accent-text', '--accent-outline',
            '--banner-grad', '--banner-text'
        ];

        function parseHex(hex) {
            let h = String(hex || '#C85A32').replace('#', '').trim();
            if (h.length === 3) h = h.split('').map(c => c + c).join('');
            if (!/^[0-9a-fA-F]{6}$/.test(h)) return { r: 200, g: 90, b: 50 };
            return {
                r: parseInt(h.slice(0, 2), 16),
                g: parseInt(h.slice(2, 4), 16),
                b: parseInt(h.slice(4, 6), 16)
            };
        }

        function rgbToHex(c) {
            const cl = v => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, '0');
            return '#' + cl(c.r) + cl(c.g) + cl(c.b);
        }

        function mixRgb(a, b, ratio) {
            return {
                r: a.r + (b.r - a.r) * ratio,
                g: a.g + (b.g - a.g) * ratio,
                b: a.b + (b.b - a.b) * ratio
            };
        }

        function rgbLum(c) {
            return (0.299 * c.r + 0.587 * c.g + 0.114 * c.b) / 255;
        }

        function rgbaStr(c, alpha) {
            return `rgba(${Math.round(c.r)}, ${Math.round(c.g)}, ${Math.round(c.b)}, ${alpha})`;
        }

        function applyTheme() {
            const isHub = currentView === 'hub';
            const s = appData.settings || {};
            const mode = ['blend', 'light', 'dark'].includes(s.themeMode) ? s.themeMode : (s.dark ? 'dark' : 'blend');
            const r = document.documentElement.style;

            // Always reset custom properties first so Hub stays strictly neutral Light/Beige or Dark
            BLEND_CSS_PROPS.forEach(prop => r.removeProperty(prop));

            document.body.classList.toggle('hub-active', isHub);
            const pane=document.getElementById('main-pane');
            pane.dataset.creationTheme=isHub?'':portfolioArtwork(appData.template);
            pane.dataset.fontPreset=isHub?'default':s.fontPreset||'default';
            document.getElementById('portfolio-font').value=pane.dataset.fontPreset;
            const background=!isHub && /^\/media\/image\/[a-f0-9]{40}\.(?:jpe?g|png|gif|webp)$/.test(s.backgroundImage||'')?s.backgroundImage:'';
            pane.classList.toggle('has-portfolio-background',!!background);
            if(background)pane.style.setProperty('--portfolio-photo','url("'+background+'")');
            else pane.style.removeProperty('--portfolio-photo');
            document.getElementById('portfolio-background-clear').hidden=!background;
            document.body.classList.toggle('compact', !isHub && !!s.compact);
            document.body.classList.toggle('visitor-mode', !!isVisitorMode);
            document.body.classList.toggle('locked-export', !!isLockedExport && !!isVisitorMode);

            if (isHub) {
                hubData.dark = window.NexoviaTheme.current() === 'dark';
                document.body.classList.toggle('theme-dark', !!hubData.dark);
            } else {
                const c1 = s.color1 || '#C85A32';
                const c2 = s.color2 || '#3A6B7C';
                const rgb1 = parseHex(c1);
                const rgb2 = parseHex(c2);
                const mid = mixRgb(rgb1, rgb2, 0.5);
                const avgLum = rgbLum(mid);

                if (mode === 'blend') {
                    // Full 2-Color Auto-Blend: automatically adapts light/dark contrast from Kleur 1 & Kleur 2
                    const isLightBlend = avgLum >= 0.54;
                    document.body.classList.toggle('theme-dark', !isLightBlend);

                    if (isLightBlend) {
                        const white = { r: 255, g: 255, b: 255 };
                        const ink = { r: 26, g: 22, b: 19 };
                        const bg1 = mixRgb(rgb1, white, 0.52);
                        const bg2 = mixRgb(rgb2, white, 0.54);
                        const sb1 = mixRgb(rgb1, white, 0.76);
                        const sb2 = mixRgb(rgb2, white, 0.78);
                        const acc = rgbLum(rgb1) > 0.62 ? mixRgb(rgb1, ink, 0.42) : rgb1;

                        r.setProperty('--bg', rgbToHex(bg1));
                        r.setProperty('--bg-image', `linear-gradient(145deg, ${rgbToHex(bg1)} 0%, ${rgbToHex(bg2)} 100%)`);
                        r.setProperty('--sidebar-bg', `linear-gradient(180deg, ${rgbaStr(sb1, 0.96)} 0%, ${rgbaStr(sb2, 0.96)} 100%)`);
                        r.setProperty('--modal-bg', rgbToHex(mixRgb(mid, white, 0.92)));
                        r.setProperty('--surface', 'rgba(255, 255, 255, 0.80)');
                        r.setProperty('--surface-alt', rgbaStr(mixRgb(mid, white, 0.80), 0.90));
                        r.setProperty('--surface-hover', rgbaStr(mixRgb(mid, white, 0.68), 0.94));
                        r.setProperty('--text', '#1D1A17');
                        r.setProperty('--text-muted', 'rgba(29, 26, 23, 0.68)');
                        r.setProperty('--border', rgbaStr(mixRgb(mid, ink, 0.55), 0.14));
                        r.setProperty('--border-strong', rgbaStr(mixRgb(mid, ink, 0.55), 0.25));
                        r.setProperty('--accent', rgbToHex(acc));
                        r.setProperty('--accent-2', c2);
                        r.setProperty('--accent-soft', rgbaStr(acc, 0.15));
                        r.setProperty('--accent-text', window.PortfolioUI.colorContrast(rgbToHex(acc)).ink);
                    } else {
                        const night = { r: 14, g: 14, b: 18 };
                        const white = { r: 255, g: 255, b: 255 };
                        const bg1 = mixRgb(rgb1, night, 0.54);
                        const bg2 = mixRgb(rgb2, night, 0.58);
                        const sb1 = mixRgb(rgb1, night, 0.70);
                        const sb2 = mixRgb(rgb2, night, 0.74);
                        const acc = rgbLum(rgb1) < 0.24 ? mixRgb(rgb1, white, 0.36) : rgb1;

                        r.setProperty('--bg', rgbToHex(bg1));
                        r.setProperty('--bg-image', `linear-gradient(145deg, ${rgbToHex(bg1)} 0%, ${rgbToHex(bg2)} 100%)`);
                        r.setProperty('--sidebar-bg', `linear-gradient(180deg, ${rgbaStr(sb1, 0.96)} 0%, ${rgbaStr(sb2, 0.96)} 100%)`);
                        r.setProperty('--modal-bg', rgbToHex(mixRgb(mid, { r: 22, g: 22, b: 27 }, 0.84)));
                        r.setProperty('--surface', rgbaStr(mixRgb(mid, { r: 20, g: 20, b: 25 }, 0.72), 0.84));
                        r.setProperty('--surface-alt', rgbaStr(mixRgb(mid, { r: 32, g: 32, b: 39 }, 0.66), 0.88));
                        r.setProperty('--surface-hover', rgbaStr(mixRgb(mid, { r: 44, g: 44, b: 54 }, 0.60), 0.92));
                        r.setProperty('--text', '#F5F2EC');
                        r.setProperty('--text-muted', 'rgba(245, 242, 236, 0.74)');
                        r.setProperty('--border', 'rgba(255, 255, 255, 0.12)');
                        r.setProperty('--border-strong', 'rgba(255, 255, 255, 0.22)');
                        r.setProperty('--accent', rgbToHex(acc));
                        r.setProperty('--accent-2', c2);
                        r.setProperty('--accent-soft', rgbaStr(acc, 0.22));
                        r.setProperty('--accent-text', window.PortfolioUI.colorContrast(rgbToHex(acc)).ink);
                    }
                    r.setProperty('--banner-grad', `linear-gradient(135deg, ${c1} 0%, ${c2} 100%)`);
                    r.setProperty('--banner-text', '#ffffff');
                } else {
                    const isDark = mode === 'dark';
                    document.body.classList.toggle('theme-dark', isDark);
                    r.setProperty('--accent', c1);
                    r.setProperty('--accent-2', c2);
                    r.setProperty('--accent-soft', rgbaStr(rgb1, isDark ? 0.22 : 0.12));
                    r.setProperty('--accent-text', window.PortfolioUI.colorContrast(c1).ink);
                    r.setProperty('--banner-grad', `linear-gradient(135deg, ${c1} 0%, ${c2} 100%)`);
                    r.setProperty('--banner-text', '#ffffff');
                }
            }

            const accent=r.getPropertyValue('--accent');
            if(accent)r.setProperty('--accent-outline',window.PortfolioUI.colorContrast(accent).halo);
            const hubThemeBtn = document.getElementById('btn-hub-theme');
            if (hubThemeBtn) {
                const homeTheme=document.getElementById('home-theme');
                window.NexoviaTheme.paint(homeTheme, hubData.dark);
                window.NexoviaTheme.paint(hubThemeBtn, hubData.dark);
            }

            document.querySelectorAll('#theme-mode-switch [data-theme-mode]').forEach(btn => {
                btn.classList.toggle('active', btn.dataset.themeMode === mode);
            });

            const btnEdit = document.getElementById('btn-mode-edit');
            const btnVis = document.getElementById('btn-mode-visitor');
            if (btnEdit && btnVis) {
                btnEdit.classList.toggle('active', !isVisitorMode);
                btnVis.classList.toggle('active', isVisitorMode);
                btnEdit.setAttribute('aria-pressed',String(!isVisitorMode));
                btnVis.setAttribute('aria-pressed',String(isVisitorMode));
            }

            const floatEdit = document.getElementById('btn-float-edit');
            if (floatEdit) floatEdit.classList.toggle('hidden', !isVisitorMode || isLockedExport);

            const pinBtn = document.getElementById('btn-pin-unlock');
            if (pinBtn) pinBtn.classList.toggle('hidden', !(isLockedExport && exportPin && isVisitorMode));

        }


        const portableButton=document.createElement('button');portableButton.id='portable-portfolios';portableButton.className='btn btn-surface hidden';portableButton.textContent='Portfolio backups';document.getElementById('online-logout').before(portableButton);portableButton.onclick=()=>{setOnlineMenu(false,false);openPortableBackups();};
        function openDatabaseBackups(){
            if(!owner)return;
            const body=openModal({title:'Database backup',bodyHTML:`
                <p>Export an encrypted database snapshot, or verify a .phbackup archive for offline recovery. Keep bucket media separately. Before restoring, use the latest erasure register from production so deleted accounts stay deleted.</p><p><a class="btn btn-surface" href="/account-erasure-register">Download current erasure register</a></p>
                <p>New database exports require both this passphrase and the original host keys. Keep an independent recovery copy before replacing anything on the host.</p>
                <label>Backup passphrase<input class="input" type="password" maxlength="256" minlength="16" id="backup-password" autocomplete="off"></label>
                <div class="backup-actions"><button class="btn btn-primary" id="backup-download">${actionIcon('download')} Download backup</button></div>
                <label>Choose an archive<input type="file" id="backup-file" accept=".phbackup"></label>
                <div class="backup-actions">
                    <button class="btn btn-surface" id="backup-paste">${actionIcon('clipboard')} Paste backup</button>
                    <button class="btn btn-surface" id="backup-copy" disabled>${actionIcon('clipboard')} Copy encrypted backup text</button>
                    <button class="btn btn-surface" id="backup-inspect" disabled>Verify backup</button>
                </div>
                <textarea class="textarea backup-paste" id="backup-paste-text" aria-label="Paste encrypted backup text or file" placeholder="Paste encrypted backup text or a backup file" hidden></textarea>
                <p id="backup-status" role="status"></p>`});
            const find=id=>body.querySelector('#'+id);
            const status=find('backup-status'), pasted=find('backup-paste-text');
            const inspect=find('backup-inspect'), copy=find('backup-copy');
            const input=find('backup-password');
            const limit=128*1024*1024;
            let selected;
            function passphrase(){
                if(input.value.length<16||input.value.length>256)throw Error('Enter a backup passphrase of 16–256 characters.');
                return input.value;
            }
            function choose(file){
                selected=undefined;
                inspect.disabled=copy.disabled=true;
                if(!file)return;
                if(file.size>limit)throw Error('Archive too large for online verification.');
                selected=file;
                status.textContent='Ready to verify '+file.name;
                inspect.disabled=false;
                copy.disabled=!navigator.clipboard?.writeText;
            }
            function fromText(source){
                try{
                    if(source.length>Math.ceil(limit/3)*4+1024)throw Error('Archive too large for online verification.');
                    const text=source.trim().replace(/^data:[^,]{1,120};base64,/i,'').replace(/\s+/g,'');
                    const parts=[];
                    if(typeof Uint8Array.fromBase64==='function'){
                        parts.push(Uint8Array.fromBase64(text));
                    }else{
                        const chunkSize=1024*1024;
                        for(let offset=0;offset<text.length;offset+=chunkSize){
                            const binary=atob(text.slice(offset,offset+chunkSize));
                            const bytes=new Uint8Array(binary.length);
                            for(let i=0;i<binary.length;i++)bytes[i]=binary.charCodeAt(i);
                            parts.push(bytes);
                        }
                    }
                    if(!parts.length)throw Error('Paste encrypted backup text or choose a backup file.');
                    choose(new File(parts,'pasted.phbackup'));
                    pasted.value='';
                }catch(error){status.textContent=error instanceof DOMException?'Paste an encrypted backup using Copy encrypted backup text.':error.message;}
            }
            find('backup-file').onchange=event=>{
                try{choose(event.target.files[0]);}catch(error){status.textContent=error.message;}
            };
            find('backup-paste').onclick=()=>pasteBackupText(pasted,fromText);
            pasted.addEventListener('paste',event=>{
                const file=event.clipboardData?.files[0];
                const value=event.clipboardData?.getData('text/plain');
                if(!file&&!value)return;
                event.preventDefault();
                try{if(file)choose(file);else fromText(value);}catch(error){status.textContent=error.message;}
            });
            copy.onclick=async()=>{
                try{
                    const file=selected;
                    const text=await new Promise((resolve,reject)=>{
                        const reader=new FileReader();
                        reader.onload=()=>resolve(reader.result);
                        reader.onerror=()=>reject(Error('Could not read the backup.'));
                        reader.readAsDataURL(file);
                    });
                    await navigator.clipboard.writeText(text);
                    status.textContent='Encrypted backup copied.';
                }catch(error){status.textContent=error.message;}
            };
            inspect.onclick=async()=>{
                inspect.disabled=true;
                try{
                    const data=new FormData();
                    data.set('backup',selected);
                    data.set('passphrase',passphrase());
                    status.textContent='Verifying backup…';
                    const result=await api('/api/database-backup-inspect',{method:'POST',body:data});
                    const size=(result.expanded_bytes/1048576).toFixed(2);
                    status.textContent=result.sqlite_checked
                        ? 'SQLite backup verified · '+size+' MiB expanded. Ready for offline recovery.'
                        : 'PostgreSQL archive authenticated · '+size+' MiB expanded. Validate with pg_restore in staging.';
                }catch(error){status.textContent=error.message;}finally{inspect.disabled=!selected;}
            };
            const download=find('backup-download');
            download.onclick=async()=>{
                if(pendingFileReads){status.textContent='Wait for uploads to finish.';return;}
                download.disabled=true;
                try{
                    const password=passphrase();
                    if(prompt('Confirm the backup passphrase before downloading.')!==password)throw Error('Passphrases do not match.');
                    await flushSave();
                    if(dirty||pendingSaves)throw Error('Save pending edits first.');
                    status.textContent='Compressing and encrypting the database…';
                    const response=await fetch('/api/database-backup',{method:'POST',headers:{'X-CSRF-Token':csrf,'Content-Type':'application/json'},body:JSON.stringify({passphrase:password}),cache:'no-store'});
                    if(!response.ok){
                        const error=await response.json().catch(()=>({}));
                        throw Error(error.error||('Backup failed (HTTP '+response.status+')'));
                    }
                    const archive=await response.blob();
                    const link=document.createElement('a');
                    link.href=URL.createObjectURL(archive);
                    link.download='nexovia-database-'+new Date().toISOString().slice(0,10)+'.phbackup';
                    link.click();
                    setTimeout(()=>URL.revokeObjectURL(link.href),60000);
                    status.textContent='Encrypted backup downloaded.';
                }catch(error){status.textContent=error.message;}finally{download.disabled=false;}
            };
        }

        async function pasteBackupText(field,accept){
            field.hidden=false;
            field.focus();
            try{
                const text=await navigator.clipboard?.readText();
                if(text)await accept(text);
            }catch{ /* The focused field also accepts the browser's normal paste command. */ }
        }
        async function openPortableBackups(){try{await flushSave();if(dirty||pendingSaves)throw Error('Save pending edits first');const d=await api('/api/portable-portfolios');const b=openModal({title:'Portfolio backups',bodyHTML:`<p>Export an individual portfolio as a signed local backup. Media files are not included. Imports create private drafts and remove stored media references.</p>${owner?'<button class="btn btn-surface" id="portable-all">Back up all unflagged portfolios</button>':''}<div id="portable-list"></div><label class="upload-btn">Choose backup to import<input id="portable-file" type="file" accept=".portfolio"></label><div class="backup-actions"><button class="btn btn-surface" id="portable-paste">${actionIcon('clipboard')} Paste backup</button></div><textarea class="textarea backup-paste" id="portable-paste-text" aria-label="Paste backup text" placeholder="Paste your .portfolio backup here" hidden></textarea><div id="portable-preview" role="status"></div>`});const all=b.querySelector('#portable-all');if(all)all.onclick=async()=>{if(!confirm('Export all unflagged personal portfolios? This contains private content. Store securely. Media and teams are excluded.'))return;all.disabled=true;try{const r=await fetch('/api/portable-portfolios/all',{method:'POST',headers:{'X-CSRF-Token':csrf},credentials:'same-origin'});if(!r.ok||!r.headers.get('Content-Type')?.includes('application/zip'))throw Error('Export failed. Recent Owner 2FA may be required.');const u=URL.createObjectURL(await r.blob());const a=document.createElement('a');a.href=u;a.download='portfolio-backups.zip';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000);}catch(e){alert(e.message);}finally{all.disabled=false;}};for(const item of d.items){const btn=document.createElement('button');btn.className='btn btn-surface';btn.textContent='Export '+item.title;btn.onclick=async()=>{try{const f=await api('/api/portable-portfolios?id='+encodeURIComponent(item.id));const u=URL.createObjectURL(new Blob([JSON.stringify(f)],{type:'application/json'}));const a=document.createElement('a');a.href=u;a.download='portfolio-'+item.id+'.portfolio';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000);}catch(e){alert(e.message);}};b.querySelector('#portable-list').append(btn);}
            const pasted=b.querySelector('#portable-paste-text'), out=b.querySelector('#portable-preview');
            async function previewBackup(text){
                out.replaceChildren();
                try{
                    if(text.length>2500000)throw Error('Backup too large');
                    const file=JSON.parse(text);
                    const headers={'Content-Type':'application/json'};
                    const preview=await api('/api/portable-portfolios',{method:'POST',headers,body:JSON.stringify({file,preview:true})});
                    const summary=document.createElement('p');
                    summary.textContent=preview.title+' · '+preview.projects+' projects. '+preview.missing_media+' stored media references will be removed.';
                    const confirm=document.createElement('button');
                    confirm.className='btn btn-primary';
                    confirm.textContent='Import as private draft';
                    out.append(summary,confirm);
                    confirm.onclick=async()=>{
                        confirm.disabled=true;
                        try{
                            await api('/api/portable-portfolios',{method:'POST',headers,body:JSON.stringify({file,confirm:true})});
                            location.reload();
                        }catch(error){showToast(error.message);confirm.disabled=false;}
                    };
                }catch(error){out.textContent=error instanceof SyntaxError?'Paste the contents of a signed .portfolio backup.':error.message;}
            }
            b.querySelector('#portable-file').onchange=async event=>{
                const file=event.target.files[0];
                if(!file)return;
                if(file.size>2500000){out.textContent='Backup too large';return;}
                try{await previewBackup(await file.text());}catch(error){out.textContent=error.message;}
            };
            b.querySelector('#portable-paste').onclick=()=>pasteBackupText(pasted,previewBackup);
            pasted.addEventListener('paste',event=>{
                const text=event.clipboardData?.getData('text/plain');
                if(text){event.preventDefault();previewBackup(text);}
            });
        }catch(error){showToast(error.message);}}

        const sidebarDefault=['personal-workspace','manage-external-apps', 'drawer-quick-search', 'team-notifications', 'drawer-contact-quick', 'creator-insights', 'account-security', 'online-publish', 'management-dashboard', 'online-requests', 'draft-recovery', 'platform-inbox', 'moderation-portfolios', 'access-manage', 'planned-deletions', 'online-storage', 'team-limits', 'security-policy', 'online-backup'];
        let sidebarOrder=[], sidebarLoaded=false;
        function applySidebarOrder(order){
            const drawer=document.getElementById('online-drawer');
            const storage=document.getElementById('account-quotas');
            for(const id of new Set([...order.filter(id=>sidebarDefault.includes(id)),...sidebarDefault])){
                const item=document.getElementById(id);
                if(item?.parentElement===drawer)drawer.insertBefore(item,storage);
            }
        }
        async function loadSidebarOrder(){if(sidebarLoaded||(!owner&&!collaborator))return;try{const d=await api('/api/sidebar-preferences');sidebarOrder=(d.order||[]).filter(id=>sidebarDefault.includes(id));sidebarLoaded=true;applySidebarOrder(sidebarOrder);}catch(e){showToast(e.message);}}
        function editSidebarOrder(){const drawer=document.getElementById('online-drawer');let order=[...new Set([...sidebarOrder,...sidebarDefault])];const visible=id=>{const el=document.getElementById(id);return el&&el.parentElement===drawer&&getComputedStyle(el).display!=='none'&&!el.classList.contains('hidden');};const labels=id=>id==='drawer-contact-quick'?'Friends & preferences':document.getElementById(id).textContent.trim().replace(/\s*\d+\+?$/,'');const b=openModal({title:'Edit sidebar',bodyHTML:'<p>Drag the handles to reorder items, or use the arrow buttons.</p><div class="drawer-order-preview"><div class="drawer-order-fixed">Quick Search</div><div id="drawer-order-list"></div>'+(visible('account-quotas')?'<div class="drawer-order-fixed">Personal storage</div>':'')+'<div class="drawer-order-fixed">Logout</div></div><button class="btn btn-surface" id="drawer-order-reset">Reset to default</button>',onSave:async()=>{await api('/api/sidebar-preferences',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({order})});sidebarOrder=order.slice();applySidebarOrder(sidebarOrder);showToast('Sidebar order saved');}});const render=()=>{const list=b.querySelector('#drawer-order-list');list.replaceChildren();const shown=order.filter(id=>id!=='drawer-quick-search'&&visible(id));shown.forEach((id,i)=>{const row=document.createElement('div');row.className='drawer-order-row';row.dataset.orderId=id;
            const handle=document.createElement('span');handle.className='drawer-drag-handle';handle.textContent='⠿';handle.setAttribute('aria-hidden','true');
            handle.addEventListener('pointerdown',event=>{
                if(event.button!==0)return;
                event.preventDefault();
                const drag=new AbortController();
                const options={signal:drag.signal,capture:true};
                let target=null;
                const mark=(next)=>{target?.classList.remove('drawer-drop-target');target=next;target?.classList.add('drawer-drop-target');};
                function rowAt(x,y){
                    return Array.from(list.children).find(candidate=>{
                        const bounds=candidate.getBoundingClientRect();
                        return x>=bounds.left&&x<=bounds.right&&y>=bounds.top&&y<=bounds.bottom;
                    });
                }
                window.addEventListener('pointermove',move=>{
                    if(move.pointerId!==event.pointerId)return;
                    const next=rowAt(move.clientX,move.clientY);
                    mark(next&&next!==row?next:null);
                },options);
                window.addEventListener('pointerup',up=>{
                    if(up.pointerId!==event.pointerId)return;
                    drag.abort();
                    const destination=rowAt(up.clientX,up.clientY);
                    if(destination&&destination!==row){const index=order.indexOf(destination.dataset.orderId);order.splice(order.indexOf(id),1);order.splice(index,0,id);render();}
                    mark(null);
                },options);
                window.addEventListener('pointercancel',()=>{drag.abort();mark(null);},options);
            });
            row.append(handle);const label=document.createElement('span');label.textContent=labels(id);row.append(label);for(const [delta,text] of [[-1,'↑'],[1,'↓']]){const btn=document.createElement('button');btn.type='button';btn.className='btn btn-surface';btn.textContent=text;btn.setAttribute('aria-label',(delta<0?'Move up ':'Move down ')+labels(id));btn.disabled=i+delta<0||i+delta>=shown.length;btn.onclick=()=>{const x=order.indexOf(id),y=order.indexOf(shown[i+delta]);[order[x],order[y]]=[order[y],order[x]];render();};row.append(btn);}list.append(row);});};b.querySelector('#drawer-order-reset').onclick=()=>{order=sidebarDefault.slice();render();};render();}
        document.getElementById('drawer-edit').onclick=()=>{setOnlineMenu(false,false);editSidebarOrder();};
        applySidebarOrder(sidebarDefault);
        const monitorButton=document.createElement('button');monitorButton.className='btn btn-surface hidden';monitorButton.id='server-monitor-button';monitorButton.textContent='Server activity — loading';document.getElementById('online-drawer').append(monitorButton);
        let monitorHistory=[],monitorState=null,monitorBusy=false,monitorTimer=null,monitorPanel=null;
        function monitorDraw(){const el=monitorPanel;if(!el||!el.isConnected||!el.getClientRects().length)return;const d=monitorState,r=d?.latest;if(!r)return;
        const memoryUsage=r.ram==null?'unavailable':r.ram+' MiB used';
        const memoryLimit=r.ram_limit==null?'':' / '+(r.ram_limit*1048576/1e9).toLocaleString(undefined,{maximumFractionDigits:2})+' GB limit';
        el.querySelector('[data-summary]').textContent=`${d.locked?'Restricted':'Operational'} · CPU ${r.cpu}% (one-core basis) · Memory ${memoryUsage}${memoryLimit} · Incoming ${r.incoming}/s · Accepted ${r.accepted}/s · Rejected ${r.rejected}/s · Active ${r.active} · Mean ${r.latency??'—'} ms · P95 ${r.p95??'—'} ms · Errors ${r.errors}/sample · Disk ${r.disk??'—'} MB · Uptime ${r.uptime}s`;
        const pool=el.querySelector('[data-pool]');
        pool.hidden=!d.database;
        if(d.database)pool.textContent=`Database connections: ${d.database.open} open of ${d.database.limit}, ${d.database.available} available · ${d.database.waiting} requests waiting now.`;
        const key=el.querySelector('[data-metric]').value,cv=el.querySelector('canvas'),ctx=cv.getContext('2d'),w=cv.width,h=cv.height;ctx.clearRect(0,0,w,h);const end=r.at,rows=monitorHistory.filter(x=>x.at>=end-3600),max=Math.max(1,...rows.map(x=>Number(x[key])||0));ctx.strokeStyle=getComputedStyle(el).color;ctx.globalAlpha=.25;for(let i=0;i<5;i++){ctx.beginPath();ctx.moveTo(48,10+i*(h-35)/4);ctx.lineTo(w-10,10+i*(h-35)/4);ctx.stroke();ctx.fillStyle=ctx.strokeStyle;ctx.fillText((max*(1-i/4)).toFixed(1),2,14+i*(h-35)/4);}ctx.globalAlpha=1;ctx.beginPath();let started=false;for(const x of rows){if(x[key]==null){started=false;continue;}const px=48+(x.at-end+3600)/3600*(w-58),py=10+(1-x[key]/max)*(h-35);if(started)ctx.lineTo(px,py);else ctx.moveTo(px,py);started=true;}ctx.stroke();ctx.fillText('-60 min',48,h-5);ctx.fillText('Now',w-35,h-5);el.querySelector('[data-events]').textContent=d.events.map(e=>new Date(e.at*1000).toLocaleTimeString()+' '+e.event).join('\n')||'No overload events since restart';}
        async function monitorPoll(){clearTimeout(monitorTimer);let delay=5000;try{if(!owner){monitorButton.classList.add('hidden');return;}monitorButton.classList.remove('hidden');const panel=monitorPanel?.isConnected&&monitorPanel.getClientRects().length;delay=panel?2000:(monitorState?.settings.refresh||5)*1000;if(document.hidden||(!panel&&!document.body.classList.contains('online-menu-open')))return;if(monitorBusy)return;monitorBusy=true;const d=await api('/api/server-monitor?after='+(monitorHistory.at(-1)?.seq||0));if(d.latest&&d.latest.seq<(monitorHistory.at(-1)?.seq||0)){monitorHistory=[];monitorState=d;}else{monitorHistory=monitorHistory.concat(d.samples).slice(-1800);monitorState=d;}monitorButton.textContent='Server activity · '+(d.locked?'Restricted':(d.latest?.incoming??0)+' req/s');monitorDraw();}catch(e){monitorButton.textContent='Server activity — unavailable';if(monitorPanel?.isConnected)monitorPanel.querySelector('[data-summary]').textContent='Live measurements are unavailable. Retrying…';}finally{monitorBusy=false;monitorTimer=setTimeout(monitorPoll,delay);}}
        async function measureServerResponse(panel){
            const button=panel.querySelector('[data-latency-test]');
            const result=panel.querySelector('[data-latency-result]');
            const samples=[];
            button.disabled=true;
            result.textContent='Measuring five sequential requests…';
            try{
                for(let i=0;i<5&&panel.isConnected;i++){
                    const controller=new AbortController();
                    const timeout=setTimeout(()=>controller.abort(),5000);
                    const start=performance.now();
                    try{
                        const response=await fetch('/api/server-latency',{cache:'no-store',signal:controller.signal});
                        if(!response.ok)throw new Error('Server returned HTTP '+response.status+'.');
                        await response.arrayBuffer();
                        samples.push(performance.now()-start);
                    }finally{clearTimeout(timeout);}
                }
                if(samples.length!==5)return;
                samples.sort((a,b)=>a-b);
                const ms=value=>Math.round(value)+' ms';
                result.textContent=`Median ${ms(samples[2])} · Fastest ${ms(samples[0])} · Slowest ${ms(samples[4])}. Includes network and server response time.`;
            }catch(error){
                result.textContent=error.name==='AbortError'?'The server did not respond within five seconds.':error.message;
            }finally{button.disabled=false;}
        }
        async function refreshActiveUsers(panel){
            const result=panel.querySelector('[data-active-users]');
            try {
                const count=await api('/api/server-active-users');
                result.textContent=`${count.total} active accounts in the past ${count.window_minutes} minutes · ${count.groups.creator} creator or staff · ${count.groups.reader} public browsing · ${count.groups.school} school`;
            } catch {
                result.textContent='Active account count unavailable.';
            }
        }
        document.addEventListener('click',event=>{
            const button=event.target.closest('[data-refresh-active-users]');
            if(button)refreshActiveUsers(button.closest('[data-monitor-panel]'));
        });
        monitorButton.onclick=async()=>{try{const d=await api('/api/server-monitor');monitorState=d;monitorHistory=d.samples;setOnlineMenu(false);const c=d.settings;const b=openModal({title:'Server diagnostics',wide:true,bodyHTML:`<div data-monitor-panel><p data-summary>Loading measurements…</p><p data-pool hidden></p><p data-active-users role="status">Counting active accounts…</p><button type="button" class="btn btn-surface" data-refresh-active-users>Refresh active accounts</button><button type="button" class="btn btn-surface" data-latency-test>Test response latency</button><p data-latency-result role="status"></p><label>Metric <select class="input" data-metric>${['cpu','ram','incoming','public_incoming','status_checks','assets','accepted','rejected','active','latency','p95','errors','disk'].map(x=>`<option>${x}</option>`).join('')}</select></label><canvas width="720" height="240" style="width:100%;height:auto" aria-label="Last hour of server measurements"></canvas><p>2-second samples · process-local history · CPU percent of one core; RAM container usage where available.</p><pre data-events style="white-space:pre-wrap;max-height:160px;overflow:auto"></pre><p><a class="btn btn-surface" href="/server-management#traffic-watch">Open traffic watch and server controls</a></p></div>`});monitorPanel=b.querySelector('[data-monitor-panel]');refreshActiveUsers(monitorPanel);const latencyPanel=monitorPanel;latencyPanel.querySelector('[data-latency-test]').onclick=()=>measureServerResponse(latencyPanel);monitorPanel.querySelector('[data-metric]').onchange=monitorDraw;monitorDraw();monitorPoll();}catch(e){showToast(e.message);}};
        setTimeout(monitorPoll,2000);

        function setOnlineMenu(open, restoreFocus=true) {
            open=Boolean(open && currentView==='hub');
            const drawer=document.getElementById('online-drawer'), toggle=document.getElementById('online-menu-toggle');
            const wasOpen=document.body.classList.contains('online-menu-open');
            document.body.classList.toggle('online-menu-open',open);
            toggle.setAttribute('aria-expanded',String(open));
            drawer.inert=!open;
            drawer.setAttribute('aria-hidden',String(!open));
            if(open){document.getElementById('online-menu-close').focus();refreshTeamUnread();loadSidebarOrder();}
            else if(wasOpen&&restoreFocus&&currentView==='hub')toggle.focus();
        }

        function setView(view,refresh=true) {
            if(view!=='hub'){
                const title=document.getElementById('modal-title').textContent;
                if(['Update log','Platform policies'].includes(title)){managementStack=[];closeModal();}
                managementStack=managementStack.filter(x=>!['Update log','Platform policies'].includes(x.title));
            }
            currentView = view;
            if(view==='hub')publicViewing=false; if(owner||collaborator){isVisitorMode=publicViewing||(collaborator&&(view==='hub'||portfolioRoles[appData.id]!=='Admin'));isLockedExport=isVisitorMode;} document.body.classList.toggle('published-work-view',view==='editor'&&publicViewing); if(view==='hub'&&refresh)refreshDiscovery().catch(()=>{});
            setOnlineMenu(false,false);
            document.getElementById("online-bar").classList.toggle("hidden",view!=="hub");
            document.getElementById('hub-view').classList.toggle('hidden', view !== 'hub');
            document.getElementById('app-shell').classList.toggle('hidden', view !== 'editor');
            if (view === 'hub') {renderHub();applyPendingPublic();}
            else renderAll();
            refreshStorageIndicators();
        }

        let portfolioTransitionRunning = false;
        async function preparePortfolioExit(afterPublish) {
            if ((owner || collaborator) && (dirty || pendingSaves)) await flushSave();
            if (currentView !== 'editor' || publicViewing || isLockedExport ||
                !ownedIds.includes(appData.id) || appData.onlinePublic || appData.test) return true;

            const dialog = document.getElementById('portfolio-exit-dialog');
            dialog.returnValue = 'stay';
            const closed = new Promise(resolve => dialog.addEventListener('close', resolve, {once:true}));
            dialog.showModal();
            await closed;
            if (dialog.returnValue === 'review') await myPublication(appData.id, afterPublish, 'public');
            return dialog.returnValue === 'leave';
        }
        async function openPortfolioAnimated(id, card) {
            if(portfolioTransitionRunning)return;
            portfolioTransitionRunning=true;
            try{if((owner||collaborator)&&(dirty||pendingSaves))await flushSave();openPortfolioById(id);}catch(e){showToast(e.message);}finally{portfolioTransitionRunning=false;}
        }
        async function closePortfolioAnimated(afterExit) {
            if(portfolioTransitionRunning)return;
            portfolioTransitionRunning=true;
            try{
                if (!await preparePortfolioExit(()=>closePortfolioAnimated(afterExit))) return;
                document.body.classList.remove('mobile-sidebar-open');
                setView('hub');
            }catch(e){showToast(e.message);return;}finally{portfolioTransitionRunning=false;}
            afterExit?.();
        }

        async function openPortfolioReference(id, useWorkspace=false){
            if(portfolioTransitionRunning)return;
            portfolioTransitionRunning=true;
            try{
                if (currentView==='editor' && (appData.id!==id || !useWorkspace)) {
                    if (!await preparePortfolioExit(()=>openPortfolioReference(id,useWorkspace))) return;
                } else if ((owner||collaborator)&&(dirty||pendingSaves)) await flushSave();
                const local=useWorkspace&&hubData.portfolios.some(portfolio=>portfolio.id===id);
                if(local){
                    closeModal();
                    hubFilter='workspace';
                    openPortfolioById(id);
                }else{
                    const {portfolio}=await api('/api/shared-portfolio?portfolio='+encodeURIComponent(id));
                    closeModal();
                    hubFilter='global';
                    appData=normalizePortfolio(portfolio);
                    publicViewing=true;
                    setView('editor');
                    document.getElementById('main-pane').scrollTop=0;
                    engage(id,'view');
                }
                document.body.classList.remove('mobile-sidebar-open');
            }catch(error){showToast(error.message);}
            finally{portfolioTransitionRunning=false;}
        }

        function openPortfolioById(id) {
            publicViewing=publicScopes.includes(hubFilter);
            const found = (publicViewing?discoveryData:hubData.portfolios).find(p => p.id === id);
            if (!found) return;
            appData = found;
            hubData.activeId = found.id;
            setView('editor');
            const pane = document.getElementById('main-pane');
            if (pane) pane.scrollTop = 0;
            if(publicViewing)engage(id,'view');
        }

        /* ================= HUB RENDERING ================= */
        function hubCardTheme(pf) {
            const s=pf.settings||{}, a=parseHex(s.color1), b=parseHex(s.color2||'#3A6B7C'), mid=mixRgb(a,b,.5);
            const mode=s.themeMode|| (s.dark?'dark':'blend');
            const dark=mode==='dark'||(mode==='blend'&&rgbLum(mid)<.54);
            const base=dark?{r:20,g:20,b:25}:{r:255,g:253,b:249};
            const tint=mode==='blend'?.72:.90;
            const surface=rgbToHex(mixRgb(mid,base,tint));
            const alt=rgbToHex(mixRgb(mid,base,tint-.10));
            const accent=rgbToHex(mixRgb(a,dark?{r:255,g:255,b:255}:{r:0,g:0,b:0},dark?.45:.30));
            const contrast=window.PortfolioUI.colorContrast(accent);
            return `--surface:${surface};--surface-alt:${alt};--surface-hover:${alt};--text:${dark?'#F5F2EC':'#1D1A17'};--text-muted:${dark?'#D0CDD0':'#48434A'};--border:${dark?'rgba(255,255,255,.18)':'rgba(0,0,0,.15)'};--border-strong:${dark?'rgba(255,255,255,.32)':'rgba(0,0,0,.28)'};--accent:${accent};--accent-text:${contrast.ink};--accent-outline:${contrast.halo};--accent-soft:${alt};--accent-2:${rgbToHex(b)};--hub-active-ink:${dark?'#83dca8':'#216941'};color:var(--text);`;
        }

        document.addEventListener("click",e=>{const chat=e.target.closest("[data-team-chat]");if(chat){e.preventDefault();e.stopPropagation();openTeamChat(chat.dataset.teamChat);return;}const b=e.target.closest("[data-team-access]");if(b){e.preventDefault();e.stopPropagation();openPortfolioAccess(b.dataset.teamAccess);}},true);
        function editVisibility(pid){const b=openModal({title:'Portfolio visibility',bodyHTML:`<label>Discoverability<select class="input" id="visibility-mode">${(hubData.portfolios.find(p=>p.id===pid)?.kind==='group'?['public','members','private']:['public','unlisted','private']).map(m=>`<option value="${m}" ${(visibilityModes[pid]||'unlisted')===m?'selected':''}>${({public:'Everyone on Discover',members:'Members only',unlisted:'Link only',private:'Private'})[m]}</option>`).join('')}</select></label><p>Use Publish in the editor to share your draft. Anyone with an unlisted link can forward it. Changing visibility replaces old unlisted links.</p>`,onSave:async()=>{await api('/api/visibility',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({pid,mode:b.querySelector('#visibility-mode').value})});await refreshDiscovery();}});}
        async function deleteOwnedPortfolio(pid,draftOnly=false){try{await flushSave();const d=await api('/api/my-publication');const p=d.portfolios.find(x=>x.id===pid);if(!p){if(owner){openModerationPortfolios(true);showToast('Use moderation review to remove this portfolio.');return;}showToast('Only the portfolio owner can delete it');return;}const local=hubData.portfolios.find(x=>x.id===pid),kind=local?.kind==='group'?'team':'portfolio';const b=openModal({title:draftOnly?'Delete draft':'Delete '+kind,bodyHTML:`<p>Delete <strong>${esc(p.title)}</strong> from your workspace and public website? The portfolio can be restored privately for seven days. Team access and conversations are removed and cannot be restored. History and backups may retain data.</p><label>Type DELETE to confirm<input class="input" id="delete-confirm" autocomplete="off"></label>`,saveLabel:'Delete '+kind,onSave:async()=>{if(b.querySelector('#delete-confirm').value!=='DELETE'){showToast('Type DELETE to confirm');return false;}try{await api('/api/delete-portfolio',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({portfolio:pid,revision:p.revision,confirm:'DELETE',draft_only:draftOnly})});await loadInitialData();await refreshDiscovery();setView('hub');showToast('Deleted');return true;}catch(e){showToast(e.message);return false;}}});}catch(e){showToast(e.message);}}
        let peopleSequence=0,peopleTimer=null,peopleCache=null;
        function renderHub() {
            applyTheme();
            const creationButton=document.getElementById('btn-hub-new-creation');
            document.getElementById('hub-personal-shortcuts').classList.toggle('hidden',!owner&&!collaborator);
            document.querySelectorAll('[data-hub-shortcut]').forEach(button=>{
                button.setAttribute('aria-pressed',String(button.dataset.hubShortcut===hubFilter));
            });
            creationButton.classList.toggle('edit-only',!collaborator);
            creationButton.classList.toggle('hidden',!owner&&!collaborator);
            const showcaseLink=document.getElementById('showcase-link');
            if(showcaseLink)showcaseLink.hidden=!owner&&!collaborator;
            document.querySelectorAll('#hub-filter-tabs .pill-tab').forEach(btn => {
                const active=btn.dataset.hubFilter===hubFilter;
                btn.classList.toggle('active',active);
                btn.setAttribute('aria-pressed',String(active));
            });
            document.querySelectorAll('#hub-layout-tabs .pill-tab').forEach(btn => {
                const active=btn.dataset.hubLayout===hubLayout;
                btn.classList.toggle('active',active);
                btn.setAttribute('aria-pressed',String(active));
            });

            const cardsEl = document.getElementById('hub-cards');


            const search=document.getElementById('hub-search');
            const terms = window.PortfolioDiscovery.searchTerms(search.value);
            document.querySelectorAll('[data-hub-filter=mine],[data-hub-filter=workspace],[data-hub-filter=favourites]').forEach(x=>x.classList.toggle('hidden',!owner&&!collaborator));
            const ignoreFocus=document.getElementById('hub-ignore-preferences');
            const scope=document.getElementById('hub-preference-scope');
            const searchingPublic=publicScopes.includes(hubFilter)||hubFilter==='people';
            scope.hidden=!searchingPublic||!preferredFocus.length;
            const directoryActive=hubFilter==='people'&&document.getElementById('home-verified-directory').value;
            const focus=searchingPublic&&!ignoreFocus.checked&&!directoryActive?preferredFocus:[];
            const peopleTab=document.querySelector('[data-hub-filter="people"]');
            peopleTab.hidden=!!focus.length;
            if(hubFilter==='people'&&focus.length){hubFilter='global';renderHub();return;}
            const visibleInputs=(selector, available)=>{
                return Array.from(document.querySelectorAll(selector),input=>{
                    input.closest('label').hidden=!available(input);
                    return input;
                }).filter(input=>!input.closest('label').hidden&&input.checked);
            };
            const parentOf=key=>key.split('/')[0];
            const focusParents=new Set(focus.map(parentOf));
            for(const group of document.querySelectorAll('#discover-interest-groups [data-interest-group]')){
                group.hidden=focus.length>0&&!focusParents.has(group.dataset.interestGroup);
            }
            const categoryInputs=visibleInputs('[data-search-category]',input=>{
                const parent=parentOf(input.value);
                return !focus.length||focus.includes(parent)||focus.includes(input.value)||input.hasAttribute('data-interest-parent');
            }).filter(input=>!input.closest('[data-interest-group]').hidden);
            const checkedParents=new Set(categoryInputs.filter(input=>input.hasAttribute('data-interest-parent')).map(input=>input.value));
            const selectedCategories=categoryInputs.map(input=>input.value).filter(key=>!key.includes('/')||!checkedParents.has(parentOf(key)));
            const source=hubSource();
            const special=visibleInputs('[data-search-special]',input=>{
                const key=input.dataset.searchSpecial;
                if(focus.length&&['pages','books'].includes(key))return focusParents.has('art');
                if(focus.length&&key==='research')return focusParents.has('education');
                if(key==='donor'||key==='supporter')return source.some(pf=>pf[key]);
                return !focus.length||(['hiring','seeking'].includes(key)?focusParents.has('professional'):key!=='open'||[...focusParents].some(p=>['art','music','engineering','professional','general'].includes(p)));
            }).map(input=>input.dataset.searchSpecial);
            const people=hubFilter==='people';
            document.getElementById('hub-portfolio-filters').classList.toggle('hidden',people);
            document.getElementById('hub-people-filters').classList.toggle('hidden',!people);
            const filterCount=people?Number(document.getElementById('hub-people-friends').checked):selectedCategories.length+special.length+Number(document.getElementById('hub-sort').value!=='default');
            const grouped=hubFilter==='global'&&!terms.length&&!filterCount;
            cardsEl.classList.toggle('grid-mode',!grouped&&hubLayout==='grid');
            cardsEl.classList.toggle('discovery-rows',grouped);
            const canPage=!grouped&&hubLayout!=='grid'&&!people;
            document.getElementById('btn-hub-slide-left').classList.toggle('hidden',!canPage);
            document.getElementById('btn-hub-slide-right').classList.toggle('hidden',!canPage);
            document.getElementById('hub-filter-number').textContent=filterCount?String(filterCount):'';
            search.placeholder=hubFilter==='people'?'Search public names, biographies or skills…':'Search creative, educational, media content…';
            search.setAttribute('aria-label',hubFilter==='people'?'Search people':'Search creative, educational, media content');
            if(window.PortfolioDiscovery.blockedQuery(search.value)){
                delete cardsEl.dataset.rendered;
                cardsEl.replaceChildren();
                document.getElementById('hub-search-count').textContent='Use different search terms.';
                return;
            }
            if(hubFilter==='people'){renderPeopleHub(cardsEl,search);return;}
            cardsEl.classList.remove('people-grid');
            const categoryOf=pf=>focusOptions[pf.contentFocus||templateFocus[pf.template]]||window.PortfolioCreation.discoveryCategory(pf);
            const interestsOf=pf=>{
                const parent=pf.contentFocus||templateFocus[pf.template]||'general';
                return pf.discoveryInterests||[parent,...(interestTemplates[pf.template]||[]).filter(key=>parentOf(key)===parent)];
            };
            const isFeatured=pf=>pf.showcased||pf.showcasedProjects;
            const results=focus.length&&hubFilter!=='featured'&&!special.includes('featured')?source.filter(pf=>interestsOf(pf).some(key=>focus.includes(key))):source;
            const ftcBar=document.getElementById('ftc-focus');
            const prioritise=grouped&&firstPrograms.length&&ftcFirst;
            ftcBar.hidden=!grouped||!firstPrograms.length;
            ftcBar.replaceChildren();
            if(!ftcBar.hidden){
                const badge=document.createElement('span');
                badge.className='badge';badge.textContent=(firstBadges.length?firstBadges.join(' · '):firstPrograms.join(' / ')+' team')+(firstMember?' · 3 personal portfolios · publish text and links without file storage':'');
                const toggle=document.createElement('button');
                toggle.type='button';toggle.className='btn btn-surface btn-sm';
                toggle.textContent=ftcFirst?'Use normal order':'Show '+firstPrograms.join(' / ')+' first';
                toggle.onclick=()=>{ftcFirst=!ftcFirst;renderHub();};
                ftcBar.append(badge,' ',toggle);
            }
            const firstShelfName=firstPrograms.join(' / ')+' teams';
            const ftcShelf=prioritise?source.filter(p=>firstPrograms.includes(window.PortfolioCreation.roboticsCode(p.template))):[];
            const featuredShelf=grouped?source.filter(isFeatured):[];
            const filtered = window.PortfolioDiscovery.filterPortfolios(results, {
                terms, selectedCategories, special, hubFilter, creationDates, publicSnapshot: publicScopes.includes(hubFilter),
                sort: document.getElementById('hub-sort').value,
                categoryOf, interestsOf
            });
            document.getElementById('hub-search-count').textContent=(terms.length||filterCount)?`${filtered.length} ${filtered.length===1?'result':'results'}`:'';

            if (!grouped&&!filtered.length&&!featuredShelf.length) {
                delete cardsEl.dataset.rendered;cardsEl.innerHTML = `<div class="card" style="width:100%; text-align:center; padding:42px; color:var(--text-muted);">${focus.length?'No portfolios match your preferences. To explore more, open Search filters.':selectedCategories.length?'No content has these tags.':grouped?'No public portfolios yet.':'No portfolios match this filter.'}</div>`;
                return;
            }

            function cardMarkup(pf, index, shelf) {
                const isGroup = pf.kind === 'group';
                const hasImg = pf.banner && pf.banner.type === 'image' && pf.banner.image;
                const grad = (pf.banner && pf.banner.type === 'preset' && BANNER_PRESETS[pf.banner.preset])
                    || `linear-gradient(135deg, ${pf.settings.color1 || '#C85A32'}, ${pf.settings.color2 || '#3A6B7C'})`;
                const bgStyle = hasImg ? `background-image:url('${pf.banner.image}')` : `background:${grad}`;
                const mainProf = pf.profiles[0] || { name: pf.banner.title, role: pf.category, avatar: '' };
                const avatar=pf.creatorAvatar||mainProf.avatar||'';
                const avatarSrc=avatar.startsWith('/media/')?avatar:safeUrl(avatar);
                const activeCount = pf.projects.filter(p => p.status !== 'completed' && p.status !== 'archived').length;
                const doneCount = pf.projects.filter(p => p.status === 'completed' || p.status === 'archived').length;
                const memberCount = isGroup ? (pf.profiles.length) : 0;
                const stMeta = getPortfolioStatusMeta(pf.status);
                const isLastOpened = pf.id === appData.id;
                const panelId=`card-details-${shelf}-${index}`;
                const visibility=visibilityModes[pf.id];
                const published=pf.onlinePublic===true;
                const publication=!published?'Unpublished':({
                    public:'Published',unlisted:'Published by link',members:'Published to team',private:'Private snapshot'
                })[visibility] || 'Published';
                const favourited=favouriteIds.has(pf.id);
                const favouriteLabel=favourited?'Remove favourite':'Add favourite';

                return `
                    <div class="hub-card" style="${hubCardTheme(pf)}" data-card-pf="${pf.id}">
                        <div class="hub-card-banner" role="button" tabindex="0" aria-label="Open ${esc(pf.banner.title||'portfolio')}" data-card-image="${hasImg?esc(pf.banner.image):''}" data-card-cover data-creation-theme="${pf.banner?.type==='blend'?portfolioArtwork(pf.template):''}" style="${bgStyle}">
                            <span class="hub-banner-avatar hub-avatar">${avatar?`<img loading="lazy" src="${esc(avatarSrc)}" referrerpolicy="no-referrer" alt="">`:esc((mainProf.name||'P').slice(0,2).toUpperCase())}</span><div class="card-banner-badges">${(publicScopes.includes(hubFilter)?pf.siteExample:portfolioMeta[pf.id]?.example)?'<span>Example</span>':''}${pf.showcased?'<span>Featured</span>':pf.showcasedProjects?'<span>Featured project</span>':''}${pf.sponsored?'<span>Sponsor</span>':''}${isLastOpened?'<span>Last opened</span>':''}</div>
                            <div class="hub-cover-copy">
                                <strong class="hub-cover-title">${esc(pf.banner.title || 'Portfolio')}</strong>
                                ${pf.banner.subtitle ? `<span class="hub-cover-subtitle">${esc(pf.banner.subtitle)}</span>` : ''}
                            </div>
                        </div>
                        <div class="hub-card-footer">
                            ${engagementMarkup(pf)}
                            <div class="hub-card-footer-actions">
                            <div class="hub-card-primary-actions"><button type="button" class="btn btn-primary btn-sm" data-open-pf="${pf.id}">Open →</button>${!publicScopes.includes(hubFilter)||actionAvailable(pf,'share')?`<button type="button" class="btn btn-surface btn-sm" data-share-portfolio="${esc(pf.id)}" title="Copy portfolio link" aria-label="Copy portfolio link"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 13a5 5 0 0 0 7.5.5l3-3a5 5 0 0 0-7-7l-1.7 1.7M14 11a5 5 0 0 0-7.5-.5l-3 3a5 5 0 0 0 7 7l1.7-1.7"/></svg></button>`:''}${(owner||collaborator)&&discoveryData.some(p=>p.id===pf.id)?`<button type="button" class="btn btn-surface btn-icon hub-favourite" data-favourite="${esc(pf.id)}" aria-pressed="${favourited}" aria-label="${favouriteLabel}" title="${favouriteLabel}">${actionIcon('star')}</button>`:''}</div>
                            ${ownedIds.includes(pf.id)?`<span class="hub-publication-status" data-published="${published&&visibility!=='private'}">${publication}</span>`:''}
                            </div>
                        </div>
                        <div class="hub-card-body" id="${panelId}" tabindex="0" role="region" aria-label="Portfolio details" inert>
                            <strong class="hub-details-title">${esc(pf.banner.title||'Portfolio')}</strong>
                            <div class="hub-card-identity">
                                <div class="hub-avatar">
                                    ${avatar ? `<img src="${esc(avatarSrc)}" alt="">` : (isGroup ? 'T' : esc((mainProf.name || 'P').slice(0, 2).toUpperCase()))}
                                </div>
                                <div class="hub-identity-copy">
                                    <strong class="hub-profile-name">${esc(isGroup ? (pf.banner.title || 'Team') : mainProf.name)}</strong>
                                    <span class="hub-profile-role">${esc(isGroup ? `${memberCount} team members` : (mainProf.role || pf.category))}</span>
                                    <div class="hub-profile-badges">
                                        ${pf.firstWorldSupporter?'<span class="badge badge-success">First World supporter</span>':pf.supporter?'<span class="badge">Supporter</span>':''}
                                        ${pf.donor?'<span class="badge">Donor</span>':''}
                                        ${(Array.isArray(pf.firstBadges)?pf.firstBadges:[]).map(label=>'<span class="badge badge-success">'+esc(label)+'</span>').join('')}${pf.verifiedCreator?'<span class="badge badge-success" title="Verified Creator">Verified Creator</span>':''}${pf.specialTrustedUser?'<span class="badge special-trusted-badge">Special Trusted User</span>':''}${pf.adultOnly?'<span class="badge" title="Potentially distressing material, such as injury reporting. Sexual content is prohibited.">Sensitive · verified adults</span>':''}
                                    </div>
                                </div>
                            </div>
                            <div class="hub-card-top">
                                ${discoveryData.some(x=>x.id===pf.id&&x.moderationProtected===true)?'<span class="badge" title="Staff protection against report abuse">Protected case</span>':''}
                                ${pf.status==='active'?'<span class="hub-active-status">Active</span>':`<span class="badge" style="${stMeta.hubStyle}">${workspaceIcon(stMeta.icon)} ${esc(stMeta.label)}</span>`}
                                ${offlineMarkup(publicScopes.includes(hubFilter)?pf.offlineAt:!owner?portfolioMeta[pf.id]?.offline_at:null)}
                            </div>
                            ${!publicScopes.includes(hubFilter)?`<span class="badge">${esc(({public:'Global publishing',unlisted:'Link only',members:'Members only',private:'Private'})[visibilityModes[pf.id]||(pf.kind==='group'?'members':'unlisted')])}</span>`:''}<div class="hub-card-stats">
                                <span class="badge">${activeCount} active</span>
                                <span class="badge">${doneCount} archive</span>
                                ${pf.modules.art ? `<span class="badge">${pf.artworks.length} ${isBookPortfolio(pf)?'pages':'art'}</span>` : ''}
                                ${pf.modules.music ? `<span class="badge">${pf.musicTracks.length} tracks</span>` : ''}
                            </div>
                            ${(owner||collaborator)&&publicScopes.includes(hubFilter)&&!ownedIds.includes(pf.id)?`<button type="button" class="btn btn-ghost btn-xs" data-report-pf="${esc(pf.id)}">Report portfolio</button>`:''}
                            <small>Created: ${creationDates[pf.id]?esc(new Date(creationDates[pf.id]).toLocaleDateString()):'Unknown'}</small>
                            <span class="badge hub-card-category">${esc(categoryOf(pf)||pf.category||'Portfolio')}</span>${! publicScopes.includes(hubFilter)&&(owner||ownedIds.includes(pf.id))?`<button class="btn btn-surface btn-xs" data-visibility="${esc(pf.id)}">Visibility</button>`:''}${isGroup&&(owner||portfolioRoles[pf.id])&&!publicScopes.includes(hubFilter)?`<button class="btn btn-surface btn-xs" data-team-access="${esc(pf.id)}">Team access</button><button class="btn btn-surface btn-xs" data-team-chat="${esc(pf.id)}">Team chat</button>`:''}
                            ${owner&&!isVisitorMode&&!publicScopes.includes(hubFilter)?`<button class="btn btn-surface btn-xs" data-analytics="${esc(pf.id)}">Analytics</button>`:''}
                            ${owner && !isVisitorMode ? `<div class="portfolio-metadata" data-portfolio-metadata="${esc(pf.id)}">${metadataMarkup(pf)}</div>` : ''}
                                <div class="edit-only" style="display:${publicScopes.includes(hubFilter)?'none':'flex'}; gap:4px;">
                                    <button type="button" class="btn btn-ghost btn-xs" data-edit-pf-meta="${pf.id}" title="Edit portfolio & status">✎</button>
                                    <button type="button" class="btn btn-ghost btn-xs" data-dup-pf="${pf.id}" title="Duplicate">⧉</button>
                                    ${(owner||ownedIds.includes(pf.id)) ? `<button type="button" class="btn btn-ghost btn-xs" data-del-pf="${pf.id}" title="Delete">×</button>` : ''}
                                </div>
                        </div>
                    </div>
                `;
            }
            const recent=grouped?window.PortfolioDiscovery.recentlyAdded(filtered):[];
            const nextCardsHTML = grouped
                ? [...(prioritise?[[firstShelfName,ftcShelf]]:[]),
                    ...(featuredShelf.length?[['Featured Showcase',featuredShelf]]:[]),
                    ['Recently added',recent],
                    ...window.PortfolioDiscovery.discoveryRows(filtered,categoryOf,focus)]
                    .map(([label,portfolios],index)=>`<section class="discovery-row" data-discovery-row="${esc(label)}">
                        <header><h2 id="discover-row-${index}">${esc(label)}</h2>
                            ${portfolios.length?`<div class="discovery-row-controls">
                                <button type="button" class="btn btn-surface" data-shelf-page="-1" aria-label="Previous items in ${esc(label)}">${actionIcon('left')}</button>
                                <button type="button" class="btn btn-primary" data-shelf-page="1" aria-label="Next items in ${esc(label)}">
                                    Swipe ${actionIcon('right')}
                                </button>
                            </div>`:''}
                        </header>
                        ${portfolios.length?`<div class="hub-cards discovery-track" tabindex="0" role="region" aria-labelledby="discover-row-${index}">${portfolios.map((pf,i)=>cardMarkup(pf,i,index)).join('')}</div>`:
                            (label===firstShelfName?'<p class="muted discovery-row-empty">No matching public teams yet. Explore Nexovia Hub below.</p>':'<p class="muted discovery-row-empty">No matching work was added recently.</p>')}
                    </section>`).join('')
                : filtered.map((pf,i)=>cardMarkup(pf,i,0)).join('');
            if(cardsEl.dataset.rendered===nextCardsHTML && cardsEl.querySelector('.hub-card')){
                window.PortfolioDiscovery.refreshShelfControls(cardsEl);
                return;
            }
            const openPanels=new Set([...cardsEl.querySelectorAll('.hub-card.is-revealed')].map(card=>card.dataset.cardPf));
            const previousScroll=new Map([...cardsEl.querySelectorAll('[data-discovery-row]')].map(row=>
                [row.dataset.discoveryRow,row.querySelector('.discovery-track')?.scrollLeft||0]
            ));
            const template=document.createElement('template');template.innerHTML=nextCardsHTML;
            const sx=cardsEl.scrollLeft,sy=window.scrollY;cardsEl.replaceChildren(template.content);cardsEl.dataset.rendered=nextCardsHTML;cardsEl.scrollLeft=sx;window.scrollTo(0,sy);

            cardsEl.querySelectorAll('[data-discovery-row]').forEach(row=>{
                const track=row.querySelector('.discovery-track');
                if(!track)return;
                track.scrollLeft=previousScroll.get(row.dataset.discoveryRow)||0;
                window.PortfolioDiscovery.bindShelfNavigation(row);
            });
            cardsEl.querySelectorAll('.hub-card').forEach(card=>{
                const toggle=card.querySelector('[data-card-cover]');
                const panel=card.querySelector('.hub-card-body');
                function reveal(expanded){
                    card.classList.toggle('is-revealed',expanded);
                    panel.inert=!expanded;
                }
                reveal(openPanels.has(card.dataset.cardPf));
                const openCard=()=>openPortfolioAnimated(card.dataset.cardPf,card);
                card.onclick=event=>{if(!event.target.closest('button,a,input,label,select,textarea')&&!window.getSelection()?.toString())openCard();};
                toggle.onkeydown=event=>{if(['Enter',' '].includes(event.key)){event.preventDefault();openCard();}};
                card.addEventListener('pointerenter',event=>{if(event.pointerType==='mouse')reveal(true);});
                card.addEventListener('pointerleave',event=>{
                    if(event.pointerType==='mouse'&&!card.contains(document.activeElement))reveal(false);
                });
                card.addEventListener('focusout',event=>{if(!card.contains(event.relatedTarget)&&!card.matches(':hover'))reveal(false);});
                card.addEventListener('keydown',event=>{
                    if(event.key==='Escape'&&!panel.inert){event.stopPropagation();toggle.focus({preventScroll:true});reveal(false);}
                });
                card.querySelector('[data-open-pf]').onclick=()=>openPortfolioAnimated(card.dataset.cardPf,card);
            });
            cardsEl.querySelectorAll('[data-report-pf]').forEach(button=>button.onclick=()=>reportPortfolio(button.dataset.reportPf));cardsEl.querySelectorAll('[data-favourite]').forEach(b=>b.onclick=async e=>{e.stopPropagation();if(favouriteBusy)return;favouriteBusy=true;b.disabled=true;try{const pid=b.dataset.favourite;const d=await api('/api/favourites',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({pid,marked:!favouriteIds.has(pid)})});favouriteIds=new Set(d.ids);renderHub();}catch(e){showToast(e.message);}finally{favouriteBusy=false;b.disabled=false;}});
            cardsEl.querySelectorAll('[data-visibility]').forEach(b=>b.onclick=e=>{e.stopPropagation();editVisibility(b.dataset.visibility);});
            cardsEl.querySelectorAll('[data-analytics]').forEach(b=>b.onclick=e=>{e.stopPropagation();openAnalytics(b.dataset.analytics);});
            cardsEl.querySelectorAll('[data-share-portfolio]').forEach(b=>b.onclick=e=>{e.stopPropagation();copyPortfolioLink(b.dataset.sharePortfolio,b);});
            cardsEl.querySelectorAll('[data-edit-pf-meta]').forEach(btn => {
                btn.onclick = e => {
                    e.stopPropagation();
                    if (isVisitorMode) return;
                    openEditPortfolioMetaModal(btn.dataset.editPfMeta);
                };
            });
            cardsEl.querySelectorAll('[data-dup-pf]').forEach(btn => {
                btn.onclick = e => {
                    e.stopPropagation();
                    const orig = hubData.portfolios.find(p => p.id === btn.dataset.dupPf);
                    if (!orig) return;
                    const copy = normalizePortfolio(JSON.parse(JSON.stringify(orig)));
                    copy.id = uid();
                    copy.onlinePublic=false; copy.projects.forEach(j=>j.onlinePublic=false);
                    copy.banner.title = (copy.banner.title || 'Portfolio') + ' (Copy)';
                    hubData.portfolios.push(copy);
                    saveData();
                    renderHub();
                    showToast('Portfolio duplicated!');
                };
            });
            cardsEl.querySelectorAll('[data-del-pf]').forEach(btn=>{btn.onclick=e=>{e.stopPropagation();deleteOwnedPortfolio(btn.dataset.delPf);};});
        }

        /* ================= SIDEBAR & NAVIGATION ================= */
        function getVisibleSections() {
            const m = appData.modules;
            return appData.sectionOrder.filter(key => {
                if ((appData.hiddenSections||[]).includes(key)) return false;
                if(key.startsWith("custom_")) return (appData.customSections||[]).some(s=>s.id===key && (!isVisitorMode||!s.private));
                if (['finance','resources','courses'].includes(key)) return !!m[key] && (!isVisitorMode || appData[key+'Private']===false);
                if (key === 'certs' && !m.certs) return false;
                if (key === 'artworks' && !m.art) return false;
                if (key === 'music' && !m.music) return false;
                if (key === 'commissions' && !m.commissions) return false;
                if (key === 'jobs' && !m.jobs && appData.template!=='job-application' && !appData.jobs) return false;
                if (key === 'todos') {
                    if (!m.todos) return false;
                    if (isVisitorMode && appData.todoSettings.private) return false;
                }
                return true;
            });
        }

        const isBookPortfolio = portfolio => ['writer','mangaka'].includes(portfolio.template);
        const hasCatalogue = portfolio => portfolio.template==='sales' || isBookPortfolio(portfolio);
        function getDefaultSectionLabel(key) {
            if(key==='artworks' && isBookPortfolio(appData))return 'Book pages';
            if(key.startsWith('custom_')) return (appData.customSections||[]).find(s=>s.id===key)?.title||'Custom section';
            if (key === 'community') return 'Community';
            if (key === 'courses') return 'Courses';
            if (key === 'jobs') return 'Jobs & opportunities';
            if (key === 'finance') return 'Finance & Charts';
            if (key === 'resources') return 'Team Resources';
            if (key === 'about') return appData.kind === 'group' ? t('team') : t('about');
            return t(key);
        }

        function getSectionLabel(key) {
            const custom = appData.customTitles && appData.customTitles[key];
            if (custom && custom.trim()) return custom.trim();
            return getDefaultSectionLabel(key);
        }

        function sectionPrivacy(key) {
            if (key==='todos') return [appData.todoSettings,'private'];
            if (['resources','finance','courses'].includes(key)) return [appData,key+'Private'];
            return [appData.customSections?.find(section=>section.id===key),'private'];
        }
        function privacyPill(key) {
            const [settings,field]=sectionPrivacy(key);
            if (!settings || !canEditPortfolio()) return '';
            const hidden=settings[field]!==false;
            return `<button type="button" class="badge privacy-pill" data-section-privacy="${esc(key)}" aria-label="Change section visibility, currently ${hidden?'private':'public'}">${workspaceIcon(hidden?'eyeoff':'globe')} ${hidden?'Private':'Public'}</button>`;
        }
        document.addEventListener('click',event=>{
            const button=event.target.closest('[data-section-privacy]');
            if(!button||!canEditPortfolio())return;
            const [settings,field]=sectionPrivacy(button.dataset.sectionPrivacy);
            if(settings){settings[field]=settings[field]===false;saveData();renderAll();}
        });
        function renderSectionTitleHTML(key, extraHTML = '') {
            return `<h3><span>${esc(getSectionLabel(key))}</span>${key==='todos'?'':privacyPill(key)}${extraHTML}<button type="button" class="btn btn-ghost btn-xs edit-only section-rename-btn" data-rename-sec="${key}" title="Rename section">✎</button></h3>`;
        }

        function getSectionCount(key) {
            if(key.startsWith('custom_')){const section=appData.customSections?.find(s=>s.id===key);return (section?.creativeWork?.entries || section?.commissionSet?.tiers || section?.photoGallery?.photos || section?.items || []).length;}
            if (key === 'about') return appData.kind === 'group' ? (appData.profiles.length) : appData.profiles.length;
            if (key === 'projects') return appData.projects.filter(p => p.status !== 'completed' && p.status !== 'archived').length;
            if (key === 'archive') return appData.projects.filter(p => p.status === 'completed' || p.status === 'archived').length;
            if (key === 'goals') return appData.goals.length;
            if (key === 'upcoming') return appData.upcoming.length;
            if (key === 'interests') return appData.interests.length;
            if (key === 'todos') return appData.todos.filter(x => !x.done).length;
            if (key === 'certs') return appData.certs.length;
            if (key === 'artworks') return appData.artworks.length;
            if (key === 'music') return appData.musicTracks.length;
            if (['finance','resources','courses'].includes(key)) return (appData[key]||[]).length;
            if (key === 'commissions') return (appData.commissions.tiers || []).length;
            return '';
        }

        var workspaceEditing=false;
        let workspaceOrderMode='manual';
        try{workspaceOrderMode=localStorage.getItem('workspace-order-mode')==='drag'?'drag':'manual';}catch{}
        function dropModule(source,target,after){
            if(!workspaceEditing||workspaceOrderMode!=='drag'||!canEditPortfolio())return;
            if(layoutLocked()){showToast('Team layout is locked while a project is being edited.');return;}
            const keyOrder=appData.sectionOrder;
            if(source===target||!keyOrder.includes(source)||!keyOrder.includes(target))return;
            const order=keyOrder.filter(key=>key!==source);
            order.splice(order.indexOf(target)+Number(after),0,source);
            if(order.every((key,index)=>key===keyOrder[index]))return;
            appData.sectionOrder=order;
            saveData();renderAll();
            document.querySelectorAll('[data-module-grip]').forEach(grip=>{
                if(grip.closest('[data-nav-sec]').dataset.navSec===source)grip.focus({preventScroll:true});
            });
        }


        function sectionIcon(k){const sec=(appData.customSections||[]).find(x=>x.id===k);if(sec?.saleListingId)return 'case';if(sec?.photoGallery)return 'image';return sec?.engineering?.kind||(sec?.spreadsheet?'spreadsheet':({projects:'folder',archive:'folder',about:'users',community:'users',jobs:'case',courses:'book',music:'music',resources:'folder',upcoming:'gantt'}[k]||'file'));}
        function renderSidebar() {
            document.getElementById('hub-count-badge').textContent = hubData.portfolios.length;
            document.getElementById('chk-compact').checked = !!appData.settings.compact;

            // Portfolio status indicator in sidebar top area
            const sideTop = document.querySelector('.sidebar-top');
            let statusBar = document.getElementById('sidebar-pf-status-row');
            if (!statusBar && sideTop) {
                statusBar = document.createElement('div');
                statusBar.id = 'sidebar-pf-status-row';
                statusBar.style.cssText = 'display:flex; align-items:center; justify-content:space-between; gap:8px; margin-bottom:10px; padding:0 2px;';
                sideTop.insertAdjacentElement('afterend', statusBar);
            }
            if (statusBar) {
                const stMeta = getPortfolioStatusMeta(appData.status);
                statusBar.innerHTML = `
                    <span style="font-size:11.5px; color:var(--text-muted); font-weight:600;">Portfolio status ${offlineMarkup(isVisitorMode?appData.offlineAt:portfolioMeta[appData.id]?.offline_at)}</span>
                    <button type="button" class="badge ${stMeta.badgeClass}" id="btn-sidebar-pf-status" style="cursor:${isVisitorMode ? 'default' : 'pointer'};" ${isVisitorMode ? 'disabled' : 'title="Edit portfolio status"'}>
                        ${workspaceIcon(stMeta.icon)} ${esc(stMeta.label)} ${isVisitorMode ? '' : workspaceIcon('edit')}
                    </button>
                `;
                const stBtn = statusBar.querySelector('#btn-sidebar-pf-status');
                if (stBtn && !isVisitorMode) stBtn.onclick = () => openEditPortfolioMetaModal(appData.id);
            }

            // Modules checkboxes
            document.getElementById('chk-mod-certs').checked = !!appData.modules.certs;
            document.getElementById('chk-mod-art').checked = !!appData.modules.art;
            document.getElementById('chk-mod-music').checked = !!appData.modules.music;
            document.getElementById('chk-mod-comm').checked = !!appData.modules.commissions;
            document.getElementById('chk-mod-todo').checked = !!appData.modules.todos;
            document.getElementById('chk-todo-private').checked = !!appData.todoSettings.private;
            document.getElementById('row-todo-private').classList.toggle('hidden', !appData.modules.todos);

            for(const k of ['finance','resources']) {
                document.getElementById('chk-mod-'+k).checked=!!appData.modules[k];
                document.getElementById('chk-'+k+'-private').checked=appData[k+'Private']!==false;
                document.getElementById('row-'+k+'-private').classList.toggle('hidden',!appData.modules[k]);
            }
            // Color pickers & swatches
            document.getElementById('inp-color-1').value = appData.settings.color1 || '#C85A32';
            document.getElementById('inp-color-2').value = appData.settings.color2 || '#3A6B7C';
            const sw = document.getElementById('accent-swatches');
            sw.innerHTML = ACCENT_PRESETS.map(([c1, c2]) =>
                `<button type="button" class="color-swatch" data-c1="${c1}" data-c2="${c2}" style="background:linear-gradient(135deg,${c1},${c2});" title="${c1}"></button>`
            ).join('');
            sw.querySelectorAll('.color-swatch').forEach(b => {
                b.onclick = () => {
                    appData.settings.color1 = b.dataset.c1;
                    appData.settings.color2 = b.dataset.c2;
                    appData.settings.themeMode = 'blend';
                    saveData();
                    applyTheme();
                    renderSidebar();
                };
            });

            const editable=canEditPortfolio();
            const advanced=document.getElementById('editor-advanced');
            if(advanced.dataset.portfolio!==appData.id){
                advanced.open=false;
                document.getElementById('editor-appearance').open=false;
                advanced.dataset.portfolio=appData.id;
            }
            const editBtn=document.getElementById('nav-edit');
            editBtn.hidden=!editable;
            editBtn.innerHTML=workspaceIcon(workspaceEditing?'check':'edit')+(workspaceEditing?'Done':'Edit');
            editBtn.setAttribute('aria-pressed',String(workspaceEditing));
            editBtn.onclick=()=>{workspaceEditing=!workspaceEditing;renderSidebar();};
            document.getElementById('add-module-main').onclick=manageSections;
            document.getElementById('add-module-main').hidden=!editable;
            const visible=getVisibleSections(), nav=document.getElementById('nav-list');
            const editing=editable&&workspaceEditing;
            const locked=layoutLocked();
            const dragMode=editing&&workspaceOrderMode==='drag'&&!locked;
            const notice=document.getElementById('workspace-layout-lock');
            notice.hidden=!locked;
            document.getElementById('workspace-order-mode').hidden=!editing;
            const orderSelect=document.getElementById('workspace-order-select');
            orderSelect.disabled=locked;
            orderSelect.value=workspaceOrderMode;
            orderSelect.onchange=()=>{
                workspaceOrderMode=orderSelect.value;
                try{localStorage.setItem('workspace-order-mode',workspaceOrderMode);}catch{}
                renderSidebar();
            };
            const keys=editing?appData.sectionOrder.filter(k=>visible.includes(k)||k.startsWith('custom_')):visible;
            nav.innerHTML=keys.map(k=>{const shown=visible.includes(k);return `<div class="nav-item unified-nav" data-nav-sec="${esc(k)}">${dragMode?`<button type="button" class="nav-mini module-grip" data-module-grip aria-label="Move ${esc(getSectionLabel(k))} with drag or arrow keys">⠿</button>`:workspaceIcon(sectionIcon(k))}<span class="nav-label">${esc(getSectionLabel(k))}</span>${editable&&workspaceEditing?`${!k.startsWith('custom_')?'':`<button type="button" class="nav-mini" data-show="${esc(k)}" title="${shown?'Hide section (layout only)':'Show section'}" aria-label="${shown?'Hide section':'Show section'}">${workspaceIcon(shown?'eye':'eyeoff')}</button>`}${k==='todos'?privacyPill(k):''}<button type="button" class="nav-mini" data-options="${esc(k)}" aria-label="Section options">${workspaceIcon('more')}</button>`:''}</div>`;}).join('');
            if(dragMode)window.NexoviaWorkspaceTools.bindModuleDrag(nav,document.getElementById('sidebar'),dropModule);
            nav.querySelectorAll('[data-nav-sec]').forEach(row=>row.onclick=e=>{if(e.target.closest('button'))return;document.getElementById('sec-'+row.dataset.navSec)?.scrollIntoView({behavior:'smooth',block:'start'});document.body.classList.remove('mobile-sidebar-open');});
            nav.querySelectorAll('[data-show]').forEach(btn=>btn.onclick=()=>{
                const k=btn.dataset.show;
                if(!canEditPortfolio()||!k.startsWith('custom_')||layoutLocked())return;
                appData.hiddenSections=appData.hiddenSections.filter(x=>x!==k);
                if(visible.includes(k))appData.hiddenSections.push(k);
                saveData();renderAll();
            });
            nav.querySelectorAll('[data-options]').forEach(btn=>btn.onclick=()=>{
                if(!canEditPortfolio())return;
                const k=btn.dataset.options, custom=k.startsWith('custom_'), pid=appData.id;
                const fixedTeam=(appData.template==='ftc-archive'||window.PortfolioCreation.roboticsCode(appData.template))&&appData.customSections.some(s=>s.id===k&&s.ftcTeam);
                const body=openModal({title:getSectionLabel(k),bodyHTML:`
                    <div class="module-grid">
                      <button class="btn btn-surface" id="nav-rename">Rename</button>
                      ${custom?'<button class="btn btn-surface" id="nav-config">Configure</button>':''}
                      <button class="btn btn-surface" id="nav-up">Move up</button>
                      <button class="btn btn-surface" id="nav-down">Move down</button>
                      ${k==='about'||fixedTeam?'':'<button class="btn btn-surface" id="nav-remove">Remove module</button>'}
                    </div>
                    ${custom?'':`<p>${k==='about'?'This section stays in your portfolio. You can rename it or move it.':'Remove this section from the layout. Add module restores its contents.'}</p>`}`});
                body.querySelector('#nav-rename').onclick=()=>{closeModal();openRenameSingleSectionModal(k);};
                for(const [id,d] of [['nav-up',-1],['nav-down',1]]){
                    const button=body.querySelector('#'+id);
                    button.disabled=!keys[keys.indexOf(k)+d];
                    button.onclick=()=>{
                        if(!canEditPortfolio()||pid!==appData.id)return;
                        closeModal();moveSection(k,d,keys);
                    };
                }
                if(custom)body.querySelector('#nav-config').onclick=()=>{closeModal();editCustomSection(k);};
                if(k==='about'||fixedTeam)return;
                body.querySelector('#nav-remove').onclick=()=>{
                    if(!canEditPortfolio()||pid!==appData.id)return;
                    if(layoutLocked())return showToast('Team layout is locked while a project is being edited.');
                    if(!confirm(custom?'Remove this module and its contents?':'Remove this section from your draft layout? Restore it from Add module. Publish again to update the live portfolio.'))return;
                    appData.hiddenSections=appData.hiddenSections.filter(x=>x!==k);
                    if(custom){
                        appData.customSections=appData.customSections.filter(x=>x.id!==k);
                        appData.sectionOrder=appData.sectionOrder.filter(x=>x!==k);
                        delete appData.customTitles[k];
                    }else appData.hiddenSections.push(k);
                    saveData();closeModal();renderAll();
                };
            });
        }

        function moveSection(key, dir, visible=getVisibleSections()) {
            if(layoutLocked()){showToast('Team layout is locked while a project is being edited.');return;}
            const vi = visible.indexOf(key);
            const targetKey = visible[vi + dir];
            if (!targetKey) return;
            const i1 = appData.sectionOrder.indexOf(key);
            const i2 = appData.sectionOrder.indexOf(targetKey);
            appData.sectionOrder[i1] = targetKey;
            appData.sectionOrder[i2] = key;
            saveData();
            renderAll();
        }

        function updateScrollSpy() {
            const pane = document.getElementById('main-pane');
            if (!pane) return;
            const top = pane.getBoundingClientRect().top + 110;
            let activeKey = null;
            document.querySelectorAll('#sections-root > .section').forEach(sec => {
                if (sec.getBoundingClientRect().top <= top) activeKey = sec.dataset.secKey;
            });
            document.querySelectorAll('#nav-list .nav-item').forEach(el => {
                el.classList.toggle('active', el.dataset.navSec === activeKey);
            });
        }

        /* ================= BANNER (SMOOTH AUTO-COLLAPSE) ================= */
        function renderBanner() {
            const slot = document.getElementById('banner-slot');
            const b = appData.banner;
            let notice=document.getElementById('portfolio-example-notice');
            if(!notice){
                notice=document.createElement('div');
                notice.id='portfolio-example-notice';
                notice.className='badge';
                notice.textContent='Example portfolio';
                slot.before(notice);
            }
            notice.classList.toggle('hidden',!(publicViewing?appData.siteExample:portfolioMeta[appData.id]?.example));
            slot.classList.remove("banner-height-locked");
            slot.style.removeProperty("--expanded-banner-height");
            isBannerCollapsed = false;
            bannerExpandedHeight = 0;
            clearTimeout(bannerExpandTimer);

            const creatorToken=appData.creatorProfileToken;
            const creatorProfileLink=publicViewing&&/^[a-f0-9]{64}$/.test(creatorToken||'')
                ? `<a class="btn btn-surface btn-sm portfolio-creator-link" href="/scout/${creatorToken}">${actionIcon('person')} View ${esc(appData.creatorDisplayName)}’s profile</a>`:'';
            const bindCreatorProfile=()=>{
                const link=slot.querySelector('.portfolio-creator-link');
                if(link)link.onclick=event=>{
                    if(event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
                    event.preventDefault();
                    openPublicPerson(creatorToken);
                };
            };

            if (!b || !b.visible) {
                slot.innerHTML = publicViewing ? creatorProfileLink : isVisitorMode ? '' : `
                    <div class="edit-only" style="display:flex; justify-content:flex-end;">
                        <button type="button" class="btn btn-surface btn-sm" id="btn-show-banner">+ Show banner</button>
                    </div>
                `;
                bindCreatorProfile();
                const showBtn = slot.querySelector('#btn-show-banner');
                if (showBtn) showBtn.onclick = () => { b.visible = true; saveData(); renderAll(); };
                return;
            }

            const hasImg = (b.type === 'image' && !!b.image);
            const sizeCls = 'size-' + (b.size || 'standard');
            const canAutoCollapse = false;
            const grad = (b.type === 'preset' && BANNER_PRESETS[b.preset]) ? BANNER_PRESETS[b.preset] : '';
            const bgStyle = (!hasImg && grad) ? `background:${grad};` : '';
            const posStyle = `object-position:${b.imagePos || 'center'};`;

            slot.innerHTML = `
                <div class="banner-wrap ${sizeCls} ${hasImg ? 'has-img' : ''} ${canAutoCollapse ? 'auto-sticky' : ''}" id="banner-wrap" data-creation-theme="${b.type==='blend'?portfolioArtwork(appData.template):''}" style="${bgStyle}">
                    ${hasImg ? `<img src="${esc(b.image)}" alt="" class="banner-bg-img" id="banner-img-el" style="${posStyle}">` : ''}
                    <div class="banner-overlay">
                        <div class="banner-actions">
                            <button type="button" class="btn btn-surface btn-sm hidden" id="btn-banner-expand" title="Expand">↑</button>
                            <button type="button" class="btn btn-surface btn-sm edit-only" id="btn-edit-banner">${esc(t('editBanner'))}</button>
                        </div>
                        <div class="banner-text">
                            ${b.title ? `<h2>${esc(b.title)}</h2>` : ''}
                            ${b.subtitle ? `<p>${esc(b.subtitle)}</p>` : ''}
                            ${creatorProfileLink}
                        </div>
                    </div>
                </div>
                <div class="banner-spacer" id="banner-spacer"></div>
            `;

            bindCreatorProfile();
            const eb = slot.querySelector('#btn-edit-banner');
            if (eb) eb.onclick = e => { e.stopPropagation(); openBannerModal(); };

            const imgEl = slot.querySelector('#banner-img-el');
            if (imgEl && b.size === 'full') {
                imgEl.onclick = e => {
                    if (!isBannerCollapsed) {
                        e.stopPropagation();
                        openLightbox(b.image);
                    }
                };
            }

            const wrap = slot.querySelector('#banner-wrap');
            const expBtn = slot.querySelector('#btn-banner-expand');
            if (wrap && expBtn) {
                const expandFn = e => {
                    if (!isBannerCollapsed) return;
                    if (e.target.closest('#btn-edit-banner')) return;
                    e.stopPropagation();
                    const pane = document.getElementById('main-pane');
                    if (pane) pane.scrollTo({ top: 0, behavior: 'instant' });
                    setBannerCollapsed(false);
                };
                wrap.onclick = expandFn;
                expBtn.onclick = expandFn;
            }
        }

        function setBannerCollapsed(collapse) {
            const wrap = document.getElementById('banner-wrap');
            const spacer = document.getElementById('banner-spacer');
            const expBtn = document.getElementById('btn-banner-expand');
            if (!wrap || !spacer) return;

            clearTimeout(bannerExpandTimer);

            if (collapse && !isBannerCollapsed) {
                const h = Math.round(wrap.getBoundingClientRect().height);
                if (h <= 64) return;
                bannerExpandedHeight = h;
                isBannerCollapsed = true;

                wrap.style.height = h + 'px';
                const slot=document.getElementById('banner-slot');
                slot.style.setProperty('--expanded-banner-height',h+'px');
                slot.classList.add('banner-height-locked');
                spacer.style.height = '0px';
                void wrap.offsetHeight;

                wrap.classList.add('collapsed');
                wrap.style.height = '54px';
                spacer.style.height = '0px';
                if (expBtn) expBtn.classList.remove('hidden');
            } else if (!collapse && isBannerCollapsed) {
                isBannerCollapsed = false;
                const targetH = bannerExpandedHeight || 245;

                wrap.style.height = targetH + 'px';
                spacer.style.height = '0px';
                wrap.classList.remove('collapsed');
                if (expBtn) expBtn.classList.add('hidden');

                bannerExpandTimer = setTimeout(() => {
                    if (!isBannerCollapsed && wrap.isConnected) {
                        wrap.style.height = '';
                        const slot=document.getElementById('banner-slot');
                        slot.classList.remove('banner-height-locked');
                        slot.style.removeProperty('--expanded-banner-height');
                    }
                }, 340);
            }
        }

        /* ================= BIO STATS ENGINE ================= */
        function computeAutoStat(key) {
            const activeP = appData.projects.filter(p => p.status !== 'completed' && p.status !== 'archived');
            const doneP = appData.projects.filter(p => p.status === 'completed' || p.status === 'archived');
            const updates = appData.projects.reduce((acc, p) => acc + ((p.logs && p.logs.length) || 0), 0);
            const avg = activeP.length ? Math.round(activeP.reduce((a, p) => a + (Number(p.progress) || 0), 0) / activeP.length) : (doneP.length ? 100 : 0);
            const doneGoals = appData.goals.filter(g => g.done).length;
            const doneTodos = appData.todos.filter(x => x.done).length;

            const map = {
                avgProgress: { label: 'Overall progress', value: avg + '%' },
                activeProjects: { label: 'Active projects', value: String(activeP.length) },
                completedProjects: { label: 'Completed / Archive', value: String(doneP.length) },
                updatesCount: { label: 'Build log updates', value: String(updates) },
                goalsDone: { label: 'Completed goals', value: `${doneGoals}/${appData.goals.length}` },
                upcomingsCount: { label: 'Upcomings', value: String(appData.upcoming.length) },
                todosDone: { label: 'Tasks completed', value: `${doneTodos}/${appData.todos.length}` }
            };
            return map[key] || { label: key, value: '0' };
        }

        function getTeamMemberNames() {
            const names = [];
            appData.profiles.forEach(p => { if (p.name) names.push(p.name); });
            if (appData.kind === 'group') {
                appData.memberPortfolioIds.forEach(pid => {
                    const pf = hubData.portfolios.find(x => x.id === pid);
                    if (pf) {
                        const n = (pf.profiles[0] && pf.profiles[0].name) || pf.banner.title;
                        if (n && !names.includes(n)) names.push(n);
                    }
                });
            }
            return names;
        }

        /* ================= SECTION RENDERERS ================= */
        function extraChart(c) {
            const rows=c.rows||[], vals=rows.map(r=>Number(r.value)||0), lo=Math.min(0,...vals), hi=Math.max(0,...vals), span=hi-lo||1;
            const y=v=>145-(v-lo)/span*125, x=i=>30+i*300/Math.max(1,rows.length-1), color=/^#[0-9a-f]{6}$/i.test(c.color)?c.color:'#64748b';
            let graphic='';
            if(c.type==='line') graphic=`<polyline points="${vals.map((v,i)=>`${x(i)},${y(v)}`).join(' ')}" fill="none" stroke="${color}" stroke-width="3"/>${vals.map((v,i)=>`<circle cx="${x(i)}" cy="${y(v)}" r="3" fill="${validColor(rows[i].color)||color}"/>`).join('')}`;
            else {const w=300/Math.max(1,rows.length);graphic=vals.map((v,i)=>`<rect x="${30+i*w+w*.15}" y="${Math.min(y(v),y(0))}" width="${w*.7}" height="${Math.abs(y(v)-y(0))}" fill="${validColor(rows[i].color)||color}" rx="2"/>`).join('');}
            return `<svg viewBox="0 0 360 160" role="img" aria-label="${esc(c.title)}" style="width:100%;max-height:230px"><line x1="20" x2="340" y1="${y(0)}" y2="${y(0)}" stroke="currentColor" opacity=".4"/>${graphic}</svg><div class="extra-values">${rows.map(r=>`<div><span>${esc(r.label)}</span><strong>${esc(Number(r.value).toLocaleString())} ${esc(c.unit||'')}</strong></div>`).join('')}</div>`;
        }
        function renderExtraSection(sec,key) {
            const list=appData[key]||[], chart=key==='finance';
            sec.innerHTML=`<div class="section-head">${renderSectionTitleHTML(key)}<button class="btn btn-primary btn-sm edit-only" data-extra-add>+ ${chart?'Chart':'Link'}</button></div><div class="grid-projects">${list.map((item,i)=>`<article class="card"><div class="extra-head"><strong>${esc(item.title)}</strong><span class="edit-only"><button class="btn btn-ghost btn-xs" data-extra-edit="${i}">Edit</button><button class="btn btn-ghost btn-xs" data-extra-delete="${i}">Delete</button></span></div>${chart?extraChart(item):`<p>${esc(item.description||'')}</p>${window.PortfolioUI.portfolioLink(item.url)?`<a class="link-chip" href="${esc(item.url)}" target="_blank" rel="noopener noreferrer">Open resource ↗</a>`:'<small>Resource link unavailable</small>'}`}</article>`).join('')}</div>${!list.length?'<div class="card section-empty">Nothing added yet.</div>':''}`;
            sec.querySelector('[data-extra-add]').onclick=()=>editExtra(key,-1);
            sec.querySelectorAll('[data-extra-edit]').forEach(b=>b.onclick=()=>editExtra(key,Number(b.dataset.extraEdit)));
            sec.querySelectorAll('[data-extra-delete]').forEach(b=>b.onclick=()=>openConfirmModal('Delete this item?',()=>{appData[key].splice(Number(b.dataset.extraDelete),1);saveData();renderAll();}));
        }
        function editExtra(key,i) {
            if(!canEditPortfolio())return;
            const chart=key==='finance', item=appData[key][i]||{title:'',type:'bar',unit:'EUR',color:appData.settings.color1,rows:[],url:'',description:''};
            const body=openModal({title:chart?'Chart settings':'Team resource',bodyHTML:`<div class="field"><label>Title</label><input class="input" id="extra-title" maxlength="120" value="${esc(item.title)}"></div>${chart?`<div class="field-row"><div class="field"><label>Chart type</label><select class="select" id="extra-type"><option value="bar" ${item.type==='bar'?'selected':''}>Bar</option><option value="line" ${item.type==='line'?'selected':''}>Line</option></select></div><div class="field"><label>Unit</label><input class="input" id="extra-unit" maxlength="20" value="${esc(item.unit||'')}"></div><div class="field"><label>Color</label><input type="color" id="extra-color" value="${esc(item.color||'#64748b')}"></div></div><div class="field"><label>Data — one label and value per line, separated by a semicolon; optional third field: #RRGGBB</label><textarea class="textarea" id="extra-data" rows="8" placeholder="Budget;1000&#10;Expenses;450">${esc((item.rows||[]).map(r=>r.label+';'+r.value+(r.color?';'+r.color:'')).join('\n'))}</textarea></div>`:`<div class="field"><label>HTTPS URL</label><input class="input" id="extra-url" value="${esc(item.url||'')}"></div><div class="field"><label>Description</label><textarea class="textarea" id="extra-desc">${esc(item.description||'')}</textarea></div>`}`,onSave:()=>{
                const title=body.querySelector('#extra-title').value.trim();if(!title){showToast('Enter a title');return false;}let value={title};
                if(chart){const lines=body.querySelector('#extra-data').value.split(/\r?\n/).filter(x=>x.trim());const rows=lines.map(l=>{const parts=l.split(';');return {label:parts[0].trim(),value:(parts.length===2||parts.length===3)&&parts[1].trim()?Number(parts[1]):NaN,...(parts.length===3?{color:parts[2].trim()}: {})};});if(!rows.length||rows.length>50||rows.some(r=>!r.label||r.label.length>120||(r.color!==undefined&&!validColor(r.color))||!Number.isFinite(r.value)||Math.abs(r.value)>1e12)){showToast('Enter 1–50 valid label;value rows');return false;}value={...value,rows,type:body.querySelector('#extra-type').value,unit:body.querySelector('#extra-unit').value.trim(),color:body.querySelector('#extra-color').value};}
                else {let url;try{url=window.PortfolioUI.portfolioLink(body.querySelector('#extra-url').value.trim());if(!url)throw Error();}catch(e){showToast('Enter a valid HTTPS URL');return false;}value={...value,url:url.href,description:body.querySelector('#extra-desc').value.trim()};}
                if(i<0)appData[key].push(value);else appData[key][i]=value;saveData();renderAll();
            }});
        }

        async function manageSections(initialListingId){
            if(!canEditPortfolio())return;
            const portfolioId=appData.id;
            const connected=await api('/api/my-connected-platforms').then(d=>d.items).catch(()=>[]);
            if(appData.id!==portfolioId||!canEditPortfolio())return;
            const groups=[['Engineering & management',[['gantt','Gantt planning'],['bom','Bill of Materials'],['requirements','Requirements'],['risk','Risk register'],['validation','Test & validation'],['issues','Issue tracker'],['ftc-team','FIRST Tech Challenge team']]],['Documents & data',[['spreadsheet','Excel spreadsheet'],['calculations','Technical calculations'],['text','Custom module'],['case-study','Case study'],['connections','Connected platforms'],['code','Code samples'],['finance','Finance & charts'],['resources','Team resources']]],['Creative & community',[['artworks',isBookPortfolio(appData)?'Book pages':'Media gallery'],['music','Music'],['community','Community engagement'],['jobs','Jobs & opportunities'],['courses','Courses']]]];
            groups.push(['Documents',[['file-document','PDF document']]]);
            if(appData.template==='ftc-archive'||window.PortfolioCreation.roboticsCode(appData.template))groups[0][1]=groups[0][1].filter(([key])=>key!=='ftc-team');
            groups[2][1].unshift(['photo-gallery','Photo canvas']);
            groups.unshift(['Professional workflows',[...Object.entries(window.NexoviaCreativeLibrary.labels),['commission-set','Commission packages']]]);
            if(appData.template==='researcher')groups[1][1].unshift(['dataset','Dataset versions']);
            if(appData.template==='architect')groups[1][1].unshift(['drawing','Drawing revisions']);
            const salesTemplate=hasCatalogue(appData);
            if(salesTemplate)groups.unshift(['Sales catalogue',[['sale-listing',isBookPortfolio(appData)?'Book listing':'Sales listing']]]);
            let selected='text';const built={finance:'finance',resources:'resources',artworks:'art',music:'music',community:null,jobs:'jobs',
                courses:'courses',commissions:'commissions',projects:null,certs:'certs',goals:null,upcoming:null,todos:'todos',interests:null,archive:null};
            groups.push(['Restore a built-in module',[
                ['projects','Active projects'],['certs','Certificates and studies'],['goals','Goals'],['upcoming','Upcomings'],
                ['todos','To-do list'],['interests','Interests and skills'],['archive','Completed projects'],['commissions','Main commissions']
            ]]);
            const shown=getVisibleSections();
            const restore=[];
            for(const group of groups){
                group[1]=group[1].filter(([key,label])=>{
                    if(!Object.hasOwn(built,key))return true;
                    if(!shown.includes(key)){
                        const name=getSectionLabel(key);
                        restore.push([key,name===label?label:name+' ('+label+')']);
                    }
                    return false;
                });
            }
            if(restore.length)groups.unshift(['Built-in sections · Add or restore',restore]);
            const body=openModal({title:'Add module',wide:true,saveLabel:'Add module',bodyHTML:`<div class="field"><label for="module-search">Search modules</label><div class="module-search-row"><input class="input" id="module-search" placeholder="Search modules…" aria-controls="module-library"><button type="button" class="btn btn-surface btn-sm" id="module-clear" hidden>Clear</button></div><small role="status" id="module-results"></small></div><div id="module-library">${groups.map(([group,items])=>`<div class="module-group"><h4>${esc(group)}</h4><div class="module-grid">${items.map(([k,label])=>`<button type="button" class="btn btn-surface module-choice" data-kind="${k}" aria-pressed="${k==='text'}">${workspaceIcon(['sale-listing','case-study','ftc-team'].includes(k)?'case':k==='photo-gallery'?'image':k==='file-document'?'file':k)}${esc(label)}</button>`).join('')}</div></div>`).join('')}</div><div class="field" id="module-title-field"><label>Module name</label><input class="input" id="custom-new" maxlength="100" value="Custom module"></div><fieldset id="module-connections" hidden><legend>Import connected identities</legend>${connected.map((item,i)=>`<label class="toggle-row">${esc(item.provider)}${item.provider==='Twitch'?' channel link':''} · ${esc(item.label)} <input type="checkbox" data-import-identity="${i}"></label>`).join('')||'<p>Connect an account in Manage External Apps first.</p>'}<p>The new module starts private. Publish it only if you want to share these identities.</p></fieldset>`,onSave:()=>{if(!canEditPortfolio())return false;if(body.querySelector('.module-choice[aria-pressed="true"]')?.hidden){showToast('Select a visible module');return false;}if(selected==='sale-listing')return addListing();if(Object.hasOwn(built,selected)){if(appData.id!==portfolioId||layoutLocked()){showToast('Layout unavailable. Reopen Add module when editing is available.');return false;}appData.hiddenSections=appData.hiddenSections.filter(k=>k!==selected);if(built[selected])appData.modules[built[selected]]=true;saveData();renderAll();return;}const title=body.querySelector('#custom-new').value.trim();if(!title){showToast('Enter a module name');return false;}if(appData.customSections.length>=30){showToast('Maximum 30 custom sections');return false;}const items=selected==='connections'?[...body.querySelectorAll('[data-import-identity]:checked')].map(input=>{const source=connected[Number(input.dataset.importIdentity)];return {title:source.provider,text:source.label,url:source.url};}):[];if(selected==='case-study')items.push(...window.PortfolioCreation.caseStudyItems());if(selected==='connections'&&!items.length){showToast('Choose a connected platform');return false;}const id='custom_'+uid();appData.customSections.push({id,title,private:true,items,...(selected==='commission-set'?{commissionSet:emptyCommissionSet()}:Object.hasOwn(window.NexoviaCreativeLibrary.labels,selected)?{creativeWork:window.NexoviaCreativeLibrary.empty(selected)}:['drawing','dataset'].includes(selected)?{revisionKind:selected,versions:[]}:selected==='photo-gallery'?{photoGallery:window.NexoviaPhotos.empty()}:selected==='spreadsheet'?{spreadsheet:{sheets:[]}}:selected==='code'?{format:'code'}:selected==='file-document'?{document:{file:'',allowDownload:false}}:selected==='ftc-team'?{ftcTeam:{number:'',season:'',summary:'',pdf:''}}:['text','connections','case-study'].includes(selected)?{}:{engineering:{kind:selected,rows:[],downloads:false,hidePrices:true}})});appData.sectionOrder.push(id);saveData();renderAll();}});
            const search=body.querySelector('#module-search');
            const clear=body.querySelector('#module-clear');
            const results=body.querySelector('#module-results');
            const choices=[...body.querySelectorAll('.module-choice')];
            const save=document.getElementById('modal-save-btn');
            function filterModules(){
                const query=search.value.toLowerCase().trim();

                for(const choice of choices){
                    const text=choice.textContent.toLowerCase();
                    choice.hidden=!matchesModerationSearch(query,text);
                }
                body.querySelectorAll('.module-group').forEach(group=>{
                    group.hidden=!group.querySelector('.module-choice:not([hidden])');
                });
                const count=choices.filter(choice=>!choice.hidden).length;
                clear.hidden=!search.value;
                const current=choices.find(choice=>choice.getAttribute('aria-pressed')==='true');
                save.disabled=!current||current.hidden;
                results.textContent=!query?'':!count?'No modules found. Try fewer words or clear the search.':
                    count+(count===1?' match':' matches')+(save.disabled?' · Choose a module to continue.':'');
            }
            search.oninput=filterModules;
            clear.onclick=()=>{search.value='';filterModules();search.focus();};
            filterModules();
            body.querySelectorAll('.module-choice').forEach(b=>b.onclick=()=>{selected=b.dataset.kind;body.querySelectorAll('.module-choice').forEach(x=>x.setAttribute('aria-pressed',String(x===b)));body.querySelector('#custom-new').value=b.textContent.trim();body.querySelector('#module-title-field').hidden=Object.hasOwn(built,selected)||selected==='sale-listing';if(salesTemplate)toggleListingPicker(selected==='sale-listing');body.querySelector('#module-connections').hidden=selected!=='connections';filterModules();});
            let listingPicker, listingSelect, listingRequest;
            function toggleListingPicker(show){
                listingPicker.hidden=!show;
                if(!show||listingRequest)return;
                listingRequest=api('/sales/'+encodeURIComponent(portfolioId)+'?view=editor-modules')
                    .then(({listings})=>{
                        listingSelect.replaceChildren(new Option(listings.length?'Choose a listing':'No saved listings yet',''));
                        for(const item of listings){
                            listingSelect.add(new Option(item.title+(item.available?'':' · Hidden'),String(item.id)));
                        }
                        if(Number.isSafeInteger(initialListingId))listingSelect.value=String(initialListingId);
                        listingSelect.disabled=!listings.length;
                    }).catch(()=>{
                        listingSelect.replaceChildren(new Option('Could not load listings. Reopen to retry.',''));
                        listingRequest=null;
                    });
            }
            async function addListing(){
                if(appData.id!==portfolioId||!canEditPortfolio())return false;
                const id=Number(listingSelect.value);
                if(!Number.isSafeInteger(id)||id<1){showToast('Choose a saved listing');return false;}
                if(appData.customSections.some(section=>section.saleListingId===id)){
                    showToast('This listing already has a module');return false;
                }
                if(appData.customSections.length>=30){showToast('Maximum 30 custom sections');return false;}
                const key='custom_'+uid();
                appData.customSections.push({id:key,title:'Sales listing',private:!listingPicker.querySelector('[data-publish]').checked,items:[],saleListingId:id});
                appData.sectionOrder.push(key);
                saveData();
                renderAll();
                await flushSave();
                document.getElementById('sec-'+key)?.scrollIntoView({block:'nearest'});
                showToast('Listing added to your portfolio draft');
            }
            if(salesTemplate){
                listingPicker=document.createElement('div');
                listingPicker.hidden=true;
                listingPicker.innerHTML=`<label class="field">Saved item or bundle<select class="select" disabled><option value="">Loading listings…</option></select></label><label class="toggle-row">Show this module when published<input type="checkbox" data-publish checked></label><a class="link-chip" href="/sales/${encodeURIComponent(portfolioId)}">Manage catalogue listings</a>`;
                listingSelect=listingPicker.querySelector('select');
                body.querySelector('#module-title-field').after(listingPicker);
                if(Number.isSafeInteger(initialListingId))body.querySelector('[data-kind="sale-listing"]').click();
            }
            const github=document.createElement('div');
            body.prepend(github);
            const portfolio=appData;
            githubImportControl(github,repo=>{
                if(appData!==portfolio||!canEditPortfolio())return false;
                const sections=portfolio.customSections;
                if(sections.length>=60){showToast('Maximum 60 custom sections');return false;}
                const id='custom_'+uid();
                sections.push({id,title:'GitHub · '+repo.slug,private:true,items:[{title:repo.slug,text:repo.description,url:repo.url}]});
                portfolio.sectionOrder.push(id);saveData();closeModal();renderAll();
            });

        }
        async function githubImportControl(container,onImport){
            try{
                const state=await api('/api/github-connection');
                if(!container.isConnected)return;
                container.textContent=state.connected?'GitHub connected · '+state.login+' ':'GitHub ';
                const button=document.createElement('button');
                button.type='button';button.className='btn btn-surface btn-sm';
                button.textContent=state.connected?'Import repository':'Connect GitHub';
                button.disabled=!state.connected&&!state.configured;
                container.append(button);
                if(button.disabled)container.append(' · Setup pending');
                button.onclick=()=>{
                    if(!state.connected){openExternalApps();return;}
                    button.disabled=true;
                    const panel=document.createElement('div');
                    panel.innerHTML='<label>Public repository<select class="input" aria-label="Public GitHub repositories"></select></label><button class="btn btn-surface btn-sm" type="button" data-more>More repositories</button><label>Or enter owner/repository<input class="input" maxlength="140"></label><button class="btn btn-primary btn-sm" type="button" data-import>Add repository</button><p role="status"></p>';
                    container.append(panel);
                    const status=panel.querySelector('p'), list=panel.querySelector('select'), more=panel.querySelector('[data-more]');
                    let page=1;
                    async function load(){
                        more.disabled=true;
                        try{
                            const result=await api('/api/github-import?page='+page);
                            if(!list.options.length)list.add(new Option('Choose a repository',''));
                            for(const repo of result.items)list.add(new Option(repo.slug,repo.slug));
                            more.hidden=!result.more;page++;
                        }catch(error){status.textContent=error.message;}finally{more.disabled=false;}
                    }
                    more.onclick=load;load();
                    const add=panel.querySelector('[data-import]');
                    add.onclick=async()=>{
                        const slug=panel.querySelector('input').value.trim()||list.value;
                        if(!slug){status.textContent='Pick a public repository first.';return;}
                        add.disabled=true;
                        try{
                            const repo=await api('/api/github-repository?repo='+encodeURIComponent(slug));
                            if(!panel.isConnected)return;
                            if(onImport(repo)!==false){panel.remove();button.disabled=false;}
                        }catch(error){status.textContent=error.message;}finally{add.disabled=false;}
                    };
                };
            }catch(error){container.textContent='GitHub status could not load.';}
        }

        function editPhotoGallery(section) {
            const portfolio=appData;
            window.NexoviaPhotos.edit(section,{openModal,esc,showToast,upload:readMediaFile,
                canSave:()=>canEditPortfolio()&&appData===portfolio&&portfolio.customSections.includes(section),
                save:()=>{delete portfolio.customTitles[section.id];saveData();renderAll();}});
        }

        function renderPhotoGallery(element,section,key) {
            element.innerHTML=`<div class="section-head custom-section-head"><h3>
                <span>${esc(getSectionLabel(key))}</span>${privacyPill(key)}</h3>
                ${canEditPortfolio()?'<button type="button" class="btn btn-surface" data-edit-gallery>Edit gallery</button>':''}</div>
                ${section.photoGallery.photos.length?'<div class="photo-canvas" aria-label="Photo gallery"></div>':'<div class="card section-empty">Nothing added yet.</div>'}`;
            const board=element.querySelector('.photo-canvas');
            if(board)window.NexoviaPhotos.render(board,section.photoGallery,{open:openLightbox});
            const edit=element.querySelector('[data-edit-gallery]');
            if(edit)edit.onclick=()=>editPhotoGallery(section);
        }

        const textShapes={square:'Square corners',rounded:'Rounded corners',soft:'Extra rounded corners'};
        function textShapeOptions(shape) {
            return Object.entries(textShapes).map(([key,label])=>
                `<option value="${key}" ${key===(shape||'rounded')?'selected':''}>${label}</option>`).join('');
        }

        function fileDownloadURL(url,pid=appData.id){
            return url+'?download=1&portfolio='+encodeURIComponent(pid);
        }

        const roboticsFields={
            FTC:[
                ['strategy','Game strategy','Which scoring opportunities and constraints shaped the robot?'],
                ['design','Engineering process','Compare prototypes, calculations and design trade-offs.'],
                ['controls','Code and controls','Explain autonomous routines, sensors and driver controls.'],
                ['testing','Testing and iteration','Record measurements, failures and the change you tested next.'],
                ['outreach','Connections and outreach','How did your team share STEM skills or learn from others?'],
                ['sustainability','Team development','Describe training, resources and plans for next season.'],
                ['safety','Safety and credits','Explain safe practices and acknowledge outside help.']
            ],
            FRC:[
                ['strategy','Game and alliance strategy','What role does the robot play alongside alliance partners?'],
                ['systems','Robot systems','Describe mechanisms, electronics, CAD and design trade-offs.'],
                ['controls','Autonomous and controls','Explain programming, vision and driver feedback.'],
                ['testing','Reliability and pit work','Compare test results and describe repairs between matches.'],
                ['impact','Community impact','Give dated examples and explain how you measured outcomes.'],
                ['sustainability','Team continuity','Describe training, partnerships and knowledge transfer.'],
                ['safety','Safety and credits','Describe shop and pit safety and credit mentors and partners.']
            ],
            FLL:[
                ['edition','Edition and event','Which local format, division and season are you following?'],
                ['project','Team project','What problem did you choose and who could benefit?'],
                ['research','Research and solution','Describe your sources, prototype and feedback from others.'],
                ['design','Robot design and code','How do your attachments and programs work together?'],
                ['missions','Mission strategy','Explain your runs, shared field goals or mission choices.'],
                ['testing','Practice and improvements','What changed after testing the project or robot?'],
                ['values','Core Values','Share examples of inclusion, teamwork, discovery, innovation, impact and fun.']
            ]
        };

        function editFtcTeam(section){
            const portfolio=appData;
            const data=section.ftcTeam;
            const locked=!!window.PortfolioCreation.roboticsCode(portfolio.template);
            const code=window.PortfolioCreation.roboticsCode(portfolio.template)||'FTC';
            const fields=roboticsFields[code];
            const form=openModal({title:code+' team portfolio',bodyHTML:
                '<p>'+(code==='FTC'?'':'Experimental. ')+'Use only the sections that fit your event. Leave others blank. <a target="_blank" rel="noopener" href="/guide#guide-'+code+'">Team guide</a></p>'+
                '<label>Team number<input class="input" data-ftc-number inputmode="numeric" maxlength="6" '+(locked?'readonly ':'')+'value="'+esc(data.number)+'"></label>'+
                (!locked&&portfolio.template!=='ftc-archive'?'<label class="walkthrough-choice"><input type="checkbox" data-link-team '+(data.linkTeam?'checked':'')+'><span>Link my verified FTC team<small>Only a current member or maker can link a matching public team. A number alone is a reference.</small></span></label>':'')+
                '<label>Season<input class="input" data-ftc-season maxlength="60" value="'+esc(data.season)+'"></label>'+
                '<label>Portfolio summary<textarea class="textarea" data-ftc-summary maxlength="2000">'+esc(data.summary)+'</textarea></label>'+
                '<details class="creation-extras"><summary>Engineering &amp; team notes · '+fields.filter(([k])=>data.notes?.[k]).length+' of '+fields.length+' filled</summary>'+
                fields.map(([key,label,hint])=>'<details class="creation-extras"><summary>'+label+'</summary><label>'+hint+'<textarea class="textarea" data-note="'+key+'" maxlength="2000">'+esc(data.notes?.[key]||'')+'</textarea></label></details>').join('')+
                '</details><details class="creation-extras"><summary>Events &amp; history</summary>'+
                '<label>Number of times the team participated<input class="input" type="number" min="0" max="10000" data-ftc-participations value="'+(data.participations||0)+'"></label>'+
                '<label>Recent matches or events<textarea class="textarea" data-ftc-matches maxlength="3000">'+esc(data.matches||'')+'</textarea></label>'+
                '<label>Team history<textarea class="textarea" data-ftc-history maxlength="3000">'+esc(data.history||'')+'</textarea></label>'+
                '</details><details class="creation-extras"><summary>Portfolio PDF'+(data.pdf?' · attached':'')+'</summary>'+
                '<label class="upload-btn">Team portfolio PDF<input data-ftc-file type="file" accept="application/pdf,.pdf"></label>'+
                '<label><input data-ftc-clear type="checkbox"> Remove existing PDF</label>'+
                '<label><input data-ftc-download type="checkbox" '+(data.allowDownload?'checked':'')+'> Allow viewers to download the PDF</label></details>',
                onSave:async()=>{
                    const value=key=>form.querySelector('[data-ftc-'+key+']').value.trim();
                    const number=value('number');
                    if(!/^[1-9][0-9]{0,5}$/.test(number)){showToast('Enter your team number using 1 to 6 digits.');return false;}
                    if(!form.querySelector('[data-ftc-participations]').reportValidity())return false;
                    let pdf=form.querySelector('[data-ftc-clear]').checked?'':data.pdf;
                    const file=form.querySelector('[data-ftc-file]').files[0];
                    if(file){
                        const media=await readMediaFile(file);
                        if(media?.kind!=='pdf'){showToast('Choose a PDF.');return false;}
                        pdf=media.data;
                    }
                    if(appData!==portfolio||!portfolio.customSections.includes(section)||!canEditPortfolio())return false;
                    const notes=Object.fromEntries(fields.map(([key])=>[key,form.querySelector('[data-note="'+key+'"]').value.trim()]).filter(([,text])=>text));
                    section.ftcTeam={number,pdf,notes,linkTeam:!!form.querySelector('[data-link-team]')?.checked,season:value('season'),summary:value('summary'),matches:value('matches'),
                        history:value('history'),participations:Number(value('participations')),
                        allowDownload:form.querySelector('[data-ftc-download]').checked};
                    saveData();renderAll();
                }});
        }

        function renderFtcTeam(section,module){
            const team=module.ftcTeam;
            const code=window.PortfolioCreation.roboticsCode(appData.template)||'FTC';
            section.innerHTML='<div class="section-head">'+renderSectionTitleHTML(module.id)+'</div><div class="card">';
            const card=section.querySelector('.card');
            card.classList.add('robot-team');
            const links=elementRow(),tools=elementRow();
            function elementRow(){
                const row=document.createElement('div');row.className='robot-actions';return row;
            }
            function action(label,href,run){
                const control=document.createElement(href?'a':'button');
                control.className='btn btn-surface';control.textContent=label;
                if(href)control.href=href;
                else {control.type='button';control.onclick=run;}
                (href?links:tools).append(control);
            }
            if(/^[1-9][0-9]{0,5}$/.test(team.number)){
                const identity=document.createElement('strong');
                identity.textContent=code+' team '+team.number+(code==='FTC'?'':' (experimental template)');
                card.append(identity);
                if(code==='FTC'){
                    const archive=appData.template==='ftc-archive';
                    const current=appData.template==='ftc-team';
                    const linked=appData.ftcLinks?.[team.number];
                    const status=document.createElement('span');
                    status.className='badge';
                    status.textContent=current?'Unverified team':archive?'Past season · archive':'Team number reference';
                    if(publicViewing||(!owner&&!collaborator)){
                        if(current&&appData.ftcVerified===true){
                            status.textContent='Verified FTC team';status.classList.add('badge-success');
                        }else if(!current&&typeof linked==='string'){
                            status.textContent=archive?'Past season · linked':'Linked team';
                            action('Verified FTC team #'+team.number,'/?portfolio='+encodeURIComponent(linked));
                        }
                    }else{
                        status.textContent=current?'Check verification in team management':archive?'Past season · archive':team.linkTeam?'Link checked on public view':'Number only';
                    }
                    card.append(status);
                }
                if(code!=='FLL')action('Team results','https://'+code.toLowerCase()+'-events.firstinspires.org/team/'+team.number);
            }
            const notes=document.createElement('details');
            notes.className='creation-extras';
            const heading=document.createElement('summary');
            heading.textContent=code==='FLL'?'Project & team notes':'Engineering & team notes';
            notes.append(heading);
            for(const [label,value] of [['Season',team.season],['Summary',team.summary],['Participations',team.participations],
                                        ['Recent matches or events',team.matches],['History',team.history],...roboticsFields[code].map(([key,label])=>[label,team.notes?.[key]])]){
                if(!value)continue;
                const line=document.createElement('p');line.style.whiteSpace='pre-wrap';line.style.overflowWrap='anywhere';const title=document.createElement('strong');title.textContent=label;
                line.append(title,document.createElement('br'),value);
                (roboticsFields[code].some(([,name])=>name===label)?notes:card).append(line);
            }
            if(notes.childElementCount>1)card.append(notes);
            if(code==='FTC'&&ftcTargets.includes(appData.id)){
                const target=appData.id;
                action('Contact FTC team',null,async()=>{
                    try{
                        const result=await api('/api/ftc-contact',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({portfolio:target})});
                        const address=new URL(result.url);
                        if(address.protocol==='https:'&&confirm('Open the team contact page at '+address.hostname+'? You are leaving Nexovia Hub. Keep personal details private and involve your coach.'))location.assign(address.href);
                    }catch(error){showToast(error.message);}
                });
                links.append(tools.lastElementChild);
            }
            if(links.childElementCount||team.pdf)card.append(links);
            for(const award of appData.ftcAwardSummary||[]){
                const line=document.createElement('p');line.textContent='Verified award · '+award.name+' × '+award.count;card.append(line);
            }
            if(/^\/media\/pdf\/[a-f0-9]{40}\.pdf$/.test(team.pdf)){
                action('Open team portfolio PDF',team.pdf);
                if(team.allowDownload)action('Download PDF',fileDownloadURL(team.pdf));
            }
            if(canEditPortfolio()){
                card.append(tools);
                action('Edit '+code+' team details',null,()=>editFtcTeam(module));
                if(window.PortfolioCreation.roboticsCode(appData.template)){
                    action('Invite team members',null,()=>openTeamInvitations(appData.id));
                    action(code+' team management & verification',null,()=>openFtcManagement(appData.id));
                }
            }
        }

        async function openFtcManagement(pid){
            try{
                await flushSave();
                const data=await api('/api/ftc-team?portfolio='+encodeURIComponent(pid));
                const form=openModal({title:data.program+' team management',bodyHTML:
                    (ftcPilot&&data.program==='FTC'?pilotHelp:teamHelp+'<p>Choose an admin as captain. To invite a mentor, select a known account in Team members and choose Mentor. Only verified adults can accept. Team badges never unlock sensitive material such as distressing news. Sexual content is banned.</p>')+
                    (data.original?'<details class="creation-extras"><summary>Verified '+esc(data.program)+' Team Maker</summary><p>Staff check the original team maker and official team page. Approval gives the maker a combined 2 GB on the free plan, once per account. Members get a team badge. Use a public team page without personal details.</p>'+
                        (data.maker_status?'<p>Review status · '+esc(data.maker_status)+'</p>':'<label>Official team page<input class="input" type="url" maxlength="500" placeholder="https://" data-maker-source></label>'+(data.program==='FTC'?'<label>Team contact email<input class="input" type="email" data-review-email required autocomplete="off" maxlength="254"></label><label>Team Discord username (optional)<input class="input" data-review-discord maxlength="32" autocomplete="off" placeholder="Without @"></label><small>Use a team-managed address and handle. Only reviewers can see these fields. We clear them after the decision. You can publish before approval.</small>':'')+'<button class="btn btn-primary" data-maker-submit>Request team verification</button>')+'</details>':'')+
                    (data.contact_owner?'<div class="card"><strong>Sponsor button · '+(data.offers?'On':'Off')+'</strong><p>Optional on your public FTC portfolio. Email-confirmed offers appear only in Chats for team admins. Verify organisations with a coach. Disabling clears these notices.</p>'+
                        (data.offers||data.offer_allowed?'<button type="button" class="btn btn-surface" data-toggle-offers>'+(data.offers?'Disable and clear':'Enable sponsor button')+'</button>':'Unavailable under your contact settings.')+'</div>':'')+
                    (data.contact_owner?'<details class="creation-extras"><summary>FTC team contact · '+(data.contact_state||'off')+'</summary><p>Submit your official team contact page. Staff check registration and team authority. Approved FTC members can visit the page once your team is public. Do not share personal details.</p>'+
                        (data.contact_state?'<button type="button" data-stop-contact class="btn btn-surface">Withdraw team contact</button>':'<label>Team contact page<input class="input" type="url" maxlength="500" data-team-url placeholder="https://"></label><button type="button" class="btn btn-primary" data-enable-contact>Request verification</button>')+'</details>':'')+
                    (data.can_appoint?'<label>Team captain<select class="input" data-captain><option value="">No captain</option>'+data.admins.map(m=>'<option value="'+esc(m.id)+'" '+(data.captain===m.id?'selected':'')+'>'+esc(m.name)+'</option>').join('')+'</select></label><button class="btn btn-surface" data-save-captain>Save team captain</button>':'')+
                    '<h3>Award review</h3>'+data.awards.map(award=>'<p>'+esc(award.name)+' × '+award.count+' · '+esc(award.status)+'</p>').join('')+
                    '<label>Award name<input class="input" data-award maxlength="120"></label>'+
                    '<label>Total times won<input class="input" type="number" min="1" max="250" data-count value="1"></label>'+
                    '<label>Official results or evidence URL<input class="input" type="url" data-evidence maxlength="500"></label>'+
                    '<button class="btn btn-primary" data-request-award>Request award review</button>'});
                const send=async payload=>{
                    try{
                        await api('/api/ftc-team',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({portfolio:pid,...payload})});
                        await openFtcManagement(pid);
                    }catch(error){showToast(error.message);}
                };
                form.querySelector('[data-maker-submit]')?.addEventListener('click',()=> {
                    const email=form.querySelector('[data-review-email]');
                    if(email&&!email.reportValidity())return;
                    send({action:'maker',evidence:form.querySelector('[data-maker-source]').value.trim(),email:email?.value.trim(),discord:form.querySelector('[data-review-discord]')?.value.trim()});
                });
                form.querySelector('[data-toggle-offers]')?.addEventListener('click',()=>{
                    if(!data.offers||confirm('Disable sponsorship enquiries and clear all sponsor notices?'))send({action:'offers',enabled:!data.offers});
                });
                form.querySelector('[data-enable-contact]')?.addEventListener('click',()=>send({action:'contact',evidence:form.querySelector('[data-team-url]').value.trim()}));
                form.querySelector('[data-stop-contact]')?.addEventListener('click',()=>send({action:'withdraw_contact'}));
                const captain=form.querySelector('[data-save-captain]');
                if(captain)captain.onclick=()=>send({action:'captain',captain:form.querySelector('[data-captain]').value});
                form.querySelector('[data-request-award]').onclick=()=>send({action:'award',name:form.querySelector('[data-award]').value,
                    count:Number(form.querySelector('[data-count]').value),evidence:form.querySelector('[data-evidence]').value});
            }catch(error){showToast(error.message);}
        }

        function editDocument(section){
            const portfolio=appData;
            const form=openModal({title:'Manage document',bodyHTML:`<label>Module title<input class="input" data-title maxlength="100" value="${esc(section.title)}"></label>
                <label class="upload-btn">Choose PDF<input data-file type="file" accept=".pdf,application/pdf"></label>
                <label><input data-remove type="checkbox"> Remove existing PDF</label>
                <label><input data-download type="checkbox" ${section.document.allowDownload?'checked':''}> Allow viewers to download the PDF</label>
                <label><input data-private type="checkbox" ${section.private?'checked':''}> Private module</label>`,
                onSave:async()=>{
                    const title=form.querySelector('[data-title]').value.trim();
                    if(!title)return false;
                    let file=form.querySelector('[data-remove]').checked?'':section.document.file;
                    const upload=form.querySelector('[data-file]').files[0];
                    if(upload){const media=await readMediaFile(upload);if(media?.kind!=='pdf')return false;file=media.data;}
                    if(appData!==portfolio||!portfolio.customSections.includes(section)||!canEditPortfolio())return false;
                    section.title=title;section.private=form.querySelector('[data-private]').checked;
                    section.document={file,allowDownload:form.querySelector('[data-download]').checked};
                    saveData();renderAll();
                }});
        }

        function renderDocument(sec,section){
            const file=section.document.file;
            sec.innerHTML='<div class="section-head">'+renderSectionTitleHTML(section.id)+'</div>';
            const card=document.createElement('div');card.className='card';
            if(file){
                const preview=document.createElement('a');preview.href=file;preview.textContent='Open PDF';preview.className='btn btn-surface';card.append(preview);
                if(section.document.allowDownload){
                    const download=document.createElement('a');download.href=fileDownloadURL(file);
                    download.textContent='Download PDF';download.className='btn btn-surface';card.append(download);
                }
            }else card.textContent='Nothing added yet.';
            if(canEditPortfolio()){
                const edit=document.createElement('button');edit.type='button';edit.className='btn btn-surface';
                edit.textContent='Edit document';edit.onclick=()=>editDocument(section);card.append(edit);
            }
            sec.append(card);
        }

        function editCustomSection(key){
            if(!canEditPortfolio())return;
            const original=appData.customSections.find(x=>x.id===key);if(!original)return;
            if(original.creativeWork||original.commissionSet){
                const portfolio=appData;
                const modal=openModal({title:'Module settings',bodyHTML:'<label>Module name<input class="input" data-module-name maxlength="100" value="'+esc(original.title)+'"></label><label><input type="checkbox" data-module-private'+(original.private?' checked':'')+'> Private module</label>',saveLabel:'Save module settings',onSave:()=>{
                    if(!canEditPortfolio()||appData!==portfolio||!portfolio.customSections.includes(original))return false;
                    const title=modal.querySelector('[data-module-name]').value.trim();
                    if(!title){showToast('Enter a module name.');return false;}
                    original.title=title;original.private=modal.querySelector('[data-module-private]').checked;
                    saveData();renderAll();
                }});
                return;
            }
            if(original.saleListingId){location.assign('/sales/'+encodeURIComponent(appData.id)+'?edit='+original.saleListingId);return;}if(original.photoGallery)return editPhotoGallery(original);if(original.ftcTeam)return editFtcTeam(original);if(original.document)return editDocument(original);if(original.revisionKind)return editVersions(original);if(original.engineering)return editEngineering(original);if(original.spreadsheet)return editSpreadsheet(original);
            const d=JSON.parse(JSON.stringify(original));
            const body=openModal({title:'Customize section',wide:true,bodyHTML:`<div class="field"><label>Section name</label><input class="input" id="cs-title" maxlength="100" value="${esc(getSectionLabel(key))}"></div><label class="toggle-row">Private (excluded from publication)<input type="checkbox" id="cs-private" ${d.private?'checked':''}></label><div id="cs-items"></div><button class="btn btn-primary" id="cs-add">+ Add item</button> <button class="btn btn-surface" id="cs-delete">Delete section</button>`,onSave:()=>{const title=body.querySelector('#cs-title').value.trim();if(!title||d.items.some(it=>!it.title.trim())){showToast('Enter all titles');return false;}for(const it of d.items){it.title=it.title.trim();it.url=(it.url||'').trim();if(it.url){try{const u=window.PortfolioUI.portfolioLink(it.url);if(!u)throw Error();it.url=u.href;}catch(e){showToast('Enter valid HTTPS links');return false;}}}d.title=title;d.private=body.querySelector('#cs-private').checked;Object.assign(original,d);delete appData.customTitles[key];saveData();renderAll();}});
            const draw=()=>{const el=body.querySelector('#cs-items');el.innerHTML=d.items.map((it,i)=>`<div class="card" style="margin:10px 0"><strong>Item ${i+1}</strong> <button class="btn btn-surface btn-xs" data-remove="${i}">Remove</button> <button class="btn btn-surface btn-xs" data-up="${i}" ${i===0?'disabled':''}>↑</button> <button class="btn btn-surface btn-xs" data-down="${i}" ${i===d.items.length-1?'disabled':''}>↓</button><div class="field"><label>Title</label><input class="input" maxlength="120" data-f="title" data-i="${i}" value="${esc(it.title)}"></div><div class="field"><label>Content</label><textarea class="textarea" maxlength="20000" data-f="text" data-i="${i}">${esc(it.text||'')}</textarea></div><div class="field"><label>Text box shape<select class="select" data-f="shape" data-i="${i}">${textShapeOptions(it.shape)}</select></label></div><div class="field"><label>HTTPS link (optional)</label><input class="input" maxlength="2048" data-f="url" data-i="${i}" value="${esc(it.url||'')}"></div></div>`).join('');el.querySelectorAll('[data-f]').forEach(x=>x.oninput=()=>d.items[+x.dataset.i][x.dataset.f]=x.value);el.querySelectorAll('[data-remove]').forEach(x=>x.onclick=()=>{d.items.splice(+x.dataset.remove,1);draw();});const move=(i,n)=>{[d.items[i],d.items[i+n]]=[d.items[i+n],d.items[i]];draw();};el.querySelectorAll('[data-up]').forEach(x=>x.onclick=()=>move(+x.dataset.up,-1));el.querySelectorAll('[data-down]').forEach(x=>x.onclick=()=>move(+x.dataset.down,1));};draw();body.querySelector('#cs-add').onclick=()=>{if(d.items.length>=100)return showToast('Maximum 100 items');d.items.push({title:'',text:'',url:''});draw();body.querySelectorAll('[data-f="title"]')[d.items.length-1].focus();};body.querySelector('#cs-delete').onclick=()=>{if(!confirm('Delete this section and all items?'))return;appData.customSections=appData.customSections.filter(x=>x.id!==key);appData.sectionOrder=appData.sectionOrder.filter(x=>x!==key);appData.hiddenSections=appData.hiddenSections.filter(x=>x!==key);delete appData.customTitles[key];saveData();closeModal();renderAll();};
        }
        function editTextShape(section,index){
            const item=section.items[index];
            if(!item||!canEditPortfolio())return;
            const portfolio=appData;
            const body=openModal({title:'Text box shape',bodyHTML:
                `<label>Shape<select class="select" data-shape>${textShapeOptions(item.shape)}</select></label>`,
                onSave:()=>{
                    if(!canEditPortfolio()||appData!==portfolio||!portfolio.customSections.includes(section)||
                            section.items[index]!==item)return false;
                    item.shape=body.querySelector('[data-shape]').value;
                    saveData();renderAll();
                }});
            body.querySelector('[data-shape]').focus();
        }

        function quickAddCustomItem(key){
            if(!canEditPortfolio())return;const sec=appData.customSections.find(x=>x.id===key);if(!sec)return;if(sec.items.length>=100)return showToast('Maximum 100 items');
            const body=openModal({title:'Add item — '+getSectionLabel(key),bodyHTML:`${sec.format==='code'?'<p>People can copy shared code. Remove secrets and personal information before posting.</p>':''}<div class="field"><label>Title</label><input class="input" id="quick-title" maxlength="120"></div><div class="field"><label>Content</label><textarea class="textarea" id="quick-text" maxlength="20000" rows="5"></textarea></div><div class="field"><label>Text box shape<select class="select" id="quick-shape">${textShapeOptions()}</select></label></div><div class="field"><label>HTTPS link (optional)</label><input class="input" id="quick-url" maxlength="2048"><small>You can link a public VGen commission page or a Pinterest board here.</small></div>`,onSave:()=>{const title=body.querySelector('#quick-title').value.trim(),text=body.querySelector('#quick-text').value;let url=body.querySelector('#quick-url').value.trim();if(!title){showToast('Enter a title');return false;}if(url){try{const u=window.PortfolioUI.portfolioLink(url);if(!u)throw Error();url=u.href;}catch(e){showToast('Enter a valid HTTPS link');return false;}}sec.items.push({title,text,url,shape:body.querySelector('#quick-shape').value});saveData();renderAll();}});body.querySelector('#quick-title').focus();
        }
        function renderCreativeSection(root, section) {
            const portfolio=appData;
            window.NexoviaCreativeLibrary.render(root,section,{
                esc,openModal,readMediaFile,showToast,confirm,portfolio:portfolio.id,
                heading:()=>renderSectionTitleHTML(section.id),
                editable:canEditPortfolio(),
                canSave:()=>canEditPortfolio()&&appData===portfolio&&portfolio.customSections.includes(section),
                legacyPages:['writer','mangaka'].includes(portfolio.template)?portfolio.artworks:[],
                removeLegacy:pages=>{portfolio.artworks=portfolio.artworks.filter(page=>!pages.includes(page));},
                save:()=>{saveData();renderAll();}
            });
        }
        function renderCustomSection(sec,key){const s=appData.customSections.find(x=>x.id===key);if(!s)return;if(s.commissionSet)return renderCommissionsSection(sec,s);if(s.creativeWork)return renderCreativeSection(sec,s);if(s.ftcTeam)return renderFtcTeam(sec,s);if(s.document)return renderDocument(sec,s);if(s.photoGallery)return renderPhotoGallery(sec,s,key);if(s.saleListingId){sec.dataset.saleListing=s.saleListingId;sec.innerHTML=`<div class="section-head">${renderSectionTitleHTML(key)}</div><div class="card" data-sale-card role="status">Loading listing…</div>`;return;}if(s.revisionKind){sec.dataset.downloadPortfolio=appData.id;sec.innerHTML=revisionHeader(s);return window.NexoviaVersions.render(sec,s,()=>editVersions(s));}if(s.engineering)return renderEngineering(sec,s);if(s.spreadsheet)return renderSpreadsheet(sec,s);const edit=canEditPortfolio();sec.innerHTML=`<div class="section-head custom-section-head"><h3><span>${esc(getSectionLabel(key))}</span>${privacyPill(key)}${edit?`<button type="button" class="btn btn-ghost btn-xs custom-pencil" data-custom-settings title="Edit section (${s.private?'Private':'Public on publish'})" aria-label="Edit section">✎</button>`:''}</h3>${edit?'<button type="button" class="btn btn-primary btn-sm" data-custom-add>Add</button>':''}</div>${edit&&s.format==='code'?'<p>Anyone with access can copy these samples. Remove passwords, tokens and sensitive information before sharing.</p>':''}<div class="grid-2 custom-item-grid">${s.items.map((it,index)=>`<article class="card" data-text-shape="${Object.hasOwn(textShapes,it.shape)?it.shape:'rounded'}"><div class="custom-item-head"><strong>${esc(it.title)}</strong>${edit?`<button type="button" class="btn btn-ghost btn-icon" data-text-shape-edit="${index}" aria-label="Edit text box shape" title="Edit text box shape">${workspaceIcon('edit')}</button>`:''}</div>${s.format==='code'?`<pre style="white-space:pre-wrap;overflow-wrap:anywhere"><code>${esc(it.text||'')}</code></pre>`:`<p style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(it.text||'')}</p>`}${window.PortfolioUI.portfolioLink(it.url)?`<a class="link-chip" href="${esc(safeUrl(it.url))}" target="_blank" rel="noopener noreferrer">Open link</a>`:''}</article>`).join('')}</div>`;if(edit){sec.querySelector('[data-custom-settings]').onclick=()=>editCustomSection(key);sec.querySelector('[data-custom-add]').onclick=()=>quickAddCustomItem(key);sec.querySelectorAll('[data-text-shape-edit]').forEach(button=>button.onclick=()=>editTextShape(s,Number(button.dataset.textShapeEdit)));}}


        function revisionHeader(s){
            return '<div class="section-head"><h3>'+esc(s.title)+privacyPill(s.id)+'</h3>'+(canEditPortfolio()?'<button class="btn btn-surface" data-edit-versions>Manage versions</button>':'')+'</div>';
        }
        function editVersions(section){
            const portfolio=appData;
            const canSave=()=>canEditPortfolio()&&appData===portfolio&&appData.customSections.includes(section);
            if(!canSave())return;
            window.NexoviaVersions.edit(section,{openModal,api,readMediaFile,showToast,pid:portfolio.id,canSave,
                save:()=>{saveData();renderAll();},remove:()=>{portfolio.customSections=portfolio.customSections.filter(s=>s!==section);
                    portfolio.sectionOrder=portfolio.sectionOrder.filter(id=>id!==section.id);saveData();closeModal();renderAll();}});
        }
        function editSpreadsheet(s){if(!canEditPortfolio())return;let sheets=JSON.parse(JSON.stringify(s.spreadsheet.sheets));const pid=appData.id;const body=openModal({title:'Edit spreadsheet',bodyHTML:`<div class="field"><label>Title</label><input class="input" id="sheet-title" maxlength="100" value="${esc(s.title)}"></div><label class="toggle-row">Private<input type="checkbox" id="sheet-private" ${s.private?'checked':''}></label><p>Import .xlsx values (up to 5 sheets, 100 rows and 20 columns each). Original file is not stored. Formulas and macros are not executed.</p><input type="file" accept=".xlsx" id="sheet-file"><p id="sheet-status">${sheets.length} worksheets</p><button class="btn btn-surface" id="sheet-delete">Delete module</button>`,onSave:()=>{if(!canEditPortfolio()||appData.id!==pid)return false;const title=body.querySelector('#sheet-title').value.trim();if(!title)return false;s.title=title;s.private=body.querySelector('#sheet-private').checked;s.spreadsheet={sheets};saveData();renderAll();}});body.querySelector('#sheet-file').onchange=async e=>{const f=e.target.files[0];if(!f)return;if(f.size>2000000){showToast('Maximum 2 MB');return;}const fd=new FormData();fd.append('file',f);fd.append('pid',pid);pendingFileReads++;try{const d=await api('/api/spreadsheet-preview',{method:'POST',body:fd});sheets=d.sheets;body.querySelector('#sheet-status').textContent=sheets.length+' worksheets imported';}catch(err){showToast(err.message);}finally{pendingFileReads--;}};body.querySelector('#sheet-delete').onclick=()=>{if(!confirm('Delete module?'))return;appData.customSections=appData.customSections.filter(x=>x.id!==s.id);appData.sectionOrder=appData.sectionOrder.filter(x=>x!==s.id);saveData();closeModal();renderAll();};}
        function renderSpreadsheet(sec,s){const sheets=s.spreadsheet.sheets;sec.innerHTML=`<div class="section-head"><h3>${esc(s.title)}${privacyPill(s.id)}</h3>${canEditPortfolio()?'<button class="btn btn-surface btn-sm" data-sheet-edit>Edit / import Excel</button>':''}</div><div class="card"><select class="input" data-sheet-select aria-label="Worksheet">${sheets.map((x,i)=>`<option value="${i}">${esc(x.name)}</option>`).join('')}</select><div data-sheet-table style="overflow-x:auto"></div></div>`;const select=sec.querySelector('[data-sheet-select]');const draw=()=>{const sheet=sheets[+select.value];sec.querySelector('[data-sheet-table]').innerHTML=sheet?`<table class="eng-table"><tbody>${sheet.rows.map(row=>`<tr>${row.map(v=>`<td>${esc(v)}</td>`).join('')}</tr>`).join('')}</tbody></table>`:'<p>No worksheet imported.</p>';};select.hidden=!sheets.length;select.onchange=draw;draw();sec.querySelector('[data-sheet-edit]')?.addEventListener('click',()=>editSpreadsheet(s));}
        const extraEngineeringFields={"requirements": [["name", "Requirement"], ["reference", "ID"], ["criteria", "Acceptance criteria"], ["priority", "Priority"], ["status", "Status"], ["assignee", "Responsible person"]], "risk": [["name", "Risk"], ["probability", "Probability (1\u20135)", "number"], ["impact", "Impact (1\u20135)", "number"], ["mitigation", "Mitigation"], ["assignee", "Responsible person"], ["status", "Status"]], "validation": [["name", "Test"], ["reference", "Requirement ID"], ["procedure", "Procedure"], ["expected", "Expected result"], ["actual", "Actual result"], ["status", "Result"]], "issues": [["name", "Issue"], ["reference", "Reference"], ["priority", "Priority"], ["status", "Status"], ["assignee", "Responsible person"], ["resolution", "Resolution"]], "calculations": [["name", "Calculation"], ["equation", "Equation"], ["inputs", "Inputs"], ["result", "Result"], ["unit", "Unit"], ["notes", "Notes"]]};
        function engineeringFields(kind){if(extraEngineeringFields[kind])return extraEngineeringFields[kind];return kind==='gantt'?[['name','Task'],['start','Start','date'],['end','End','date'],['progress','Progress %','number'],['assignee','Assignee'],['dependency','Dependency'],['color','Colour','color']]:[['name','Component'],['part','Part number'],['qty','Quantity','number'],['unit','Unit'],['price','Unit price EUR','number'],['supplier','Supplier'],['status','Status'],['revision','Revision']];}
        function editEngineering(s){if(!canEditPortfolio())return;const d=JSON.parse(JSON.stringify(s.engineering)),fields=engineeringFields(d.kind);const body=openModal({title:'Edit '+s.title,wide:true,bodyHTML:`<div class="field"><label>Title</label><input id="eng-title" class="input" maxlength="100" value="${esc(s.title)}"></div><label class="toggle-row">Private<input id="eng-private" type="checkbox" ${s.private?'checked':''}></label><label class="toggle-row">Allow viewer downloads<input id="eng-download" type="checkbox" ${d.downloads?'checked':''}></label>${d.kind==='bom'?`<label class="toggle-row">Hide prices from viewers<input id="eng-prices" type="checkbox" ${d.hidePrices?'checked':''}></label>`:''}<div id="eng-rows"></div><button class="btn btn-primary" id="eng-add">Add row</button> <button class="btn btn-surface" id="eng-delete">Delete module</button>`,onSave:()=>{const title=body.querySelector('#eng-title').value.trim();if(!title||d.rows.some(r=>!r.name.trim()||(d.kind==='risk'&&![r.probability,r.impact].every(v=>Number.isInteger(+v)&&+v>=1&&+v<=5))||(d.kind==='gantt'&&(!r.start||!r.end||r.start>r.end||!Number.isFinite(+r.progress)||+r.progress<0||+r.progress>100))||(d.kind==='bom'&&(!Number.isFinite(+r.qty)||!Number.isFinite(+r.price)||+r.qty<0||+r.price<0||+r.qty>1e9||+r.price>1e9)))){showToast('Check titles, dates and numeric values');return false;}d.downloads=body.querySelector('#eng-download').checked;d.hidePrices=body.querySelector('#eng-prices')?.checked??true;s.title=title;s.private=body.querySelector('#eng-private').checked;s.engineering=d;saveData();renderAll();}});const draw=()=>{const el=body.querySelector('#eng-rows');el.innerHTML=d.rows.map((r,i)=>`<div class="card" style="margin:8px 0"><button class="btn btn-surface btn-xs" data-del="${i}">Remove</button><div class="grid-2">${fields.map(([k,l,type])=>`<div class="field"><label>${l}</label><input class="input" data-i="${i}" data-k="${k}" type="${type||'text'}" maxlength="200" step="any" value="${esc(r[k]??'')}"></div>`).join('')}</div></div>`).join('');el.querySelectorAll('[data-k]').forEach(x=>x.oninput=()=>d.rows[+x.dataset.i][x.dataset.k]=x.value);el.querySelectorAll('[data-del]').forEach(x=>x.onclick=()=>{d.rows.splice(+x.dataset.del,1);draw();});};draw();body.querySelector('#eng-add').onclick=()=>{if(d.rows.length>=100)return showToast('Maximum 100 rows');d.rows.push(Object.fromEntries(fields.map(([k,l,t])=>[k,t==='number'?(d.kind==='risk'?'1':'0'):t==='color'?'#648f79':''])));draw();};body.querySelector('#eng-delete').onclick=()=>{if(!confirm('Delete module?'))return;appData.customSections=appData.customSections.filter(x=>x.id!==s.id);appData.sectionOrder=appData.sectionOrder.filter(x=>x!==s.id);saveData();closeModal();renderAll();};}
        function engineeringTable(s){const d=s.engineering,fields=engineeringFields(d.kind).filter(([k])=>!(k==='price'&&d.hidePrices&&!canEditPortfolio()));return `<table class="eng-table"><thead><tr>${fields.map(([k,l])=>`<th>${l}</th>`).join('')}${d.kind==='risk'?'<th>Score</th>':''}${d.kind==='bom'&&fields.some(f=>f[0]==='price')?'<th>Total EUR</th>':''}</tr></thead><tbody>${d.rows.map(r=>`<tr>${fields.map(([k])=>`<td>${esc(String(r[k]??''))}</td>`).join('')}${d.kind==='risk'?`<td>${+r.probability*+r.impact}</td>`:''}${d.kind==='bom'&&fields.some(f=>f[0]==='price')?`<td>${(+r.qty*+r.price).toFixed(2)}</td>`:''}</tr>`).join('')}</tbody></table>`;}
        function renderEngineering(sec,s){const d=s.engineering,edit=canEditPortfolio();let chart='';if(d.kind==='gantt'&&d.rows.length){const dates=d.rows.flatMap(r=>[Date.parse(r.start),Date.parse(r.end)]),lo=Math.min(...dates),span=Math.max(86400000,Math.max(...dates)-lo+86400000);chart=`<div class="eng-chart">${d.rows.map(r=>`<div class="eng-task"><span>${esc(r.name)}</span><div class="eng-track"><div style="margin-left:${100*(Date.parse(r.start)-lo)/span}%;width:${100*(Date.parse(r.end)-Date.parse(r.start)+86400000)/span}%;background:${validColor(r.color)||'#648f79'};color:${window.PortfolioUI.colorContrast(validColor(r.color)||'#648f79').ink};--colored-outline:${window.PortfolioUI.colorContrast(validColor(r.color)||'#648f79').halo}">${esc(r.progress)}%</div></div></div>`).join('')}</div>`;}sec.innerHTML=`<div class="section-head"><h3>${esc(s.title)}${privacyPill(s.id)}</h3><div>${edit?'<button class="btn btn-surface btn-sm" data-eng-edit>Edit</button>':''}${edit||d.downloads?'<button class="btn btn-surface btn-sm" data-eng-pdf>Print / PDF</button> <button class="btn btn-surface btn-sm" data-eng-csv>CSV</button>':''}</div></div><div class="card" style="overflow-x:auto">${chart}${engineeringTable(s)}${d.kind==='bom'&&(!d.hidePrices||edit)?`<p>Total: €${d.rows.reduce((a,r)=>a+ +r.qty*+r.price,0).toFixed(2)}</p>`:''}</div>`;sec.querySelector('[data-eng-edit]')?.addEventListener('click',()=>editEngineering(s));sec.querySelector('[data-eng-pdf]')?.addEventListener('click',()=>{document.querySelectorAll('.eng-print').forEach(x=>x.remove());const el=document.createElement('div');el.className='eng-print';el.innerHTML=`<h1>${esc(s.title)}</h1>${chart}${engineeringTable(s)}`;document.body.append(el);window.print();el.remove();});sec.querySelector('[data-eng-csv]')?.addEventListener('click',()=>{const fields=engineeringFields(d.kind).filter(([k])=>!(k==='price'&&d.hidePrices&&!edit));const quote=v=>'"'+String(v??'').replace(/^[\s]*[=+@-]/,"'$&").replace(/"/g,'""')+'"';const csv=[fields.map(f=>quote(f[1])).join(','),...d.rows.map(r=>fields.map(f=>quote(r[f[0]])).join(','))].join('\r\n');const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='engineering.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});}

        async function mountCommunity(sec){
            clearTimeout(sec.pollRefresh);
            const pid=appData.id,url='/api/community?pid='+encodeURIComponent(pid);
            try{const d=await api(url);if(!sec.isConnected||appData.id!==pid)return;
                const now=Date.now();
                const unlocks=(d.polls||[]).map(p=>p.choice!==null?p.change_after*1000:0).filter(at=>at>now&&at<=now+3601000);
                if(unlocks.length)sec.pollRefresh=setTimeout(()=>{if(sec.isConnected&&appData.id===pid)mountCommunity(sec);},Math.min(...unlocks)-now+150);
                const manage=d.manage&&canEditPortfolio();if(!d.enabled&&!manage){sec.hidden=true;document.querySelector('[data-nav-sec="community"]')?.setAttribute('hidden','');return;}sec.hidden=false;
                const send=async q=>{try{await api('/api/community',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({pid,...q})});await mountCommunity(sec);}catch(e){showToast(e.message);}};
                sec.innerHTML=renderSectionTitleHTML('community',manage?'<button class="btn btn-surface btn-sm" data-ce-edit>Manage community</button>':'')+`<p style="white-space:pre-wrap">${esc(d.update||'')}</p>`+(d.enabled?(d.polls||[]).map((p,j)=>`<div class="card"><h3>${esc(p.poll)}</h3>${p.choice!==null&&p.change_after*1000>Date.now()?'<p class="poll-lock-note">You can change your vote one hour after the poll was published.</p>':''}${p.options.map((o,i)=>`<p><button class="btn btn-surface" aria-pressed="${p.choice===i}" data-vote="${j}:${i}" ${!d.allowed||(p.choice!==null&&p.change_after*1000>Date.now())||(p.ends&&p.ends*1000<=Date.now())?'disabled':''}>${esc(o)}</button> ${p.results||manage?Number(p.counts[i]||0)+' votes':''}${p.choice===i?' · Your vote':''}</p>`).join('')}</div>`).join(''):'<p>Community disabled</p>')+(d.enabled&&d.suggestions?(d.allowed?'<textarea class="input" data-suggestion maxlength="2000" placeholder="Suggest a project idea"></textarea><button class="btn btn-primary" data-send>Send suggestion</button>':'<p>Sign in with an eligible account to send suggestions.</p>'):'');
                if(d.enabled){const cards=[...sec.querySelectorAll('.card')];for(const [k,g] of Object.entries(d.goals||{})){const el=document.createElement('div');el.className='card';el.dataset.communityGoal=k;const percent=Math.min(100,100*g.count/g.target);el.innerHTML=`<h3>${esc(g.title||(k==='views'?'View goal':'Like goal'))}</h3><p>${esc(g.description)}</p><strong>${Number(g.count).toLocaleString()} / ${Number(g.target).toLocaleString()}</strong><div role="progressbar" aria-label="${esc(k)} goal" aria-valuemin="0" aria-valuemax="${g.target}" aria-valuenow="${Math.min(g.count,g.target)}" style="height:10px;background:var(--border);border-radius:8px;overflow:hidden"><div style="height:100%;width:${percent}%;background:${esc(g.color)}"></div></div><small>${percent>=100?'Goal reached':Math.floor(percent)+'% completed'}</small>`;const pos=Math.min(g.position,cards.length);if(pos===0){const anchor=cards[0]||sec.querySelector('[data-suggestion]')||sec.querySelector('p');if(anchor)anchor.before(el);else sec.append(el);}else cards[pos-1].after(el);}}
                const communityCards=[...sec.children].filter(el=>el.classList.contains('card'));if(communityCards.length){const grid=document.createElement('div');grid.className='community-card-grid';communityCards[0].before(grid);communityCards.forEach(el=>grid.append(el));}
                sec.querySelectorAll('[data-vote]').forEach(b=>b.onclick=()=>{const [j,i]=b.dataset.vote.split(':').map(Number);send({action:'vote',poll_id:d.polls[j].poll_id,choice:i});});
                const sb=sec.querySelector('[data-send]');if(sb)sb.onclick=()=>send({action:'suggest',body:sec.querySelector('[data-suggestion]').value});
                const edit=sec.querySelector('[data-ce-edit]');if(edit)edit.onclick=()=>{
                    const polls=JSON.parse(JSON.stringify(d.polls||[]));
                    const goalFields=['views','likes'].map(k=>{const g=d.goals?.[k]||{};return `<div class="card"><label><input type="checkbox" data-goal-enabled="${k}" ${g.target?'checked':''}> ${k==='views'?'View':'Like'} goal (public count)</label><input class="input" data-goal-title="${k}" maxlength="120" placeholder="Title" value="${esc(g.title||'')}"><textarea class="input" data-goal-desc="${k}" maxlength="500" placeholder="Description">${esc(g.description||'')}</textarea><label>Target<input class="input" type="number" min="1" max="1000000000" data-goal-target="${k}" value="${g.target||100}"></label><label>Colour<input type="color" data-goal-color="${k}" value="${esc(g.color||'#648f79')}"></label><label>Placement<select class="input" data-goal-position="${k}">${[0,1,2,3].map(i=>`<option value="${i}" ${i===(g.position||0)?'selected':''}>${i===0?'Before polls':'After poll '+i}</option>`).join('')}</select></label></div>`;}).join('');
                    const b=openModal({title:'Community settings',wide:true,bodyHTML:`<label><input type="checkbox" id="ce-enabled" ${d.enabled?'checked':''}> Enable community</label><label><input type="checkbox" id="ce-suggestions" ${d.suggestions?'checked':''}> Account-only suggestions</label><label>Audience<select class="input" id="ce-audience"><option value="accounts">Accounts</option><option value="friends" ${d.audience==='friends'?'selected':''}>Friends</option></select></label><label>Announcement<textarea class="input" id="ce-update" maxlength="2000">${esc(d.update||'')}</textarea></label>${goalFields}<div id="ce-polls"></div><button class="btn btn-surface" id="ce-add">Add poll</button><h3>Private suggestions</h3>${(d.inbox||[]).map(x=>`<div class="card"><p>${esc(x.body)}</p><select class="input" data-status="${x.id}">${['New','Under consideration','Accepted','Declined','Completed'].map(s=>`<option ${s===x.status?'selected':''}>${s}</option>`).join('')}</select></div>`).join('')}`,onSave:async()=>{read();if(polls.some(p=>!p.poll.trim()||p.options.length<2)){showToast('Enter a question and at least two options');return false;}if(!confirm('Save community settings? Changed questions or answers reset their votes.'))return false;try{await api('/api/community',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({pid,action:'configure',polls,goals:Object.fromEntries(['views','likes'].filter(k=>b.querySelector(`[data-goal-enabled=${k}]`).checked).map(k=>[k,{target:Number(b.querySelector(`[data-goal-target=${k}]`).value),title:b.querySelector(`[data-goal-title=${k}]`).value,description:b.querySelector(`[data-goal-desc=${k}]`).value,color:b.querySelector(`[data-goal-color=${k}]`).value,position:Number(b.querySelector(`[data-goal-position=${k}]`).value)}])),enabled:b.querySelector('#ce-enabled').checked,suggestions:b.querySelector('#ce-suggestions').checked,audience:b.querySelector('#ce-audience').value,update:b.querySelector('#ce-update').value})});mountCommunity(sec);}catch(e){showToast(e.message);return false;}}});
                    const root=b.querySelector('#ce-polls');function read(){root.querySelectorAll('[data-poll]').forEach((el,i)=>{const p=polls[i];p.poll=el.querySelector('[data-question]').value;p.options=el.querySelector('[data-options]').value.split('\n').map(x=>x.trim()).filter(Boolean);p.ends=el.querySelector('[data-ends]').value?Date.parse(el.querySelector('[data-ends]').value)/1000:0;p.results=el.querySelector('[data-results]').checked;});}
                    function draw(){root.innerHTML=polls.map((p,i)=>{const dt=new Date(p.ends*1000);return `<div class="card" data-poll><strong>Poll ${i+1}</strong><input class="input" data-question maxlength="200" value="${esc(p.poll)}" placeholder="Question"><textarea class="input" data-options placeholder="One option per line">${esc(p.options.join('\n'))}</textarea><label>Closing date<input class="input" type="datetime-local" data-ends value="${p.ends?new Date(dt-dt.getTimezoneOffset()*60000).toISOString().slice(0,16):''}"></label><label><input type="checkbox" data-results ${p.results?'checked':''}> Show results</label><button class="btn btn-surface" data-move="-1" ${i===0?'disabled':''}>Up</button><button class="btn btn-surface" data-move="1" ${i===polls.length-1?'disabled':''}>Down</button><button class="btn btn-surface" data-close>Close poll</button><button class="btn btn-surface" data-remove>Delete</button></div>`;}).join('');b.querySelector('#ce-add').disabled=polls.length>=3;root.querySelectorAll('[data-poll]').forEach((el,i)=>{el.querySelectorAll('[data-move]').forEach(btn=>btn.onclick=()=>{read();const j=i+Number(btn.dataset.move);[polls[i],polls[j]]=[polls[j],polls[i]];draw();});el.querySelector('[data-close]').onclick=()=>{read();polls[i].ends=Math.floor(Date.now()/60000)*60;draw();};el.querySelector('[data-remove]').onclick=()=>{read();if(confirm('Delete this poll and its votes when saved?')){polls.splice(i,1);draw();}};});}
                    b.querySelector('#ce-add').onclick=()=>{read();if(polls.length<3){polls.push({poll:'',options:[],poll_id:'',ends:0,results:true});draw();}};b.querySelectorAll('[data-status]').forEach(el=>el.onchange=()=>send({action:'status',id:Number(el.dataset.status),status:el.value}));draw();
                };
            }catch(e){if(sec.isConnected){sec.hidden=true;document.querySelector('[data-nav-sec="community"]')?.setAttribute('hidden','');}}
        }

        function renderPublishingControls() {
            const publishButton=document.getElementById("editor-publish");publishButton.classList.toggle("hidden",isVisitorMode||publicViewing||(!owner&&!ownedIds.includes(appData.id)));publishButton.textContent=appData.onlinePublic?'Save changes':'Publish';publishButton.onclick=()=>appData.onlinePublic?savePublishedPortfolio(appData.id):myPublication(appData.id);const settingsButton=document.getElementById('editor-publishing-settings');settingsButton.classList.toggle('hidden',!appData.onlinePublic||publishButton.classList.contains('hidden'));settingsButton.onclick=()=>myPublication(appData.id);
        }

        let previewDevice='';
        function updateDevicePreview(){
            const controls=document.getElementById('device-preview-controls');
            const pane=document.getElementById('main-pane');
            controls.hidden=!isVisitorMode||isLockedExport||publicViewing;
            if(!controls.hidden && previewDevice) pane.dataset.devicePreview=previewDevice;
            else delete pane.dataset.devicePreview;
            controls.querySelectorAll('[data-preview-device]').forEach(button=>{
                button.setAttribute('aria-pressed',String(button.dataset.previewDevice===previewDevice));
                button.onclick=()=>{
                    if(controls.hidden)return;
                    previewDevice=button.dataset.previewDevice;
                    pane.scrollLeft=0;
                    updateDevicePreview();
                };
            });
        }
        const layoutCleanups = [];
        function renderAll() {
            for (const cleanup of layoutCleanups.splice(0)) cleanup();
            updateDevicePreview();
            document.getElementById("editor-created-date").textContent="Created: "+(creationDates[appData.id]?new Date(creationDates[appData.id]).toLocaleDateString():"Unknown");
            document.getElementById("sidebar-chats").classList.add("hidden");document.getElementById("editor-inbox-menu").classList.toggle("hidden",!canEditPortfolio());const teamButton=document.getElementById('sidebar-team-management');
            teamButton.classList.toggle('hidden',publicViewing||appData.kind!=='group'||!(owner||portfolioRoles[appData.id]==='Admin'));
            const classroomLink=document.getElementById('classroom-link');
            classroomLink.href='/classroom/'+encodeURIComponent(appData.id);
            classroomLink.classList.toggle('hidden',publicViewing||appData.template!=='education'||!(owner||portfolioRoles[appData.id]));
            teamButton.onclick=()=>openPortfolioAccess(appData.id);
            document.getElementById("sidebar-quick-search").classList.toggle("hidden",!owner&&!collaborator||isVisitorMode||publicViewing);
            const danger=document.getElementById("editor-danger-zone"),del=document.getElementById("editor-delete");danger.classList.toggle("hidden",isVisitorMode||publicViewing||(!owner&&!ownedIds.includes(appData.id)));del.textContent=appData.kind==='group'?'Delete team':'Delete portfolio';del.onclick=()=>deleteOwnedPortfolio(appData.id);
            renderPublishingControls();
            window.PortfolioWalkthrough?.render({
                portfolio:appData,editable:canEditPortfolio()&&!publicViewing,visible:getVisibleSections(),
                label:getSectionLabel,title:()=>openEditPortfolioMetaModal(appData.id),
                preview:()=>document.getElementById('btn-mode-visitor').click(),
                modules:manageSections,esc,icon:workspaceIcon
            });
            applyTheme();
            renderSidebar();
            renderBanner();

            const root = document.getElementById('sections-root');
            root.innerHTML = engagementMarkup(appData,true);
            if(appData.template==='ftc-team'&&sponsorTeams.includes(appData.id)){
                const link=document.createElement('a');
                link.className='btn btn-primary';link.href='/ftc/sponsor/'+encodeURIComponent(appData.id);
                link.innerHTML=workspaceIcon('heart')+' Sponsor this team';
                root.prepend(link);
            }
            const network=appData.template==='publisher'||(!publicViewing&&(owner||ownedIds.includes(appData.id))&&['writer','journalist','animator','mangaka','art','creator'].includes(appData.template));
            if(hasCatalogue(appData))root.insertAdjacentHTML('beforeend',`<a class="btn btn-surface publishing-link" href="/sales/${encodeURIComponent(appData.id)}">${workspaceIcon('case')}${!publicViewing&&(owner||ownedIds.includes(appData.id))?(isBookPortfolio(appData)?'Manage book listings':'Manage sales catalogue'):(isBookPortfolio(appData)?'Browse books':'Browse sales catalogue')}</a>`);
            if(network)root.insertAdjacentHTML('beforeend',`<a class="btn btn-surface publishing-link" href="/publishing-network?portfolio=${encodeURIComponent(appData.id)}">${workspaceIcon('book')}${appData.template==='publisher'?'Publishing catalogue':'Publisher discovery'}</a>`);
            if(canEditPortfolio()){
                const tools=document.createElement('div');
                tools.className='editor-actions';
                const add=document.createElement('button');
                add.type='button';
                add.className='btn btn-surface btn-sm';
                add.textContent='+ Add module';
                add.onclick=manageSections;
                tools.append(add);
                root.querySelectorAll('a.publishing-link').forEach(link=>tools.append(link));
                root.append(tools);
            }

            if(appData.kind==='group'&&!publicViewing&&(owner||portfolioRoles[appData.id]))root.insertAdjacentHTML('beforeend',`<div class="team-action-row"><button class="btn btn-surface" data-team-chat="${esc(appData.id)}">Team chat</button><button class="btn btn-surface" data-team-access="${esc(appData.id)}">Team members & access</button><button class="btn btn-surface" id="team-announcements-direct">Announcements</button><span class="badge" id="editor-team-capacity" data-team="${esc(appData.id)}">${esc(teamCapacityText(teamCapacityCache.get(appData.id)?.capacity))}</span>${canEditPortfolio()?'<button class="btn btn-surface btn-xs" type="button" id="editor-team-limit-request">Request more member slots</button>':''}</div>`);
            const teamLimitRequest=root.querySelector('#editor-team-limit-request');
            if(teamLimitRequest)teamLimitRequest.onclick=()=>openTeamLimitRequest(appData.id);
            if(root.querySelector('#editor-team-capacity'))refreshTeamCapacity(appData.id);
            if(canEditPortfolio())root.querySelectorAll('a.publishing-link').forEach(link=>link.onclick=async event=>{
                if(event.ctrlKey||event.metaKey||event.shiftKey||event.altKey)return;
                event.preventDefault();
                try{await flushSave();history.replaceState(null,'','/?portfolio='+encodeURIComponent(appData.id)+'&view=editor');location.assign(link.href);}
                catch(error){showToast(error.message);}
            });
            const announcements=root.querySelector('#team-announcements-direct');if(announcements)announcements.onclick=()=>openTeamNotifications(appData.id);

            const portfolio = appData;
            const layoutApi = {
                portfolio, openModal, closeModal, notice:showToast, flushSave, redraw:renderAll, visible:getVisibleSections(), renderModule:renderCustomSection, uploadImage:readMediaFile,
                editable:()=>appData===portfolio && canEditPortfolio() && !publicViewing && !layoutLocked(),
                save:()=>{if(layoutApi.editable()) saveData();},
                commit:()=>{if(layoutApi.editable()){saveData();renderAll();}}
            };
            window.NexoviaSectionLayout.controls(document.getElementById('section-layout-mode'),layoutApi);
            if(layoutApi.editable() && !portfolio.sectionLayout?.enabled){
                const shortcut=document.createElement('button');
                shortcut.type='button';
                shortcut.className='btn btn-surface btn-xs edit-only';
                shortcut.classList.add('layout-promo','experimental-control');
                shortcut.textContent='Try new feature';
                shortcut.title='Enable experimental custom layouts';
                shortcut.onclick=()=>{if(layoutApi.editable())document.querySelector('#section-layout-mode button')?.click();};
                const promo=document.createElement('div');
                promo.className='layout-promo-row';
                const hint=document.createElement('small');
                hint.textContent='Only visible while editing. Switch to Preview in the sidebar to see the visitor view.';
                promo.append(shortcut,hint);
                const options=document.createElement('details');
                options.className='editor-custom-options';
                const summary=document.createElement('summary');
                summary.textContent='Custom layout';
                options.append(summary,promo);
                root.querySelector('.editor-actions')?.append(options);
            }
            getVisibleSections().forEach(key => {
                const outer = document.createElement('section');
                outer.className = 'section';
                outer.id = 'sec-' + key;
                outer.dataset.secKey = key;
                root.appendChild(outer);
                let sec = outer;
                if(portfolio.sectionLayout?.enabled && portfolio.sectionLayout.sections[key]){
                    sec=document.createElement('div');
                    sec.className='layout-native-shell';
                    sec.dataset.secKey=key;
                    outer.append(sec);
                }

                if (key === 'about') renderAboutSection(sec);
                else if (key === 'projects') renderProjectsSection(sec, false);
                else if (key === 'archive') renderProjectsSection(sec, true);
                else if (key === 'goals') renderGoalsSection(sec);
                else if (key === 'upcoming') renderUpcomingSection(sec);
                else if (key === 'interests') renderInterestsSection(sec);
                else if (key === 'todos') renderTodosSection(sec);
                else if (key === 'certs') renderCertificatesSection(sec);
                else if (key === 'artworks') renderArtworksSection(sec);
                else if (key === 'music') renderMusicSection(sec);
                else if (key === 'commissions') renderCommissionsSection(sec);
                else if (key === 'jobs') {
                    const portfolio=appData;
                    portfolioJobs.render(sec,portfolio,{
                        editable:canEditPortfolio(),signedIn:owner||collaborator,owns:ownedIds.includes(portfolio.id),
                        publicView:publicViewing,title:getSectionLabel('jobs'),save:settings=>{
                            if(!canEditPortfolio()||appData!==portfolio)return false;
                            portfolio.jobs=settings;
                            saveData();
                            renderAll();
                        }
                    });
                }
                else if (key === 'courses') {
                    const portfolio=appData;
                    window.NexoviaCourses.render(sec,portfolio,{
                        esc,openModal,openConfirmModal,readMediaFile,renderMediaThumbHTML,showToast,
                        title:renderSectionTitleHTML('courses'),
                        canEdit:()=>appData===portfolio&&canEditPortfolio(),
                        save:()=>{saveData();renderAll();}
                    });
                }
                else if (key === 'community') mountCommunity(sec);
                else if (key === 'finance' || key === 'resources') renderExtraSection(sec,key);
                else if(key.startsWith('custom_'))renderCustomSection(sec,key);
                const cleanup=window.NexoviaSectionLayout.mount(outer,sec,key,{...layoutApi,label:getSectionLabel(key)});
                if(cleanup)layoutCleanups.push(cleanup);
            });

            const saleSections=root.querySelectorAll('[data-sale-listing]');
            if(saleSections.length)renderSaleCards(saleSections,appData.id,canEditPortfolio(),publicViewing);
            updateScrollSpy();
        }

        async function renderSaleCards(sections,pid,editable,publicView){
            const path='/sales/'+encodeURIComponent(pid);
            try{
                const view=editable?'editor-modules':publicView?'public-modules':'preview-modules';
                const {listings,seller_badges=[]}=await api(path+'?view='+view);
                const byId=new Map(listings.map(item=>[String(item.id),item]));
                for(const section of sections){
                    if(!section.isConnected)continue;
                    const item=byId.get(section.dataset.saleListing);
                    if(!item&&!editable){section.hidden=true;continue;}
                    const card=section.querySelector('[data-sale-card]');
                    if(!item){card.textContent='This listing is unavailable.';continue;}
                    const price=new Intl.NumberFormat(undefined,{style:'currency',currency:'EUR'}).format(item.cents/100);
                    card.innerHTML=`<h4>${esc(item.title)}</h4><strong>${esc(price)}</strong> · ${item.kind==='bundle'?'Bundle':'Item'}${!item.available?' · Hidden in catalogue':''}${item.sales_badge?' <span class="badge badge-success">'+esc(item.sales_badge)+'</span>':''}${/^\/sales\/photo\/[a-f0-9]{32}$/.test(item.photo||'')?`<img class="sale-product-photo" src="${esc(item.photo)}" alt="Photo of ${esc(item.title)}" loading="lazy">`:''}<p>${esc(item.description)}</p><p>${seller_badges.length?'Reviewed profession: '+seller_badges.map(b=>esc(b.name)).join(', '):'No public verified profession. Check buyer reviews before paying.'}</p><p>★ ${item.reviews?Number(item.rating).toFixed(1):0} / 5 · ${item.reviews} ${item.reviews===1?'review':'reviews'}${!editable&&item.sold!==null?' · '+item.sold+' sold':''}</p><a class="link-chip" href="${path}#listing-${item.id}">View listing</a> <a class="link-chip" href="${path}?reviews=${item.id}">Reviews</a>`;
                }
            }catch{
                for(const section of sections)if(section.isConnected)section.querySelector('[data-sale-card]').textContent='The listing could not be loaded.';
            }
        }

        function validColor(c){return typeof c==='string' && /^#[0-9a-f]{6}$/i.test(c)?c:'';}
        function teamBio(text,group){if(!text)return '';return `<p class="profile-bio ${group?'team-bio-clamped':''}">${esc(text)}</p>${group?'<button type="button" class="btn btn-ghost btn-xs team-bio-toggle" aria-expanded="false" hidden>Show more</button>':''}`;}
        function renderAboutSection(sec) {
            const isGroup = appData.kind === 'group';
            const parentGroups = !isGroup ? (publicViewing?discoveryData:hubData.portfolios).filter(g => g.kind === 'group' && g.memberPortfolioIds.includes(appData.id)) : [];

            // Bio Stats HTML
            let statsHTML = '';
            const bs = appData.bioStats;
            if (bs && bs.enabled) {
                const items = bs.mode === 'custom'
                    ? (bs.customItems || []).map(it => {
                        const val = it.autoKey ? computeAutoStat(it.autoKey).value : it.value;
                        return { label: it.label, value: val, color:it.color };
                    })
                    : (bs.autoKeys || []).map(k => ({...computeAutoStat(k),color:(bs.autoColors||{})[k]}));

                if (items.length) {
                    statsHTML = `
                        <div class="bio-stats-grid">
                            ${items.map(st => {
                                const m = String(st.value || '').trim().match(/^(\d+(?:\.\d+)?)%$/);
                                const pct = m ? Math.min(100, Math.max(0, Number(m[1]))) : null;
                                return `
                                    <div class="stat-box">
                                        <div class="stat-val" style="${validColor(st.color)?'color:'+validColor(st.color):''}">${esc(st.value)}</div>
                                        <div class="stat-lbl">${esc(st.label)}</div>
                                        ${pct !== null ? `<div class="mini-bar"><div style="width:${pct}%;${validColor(st.color)?'background:'+validColor(st.color):''}"></div></div>` : ''}
                                    </div>
                                `;
                            }).join('')}
                        </div>
                    `;
                }
            }

            // Linked Group Member Cards
            const linkedMembersHTML = isGroup && (!publicViewing||actionAvailable(appData,'references')) ? `<details class="card" style="margin-bottom:12px"><summary>Portfolio folder (${appData.memberPortfolioIds.length})</summary><p class="muted">Work references, not team membership.</p>${appData.memberPortfolioIds.map(pid=>{const pf=(publicViewing?discoveryData:hubData.portfolios).find(x=>x.id===pid);return pf?`<div class="row" style="display:flex;align-items:center;gap:8px"><button class="btn btn-ghost" data-jump-pf="${esc(pid)}">${esc(pf.banner.title)}</button><button class="btn btn-ghost btn-xs edit-only" data-unlink-member="${esc(pid)}">Remove</button></div>`:'';}).join('')}<button class="btn btn-surface btn-sm edit-only" id="btn-folder-edit">Manage folder</button></details>` : '';

            // Own Profiles
            const ownProfilesHTML = appData.profiles.map(prof => `
                <div class="card profile-card">
                    <div class="profile-top">
                        <div class="profile-avatar">
                            ${prof.avatar ? `<img src="${esc(prof.avatar)}" alt="">` : esc((prof.name || 'P').slice(0, 2).toUpperCase())}
                        </div>
                        <div class="profile-meta">
                            <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">
                                <div>
                                    <h4>${esc(Array.from(prof.name||'').slice(0,32).join(''))}</h4>
                                    ${prof.role ? `<div class="profile-role">${esc(prof.role)}</div>` : ''}
                                </div>
                                <div class="edit-only" style="display:flex; gap:4px;">
                                    <button type="button" class="btn btn-ghost btn-xs" data-edit-prof="${prof.id}">✎</button>
                                    ${(appData.profiles.length > 1 || isGroup) ? `<button type="button" class="btn btn-ghost btn-xs" data-del-prof="${prof.id}">×</button>` : ''}
                                </div>
                            </div>
                            ${teamBio(prof.bio,isGroup)}
                        </div>
                    </div>
                    ${(prof.links && prof.links.length) ? `
                        ${renderExternalLinks(actionAvailable(appData,'links')||canEditPortfolio()?prof.links:[])}
                    ` : ''}
                </div>
            `).join('');

            const groupBadgesHTML = parentGroups.length ? `
                <div style="display:flex; flex-wrap:wrap; gap:8px;">
                    ${parentGroups.map(g => `<button type="button" class="btn btn-ghost btn-xs" data-jump-pf="${g.id}"><span class="ui-icon" data-ui-icon="users" aria-hidden="true"></span> Member of group: ${esc(g.banner.title)} →</button>`).join('')}
                </div>
            ` : '';

            sec.innerHTML = `
                <div class="section-head">
                    ${renderSectionTitleHTML('about')}
                    <div class="section-actions edit-only">
                        <button type="button" class="btn btn-surface btn-sm" id="btn-bio-stats"><span class="ui-icon" data-ui-icon="stats" aria-hidden="true"></span> Stats</button>
                        ${isGroup ? `<button type="button" class="btn btn-surface btn-sm" id="btn-link-members">Add existing account</button>` : ''}
                        ${isGroup?'':'<button type="button" class="btn btn-primary btn-sm" id="btn-add-prof">+ Profile</button>'}
                    </div>
                </div>
                ${groupBadgesHTML}
                <div class="${(appData.profiles.length + (isGroup ? appData.memberPortfolioIds.length : 0)) > 1 ? 'grid-2' : ''}">
                    ${linkedMembersHTML}${ownProfilesHTML}
                </div>
                ${isGroup?'<div class="grid-2" data-account-members></div>':''}
                ${statsHTML}
            `;
            if(isGroup)renderAccountMembers(sec,appData.id);

            sec.querySelectorAll('.team-bio-toggle').forEach(b=>{
                const bio=b.previousElementSibling;
                const check=()=>{if(b.getAttribute('aria-expanded')==='false')b.hidden=bio.scrollHeight<=bio.clientHeight+1;};
                requestAnimationFrame(check);
                b.onclick=()=>{const expanded=b.getAttribute('aria-expanded')==='true';b.setAttribute('aria-expanded',String(!expanded));bio.classList.toggle('team-bio-clamped',expanded);b.textContent=expanded?'Show more':'Show less';};
            });
            const bsBtn = sec.querySelector('#btn-bio-stats');
            if (bsBtn) bsBtn.onclick = openBioStatsModal;
            const addBtn = sec.querySelector('#btn-add-prof');
            if (addBtn) addBtn.onclick = () => openProfileModal(null);
            const linkBtn = sec.querySelector('#btn-link-members');
            if (linkBtn) linkBtn.onclick = () => openPortfolioAccess(appData.id);
            const folderBtn=sec.querySelector('#btn-folder-edit');if(folderBtn)folderBtn.onclick=openLinkMembersModal;

            sec.querySelectorAll('[data-edit-prof]').forEach(b => b.onclick = () => openProfileModal(b.dataset.editProf));
            sec.querySelectorAll('[data-del-prof]').forEach(b => b.onclick = () => {
                openConfirmModal('Delete this profile?', () => {
                    appData.profiles = appData.profiles.filter(x => x.id !== b.dataset.delProf);
                    saveData(); renderAll();
                });
            });
            sec.querySelectorAll('[data-unlink-member]').forEach(b => b.onclick = () => {
                appData.memberPortfolioIds = appData.memberPortfolioIds.filter(x => x !== b.dataset.unlinkMember);
                saveData(); renderAll();
            });
            sec.querySelectorAll('[data-jump-pf]').forEach(b => b.onclick = () => openPortfolioReference(b.dataset.jumpPf,!publicViewing&&(owner||collaborator)));
        }

        const copyTimers=new WeakMap();
        function confirmLinkCopy(button,message){
            showToast(message);
            if(!button?.isConnected)return;
            const glyph=button.querySelector('svg');
            if(!glyph)return;
            const prior=copyTimers.get(button);
            if(prior)clearTimeout(prior.timer);
            const original=prior?.original??glyph.innerHTML;
            glyph.innerHTML='<path d="m5 12 4 4L19 6" fill="none" stroke="currentColor" stroke-width="2"/>';
            const timer=setTimeout(()=>{
                glyph.innerHTML=original;
                copyTimers.delete(button);
            },1800);
            copyTimers.set(button,{original,timer});
        }
        async function copyPortfolioLink(portfolioId,button) {
            const url=new URL('https://nexovia.example/');
            url.searchParams.set('portfolio',portfolioId);
            try {
                const result=await api('/api/shareable?'+url.searchParams.toString());
                if(!result.available){showToast('Portfolio is private or unpublished.');return;}if(result.readLink)url.href=result.readLink;else if(result.key)url.searchParams.set('key',result.key);
                if(navigator.clipboard && window.isSecureContext) {
                    try {await navigator.clipboard.writeText(url.href);confirmLinkCopy(button,'Portfolio link copied!');return;} catch(e) {}
                }
                const field=document.createElement('textarea');field.value=url.href;field.style.cssText='position:fixed;left:-9999px;top:0';document.body.appendChild(field);field.select();let copied=false;
                try {copied=document.execCommand('copy');}catch(e){}finally{field.remove();}
                if(copied)confirmLinkCopy(button,'Portfolio link copied!');else window.prompt('Copy portfolio link:',url.href);
            } catch(e){showToast('Could not verify portfolio link. Try again.');}
        }
        async function copyProjectLink(projectId,button) {
            const portfolioId=appData.id;
            const url=new URL('https://nexovia.example/');
            url.searchParams.set('portfolio',portfolioId);
            url.searchParams.set('project',projectId);
            try {
                const result=await api('/api/shareable?'+url.searchParams.toString());
                if(!result.available){showToast('Project is private or unpublished.');return;}if(result.key)url.searchParams.set('key',result.key);
                if(navigator.clipboard && window.isSecureContext) {
                    try {await navigator.clipboard.writeText(url.href);confirmLinkCopy(button,'Project link copied!');return;} catch(e) {}
                }
                const field=document.createElement('textarea');field.value=url.href;field.style.cssText='position:fixed;left:-9999px;top:0';document.body.appendChild(field);field.select();let copied=false;
                try {copied=document.execCommand('copy');}catch(e){}finally{field.remove();}
                if(copied)confirmLinkCopy(button,'Project link copied!');else window.prompt('Copy project link:',url.href);
            } catch(e){showToast('Could not verify project link. Try again.');}
        }
        async function openSharedProject(){const q=new URLSearchParams(location.search),pid=q.get('portfolio'),jid=q.get('project');if(!pid)return;try{const ownTeam=hubData.portfolios.find(p=>p.id===pid&&(p.kind==='group'||(q.get('view')==='editor' && (owner||portfolioRoles[pid]==='Admin'))));if((owner||collaborator)&&ownTeam){hubFilter='workspace';await openPortfolioById(pid);if(jid&&ownTeam.projects.some(p=>p.id===jid))openFocusModal(jid);return;}const d=await api('/api/shared-portfolio?'+q.toString());const pf=normalizePortfolio(d.portfolio);if(jid&&!pf.projects.some(p=>p.id===jid))throw Error('Unavailable');publicViewing=true;appData=pf;setView('editor');engage(pid,'view');if(jid)openFocusModal(jid);}catch(e){if(!owner&&!collaborator&&!q.get('key')&&/^[A-Za-z0-9_-]{1,100}$/.test(pid)){const b=openModal({title:'Sign in to access',bodyHTML:'<p>Sign in with an account that already has access to this team.</p><button class="btn btn-primary" id="team-link-login">Account login</button>'});b.querySelector('#team-link-login').onclick=()=>location.href='/sign-in?portfolio='+encodeURIComponent(pid);}else showToast('This portfolio or project is unavailable or unpublished.');}}

        function renderProjectsSection(sec, isArchive) {
            const secKey = isArchive ? 'archive' : 'projects';
            const list = appData.projects.filter(p => isArchive
                ? (p.status === 'completed' || p.status === 'archived')
                : (p.status !== 'completed' && p.status !== 'archived')
            );

            sec.innerHTML = `
                <div class="section-head">
                    ${renderSectionTitleHTML(secKey)}
                    <div class="section-actions edit-only">
                        ${isArchive
                            ? `<button type="button" class="btn btn-surface btn-sm" id="btn-archive-picker"><span class="ui-icon" data-ui-icon="archive" aria-hidden="true"></span> ${esc(t('moveArchive'))}</button>`
                            : `<button type="button" class="btn btn-primary btn-sm" id="btn-add-proj">${esc(t('add'))}</button>`
                        }
                    </div>
                </div>
                ${!list.length ? `<div class="card section-empty">${esc(t('noItems'))}</div>` : `
                    <div class="grid-projects">
                        ${list.map(p => {
                            const pct = Math.min(100, Math.max(0, Number(p.progress) || 0));
                            const logsOpen = openLogProjects.has(p.id);
                            const statusBadge = p.status === 'completed'
                                ? `<span class="badge badge-success"><span class="ui-icon" data-ui-icon="check" aria-hidden="true"></span> ${esc(t('completed'))}</span>`
                                : p.status === 'archived'
                                ? `<span class="badge badge-warn"><span class="ui-icon" data-ui-icon="archive" aria-hidden="true"></span> ${esc(t('archived'))}</span>`
                                : '';
                            return `
                                <article class="card project-card">
                                    <div class="project-card-heading">
                                        <button type="button" class="project-title-btn" data-focus-proj="${p.id}">${esc(p.title)}</button>${p.showcased?'<span class="badge badge-success">Featured</span>':''}
                                        <div class="project-card-tools">
                                            ${canEditPortfolio()||actionAvailable(appData,'projectShare')?`<button type="button" class="btn btn-ghost btn-xs" data-share-project="${esc(p.id)}" title="Copy project link" aria-label="Copy project link"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 13a5 5 0 0 0 7.1 0l3-3a5 5 0 0 0-7.1-7.1l-1.7 1.7"/><path d="M14 11a5 5 0 0 0-7.1 0l-3 3a5 5 0 0 0 7.1 7.1l1.7-1.7"/></svg></button>`:''}
                                            <button type="button" class="btn btn-ghost btn-xs" data-focus-proj="${p.id}" title="Focus view" aria-label="Focus view"><span class="ui-icon" data-ui-icon="expand" aria-hidden="true"></span></button>
                                            <button type="button" class="btn btn-surface btn-xs edit-only" data-project-modules="${esc(p.id)}">Modules</button><button type="button" class="btn btn-ghost btn-xs edit-only" data-edit-proj="${p.id}" title="Edit" aria-label="Edit project"><span class="ui-icon" data-ui-icon="edit" aria-hidden="true"></span></button>
                                        </div>
                                    </div>
                                    <div style="display:flex; flex-wrap:wrap; gap:6px;">
                                        ${statusBadge}
                                        ${p.assignee ? `<span class="badge badge-accent"><span class="ui-icon" data-ui-icon="person" aria-hidden="true"></span> ${esc(p.assignee)}</span>` : ''}
                                    </div>
                                    ${p.cover ? renderMediaThumbHTML(p.cover, p.coverName) : ''}
                                    ${p.description ? `<p style="font-size:13.5px; color:var(--text-muted); line-height:1.5;">${esc(p.description)}</p>` : ''}
                                    ${(p.links && p.links.length) ? `
                                        ${renderExternalLinks(actionAvailable(appData,'links')||canEditPortfolio()?p.links:[])}
                                    ` : ''}
                                    <div class="progress-wrap">
                                        <div class="progress-head">
                                            <span>Progress</span>
                                            <span data-pct-lbl="${p.id}">${pct}%</span>
                                        </div>
                                        ${isVisitorMode ? `
                                            <div class="progress-readonly"><div style="width:${pct}%"></div></div>
                                        ` : `
                                            <input type="range" min="0" max="100" value="${pct}" class="progress-slider" data-prog-slider="${p.id}"
                                                style="background:linear-gradient(to right, var(--accent) ${pct}%, var(--surface-alt) ${pct}%);">
                                        `}
                                    </div>
                                    <div class="project-card-actions">
                                        <button type="button" class="btn btn-surface btn-xs" data-toggle-log="${p.id}" aria-expanded="${logsOpen}">
                                            <span class="ui-icon" data-ui-icon="file" aria-hidden="true"></span> Updates (${(p.logs || []).length}) ${workspaceIcon(logsOpen ? 'up' : 'chevron')}
                                        </button>
                                        <div class="edit-only" style="display:flex; gap:5px; flex-wrap:wrap;">
                                            ${!isArchive ? `
                                                <button type="button" class="btn btn-success btn-xs" data-finish-proj="${p.id}"><span class="ui-icon" data-ui-icon="check" aria-hidden="true"></span> ${esc(t('finish'))}</button>
                                                <button type="button" class="btn btn-surface btn-xs" data-arch-proj="${p.id}"><span class="ui-icon" data-ui-icon="archive" aria-hidden="true"></span> ${esc(t('archiveBtn'))}</button>
                                            ` : `
                                                <button type="button" class="btn btn-surface btn-xs" data-toggle-arch-status="${p.id}">${p.status === 'completed' ? workspaceIcon('archive')+' Set to Archived' : workspaceIcon('check')+' Set to Completed'}</button>
                                                <button type="button" class="btn btn-primary btn-xs" data-reopen-proj="${p.id}">${esc(t('reopen'))}</button>
                                            `}
                                        </div>
                                    </div>
                                    ${logsOpen ? `
                                        <div class="log-box">
                                            <div class="edit-only" style="display:flex; justify-content:flex-end;">
                                                <button type="button" class="btn btn-primary btn-xs" data-add-log="${p.id}">+ Add update</button>
                                            </div>
                                            <div class="log-list">
                                                ${!(p.logs && p.logs.length) ? `<div style="font-size:12.5px; color:var(--text-muted);">No updates yet.</div>` :
                                                p.logs.map(lg => `
                                                    <div class="log-item">
                                                        <div style="display:flex; justify-content:space-between; align-items:center; font-size:11.5px; color:var(--text-muted);">
                                                            <span>${esc(lg.date)}</span>
                                                            <button type="button" class="btn btn-ghost btn-xs edit-only" data-del-log="${p.id}|${lg.id}">✕</button>
                                                        </div>
                                                        ${lg.note ? `<div style="white-space:pre-wrap;">${esc(lg.note)}</div>` : ''}
                                                        ${lg.media ? renderMediaThumbHTML(lg.media, lg.mediaName) : ''}
                                                    </div>
                                                `).join('')}
                                            </div>
                                        </div>
                                    ` : ''}
                                </article>
                            `;
                        }).join('')}
                    </div>
                `}
            `;

            const addBtn = sec.querySelector('#btn-add-proj');
            if (addBtn) addBtn.onclick = () => openProjectModal(null);
            const pickBtn = sec.querySelector('#btn-archive-picker');
            if (pickBtn) pickBtn.onclick = openArchivePickerModal;

            sec.querySelectorAll('[data-share-project]').forEach(b=>b.onclick=e=>{e.stopPropagation();copyProjectLink(b.dataset.shareProject,b);});
            sec.querySelectorAll('[data-focus-proj]').forEach(b => b.onclick = () => openFocusModal(b.dataset.focusProj));
            sec.querySelectorAll('[data-project-modules]').forEach(b=>b.onclick=()=>{const p=appData.projects.find(j=>j.id===b.dataset.projectModules);if(p)manageProjectBlocks(p);});
            sec.querySelectorAll('[data-edit-proj]').forEach(b => b.onclick = () => openProjectModal(b.dataset.editProj));
            sec.querySelectorAll('[data-toggle-log]').forEach(b => b.onclick = () => {
                const id = b.dataset.toggleLog;
                if (openLogProjects.has(id)) openLogProjects.delete(id); else openLogProjects.add(id);
                renderProjectsSection(sec, isArchive);
                bindMediaInteractions(sec);
            });
            sec.querySelectorAll('[data-add-log]').forEach(b => b.onclick = () => openAddLogModal(b.dataset.addLog));
            sec.querySelectorAll('[data-del-log]').forEach(b => b.onclick = () => {
                const [pid, lid] = b.dataset.delLog.split('|');
                const proj = appData.projects.find(x => x.id === pid);
                if (!proj) return;
                changeProject(proj,current=>{current.logs=(current.logs||[]).filter(x=>x.id!==lid);});
            });
            sec.querySelectorAll('[data-prog-slider]').forEach(sl => {
                sl.oninput = () => {
                    const v = Number(sl.value);
                    sl.style.background = `linear-gradient(to right, var(--accent) ${v}%, var(--surface-alt) ${v}%)`;
                    const lbl = sec.querySelector(`[data-pct-lbl="${sl.dataset.progSlider}"]`);
                    if (lbl) lbl.textContent = v + '%';
                };
                sl.onchange = () => {
                    const proj = appData.projects.find(x => x.id === sl.dataset.progSlider);
                    if(proj)changeProject(proj,current=>{current.progress=Number(sl.value);});
                };
            });
            sec.querySelectorAll('[data-finish-proj]').forEach(b => b.onclick = () => {
                const proj = appData.projects.find(x => x.id === b.dataset.finishProj);
                if(proj)changeProject(proj,current=>{current.status='completed';current.progress=100;});
            });
            sec.querySelectorAll('[data-arch-proj]').forEach(b => b.onclick = () => {
                const proj = appData.projects.find(x => x.id === b.dataset.archProj);
                if(proj)changeProject(proj,current=>{current.status='archived';});
            });
            sec.querySelectorAll('[data-reopen-proj]').forEach(b => b.onclick = () => {
                const proj = appData.projects.find(x => x.id === b.dataset.reopenProj);
                if(proj)changeProject(proj,current=>{current.status='active';});
            });
            sec.querySelectorAll('[data-toggle-arch-status]').forEach(b => b.onclick = () => {
                const proj = appData.projects.find(x => x.id === b.dataset.toggleArchStatus);
                if(proj)changeProject(proj,current=>{current.status=current.status==='completed'?'archived':'completed';});
            });

            bindMediaInteractions(sec);
        }

        function renderMediaThumbHTML(src, name) {
            const kind = detectMediaKind(src, name);
            if (kind === 'video') {
                return `<video class="media-video" src="${esc(src)}" controls playsinline preload="metadata"></video><button type="button" class="btn btn-ghost btn-sm" data-expand-video="${esc(src)}">Expand video</button>`;
            }
            if (kind === 'audio') {
                const aid = 'aud_' + uid();
                audioSrcRegistry.set(aid, src);
                return renderAudioPlayerHTML(aid, name || 'Audio');
            }
            return `<img src="${esc(src)}" alt="" class="project-media-thumb" data-lightbox="${esc(src)}">`;
        }

        function renderAudioPlayerHTML(aid, title) {
            return `
                <div class="audio-player" data-audio-id="${aid}" oncontextmenu="return false;">
                    <button type="button" class="audio-play-btn" data-audio-play="${aid}">▶</button>
                    <div class="audio-track-bar">
                        <div style="font-size:12.5px; font-weight:700; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${esc(title)}</div>
                        <input type="range" class="audio-seek" min="0" max="100" value="0" data-audio-seek="${aid}">
                        <div class="audio-time"><span data-audio-cur="${aid}">0:00</span><span data-audio-dur="${aid}">0:00</span></div>
                    </div>
                </div>
            `;
        }

        function bindMediaInteractions(container) {
            container.querySelectorAll('[data-lightbox]').forEach(img => {
                img.onclick = e => { e.stopPropagation(); openLightbox(img.dataset.lightbox); };
            });
            container.querySelectorAll('[data-audio-play]').forEach(btn => {
                btn.onclick = () => {
                    const id = btn.dataset.audioPlay;
                    const src = audioSrcRegistry.get(id);
                    if (src) audioEngine.play(id, src);
                };
            });
            container.querySelectorAll('[data-audio-seek]').forEach(sl => {
                sl.oninput = () => {
                    if (audioEngine.activeId === sl.dataset.audioSeek && isFinite(audioEngine.el.duration)) {
                        audioEngine.el.currentTime = (Number(sl.value) / 100) * audioEngine.el.duration;
                    }
                };
            });
        }

        function updateAllAudioUI() {
            document.querySelectorAll('[data-audio-id]').forEach(box => {
                const id = box.dataset.audioId;
                const isActive = audioEngine.activeId === id;
                const btn = box.querySelector('[data-audio-play]');
                const seek = box.querySelector('[data-audio-seek]');
                const cur = box.querySelector('[data-audio-cur]');
                const dur = box.querySelector('[data-audio-dur]');
                if (btn) btn.textContent = (isActive && !audioEngine.el.paused) ? '⏸' : '▶';
                if (isActive && isFinite(audioEngine.el.duration) && audioEngine.el.duration > 0) {
                    if (seek) seek.value = Math.round((audioEngine.el.currentTime / audioEngine.el.duration) * 100);
                    if (cur) cur.textContent = formatTime(audioEngine.el.currentTime);
                    if (dur) dur.textContent = formatTime(audioEngine.el.duration);
                }
            });
        }

        /* ================= CERTIFICATES & STUDIES ================= */
        function renderCertificatesSection(sec) {
            sec.innerHTML = `
                <div class="section-head">
                    ${renderSectionTitleHTML('certs')}
                    <button type="button" class="btn btn-primary btn-sm edit-only" id="btn-add-cert">${esc(t('add'))}</button>
                </div>
                ${!appData.certs.length ? `<div class="card section-empty">${esc(t('noItems'))}</div>` : `
                    <div class="grid-2">
                        ${appData.certs.map(c => {
                            const isOpen = openCertPreviews.has(c.id);
                            const kind = c.file ? detectMediaKind(c.file, c.fileName) : null;
                            return `
                                <div class="card">
                                    <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">
                                        <div>
                                            <div style="font-weight:700; font-size:16px;">${esc(c.title)}</div>
                                            <div style="font-size:13px; color:var(--accent); font-weight:600;">${esc(c.issuer || '')} ${c.date ? '• ' + esc(c.date) : ''}</div>
                                        </div>
                                        <div style="display:flex; gap:4px; align-items:center;">
                                            <span class="badge ${c.status === 'studying' ? 'badge-warn' : 'badge-success'}">${c.status === 'studying' ? workspaceIcon('clock')+' In progress' : '✓ Earned'}</span>
                                            <button type="button" class="btn btn-ghost btn-xs edit-only" data-edit-cert="${c.id}">✎</button>
                                            <button type="button" class="btn btn-ghost btn-xs edit-only" data-del-cert="${c.id}">×</button>
                                        </div>
                                    </div>
                                    ${c.note ? `<p style="font-size:13.5px; color:var(--text-muted);">${esc(c.note)}</p>` : ''}
                                    ${c.file ? `
                                        <div style="display:flex; gap:8px; flex-wrap:wrap;">
                                            <button type="button" class="btn btn-surface btn-sm" data-toggle-cert="${c.id}">${isOpen ? workspaceIcon('up')+' Collapse' : workspaceIcon('eye')+' Preview'}</button>
                                            ${c.allowDownload!==false?`<a class="btn btn-primary btn-sm" href="${esc(fileDownloadURL(c.file))}" download="${esc(c.fileName||c.title)}">${workspaceIcon('download')} Download</a>`:''}
                                        </div>
                                        ${isOpen ? `
                                            <div class="cert-preview-box">
                                                ${kind === 'pdf' ? `<iframe src="${esc(c.file)}"></iframe>` : `<img src="${esc(c.file)}" alt="" data-lightbox="${esc(c.file)}">`}
                                            </div>
                                        ` : ''}
                                    ` : ''}
                                </div>
                            `;
                        }).join('')}
                    </div>
                `}
            `;
            const ab = sec.querySelector('#btn-add-cert');
            if (ab) ab.onclick = () => openCertModal(null);
            sec.querySelectorAll('[data-edit-cert]').forEach(b => b.onclick = () => openCertModal(b.dataset.editCert));
            sec.querySelectorAll('[data-del-cert]').forEach(b => b.onclick = () => {
                appData.certs = appData.certs.filter(x => x.id !== b.dataset.delCert);
                saveData(); renderAll();
            });
            sec.querySelectorAll('[data-toggle-cert]').forEach(b => b.onclick = () => {
                const id = b.dataset.toggleCert;
                if (openCertPreviews.has(id)) openCertPreviews.delete(id); else openCertPreviews.add(id);
                renderCertificatesSection(sec);
                bindMediaInteractions(sec);
            });
            bindMediaInteractions(sec);
        }

        /* ================= ART & TIMELAPSES ================= */
        function renderArtworksSection(sec) {
            const list = appData.artworks.filter(a => artFilter === 'all' || a.status === artFilter);
            const statusMap = {
                finished: ['badge-success', '✓ Finished'],
                wip: ['badge-warn', workspaceIcon('clock')+' WIP'],
                dropped: ['badge-danger', '✕ Dropped']
            };
            sec.innerHTML = `
                <div class="section-head">
                    ${renderSectionTitleHTML('artworks')}
                    <div class="section-actions">
                        <div class="pill-tabs">
                            ${[['all', 'All'], ['finished', '✓ Finished'], ['wip', workspaceIcon('clock')+' WIP'], ['dropped', '✕ Dropped']].map(([k, lbl]) =>
                                `<button type="button" class="pill-tab ${artFilter === k ? 'active' : ''}" data-art-filter="${k}">${lbl}</button>`
                            ).join('')}
                        </div>
                        <button type="button" class="btn btn-primary btn-sm edit-only" id="btn-add-art">${esc(t('add'))}</button>
                    </div>
                </div>
                ${!list.length ? `<div class="card section-empty">${esc(t('noItems'))}</div>` : `
                    <div class="grid-projects">
                        ${list.map(a => {
                            const [cls, lbl] = statusMap[a.status] || statusMap.finished;
                            return `
                                <div class="card">
                                    <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px;">
                                        <div style="font-weight:700; font-size:16px;">${esc(a.title)}</div>
                                        <div style="display:flex; gap:4px; align-items:center;">
                                            <span class="badge ${cls}">${lbl}</span>
                                            <button type="button" class="btn btn-ghost btn-xs edit-only" data-edit-art="${esc(a.id)}">✎</button>
                                            <button type="button" class="btn btn-ghost btn-xs edit-only" data-del-art="${esc(a.id)}">×</button>
                                        </div>
                                    </div>
                                    ${a.image ? `<img src="${esc(a.image)}" alt="" class="project-media-thumb" data-lightbox="${esc(a.image)}">` : ''}
                                    ${a.timelapse ? `${renderMediaThumbHTML(a.timelapse,"Timelapse")}` : ''}
                                    ${a.note ? `<p style="white-space:pre-wrap;overflow-wrap:anywhere;font-size:13.5px; color:var(--text-muted);">${esc(a.note)}</p>` : ''}
                                </div>
                            `;
                        }).join('')}
                    </div>
                `}
            `;
            const ab = sec.querySelector('#btn-add-art');
            if (ab) { if(isBookPortfolio(appData))ab.textContent='Add page'; ab.onclick = () => openArtworkModal(null); }
            sec.querySelectorAll('[data-art-filter]').forEach(b => b.onclick = () => { artFilter = b.dataset.artFilter; renderArtworksSection(sec); });
            sec.querySelectorAll('[data-edit-art]').forEach(b => b.onclick = () => openArtworkModal(b.dataset.editArt));
            sec.querySelectorAll('[data-del-art]').forEach(b => b.onclick = () => {
                appData.artworks = appData.artworks.filter(x => x.id !== b.dataset.delArt);
                saveData(); renderAll();
            });
            bindMediaInteractions(sec);
        }

        /* ================= MUSIC & AUDIO (PLAY ONLY) ================= */
        function renderMusicSection(sec) {
            sec.innerHTML = `
                <div class="section-head">
                    ${renderSectionTitleHTML('music')}
                    <button type="button" class="btn btn-primary btn-sm edit-only" id="btn-add-track">${esc(t('add'))}</button>
                </div>
                ${!appData.musicTracks.length ? `<div class="card section-empty">${esc(t('noItems'))}</div>` : `
                    <div class="grid-2">
                        ${appData.musicTracks.map(tr => {
                            const aid = 'trk_' + tr.id;
                            if (tr.audio) audioSrcRegistry.set(aid, tr.audio);
                            return `
                                <div class="card">
                                    <div style="display:flex; gap:14px; align-items:center;">
                                        ${tr.cover ? `<img src="${esc(tr.cover)}" alt="" style="width:62px; height:62px; border-radius:12px; object-fit:cover; cursor:zoom-in;" data-lightbox="${esc(tr.cover)}">` : `<div class="hub-avatar"><span class="ui-icon" data-ui-icon="music" aria-hidden="true"></span> </div>`}
                                        <div style="flex:1; min-width:0;">
                                            <div style="font-weight:700; font-size:16px;">${esc(tr.title)}</div>
                                            <div style="font-size:12.5px; color:var(--text-muted);">${esc(tr.genre || '')} ${tr.bpm ? '• ' + esc(tr.bpm) + ' BPM' : ''}</div>
                                        </div>
                                        <div class="edit-only" style="display:flex; gap:4px;">
                                            <button type="button" class="btn btn-ghost btn-xs" data-edit-track="${tr.id}">✎</button>
                                            <button type="button" class="btn btn-ghost btn-xs" data-del-track="${tr.id}">×</button>
                                        </div>
                                    </div>
                                    ${tr.audio ? renderAudioPlayerHTML(aid, tr.title) : `<div style="font-size:12.5px; color:var(--text-muted);">No audio file attached.</div>`}
                                    ${tr.note ? `<p style="font-size:13px; color:var(--text-muted);">${esc(tr.note)}</p>` : ''}
                                </div>
                            `;
                        }).join('')}
                    </div>
                `}
            `;
            const ab = sec.querySelector('#btn-add-track');
            if (ab) ab.onclick = () => openTrackModal(null);
            sec.querySelectorAll('[data-edit-track]').forEach(b => b.onclick = () => openTrackModal(b.dataset.editTrack));
            sec.querySelectorAll('[data-del-track]').forEach(b => b.onclick = () => {
                appData.musicTracks = appData.musicTracks.filter(x => x.id !== b.dataset.delTrack);
                saveData(); renderAll();
            });
            bindMediaInteractions(sec);
            updateAllAudioUI();
        }

        /* ================= COMMISSIONS BUILDER ================= */
        function emptyCommissionSet(){
            return {status:'closed',currency:'€',contactEmail:'',terms:'',pendingLimit:50,tiers:[],addons:[]};
        }
        function renderCommissionsSection(sec, section=null) {
            const c = section?.commissionSet || appData.commissions;
            const key = section?.id || 'commissions';
            const selected = sec.commissionChoices ||= {tier:null,addons:new Set()};
            const selectedCommAddons = selected.addons;
            let selectedCommTierId = selected.tier;
            const cur = c.currency || '€';
            const tiers = c.tiers || [];
            const addons = c.addons || [];
            if (!tiers.some(tier=>tier.id===selectedCommTierId)) selectedCommTierId = tiers[0]?.id || null;
            selected.tier=selectedCommTierId;

            const activeTier = tiers.find(x => x.id === selectedCommTierId) || null;
            let total = activeTier ? (Number(activeTier.price) || 0) : 0;
            const chosenAddons = addons.filter(a => selectedCommAddons.has(a.id));
            chosenAddons.forEach(a => total += (Number(a.price) || 0));

            sec.innerHTML = `
                <div class="section-head">
                    ${renderSectionTitleHTML(key, `<span class="badge ${c.status === 'open' ? 'badge-success' : c.status === 'waitlist' ? 'badge-warn' : 'badge-danger'}">${c.status === 'open' ? '● Open' : c.status === 'waitlist' ? workspaceIcon('clock')+' Waitlist' : '● Closed'}</span>`)}
                    <button type="button" class="btn btn-surface btn-sm edit-only" data-config-comm>${workspaceIcon('gear')} Configure commissions</button>
                </div>
                <div class="grid-2">
                    ${tiers.map(tr => `
                        <div class="comm-tier ${selectedCommTierId === tr.id ? 'selected' : ''}" data-pick-tier="${tr.id}">
                            <div style="display:flex; justify-content:space-between; align-items:center;">
                                <strong style="font-size:16px;">${esc(tr.name)}</strong>
                                <strong style="font-size:18px; color:var(--accent);">${esc(cur)}${esc(tr.price)}</strong>
                            </div>
                            ${tr.turnaround ? `<div style="font-size:12px; color:var(--text-muted);">⏱ ${esc(tr.turnaround)}</div>` : ''}
                            ${tr.description ? `<p style="font-size:13.5px; color:var(--text-muted);">${esc(tr.description)}</p>` : ''}
                        <a class="btn btn-surface btn-sm" href="/offer/${encodeURIComponent(appData.id)}/commission/${encodeURIComponent(tr.id)}/payment${canEditPortfolio()?'?edit=1':''}">${canEditPortfolio()?'Manage payment link':'Payment details'}</a>
                        </div>
                    `).join('')}
                </div>
                ${addons.length ? `
                    <div style="display:flex; flex-direction:column; gap:8px;">
                        <div style="font-size:13px; font-weight:700; color:var(--text-muted);">Optional add-ons</div>
                        <div class="grid-2">
                            ${addons.map(ad => `
                                <div class="comm-addon ${selectedCommAddons.has(ad.id) ? 'selected' : ''}" data-pick-addon="${ad.id}">
                                    <span>${selectedCommAddons.has(ad.id) ? '☑' : '☐'} ${esc(ad.name)}</span>
                                    <strong>+${esc(cur)}${esc(ad.price)}</strong>
                                </div>
                            `).join('')}
                        </div>
                    </div>
                ` : ''}
                <div class="card" style="flex-direction:row; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:14px;">
                    <div>
                        <div style="font-size:12.5px; color:var(--text-muted);">Estimated total (${activeTier ? esc(activeTier.name) : 'Choose a package'})</div>
                        <div style="font-size:24px; font-weight:800; color:var(--accent);">${esc(cur)}${total}</div>
                        ${c.terms ? `<div style="font-size:12px; color:var(--text-muted); margin-top:4px;">${esc(c.terms)}</div>` : ''}
                    </div>
                    <div style="display:flex; gap:8px; flex-wrap:wrap;">
                        ${c.status==='closed'||!actionAvailable(appData,'commissions')?'':`<button type="button" class="btn btn-primary btn-sm" data-request-comm ${!activeTier?'disabled':''}>Send request</button>`}
                    </div>
                </div>
            `;

            const editBtn = sec.querySelector('[data-config-comm]');
            if (editBtn) editBtn.onclick = ()=>openCommissionsModal(section);

            sec.querySelectorAll('[data-pick-tier]').forEach(el => {
                el.onclick = () => { selected.tier = el.dataset.pickTier; renderCommissionsSection(sec,section); };
            });
            sec.querySelectorAll('[data-pick-addon]').forEach(el => {
                el.onclick = () => {
                    const id = el.dataset.pickAddon;
                    if (selectedCommAddons.has(id)) selectedCommAddons.delete(id); else selectedCommAddons.add(id);
                    renderCommissionsSection(sec,section);
                };
            });

            const cpBtn = sec.querySelector('[data-request-comm]');
            if(cpBtn) cpBtn.onclick=()=>openRequestForm(appData.id,activeTier,chosenAddons,cur,total,key);

        }

        function openRequestForm(pid,tier,addons,cur,total,module){
            if(!tier)return;
            const body=openModal({title:'Send commission request',bodyHTML:`<p>${esc(tier.name)} — estimated ${esc(cur)}${esc(total)}</p><p>No payment or binding order is created.</p><div class="field"><label>Name or display name<input class="input" id="rq-name" maxlength="80" autocomplete="nickname"></label></div><div class="field"><label>Contact email<input class="input" id="rq-contact" type="email" maxlength="160" autocomplete="email"></label></div><div class="field"><label>Describe your request<textarea class="input" id="rq-message" maxlength="2000" rows="5"></textarea></label></div><label><input type="checkbox" id="rq-consent"> I agree that the portfolio owner may store these details and contact me about this request. Do not include sensitive information.</label><p id="rq-result" role="status"></p>`,saveLabel:'Send request',onSave:async()=>{
                const button=document.getElementById('modal-save-btn'); if(button.disabled)return false;
                const q={portfolio:pid,module,tier:tier.id,addons:addons.map(a=>a.id),name:body.querySelector('#rq-name').value.trim(),contact:body.querySelector('#rq-contact').value.trim(),message:body.querySelector('#rq-message').value.trim(),consent:body.querySelector('#rq-consent').checked};
                const result=body.querySelector('#rq-result');
                if(!q.name||!body.querySelector('#rq-contact').checkValidity()||!q.contact||!q.message||!q.consent){result.textContent='Complete all fields and confirm consent.';return false;}
                button.disabled=true;
                try{const r=await policyFetch('/api/requests',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:JSON.stringify(q)});const d=await r.json();if(!r.ok){result.textContent=(d.error||'Request failed')+(d.retry_after?' — try again in '+Math.ceil(d.retry_after/60)+' minute(s).':'');return false;}body.innerHTML='<p>Request received. The creator can contact you by email. You may send another request in 10 minutes.</p>';button.classList.add('hidden');return false;}catch(e){result.textContent='Could not send request. Please try again.';return false;}finally{button.disabled=false;}
            }});
        }
        async function refreshRequests(){
            if(!owner&&!collaborator)return [];
            try{const d=await api('/api/requests');if(document.getElementById('online-requests'))document.getElementById('online-requests').textContent='Requests ('+d.requests.filter(x=>x.status==='new').length+')';return d.requests;}catch(e){if(document.getElementById('online-requests'))document.getElementById('online-requests').textContent='Requests';throw e;}
        }
        async function openRequests(){
            try{const items=await refreshRequests();const body=openModal({title:'Commission waiting list',wide:true,bodyHTML:`<p>${items.filter(r=>r.status!=='closed').length} pending · ${items.filter(r=>r.status==='closed').length} closed</p>`+(items.length?items.map((r,i)=>`<div class="card" style="margin-bottom:10px;overflow-wrap:anywhere"><strong>${esc(r.name)} — ${esc(r.status)}</strong><small>${esc(new Date(r.created_at).toLocaleString())} · ${esc(r.portfolio)}</small><p>${esc(r.contact)}</p><p>${r.module_title?esc(r.module_title)+' · ':''}${esc(r.package)} · ${esc(r.addons.join(', '))}</p><p style="white-space:pre-wrap">${esc(r.message)}</p><div style="display:flex;gap:6px;flex-wrap:wrap">${['read','new','closed','delete'].map(a=>`<button class="btn btn-surface btn-sm" data-req-index="${i}" data-req-action="${a}">${a==='delete'?'Delete':a==='closed'?'Close request':a==='new'?'Mark new':'Mark read'}</button>`).join('')}</div></div>`).join(''):'<p>No requests yet.</p>')});
                body.querySelectorAll('[data-req-action]').forEach(b=>b.onclick=async()=>{const action=b.dataset.reqAction;if(action==='delete'&&!confirm('Permanently delete this request?'))return;b.disabled=true;try{await api('/api/requests/manage',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:items[Number(b.dataset.reqIndex)].id,action})});await openRequests();}catch(e){showToast(e.message);b.disabled=false;}});
            }catch(e){showToast(e.message);}
        }

        /* ================= GOALS, UPCOMINGS, TODOS, INTERESTS ================= */
        function renderGoalsSection(sec) {
            sec.innerHTML = `
                <div class="section-head">
                    ${renderSectionTitleHTML('goals')}
                    <button type="button" class="btn btn-primary btn-sm edit-only" id="btn-add-goal">${esc(t('add'))}</button>
                </div>
                ${!appData.goals.length ? `<div class="card section-empty">${esc(t('noItems'))}</div>` : `
                    <div class="grid-2">
                        ${appData.goals.map(g => `
                            <div class="card" style="flex-direction:row; align-items:flex-start; justify-content:space-between; gap:12px;">
                                <label style="display:flex; gap:10px; align-items:flex-start; cursor:pointer; flex:1;">
                                    <input type="checkbox" ${g.done ? 'checked' : ''} ${isVisitorMode ? 'disabled' : ''} data-toggle-goal="${g.id}" style="margin-top:4px; accent-color:var(--accent); width:16px; height:16px;">
                                    <div>
                                        <div style="font-weight:700; ${g.done ? 'text-decoration:line-through; opacity:0.6;' : ''}">${esc(g.title)}</div>
                                        ${g.note ? `<div style="font-size:13px; color:var(--text-muted); margin-top:2px;">${esc(g.note)}</div>` : ''}
                                    </div>
                                </label>
                                <button type="button" class="btn btn-ghost btn-xs edit-only" data-edit-goal="${g.id}" title="Edit">✎</button><button type="button" class="btn btn-ghost btn-xs edit-only" data-del-goal="${g.id}">×</button>
                            </div>
                        `).join('')}
                    </div>
                `}
            `;
            const ab = sec.querySelector('#btn-add-goal');
            if (ab) ab.onclick = ()=>openGoalModal();
            sec.querySelectorAll('[data-edit-goal]').forEach(b=>b.onclick=()=>openGoalModal(b.dataset.editGoal));
            sec.querySelectorAll('[data-toggle-goal]').forEach(ch => ch.onchange = () => {
                const g = appData.goals.find(x => x.id === ch.dataset.toggleGoal);
                if (g) { g.done = ch.checked; saveData(); renderAll(); }
            });
            sec.querySelectorAll('[data-del-goal]').forEach(b => b.onclick = () => {
                appData.goals = appData.goals.filter(x => x.id !== b.dataset.delGoal);
                saveData(); renderAll();
            });
        }

        function renderUpcomingSection(sec) {
            sec.innerHTML = `
                <div class="section-head">
                    ${renderSectionTitleHTML('upcoming')}
                    <button type="button" class="btn btn-primary btn-sm edit-only" id="btn-add-up">${esc(t('add'))}</button>
                </div>
                ${!appData.upcoming.length ? `<div class="card section-empty">${esc(t('noItems'))}</div>` : `
                    <div class="grid-2">
                        ${appData.upcoming.map(u => `
                            <div class="card">
                                <div class="upcoming-head">
                                    <div class="upcoming-title">${esc(u.title)}</div>
                                    <div class="upcoming-actions">
                                        ${u.timeline ? `<span class="badge badge-accent">${esc(u.timeline)}</span>` : ''}
                                        <button type="button" class="btn btn-ghost btn-xs edit-only" data-edit-up="${u.id}" title="Edit">✎</button><button type="button" class="btn btn-ghost btn-xs edit-only" data-del-up="${u.id}">×</button>
                                    </div>
                                </div>
                                ${u.note ? `<p style="font-size:13.5px; color:var(--text-muted);">${esc(u.note)}</p>` : ''}
                            </div>
                        `).join('')}
                    </div>
                `}
            `;
            const ab = sec.querySelector('#btn-add-up');
            if (ab) ab.onclick = ()=>openUpcomingModal();
            sec.querySelectorAll('[data-edit-up]').forEach(b=>b.onclick=()=>openUpcomingModal(b.dataset.editUp));
            sec.querySelectorAll('[data-del-up]').forEach(b => b.onclick = () => {
                appData.upcoming = appData.upcoming.filter(x => x.id !== b.dataset.delUp);
                saveData(); renderAll();
            });
        }

        function renderTodosSection(sec) {
            const list = appData.todos.filter(x => {
                if (todoFilter === 'open') return !x.done;
                if (todoFilter === 'done') return x.done;
                return true;
            });
            const prioBadge = { high: ['badge-danger', 'High'], normal: ['badge', 'Normal'], low: ['badge-success', 'Low'] };

            sec.innerHTML = `
                <div class="section-head">
                    ${renderSectionTitleHTML('todos')}
                    <div class="section-actions">
                        <div class="pill-tabs">
                            ${[['all', 'All'], ['open', 'Open'], ['done', 'Done']].map(([k, lbl]) =>
                                `<button type="button" class="pill-tab ${todoFilter === k ? 'active' : ''}" data-todo-filter="${k}">${lbl}</button>`
                            ).join('')}
                        </div>
                        <button type="button" class="btn btn-primary btn-sm edit-only" id="btn-add-todo">${esc(t('add'))}</button>
                    </div>
                </div>
                ${!list.length ? `<div class="card section-empty">${esc(t('noItems'))}</div>` : `
                    <div style="display:flex; flex-direction:column; gap:9px;">
                        ${list.map(td => {
                            const proj = td.projectId ? appData.projects.find(p => p.id === td.projectId) : null;
                            const [pCls, pLbl] = prioBadge[td.priority] || prioBadge.normal;
                            return `
                                <div class="todo-row ${td.done ? 'done' : ''}">
                                    <input type="checkbox" ${td.done ? 'checked' : ''} ${isVisitorMode ? 'disabled' : ''} data-toggle-todo="${td.id}" style="margin-top:4px; accent-color:var(--accent); width:17px; height:17px; cursor:pointer;">
                                    <div style="flex:1; min-width:0;">
                                        <div class="todo-text" style="font-weight:600; font-size:14.5px;">${esc(td.text)}</div>
                                        <div style="display:flex; flex-wrap:wrap; gap:6px; margin-top:5px; align-items:center;">
                                            <span class="badge ${pCls}">${pLbl}</span>
                                            ${proj ? `<button type="button" class="badge badge-accent" style="cursor:pointer;" data-todo-proj="${proj.id}"><span class="ui-icon" data-ui-icon="gantt" aria-hidden="true"></span> ${esc(proj.title)}</button>` : ''}
                                            ${td.assignee ? `<span class="badge"><span class="ui-icon" data-ui-icon="person" aria-hidden="true"></span> ${esc(td.assignee)}</span>` : ''}
                                            ${td.note ? `<span style="font-size:12px; color:var(--text-muted);">${esc(td.note)}</span>` : ''}
                                        </div>
                                    </div>
                                    <button type="button" class="btn btn-ghost btn-xs edit-only" data-del-todo="${td.id}">×</button>
                                </div>
                            `;
                        }).join('')}
                    </div>
                `}
            `;
            const ab = sec.querySelector('#btn-add-todo');
            if (ab) ab.onclick = openTodoModal;
            sec.querySelectorAll('[data-todo-filter]').forEach(b => b.onclick = () => { todoFilter = b.dataset.todoFilter; renderTodosSection(sec); });
            sec.querySelectorAll('[data-toggle-todo]').forEach(ch => ch.onchange = () => {
                const td = appData.todos.find(x => x.id === ch.dataset.toggleTodo);
                if (td) { td.done = ch.checked; saveData(); renderAll(); }
            });
            sec.querySelectorAll('[data-todo-proj]').forEach(b => b.onclick = () => openFocusModal(b.dataset.todoProj));
            sec.querySelectorAll('[data-del-todo]').forEach(b => b.onclick = () => {
                appData.todos = appData.todos.filter(x => x.id !== b.dataset.delTodo);
                saveData(); renderAll();
            });
        }

        function renderInterestsSection(sec) {
            sec.innerHTML = `
                <div class="section-head">
                    ${renderSectionTitleHTML('interests')}
                    <button type="button" class="btn btn-primary btn-sm edit-only" id="btn-add-int">${esc(t('add'))}</button>
                </div>
                <div class="tags-wrap">
                    ${!appData.interests.length ? `<div class="card section-empty">${esc(t('noItems'))}</div>` :
                    appData.interests.map((tag, i) => `
                        <span class="tag-pill">
                            ${esc(tag)}
                            <button type="button" class="btn btn-ghost btn-xs edit-only" style="padding:0 4px;" data-del-int="${i}">✕</button>
                        </span>
                    `).join('')}
                </div>
            `;
            const ab = sec.querySelector('#btn-add-int');
            if (ab) ab.onclick = () => {
                openPromptModal({
                    title: 'Add interest or skill',
                    label: 'Name',
                    placeholder: 'e.g. Robotics, 3D Printing, Illustrator...',
                    onSubmit: val => {
                        appData.interests.push(val);
                        saveData(); renderAll();
                    }
                });
            };
            sec.querySelectorAll('[data-del-int]').forEach(b => b.onclick = () => {
                appData.interests.splice(Number(b.dataset.delInt), 1);
                saveData(); renderAll();
            });
        }

        /* ================= MODAL SYSTEM ================= */
        let managementActive=false, managementStack=[];
        function openModal({ title, bodyHTML, wide = false, onSave = null, saveLabel = null, extraButtons = '' }) {
            const ov = document.getElementById('modal-overlay');
            const card = document.getElementById('modal-card');
            const oldTitle=document.getElementById('modal-title').textContent;
            const body=document.getElementById('modal-body'),footer=document.getElementById('modal-foot');
            if(title==='Management workspace'){managementActive=true;managementStack=[];}
            else if(managementActive&&inlinePanel)return renderInlineModal({title,bodyHTML,onSave,saveLabel,extraButtons});
            else if(oldTitle!==title&&!ov.classList.contains('hidden')){
                managementStack.push({title:oldTitle,wide:card.classList.contains('wide'),body:[...body.childNodes],foot:[...footer.childNodes],scroll:body.scrollTop});
            }
            card.classList.toggle('management-workspace',managementActive);
            card.classList.toggle('wide', !!wide);
            document.getElementById('modal-title').textContent = title;
            document.getElementById('modal-body').innerHTML = bodyHTML;

            const foot = document.getElementById('modal-foot');
            foot.innerHTML = `${extraButtons}<button type="button" class="btn btn-surface" id="modal-cancel-btn">${esc((managementStack.length||quickReturn!==null&&title!=='Quick Search')?'Back':onSave ? t('cancel') : t('close'))}</button>` +
                (onSave ? `<button type="button" class="btn btn-primary" id="modal-save-btn">${esc(saveLabel || t('save'))}</button>` : '');

            ov.classList.remove('hidden');
            if(onSave&&!managementStack.length&&quickReturn===null)document.getElementById('modal-cancel-btn').hidden=true;
            document.getElementById('modal-cancel-btn').onclick = ()=>{if(confirmEditorClose())closeModal();};
            if (onSave) {
                document.getElementById('modal-save-btn').onclick = () => {
                    if (pendingFileReads > 0) {
                        showToast('Please wait, file is still loading...');
                        return;
                    }
                    const saveButton=document.getElementById('modal-save-btn');Promise.resolve(onSave()).then(result => { if (result !== false && document.getElementById('modal-save-btn')===saveButton) closeModal(); }).catch(e => showToast(e.message));
                };
            }
            return document.getElementById('modal-body');
        }

        function confirmOwnerVerification(tab='Overview'){
            const dialog=document.getElementById('owner-verification-dialog');
            dialog.querySelector('a').href='/two-factor?return=dashboard&tab='+encodeURIComponent(tab);
            dialog.showModal();
        }
        function confirmEditorClose(){const body=inlinePanel||document.getElementById('modal-body');return !body?.querySelector('[data-editor-dirty="1"]')||confirm('Discard unsaved input?');}
        document.getElementById('modal-overlay').addEventListener('input',e=>{if(e.target.matches('input,textarea,select,[contenteditable]'))e.target.dataset.editorDirty='1';});
        document.getElementById('modal-overlay').addEventListener('change',e=>{if(e.target.matches('input,textarea,select'))e.target.dataset.editorDirty='1';});
        const securityReviewSource = new URLSearchParams(location.search);
        const securityReviewReturn = securityReviewSource.get('from')==='security-review'
            ? '/management/security?tab='+encodeURIComponent(securityReviewSource.get('tab')||'Overview') : '';
        function closeModal() {
            document.querySelectorAll('#modal-body video').forEach(video=>video.pause());
            if(creationBusy)return;
            if(managementActive&&inlinePanel){closeInlinePanel();return;}
            const ov=document.getElementById('modal-overlay');if(ov.classList.contains('hidden'))return;
            if(managementStack.length){
                const prev=managementStack.pop();
                if(prev.title==='Quick Search')quickReturn=null;
                if(prev.title==='Management dashboard'||prev.title==='Management workspace'){openManagementDashboard(managementTab);return;}
                document.getElementById('modal-title').textContent=prev.title;
                document.getElementById('modal-card').classList.toggle('wide',prev.wide);
                const body=document.getElementById('modal-body');body.replaceChildren(...prev.body);document.getElementById('modal-foot').replaceChildren(...prev.foot);body.scrollTop=prev.scroll;return;
            }
            managementActive=false;managementStack=[];document.getElementById('modal-card').classList.remove('management-workspace');ov.classList.add('hidden');
            if(securityReviewReturn){location.assign(securityReviewReturn);return;}
            if(quickReturn!==null){const query=quickReturn;quickReturn=null;quickActions(query);}
        }

        document.addEventListener('click',event=>{
            const button=event.target.closest('[data-expand-video]');
            if(!button)return;
            button.previousElementSibling.pause();
            openModal({title:'Video',wide:true,bodyHTML:`<video class="expanded-video" src="${esc(button.dataset.expandVideo)}" controls playsinline autoplay></video>`});
        });

        function openLightbox(src) {
            document.getElementById('lightbox-img').src = src;
            document.getElementById('lightbox').classList.remove('hidden');
        }

        function openConfirmModal(message, onConfirm) {
            openModal({
                title: 'Confirm',
                bodyHTML: `<p style="font-size:14.5px; line-height:1.55;">${esc(message)}</p>`,
                saveLabel: t('delete'),
                onSave: () => { onConfirm(); }
            });
            const saveBtn = document.getElementById('modal-save-btn');
            if (saveBtn) {
                saveBtn.classList.remove('btn-primary');
                saveBtn.classList.add('btn-danger');
            }
        }

        function openPromptModal({ title, label, placeholder = '', defaultValue = '', type = 'text', allowEmpty = false, onSubmit }) {
            const body = openModal({
                title,
                bodyHTML: `
                    <div class="field">
                        <label>${esc(label)}</label>
                        <input class="input" id="pr-inp" type="${type}" value="${esc(defaultValue)}" placeholder="${esc(placeholder)}">
                    </div>
                `,
                onSave: () => {
                    const val = body.querySelector('#pr-inp').value.trim();
                    if (!allowEmpty && !val) { showToast(t('requiredField')); return false; }
                    onSubmit(val);
                }
            });
            const inp = body.querySelector('#pr-inp');
            if (inp) {
                inp.focus();
                inp.select();
                inp.onkeydown = e => {
                    if (e.key === 'Enter') {
                        e.preventDefault();
                        document.getElementById('modal-save-btn').click();
                    }
                };
            }
        }

        function openRenameSingleSectionModal(key) {
            const defName = getDefaultSectionLabel(key);
            const curName = (appData.customTitles && appData.customTitles[key]) || '';
            openPromptModal({
                title: 'Rename section',
                label: `New name for "${defName}" (leave blank for default)`,
                placeholder: defName,
                defaultValue: curName || defName,
                allowEmpty: true,
                onSubmit: val => {
                    appData.customTitles = appData.customTitles || {};
                    if (!val || val === defName) delete appData.customTitles[key];
                    else appData.customTitles[key] = val;
                    saveData(); renderAll(); showToast(t('saved'));
                }
            });
        }

        function openRenameSectionsModal() {
            const visible = getVisibleSections();
            const body = openModal({
                title: '✎ Rename Category & Sections',
                bodyHTML: `
                    <div class="field">
                        <label>Portfolio category (label in Main Menu)</label>
                        <input class="input" id="rs-cat" value="${esc(appData.category || '')}" placeholder="e.g. Engineering & Maker">
                    </div>
                    <div style="border-top:1px solid var(--border); padding-top:12px; display:flex; flex-direction:column; gap:10px;">
                        <div style="font-size:12.5px; color:var(--text-muted);">Leave a field blank to restore the default name.</div>
                        ${visible.map(key => {
                            const defName = getDefaultSectionLabel(key);
                            const cur = (appData.customTitles && appData.customTitles[key]) || '';
                            return `
                                <div class="field-row" style="align-items:center;">
                                    <span style="font-size:13px; color:var(--text-muted);">${esc(defName)}</span>
                                    <input class="input" data-rs-key="${key}" value="${esc(cur)}" placeholder="${esc(defName)}">
                                </div>
                            `;
                        }).join('')}
                    </div>
                `,
                onSave: () => {
                    appData.category = body.querySelector('#rs-cat').value.trim() || appData.category;
                    appData.customTitles = appData.customTitles || {};
                    body.querySelectorAll('[data-rs-key]').forEach(inp => {
                        const k = inp.dataset.rsKey;
                        const v = inp.value.trim();
                        if (!v) delete appData.customTitles[k];
                        else appData.customTitles[k] = v;
                    });
                    saveData(); renderAll(); showToast(t('saved'));
                }
            });
        }

        /* ================= MODALS: BANNER, PROFILE, BIO STATS ================= */
        function openBannerModal() {
            const b = appData.banner;
            let imgData = b.image || '';
            const body = openModal({
                title: t('editBanner'),
                bodyHTML: `
                    <label class="toggle-row"><span>Show banner</span><input type="checkbox" id="bm-vis" ${b.visible ? 'checked' : ''}></label>
                    <div class="field-row">
                        <div class="field"><label>Title</label><input class="input" id="bm-title" value="${esc(b.title)}"></div>
                        <div class="field"><label>Portfolio status</label>
                            <select class="select" id="bm-pf-status">
                                ${Object.entries(PORTFOLIO_STATUSES).map(([k, meta]) => `<option value="${k}" ${(appData.status || 'active') === k ? 'selected' : ''}>${esc(meta.label)}</option>`).join('')}
                            </select>
                        </div>
                    </div>
                    <div class="field-row">
                        <div class="field"><label>Portfolio category</label><input class="input" id="bm-cat" value="${esc(appData.category || '')}" placeholder="e.g. Engineering, Art..."></div>
                        <div class="field"><label>Subtitle</label><input class="input" id="bm-sub" value="${esc(b.subtitle)}"></div>
                    </div>
                    <div class="field-row">
                        <div class="field"><label>Display size</label>
                            <select class="select" id="bm-size">
                                <option value="compact" ${b.size === 'compact' ? 'selected' : ''}>Compact strip</option>
                                <option value="standard" ${b.size === 'standard' ? 'selected' : ''}>Standard</option>
                                <option value="large" ${b.size === 'large' ? 'selected' : ''}>Large / Showcase</option>
                                <option value="full" ${b.size === 'full' ? 'selected' : ''}>Full image (uncropped)</option>
                            </select>
                        </div>
                        <div class="field"><label>Image crop position</label>
                            <select class="select" id="bm-pos">
                                <option value="top" ${b.imagePos === 'top' ? 'selected' : ''}>Top</option>
                                <option value="center" ${b.imagePos === 'center' ? 'selected' : ''}>Center</option>
                                <option value="bottom" ${b.imagePos === 'bottom' ? 'selected' : ''}>Bottom</option>
                            </select>
                        </div>
                    </div>

                    <div class="field">
                        <label>Background</label>
                        <div style="display:flex; gap:8px; flex-wrap:wrap; align-items:center;">
                            <select class="select" id="bm-preset" style="max-width:240px;">
                                <option value="__blend__" ${b.type === 'blend' ? 'selected' : ''}>Auto-Blend (Color 1 → Color 2)</option>
                                ${Object.keys(BANNER_PRESETS).map(k => `<option value="${k}" ${b.type === 'preset' && b.preset === k ? 'selected' : ''}>Preset: ${k}</option>`).join('')}
                            </select>
                            <label class="upload-btn"><span class="ui-icon" data-ui-icon="image" aria-hidden="true"></span> ${esc(t('chooseImage'))}<input type="file" id="bm-file" accept="image/*"></label>
                            ${imgData ? `<button type="button" class="btn btn-danger btn-xs" id="bm-clr-img">Clear image</button>` : ''}
                        </div>
                        <div id="bm-img-status" style="font-size:12px; color:var(--text-muted);">${imgData ? 'Custom image set.' : 'No custom image (uses gradient).'}</div>
                    </div>
                `,
                onSave: () => {
                    b.visible = body.querySelector('#bm-vis').checked;
                    b.title = body.querySelector('#bm-title').value.trim();
                    appData.status = body.querySelector('#bm-pf-status').value;
                    appData.category = body.querySelector('#bm-cat').value.trim() || appData.category;
                    b.subtitle = body.querySelector('#bm-sub').value.trim();
                    b.size = body.querySelector('#bm-size').value;
                    b.imagePos = body.querySelector('#bm-pos').value;
                    const chosenBg = body.querySelector('#bm-preset').value;
                    b.image = imgData;
                    if (imgData) {
                        b.type = 'image';
                    } else if (chosenBg === '__blend__') {
                        b.type = 'blend';
                    } else {
                        b.type = 'preset';
                        b.preset = chosenBg;
                    }
                    saveData(); renderAll(); showToast(t('saved'));
                }
            });
            body.querySelector('#bm-file').onchange = async e => {
                const res = await readMediaFile(e.target.files[0], { maxWidth: 1800 });
                if (res) { imgData = res.data; body.querySelector('#bm-img-status').textContent = 'Image loaded: ' + res.name; }
            };
            const clr = body.querySelector('#bm-clr-img');
            if (clr) clr.onclick = () => { imgData = ''; body.querySelector('#bm-img-status').textContent = 'Image cleared.'; };
        }

        function openProfileModal(profId) {
            const existing = profId ? appData.profiles.find(x => x.id === profId) : null;
            const prof = existing ? JSON.parse(JSON.stringify(existing)) : { id: uid(), name: '', role: '', bio: '', avatar: '', links: [] };
            const businessProfile = ['business','professional','sales','freelancer','consultant','nonprofit'].includes(appData.template);

            const body = openModal({
                title: existing ? 'Edit profile' : 'Add profile',
                bodyHTML: `
                    ${businessProfile?'<details data-linkedin-import><summary>Import from LinkedIn</summary></details>':''}
                    <div class="field-row">
                        <div class="field"><label>Name *</label><input class="input" id="pr-name" maxlength="32" value="${esc(prof.name)}"></div>
                        <div class="field"><label>Role / Title</label><input class="input" id="pr-role" value="${esc(prof.role)}"></div>
                    </div>
                    <div class="field"><label>Bio</label><textarea class="textarea" id="pr-bio">${esc(prof.bio)}</textarea></div>
                    <div class="field">
                        <label>Profile picture</label>
                        <div style="display:flex; gap:10px; align-items:center;">
                            <label class="upload-btn"><span class="ui-icon" data-ui-icon="image" aria-hidden="true"></span> ${esc(t('chooseImage'))}<input type="file" id="pr-avatar" accept="image/*"></label>
                            <button type="button" class="btn btn-danger btn-xs" id="pr-clr-av" ${prof.avatar?'':'hidden'}>Remove</button>
                            <span id="pr-av-st" style="font-size:12px; color:var(--text-muted);">${prof.avatar ? 'Image set' : ''}</span>
                        </div>
                    </div>
                    <div class="field">
                        <div style="display:flex; justify-content:space-between; align-items:center;">
                            <label>Social & Media Links</label>
                            <button type="button" class="btn btn-surface btn-xs" id="pr-add-link">+ Link</button>
                        </div>
                        <div id="pr-links-list" style="display:flex; flex-direction:column; gap:8px;"></div>
                    </div>
                `,
                onSave: () => {
                    const name = body.querySelector('#pr-name').value.trim();
                    if (!name) { showToast(t('requiredField')); return false; }
                    prof.name = name;
                    prof.role = body.querySelector('#pr-role').value.trim();
                    prof.bio = body.querySelector('#pr-bio').value.trim();
                    prof.links = prof.links.filter(l => l.label.trim() && l.url.trim());
                    if (existing) Object.assign(existing, prof);
                    else appData.profiles.push(prof);
                    saveData(); renderAll(); showToast(t('saved'));
                }
            });

            function renderLinks() {
                const wrap = body.querySelector('#pr-links-list');
                wrap.innerHTML = prof.links.map((l, i) => `
                    <div style="display:flex; gap:6px; align-items:center;">
                        <span class="icon-preview-pill" data-li-prev="${i}">${renderSocialIcon(l.icon)}</span>
                        <select class="select" data-li-icon="${i}" style="width:124px; padding:7px;">
                            ${Object.entries(SOCIAL_ICON_LABELS).map(([k, lbl]) => `<option value="${k}" ${l.icon === k ? 'selected' : ''}>${lbl}</option>`).join('')}
                        </select>
                        <input class="input" data-li-lbl="${i}" value="${esc(l.label)}" placeholder="Label" style="flex:1;">
                        <input class="input" data-li-url="${i}" value="${esc(l.url)}" placeholder="https://... or email" style="flex:1.4;">
                        <button type="button" class="btn btn-ghost btn-xs" data-li-del="${i}">✕</button>
                    </div>
                `).join('');
                wrap.querySelectorAll('[data-li-icon]').forEach(el => el.onchange = () => {
                    const idx = Number(el.dataset.liIcon);
                    prof.links[idx].icon = el.value;
                    const prev = wrap.querySelector(`[data-li-prev="${idx}"]`);
                    if (prev) prev.innerHTML = renderSocialIcon(el.value);
                });
                wrap.querySelectorAll('[data-li-lbl]').forEach(el => el.oninput = () => prof.links[el.dataset.liLbl].label = el.value);
                wrap.querySelectorAll('[data-li-url]').forEach(el => el.oninput = () => {
                    const idx = Number(el.dataset.liUrl);
                    prof.links[idx].url = el.value;
                    const detected = detectIconFromUrl(el.value);
                    if (detected && prof.links[idx].icon !== detected) {
                        prof.links[idx].icon = detected;
                        const sel = wrap.querySelector(`[data-li-icon="${idx}"]`);
                        const prev = wrap.querySelector(`[data-li-prev="${idx}"]`);
                        if (sel) sel.value = detected;
                        if (prev) prev.innerHTML = renderSocialIcon(detected);
                    }
                });
                wrap.querySelectorAll('[data-li-del]').forEach(el => el.onclick = () => { prof.links.splice(Number(el.dataset.liDel), 1); renderLinks(); });
            }
            renderLinks();

            const linkedIn = body.querySelector('[data-linkedin-import]');
            if (linkedIn) linkedIn.addEventListener('toggle', () => {
                if (!linkedIn.open || linkedIn.dataset.loaded) return;
                linkedIn.dataset.loaded = '1';
                window.prepareLinkedInImport(linkedIn, api, (name, avatar) => {
                    if (name) body.querySelector('#pr-name').value = name;
                    if (avatar) {
                        prof.avatar = avatar;
                        body.querySelector('#pr-av-st').textContent = 'LinkedIn photo selected';
                        body.querySelector('#pr-clr-av').hidden = false;
                    }
                });
            });
            body.querySelector('#pr-add-link').onclick = () => { prof.links.push({ id: uid(), label: '', url: '', icon: 'website' }); renderLinks(); };
            body.querySelector('#pr-avatar').onchange = async e => {
                const res = await readMediaFile(e.target.files[0], { maxWidth: 400 });
                if (res) { prof.avatar = res.data; body.querySelector('#pr-av-st').textContent = 'Loaded: ' + res.name; body.querySelector('#pr-clr-av').hidden = false; }
            };
            const clr = body.querySelector('#pr-clr-av');
            if (clr) clr.onclick = () => { prof.avatar = ''; body.querySelector('#pr-av-st').textContent = 'Removed'; clr.hidden = true; };
        }

        function openBioStatsModal() {
            const bs = JSON.parse(JSON.stringify(appData.bioStats));
            const autoOptions = [
                ['avgProgress', 'Overall progress (%)'],
                ['activeProjects', 'Active projects'],
                ['completedProjects', 'Completed / Archive'],
                ['updatesCount', 'Build log updates'],
                ['goalsDone', 'Completed goals'],
                ['upcomingsCount', 'Upcomings'],
                ['todosDone', 'Tasks completed']
            ];
            const body = openModal({
                title: 'Bio Stats & Progress',
                bodyHTML: `
                    <label class="toggle-row"><span><strong>Show stats bar in bio</strong></span><input type="checkbox" id="bs-en" ${bs.enabled ? 'checked' : ''}></label>
                    <div class="field">
                        <label>Mode</label>
                        <select class="select" id="bs-mode">
                            <option value="auto" ${bs.mode === 'auto' ? 'selected' : ''}>Automatic (live numbers)</option>
                            <option value="custom" ${bs.mode === 'custom' ? 'selected' : ''}>Custom / Mix (custom label & value or auto)</option>
                        </select>
                    </div>
                    <div id="bs-auto-box" class="${bs.mode === 'custom' ? 'hidden' : ''}" style="display:flex; flex-direction:column; gap:6px;">
                        ${autoOptions.map(([k, lbl]) => `
                            <label class="toggle-row"><span>${lbl}</span><input type="color" title="KPI color" data-bs-color="${k}" value="${validColor((bs.autoColors||{})[k])||validColor(appData.settings.color1)||'#64748b'}"><input type="checkbox" data-bs-ak="${k}" ${(bs.autoKeys || []).includes(k) ? 'checked' : ''}></label>
                        `).join('')}
                    </div>
                    <div id="bs-custom-box" class="${bs.mode !== 'custom' ? 'hidden' : ''}" style="display:flex; flex-direction:column; gap:8px;">
                        <div style="display:flex; justify-content:space-between; align-items:center;">
                            <span style="font-size:12.5px; color:var(--text-muted);">Tip: if a value ends with <strong>%</strong>, a mini progress bar appears automatically!</span>
                            <button type="button" class="btn btn-surface btn-xs" id="bs-add-custom">+ Stat</button>
                        </div>
                        <div id="bs-custom-list" style="display:flex; flex-direction:column; gap:8px;"></div>
                    </div>
                `,
                onSave: () => {
                    bs.enabled = body.querySelector('#bs-en').checked;
                    bs.mode = body.querySelector('#bs-mode').value;
                    bs.autoKeys = [...body.querySelectorAll('[data-bs-ak]:checked')].map(x => x.dataset.bsAk);
                    bs.autoColors=Object.fromEntries([...body.querySelectorAll('[data-bs-color]')].map(el=>[el.dataset.bsColor,el.value]));
                    bs.customItems = (bs.customItems || []).filter(x => x.label.trim());
                    appData.bioStats = bs;
                    saveData(); renderAll(); showToast(t('saved'));
                }
            });

            function renderCustom() {
                const list = body.querySelector('#bs-custom-list');
                list.innerHTML = (bs.customItems || []).map((it, i) => `
                    <div style="display:flex; gap:6px; align-items:center; flex-wrap:wrap;">
                        <input class="input" data-ci-lbl="${i}" value="${esc(it.label)}" placeholder="Label (e.g. Projects)" style="flex:1; min-width:110px;">
                        <input class="input" data-ci-val="${i}" value="${esc(it.value)}" placeholder="Value (e.g. 12 or 80%)" style="flex:1; min-width:100px;" ${it.autoKey ? 'disabled' : ''}>
                        <select class="select" data-ci-auto="${i}" style="width:130px; padding:7px;">
                            <option value="">Custom value</option>
                            ${autoOptions.map(([k, lbl]) => `<option value="${k}" ${it.autoKey === k ? 'selected' : ''}>Auto: ${lbl}</option>`).join('')}
                        </select>
                        <input type="color" title="KPI color" data-ci-color="${i}" value="${validColor(it.color)||validColor(appData.settings.color1)||'#64748b'}"><button type="button" class="btn btn-ghost btn-xs" data-ci-del="${i}">✕</button>
                    </div>
                `).join('');
                list.querySelectorAll('[data-ci-color]').forEach(el=>el.oninput=()=>bs.customItems[el.dataset.ciColor].color=el.value);
                list.querySelectorAll('[data-ci-lbl]').forEach(el => el.oninput = () => bs.customItems[el.dataset.ciLbl].label = el.value);
                list.querySelectorAll('[data-ci-val]').forEach(el => el.oninput = () => bs.customItems[el.dataset.ciVal].value = el.value);
                list.querySelectorAll('[data-ci-auto]').forEach(el => el.onchange = () => { bs.customItems[el.dataset.ciAuto].autoKey = el.value; renderCustom(); });
                list.querySelectorAll('[data-ci-del]').forEach(el => el.onclick = () => { bs.customItems.splice(Number(el.dataset.ciDel), 1); renderCustom(); });
            }
            renderCustom();

            body.querySelector('#bs-mode').onchange = e => {
                const isCust = e.target.value === 'custom';
                body.querySelector('#bs-auto-box').classList.toggle('hidden', isCust);
                body.querySelector('#bs-custom-box').classList.toggle('hidden', !isCust);
            };
            body.querySelector('#bs-add-custom').onclick = () => {
                bs.customItems.push({ id: uid(), label: '', value: '', autoKey: '' });
                renderCustom();
            };
        }

        /* ================= MODALS: PROJECTS, FOCUS, LOGS, ARCHIVE PICKER ================= */
        async function openProjectModal(projId) {
            const teamEdit=projId&&appData.kind==='group';
            const edit=teamEdit?await beginTeamProject(appData.id,projId):null;
            if(teamEdit&&!edit)return;
            const existing = projId ? appData.projects.find(x => x.id === projId) : null;
            const proj = existing ? {links:[],logs:[],progress:0,...JSON.parse(JSON.stringify(edit?.project||existing))} : {
                id: uid(), title: '', description: '', progress: 0, status: 'active',
                assignee: '', cover: '', coverName: '', links: [], logs: []
            };
            const members = getTeamMemberNames();

            const body = openModal({
                title: existing ? 'Edit project' : 'New project',
                extraButtons: (existing ? `<button type="button" class="btn btn-danger" id="pm-del-btn" style="margin-right:auto;"><span class="ui-icon" data-ui-icon="trash" aria-hidden="true"></span> Delete</button>` : '')+(edit?'<button type="button" class="btn btn-surface" id="pm-copy">Download unsaved text</button>':''),
                bodyHTML: `
                    <div class="field"><label>Project title *</label><input class="input" id="pm-title" value="${esc(proj.title)}"></div>
                    <div class="field"><label>Description</label><textarea class="textarea" id="pm-desc">${esc(proj.description)}</textarea></div>
                    <div class="field-row">
                        <div class="field"><label>Progress (<span id="pm-pct-v">${proj.progress}</span>%)</label>
                            <input type="range" min="0" max="100" value="${proj.progress}" id="pm-prog" style="accent-color:var(--accent); margin-top:8px;">
                        </div>
                        ${members.length > 1 ? `
                            <div class="field"><label>Assigned to</label>
                                <select class="select" id="pm-ass">
                                    <option value="">— None —</option>
                                    ${members.map(m => `<option value="${esc(m)}" ${proj.assignee === m ? 'selected' : ''}>${esc(m)}</option>`).join('')}
                                </select>
                            </div>
                        ` : `<div></div>`}
                    </div>
                    <div class="field">
                        <label>Cover media (image, video or mp3)</label>
                        <div style="display:flex; gap:8px; align-items:center;">
                            <label class="upload-btn"><span class="ui-icon" data-ui-icon="attach" aria-hidden="true"></span> ${esc(t('chooseMedia'))}<input type="file" id="pm-file" accept="image/*,video/*,audio/*,.mp4,.webm,.mov,.mp3,.wav,.ogg"></label>
                            ${proj.cover ? `<button type="button" class="btn btn-danger btn-xs" id="pm-clr-cov">Clear</button>` : ''}
                            <span id="pm-cov-st" style="font-size:12px; color:var(--text-muted);">${proj.cover ? (proj.coverName || 'Media set') : ''}</span>
                        </div>
                    </div>
                    <div class="field">
                        <div style="display:flex; justify-content:space-between; align-items:center;">
                            <label>Project links (Demo, GitHub, Video, 3D files...)</label>
                            <button type="button" class="btn btn-surface btn-xs" id="pm-add-link">+ Link</button>
                        </div>
                        <div id="pm-links" style="display:flex; flex-direction:column; gap:7px;"></div>
                    </div>
                `,
                onSave: async () => {
                    const title = body.querySelector('#pm-title').value.trim();
                    if (!title) { showToast(t('requiredField')); return false; }
                    proj.title = title;
                    proj.description = body.querySelector('#pm-desc').value.trim();
                    proj.progress = Number(body.querySelector('#pm-prog').value) || 0;
                    const ass = body.querySelector('#pm-ass');
                    if (ass) proj.assignee = ass.value;
                    proj.links = (proj.links || []).filter(l => l.label.trim() && l.url.trim());
                    if(edit)return saveFullTeamProject(edit,proj);
                    if (existing) Object.assign(existing, proj);
                    else appData.projects.unshift(proj);
                    saveData(); renderAll(); showToast(t('saved'));
                }
            });

            body.querySelector('#pm-prog').oninput = e => { body.querySelector('#pm-pct-v').textContent = e.target.value; };
            body.querySelector('#pm-file').onchange = async e => {
                const res = await readMediaFile(e.target.files[0]);
                if (res) { proj.cover = res.data; proj.coverName = res.name; body.querySelector('#pm-cov-st').textContent = 'Loaded: ' + res.name; }
            };
            const clr = body.querySelector('#pm-clr-cov');
            if (clr) clr.onclick = () => { proj.cover = ''; proj.coverName = ''; body.querySelector('#pm-cov-st').textContent = 'Cleared'; };

            if(edit){
                const title=body.querySelector('#pm-title');
                trackTeamProjectEdit(title,edit);
                document.getElementById('pm-copy').onclick=()=>copyProjectText(title.value,body.querySelector('#pm-desc').value);
            }
            const delBtn = document.getElementById('pm-del-btn');
            if (delBtn) delBtn.onclick = async () => {
                if(edit){
                    if(confirm('Delete this project?') && await saveFullTeamProject(edit,null))closeModal();
                    return;
                }
                openConfirmModal('Delete this project?', () => {
                    appData.projects = appData.projects.filter(x => x.id !== existing.id);
                    saveData(); renderAll(); showToast(t('deleted'));
                });
            };

            function renderPLinks() {
                const wrap = body.querySelector('#pm-links');
                wrap.innerHTML = (proj.links || []).map((l, i) => `
                    <div style="display:flex; gap:6px; align-items:center;">
                        <span class="icon-preview-pill" data-pl-prev="${i}">${renderSocialIcon(l.icon)}</span>
                        <select class="select" data-pl-ic="${i}" style="width:124px; padding:7px;">
                            ${Object.entries(SOCIAL_ICON_LABELS).map(([k, lbl]) => `<option value="${k}" ${l.icon === k ? 'selected' : ''}>${lbl}</option>`).join('')}
                        </select>
                        <input class="input" data-pl-lbl="${i}" value="${esc(l.label)}" placeholder="Live Demo" style="flex:1;">
                        <input class="input" data-pl-url="${i}" value="${esc(l.url)}" placeholder="https://..." style="flex:1.4;">
                        <button type="button" class="btn btn-ghost btn-xs" data-pl-del="${i}">✕</button>
                    </div>
                `).join('');
                wrap.querySelectorAll('[data-pl-ic]').forEach(el => el.onchange = () => {
                    const idx = Number(el.dataset.plIc);
                    proj.links[idx].icon = el.value;
                    const prev = wrap.querySelector(`[data-pl-prev="${idx}"]`);
                    if (prev) prev.innerHTML = renderSocialIcon(el.value);
                });
                wrap.querySelectorAll('[data-pl-lbl]').forEach(el => el.oninput = () => proj.links[el.dataset.plLbl].label = el.value);
                wrap.querySelectorAll('[data-pl-url]').forEach(el => el.oninput = () => {
                    const idx = Number(el.dataset.plUrl);
                    proj.links[idx].url = el.value;
                    const detected = detectIconFromUrl(el.value);
                    if (detected && proj.links[idx].icon !== detected) {
                        proj.links[idx].icon = detected;
                        const sel = wrap.querySelector(`[data-pl-ic="${idx}"]`);
                        const prev = wrap.querySelector(`[data-pl-prev="${idx}"]`);
                        if (sel) sel.value = detected;
                        if (prev) prev.innerHTML = renderSocialIcon(detected);
                    }
                });
                wrap.querySelectorAll('[data-pl-del]').forEach(el => el.onclick = () => { proj.links.splice(Number(el.dataset.plDel), 1); renderPLinks(); });
            }
            renderPLinks();
            body.querySelector('#pm-add-link').onclick = () => { proj.links.push({ id: uid(), label: '', url: '', icon: 'demo' }); renderPLinks(); };
        }

        function blockMarkup(b) {
            const rows=b.text.split('\n').filter(x=>x.trim()).slice(0,100).map(x=>x.split(';'));
            let content='';
            if(b.type==='table')content=`<div style="overflow:auto"><table style="width:100%;border-collapse:collapse">${rows.map((r,i)=>`<tr>${r.slice(0,12).map(v=>`<${i?'td':'th'} style="padding:8px;border:1px solid var(--border);text-align:left">${esc(v)}</${i?'td':'th'}>`).join('')}</tr>`).join('')}</table></div>`;
            else if(b.type==='chart'){const values=rows.map(r=>[r[0],Number(r[1])]).filter(r=>Number.isFinite(r[1]));const max=Math.max(1,...values.map(r=>Math.abs(r[1])));content=values.map(([k,v])=>`<div style="margin:8px 0"><small>${esc(k)} · ${v}</small><div style="height:9px;background:var(--surface-alt)"><div style="height:100%;width:${Math.abs(v)/max*100}%;background:${esc(b.color)}"></div></div></div>`).join('');}
            else if(b.type==='github')content=`<p data-public-repository="${esc(b.text)}" role="status">Checking GitHub visibility…</p>`;
            else if(b.type==='code')content=`<pre style="overflow:auto;white-space:pre-wrap">${esc(b.text)}</pre>`;
            else if(b.type==='checklist')content=rows.map(r=>`<div>${r[0].startsWith('[x]')?'✓':'○'} ${esc(r[0].replace(/^\[[ x]\]\s*/i,''))}</div>`).join('');
            else if(b.type==='links')content=rows.map(r=>{let u;try{u=new URL(r[1]);if(u.protocol!=='https:'||u.username||u.password)return '';}catch(e){return '';}return `<p><a href="${esc(u.href)}" target="_blank" rel="noopener noreferrer">${esc(r[0])}</a></p>`;}).join('');
            else content=`<div style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(b.text)}</div>`;
            if(b.type==='media')content+=b.media.map(u=>u.startsWith('/media/pdf/')?`<p><a href="${esc(u)}" target="_blank" rel="noopener">Open PDF</a></p>`:renderMediaThumbHTML(u,u.split('/').pop())).join('');
            return `<div class="card" style="border-left:3px solid ${esc(b.color)}"><strong>${esc(b.title)}</strong>${b.private&&!isVisitorMode?' <small>Private</small>':''}${content}</div>`;
        }
        async function manageProjectBlocks(p){
            if(!canEditPortfolio())return;
            const team=appData.kind==='group';
            const edit=team?await beginTeamProject(appData.id,p.id):null;
            if(team&&!edit)return;
            const blocks=JSON.parse(JSON.stringify((edit?.project||p).blocks||[]));let library;
            const body=openModal({title:'Customize project modules',wide:true,bodyHTML:`<p>Public modules appear after publishing. For a GitHub module, enter a public repository as owner/repository.</p><div id="module-list"></div><button class="btn btn-primary" id="module-add">+ Add module</button><button type="button" class="btn btn-surface" id="project-connection-add">Import connected platform</button><div id="project-connection-options"></div>`,onSave:async()=>{if(blocks.some(b=>!b.title.trim())){showToast('Every module needs a name');return false;}try{for(const block of blocks.filter(block=>block.type==='github')){block.text=block.text.trim();await api('/api/github-repository?repo='+encodeURIComponent(block.text));}}catch(error){showToast('Choose a public GitHub repository. '+error.message);return false;}blocks.forEach(b=>b.title=b.title.trim());if(edit)return saveFullTeamProject(edit,{...edit.project,blocks});p.blocks=blocks;saveData();renderAll();}});
            if(edit)trackTeamProjectEdit(body.querySelector('#module-list'),edit);
            const draw=()=>{
                const el=body.querySelector('#module-list');
                el.innerHTML=blocks.map((b,i)=>`<div class="card" style="margin:10px 0"><strong>Module ${i+1}</strong> <button class="btn btn-surface btn-xs" data-up="${i}" ${i===0?'disabled':''}>↑</button> <button class="btn btn-surface btn-xs" data-down="${i}" ${i===blocks.length-1?'disabled':''}>↓</button> <button class="btn btn-surface btn-xs" data-remove="${i}">Remove</button><div class="field"><label>Name</label><input class="input" maxlength="120" data-f="title" data-i="${i}" value="${esc(b.title)}"></div><div style="display:flex;flex-wrap:wrap;gap:12px"><label>Type <select class="select" data-f="type" data-i="${i}">${['text','table','chart','code','checklist','media','links','github'].map(t=>`<option ${t===b.type?'selected':''}>${t}</option>`).join('')}</select></label><label>Accent <input type="color" data-f="color" data-i="${i}" value="${esc(b.color)}"></label><label><input type="checkbox" data-f="private" data-i="${i}" ${b.private?'checked':''}> Private</label></div><div class="field"><label>Content</label><textarea class="textarea" maxlength="20000" rows="4" data-f="text" data-i="${i}">${esc(b.text)}</textarea><small>Table: semicolon-separated columns. Chart: label;number. Links: label;https://URL. Checklist: [x] or [ ] per line.</small></div><div ${b.type==='media'?'':'hidden'}>${b.media.map((u,k)=>`<div style="overflow-wrap:anywhere"><small>${esc(u.split('/').pop())}</small> <button class="btn btn-surface btn-xs" data-unlink="${i}:${k}">Remove</button></div>`).join('')}<button class="btn btn-surface btn-xs" data-library="${i}">Choose existing media</button><div data-picker="${i}"></div></div></div>`).join('');
                el.querySelectorAll('[data-f]').forEach(x=>{x.oninput=()=>blocks[+x.dataset.i][x.dataset.f]=x.type==='checkbox'?x.checked:x.value;if(x.dataset.f==='type')x.onchange=()=>{blocks[+x.dataset.i].type=x.value;draw();};});
                const move=(i,d)=>{[blocks[i],blocks[i+d]]=[blocks[i+d],blocks[i]];draw();};
                el.querySelectorAll('[data-up]').forEach(x=>x.onclick=()=>move(+x.dataset.up,-1));el.querySelectorAll('[data-down]').forEach(x=>x.onclick=()=>move(+x.dataset.down,1));el.querySelectorAll('[data-remove]').forEach(x=>x.onclick=()=>{blocks.splice(+x.dataset.remove,1);draw();});el.querySelectorAll('[data-unlink]').forEach(x=>x.onclick=()=>{const [i,k]=x.dataset.unlink.split(':').map(Number);blocks[i].media.splice(k,1);draw();});
                el.querySelectorAll('[data-library]').forEach(x=>x.onclick=async()=>{const i=+x.dataset.library,b=blocks[i],target=el.querySelector('[data-picker="'+i+'"]');try{library=library||await api('/api/media-library');if(!target.isConnected)return;target.innerHTML='<input class="input" placeholder="Filter media"><div style="max-height:180px;overflow:auto"></div><button class="btn btn-surface btn-xs">Add selected</button>';const filter=target.querySelector('input'),out=target.querySelector('div'),selected=new Set();const results=()=>{const list=window.PortfolioUI.rankedSearch(library.files,filter.value,f=>[f.name,f.url].join(' ')).slice(0,200);out.innerHTML=list.map((f,k)=>`<label style="display:block;overflow-wrap:anywhere"><input type="checkbox" data-pick="${k}" ${selected.has(f.url)?'checked':''}> ${esc(f.name)}</label>`).join('');out.querySelectorAll('[data-pick]').forEach(c=>c.onchange=()=>{const u=list[+c.dataset.pick].url;if(c.checked)selected.add(u);else selected.delete(u);});};filter.oninput=results;results();target.querySelector('button').onclick=()=>{const next=[...new Set([...b.media,...selected])];if(next.length>30)return showToast('Maximum 30 media files');b.media=next;draw();};}catch(e){showToast(e.message);}});
            };
            const github=document.createElement('div');
            body.prepend(github);
            githubImportControl(github,repo=>{
                if(blocks.length>=60){showToast('Maximum 60 modules');return false;}
                blocks.push({id:uid(),type:'github',title:repo.slug,text:repo.slug,private:true,color:'#648C83',media:[]});
                draw();
            });
            const connectedButton=body.querySelector('#project-connection-add');
            connectedButton.onclick=async()=>{
                const options=body.querySelector('#project-connection-options');
                connectedButton.disabled=true;
                try{
                    const {items}=await api('/api/my-connected-platforms');
                    if(!items.length){options.textContent='Connect an account in Manage External Apps first.';return;}
                    options.innerHTML=`<label>Connected account<select class="input">${items.map((item,i)=>`<option value="${i}">${esc(item.provider)}${item.provider==='Twitch'?' channel link':''} · ${esc(item.label)}</option>`).join('')}</select></label><button type="button" class="btn btn-surface">Add private module</button>`;
                    options.querySelector('button').onclick=()=>{
                        if(blocks.length>=60)return showToast('Maximum 60 modules');
                        const item=items[Number(options.querySelector('select').value)];
                        blocks.push({id:uid(),type:item.url?'links':'text',title:item.provider,text:item.url?item.label+';'+item.url:item.label,private:true,color:'#648C83',media:[]});
                        draw();
                    };
                }catch(error){showToast(error.message);}finally{connectedButton.disabled=false;}
            };
            draw();body.querySelector('#module-add').onclick=()=>{if(blocks.length>=60)return showToast('Maximum 60 modules');blocks.push({id:uid(),type:'text',title:'',text:'',private:true,color:'#648C83',media:[]});draw();body.querySelectorAll('[data-f="title"]')[blocks.length-1].focus();};
        }

        function openFocusModal(projId) {
            const p = appData.projects.find(x => x.id === projId);
            if (!p) return;
            const pct = Math.min(100, Math.max(0, Number(p.progress) || 0));
            const isArch = p.status === 'completed' || p.status === 'archived';

            const body = openModal({
                title: p.title,
                wide: true,
                bodyHTML: `
                    <div style="display:flex; flex-wrap:wrap; gap:8px; justify-content:space-between; align-items:center;">
                        <div style="display:flex; gap:6px; flex-wrap:wrap;">
                            ${p.status === 'completed' ? `<span class="badge badge-success"><span class="ui-icon" data-ui-icon="check" aria-hidden="true"></span> ${esc(t('completed'))}</span>` : p.status === 'archived' ? `<span class="badge badge-warn"><span class="ui-icon" data-ui-icon="archive" aria-hidden="true"></span> ${esc(t('archived'))}</span>` : `<span class="badge badge-accent"><span class="ui-icon" data-ui-icon="gantt" aria-hidden="true"></span> Active</span>`}
                            ${p.assignee ? `<span class="badge"><span class="ui-icon" data-ui-icon="person" aria-hidden="true"></span> ${esc(p.assignee)}</span>` : ''}
                        </div>
                        <div class="edit-only" style="display:flex; gap:6px; flex-wrap:wrap;">
                            <button type="button" class="btn btn-surface btn-sm" id="fm-edit">✎ Edit</button>
                            ${!isArch ? `
                                <button type="button" class="btn btn-success btn-sm" id="fm-fin"><span class="ui-icon" data-ui-icon="check" aria-hidden="true"></span> ${esc(t('finish'))}</button>
                                <button type="button" class="btn btn-surface btn-sm" id="fm-arch"><span class="ui-icon" data-ui-icon="archive" aria-hidden="true"></span> ${esc(t('archiveBtn'))}</button>
                            ` : `<button type="button" class="btn btn-primary btn-sm" id="fm-reopen">${esc(t('reopen'))}</button>`}
                        </div>
                    </div>
                    ${p.cover ? renderMediaThumbHTML(p.cover, p.coverName) : ''}
                    ${p.description ? `<p style="font-size:15px; line-height:1.65; white-space:pre-wrap;">${esc(p.description)}</p>` : ''}
                    ${(p.links && p.links.length) ? `
                        ${renderExternalLinks(actionAvailable(appData,'links')||canEditPortfolio()?p.links:[])}
                    ` : ''}
                    <div class="progress-wrap">
                        <div class="progress-head"><span>Progress</span><span id="fm-pct">${pct}%</span></div>
                        ${isVisitorMode ? `<div class="progress-readonly"><div style="width:${pct}%"></div></div>` :
                        `<input type="range" min="0" max="100" value="${pct}" class="progress-slider" id="fm-slider" style="background:linear-gradient(to right, var(--accent) ${pct}%, var(--surface-alt) ${pct}%);">`}
                    </div>
                    ${owner||collaborator?'<button class="btn btn-surface" id="fm-history">History</button><button class="btn btn-surface" id="fm-access">Team access</button><button class="btn btn-surface" id="fm-report">Report portfolio</button>':''}${collaborator&&portfolioRoles[appData.id]!=='Admin'&&editableProjects[appData.id]?.includes(p.id)?'<button class="btn btn-primary" id="fm-collab-edit">Edit project</button>':''}${owner&&!isVisitorMode?'<button class="btn btn-surface" id="fm-blocks">Customize project modules</button>':''}
                    ${!publicViewing&&appData.kind==='group'&&(owner||portfolioRoles[appData.id]==='Admin'||editableProjects[appData.id]?.includes(p.id))?'<button class="btn btn-surface" id="fm-project-lock"><span class="ui-icon" data-ui-icon="lock" aria-hidden="true"></span> Edit locks</button>':''}
                    ${(p.blocks||[]).filter(b=>!isVisitorMode||!b.private).map(blockMarkup).join('')}
                    <div class="log-box">
                        <div style="display:flex; justify-content:space-between; align-items:center;">
                            <strong><span class="ui-icon" data-ui-icon="file" aria-hidden="true"></span> Build Log / Updates (${(p.logs || []).length})</strong>
                            <button type="button" class="btn btn-primary btn-xs edit-only" id="fm-add-log">+ Update</button>
                        </div>
                        <div style="display:flex; flex-direction:column; gap:10px;">
                            ${!(p.logs && p.logs.length) ? `<div style="font-size:13px; color:var(--text-muted);">No updates yet.</div>` :
                            p.logs.map(lg => `
                                <div class="log-item">
                                    <div style="font-size:12px; color:var(--text-muted);">${esc(lg.date)}</div>
                                    ${lg.note ? `<div style="white-space:pre-wrap;">${esc(lg.note)}</div>` : ''}
                                    ${lg.media ? renderMediaThumbHTML(lg.media, lg.mediaName) : ''}
                                </div>
                            `).join('')}
                        </div>
                    </div>
                `
            });

            const access=body.querySelector('#fm-access');if(access)access.onclick=()=>openPortfolioAccess(appData.id);const report=body.querySelector('#fm-report');if(report)report.onclick=()=>reportPortfolio(appData.id);const hist=body.querySelector('#fm-history');if(hist)hist.onclick=()=>projectHistory(p);const ce=body.querySelector('#fm-collab-edit');if(ce)ce.onclick=()=>editCollaboratorProject(p);const mb=body.querySelector('#fm-blocks');if(mb)mb.onclick=()=>manageProjectBlocks(p);
            const lockButton=body.querySelector('#fm-project-lock');
            if(lockButton)lockButton.onclick=()=>teamProjectLocks(appData.id,p.id);
            bindMediaInteractions(body);
            const sl = body.querySelector('#fm-slider');
            if (sl) {
                sl.oninput = () => {
                    const v = Number(sl.value);
                    sl.style.background = `linear-gradient(to right, var(--accent) ${v}%, var(--surface-alt) ${v}%)`;
                    body.querySelector('#fm-pct').textContent = v + '%';
                };
                sl.onchange = async () => {
                    const value=Number(sl.value);
                    if(!await changeProject(p,current=>{current.progress=value;})){sl.value=p.progress;sl.oninput();}
                };
            }
            const eb = body.querySelector('#fm-edit'); if (eb) eb.onclick = () => openProjectModal(p.id);
            const ab = body.querySelector('#fm-add-log'); if (ab) ab.onclick = () => openAddLogModal(p.id, true);
            const fb = body.querySelector('#fm-fin'); if (fb) fb.onclick = async () => {if(await changeProject(p,current=>{current.status='completed';current.progress=100;}))closeModal();};
            const arb = body.querySelector('#fm-arch'); if (arb) arb.onclick = async () => {if(await changeProject(p,current=>{current.status='archived';}))closeModal();};
            const rb = body.querySelector('#fm-reopen'); if (rb) rb.onclick = async () => {if(await changeProject(p,current=>{current.status='active';}))closeModal();};
        }

        async function openAddLogModal(projId, reopenFocus = false) {
            const p = appData.projects.find(x => x.id === projId);
            if (!p) return;
            const team=appData.kind==='group';
            const edit=team?await beginTeamProject(appData.id,projId):null;
            if(team&&!edit)return;
            const updateId=uid();
            let mediaData = '', mediaName = '';
            const body = openModal({
                title: 'Add update',
                bodyHTML: `
                    <div class="field"><label>Date</label><input type="date" class="input" id="lg-date" value="${new Date().toISOString().slice(0, 10)}"></div>
                    <div class="field"><label>Note *</label><textarea class="textarea" id="lg-note" placeholder="What did you build or learn?"></textarea></div>
                    <div class="field">
                        <label>Attachment (image, video or mp3)</label>
                        <label class="upload-btn"><span class="ui-icon" data-ui-icon="attach" aria-hidden="true"></span> ${esc(t('chooseMedia'))}<input type="file" id="lg-file" accept="image/*,video/*,audio/*,.mp4,.webm,.mov,.mp3,.wav,.ogg"></label>
                        <div id="lg-st" style="font-size:12px; color:var(--text-muted);"></div>
                    </div>
                `,
                onSave: async () => {
                    const note = body.querySelector('#lg-note').value.trim();
                    if (!note && !mediaData) { showToast('Enter a note or attach media.'); return false; }
                    const target=edit?{...edit.project}:p;
                    target.logs=[{id:updateId,date:body.querySelector('#lg-date').value,note,media:mediaData,mediaName},...(target.logs||[])];
                    openLogProjects.add(p.id);
                    if(edit){if(!await saveFullTeamProject(edit,target))return false;}
                    else {saveData();renderAll();showToast('Update posted!');}
                    if (reopenFocus) setTimeout(() => openFocusModal(p.id), 30);
                }
            });
            if(edit)trackTeamProjectEdit(body.querySelector('#lg-note'),edit);
            body.querySelector('#lg-file').onchange = async e => {
                const res = await readMediaFile(e.target.files[0]);
                if (res) { mediaData = res.data; mediaName = res.name; body.querySelector('#lg-st').textContent = 'Loaded: ' + res.name; }
            };
        }

        function openArchivePickerModal() {
            const active = appData.projects.filter(p => p.status !== 'completed' && p.status !== 'archived');
            const body = openModal({
                title: t('moveArchive'),
                bodyHTML: !active.length
                    ? `<p style="color:var(--text-muted);">You currently have no active projects to move.</p>`
                    : `<div style="display:flex; flex-direction:column; gap:10px;">
                        ${active.map(p => `
                            <div class="card" style="flex-direction:row; align-items:center; justify-content:space-between; padding:13px 15px;">
                                <div>
                                    <div style="font-weight:700;">${esc(p.title)}</div>
                                    <div style="font-size:12px; color:var(--text-muted);">Progress: ${p.progress || 0}%</div>
                                </div>
                                <div style="display:flex; gap:6px;">
                                    <button type="button" class="btn btn-success btn-xs" data-pk-fin="${p.id}"><span class="ui-icon" data-ui-icon="check" aria-hidden="true"></span> Finish</button>
                                    <button type="button" class="btn btn-surface btn-xs" data-pk-arch="${p.id}"><span class="ui-icon" data-ui-icon="archive" aria-hidden="true"></span> Archive</button>
                                </div>
                            </div>
                        `).join('')}
                    </div>`
            });
            body.querySelectorAll('[data-pk-fin]').forEach(b => b.onclick = () => {
                const p = appData.projects.find(x => x.id === b.dataset.pkFin);
                if (p) { p.status = 'completed'; p.progress = 100; saveData(); closeModal(); renderAll(); showToast('Project completed!'); }
            });
            body.querySelectorAll('[data-pk-arch]').forEach(b => b.onclick = () => {
                const p = appData.projects.find(x => x.id === b.dataset.pkArch);
                if (p) { p.status = 'archived'; saveData(); closeModal(); renderAll(); showToast('Project archived!'); }
            });
        }

        /* ================= MODALS: CERTS, ART, MUSIC, COMMISSIONS, GOALS, TODOS ================= */
        function openCertModal(certId) {
            const existing = certId ? appData.certs.find(x => x.id === certId) : null;
            const c = existing ? JSON.parse(JSON.stringify(existing)) : { id: uid(), title: '', issuer: '', date: '', status: 'owned', note: '', file: '', fileName: '', allowDownload: false };
            const body = openModal({
                title: existing ? 'Edit Certificate / Study' : 'Add Certificate / Study',
                bodyHTML: `
                    <div class="field"><label>Diploma, certificate or study name *</label><input class="input" id="cm-title" value="${esc(c.title)}"></div>
                    <div class="field-row">
                        <div class="field"><label>School / Institution</label><input class="input" id="cm-iss" value="${esc(c.issuer)}"></div>
                        <div class="field"><label>Year / Period</label><input class="input" id="cm-date" value="${esc(c.date)}" placeholder="2025 - present"></div>
                    </div>
                    <div class="field"><label>Status</label>
                        <select class="select" id="cm-stat">
                            <option value="owned" ${c.status !== 'studying' ? 'selected' : ''}>✓ Earned / Completed</option>
                            <option value="studying" ${c.status === 'studying' ? 'selected' : ''}>Currently studying</option>
                        </select>
                    </div>
                    <div class="field"><label>Notes (optional)</label><textarea class="textarea" id="cm-note">${esc(c.note)}</textarea></div>
                    <div class="field">
                        <label>Attach file (PDF or image, optional)</label>
                        <div style="display:flex; gap:8px; align-items:center;">
                            <label class="upload-btn"><span class="ui-icon" data-ui-icon="file" aria-hidden="true"></span> Choose file<input type="file" id="cm-file" accept=".pdf,image/*"></label>
                            ${c.file ? `<button type="button" class="btn btn-danger btn-xs" id="cm-clr">Clear</button>` : ''}
                            <span id="cm-st" style="font-size:12px; color:var(--text-muted);">${c.fileName || ''}</span>
                        </div>
                    </div>
                    <label><input id="cm-download" type="checkbox" ${c.allowDownload!==false?'checked':''}> Allow viewers to download this file</label>
                `,
                onSave: () => {
                    const title = body.querySelector('#cm-title').value.trim();
                    if (!title) { showToast(t('requiredField')); return false; }
                    c.title = title;
                    c.issuer = body.querySelector('#cm-iss').value.trim();
                    c.date = body.querySelector('#cm-date').value.trim();
                    c.status = body.querySelector('#cm-stat').value;
                    c.note = body.querySelector('#cm-note').value.trim();
                    c.allowDownload = body.querySelector('#cm-download').checked;
                    if (existing) Object.assign(existing, c); else appData.certs.unshift(c);
                    saveData(); renderAll(); showToast(t('saved'));
                }
            });
            body.querySelector('#cm-file').onchange = async e => {
                const res = await readMediaFile(e.target.files[0], { compress: false });
                if (res) { c.file = res.data; c.fileName = res.name; body.querySelector('#cm-st').textContent = res.name; }
            };
            const clr = body.querySelector('#cm-clr');
            if (clr) clr.onclick = () => { c.file = ''; c.fileName = ''; body.querySelector('#cm-st').textContent = 'Cleared'; };
        }

        function openBookPage(existing) {
            const portfolio=appData;
            let image=existing?.image||'',busy=false;
            const form=openModal({title:existing?'Edit page':'Add page',bodyHTML:`
                <label>Page title<input class="input" data-title maxlength="100" value="${esc(existing?.title||'Page '+(portfolio.artworks.length+1))}"></label>
                <label>Page text<textarea class="textarea" data-text maxlength="20000">${esc(existing?.note||'')}</textarea></label>
                <label>Import a text page (.txt)<input type="file" data-import accept=".txt,text/plain"></label>
                <label>Page image<input type="file" data-image accept="image/png,image/jpeg,image/webp,image/gif"></label>
                <small data-status role="status">${image?'Image attached':''}</small>
                <label>Page number<input class="input" data-order type="number" min="1" max="${portfolio.artworks.length+(existing?0:1)}" value="${existing?portfolio.artworks.indexOf(existing)+1:portfolio.artworks.length+1}"></label>`,
                onSave:()=>{
                    if(busy||appData!==portfolio||!canEditPortfolio())return false;
                    const title=form.querySelector('[data-title]').value.trim(),note=form.querySelector('[data-text]').value.trim();
                    const order=form.querySelector('[data-order]');
                    if(!title||(!note&&!image)||!order.value||!order.reportValidity()){showToast('Add a title, page content and a valid page number.');return false;}
                    const page={...existing,id:existing?.id||uid(),title,note,image,status:existing?.status||'finished'};
                    if(existing)portfolio.artworks.splice(portfolio.artworks.indexOf(existing),1);
                    portfolio.artworks.splice(Number(order.value)-1,0,page);
                    saveData();renderAll();
                }});
            const status=form.querySelector('[data-status]');
            const inputs=form.querySelectorAll('input[type=file]');
            for(const input of inputs)input.onchange=async()=>{
                const file=input.files[0];if(!file||busy)return;
                busy=true;inputs.forEach(field=>field.disabled=true);status.textContent='Reading page…';
                try{
                    if(input.hasAttribute('data-import')){
                        if(!/\.txt$/i.test(file.name)||file.size>80000)throw Error('Choose a UTF-8 text file of up to 20,000 characters.');
                        const text=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
                        if(text.includes('\0')||text.length>20000)throw Error('Choose a text page of up to 20,000 characters.');
                        form.querySelector('[data-text]').value=text;
                    }else{
                        if(!['image/jpeg','image/webp','image/png','image/gif'].includes(file.type))throw Error('Choose a JPEG, PNG, GIF or WebP page.');
                        const uploaded=await readMediaFile(file);
                        if(!uploaded||uploaded.kind!=='image')throw Error('Unable to attach this image.');
                        image=uploaded.data;
                    }
                    status.textContent=file.name+' ready';
                }catch(error){status.textContent=error.message;}finally{busy=false;inputs.forEach(field=>field.disabled=false);}
            };
        }

        function openArtworkModal(artId) {
            if(isBookPortfolio(appData))return openBookPage(artId?appData.artworks.find(x=>x.id===artId):null);
            const existing = artId ? appData.artworks.find(x => x.id === artId) : null;
            const a = existing ? JSON.parse(JSON.stringify(existing)) : { id: uid(), title: '', status: 'finished', note: '', image: '', timelapse: '' };
            const body = openModal({
                title: existing ? 'Edit artwork' : 'Add Artwork / Timelapse',
                bodyHTML: `
                    <div class="field-row">
                        <div class="field"><label>Title *</label><input class="input" id="am-title" value="${esc(a.title)}"></div>
                        <div class="field"><label>Status</label>
                            <select class="select" id="am-stat">
                                <option value="finished" ${a.status === 'finished' ? 'selected' : ''}>✓ Finished</option>
                                <option value="wip" ${a.status === 'wip' ? 'selected' : ''}>Work in progress</option>
                                <option value="dropped" ${a.status === 'dropped' ? 'selected' : ''}>✕ Dropped</option>
                            </select>
                        </div>
                    </div>
                    <div class="field"><label>Description</label><textarea class="textarea" id="am-note">${esc(a.note)}</textarea></div>
                    <div class="field-row">
                        <div class="field"><label>Artwork image</label>
                            <label class="upload-btn"><span class="ui-icon" data-ui-icon="art" aria-hidden="true"></span> ${esc(t('chooseImage'))}<input type="file" id="am-img" accept="image/*"></label>
                            <span id="am-img-st" style="font-size:12px; color:var(--text-muted);">${a.image ? 'Image set' : ''}</span>
                        </div>
                        <div class="field"><label>Timelapse video (.mp4/.webm/.mov)</label>
                            <label class="upload-btn"><span class="ui-icon" data-ui-icon="video" aria-hidden="true"></span> Choose video<input type="file" id="am-vid" accept="video/*,.mp4,.webm,.mov,.m4v"></label>
                            <span id="am-vid-st" style="font-size:12px; color:var(--text-muted);">${a.timelapse ? 'Video set' : ''}</span>
                        </div>
                    </div>
                `,
                onSave: () => {
                    const title = body.querySelector('#am-title').value.trim();
                    if (!title) { showToast(t('requiredField')); return false; }
                    a.title = title;
                    a.status = body.querySelector('#am-stat').value;
                    a.note = body.querySelector('#am-note').value.trim();
                    if (existing) Object.assign(existing, a); else appData.artworks.unshift(a);
                    saveData(); renderAll(); showToast(t('saved'));
                }
            });
            body.querySelector('#am-img').onchange = async e => {
                const res = await readMediaFile(e.target.files[0]);
                if (res) { a.image = res.data; body.querySelector('#am-img-st').textContent = res.name; }
            };
            body.querySelector('#am-vid').onchange = async e => {
                const res = await readMediaFile(e.target.files[0], { compress: false });
                if (res) { a.timelapse = res.data; body.querySelector('#am-vid-st').textContent = res.name; }
            };
        }

        function openTrackModal(trkId) {
            const existing = trkId ? appData.musicTracks.find(x => x.id === trkId) : null;
            const tr = existing ? JSON.parse(JSON.stringify(existing)) : { id: uid(), title: '', genre: '', bpm: '', note: '', cover: '', audio: '' };
            const body = openModal({
                title: existing ? 'Edit track' : 'Add Music / Audio',
                bodyHTML: `
                    <div class="field"><label>Track title *</label><input class="input" id="tm-title" value="${esc(tr.title)}"></div>
                    <div class="field-row">
                        <div class="field"><label>Genre</label><input class="input" id="tm-genre" value="${esc(tr.genre)}" placeholder="Synthwave, Lo-fi..."></div>
                        <div class="field"><label>BPM</label><input class="input" id="tm-bpm" value="${esc(tr.bpm)}" placeholder="120"></div>
                    </div>
                    <div class="field"><label>Note</label><textarea class="textarea" id="tm-note">${esc(tr.note)}</textarea></div>
                    <div class="field-row">
                        <div class="field"><label>Audio file (.mp3/.wav/.ogg)</label>
                            <label class="upload-btn"><span class="ui-icon" data-ui-icon="music" aria-hidden="true"></span>  Choose audio<input type="file" id="tm-aud" accept="audio/*,.mp3,.wav,.ogg,.m4a,.flac"></label>
                            <span id="tm-aud-st" style="font-size:12px; color:var(--text-muted);">${tr.audio ? 'Audio set' : ''}</span>
                        </div>
                        <div class="field"><label>Cover art</label>
                            <label class="upload-btn"><span class="ui-icon" data-ui-icon="image" aria-hidden="true"></span> ${esc(t('chooseImage'))}<input type="file" id="tm-cov" accept="image/*"></label>
                            <span id="tm-cov-st" style="font-size:12px; color:var(--text-muted);">${tr.cover ? 'Cover set' : ''}</span>
                        </div>
                    </div>
                `,
                onSave: () => {
                    const title = body.querySelector('#tm-title').value.trim();
                    if (!title) { showToast(t('requiredField')); return false; }
                    tr.title = title;
                    tr.genre = body.querySelector('#tm-genre').value.trim();
                    tr.bpm = body.querySelector('#tm-bpm').value.trim();
                    tr.note = body.querySelector('#tm-note').value.trim();
                    if (existing) Object.assign(existing, tr); else appData.musicTracks.unshift(tr);
                    saveData(); renderAll(); showToast(t('saved'));
                }
            });
            body.querySelector('#tm-aud').onchange = async e => {
                const res = await readMediaFile(e.target.files[0], { compress: false });
                if (res) { tr.audio = res.data; body.querySelector('#tm-aud-st').textContent = res.name; }
            };
            body.querySelector('#tm-cov').onchange = async e => {
                const res = await readMediaFile(e.target.files[0], { maxWidth: 600 });
                if (res) { tr.cover = res.data; body.querySelector('#tm-cov-st').textContent = res.name; }
            };
        }

        function openCommissionsModal(section=null) {
            const portfolio=appData;
            const c = structuredClone(section?.commissionSet || portfolio.commissions);
            const body = openModal({
                title: 'Configure Commissions',
                wide: true,
                bodyHTML: `
                    <div class="field-row">
                        <div class="field"><label>Status</label>
                            <select class="select" id="co-stat">
                                <option value="open" ${c.status === 'open' ? 'selected' : ''}>Open</option>
                                <option value="waitlist" ${c.status === 'waitlist' ? 'selected' : ''}>Waitlist</option>
                                <option value="closed" ${c.status === 'closed' ? 'selected' : ''}>Closed</option>
                            </select>
                        </div>
                        <div class="field"><label>Currency & Contact email</label>
                            <div style="display:flex; gap:6px;">
                                <input class="input" id="co-cur" value="${esc(c.currency || '€')}" style="width:60px;">
                                <input class="input" id="co-mail" value="${esc(c.contactEmail || '')}" placeholder="you@email.com">
                            </div>
                        </div>
                    </div>
                    <div class="field"><label>Maximum pending requests (0–50)</label><input class="input" type="number" min="0" max="50" step="1" id="co-limit" value="${Number.isInteger(c.pendingLimit)?Math.max(0,Math.min(50,c.pendingLimit)):50}"><small>New and read requests occupy a slot. Closing a request frees a slot. Publish changes to apply.</small></div><div class="field"><label>Terms</label><input class="input" id="co-terms" value="${esc(c.terms || '')}"></div>
                    <div class="field">
                        <div style="display:flex; justify-content:space-between;"><label>Packages</label><button type="button" class="btn btn-surface btn-xs" id="co-add-t">+ Package</button></div>
                        <div id="co-tiers" style="display:flex; flex-direction:column; gap:8px;"></div>
                    </div>
                    <div class="field">
                        <div style="display:flex; justify-content:space-between;"><label>Optional add-ons</label><button type="button" class="btn btn-surface btn-xs" id="co-add-a">+ Add-on</button></div>
                        <div id="co-addons" style="display:flex; flex-direction:column; gap:8px;"></div>
                    </div>
                `,
                onSave: () => {
                    const limit=Number(body.querySelector('#co-limit').value);if(!body.querySelector('#co-limit').value||!Number.isInteger(limit)||limit<0||limit>50){showToast('Enter a whole number from 0 to 50');return false;}c.pendingLimit=limit;
                    c.status = body.querySelector('#co-stat').value;
                    c.currency = body.querySelector('#co-cur').value.trim() || '€';
                    c.contactEmail = body.querySelector('#co-mail').value.trim();
                    c.terms = body.querySelector('#co-terms').value.trim();
                    c.tiers = (c.tiers || []).filter(x => x.name.trim());
                    c.addons = (c.addons || []).filter(x => x.name.trim());
                    if(!canEditPortfolio()||appData!==portfolio||(section&&!portfolio.customSections.includes(section)))return false;
                    if(c.currency.length>12||c.contactEmail.length>160||c.terms.length>3000||c.tiers.length>25||c.addons.length>25
                            ||[...c.tiers,...c.addons].some(entry=>entry.name.length>120||entry.price<0||entry.price>1000000||entry.description?.length>3000||entry.turnaround?.length>120)){
                        showToast('Shorten the package details or adjust the prices before saving.');return false;
                    }
                    if(section)section.commissionSet=c;else portfolio.commissions=c;
                    saveData(); renderAll(); showToast(t('saved'));
                }
            });

            function draw() {
                body.querySelector('#co-tiers').innerHTML = c.tiers.map((tr, i) => `
                    <div style="display:flex; gap:6px; flex-wrap:wrap; align-items:center;">
                        <input class="input" data-ct-n="${i}" value="${esc(tr.name)}" placeholder="Name" style="flex:1.2;">
                        <input class="input" type="number" data-ct-p="${i}" value="${tr.price}" placeholder="Price" style="width:85px;">
                        <input class="input" data-ct-t="${i}" value="${esc(tr.turnaround || '')}" placeholder="Turnaround" style="flex:0.8;">
                        <input class="input" data-ct-d="${i}" value="${esc(tr.description || '')}" placeholder="Description" style="flex:1.5;">
                        <button type="button" class="btn btn-ghost btn-xs" data-ct-del="${i}">✕</button>
                    </div>
                `).join('');
                body.querySelector('#co-addons').innerHTML = c.addons.map((ad, i) => `
                    <div style="display:flex; gap:6px; align-items:center;">
                        <input class="input" data-ca-n="${i}" value="${esc(ad.name)}" placeholder="Add-on name" style="flex:1;">
                        <input class="input" type="number" data-ca-p="${i}" value="${ad.price}" placeholder="Price" style="width:90px;">
                        <button type="button" class="btn btn-ghost btn-xs" data-ca-del="${i}">✕</button>
                    </div>
                `).join('');

                body.querySelectorAll('[data-ct-n]').forEach(e => e.oninput = () => c.tiers[e.dataset.ctN].name = e.value);
                body.querySelectorAll('[data-ct-p]').forEach(e => e.oninput = () => c.tiers[e.dataset.ctP].price = Number(e.value) || 0);
                body.querySelectorAll('[data-ct-t]').forEach(e => e.oninput = () => c.tiers[e.dataset.ctT].turnaround = e.value);
                body.querySelectorAll('[data-ct-d]').forEach(e => e.oninput = () => c.tiers[e.dataset.ctD].description = e.value);
                body.querySelectorAll('[data-ct-del]').forEach(e => e.onclick = () => { c.tiers.splice(Number(e.dataset.ctDel), 1); draw(); });

                body.querySelectorAll('[data-ca-n]').forEach(e => e.oninput = () => c.addons[e.dataset.caN].name = e.value);
                body.querySelectorAll('[data-ca-p]').forEach(e => e.oninput = () => c.addons[e.dataset.caP].price = Number(e.value) || 0);
                body.querySelectorAll('[data-ca-del]').forEach(e => e.onclick = () => { c.addons.splice(Number(e.dataset.caDel), 1); draw(); });
            }
            draw();
            body.querySelector('#co-add-t').onclick = () => { c.tiers.push({ id: uid(), name: '', price: 25, turnaround: '', description: '' }); draw(); };
            body.querySelector('#co-add-a').onclick = () => { c.addons.push({ id: uid(), name: '', price: 10 }); draw(); };
        }

        function openGoalModal(id=null) {
            const existing=appData.goals.find(x=>x.id===id);
            const body = openModal({
                title: existing?'Edit goal':'Add goal',
                bodyHTML: `
                    <div class="field"><label>Goal *</label><input class="input" id="gm-t" value="${esc(existing?.title||'')}"></div>
                    <div class="field"><label>Notes</label><textarea class="textarea" id="gm-n">${esc(existing?.note||'')}</textarea></div>
                `,
                onSave: () => {
                    const title = body.querySelector('#gm-t').value.trim();
                    if (!title) { showToast(t('requiredField')); return false; }
                    const note=body.querySelector('#gm-n').value.trim(); if(existing)Object.assign(existing,{title,note});else appData.goals.push({id:uid(),title,note,done:false});
                    saveData(); renderAll(); showToast(t('saved'));
                }
            });
        }

        function openUpcomingModal(id=null) {
            const existing=appData.upcoming.find(x=>x.id===id);
            const body = openModal({
                title: existing?'Edit upcoming':'Add upcoming',
                bodyHTML: `
                    <div class="field"><label>Title *</label><input class="input" id="um-t" value="${esc(existing?.title||'')}"></div>
                    <div class="field"><label>When / Timeline</label><input class="input" id="um-w" value="${esc(existing?.timeline||'')}" placeholder="e.g. June 2026"></div>
                    <div class="field"><label>Notes</label><textarea class="textarea" id="um-n">${esc(existing?.note||'')}</textarea></div>
                `,
                onSave: () => {
                    const title = body.querySelector('#um-t').value.trim();
                    if (!title) { showToast(t('requiredField')); return false; }
                    const fields={title,timeline:body.querySelector('#um-w').value.trim(),note:body.querySelector('#um-n').value.trim()};if(existing)Object.assign(existing,fields);else appData.upcoming.push({id:uid(),...fields});
                    saveData(); renderAll(); showToast(t('saved'));
                }
            });
        }

        function openTodoModal() {
            const members = getTeamMemberNames();
            const body = openModal({
                title: 'Add task',
                bodyHTML: `
                    <div class="field"><label>Task *</label><input class="input" id="td-txt" placeholder="What needs to be done?"></div>
                    <div class="field-row">
                        <div class="field"><label>Priority</label>
                            <select class="select" id="td-prio">
                                <option value="normal" selected>Normal</option>
                                <option value="high">High</option>
                                <option value="low">Low</option>
                            </select>
                        </div>
                        <div class="field"><label>Link to project (optional)</label>
                            <select class="select" id="td-proj">
                                <option value="">— None —</option>
                                ${appData.projects.map(p => `<option value="${p.id}">${esc(p.title)}</option>`).join('')}
                            </select>
                        </div>
                    </div>
                    ${members.length > 1 ? `
                        <div class="field"><label>Assigned to</label>
                            <select class="select" id="td-ass">
                                <option value="">— None —</option>
                                ${members.map(m => `<option value="${esc(m)}">${esc(m)}</option>`).join('')}
                            </select>
                        </div>
                    ` : ''}
                    <div class="field"><label>Notes (optional)</label><textarea class="textarea" id="td-note" placeholder="Extra details..."></textarea></div>
                `,
                onSave: () => {
                    const text = body.querySelector('#td-txt').value.trim();
                    if (!text) { showToast(t('requiredField')); return false; }
                    const assEl = body.querySelector('#td-ass');
                    appData.todos.unshift({
                        id: uid(),
                        text,
                        priority: body.querySelector('#td-prio').value,
                        projectId: body.querySelector('#td-proj').value,
                        assignee: assEl ? assEl.value : '',
                        note: body.querySelector('#td-note').value.trim(),
                        done: false
                    });
                    saveData(); renderAll(); showToast(t('saved'));
                }
            });
        }

        /* ================= HUB MODALS: NEW PORTFOLIO / EDIT PORTFOLIO / LINK MEMBERS ================= */
        function openEditPortfolioMetaModal(pfId) {
            const pf = hubData.portfolios.find(p => p.id === pfId);
            if (!pf) return;
            const body = openModal({
                title: 'Edit Portfolio & Status',
                bodyHTML: `
                    <div class="field-row">
                        <div class="field"><label>Title *</label><input class="input" id="epm-title" value="${esc(pf.banner.title || '')}"></div>
                        <div class="field"><label>Portfolio status</label>
                            <select class="select" id="epm-status">
                                ${Object.entries(PORTFOLIO_STATUSES).map(([k, meta]) => `<option value="${k}" ${(pf.status || 'active') === k ? 'selected' : ''}>${esc(meta.label)}</option>`).join('')}
                            </select>
                        </div>
                    </div>
                    <div class="field"><label>Subtitle</label><input class="input" id="epm-sub" value="${esc(pf.banner.subtitle || '')}"></div>
                    <label class="toggle-row"><span>Show view count publicly</span><input type="checkbox" id="epm-views" ${pf.settings.showViews!==false?'checked':''}></label>
                    <label class="toggle-row"><span>Show like count publicly</span><input type="checkbox" id="epm-likes" ${pf.settings.showLikes!==false?'checked':''}></label>
                    <div class="field"><label>Category</label><input class="input" id="epm-cat" value="${esc(pf.category || '')}" placeholder="e.g. Engineering, Art, Music..."></div>
                `,
                onSave: () => {
                    const title = body.querySelector('#epm-title').value.trim();
                    if (!title) { showToast(t('requiredField')); return false; }
                    pf.banner.title = title;
                    pf.banner.subtitle = body.querySelector('#epm-sub').value.trim();
                    pf.status = body.querySelector('#epm-status').value;
                    pf.settings.showViews=body.querySelector('#epm-views').checked;
                    pf.settings.showLikes=body.querySelector('#epm-likes').checked;
                    pf.category = body.querySelector('#epm-cat').value.trim() || pf.category;
                    saveData();
                    if (currentView === 'hub') renderHub();
                    else renderAll();
                    showToast(t('saved'));
                }
            });
        }


        function openLinkMembersModal() {
            const individuals = hubData.portfolios.filter(p => p.kind !== 'group' && p.id !== appData.id);
            const body = openModal({
                title: 'Portfolio folder',
                bodyHTML: !individuals.length
                    ? `<p style="color:var(--text-muted);">No individual portfolios are available to reference.</p>`
                    : `
                        <p style="font-size:13.5px; color:var(--text-muted);">Select work references for this folder. This does not add members or grant access.</p>
                        <div style="display:flex; flex-direction:column; gap:8px;">
                            ${individuals.map(p => {
                                const nm = (p.profiles[0] && p.profiles[0].name) || p.banner.title;
                                const checked = appData.memberPortfolioIds.includes(p.id);
                                return `
                                    <label class="toggle-row" style="padding:8px 10px; border:1px solid var(--border); border-radius:10px;">
                                        <span><strong>${esc(nm)}</strong> <span style="font-size:12px; color:var(--text-muted);">— ${esc(p.banner.title)}</span></span>
                                        <input type="checkbox" data-lm-id="${p.id}" ${checked ? 'checked' : ''}>
                                    </label>
                                `;
                            }).join('')}
                        </div>
                    `,
                onSave: () => {
                    appData.memberPortfolioIds = [...body.querySelectorAll('[data-lm-id]:checked')].map(el => el.dataset.lmId);
                    saveData();
                    renderAll();
                    showToast(t('saved'));
                }
            });
        }

        function updateResponsiveMode() {
            const isMobile = window.innerWidth <= 820;
            document.body.classList.toggle('mobile-mode', isMobile);
            if (!isMobile) document.body.classList.remove('mobile-sidebar-open');
        }

        async function openPublicPolicies(){if(currentView!=='hub')return;try{const d=await api('/api/platform-policy');if(currentView!=='hub')return;setOnlineMenu(false);openModal({title:'Platform policies',wide:true,bodyHTML:`<p>Version ${esc(d.version)}</p>${d.sections.map(([t,b])=>`<h3>${esc(t)}</h3><p>${esc(b)}</p>`).join('')}`});}catch(e){showToast(e.message);}}
        async function init() {
            document.addEventListener('click',toggleYouTubePlayer);
            if(!privatePreview)document.getElementById('sidebar-supporter')?.addEventListener('click',()=>{setOnlineMenu(false);openSupporterInfo();});
            document.querySelectorAll('[data-suggest-idea]').forEach(button=>{
                button.onclick=()=>openSupport(false,{subject:'Feature request',idea:true});
            });
            document.getElementById("public-support").addEventListener("click",event=>{event.preventDefault();setOnlineMenu(false);openSupport();});
            document.getElementById("platform-inbox").onclick=()=>{setOnlineMenu(false);platformInbox();};
            const startup=document.getElementById('startup-loading');
            const slowLoading=setTimeout(()=>{if(startup.isConnected)startup.querySelector('[data-slow-loading]')?.removeAttribute('hidden');},4000);
            const trafficLimited=e=>e?.status===429||['traffic','suspected_flood'].includes(e?.reason);
            const startupFailure=error=>{
                clearTimeout(slowLoading);
                startup.querySelector('progress')?.remove();
                startup.querySelector('strong').textContent=trafficLimited(error)?'The server is handling too much traffic.':'Could not load portfolios.';
                startup.querySelector('[data-slow-loading]')?.setAttribute('hidden','');
                startup.querySelector('[data-startup-retry]')?.removeAttribute('hidden');
            };
            try { await loadInitialData(); } catch(e) {
                if(e.message==='Collaborator session expired'){clearTimeout(slowLoading);location.replace('/sign-in');return;}
                startupFailure(e);
                if (window.NexoviaTraffic?.paused) window.addEventListener('nexovia:traffic-resumed',()=>location.reload(),{once:true});
                return;
            }
            const returnUrl=new URL(location.href);
            if((owner||managerRole)&&returnUrl.searchParams.has('review_moderation')){
                returnUrl.searchParams.delete('review_moderation');
                history.replaceState(null,'',returnUrl.pathname+returnUrl.search+returnUrl.hash);
                openModerationReviews();
            }
            if((owner||managerRole) && returnUrl.searchParams.has('management')){
                const target=returnUrl.searchParams.get('management');
                const panel=returnUrl.searchParams.get('panel');
                const account=returnUrl.searchParams.get('account');
                returnUrl.searchParams.delete('panel');
                returnUrl.searchParams.delete('management');
                history.replaceState(null,'',returnUrl.pathname+returnUrl.search+returnUrl.hash);
                if(panel==='account-detail'&&owner&&account){
                    await openManagementDashboard(target);
                    await ownerAccountDetail(account);
                }else openManagementDashboard(target,panel);
            }
            if(owner && returnUrl.searchParams.has('finance')){
                const target=returnUrl.searchParams.get('finance');
                returnUrl.searchParams.delete('finance');
                history.replaceState(null,'',returnUrl.pathname+returnUrl.search+returnUrl.hash);
                if(target==='checkout')openCheckoutSettings();
                if(target==='costs')openOwnerCosts();
            }
            const afterAgreement=returnUrl.searchParams.get('welcome')==='1';
            if(afterAgreement){
                returnUrl.searchParams.delete('welcome');
                history.replaceState(null,'',returnUrl.pathname+returnUrl.search+returnUrl.hash);
            }
            if(returnUrl.searchParams.get('youtube_analytics')==='return'){
                returnUrl.searchParams.delete('youtube_analytics');
                history.replaceState(null,'',returnUrl.pathname+returnUrl.search+returnUrl.hash);
                if(owner||collaborator)openPrivateYouTubeAnalytics(true);
            }
            document.getElementById('online-menu-toggle').onclick=()=>setOnlineMenu(true);
            document.getElementById('online-menu-close').onclick=()=>setOnlineMenu(false);
            document.getElementById('online-drawer-backdrop').onclick=()=>setOnlineMenu(false);
            document.addEventListener('keydown',e=>{if(e.key==='Escape'&&document.body.classList.contains('online-menu-open'))setOnlineMenu(false);});
            document.getElementById('online-drawer').addEventListener('click',e=>{if(e.target.closest('#online-publish,#online-requests,#online-storage,#online-backup,#online-logout'))setOnlineMenu(false);},true);
            
            document.getElementById('access-login').onclick=()=>location.href='/sign-in';
            document.getElementById('draft-recovery').onclick=()=>{const u=URL.createObjectURL(new Blob([JSON.stringify(hubData,null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=u;a.download='unsaved-draft.json';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000);};
            document.getElementById('access-manage').onclick=()=>{setOnlineMenu(false);manageAccessKeys();};
            document.getElementById("online-publish").onclick=()=>myPublication();
            document.getElementById("online-requests").onclick=openRequests;
            if(owner){refreshRequests().catch(()=>{});setInterval(()=>{if(!document.hidden)refreshRequests().catch(()=>{});},60000);}
            document.getElementById("online-storage").onclick=()=>{if(!owner&&managerRole)managerStorage();};
            document.getElementById("owner-verify").onclick=event=>{event.preventDefault();confirmOwnerVerification();};
            document.getElementById("online-backup").onclick=openDatabaseBackups;
            document.getElementById("online-logout").onclick=async()=>{if(!confirm("Log out of your account?"))return;try{await flushSave();await api(collaborator?"/access-logout":"/api/logout",{method:"POST"});location.reload();}catch(e){showToast(e.message);}};
            updateResponsiveMode();
            window.addEventListener('resize', updateResponsiveMode);

            // Hub controls
            document.getElementById('home-theme').onclick=document.getElementById('btn-hub-theme').onclick = () => {
                hubData.dark = !hubData.dark;
                window.NexoviaTheme.save(hubData.dark ? 'dark' : 'light');
                renderHub();
            };
            document.getElementById('btn-hub-new-creation').onclick = openNewCreation;
            document.querySelectorAll('[data-hub-shortcut]').forEach(button=>button.onclick=()=>{
                const scope=button.dataset.hubShortcut;
                hubFilter=hubFilter===scope?'global':scope;
                document.getElementById('hub-search').value='';
                renderHub();
                document.getElementById('hub-search-start').scrollIntoView({block:'start'});
            });

            window.PortfolioDiscovery.bindControls({
                renderHub,
                setFilter(value) { hubFilter = value; },
                setLayout(value) { hubLayout = value; }
            });

            // Sidebar & floating navigation controls
            document.getElementById('btn-back-hub').onclick = () => {
                closePortfolioAnimated();
            };
            document.getElementById('btn-float-hub').onclick = () => closePortfolioAnimated();

            document.getElementById('btn-collapse-sidebar').onclick = () => {
                if (document.body.classList.contains('mobile-mode')) {
                    document.body.classList.remove('mobile-sidebar-open');
                } else {
                    document.body.classList.add('sidebar-collapsed');
                }
            };
            document.getElementById('btn-open-sidebar').onclick = () => {
                if (document.body.classList.contains('mobile-mode')) {
                    document.body.classList.toggle('mobile-sidebar-open');
                } else {
                    document.body.classList.remove('sidebar-collapsed');
                }
            };
            document.getElementById('sidebar-backdrop').onclick = () => {
                document.body.classList.remove('mobile-sidebar-open');
            };

            // Edit / Visitor preview mode controls
            document.getElementById('btn-mode-edit').onclick = () => {
                if (isLockedExport) return;
                isVisitorMode = false;
                renderAll();
            };
            document.getElementById('btn-mode-visitor').onclick = () => {
                if (currentView!=='editor' || isLockedExport) return;
                isVisitorMode = true;
                renderAll();
            };
            document.getElementById('btn-float-edit').onclick = () => {
                if (isLockedExport) return;
                isVisitorMode = false;
                renderAll();
            };


            // Section renaming

            document.getElementById('sections-root').addEventListener('click', e => {
                const btn = e.target.closest('[data-rename-sec]');
                if (btn) {
                    e.stopPropagation();
                    openRenameSingleSectionModal(btn.dataset.renameSec);
                }
            });

            // Modules toggles
            document.getElementById('chk-mod-certs').onchange = e => { appData.modules.certs = e.target.checked; saveData(); renderAll(); };
            document.getElementById('chk-mod-art').onchange = e => { appData.modules.art = e.target.checked; saveData(); renderAll(); };
            document.getElementById('chk-mod-music').onchange = e => { appData.modules.music = e.target.checked; saveData(); renderAll(); };
            document.getElementById('chk-mod-comm').onchange = e => { appData.modules.commissions = e.target.checked; saveData(); renderAll(); };
            document.getElementById('chk-mod-todo').onchange = e => { appData.modules.todos = e.target.checked; saveData(); renderAll(); };
            document.getElementById('chk-todo-private').onchange = e => { appData.todoSettings.private = e.target.checked; saveData(); renderAll(); };

            for(const k of ['finance','resources']) {
                document.getElementById('chk-mod-'+k).onchange=e=>{appData.modules[k]=e.target.checked;saveData();renderAll();};
                document.getElementById('chk-'+k+'-private').onchange=e=>{appData[k+'Private']=e.target.checked;saveData();renderAll();};
            }
            // Theme mode & color controls
            document.querySelectorAll('#theme-mode-switch [data-theme-mode]').forEach(btn => {
                btn.onclick = () => {
                    const mode = btn.dataset.themeMode;
                    appData.settings.themeMode = mode;
                    appData.settings.dark = (mode === 'dark');
                    saveData();
                    applyTheme();
                };
            });
            document.getElementById('portfolio-background-file').onchange=async e=>{
                const file=e.target.files[0],portfolio=appData;
                e.target.value='';
                if(!canEditPortfolio()||!file)return;
                if(!['image/jpeg','image/png','image/webp','image/gif'].includes(file.type)){
                    showToast('Choose a JPEG, PNG, WebP or GIF image.');return;
                }
                const form=new FormData();
                form.append('file',file);
                if(portfolio.kind==='group')form.append('team',portfolio.id);
                try{
                    if(!await requestPolicyAcceptance())return;
                    const uploaded=await api('/api/media',{method:'POST',body:form});
                    if(appData!==portfolio||!canEditPortfolio())return;
                    portfolio.settings.backgroundImage=uploaded.url;
                    saveData();applyTheme();
                }catch(error){showToast(error.message);}
            };
            document.getElementById('portfolio-font').onchange=e=>{
                if(!canEditPortfolio())return;
                appData.settings.fontPreset=e.target.value;
                applyTheme();
                saveData();
            };
            document.getElementById('portfolio-background-clear').onclick=()=>{
                if(!canEditPortfolio())return;
                delete appData.settings.backgroundImage;
                saveData();applyTheme();
            };
            document.getElementById('chk-compact').onchange = e => {
                if(!canEditPortfolio()){e.target.checked=!!appData.settings.compact;return;}
                appData.settings.compact = e.target.checked;
                saveData();
                applyTheme();
            };
            document.getElementById('inp-color-1').oninput = e => {
                appData.settings.color1 = e.target.value;
                appData.settings.themeMode = 'blend';
                saveData();
                applyTheme();
            };
            document.getElementById('inp-color-2').oninput = e => {
                appData.settings.color2 = e.target.value;
                appData.settings.themeMode = 'blend';
                saveData();
                applyTheme();
            };

            // Modal, lightbox & keyboard shortcuts
            document.getElementById('modal-close-btn').onclick = ()=>{if(!confirmEditorClose())return;if(creationBusy)return;quickReturn=null;managementStack=[];if(inlinePanel){inlineStack=[];closeInlinePanel();}closeModal();};
            document.getElementById('modal-overlay').onclick = e => {
                // Explicit close only; backdrop clicks never dismiss editors.
            };
            document.getElementById('lightbox').onclick = () => {
                document.getElementById('lightbox').classList.add('hidden');
            };
            document.addEventListener('keydown', e => {
                if (e.key === 'Escape') {
                    const lb = document.getElementById('lightbox');
                    if (lb && !lb.classList.contains('hidden')) lb.classList.add('hidden');
                    // Escape does not dismiss an editor.
                }
            });

            // Smooth auto-collapse banner + scroll spy
            const mainPane = document.getElementById('main-pane');
            mainPane.addEventListener('scroll', () => {
                updateScrollSpy();
            }, { passive: true });

            setView(currentView,false);
            if(afterAgreement&&currentView==='hub'&&!returnUrl.searchParams.has('portfolio')){
                document.getElementById('hub-view').classList.add('welcome-search-position');
                requestAnimationFrame(()=>{
                    const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
                    document.getElementById('hub-search-start').scrollIntoView({block:'start',behavior:reduced?'instant':'smooth'});
                });
            }
            const listingId=Number(returnUrl.searchParams.get('add_listing'));
            const listingPortfolio=listingId>0&&Number.isSafeInteger(listingId)&&hubData.portfolios.find(
                p=>p.id===returnUrl.searchParams.get('portfolio')&&hasCatalogue(p));
            const shared=listingPortfolio&&(owner||portfolioRoles[listingPortfolio.id]==='Admin')
                ? (async()=>{
                    hubFilter='workspace';openPortfolioById(listingPortfolio.id);
                    await manageSections(listingId);
                })()
                : openSharedProject();
            let discoveryError;
            await refreshDiscovery().catch(e=>{discoveryError=e;});
            if(currentView==='hub')renderHub();
            else if(!discoveryError)renderPublishingControls();
            await shared;
            await waitForFirstPortfolio();
            clearTimeout(slowLoading);
            if(discoveryError&&currentView==='hub'&&!discoveryData.length)startupFailure(discoveryError);
            else startup.remove();
            const supportTopic=returnUrl.searchParams.get('support');
            if(['general','refund','download','sponsor','content','sales','feedback','company','student'].includes(supportTopic)){
                returnUrl.searchParams.delete('support');history.replaceState(null,'',returnUrl.pathname+returnUrl.search+returnUrl.hash);
                openSupport(false,supportTopic==='general'?null:supportTopic==='student'?{subject:'Student Pro eligibility',body:'I would like to verify student eligibility for my account. Please send verification instructions. '}:supportTopic==='company'?{subject:'Company verification',body:'Company legal name, registration jurisdiction and number, official website, and your role: '}:supportTopic==='feedback'?{subject:'Website review'}:supportTopic==='sales'?{subject:'Sales catalogue support',body:'Catalogue link or listing name, and what happened. Leave out personal addresses and payment details: '}:supportTopic==='content'?{subject:'Content rules or moderation',body:'Where the issue appears and what you want reviewed: '}:supportTopic==='sponsor'?{subject:'Sponsorship inquiry',body:'Company name, contact email, and how you would like to support Nexovia Hub: '}:supportTopic==='refund'?{subject:'Donation refund request',body:'Stripe receipt reference and payment date (no card or bank details): '}: {subject:'Report a harmful download',body:'GitHub repository URL and what happened: '});
            }
            if(/^#mentor=[A-Za-z0-9_-]{32}$/.test(returnUrl.hash)){
                history.replaceState(null,'',returnUrl.pathname+returnUrl.search);
                if(collaborator)await openTeamInvitations('',returnUrl.hash.slice(8));
                else showToast('Sign in to the invited account, then open Team invitations in Chats.');
            }
            if(returnUrl.searchParams.has('build')&&(owner||collaborator)){
                const starter=Object.fromEntries(returnUrl.searchParams);
                for(const key of ['build','example','tutorial'])returnUrl.searchParams.delete(key);
                history.replaceState(null,'',returnUrl.pathname+returnUrl.search+returnUrl.hash);
                openNewCreation(starter);
            }
            if(returnUrl.searchParams.get('manage')==='keys' && (owner||managerRole))manageAccessKeys();
            else if(returnUrl.searchParams.get('manage')==='accounts' && (owner||managerRole))ownerAccountSearch();
            else if(owner||managerRole){
                const queue=returnUrl.searchParams.get('queue');
                if(queue==='creator'&&owner)openSupport(true,null,false,'creator');
                if(queue==='support'&&owner)openSupport(true);
                if(queue==='incidents'&&owner)openAuthIncidents();
                if(queue==='accounts')openAccountReports();
                if(queue==='messages')openMessageReports();
                if(queue==='moderation')platformInbox();
            }
            openFriendInvite();
            scheduleSync(1);
        }

const repoLookups=new Map();
const discoverObserver=typeof IntersectionObserver==='function'&&!matchMedia('(prefers-reduced-motion: reduce)').matches
    ?new IntersectionObserver(entries=>entries.forEach(entry=>entry.target.classList.toggle('discover-visible',entry.isIntersecting)),{threshold:.12}):null;
function hydrateDiscovery(node){
    if(node.nodeType!==1)return;
    const select=selector=>node.matches(selector)?[node]:node.querySelectorAll(selector);
    if(discoverObserver)for(const section of select('.discovery-row')){
        section.classList.add('discover-reveal');
        discoverObserver.observe(section);
    }
    for(const element of select('[data-public-repository]')){
        const slug=element.dataset.publicRepository;
        let lookup=repoLookups.get(slug);
        if(!lookup||Date.now()-lookup.at>=60000){
            if(repoLookups.size>=100)repoLookups.delete(repoLookups.keys().next().value);
            lookup={at:Date.now(),result:api('/api/github-repository?repo='+encodeURIComponent(slug))};
            repoLookups.set(slug,lookup);
        }
        lookup.result.then(repo=>{
            if(!element.isConnected)return;
            element.innerHTML=`<strong>${esc(repo.slug)}</strong>${repo.description?' · '+esc(repo.description):''} <a class="btn btn-surface btn-sm" href="/github-repository?repo=${encodeURIComponent(repo.slug)}">Review &amp; download ZIP</a>`;
        }).catch(()=>{if(element.isConnected)element.textContent='This public repository is unavailable.';});
    }
}
new MutationObserver(records=>records.forEach(record=>{
    if(discoverObserver)for(const node of record.removedNodes)if(node.nodeType===1){
        if(node.matches('.discovery-row'))discoverObserver.unobserve(node);
        node.querySelectorAll('.discovery-row').forEach(section=>discoverObserver.unobserve(section));
    }
    record.addedNodes.forEach(hydrateDiscovery);
})).observe(document.body,{childList:true,subtree:true});

document.addEventListener('click',e=>{if(e.target.closest?.('#all-accounts-search'))ownerAccountSearch();});
async function ownerAccountSearch(){try{const b=openModal({title:'Account & staff management',wide:true,bodyHTML:'<div class="row"><input class="input" id="oa-search" placeholder="Search username, display name or User ID" aria-label="Search all accounts"><button class="btn btn-surface" id="oa-go">Search</button></div><p>Search by account name or ID, including inactive accounts.</p><div id="oa-results" role="status"></div>'});const input=b.querySelector('#oa-search'),el=b.querySelector('#oa-results');let seq=0,timer;async function load(){const n=++seq;el.textContent='Loading accounts…';try{const d=await api('/api/owner-accounts?q='+encodeURIComponent(input.value.trim()));if(n!==seq||!el.isConnected)return;el.innerHTML=d.items.map(x=>`<div class="card"><strong>${esc(x.name)}</strong><p>${esc(x.username)} · ${esc(x.id)} · ${x.staff==='mod'?'Server Mod':x.staff==='manager'?'Website Manager':'Account'}</p><button class="btn btn-surface" data-oa="${esc(x.id)}">Manage</button></div>`).join('')||'No matching accounts';el.querySelectorAll('[data-oa]').forEach(x=>x.onclick=()=>ownerAccountDetail(x.dataset.oa));}catch(e){if(n===seq&&el.isConnected)el.textContent='Account search failed: '+e.message;}}input.oninput=()=>{clearTimeout(timer);++seq;timer=setTimeout(load,120);};input.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();clearTimeout(timer);load();}};b.querySelector('#oa-go').onclick=()=>{clearTimeout(timer);load();};await load();}catch(e){showToast(e.message);}}
async function ownerAccountDetail(id){try{const d=await api('/api/owner-accounts?id='+encodeURIComponent(id));const field=(k,label,max,min=0)=>`<label>${label}<input class="input" type="number" min="${min}" max="${max}" id="oa-${k}" value="${d[k]??''}" placeholder="Use default"></label>`;const b=openModal({title:'Manage account',wide:true,bodyHTML:`<p>${esc(d.id)} · ${esc(d.username)} · ${esc(d.status)}</p>${owner?'<p><a href="/two-factor?return=managed-account&amp;account='+encodeURIComponent(d.id)+'">Verify 2FA and return here</a></p>':''}<label>Display name<input class="input" id="oa-name" maxlength="32" value="${esc(d.name)}"></label><label>Account type<select class="input" id="oa-preset">${[['creator','Creator'],...(owner||d.preset==='special_creator'?[['special_creator','Verified Creator']]:[]),...(d.preset==='first_member'?[['first_member','FIRST member']]:[]),['collaborator','Collaborator'],['readonly','Read-only']].map(([value,label])=>`<option value="${value}" ${value===d.preset?'selected':''}>${label}</option>`).join('')}</select></label><label>Staff role<select class="input" id="oa-staff">${[['','None'],['manager','Website Manager'],['mod','Server Mod']].map(([v,n])=>`<option value="${v}" ${v===d.staff?'selected':''}>${n}</option>`).join('')}</select></label>${['inbox','remove'].map(x=>`<label><input type="checkbox" id="oa-${x}" ${d.permissions.includes(x)?'checked':''}> ${x==='inbox'?'Moderation access and case resolution':'Portfolio removal'}</label>`).join('')}<p><a class="btn btn-surface" href="/management/professions/account/${encodeURIComponent(d.id)}">Manage professions</a></p><h3>Age status</h3><label>Age classification<select class="input" id="oa-age-status"><option value="unverified">Unverified</option><option value="minor">Under 18</option><option value="adult-label">Adult label · contact protections only</option><option value="adult">Verified adult · 18+ feature access</option></select></label><label id="oa-age-confirm-row" hidden><input type="checkbox" id="oa-age-confirm"> I verified this person’s age outside Nexovia Hub.</label><div class="row"><button type="button" class="btn btn-surface" id="oa-age-save">Save age status</button><button type="button" class="btn btn-surface" id="oa-preview">Preview moderation view</button></div><p id="oa-age-note" role="status"></p><details><summary>Advanced account limits</summary><p>Active plan · ${esc(d.effective_upload.plan==='creator'?'Pro Creator':d.effective_upload.plan)}. Clear the upload override to use this plan’s limit.</p>${d.effective_upload.label?'<span class="badge">'+esc(d.effective_upload.label)+'</span>':''}<p>Used: ${(d.used/1e6).toFixed(2)} MB. Blank means default. Changes end existing sessions.</p>${field('storage','Base personal storage MB',d.storage_max)}<small>Current personal allowance: ${d.storage_effective/1e6} MB</small>${field('upload','Upload override (MB per file)',d.upload_max)}${field('created','Teams created',100)}${field('memberships','Team memberships',100)}${field('stream_refresh_min','Verified Creator minimum refresh (seconds)',300,30)}</details><h3>Owned portfolios and teams</h3>${d.portfolios.map(p=>`<div class="card">${esc(p.title)} · ${esc(p.id)}${p.team?`<button class="btn btn-surface" data-oa-team="${esc(p.id)}">Storage: ${p.limit} MB</button>`:''}</div>`).join('')}<h3>Memberships</h3>${d.teams.map(t=>`<p>${esc(t.title)} · ${esc(t.role)}</p>`).join('')}`,onSave:async()=>{const val=k=>b.querySelector('#oa-'+k).value;const num=k=>val(k)===''?null:Number(val(k));await api('/api/owner-accounts',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'save',id,name:val('name'),preset:val('preset'),staff:val('staff'),permissions:['inbox','remove'].filter(k=>b.querySelector('#oa-'+k).checked),storage:num('storage'),upload:num('upload'),created:num('created'),memberships:num('memberships'),stream_refresh_min:num('stream_refresh_min')})});showToast('Account updated');}});wireOwnerAgeControls(b,d);b.querySelectorAll('[data-oa-team]').forEach(x=>x.onclick=async()=>{const v=prompt('Base team storage MB before paid add-ons (blank = default)');if(v===null)return;try{await api('/api/owner-accounts',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'team',id,pid:x.dataset.oaTeam,mb:v.trim()===''?null:Number(v)})});showToast('Team storage updated');}catch(e){showToast(e.message);}});}catch(e){showToast(e.message);}}
function wireOwnerAgeControls(body,account){
    const select=body.querySelector('#oa-age-status'), confirmAge=body.querySelector('#oa-age-confirm');
    const save=body.querySelector('#oa-age-save'), note=body.querySelector('#oa-age-note');
    let original=account.age_status;
    select.value=original;
    function draw(){
        const changed=select.value!==original;
        body.querySelector('#oa-age-confirm-row').hidden=!changed||!['adult','adult-label'].includes(select.value);
        save.disabled=!changed||(!confirmAge.closest('label').hidden&&!confirmAge.checked);
    }
    select.onchange=()=>{confirmAge.checked=false;note.textContent='';draw();};
    confirmAge.onchange=draw;
    save.onclick=async()=>{
        save.disabled=true;
        const status=select.value;
        try{
            const updated=await api('/api/owner-accounts',{method:'POST',headers:{'Content-Type':'application/json'},
                body:JSON.stringify({action:'age',id:account.id,status,confirmed:confirmAge.checked})});
            original=updated.age_status;select.value=original;
            note.textContent='Age status saved.';
        }catch(error){note.textContent=error.message;}finally{draw();}
    };
    body.querySelector('#oa-preview').onclick=()=>openAccountReports(account.id);
    draw();
}
function renderPeopleHub(el,search){
    el.classList.add('people-grid');delete el.dataset.rendered;
    document.getElementById('btn-hub-slide-left').classList.add('hidden');document.getElementById('btn-hub-slide-right').classList.add('hidden');
    const q=search.value,trust=document.getElementById('home-verified-directory').value,seq=++peopleSequence;clearTimeout(peopleTimer);
    if(peopleCache?.q===q && peopleCache.viewer===csrf && peopleCache.trust===trust && Date.now()-peopleCache.at<15000){
        draw(peopleCache.items,peopleCache.more);
        return;
    }
    el.innerHTML='<p role="status">Loading people…</p>';
    function draw(items,more){
        const visible=(owner||collaborator||!privatePreview)&&document.getElementById('hub-people-friends').checked?items.filter(p=>p.friend===true):items;
        el.innerHTML=visible.map(p=>`<article class="card person-card" style="${profileThemeStyle(p)}">${personalBanner(p)}${miniAvatar(p.name,p)}<strong>${esc(p.name)}</strong>${p.friend===true?'<span class="profile-friend-status">Friend</span>':''}<span>${esc(p.headline)}</span>${p.professions?.length?`<div class="person-professions" role="list" aria-label="Public professions">${p.professions.map(profession=>`<span role="listitem">${esc(profession)}</span>`).join('')}</div>`:''}<small>${p.count} published ${p.count===1?'portfolio':'portfolios'}</small><div class="person-work">${(p.work||[]).map(work=>`<button type="button" class="btn btn-surface" data-person-work="${esc(work.id)}">${esc(work.title)}</button>`).join('')}</div><button type="button" class="btn btn-surface person-open" data-public-person="${esc(p.token)}">View profile${p.count>3?' & all work':''}</button></article>`).join('')|| (trust?'<p>No public profiles match this verification filter.</p>':'<p>No matching public profiles.</p>');
        document.getElementById('hub-search-count').textContent=visible.length+' people'+(more?' (more available)':'');
        el.querySelectorAll('[data-public-person]').forEach(b=>b.onclick=()=>openPublicPerson(b.dataset.publicPerson));
        el.querySelectorAll('[data-person-work]').forEach(b=>b.onclick=()=>openPortfolioReference(b.dataset.personWork));
        if(more){const b=document.createElement('button');b.className='btn btn-surface';b.textContent='Load more';b.onclick=()=>load(items);el.append(b);}
    }
    async function load(previous=[]){try{const d=await api('/api/people-search?q='+encodeURIComponent(q)+'&trust='+encodeURIComponent(trust)+'&offset='+previous.length);if(seq!==peopleSequence||hubFilter!=='people'||search.value!==q)return;const items=[...previous,...d.items];peopleCache={q,trust,viewer:csrf,items,more:d.more,at:Date.now()};draw(items,d.more);}catch(e){if(seq===peopleSequence&&hubFilter==='people'){el.textContent='Unable to load people: '+e.message;}}}
    
    peopleTimer=setTimeout(()=>load(),180);
}
document.getElementById('manual-refresh').addEventListener('click',()=>{peopleCache=null;if(hubFilter==='people')renderHub();},true);
function addProfileActions(b,d,report){
    if(d.report_protected){
        const note=document.createElement('p');
        const badge=document.createElement('span');
        badge.className='badge';
        badge.textContent='Profile protected by Nexovia Hub';
        badge.title='Temporary protection from unfair reports. Reports can still be submitted.';
        note.append(badge);
        if(d.report_protection_expires){
            const expiry=document.createElement('small');
            const date=new Date(d.report_protection_expires*1000);
            expiry.textContent=' · Expires '+date.toLocaleString();
            note.append(expiry);
        }
        b.querySelector('.personal-profile-header').append(note);
    }
    if(d.scout_token){
        const copy=document.createElement('button');
        copy.type='button';copy.className='btn btn-surface';copy.textContent='Copy scouting link';
        copy.onclick=()=>copyToClipboard('https://nexovia.example/scout/'+encodeURIComponent(d.scout_token));
        b.prepend(copy);
    }
const header=b.querySelector('.mini-account');if(d.friend&&header){const label=document.createElement('span');label.className='profile-friend-status';label.textContent='Friend';label.setAttribute('aria-label','Friend status: Friend');header.append(label);}if(d.can_report){const actions=document.createElement('div');actions.className='profile-report-actions';const btn=document.createElement('button');btn.className='btn btn-surface';btn.textContent='Report profile';btn.onclick=()=>report('profile');actions.append(btn);
    if(d.professions?.length){const profession=document.createElement('button');profession.type='button';profession.className='btn btn-surface';profession.textContent='Report a profession or service';profession.onclick=()=>report('profession');actions.append(profession);}
    b.append(actions);}}
async function openPublicPerson(token){
    try{
        const profile=await api('/api/public-person?token='+encodeURIComponent(token));
        renderPersonalProfile(profile,{account:profile.contact_account||'',publicToken:token});
    }catch(error){showToast(error.message);}
}

// Decorative, local SVG navigation icons; no external assets or click handlers.
(()=>{
const paths={user:'<circle cx="12" cy="8" r="3"/><path d="M5 21v-2a7 7 0 0 1 14 0v2"/>',chat:'<path d="M21 11a8 8 0 0 1-8 8H8l-5 3 1-6a8 8 0 1 1 17-5Z"/>',inbox:'<path d="M3 13 6 4h12l3 9v7H3zM3 13h5l2 3h4l2-3h5"/>',case:'<rect x="3" y="7" width="18" height="14" rx="2"/><path d="M8 7V4h8v3M3 13h18"/>',shield:'<path d="M12 22S4 18 4 11V5l8-3 8 3v6c0 7-8 11-8 11Z"/><path d="m9 12 2 2 4-4"/>',users:'<circle cx="9" cy="7" r="3"/><path d="M2 21v-3a7 7 0 0 1 14 0v3M16 4a3 3 0 0 1 0 6M18 14a5 5 0 0 1 4 5v2"/>',bell:'<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4"/>',key:'<circle cx="8" cy="8" r="5"/><path d="m12 12 9 9m-4-4 3-3"/>',storage:'<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14c0 4 18 4 18 0V5M3 12c0 4 18 4 18 0"/>',settings:'<circle cx="12" cy="12" r="3"/><path d="M12 2v4m0 12v4M2 12h4m12 0h4M5 5l3 3m8 8 3 3M5 19l3-3m8-8 3-3"/>',file:'<path d="M5 2h9l5 5v15H5zM14 2v6h5M8 12h8m-8 4h8"/>',globe:'<circle cx="12" cy="12" r="9"/><ellipse cx="12" cy="12" rx="4" ry="9"/><path d="M3 12h18"/>',logout:'<path d="M10 3H4v18h6m4-14 5 5-5 5m-6-5h11"/>',download:'<path d="M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5"/>',clock:'<circle cx="12" cy="12" r="9"/><path d="M12 6v6l4 2"/>',grid:'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>'};
const ids={'public-support':'chat','inbox-support':'chat','personal-workspace':'user','portable-portfolios':'file','team-notifications':'inbox','drawer-friend-add':'users','account-quotas':'storage','account-security':'shield','online-publish':'globe','management-dashboard':'grid','online-requests':'case','online-sync':'maintenance','draft-recovery':'download','platform-inbox':'shield','moderation-portfolios':'file','access-manage':'key','planned-deletions':'clock','online-storage':'storage','team-limits':'users','creator-insights':'storage','security-policy':'server','online-backup':'download','online-logout':'logout','online-login':'key','access-login':'key','inbox-incidents':'shield','inbox-chats':'chat','inbox-commissions':'case','inbox-friends':'users','inbox-lifecycle':'bell','inbox-invites':'users','inbox-announcements':'bell','hub-chats':'chat','sidebar-chats':'chat','team-chat-shortcut':'chat'};
const labels={'Bug reports':'bug','Report a bug':'bug','Server maintenance':'server','Server diagnostics':'server','Review / remove portfolios':'shield','Account & staff management':'users','Storage increase requests':'storage','Commission request inbox':'case','Audit log':'file','Moderation cases & reports':'shield','Commission requests':'case','Team invitations':'users','Friend requests':'users','Authentication activity':'shield','Chats':'chat','Account & security':'shield','Storage overview':'storage','My publication manager':'globe','Platform terms & privacy notice':'file'};
function decorate(el){if(el.querySelector('svg')||el.tagName!=='BUTTON')return;const kind=ids[el.dataset.dashboardAction]||ids[el.id]||labels[el.textContent.trim().replace(/\s+\d+\+?$/,'')];if(!kind)return;const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');for(const [k,v] of Object.entries({viewBox:'0 0 24 24',fill:'none',stroke:'currentColor','stroke-width':'1.7','stroke-linecap':'round','stroke-linejoin':'round','aria-hidden':'true',focusable:'false',class:'nav-outline-icon'}))svg.setAttribute(k,v);if(['bug','video','chat','users','server','server-pulse','banknote','card-pay','maintenance','gear','stats'].includes(kind)){el.insertAdjacentHTML('afterbegin',workspaceIcon(kind));return;}svg.innerHTML=paths[kind];el.prepend(svg);}
function addUiIcon(el){if(!el.firstElementChild)el.innerHTML=workspaceIcon(el.dataset.uiIcon);}
function scan(root){if(root.nodeType!==1)return;if(root.matches('[data-ui-icon]'))addUiIcon(root);root.querySelectorAll('[data-ui-icon]').forEach(addUiIcon);if(root.matches('button'))decorate(root);root.querySelectorAll('button').forEach(decorate);}
scan(document.body);new MutationObserver(records=>{for(const r of records){if(r.target.nodeType===1&&r.target.matches('button'))decorate(r.target);for(const n of r.addedNodes)scan(n);}}).observe(document.body,{childList:true,subtree:true});
})();

        const maintenanceBanner=document.createElement('div');
        maintenanceBanner.className='maintenance-notice hidden';
        maintenanceBanner.setAttribute('role','status');
        document.body.appendChild(maintenanceBanner);
        let maintenanceState=null;
        let maintenanceClock=0;
        function maintenanceMessage(){
            if(!maintenanceState||maintenanceState.phase==='normal')return '';
            if(maintenanceState.phase==='locked')return maintenanceState.reason==='decoy_recovery'?'A decoy recovery code triggered the security lock. Review authentication activity before reopening.':'Server maintenance in progress. Changes cannot be saved.';
            const seconds=Math.max(0,Math.ceil(maintenanceState.deadline-Date.now()/1000-maintenanceClock));
            return 'Scheduled server maintenance · '+Math.floor(seconds/3600)+'h '+Math.floor(seconds%3600/60)+'m remaining. Save your work.';
        }
        function drawMaintenanceNotice(){
            const message=maintenanceMessage();
            maintenanceBanner.classList.toggle('hidden',!message);
            if(message!==maintenanceBanner.textContent)maintenanceBanner.textContent=message;
        }
        async function refreshMaintenance(){
            const current=await api('/api/server-maintenance').catch(error=>{
                if(['manual_maintenance','mandatory_update'].includes(error.reason))return {phase:'locked',reason:error.reason,now:Date.now()/1000};
                throw error;
            });
            if(maintenanceState?.phase==='locked'&&current.phase==='normal'){location.reload();return current;}
            maintenanceState=current;
            maintenanceClock=current.now-Date.now()/1000;
            drawMaintenanceNotice();
            return current;
        }
        function openServerMaintenance(){if(owner)location.assign('/server-management');}
        refreshMaintenance().catch(()=>{});
        setInterval(()=>{if(!document.hidden)refreshMaintenance().catch(()=>{});},15000);
        setInterval(drawMaintenanceNotice,1000);

        window.addEventListener('DOMContentLoaded', init);
    })();
    
        // A single accessible picker for existing and dynamically created editor color inputs.
        (()=>{
          let active=null,overlay=null,previousFocus=null;
          const palette=['#111827','#475569','#94A3B8','#E2E8F0','#FFFFFF','#C85A32','#DC2626','#F97316','#EAB308','#16A34A','#0D9488','#3A6B7C','#2563EB','#7C3AED','#DB2777','#92400E','#78716C','#64748B'];
          function close(){if(!overlay)return;overlay.remove();overlay=null;active=null;if(previousFocus?.isConnected)previousFocus.focus();}
          function open(input){close();active=input;previousFocus=input;overlay=document.createElement('div');overlay.id='shared-color-picker';overlay.innerHTML=`<section class="picker-card" role="dialog" aria-modal="true" aria-label="Choose color"><div class="picker-head"><strong>Choose color</strong><button type="button" class="btn btn-ghost" data-close aria-label="Close color picker">✕</button></div><div class="picker-preview"><span id="picker-sample"></span><input id="picker-hex" class="input" aria-label="HEX color" maxlength="7" autocomplete="off" spellcheck="false"></div><small>Preset colors</small><div class="picker-grid"></div><div class="picker-sliders">${['Red','Green','Blue'].map((n,i)=>`<label>${n}<input type="range" min="0" max="255" step="1" data-channel="${i}" aria-label="${n}"></label>`).join('')}</div><small id="picker-error" role="status"></small><div class="picker-actions"><button type="button" class="btn btn-surface" data-close>Cancel</button><button type="button" class="btn btn-primary" id="picker-apply">Apply color</button></div></section>`;document.body.append(overlay);
            const hex=overlay.querySelector('#picker-hex'),sample=overlay.querySelector('#picker-sample'),ranges=[...overlay.querySelectorAll('[data-channel]')],apply=overlay.querySelector('#picker-apply'),error=overlay.querySelector('#picker-error'),grid=overlay.querySelector('.picker-grid');let value=input.value.toUpperCase();
            function update(v,write=true){if(!/^#[0-9a-f]{6}$/i.test(v)){apply.disabled=true;error.textContent='Enter a six-digit HEX color, e.g. #3A6B7C';return;}value=v.toUpperCase();if(write)hex.value=value;sample.style.backgroundColor=value;const contrast=window.PortfolioUI.colorContrast(value);sample.style.color=contrast.ink;sample.style.setProperty('--colored-outline',contrast.halo);sample.textContent=contrast.ratio.toFixed(2)+':1';ranges.forEach((r,i)=>r.value=parseInt(value.slice(1+i*2,3+i*2),16));grid.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.color===value)));apply.disabled=false;error.textContent='';}
            palette.forEach(c=>{const b=document.createElement('button');b.type='button';b.dataset.color=c;b.style.backgroundColor=c;b.setAttribute('aria-label',c);b.onclick=()=>update(c);grid.append(b);});hex.oninput=()=>update(hex.value.startsWith('#')?hex.value:'#'+hex.value,false);ranges.forEach(r=>r.oninput=()=>update('#'+ranges.map(x=>Number(x.value).toString(16).padStart(2,'0')).join('')));overlay.querySelectorAll('[data-close]').forEach(b=>b.onclick=close);apply.onclick=()=>{const target=active;if(!target?.isConnected){close();return;}target.value=value;close();target.dispatchEvent(new Event('input',{bubbles:true}));target.dispatchEvent(new Event('change',{bubbles:true}));};overlay.addEventListener('keydown',e=>{if(e.key==='Escape'){e.preventDefault();e.stopPropagation();close();}if(e.key==='Tab'){const nodes=[...overlay.querySelectorAll('button:not(:disabled),input')];if(e.shiftKey&&document.activeElement===nodes[0]){e.preventDefault();nodes.at(-1).focus();}else if(!e.shiftKey&&document.activeElement===nodes.at(-1)){e.preventDefault();nodes[0].focus();}}});update(value);overlay.querySelector('[data-close]').focus();
          }
          document.addEventListener('click',e=>{const input=e.target.closest?.('input[type=color]');if(!input||input.disabled)return;e.preventDefault();e.stopPropagation();open(input);},true);
        })();



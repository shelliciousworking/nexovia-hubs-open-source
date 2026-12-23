(() => {
    'use strict';

    function create({api, esc, safeUrl, renderSocialIcon, openModal, showToast, onProfileImported}) {
        function youtubeVideoId(value) {
            let url;
            try { url=new URL(safeUrl(value)); }
            catch { return ''; }
            if(url.protocol!=='https:'||url.port||url.username||url.password)return '';
            let id='';
            if(url.hostname==='youtu.be'){
                id=/^\/([^/]+)\/?$/.exec(url.pathname)?.[1]||'';
            }else if(['youtube.com','www.youtube.com','m.youtube.com'].includes(url.hostname)){
                if(url.pathname==='/watch')id=url.searchParams.get('v')||'';
                else id=/^\/(?:live|shorts|embed)\/([^/]+)\/?$/.exec(url.pathname)?.[1]||'';
            }
            return /^[A-Za-z0-9_-]{11}$/.test(id)?id:'';
        }

        function renderExternalLinks(links) {
            const chips=[];
            const videos=new Map();
            for(const link of links){
                const id=document.body.dataset.youtubeEnabled==='1'?youtubeVideoId(link.url):'';
                const label=String(link.label||'').trim();
                if(id){
                    if(!videos.has(id))videos.set(id,label||'YouTube video');
                }else{
                    chips.push(`<a class="link-chip" href="${esc(safeUrl(link.url))}" target="_blank" rel="noopener noreferrer">${renderSocialIcon(window.PortfolioUI.detectIconFromUrl(link.url)||'link')}<span>${esc(label||'External link')}</span></a>`);
                }
            }
            const cards=[...videos].map(([id,label])=>`
                <article class="card youtube-card" data-youtube-video="${id}">
                    <strong>${renderSocialIcon('youtube')} ${esc(label)}</strong>
                    <p class="youtube-note">Loading the player connects to YouTube.</p>
                    <div class="youtube-actions">
                        <button type="button" class="btn btn-surface" data-youtube-toggle aria-expanded="false">Load video</button>
                        <a class="btn btn-ghost" href="https://www.youtube.com/watch?v=${id}" target="_blank" rel="noopener noreferrer">Open on YouTube</a>
                    </div>
                    <div class="youtube-agreement hidden"></div><p class="youtube-feedback" role="status"></p><div class="youtube-player"></div>
                </article>`).join('');
            return (chips.length?`<div class="links-row">${chips.join('')}</div>`:'')+
                (cards?`<div class="youtube-cards">${cards}</div>`:'');
        }


        const providerNotice='Nexovia Hub supports issues within its own service. External providers manage their own accounts, content and service issues. Your statutory rights still apply.';
        const youtubePolicyRoute='/api/youtube-policy';
        let youtubePlayerTimer;
        const youtubePolicyMessages={
            ready:'',
            review_required:'YouTube has published a revision. In-site features are paused for review.',
            unverified:'The current YouTube policy could not be verified. In-site features are paused.',
            disabled:'Nexovia Hub has paused the YouTube integration.'
        };

        function resetYouTubePlayers() {
            document.querySelectorAll('.youtube-player iframe').forEach(frame=>{
                const card=frame.closest('[data-youtube-video]');
                frame.remove();
                const button=card.querySelector('[data-youtube-toggle]');
                button.textContent='Load video';
                button.setAttribute('aria-expanded','false');
            });
        }

        function trackYouTubePolicy() {
            clearTimeout(youtubePlayerTimer);
            if(!document.querySelector('.youtube-player iframe'))return;
            youtubePlayerTimer=setTimeout(async()=>{
                try{
                    const policy=await api(youtubePolicyRoute);
                    if(!policy.accepted||policy.state!=='ready')resetYouTubePlayers();
                }catch{resetYouTubePlayers();}
                trackYouTubePolicy();
            },60000);
        }

        async function renderYouTubeAgreement(container, {onAccept,afterChange,play=false}={}) {
            const policy=await api(youtubePolicyRoute);
            container.classList.remove('hidden');
            container.innerHTML=`<div class="youtube-policy-box">
                <h3>YouTube integration policy</h3>
                <p>Nexovia Hub uses YouTube API Services to check video eligibility and show public stream information. Loading the player shares your IP address, browser information and the originating website with YouTube. Nexovia Hub stores your selected video ID and refresh setting if you save a streaming workspace. It keeps public video metadata in a temporary server cache and records your agreement on your account, or in this browser session for visitors. The embedded player may show YouTube ads and use cookies or similar browser storage. Clear the saved link in Streaming workspace to remove that connection.</p>
                <p>By agreeing, you also agree to be bound by the
                    <a href="https://www.youtube.com/t/terms" target="_blank" rel="noopener noreferrer">YouTube Terms of Service</a>.
                    Read the <a href="https://policies.google.com/privacy" target="_blank" rel="noopener noreferrer">Google Privacy Policy</a> and manage Google permissions in
                    <a href="https://security.google.com/settings/security/permissions" target="_blank" rel="noopener noreferrer">Google security settings</a>.
                    If you connect private analytics, Google grants read-only access. Nexovia Hub encrypts and stores a refresh token so the connection is available when you sign in again. Reports are requested only while you are signed in, and are neither stored nor published. Use Manage External Apps or Google security settings to remove access. Contact the site operator through Contact us for privacy questions.</p>
                <p data-youtube-policy-status role="status"></p>
                <button type="button" class="btn btn-primary" data-youtube-accept hidden>Agree${play?' and load video':''}</button>
                <button type="button" class="btn btn-surface" data-youtube-accept-revoke hidden>Withdraw agreement</button></div>`;
            const message=container.querySelector('[data-youtube-policy-status]');
            const accept=container.querySelector('[data-youtube-accept]');
            const revoke=container.querySelector('[data-youtube-accept-revoke]');
            message.textContent=youtubePolicyMessages[policy.state]||(policy.accepted?'Current agreement accepted.':'YouTube is optional. Links can still be opened on YouTube.');
            if(policy.state==='review_required'&&policy.observed)message.textContent+=' Newest revision: '+policy.observed+'.';
            accept.hidden=policy.accepted||policy.state!=='ready';
            revoke.hidden=!policy.accepted;
            async function change(action){
                accept.disabled=revoke.disabled=true;
                try{
                    const agreementResult=await api(youtubePolicyRoute,{method:'POST',headers:{'Content-Type':'application/json'},
                        body:JSON.stringify({action,version:policy.version})});
                    if(action==='revoke'){
                        resetYouTubePlayers();
                        document.querySelectorAll('[data-analytics-report]').forEach(report=>report.replaceChildren());
                    }
                    if(action==='accept'&&onAccept){await onAccept();return;}
                    await renderYouTubeAgreement(container,{onAccept,afterChange,play});
                    if(afterChange)await afterChange();
                    if(agreementResult.google_revoked===false)container.querySelector('[data-youtube-policy-status]').textContent='Disconnected here. Go to Google security settings to revoke access there.';
                }catch(error){message.textContent=error.message;}
                finally{accept.disabled=revoke.disabled=false;}
            }
            accept.onclick=()=>change('accept');
            revoke.onclick=()=>change('revoke');
            return policy;
        }

        async function openYouTubePolicy(fromApps=false) {
            const back=fromApps===true?'<button type="button" class="btn btn-ghost" data-external-back>Back to External Apps</button>':'';
            const box=openModal({title:'YouTube policy',bodyHTML:back+'<div data-youtube-policy-content>Loading…</div>'});
            if(fromApps===true)box.querySelector('[data-external-back]').onclick=openExternalApps;
            const container=box.querySelector('[data-youtube-policy-content]');
            try{await renderYouTubeAgreement(container);}
            catch(error){container.textContent=error.message;}
        }

        async function toggleYouTubePlayer(event) {
            const button=event.target.closest('[data-youtube-toggle]');
            if(!button)return;
            const card=button.closest('[data-youtube-video]');
            if(!card)return;
            const player=card.querySelector('.youtube-player');
            const feedback=card.querySelector('.youtube-feedback');
            const agreement=card.querySelector('.youtube-agreement');
            const id=card.dataset.youtubeVideo;
            if(player.firstElementChild){
                player.replaceChildren();
                button.textContent='Load video';
                button.setAttribute('aria-expanded','false');
                return;
            }
            async function load(){
                button.disabled=true;
                feedback.textContent='';
                try{
                    const result=await api('/api/youtube-player',{method:'POST',headers:{'Content-Type':'application/json'},
                        body:JSON.stringify({video:id})});
                    if(!card.isConnected)return;
                    if(result.src!=='https://www.youtube-nocookie.com/embed/'+id)throw Error('Invalid video source.');
                    const frame=document.createElement('iframe');
                    frame.title=card.querySelector('strong').textContent.trim();
                    frame.referrerPolicy='strict-origin-when-cross-origin';
                    frame.allow='encrypted-media; picture-in-picture; fullscreen';
                    frame.allowFullscreen=true;
                    frame.src=result.src;
                    player.append(frame);
                    agreement.classList.add('hidden');
                    button.textContent='Close video';
                    button.setAttribute('aria-expanded','true');
                    trackYouTubePolicy();
                }catch(error){feedback.textContent=error.message;}
                finally{button.disabled=false;}
            }
            button.disabled=true;
            feedback.textContent='';
            try{
                const policy=await api(youtubePolicyRoute);
                if(policy.accepted&&policy.state==='ready'){await load();return;}
                await renderYouTubeAgreement(agreement,{onAccept:load,play:true});
            }catch(error){feedback.textContent=error.message;}
            finally{button.disabled=false;}
        }

        async function openStreamingWorkspace(fromApps=false){
            try{
                const route='/api/streaming-workspace';
                let data=await api(route);
                const body=openModal({title:'Streaming workspace',wide:true,bodyHTML:`
                    ${fromApps?'<button type="button" class="btn btn-ghost" data-external-back>Back to External Apps</button>':''}
                    <div data-stream-agreement></div><form id="stream-settings">
                        <p>Connect a YouTube video or scheduled livestream to keep its player and status in one place.</p>
                        <label for="stream-source">Direct YouTube link</label>
                        <input class="input" id="stream-source" type="url" autocomplete="off" placeholder="https://www.youtube.com/live/…" maxlength="500">
                        <label for="stream-refresh">Status refresh (seconds)</label>
                        <input class="input" id="stream-refresh" type="number" step="1" required>
                        <p class="stream-limits" data-stream-limit></p>
                        <button class="btn btn-primary" type="submit">Save stream settings</button>
                        <p role="status" data-stream-message></p>
                    </form>
                    <div data-stream-preview></div>
                    <p role="status" data-stream-status></p>
                    <p data-stream-storage></p>`});
                const back=body.querySelector('[data-external-back]');
                if(back)back.onclick=()=>openExternalApps();
                const form=body.querySelector('#stream-settings');
                const source=form.querySelector('#stream-source');
                const interval=form.querySelector('#stream-refresh');
                const message=form.querySelector('[data-stream-message]');
                const status=body.querySelector('[data-stream-status]');
                const preview=body.querySelector('[data-stream-preview]');
                const save=form.querySelector('button');
                const agreement=body.querySelector('[data-stream-agreement]');
                const active=()=>form.isConnected&&!form.closest('#modal-overlay')?.classList.contains('hidden');
                let timer;
                let generation=0;
                let renderedVideo=null;
                const labels={live:'Live',upcoming:'Upcoming',ended:'Ended',video:'Video',unavailable:'Status unavailable',waiting:'Status refresh is queued by the server limit'};
                const mb=value=>new Intl.NumberFormat(undefined,{maximumFractionDigits:1}).format(value/1000000);
                function render(resetFields){
                    interval.min=data.min_refresh;
                    interval.max=data.max_refresh;
                    if(resetFields){
                        source.value=data.video?'https://www.youtube.com/watch?v='+data.video:'';
                        interval.value=data.refresh;
                    }
                    form.querySelector('[data-stream-limit]').textContent='Your allowed interval is '+data.min_refresh+'–'+data.max_refresh+' seconds. This refreshes metadata only.';
                    body.querySelector('[data-stream-storage]').textContent=mb(data.storage_used)+' / '+mb(data.storage_limit)+' MB used'+(data.upload_override_mb===null?' · Standard per-file limits apply.':' · Per-file cap '+data.upload_override_mb+' MB.');
                    if(renderedVideo!==data.video){
                        preview.innerHTML=data.video?renderExternalLinks([{url:'https://youtu.be/'+data.video,label:'Connected YouTube source'}]):'';
                        renderedVideo=data.video;
                    }
                    const details=data.metadata;
                    status.textContent=!data.video?'Save a link to see its preview.'
                        :!data.metadata_enabled?'Automatic status is unavailable until the platform enables the YouTube Data API.'
                        :!details?'Waiting for YouTube status.'
                        :[labels[details.state]||'Status unavailable',details.title,details.state==='upcoming'&&details.starts_at?new Date(details.starts_at).toLocaleString():'',details.stale?'Cached status':''].filter(Boolean).join(' · ');
                }
                function schedule(){
                    clearTimeout(timer);
                    if(!data.video||!data.metadata_enabled||!active())return;
                    timer=setTimeout(async()=>{
                        if(!active())return;
                        if(document.hidden){schedule();return;}
                        const requestGeneration=generation;
                        try{
                            const next=await api(route);
                            if(requestGeneration!==generation||!active())return;
                            data=next;
                            render(false);
                            schedule();
                        }catch(error){if(requestGeneration===generation&&active())status.textContent=error.message;}
                    },data.refresh*1000);
                }
                form.onsubmit=async event=>{
                    event.preventDefault();
                    const current=++generation;
                    clearTimeout(timer);
                    save.disabled=true;
                    message.textContent='Saving…';
                    try{
                        await api(route,{method:'POST',headers:{'Content-Type':'application/json'},
                            body:JSON.stringify({url:source.value.trim(),refresh:interval.valueAsNumber})});
                        data=await api(route);
                        if(current!==generation||!active())return;
                        render(true);
                        message.textContent='Stream settings saved.';
                    }catch(error){if(active())message.textContent=error.message;}
                    finally{save.disabled=false;schedule();}
                };
                render(true);
                schedule();
                await renderYouTubeAgreement(agreement,{afterChange:async()=>{
                    data=await api(route);
                    if(!active())return;
                    render(false);
                    schedule();
                }});
            }catch(error){showToast(error.message);}
        }

        async function openIntegrationPolicies(){
            try{
                const catalog=await api('/api/integration-policies');
                const body=openModal({title:'Multiplatform policies',bodyHTML:`
                    <p>External services are optional. Review each integration before connecting it.</p>
                    ${catalog.items.map(item=>`<section class="card integration-policy-card">
                        <h3>${esc(item.name)}</h3><p>${esc(item.description)}</p>
                        <a href="${esc(safeUrl(item.terms))}" target="_blank" rel="noopener noreferrer">Service terms</a>
                        <a href="${esc(safeUrl(item.privacy))}" target="_blank" rel="noopener noreferrer">Privacy policy</a>
                        ${item.key==='youtube'?'<button type="button" class="btn policy-accent" id="integration-youtube">YouTube agreement</button>':''}
                    </section>`).join('')}`});
                const youtube=body.querySelector('#integration-youtube');
                if(youtube)youtube.onclick=openYouTubePolicy;
            }catch(error){showToast(error.message);}
        }

        const youtubeAnalyticsRoute='/api/youtube-analytics';
        function sendYouTube(action){
            return api(youtubeAnalyticsRoute,{method:'POST',headers:{'Content-Type':'application/json'},
                                              body:JSON.stringify({action})});
        }

        function openExternalApps(){
            const body=openModal({title:'Manage External Apps',wide:true,bodyHTML:`
                <label>Search external apps <input class="input" type="search" data-app-search placeholder="Search connections"></label>
                <div class="external-apps-list" data-app-list aria-live="polite">Loading external apps…</div>`});
            const search=body.querySelector('[data-app-search]');
            const list=body.querySelector('[data-app-list]');
            const githubRoute='/api/github-connection';
            const githubAction=q=>api(githubRoute,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(q)});
            const githubPolicy=async()=>{
                try{const state=await api(githubRoute);
                const panel=openModal({title:'Connect GitHub',bodyHTML:`<p>${providerNotice}</p><p>To show a repository after linking GitHub, open a project, choose Modules, and add a GitHub module. Enter the public repository as owner/repository.</p><p>Connect your public GitHub identity. Nexovia Hub saves your ID, username and agreement date. You can disconnect in Manage External Apps.</p><p><a href="/integration-policies#github" target="_blank" rel="noopener">Read GitHub terms and privacy details</a></p>${state.connected?`<a href="https://github.com/${esc(state.login)}" rel="noreferrer">View ${esc(state.login)} on GitHub</a>`:`<label><input type="checkbox" data-agree> I agree to this connection.</label><button class="btn btn-primary" data-connect disabled>Continue with GitHub</button>${state.configured?'':'<p>GitHub setup is pending.</p>'}`}`});
                const agree=panel.querySelector('[data-agree]');if(!agree)return;
                const connect=panel.querySelector('[data-connect]');agree.onchange=()=>connect.disabled=!agree.checked||!state.configured;
                connect.onclick=async()=>{connect.disabled=true;try{location.assign((await githubAction({action:'connect',accepted:true})).url);}catch(error){showToast(error.message);connect.disabled=false;}};
                }catch(error){showToast(error.message);}
            };
            const identity=(key,name)=>{
                const route='/api/external-identity/'+key;
                const send=q=>api(route,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(q)});
                async function consent(){
                    try{
                        const state=await api(route);
                        const profile=key==='discord'&&state.connected?state.profile:null;
                        const avatar=profile?.avatar&&/^https:\/\/cdn\.discordapp\.com\/avatars\/[0-9]{17,20}\/(?:a_)?[a-f0-9]{32}\.png\?size=256$/.test(profile.avatar)?profile.avatar:'';
                        const importFields=profile?[
                            profile.display?`<label><input type="checkbox" data-discord-name> Use ${esc(profile.display)} as my Nexovia Hub display name</label>`:'',
                            avatar?`<label><img src="${esc(avatar)}" width="48" height="48" alt="Discord avatar preview" referrerpolicy="no-referrer"> <input type="checkbox" data-discord-avatar> Use my Discord avatar</label>`:''
                        ].join(''):'';
                        const connectionForm=`<label><input type="checkbox" data-identity-agree> I agree to link this identity.</label><button class="btn btn-primary" data-identity-connect disabled>${state.connected?'Reconnect Discord':'Continue with '+esc(name)}</button>`;
                        const importForm=importFields?`${importFields}<p><small>The avatar is hosted by Discord. Your current profile visibility determines who can see it.</small></p><button class="btn btn-primary" data-discord-import disabled>Update my profile</button><p role="status" data-discord-status></p>`:'';
                        const panel=openModal({title:name+' connection',bodyHTML:`<p>${providerNotice}</p><p>${key==='linkedin'?'Nexovia Hub saves your member name and optional photo URL for import into a Business Profile draft.':'Nexovia Hub reads your provider profile once when you connect.'}</p><p><a href="/integration-policies#${esc(key)}" target="_blank" rel="noopener">Read ${esc(name)} connection policy</a></p>${state.connected?`<p>Connected as <strong>${esc(state.login)}</strong>.</p>${key==='discord'?`${importForm}<details ${profile?'':'open'}><summary>Refresh Discord profile</summary><p>Reconnect to load your current Discord display name and avatar.</p>${connectionForm}</details>`:''}`:connectionForm}`});
                        const submit=panel.querySelector('[data-discord-import]');
                        if(submit){
                            const nameInput=panel.querySelector('[data-discord-name]');
                            const avatarInput=panel.querySelector('[data-discord-avatar]');
                            const message=panel.querySelector('[data-discord-status]');
                            panel.addEventListener('change',()=>{submit.disabled=!nameInput?.checked&&!avatarInput?.checked;});
                            submit.onclick=async()=>{
                                submit.disabled=true;
                                try{
                                    await api('/api/profile/import-discord',{method:'POST',headers:{'Content-Type':'application/json'},
                                      body:JSON.stringify({name:Boolean(nameInput?.checked),avatar:Boolean(avatarInput?.checked)})});
                                    if(nameInput)nameInput.checked=false;
                                    if(avatarInput)avatarInput.checked=false;
                                    message.textContent='Profile updated.';
                                    onProfileImported?.();
                                }catch(error){message.textContent=error.message;submit.disabled=false;}
                            };
                        }
                        const agree=panel.querySelector('[data-identity-agree]');if(!agree)return;
                        const connect=panel.querySelector('[data-identity-connect]');agree.onchange=()=>connect.disabled=!agree.checked||!state.configured;
                        connect.onclick=async()=>{connect.disabled=true;try{location.assign((await send({action:'connect',accepted:true})).url);}catch(error){showToast(error.message);connect.disabled=false;}};
                    }catch(error){showToast(error.message);}
                }
                return {status:()=>api(route),connect:consent,policy:consent,disconnect:()=>send({action:'disconnect'})};
            };
            const platforms={
                twitch:{...identity('twitch','Twitch'),analytics:()=>location.assign('/external/twitch/analytics')},
                linkedin:identity('linkedin','LinkedIn'),discord:identity('discord','Discord'),
                github:{status:()=>api(githubRoute),connect:githubPolicy,policy:githubPolicy,disconnect:()=>githubAction({action:'disconnect'})},
                youtube:{
                    status:()=>api(youtubeAnalyticsRoute),
                    connect:openYouTubeConnection,
                    analytics:()=>openPrivateYouTubeAnalytics(),
                    streaming:()=>openStreamingWorkspace(true),
                    policy:()=>openYouTubePolicy(true),
                    disconnect:()=>sendYouTube('disconnect')
                }
            };
            let cards=[];
            let notice='';
            async function reload(){
                try{
                    const [{items},incidents]=await Promise.all([api('/api/integration-policies'),api('/api/provider-status')]);
                    cards=await Promise.all(items.filter(item=>item.key!=='stripe').map(async item=>{
                        const actions=platforms[item.key];
                        if(incidents.hacked.includes(item.key))return {item,actions,status:{configured:false,hacked:true}};
                        if(!actions)return {item,actions:null,status:{configured:false}};
                        try{return {item,actions,status:await actions.status()};}
                        catch(error){return {item,actions,error:error.message};}
                    }));
                    draw();
                }catch(error){list.textContent=error.message;}
            }
            function draw(){
                const term=search.value.trim().toLowerCase();
                const filtered=window.PortfolioUI.rankedSearch(cards,term,({item,status})=>[item.name,item.offers,item.description,status?.connected?'connected':status?.configured&&!status?.paused?'available':'unavailable'].join(' '));
                list.replaceChildren();
                if(notice){
                    const message=document.createElement('p');
                    message.setAttribute('role','status');
                    message.textContent=notice;
                    list.append(message);
                }
                if(!filtered.length){
                    list.append('No apps match this search.');
                    return;
                }
                for(const {item,actions,status,error} of filtered){
                    const card=document.createElement('section');
                    card.className='card external-app-card';
                    const title=document.createElement('h3');
                    const summary=document.createElement('p');
                    const state=document.createElement('p');
                    const controls=document.createElement('div');
                    title.textContent=item.name;
                    summary.textContent=item.offers;
                    controls.className='external-app-actions';
                    state.textContent=error||(status.hacked?'Hacked · connection blocked':status.connected?'Connected':status.accepted?'Agreement accepted':status.configured?'Available':status.setup_error||'Connection unavailable');
                    card.append(title,summary,state,controls);
                    list.append(card);
                    if(error||!actions)continue;
                    if(item.key==='youtube'&&status.paused){
                        state.textContent='Paused';
                    }
                    const button=(label,handler,primary=false)=>{
                        const button=document.createElement('button');
                        button.type='button';
                        button.className=primary?'btn btn-primary':'btn btn-surface';
                        button.textContent=label;
                        button.onclick=handler;
                        controls.append(button);
                        return button;
                    };
                    if(status.configured&&!status.paused&&(!status.connected||!status.accepted)){
                        button(status.connected?'Review agreement':'Connect',actions.connect,true);
                    }
                    if(status.configured&&!status.paused&&actions.analytics&&status.connected&&status.accepted){
                        if(item.key==='twitch'){
                            const tools=document.createElement('section');
                            tools.className='private-stream-tools';
                            const heading=document.createElement('h4');
                            heading.textContent='Private streamer tools';
                            tools.append(heading,button('Open stream performance',actions.analytics));
                            card.append(tools);
                        }else button('Analytics',actions.analytics);
                    }
                    if(status.configured&&!status.paused&&status.streaming)button('Streaming workspace',status.accepted?actions.streaming:actions.connect);
                    if(status.connected&&item.key==='discord')button('Import Discord profile',actions.connect);
                    if(status.accepted&&item.key!=='discord')button('Policy',actions.policy);
                    if(status.connected||status.accepted||status.stored){
                        const disconnect=button('Disconnect',async()=>{
                            if(!confirm('Disconnect '+item.name+' and withdraw its agreement?'))return;
                            disconnect.disabled=true;
                            try{
                                const response=await actions.disconnect();
                                if(item.key==='youtube')resetYouTubePlayers();
                                notice=response.google_revoked===false
                                    ?'Disconnected here. Remove access in Google security settings to finish revoking it.'
                                    :'Connection removed and agreement withdrawn.';
                                await reload();
                            }catch(error){state.textContent=error.message;disconnect.disabled=false;}
                        });
                    }
                }
            }
            search.oninput=draw;
            reload();
        }

        async function openYouTubeConnection(){
            const body=openModal({title:'Connect YouTube',wide:true,bodyHTML:`
                <button type="button" class="btn btn-ghost" data-external-back>Back to External Apps</button>
                <div data-youtube-agreement>Loading YouTube policy…</div>
                <p>${providerNotice}</p><button type="button" class="btn btn-primary" data-google-connect disabled>Continue with Google</button>
                <p role="status" data-connect-status></p>`});
            const back=body.querySelector('[data-external-back]');
            const agreement=body.querySelector('[data-youtube-agreement]');
            const connect=body.querySelector('[data-google-connect]');
            const message=body.querySelector('[data-connect-status]');
            back.onclick=()=>openExternalApps();
            async function update(){
                const state=await api(youtubeAnalyticsRoute);
                const policy=await api(youtubePolicyRoute);
                connect.hidden=state.connected;
                connect.disabled=!state.configured||!state.accepted||policy.state!=='ready';
                message.textContent=state.connected?'Your Google connection is saved.':!state.configured
                    ?'Google OAuth setup is required to connect Analytics.'
                    :state.accepted?'Continue with Google to grant read-only Analytics access.':'Accept the YouTube policy to continue.';
            }
            connect.onclick=async()=>{
                connect.disabled=true;
                try{
                    const result=await sendYouTube('connect');
                    const url=new URL(result.url);
                    if(url.origin!=='https://accounts.google.com')throw Error('Invalid Google authorization destination.');
                    location.assign(url.href);
                }catch(error){message.textContent=error.message;connect.disabled=false;}
            };
            try{await renderYouTubeAgreement(agreement,{afterChange:update});await update();}
            catch(error){message.textContent=error.message;}
        }

        async function openPrivateYouTubeAnalytics(returned=false){
            try{
                if(returned){
                    try{await sendYouTube('finish');}
                    catch(error){showToast(error.message);openExternalApps();return;}
                }
                const result=await api(youtubeAnalyticsRoute);
                if(!result.connected||!result.accepted){openYouTubeConnection();return;}
                const body=openModal({title:'YouTube Analytics',wide:true,bodyHTML:`
                    <button type="button" class="btn btn-ghost" data-external-back>Back to External Apps</button>
                    <p>View the last 28 complete days for the YouTube channel you authorized. Google may report some days later.</p>
                    <button type="button" class="btn btn-surface" id="analytics-load">Refresh report</button>
                    <p data-analytics-status role="status"></p><div data-analytics-report></div>`});
                body.querySelector('[data-external-back]').onclick=()=>openExternalApps();
                const status=body.querySelector('[data-analytics-status]');
                const report=body.querySelector('[data-analytics-report]');
                const load=body.querySelector('#analytics-load');
                const active=()=>status.isConnected&&!status.closest('#modal-overlay')?.classList.contains('hidden');
                async function work(operation){
                    if(load.disabled)return;
                    load.disabled=true;
                    status.textContent='Loading report…';
                    try{await operation();}
                    catch(error){if(active())status.textContent=error.message;}
                    finally{load.disabled=false;}
                }
                load.onclick=()=>work(async()=>{
                    report.replaceChildren();
                    const d=await api(youtubeAnalyticsRoute+'?report=1');
                    if(!active())return;
                    const number=value=>new Intl.NumberFormat().format(value);
                    const labels={views:'Views',estimatedMinutesWatched:'Watch minutes',likes:'Likes',subscribersGained:'Subscribers gained'};
                    report.innerHTML=`<p>${esc(d.from_date)} to ${esc(d.to_date)}</p>
                        <div class="management-stats">${Object.entries(labels).map(([key,label])=>`
                          <div class="management-stat"><small>${label}</small><strong>${number(d.totals[key])}</strong></div>`).join('')}</div>
                        ${d.rows.length?`<div class="analytics-table"><table><caption>Daily channel metrics</caption>
                            <thead><tr><th scope="col">Date</th>${Object.values(labels).map(label=>`<th scope="col">${label}</th>`).join('')}</tr></thead>
                            <tbody>${d.rows.map(([day,...values])=>`<tr><th scope="row">${esc(day)}</th>${values.map(value=>`<td>${number(value)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`:''}`;
                    status.textContent=d.rows.length?'Report loaded from YouTube.':'YouTube has no report data for this period.';
                });
                load.click();
            }catch(error){showToast(error.message);}
        }

        return {renderExternalLinks, toggleYouTubePlayer,
                 openIntegrationPolicies, openPrivateYouTubeAnalytics, openExternalApps};
    }

    window.PortfolioIntegrations = Object.freeze({create});
})();

(() => {
    'use strict';

    function create({api, esc, openModal, closeModal, setOnlineMenu, showToast, refreshTeamUnread}) {
        async function openBugReports(review=false){
            try{const d=await api('/api/bug-reports'+(review?'?review=1':''));
            const b=openModal({title:review?'Bug reports':'Report a bug',wide:true,bodyHTML:`<p>Describe what happened, what you expected and how to reproduce it. Do not include passwords, codes or private information.</p><div id="bug-form"></div><div id="bug-list"></div>`});
            const form=b.querySelector('#bug-form');
            const send=async(q,button)=>{button.disabled=true;try{await api('/api/bug-reports',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(q)});showToast('Bug report updated');refreshTeamUnread(true);await openBugReports(review);}catch(e){showToast(e.message);}finally{button.disabled=false;}};
            if(review){const x=document.createElement('button');x.className='btn btn-surface';x.textContent='Submit a bug';x.onclick=()=>openBugReports(false);form.append(x);}else{form.innerHTML='<label>Category<select class="input" id="bug-category"><option>Interface</option><option>Account and access</option><option>School workspace</option><option>Uploads</option><option>Other</option></select></label><label>Title<input class="input" id="bug-title" maxlength="120"></label><label>Description and reproduction steps<textarea class="input" id="bug-body" rows="6" maxlength="4000"></textarea></label><label><input id="bug-keep" type="checkbox"> Keep this report after review</label><button class="btn btn-primary" id="bug-send">Send to moderation team</button>';const x=form.querySelector('#bug-send');x.onclick=()=>send({action:'create',subject:form.querySelector('#bug-title').value,keep:form.querySelector('#bug-keep').checked,body:'Category: '+form.querySelector('#bug-category').value+'\n\n'+form.querySelector('#bug-body').value.trim().slice(0,3950)},x);}
            if(d.staff&&!review){const x=document.createElement('button');x.className='btn btn-surface';x.textContent='Staff bug queue';x.onclick=()=>openBugReports(true);form.append(x);}
            const list=b.querySelector('#bug-list');for(const r of d.items){const el=document.createElement('section');el.className='card';el.style.cssText='padding:12px;margin:10px 0';el.innerHTML=`<strong>${esc(r.subject)}</strong><p style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(r.body)}</p><small>${esc(r.status)} · ${esc(new Date(r.created*1000).toLocaleString())}</small>`;if(review){for(const [status,label] of [['reviewing','Mark reviewing'],['resolved','Resolve'],['new','Reopen']]){if(status===r.status)continue;const x=document.createElement('button');x.className='btn btn-surface';x.textContent=label;x.onclick=()=>send({action:'status',id:r.id,status},x);el.append(x);}}list.append(el);}
            }catch(e){showToast(e.message);}
        }

        async function openSupport(review=false,draft=null,pending=false,application=''){
            setOnlineMenu(false);
            const url='/api/support'+(review?'?review=1':'')+(application?'&application='+encodeURIComponent(application):'');
            try{const d=await api(url);
            const b=openModal({title:draft?.idea?'Suggest an idea':application==='feature-requests'?'Feature requests':application==='website-reviews'?'Private website feedback':application==='creator'?'Creator account applications':application==='illegal-content'?'Illegal content reports':review?'Support requests':pending?'My support requests':'Contact us or report',wide:true,bodyHTML:`<p>${draft?.idea?'What would make Nexovia Hub more useful to you? This goes privately to our team. Leave out personal details. One support request per hour.':application==='illegal-content'?'Immediate threats and child safety reports appear first. Restrict access when warranted and record the reason before closing a case.':review?'Review private support requests.':pending?'Track the status of requests you sent.':'Describe your issue. You can edit open requests immediately. New requests are limited to one per hour. Visitor requests are tied to this browser session. Do not include passwords or verification codes.'}</p><div id="support-form"></div><button class="btn btn-surface" id="support-refresh">Refresh</button><div id="support-items"></div>`});
            const form=b.querySelector('#support-form'),list=b.querySelector('#support-items');
            const send=async (q,button)=>{if(button)button.disabled=true;try{await api(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(q)});if(draft?.idea){closeModal();showToast('Thanks! Your idea was sent to our team.');refreshTeamUnread(true);return;}if(q.subject==='Website review')showToast(q.action==='edit'?'Review updated':'Thanks for sharing your experience');
                refreshTeamUnread(true);await openSupport(review,null,pending,application);
            }catch(e){showToast(e.message);}finally{if(button)button.disabled=false;}};
            function edit(r,defaults){
                const categories=['Account and access','Safety or content','Payments and plans','School workspace','Company verification','Website review','Feature request','Technical issue','Other'];
                form.innerHTML=`
                    <label>Category<select class="input" id="support-category">${categories.map(label=>'<option>'+label+'</option>').join('')}</select></label>
                    <label>Subject<input class="input" maxlength="120" id="support-subject" value="${esc(r?.subject??defaults?.subject??'')}"></label>
                    <label>Description<textarea class="input" maxlength="4000" rows="6" id="support-body">${esc(r?.body??defaults?.body??'')}</textarea></label>
                    <div id="support-review-fields" hidden>
                        <p>Tell us what using Nexovia Hub has been like. Positive and critical feedback are both welcome. Your review goes privately to our support team.</p>
                        <label>How useful have Nexovia Hub’s services been for you?
                            <input class="input" id="support-review-rating" type="number" min="0" max="5" step="0.1" inputmode="decimal" required>
                        </label>
                        <label>What worked well or got in your way? <small>Optional</small>
                            <textarea class="input" id="support-review-experience" rows="3" maxlength="1500"></textarea>
                        </label>
                        <label>What would you like us to improve? <small>Optional</small>
                            <textarea class="input" id="support-review-improvement" rows="3" maxlength="1500"></textarea>
                        </label>
                    </div>
                    <label><input id="support-keep" type="checkbox" ${r?.keep?'checked':''}> Keep this submission after review</label>
                    <button class="btn btn-primary" id="support-send">${r?'Save changes':'Send request'}</button>`;
                const category=form.querySelector('#support-category');
                const subject=form.querySelector('#support-subject');
                const body=form.querySelector('#support-body');
                const reviewFields=form.querySelector('#support-review-fields');
                const rating=form.querySelector('#support-review-rating');
                const button=form.querySelector('#support-send');
                if(defaults?.idea){
                    category.closest('label').hidden=true;
                    body.placeholder='I would like to… because…';
                }
                category.value=r?'Other':(categories.includes(defaults?.subject)?defaults.subject:(defaults?.subject?'Other':'Account and access'));
                const change=()=>{
                    const reviewing=category.value==='Website review';
                    subject.closest('label').hidden=category.value!=='Other';
                    body.closest('label').hidden=reviewing;
                    reviewFields.hidden=!reviewing;
                    button.textContent=defaults?.idea?'Send idea':r?'Save changes':reviewing?'Send website review':'Send request';
                };
                category.onchange=change;
                change();
                button.onclick=()=>{
                    let message=body.value;
                    if(category.value==='Website review'){
                        if(!rating.reportValidity())return;
                        const experience=form.querySelector('#support-review-experience').value.trim();
                        const improvement=form.querySelector('#support-review-improvement').value.trim();
                        message=[
                            'Usefulness rating: '+Number(rating.value).toFixed(1)+'/5',
                            experience&&'Experience:\n'+experience,
                            improvement&&'Suggested improvements:\n'+improvement
                        ].filter(Boolean).join('\n\n');
                    }
                    send({action:r?'edit':'create',id:r?.id,revision:r?.revision,
                        subject:category.value==='Other'?subject.value:category.value,body:message,
                        keep:form.querySelector('#support-keep').checked},button);
                };
            }
            if(!review&&!pending){if(d.retry_after)form.textContent='New request available in approximately '+Math.ceil(d.retry_after/60)+' minutes. Existing open requests can still be edited.';else edit(null,draft);}
            b.querySelector('#support-refresh').onclick=()=>openSupport(review,draft,pending,application);
            if(draft?.idea&&!d.retry_after){
                b.querySelector('#support-refresh').hidden=true;
                form.querySelector('#support-body').focus();
                return;
            }
            for(const r of d.items){const el=document.createElement('section');el.className='card';el.style.cssText='padding:12px;margin:10px 0';el.innerHTML=`<strong>${esc(r.subject)}</strong><p style="white-space:pre-wrap;overflow-wrap:anywhere">${esc(r.body)}</p><small>${esc(r.status)} · Updated ${esc(new Date(r.updated*1000).toLocaleString())}</small><div class="support-actions"></div>`;const a=el.querySelector('.support-actions');function btn(label,fn){const x=document.createElement('button');x.className='btn btn-surface';x.textContent=label;x.onclick=fn;a.append(x);}if(review){if(application==='creator'&&r.email_verified&&r.status==='open'){
                    btn('Approve and email invitation',async event=>{
                        if(!confirm('Have you reviewed the application and checked for signs of automated or deceptive activity?'))return;
                        event.currentTarget.disabled=true;
                        try{
                            await api('/api/creator-applications/approve',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:r.id,reviewed:true})});
                            showToast('Invitation sent');
                            refreshTeamUnread(true);
                            await openSupport(review,null,pending,application);
                        }catch(error){showToast(error.message);event.target.disabled=false;}
                    });
                }btn('Mark read',()=>send({action:'read',id:r.id,revision:r.revision}));if(r.status==='open')btn('Close request',()=>send({action:'close',id:r.id,revision:r.revision}));}else if(r.status==='open'&&r.subject!=='Creator account application')btn('Edit request',()=>edit(r));list.append(el);}
            if(!d.items.length)list.textContent='No support requests yet.';
            }catch(e){showToast(e.message);}
        }

        function openSupporterInfo(){
            /* billing:start */
            const body=openModal({title:'Support Nexovia Hub',bodyHTML:`
                <p>Support helps cover hosting and storage for the projects people share here.</p>
                <a class="btn btn-primary" href="/donate">Make a one-time donation</a>`});
            /* billing:end */
        }

        return {openBugReports, openSupport, openSupporterInfo};
    }

    window.PortfolioHelpdesk = Object.freeze({create});
})();

(() => {
    'use strict';

    function create({api,esc,openModal,showToast,refreshStorage}) {
        const send=(route,body)=>api(route,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});

        function openVerification() {
            const route='/api/creator-verification';
            const body=openModal({title:'Creator verification',wide:true,bodyHTML:`
                <p>Review established creators and verify the accounts that qualify.</p>
                <label>Creator name or ID<input class="input" type="search" data-creator-search></label>
                <div data-creator-results aria-live="polite"></div>`});
            const search=body.querySelector('[data-creator-search]');
            const results=body.querySelector('[data-creator-results]');
            let sequence=0;
            let timer;
            async function load() {
                const current=++sequence;
                try {
                    const {items}=await api(route+'?q='+encodeURIComponent(search.value.trim()));
                    if(current!==sequence||!results.isConnected)return;
                    results.innerHTML=items.map((item,index)=>`<article class="card account-review-row">
                        <div><strong>${esc(item.name)}</strong><small>${esc(item.id)}</small></div>
                        <span class="badge${item.verified?' badge-success':''}">${item.verified?'Verified Creator':'Creator'}</span>
                        <button type="button" class="btn btn-surface" data-verify="${index}">${item.verified?'Remove verification':'Verify creator'}</button>
                    </article>`).join('')||'<p>No matching creators.</p>';
                    results.querySelectorAll('[data-verify]').forEach(button=>button.onclick=async()=>{
                        const entry=items[Number(button.dataset.verify)];
                        const verified=!entry.verified;
                        if(!confirm((verified?'Verify ':'Remove verification for ')+entry.name+'?'))return;
                        button.disabled=true;
                        try {
                            await send(route,{id:entry.id,verified});
                            await load();
                        } catch(error) {
                            showToast(error.message);
                            button.disabled=false;
                        }
                    });
                }catch(error){if(current===sequence&&results.isConnected)results.textContent=error.message;}
            }
            search.oninput=()=>{clearTimeout(timer);sequence++;timer=setTimeout(load,160);};
            load();
        }

        async function openStoragePlans(manage=false) {
            /* billing:start */
            const route='/api/storage-plans';
            try {
                const state=await api(route);
                const admin=manage&&state.owner;
                const targets=[
                    ...(state.account?[{kind:'personal',id:state.account,name:'Personal storage'}]:[]),
                    ...state.teams.map(team=>({kind:'team',...team}))
                ];
                const body=openModal({title:admin?'Paid storage assignments':'Storage plans',wide:true,bodyHTML:`
                    ${admin?'<p>Once you’ve checked the payment in your payment provider, assign the corresponding add-on to the account or team.</p>':'<p>Purchase extra storage through the checkout provider. Use the account or team reference with your payment so the add-on can be assigned.</p>'}
                    ${!admin&&targets.length?`<label>Apply the purchase to <select class="input" data-plan-target>
                        ${targets.map((target,index)=>`<option value="${index}">${esc(target.name)}</option>`).join('')}</select></label>
                        <small class="storage-plan-reference" data-payment-reference></small>`:''}
                    <div class="storage-plan-grid">${state.plans.map(plan=>`<article class="card account-review-row">
                        <div><strong>${esc(plan.name)}</strong><small>+${plan.mb.toLocaleString()} MB · ${esc(plan.price)}</small></div>
                        ${!admin&&targets.length?`<a class="btn btn-primary" href="${esc(plan.checkout)}" target="_blank" rel="noopener noreferrer">Open checkout</a>`:''}
                    </article>`).join('')||'<p>Paid storage plans are not configured yet.</p>'}</div>
                    ${admin&&state.plans.length?`<section class="storage-plan-controls"><h3>Assign purchased storage</h3>
                        <label>Type <select class="input" data-assign-kind><option value="personal">Personal</option><option value="team">Team</option></select></label>
                        <label>Account or team ID <input class="input" maxlength="100" data-assign-target></label>
                        <label>Plan <select class="input" data-assign-plan>${state.plans.map(plan=>`<option value="${esc(plan.id)}">${esc(plan.name)}</option>`).join('')}</select></label>
                        <label class="toggle-row"><span>Payment confirmed</span><input type="checkbox" data-plan-confirmed></label>
                        <button type="button" class="btn btn-primary" data-assign-plan-action>Assign storage</button>
                    </section>`:''}
                    ${state.assignments.length?`<h3>Active add-ons</h3>${state.assignments.map((entry,index)=>`<article class="card account-review-row">
                        <div><strong>${esc(entry.name)} · +${entry.mb.toLocaleString()} MB</strong><small>${admin?esc(entry.kind+' '+entry.target):esc(targets.find(target=>target.id===entry.target&&target.kind===entry.kind)?.name||entry.kind)}</small></div>
                        ${admin?`<button type="button" class="btn btn-surface" data-remove-plan="${index}">Remove add-on</button>`:''}
                    </article>`).join('')}`:''}`});
                const target=body.querySelector('[data-plan-target]');
                if(target){
                    const reference=body.querySelector('[data-payment-reference]');
                    const showReference=()=>{const selected=targets[Number(target.value)];reference.textContent='Payment reference · '+selected.kind+' '+selected.id;};
                    target.onchange=showReference;
                    showReference();
                }
                async function change(button,data) {
                    button.disabled=true;
                    try {
                        await send(route,data);
                        refreshStorage();
                        await openStoragePlans(true);
                    }catch(error){showToast(error.message);button.disabled=false;}
                }
                const assign=body.querySelector('[data-assign-plan-action]');
                if(assign)assign.onclick=()=>change(assign,{
                    action:'assign',kind:body.querySelector('[data-assign-kind]').value,
                    target:body.querySelector('[data-assign-target]').value.trim(),plan:body.querySelector('[data-assign-plan]').value,
                    confirmed:body.querySelector('[data-plan-confirmed]').checked
                });
                body.querySelectorAll('[data-remove-plan]').forEach(button=>button.onclick=()=>{
                    if(!confirm('Remove this storage add-on? Existing files will remain stored.'))return;
                    const entry=state.assignments[Number(button.dataset.removePlan)];
                    return change(button,{action:'remove',kind:entry.kind,target:entry.target});
                });
            }catch(error){showToast(error.message);}
            /* billing:end */
        }
        return {openVerification,openStoragePlans};
    }

    function bindModuleDrag(list, scroller, move) {
        for (const handle of list.querySelectorAll('[data-module-grip]')) {
            const row = handle.closest('[data-nav-sec]');
            let drag = null;
            let frame = 0;
            const markTarget = () => {
                drag.target?.classList.remove('module-drop-before','module-drop-after');
                const hit = document.elementFromPoint(drag.x, drag.y)?.closest('[data-nav-sec]');
                drag.target = hit && hit !== row && list.contains(hit) ? hit : null;
                if (drag.target) {
                    const box = drag.target.getBoundingClientRect();
                    drag.after = drag.y > box.top + box.height / 2;
                    drag.target.classList.add(drag.after ? 'module-drop-after' : 'module-drop-before');
                }
            };
            const track = () => {
                if (!drag || !row.isConnected) return;
                const bounds = scroller.getBoundingClientRect();
                if (drag.y < bounds.top + 36) scroller.scrollTop -= 8;
                if (drag.y > bounds.bottom - 36) scroller.scrollTop += 8;
                markTarget();
                frame = requestAnimationFrame(track);
            };
            const finish = (event, drop) => {
                if (!drag || drag.id !== event.pointerId) return;
                if (drop) {
                    drag.x = event.clientX;
                    drag.y = event.clientY;
                    markTarget();
                }
                const {target, after} = drag;
                drag = null;
                cancelAnimationFrame(frame);
                row.classList.remove('module-dragging');
                target?.classList.remove('module-drop-before','module-drop-after');
                if (drop && target) move(row.dataset.navSec, target.dataset.navSec, after);
            };
            handle.onpointerdown = event => {
                if (!event.isPrimary || event.button !== 0) return;
                drag = {id:event.pointerId, x:event.clientX, y:event.clientY};
                handle.setPointerCapture(event.pointerId);
                row.classList.add('module-dragging');
                frame = requestAnimationFrame(track);
            };
            handle.onpointermove = event => {
                if (!drag || drag.id !== event.pointerId) return;
                drag.x = event.clientX;
                drag.y = event.clientY;
            };
            handle.onpointerup = event => finish(event,true);
            handle.onpointercancel = handle.onlostpointercapture = event => finish(event,false);
            handle.onkeydown = event => {
                if (event.key !== 'ArrowUp' && event.key !== 'ArrowDown') return;
                event.preventDefault();
                const after = event.key === 'ArrowDown';
                const target = after ? row.nextElementSibling : row.previousElementSibling;
                if (target) move(row.dataset.navSec,target.dataset.navSec,after);
            };
        }
    }

    window.NexoviaWorkspaceTools=Object.freeze({create,bindModuleDrag});
})();

(() => {
    'use strict';

    function create({api,esc,openModal,showToast}) {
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

        return {openVerification};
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

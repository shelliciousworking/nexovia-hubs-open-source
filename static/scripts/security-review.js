async function updateSecurityReview(){
    try{
        if(document.hidden)return;
        const response=await fetch('/api/security-review');
        if(!response.ok)throw Error();
        const data=await response.json();
        for(const node of document.querySelectorAll('[data-count]'))node.textContent=data.counts[node.dataset.count];
        document.querySelector('#dependency-alerts').textContent=data.advisories.status;
        document.querySelector('#dependency-list').replaceChildren(...data.advisories.items.map(item=>{
            const li=document.createElement('li');li.textContent=item;return li;
        }));
        const stamp=data.reviewed*1000;
        document.querySelector('#advisories').textContent=(stamp?'Last review: '+new Date(stamp).toLocaleDateString():'No review recorded')+(Date.now()-stamp>7*86400000?' · Review due':'');
        document.querySelector('#traffic').textContent=(data.traffic?.active??0)+' requests running · '+data.limited+' requests rate-limited since restart';
        document.querySelector('#fresh').textContent='Updated '+new Date().toLocaleTimeString();
    }catch{document.querySelector('#fresh').textContent='Updates paused. Check your connection or sign in again.';}
    finally{setTimeout(updateSecurityReview,15000);}
}
updateSecurityReview();

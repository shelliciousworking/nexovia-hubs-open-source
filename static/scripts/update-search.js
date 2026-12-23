(() => {
    const field=document.getElementById('release-query');
    const versions=document.getElementById('release-version');
    const reset=document.getElementById('reset-releases');
    const status=document.getElementById('release-count');
    const suggestions=document.getElementById('release-suggestions');
    const index=document.getElementById('release-top');
    const history=document.getElementById('release-history');
    const jumps=document.querySelector('.release-jumps');
    const up=document.getElementById('release-up');
    const down=document.getElementById('release-down');
    const numbers=new Set();
    const articles=[...history.querySelectorAll('article')].map(node=>{
        const title=node.querySelector('h2').textContent;
        const version=title.match(/^v(\d+(?:\.\d+)+)/i)?.[1];
        if(version&&!numbers.has(version)){
            numbers.add(version);
            versions.add(new Option('V'+version,version));
        }
        return {node,version,text:node.textContent};
    });

    function updateJumps(){
        const remaining=document.documentElement.scrollHeight-innerHeight;
        jumps.hidden=remaining<=1;
        up.disabled=scrollY<=1;
        down.disabled=scrollY>=remaining-1;
    }
    function jump(bottom){
        const target=bottom?history.querySelectorAll('article:not([hidden]) h2'):null;
        const heading=bottom?target[target.length-1]:document.querySelector('main h1');
        if(heading){
            heading.tabIndex=-1;
            heading.focus({preventScroll:true});
        }
        window.scrollTo({top:bottom?document.documentElement.scrollHeight:0,behavior:'instant'});
    }
    up.onclick=()=>jump(false);
    down.onclick=()=>jump(true);
    window.addEventListener('scroll',updateJumps,{passive:true});
    window.addEventListener('resize',updateJumps);
    document.fonts.ready.then(updateJumps);

    // One insertion, deletion, substitution or adjacent swap. Suggestions require a click.
    function closeVersion(a,b){
        if(Math.abs(a.length-b.length)>1)return false;
        if(a.length<b.length)return closeVersion(b,a);
        let i=0;
        while(i<b.length&&a[i]===b[i])i++;
        if(a.length>b.length)return a.slice(i+1)===b.slice(i);
        return a.slice(i+1)===b.slice(i+1)||
            (a[i]===b[i+1]&&a[i+1]===b[i]&&a.slice(i+2)===b.slice(i+2));
    }
    function filter(){
        const query=field.value.trim();
        const cleaned=query.toLowerCase().replace(/^v(?:ersion)?\s*/,'').replace(/[\s,._-]+/g,'.').replace(/\.$/,'');
        const numeric=/^\d+(\.\d+)*$/.test(cleaned);
        const exact=versions.value;
        const active=!!(exact||query);
        let count=0;
        for(const {node,text,version} of articles){
            const matches=exact?version===exact:numeric?version===cleaned||version?.startsWith(cleaned+'.'):
                !query||Number.isFinite(window.PortfolioUI.searchRank(query,text));
            node.hidden=!matches;
            if(matches)count++;
        }
        index.hidden=active;
        history.classList.toggle('searching',active);
        reset.hidden=!active;
        suggestions.replaceChildren();
        if(!count&&cleaned.length>=3&&(numeric||/^\d[\d.]*[a-z][\d.]*$/.test(cleaned))){
            const near=[...numbers].filter(v=>closeVersion(cleaned,v));
            function proximity(version){
                let common=0;
                while(common<version.length&&version[common]===cleaned[common])common++;
                return common*2+Number(version.split('.').length===cleaned.split('.').length);
            }
            near.sort((a,b)=>proximity(b)-proximity(a));
            for(const number of near.slice(0,5)){
                const button=document.createElement('button');
                button.type='button';
                button.className='btn btn-sm btn-surface';
                button.textContent='V'+number;
                button.onclick=()=>{versions.value=number;versions.onchange();versions.focus();};
                suggestions.append(button);
            }
        }
        suggestions.hidden=!suggestions.childElementCount;
        status.textContent=!active?'':count?count+(count===1?' entry':' entries'):
            suggestions.hidden?'No updates found. Try a shorter search.':'No exact match. Did you mean one of these releases?';
        updateJumps();
    }
    field.closest('.release-search').hidden=false;
    field.oninput=()=>{versions.value='';filter();};
    versions.onchange=()=>{field.value='';filter();};
    reset.onclick=()=>{field.value='';versions.value='';filter();field.focus();};
    window.addEventListener('pageshow',filter);
    filter();
})();

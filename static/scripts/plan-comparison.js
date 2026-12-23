(() => {
    const select = document.querySelector('select[name="plan"]');
    const card = document.getElementById('selected-plan');
    const actions = document.getElementById('selected-plan-actions');
    const choices = new Map(Array.from(document.querySelectorAll('template[data-plan]'),
        template => [template.dataset.plan, template]));
    let pending;
    function update() {
        const template = choices.get(select.value);
        if (!template) return;
        const [pass, controls] = template.content.cloneNode(true).children;
        card.replaceChildren(pass);
        card.classList.remove('plan-fading');
        actions.replaceChildren(...controls.childNodes);
    }
    select.addEventListener('change', () => {
        card.classList.add('plan-fading');
        actions.replaceChildren();
        clearTimeout(pending);
        pending = setTimeout(update, 140);
    });
    const keys=[...choices.keys()];
    function move(delta){
        select.value=keys[(keys.indexOf(select.value)+delta+keys.length)%keys.length];
        select.dispatchEvent(new Event('change'));
    }
    let swipeUntil=0;
    card.onclick=()=>{if(performance.now()>swipeUntil)move(1);};
    card.onkeydown=event=>{
        if(!['Enter',' ','ArrowLeft','ArrowRight'].includes(event.key))return;
        event.preventDefault();move(event.key==='ArrowLeft'?-1:1);
    };
    let touch;
    card.addEventListener('touchstart',event=>{touch=event.touches.length===1?event.touches[0]:null;},{passive:true});
    card.addEventListener('touchend',event=>{
        if(!touch)return;
        const end=event.changedTouches[0],x=end.clientX-touch.clientX,y=end.clientY-touch.clientY;
        touch=null;
        if(Math.abs(x)>45&&Math.abs(x)>1.4*Math.abs(y)){swipeUntil=performance.now()+400;move(x<0?1:-1);}
    },{passive:true});
    select.form.addEventListener('submit', event => {
        event.preventDefault();
        clearTimeout(pending);
        update();
    });
})();

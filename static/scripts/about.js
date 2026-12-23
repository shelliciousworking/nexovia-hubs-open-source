document.querySelectorAll('[data-brand]').forEach(node=>{
    node.innerHTML=window.PortfolioUI.renderSocialIcon(node.dataset.brand);
});

if('IntersectionObserver' in window&&!matchMedia('(prefers-reduced-motion: reduce)').matches){
    const cards=document.querySelectorAll('.about-intro,.about-mission,.about-experiences .card');
    const observer=new IntersectionObserver(entries=>{
        for(const entry of entries)entry.target.classList.toggle('about-in-view',entry.isIntersecting);
    },{threshold:.12});
    for(const card of cards){card.classList.add('about-scroll-card');observer.observe(card);}
}

const strip=document.querySelector('.about-icons-cycling');
if(strip){
    const track=strip.querySelector('.about-icon-track');
    const speed=rate=>track.getAnimations().find(animation=>animation.animationName==='platform-scroll')?.updatePlaybackRate(rate);
    strip.addEventListener('pointerenter',event=>{if(event.pointerType==='mouse')speed(2.5);});
    strip.addEventListener('pointerleave',()=>speed(1));
}

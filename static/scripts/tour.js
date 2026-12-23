(() => {
    const player=document.getElementById('intro-player')
    const buttons=[...document.querySelectorAll('[data-tour-chapter]')]
    const status=document.getElementById('tour-chapter-title')
    const track=player.querySelector('track')
    const hasUpdates=buttons.some(button=>button.dataset.tourChapter==='updates')
    const showcase=document.getElementById('tour-showcase')
    const saved=document.cookie.match(/(?:^|; )ph_theme=(light|dark)(?:;|$)/)?.[1]
    const theme=saved || (matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light')
    const updateVideoUrl='/intro-updates.mp4?theme='+theme
    let current='overview'
    function select(chapter) {
        current=chapter
        for(const button of buttons)button.setAttribute('aria-pressed',String(button.dataset.tourChapter===current))
        const updates=chapter==='updates'
        status.textContent=updates?'Latest features':'Platform introduction'
        player.src=updates?updateVideoUrl:'/intro-video'
        if(showcase)showcase.hidden=updates
        if(updates)track.remove()
        else player.append(track)
        player.play().catch(()=>{ /* The native play control remains available. */ })
    }
    player.addEventListener('ended',()=>{if(hasUpdates&&current==='overview')select('updates')})
    for(const button of buttons)button.onclick=()=>select(button.dataset.tourChapter)
})()


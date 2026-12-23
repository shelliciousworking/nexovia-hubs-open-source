/* Section coordinates are independent of screen width. Titles use the same
   coordinates as their parents so detaching one never changes its position. */
window.NexoviaLayoutGeometry = (() => {
    const width = 960;
    const clamp = (n, low, high) => Math.min(high, Math.max(low, n));
    const overlaps = (a, b) => a.x < b.x+b.w && b.x < a.x+a.w && a.y < b.y+b.h && b.y < a.y+a.h;

    function nearby(origin, occupied, height) {
        const queue = [{x:origin.x, y:origin.y, distance:0}];
        const seen = new Set();
        function enqueue(x, y) {
            const key = x + ',' + y;
            if (x < 0 || y < 0 || x+origin.w > width || y+origin.h > height || seen.has(key)) return;
            seen.add(key);
            queue.push({x, y, distance:(x-origin.x)**2 + (y-origin.y)**2});
        }
        for (let count = 0; queue.length && count < 400; count++) {
            queue.sort((a,b) => a.distance-b.distance);
            const {x,y} = queue.shift();
            const candidate = {...origin,x,y};
            const block = occupied.find(other => overlaps(candidate,other));
            if (!block) return candidate;
            enqueue(block.x+block.w,y);
            enqueue(block.x-origin.w,y);
            enqueue(x,block.y+block.h);
            enqueue(x,block.y-origin.h);
        }
        return null;
    }

    function arrange(initial, change, height, groupTitle = true) {
        const boxes = initial.map(b => ({...b}));
        const active = boxes.find(b => b.id === change.id);
        Object.assign(active,change);
        if (active.x < 0 || active.y < 0 || active.x+active.w > width || active.y+active.h > height) return null;
        if (active.kind === 'title' && groupTitle) {
            const cx=active.x+active.w/2, cy=active.y+active.h/2;
            const parent = !active.overlay && boxes.find(b => ['text','item'].includes(b.kind) && !b.overlay &&
                b.w>=active.w && b.h>=active.h && cx>=b.x && cx<=b.x+b.w && cy>=b.y && cy<=b.y+b.h);
            active.parent = parent ? parent.id : '';
            if (parent) {
                active.x=clamp(active.x,parent.x,parent.x+parent.w-active.w);
                active.y=clamp(active.y,parent.y,parent.y+parent.h-active.h);
            }
        }
        if (active.overlay) {
            for (const b of boxes) if (b.parent===active.id) b.parent='';
        }
        const occupied = [];
        const original = new Map(initial.map(b=>[b.id,b]));
        for (const b of [active,...boxes.filter(b=>b!==active)]) {
            if (b.overlay || b.parent) continue;
            const position = nearby(b,occupied,height);
            if (!position) return null;
            Object.assign(b,position);
            occupied.push(b);
        }
        for (const title of boxes.filter(b=>b.parent)) {
            const parent=boxes.find(b=>b.id===title.parent);
            if (!parent || title.w>parent.w || title.h>parent.h) return null;
            const old=original.get(parent.id);
            title.x=clamp(title.x+parent.x-old.x,parent.x,parent.x+parent.w-title.w);
            title.y=clamp(title.y+parent.y-old.y,parent.y,parent.y+parent.h-title.h);
        }
        return boxes;
    }
    return {width,clamp,arrange,nearby};
})();

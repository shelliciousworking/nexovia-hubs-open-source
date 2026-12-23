(() => {
    'use strict';
    const layouts = {grid:'Gallery grid', triptych:'Three columns', showcase:'Lead photo', custom:'Custom canvas'};
    const imagePath = /^\/media\/image\/[a-f0-9]{40}\.(?:jpe?g|png|gif|webp)$/;
    const maximum = 24;
    const bound = (n,min,max) => Math.round(Math.min(max,Math.max(min,n)));
    const empty = () => ({layout:'grid',width:1200,height:800,photos:[]});

    function arrangement(gallery) {
        const {layout,photos} = gallery;
        if(layout==='custom')return photos;
        const count=photos.length;
        const featured=layout==='showcase' && count>1;
        const columns=Math.min(count,layout==='grid'?Math.ceil(Math.sqrt(count)):3);
        const rows=featured?Math.ceil((count-1)/2):Math.ceil(count/columns);
        return photos.map((photo,i)=>{
            if(featured&&i===0)return {...photo,x:0,y:0,w:60,h:100};
            const index=featured?i-1:i;
            const cols=featured?2:columns, available=featured?40:100, left=featured?60:0;
            const x=left+Math.round(index%cols*available/cols);
            const y=Math.round(Math.floor(index/cols)*100/rows);
            const right=left+Math.round((index%cols+1)*available/cols);
            const bottom=Math.round((Math.floor(index/cols)+1)*100/rows);
            return {...photo,x,y,w:right-x,h:bottom-y};
        });
    }

    function position(element,{x,y,w,h}) {
        element.style.left=x+'%';
        element.style.top=y+'%';
        element.style.width=w+'%';
        element.style.height=h+'%';
    }

    function render(board,gallery,{select,open,active=-1}={}) {
        board.style.aspectRatio=gallery.width+' / '+gallery.height;
        board.style.maxWidth=gallery.width+'px';
        board.replaceChildren();
        arrangement(gallery).forEach((photo,i)=>{
            if(!imagePath.test(photo.src))return;
            const tile=document.createElement('button');
            tile.type='button';
            tile.className='photo-tile';
            tile.dataset.photo=i;
            tile.ariaLabel=photo.alt||'Photo '+(i+1);
            if(select)tile.setAttribute('aria-pressed',String(i===active));
            tile.onclick=()=>select?select(i):open?.(photo.src);
            position(tile,photo);
            const img=document.createElement('img');
            img.src=photo.src;
            img.alt=photo.alt;
            img.loading='lazy';
            img.draggable=false;
            tile.append(img);
            board.append(tile);
        });
    }

    function edit(section,{openModal,esc,upload,canSave,save,showToast}) {
        const gallery=JSON.parse(JSON.stringify(section.photoGallery));
        let active=gallery.photos.length?0:-1;
        let uploading=false;
        const body=openModal({title:'Edit photo gallery',wide:true,bodyHTML:`
            <div class="field"><label>Gallery title<input class="input" data-title maxlength="100" value="${esc(section.title)}"></label></div>
            <label class="toggle-row">Private gallery<input type="checkbox" data-private ${section.private?'checked':''}></label>
            <div class="photo-controls">
                <label>Layout<select class="select" data-layout>${Object.entries(layouts).map(([v,n])=>`<option value="${v}" ${v===gallery.layout?'selected':''}>${n}</option>`).join('')}</select></label>
                <label>Canvas width<input class="input" data-width type="number" min="320" max="1920" value="${gallery.width}"></label>
                <label>Canvas height<input class="input" data-height type="number" min="320" max="1920" value="${gallery.height}"></label>
            </div>
            <p data-hint>In Custom canvas, drag a photo to move it. Use the controls below to resize it.</p>
            <div class="photo-canvas" data-canvas aria-label="Gallery preview"></div>
            <label>Upload photos<input type="file" data-upload accept="image/jpeg,image/png,image/webp,image/gif" multiple></label>
            <p data-status role="status"></p>
            <fieldset data-tile-settings hidden>
                <legend>Selected photo</legend>
                <label>Image description<input class="input" data-alt maxlength="200"></label>
                <div class="photo-controls" data-coordinates>
                    ${[['x','Left'],['y','Top'],['w','Width'],['h','Height']].map(([key,label])=>`<label>${label} (%)<input class="input" type="number" min="0" max="100" step="1" data-geometry="${key}"></label>`).join('')}
                </div>
                <div class="photo-controls">
                    <button class="btn btn-surface" type="button" data-prev>Move earlier</button>
                    <button class="btn btn-surface" type="button" data-next>Move later</button>
                    <button class="btn btn-danger" type="button" data-remove>Remove photo</button>
                </div>
            </fieldset>`,onSave:()=>{
                if(!canSave())return false;
                if(uploading){showToast('Wait for your photos to finish uploading.');return false;}
                const title=body.querySelector('[data-title]').value.trim();
                if(!title||!resizeCanvas()){showToast('Enter a title and canvas dimensions from 320 to 1920 pixels.');return false;}
                section.title=title;
                section.private=body.querySelector('[data-private]').checked;
                section.photoGallery=gallery;
                save();
            }});
        const find=name=>body.querySelector('[data-'+name+']');
        const board=find('canvas'), picker=find('upload'), status=find('status');
        const geometry=[...body.querySelectorAll('[data-geometry]')];

        function resizeCanvas() {
            const width=Number(find('width').value),height=Number(find('height').value);
            if(![width,height].every(n=>Number.isInteger(n)&&n>=320&&n<=1920))return false;
            Object.assign(gallery,{width,height});
            return true;
        }

        function select(i,keepFocus=false) {
            active=i;
            draw();
            if(keepFocus)board.querySelector('[data-photo="'+i+'"]')?.focus({preventScroll:true});
        }

        function syncFields() {
            const photo=gallery.photos[active];
            find('tile-settings').hidden=!photo;
            picker.disabled=uploading||gallery.photos.length>=maximum;
            if(!photo)return;
            find('alt').value=photo.alt;
            find('coordinates').hidden=gallery.layout!=='custom';
            find('prev').disabled=active===0;
            find('next').disabled=active===gallery.photos.length-1;
            geometry.forEach(input=>{input.value=photo[input.dataset.geometry];});
        }

        function changeGeometry(photo,key,value) {
            if(key==='x')photo.x=bound(value,0,100-photo.w);
            if(key==='y')photo.y=bound(value,0,100-photo.h);
            if(key==='w')photo.w=bound(value,4,100-photo.x);
            if(key==='h')photo.h=bound(value,4,100-photo.y);
        }

        function draw() {
            board.dataset.editLayout=gallery.layout;
            render(board,gallery,{active,select:i=>select(i,true)});
            syncFields();
        }

        find('layout').onchange=event=>{
            if(event.target.value==='custom')gallery.photos=arrangement(gallery);
            gallery.layout=event.target.value;
            draw();
        };
        for(const key of ['width','height'])find(key).oninput=()=>{
            if(resizeCanvas()){
                board.style.aspectRatio=gallery.width+' / '+gallery.height;
                board.style.maxWidth=gallery.width+'px';
            }
        };
        find('alt').oninput=event=>{
            gallery.photos[active].alt=event.target.value;
            board.querySelector('[data-photo="'+active+'"]')?.setAttribute('aria-label',event.target.value||'Photo '+(active+1));
        };
        geometry.forEach(input=>input.onchange=()=>{
            const photo=gallery.photos[active];
            changeGeometry(photo,input.dataset.geometry,Number(input.value));
            position(board.querySelector('[data-photo="'+active+'"]'),photo);
            geometry.forEach(field=>{field.value=photo[field.dataset.geometry];});
        });
        function move(step) {
            const to=active+step;
            if(to<0||to>=gallery.photos.length)return;
            board.dataset.editorDirty='1';
            const [photo]=gallery.photos.splice(active,1);
            gallery.photos.splice(to,0,photo);
            select(to);
        }
        find('prev').onclick=()=>move(-1);
        find('next').onclick=()=>move(1);
        find('remove').onclick=()=>{
            board.dataset.editorDirty='1';
            gallery.photos.splice(active,1);
            select(Math.min(active,gallery.photos.length-1));
        };

        picker.onchange=async()=>{
            const chosen=[...picker.files];
            const files=chosen.slice(0,maximum-gallery.photos.length);
            const skipped=chosen.length-files.length;
            picker.value='';
            if(!files.length||!canSave())return;
            uploading=true;
            syncFields();
            let failed=0,added=0;
            try {
                for(const file of files){
                    if(!picker.isConnected||!canSave())break;
                    status.textContent=`Uploading photo ${added+failed+1} of ${files.length}…`;
                    try {
                        if(!/\.(?:jpe?g|png|gif|webp)$/i.test(file.name))throw Error('Choose a photo file.');
                        const result=await upload(file);
                        if(!imagePath.test(result?.data))throw Error('Unsupported photo.');
                        const offset=gallery.photos.length%8*4;
                        gallery.photos.push({src:result.data,alt:'',x:offset,y:offset,w:45,h:45});
                        active=gallery.photos.length-1;
                        added++;
                    } catch { failed++; }
                }
            } finally {
                uploading=false;
                status.textContent=`${added} added${failed?` · ${failed} failed`:''}${skipped?` · ${skipped} skipped (gallery limit)`:''} · ${gallery.photos.length}/${maximum} photos`;
                draw();
            }
        };

        board.addEventListener('pointerdown',event=>{
            const tile=event.target.closest('[data-photo]');
            if(!tile||gallery.layout!=='custom'||event.button!==0)return;
            const i=Number(tile.dataset.photo),photo=gallery.photos[i];
            const origin={x:event.clientX,y:event.clientY,left:photo.x,top:photo.y};
            const rect=board.getBoundingClientRect();
            const pointer=event.pointerId;
            let dragged=false;
            tile.setPointerCapture(pointer);
            const drag=e=>{
                if(e.pointerId!==pointer)return;
                const dx=e.clientX-origin.x,dy=e.clientY-origin.y;
                if(!dragged&&Math.hypot(dx,dy)<4)return;
                dragged=true;
                changeGeometry(photo,'x',origin.left+dx/rect.width*100);
                changeGeometry(photo,'y',origin.top+dy/rect.height*100);
                position(tile,photo);
                board.dataset.editorDirty='1';
            };
            const stop=()=>{
                tile.removeEventListener('pointermove',drag);
                tile.removeEventListener('lostpointercapture',stop);
                if(dragged)select(i,true);
            };
            tile.addEventListener('pointermove',drag);
            tile.addEventListener('lostpointercapture',stop);
        });
        draw();
    }

    window.NexoviaPhotos=Object.freeze({empty,render,edit});
})();

/* Layout owns placement only. Native modules keep their own renderers and handlers. */
window.NexoviaSectionLayout = (() => {
    const {width, clamp, nearby, arrange} = window.NexoviaLayoutGeometry;
    const uid = () => Array.from(crypto.getRandomValues(new Uint8Array(12)), n=>n.toString(16).padStart(2,'0')).join('');
    let endGesture;
    const arranging=new WeakMap();
    const isText = b => ['text','title','item'].includes(b.kind);
    const isModule = b => ['module','project','import'].includes(b.kind);
    const canJoin = b => isModule(b) && (b.kind!=='import'||['rectangle','g1','g2'].includes(b.shape));
    function joinedCorners(box,neighbors){
        const {x,y,w,h}=box;
        const left=neighbors.filter(n=>n.x+n.w===x);
        const right=neighbors.filter(n=>n.x===x+w);
        const top=neighbors.filter(n=>n.y+n.h===y);
        const bottom=neighbors.filter(n=>n.y===y+h);
        const starts=(a,key,size,start)=>a.some(n=>n[key]<=start&&n[key]+n[size]>start);
        const ends=(a,key,size,end)=>a.some(n=>n[key]<end&&n[key]+n[size]>=end);
        return [
            starts(left,'y','h',y)||starts(top,'x','w',x),
            starts(right,'y','h',y)||ends(top,'x','w',x+w),
            ends(right,'y','h',y+h)||ends(bottom,'x','w',x+w),
            ends(left,'y','h',y+h)||starts(bottom,'x','w',x)
        ];
    }
    const element = (tag, cls, text) => {
        const node=document.createElement(tag);
        if(cls) node.className=cls;
        if(text!==undefined) node.textContent=text;
        return node;
    };
    function button(label, fn, cls='btn btn-surface btn-sm') {
        const b=element('button',cls+' experimental-control',label);
        b.type='button';
        b.onclick=fn;
        return b;
    }
    function layoutModal(api,options) {
        const body=api.openModal(options);
        document.getElementById('modal-save-btn')?.classList.add('experimental-control');
        return body;
    }
    function controls(host, api) {
        endGesture?.();
        host.replaceChildren();
        host.hidden=!api.editable();
        if(host.hidden) return;
        const p=api.portfolio;
        const enabled=p.sectionLayout?.enabled===true;
        host.append(button(enabled?'Restore standard layout':'Try custom layout',()=>{
            if(!api.editable()) return;
            p.sectionLayout ??= {enabled:false,snap:true,sections:{}};
            arranging.delete(p);
            p.sectionLayout.enabled=!enabled;
            api.commit();
        }));
        host.append(element('small','',enabled?'Experimental · Layouts are saved when you switch back.':'Experimental · Still being optimized.'));
        if(enabled) {
            const snap=element('input');
            snap.type='checkbox';
            snap.checked=p.sectionLayout.snap;
            snap.onchange=()=>{if(api.editable()){p.sectionLayout.snap=snap.checked;api.save();}};
            const label=element('label','layout-snap');
            label.append(snap,' Snap to grid');
            host.append(label);
        }
    }

    function nativeParts(native, key, portfolio, createIds) {
        if(['projects','archive'].includes(key)) {
            const cards=[...native.querySelectorAll('.project-card')];
            return cards.map(node=>({kind:'project',ref:node.querySelector('[data-focus-proj]').dataset.focusProj,node}));
        }
        const grid=native.querySelector('.custom-item-grid');
        const section=portfolio.customSections?.find(s=>s.id===key);
        if(grid && section) {
            return [...grid.children].map((node,i)=>{
                const item=section.items[i];
                if(createIds && !item.layoutId) item.layoutId=uid();
                return {kind:'item',ref:item.layoutId,node,item};
            });
        }
        return [{kind:'module',node:native}];
    }

    function seed(board, parts) {
        let y=Math.max(0,...board.boxes.map(b=>b.y+b.h+16));
        for(const part of parts.slice(0,100-board.boxes.length)) {
            const h=clamp(Math.ceil((part.node.getBoundingClientRect().height+50)/16)*16,isModule(part)?224:128,1600);
            if(y+h>16000) break;
            board.boxes.push({id:uid(),kind:part.kind,...(part.ref?{ref:part.ref}:{}),x:0,y,w:width,h,overlay:false,
                ...(part.kind==='item'?{size:16,align:'left',valign:'center',color:''}:{})});
            y+=h+16;
        }
        board.height=clamp(Math.max(board.height,y+240),480,16000);
    }

    // Store plain text and non-overlapping UTF-16 ranges, never author HTML.
    function styledText(target,text,marks=[]){
        target.replaceChildren();
        let cursor=0;
        for(const [start,end,mask] of marks){
            if(start<cursor || end>text.length) continue;
            target.append(text.slice(cursor,start));
            const span=element('span','',text.slice(start,end));
            if(mask&1)span.style.fontWeight='bold';
            if(mask&2)span.style.fontStyle='italic';
            if(mask&4)span.style.textDecoration='underline';
            target.append(span);cursor=end;
        }
        target.append(text.slice(cursor));
    }
    function formatEditor(body,b){
        const field=body.querySelector('[data-copy]');
        const preview=body.querySelector('[data-sample]');
        const status=body.querySelector('[data-format-note]');
        let text=field.value,styles=new Array(text.length).fill(0);
        for(const [start,end,mask] of b.marks||[])styles.fill(mask,start,end);
        function runs(){
            const result=[];
            for(let i=0;i<styles.length;){
                const start=i,mask=styles[i++];
                while(i<styles.length && styles[i]===mask)i++;
                if(mask)result.push([start,i,mask]);
            }
            return result;
        }
        function show(){
            const marks=runs();
            status.textContent=marks.length>128?'Use fewer than 129 styled runs.':'Select words, then choose a style.';
            styledText(preview,text,marks.slice(0,128));
            preview.hidden=!marks.length;
        }
        field.addEventListener('input',()=>{
            const value=field.value;
            let start=0,tail=0;
            while(start<Math.min(value.length,text.length)&&value[start]===text[start])start++;
            while(tail<Math.min(value.length,text.length)-start && value[value.length-tail-1]===text[text.length-tail-1])tail++;
            const inherited=start&&styles[start-1]===styles[text.length-tail]?styles[start-1]:0;
            styles=styles.slice(0,start).concat(new Array(value.length-start-tail).fill(inherited),styles.slice(text.length-tail));
            text=value;show();
        });
        function toggle(mask){
            const a=field.selectionStart,z=field.selectionEnd;
            if(a===z){status.textContent='Select some text first.';field.focus();return;}
            const clear=styles.slice(a,z).every(v=>v&mask);
            for(let i=a;i<z;i++)styles[i]=clear?styles[i]&~mask:styles[i]|mask;
            field.dataset.editorDirty='1';
            show();field.focus();field.setSelectionRange(a,z);
        }
        for(const [name,mask] of [['Bold',1],['Italic',2],['Underline',4]]){
            const tool=button(name,()=>toggle(mask));
            tool.onmousedown=e=>e.preventDefault();
            body.querySelector('[data-format]').append(tool);
        }
        field.addEventListener('keydown',e=>{
            const mask=({b:1,i:2,u:4})[e.key.toLowerCase()];
            if(mask&&(e.ctrlKey||e.metaKey)){e.preventDefault();toggle(mask);}
        });
        show();
        return runs;
    }
    function textStyle(node,b,itemText) {
        node.classList.toggle('layout-clear',!!b.clearBox);
        node.dataset.shape=b.shape||'rectangle';
        node.style.textAlign=b.align;
        node.style.justifyContent=b.valign==='start'?'flex-start':b.valign==='end'?'flex-end':'center';
        node.style.backgroundColor=b.color;
        const image=/^\/media\/image\/[a-f0-9]{40}\.(?:jpg|jpeg|png|webp|gif)$/.test(b.backgroundImage||'');
        node.style.backgroundImage=image?`linear-gradient(#0009,#0009),url("${b.backgroundImage}")`:'';
        node.style.color=image?'#fff':b.color?window.PortfolioUI.colorContrast(b.color).ink:'';
        const target=b.kind==='item'?node.querySelector('article p,article pre code'):node.firstChild;
        if(target)styledText(target,b.kind==='item'?itemText??target.textContent:b.text,b.marks);
        node.style.fontSize=b.size+'px';
    }
    function fits(node) {
        const inner=node.firstChild;
        const css=getComputedStyle(node);
        return inner.offsetHeight<=node.clientHeight-parseFloat(css.paddingTop)-parseFloat(css.paddingBottom)+1 && inner.scrollWidth<=node.clientWidth-parseFloat(css.paddingLeft)-parseFloat(css.paddingRight)+1;
    }
    function fit(node,b) {
        if(!node.clientWidth) return;
        let low=12, high=b.size;
        node.style.fontSize=high+'px';
        if(!fits(node)) {
            while(low<high) {
                const mid=Math.ceil((low+high)/2);
                node.style.fontSize=mid+'px';
                if(fits(node)) low=mid;
                else high=mid-1;
            }
            node.style.fontSize=low+'px';
        }
        node.classList.toggle('layout-text-overflow',!fits(node));
    }
    function pointInside(r,x,y) {return x>=r.left && x<=r.right && y>=r.top && y<=r.bottom;}
    function showTrash() {
        const side=document.getElementById('sidebar').getBoundingClientRect();
        const trash=element('div','layout-trash');
        trash.innerHTML=window.PortfolioUI.workspaceIcon('trash');
        trash.append('Drop to delete');
        if(side.right>80 && side.left>=-2 && side.width>0) {
            Object.assign(trash.style,{left:side.left+'px',top:side.top+'px',width:side.width+'px',height:side.height+'px',bottom:'auto'});
        }
        document.body.append(trash);
        return trash;
    }

    function mount(section,native,key,api) {
        const layout=api.portfolio.sectionLayout;
        if(!layout?.enabled || key==='community') return;
        const editable=api.editable() && arranging.get(api.portfolio)===key;
        let board=layout.sections[key];
        if(!board) {
            if(api.editable()) section.append(button('Arrange section',()=>{
                if(!api.editable()) return;
                const current=new Set(api.portfolio.sectionOrder);
                for(const k of Object.keys(layout.sections)) if(!current.has(k)) delete layout.sections[k];
                arranging.set(api.portfolio,key);
                board={height:640,boxes:[]};
                seed(board,nativeParts(native,key,api.portfolio,true));
                layout.sections[key]=board;
                api.commit();
            }));
            return;
        }
        const whole=board.boxes.some(b=>b.kind==='module');
        const parts=whole?[{kind:'module',node:native}]:nativeParts(native,key,api.portfolio,false);
        const items=api.portfolio.customSections?.find(s=>s.id===key)?.items || [];
        const tools=element('div','layout-tools');
        const stage=element('div','layout-stage');
        stage.classList.toggle('editing',editable);
        stage.setAttribute('aria-label',api.label+' layout');

        section.prepend(stage);
        if(!editable && api.editable()) tools.append(button('Arrange section',()=>{arranging.set(api.portfolio,key);api.redraw();}));
        if(tools.childElementCount || editable) section.prepend(tools);
        const nodes=new Map();
        function arrangeVisible(initial,next,groupTitle=true) {
            const visible=initial.filter(b=>nodes.has(b.id)).map(b=>b.parent && !nodes.has(b.parent)?{...b,parent:''}:b);
            const positions=arrange(visible,next,board.height,groupTitle);
            if(!positions) return null;
            const byId=new Map(positions.map(b=>[b.id,b]));
            return initial.map(b=>byId.get(b.id)||b);
        }
        function draw(boxes) {
            const modules=boxes.filter(b=>nodes.has(b.id)&&canJoin(b));
            for(const b of boxes) {
                const node=nodes.get(b.id);
                if(!node) continue;
                node.firstElementChild.style.transform=b.flipX||b.flipY?'scale('+(b.flipX?-1:1)+','+(b.flipY?-1:1)+')':'';
                node.style.left=b.x/width*100+'%';
                node.style.top=b.y+'px';
                node.style.width=b.w/width*100+'%';
                node.style.height=b.h+'px';
                node.style.zIndex=b.kind==='title'?'3':b.overlay?'2':'1';
                node.classList.toggle('grouped-title',Boolean(b.parent));
                if(canJoin(b)){
                    const frame=node.firstElementChild;
                    frame.dataset.cornerStyle=b.corners||(b.shape==='g2'?'g2':'g1');
                    const radius=frame.dataset.cornerStyle==='g2'?'24px':'16px';
                    const neighbors=b.joinCorners===true?modules.filter(other=>other!==b && other.joinCorners===true):[];
                    const joins=joinedCorners(b,neighbors);
                    if(b.flipX)joins.splice(0,4,joins[1],joins[0],joins[3],joins[2]);
                    if(b.flipY)joins.reverse();
                    frame.style.borderRadius=joins.map(square=>square?'0':radius).join(' ');
                }
                if(b.kind==='title' && !b.color) {
                    const parent=b.parent && boxes.find(other=>other.id===b.parent);
                    node.style.color=parent?.backgroundImage?'#fff':parent?.color?window.PortfolioUI.colorContrast(parent.color).ink:'';
                }
            }
        }
        function remove(b,fromModal=false) {
            const message=b.kind==='item'?'Delete this original text item and its contents?':'Delete this '+b.kind+' from the custom layout?';
            if(!api.editable() || !section.isConnected || !confirm(message)) return;
            if(b.kind==='item') {
                const index=items.findIndex(i=>i.layoutId===b.ref);
                if(index>=0) items.splice(index,1);
            }
            if(fromModal) api.closeModal();
            board.boxes=board.boxes.filter(other=>other.id!==b.id);
            for(const child of board.boxes) if(child.parent===b.id) child.parent='';
            api.commit();
        }
        function configure(b) {
            const text=isText(b);
            const item=b.kind==='item'?items.find(i=>i.layoutId===b.ref):null;
            let background=b.backgroundImage||'';
            let backgroundBusy=false,readMarks;
            const initial=board.boxes;
            const body=layoutModal(api,{title:text?'Edit '+b.kind:'Module placement',bodyHTML:
                (text?'<label>Text<textarea class="textarea" data-copy maxlength="4000" rows="3"></textarea></label>'+
                '<div class="layout-fields" data-format></div><small data-format-note role="status"></small><div class="layout-sample" data-sample hidden></div>'+
                '<div class="layout-fields"><label>Font size (px)<input class="input" type="number" min="12" max="96" data-size></label>'+
                '<label>Shape<select class="select" data-shape-choice><option value="rectangle">Rectangle</option><option value="g1">Rounded corners (G1)</option><option value="g2">Continuous corners (G2)</option><option value="circle">Circle</option><option value="triangle">Triangle</option><option value="hexagon">Hexagon</option></select></label>'+
                '<label>Horizontal<select class="select" data-align><option>left</option><option>center</option><option>right</option></select></label>'+
                '<label>Vertical<select class="select" data-valign><option value="start">Top</option><option value="center">Middle</option><option value="end">Bottom</option></select></label></div>'+
                '<label class="toggle-row">Text only · hide the box<input type="checkbox" data-clear-box></label>'+
                '<details><summary>Background &amp; image</summary><div class="layout-fields">'+
                '<label>Background<input type="color" data-color></label><label><input type="checkbox" data-theme> Use theme color</label>'+
                '<label>Background image<input type="file" data-background accept="image/jpeg,image/png,image/webp,image/gif"></label>'+
                '<button type="button" class="btn btn-surface experimental-control" data-clear-background>Remove image</button><small data-background-status role="status"></small>'+
                '</div></details>':'')+
                (canJoin(b)?'<label>Module corners<select class="select" data-module-corners><option value="g1">Rounded (G1)</option><option value="g2">Continuous (G2)</option></select></label>'+
                '<label class="toggle-row">Join corners with neighboring modules<input type="checkbox" data-join-corners></label>'+
                '<small>Enable this on both modules, then align their edges so they touch.</small>':'')+
                (b.kind==='project'?'':'<label class="toggle-row">Allow overlap<input type="checkbox" data-overlay></label>')+
                '<p data-error role="status"></p>'+(text||b.kind==='import'?'<button type="button" class="btn btn-surface experimental-control" data-remove>Remove box</button>':''),
                onSave:()=>{
                    if(!api.editable() || !section.isConnected || backgroundBusy || initial!==board.boxes){
                        body.querySelector('[data-error]').textContent=backgroundBusy?'Wait for the upload to finish.':'Layout changed. Reopen this box.';return false;
                    }
                    const next={...b,overlay:body.querySelector('[data-overlay]')?.checked ?? b.overlay};
                    if(canJoin(b)){
                        next.corners=body.querySelector('[data-module-corners]').value;
                        next.joinCorners=body.querySelector('[data-join-corners]').checked;
                    }
                    if(next.overlay && next.kind==='title') next.parent='';
                    if(text) {
                        if(background)next.backgroundImage=background;else delete next.backgroundImage;
                        Object.assign(next,{shape:body.querySelector('[data-shape-choice]').value,text:body.querySelector('[data-copy]').value,size:body.querySelector('[data-size]').valueAsNumber,
                            align:body.querySelector('[data-align]').value,valign:body.querySelector('[data-valign]').value,
                            color:body.querySelector('[data-theme]').checked?'':body.querySelector('[data-color]').value});
                        const preview=nodes.get(b.id).querySelector('.layout-copy');
                        if(!Number.isInteger(next.size)||next.size<12||next.size>96) {
                            body.querySelector('[data-error]').textContent='Choose a font size from 12 to 96 px.';return false;
                        }
                        if(/<\s*\/?\s*(script|iframe|object|embed|svg|math|base|meta|applet|link|style)\b|<[^<>]{0,4096}?\bon[a-z]{2,40}\s*=|^\s*(javascript|vbscript|file|data|blob):/i.test(next.text)){
                            body.querySelector('[data-error]').textContent='Use plain text without embedded scripts, active markup or unsupported links.';
                            return false;
                        }
                        const marks=readMarks();
                        if(marks.length>128 || (next.text!==(item?item.text:b.text) && window.PortfolioDiscovery?.blockedQuery(next.text))){
                            body.querySelector('[data-error]').textContent=marks.length>128?'Reduce the number of style changes.':'This text contains restricted words. Please revise it.';
                            return false;
                        }
                        if(marks.length)next.marks=marks;else delete next.marks;
                        if(body.querySelector('[data-clear-box]').checked) next.clearBox=true;else delete next.clearBox;
                        textStyle(preview,next,next.text);
                        const ok=fits(preview);
                        textStyle(preview,b,item?.text);fit(preview,b);
                        if(!ok){body.querySelector('[data-error]').textContent='This text does not fit. Enlarge the box or choose a smaller size.';return false;}
                    }
                    const newText=next.text;
                    if(item) delete next.text;
                    const result=b.kind==='project'?board.boxes.map(box=>box.id===b.id?next:box):arrangeVisible(board.boxes,next,false);
                    if(!result){body.querySelector('[data-error]').textContent='Move this box into free space first.';return false;}
                    if(item) item.text=newText;
                    board.boxes=result;api.commit();
                }});
            const overlay=body.querySelector('[data-overlay]');
            if(overlay)overlay.checked=b.overlay;
            if(canJoin(b)){
                body.querySelector('[data-module-corners]').value=b.corners||(b.shape==='g2'?'g2':'g1');
                body.querySelector('[data-join-corners]').checked=b.joinCorners===true;
            }
            const removeButton=body.querySelector('[data-remove]');
            if(removeButton)removeButton.onclick=()=>remove(b,true);
            if(text) {
                for(const [field,val] of Object.entries({copy:item?item.text:b.text,size:b.size,align:b.align,valign:b.valign,color:b.color||'#ffffff'}))
                    body.querySelector('[data-'+field+']').value=val;
                body.querySelector('[data-shape-choice]').value=b.shape||'rectangle';
                if(item) body.querySelector('[data-copy]').maxLength=20000;
                body.querySelector('[data-clear-box]').checked=!!b.clearBox;
                readMarks=formatEditor(body,b);
                const choose=body.querySelector('[data-background]');
                const clear=body.querySelector('[data-clear-background]');
                const status=body.querySelector('[data-background-status]');
                const update=()=>{clear.disabled=!background||backgroundBusy;status.textContent=background?'Background image selected. Save to apply.':'';};
                update();
                clear.onclick=()=>{background='';choose.value='';update();};
                choose.onchange=async()=>{
                    const file=choose.files[0];
                    if(!file||!api.editable())return;
                    if(!['image/jpeg','image/png','image/webp','image/gif'].includes(file.type)){
                        status.textContent='Choose a JPEG, PNG, WebP or GIF image.';choose.value='';return;
                    }
                    backgroundBusy=true;choose.disabled=true;clear.disabled=true;
                    status.textContent='Uploading image…';
                    try{
                        const media=await api.uploadImage(file);
                        if(media?.kind!=='image')throw Error('Choose an image.');
                        background=media.data;
                        backgroundBusy=false;update();
                    }catch(error){status.textContent=error.message||'Upload failed.';}
                    finally{backgroundBusy=false;choose.disabled=false;clear.disabled=!background;}
                };
                body.querySelector('[data-theme]').checked=!b.color;
                body.querySelector('[data-color]').oninput=()=>{body.querySelector('[data-theme]').checked=false;};
            }
        }
        function importModule(existing=null){
            const initial=board.boxes;
            const modules=()=> (api.portfolio.customSections||[]).filter(s=>s.id!==key && api.visible.includes(s.id) &&
                !initial.some(b=>b!==existing&&b.kind==='import'&&[b.ref,b.secondRef].includes(s.id)));
            const choices=modules();
            let refs=[existing?.ref,existing?.secondRef].filter(id=>choices.some(s=>s.id===id));
            let dragged=null,target=0;
            const body=layoutModal(api,{title:'Insert module',saveLabel:existing?'Apply':'Add to layout',
                bodyHTML:'<p>Click a module or drag it to the frame. Leave it empty to place a placeholder.</p>'+
                    '<div class="layout-library"></div><div class="layout-slots"></div>'+
                    '<label class="toggle-row">Combine two modules · Experimental<input type="checkbox" data-pair></label>'+
                    '<label>Frame shape<select class="select" data-outline></select></label>'+
                    '<p data-problem role="alert"></p>'+
                    (existing?'<button type="button" class="btn btn-danger btn-sm" data-delete-frame>Remove frame</button>':''),
                onSave:()=>{
                    if(!api.editable()||!section.isConnected||board.boxes!==initial||layout.sections[key]!==board)
                        return fail('Layout changed. Reopen this panel.');
                    const ids=refs.filter(Boolean);
                    if(pair.checked && ids.length!==2)return fail('Choose two different modules or turn off Combine.');
                    if(ids.some(id=>!modules().some(s=>s.id===id)))return fail('A module is unavailable. Reopen this panel.');
                    const source={ref:ids[0]||'',shape:outline.value};
                    if(ids.length===2)source.secondRef=ids[1];
                    if(!existing)return add('import',source);
                    const next={...existing,...source};
                    if(!source.secondRef)delete next.secondRef;
                    board.boxes=initial.map(box=>box===existing?next:box);
                    api.commit();
                }});
            const outline=body.querySelector('[data-outline]'),pair=body.querySelector('[data-pair]');
            const slots=body.querySelector('.layout-slots'),library=body.querySelector('.layout-library');
            const problem=body.querySelector('[data-problem]');
            const fail=msg=>{problem.textContent=msg;return false;};
            for(const shape of ['rectangle','g1','g2','circle','triangle','hexagon'])outline.add(new Option(shape,shape));
            outline.value=existing?.shape||'g2';
            pair.checked=refs.length===2;
            if(existing)body.querySelector('[data-delete-frame]').onclick=()=>remove(existing,true);
            function choose(s,index){
                if(!choices.includes(s))return;
                if(refs.some((id,i)=>i!==index&&id===s.id))return fail('This module is already in the frame.');
                refs[index]=s.id;target=pair.checked?1-index:0;
                slots.dataset.editorDirty='1';
                problem.textContent='';render();
            }
            function preview(slot,s){
                const excerpt=s?.items?.find(i=>i.text)?.text;
                slot.replaceChildren(element('strong','',s?.title||'Insert module'));
                if(s)slot.append(element('small','', (s.private?'Private · ':'')+(excerpt?.slice(0,100)||'Module preview')));
            }
            function render(){
                slots.replaceChildren();
                for(let i=0;i<(pair.checked?2:1);i++){
                    const current=choices.find(s=>s.id===refs[i]);
                    const cell=element('div','layout-cell');
                    const slot=button('',()=>{target=i;render();},'layout-drop');
                    slot.setAttribute('aria-pressed',String(i===target));
                    preview(slot,current);
                    slot.ondragover=e=>{
                        if(!dragged)return;
                        e.preventDefault();e.dataTransfer.dropEffect='copy';
                        if(!slot.classList.contains('receiving')){slot.classList.add('receiving');preview(slot,dragged);}
                    };
                    slot.ondragleave=e=>{
                        if(!slot.contains(e.relatedTarget)){slot.classList.remove('receiving');preview(slot,current);}
                    };
                    slot.ondrop=e=>{e.preventDefault();choose(dragged,i);};
                    cell.append(slot);
                    if(current)cell.append(button('Clear',()=>{refs[i]='';target=i;slots.dataset.editorDirty='1';render();}));
                    slots.append(cell);
                }
            }
            pair.onchange=()=>{target=pair.checked&&refs[0]?1:0;if(!pair.checked)refs=refs.filter(Boolean).slice(0,1);render();};
            for(const s of choices){
                const option=button(s.title+(s.private?' · Private':''),()=>choose(s,target));
                option.draggable=true;
                option.ondragstart=e=>{dragged=s;e.dataTransfer.setData('text/plain','Module');e.dataTransfer.effectAllowed='copy';};
                option.ondragend=()=>{dragged=null;render();};
                library.append(option);
            }
            if(!choices.length)library.textContent='Add a visible custom module in another section to fill this frame.';
            render();
        }
        function add(kind,source) {
            if(!api.editable()) return;
            if(board.boxes.length>=100) return api.notice('This section has reached 100 boxes.');
            const fresh=kind==='import'?{id:uid(),kind,...source,x:0,y:0,w:640,h:224,overlay:false}:{id:uid(),kind,text:kind==='title'?'Title':'Your text',size:kind==='title'?24:16,
                align:'left',valign:'center',color:'',x:0,y:0,w:kind==='title'?240:480,h:kind==='title'?96:176,overlay:false};
            if(kind==='title') fresh.parent='';
            if(kind==='shape')Object.assign(fresh,{kind:'text',shape:'g2',text:''});
            if(kind==='import')fresh.w=Math.max(fresh.w,minimumSize(fresh).minW);
            const occupied=board.boxes.filter(b=>nodes.has(b.id) && !b.overlay && !b.parent);
            const position=nearby(fresh,occupied,board.height);
            if(!position){api.notice('Increase the section height to make room.');return false;}
            board.boxes.push(position);
            api.commit();
        }
        function minimumSize(b) {
            const minW=isModule(b)?Math.min(width,Math.ceil(320*width/(stage.clientWidth||320))):80;
            const controls=b.kind==='project'?nodes.get(b.id)?.querySelectorAll('.project-card-heading,.project-card-actions,.progress-wrap'):[];
            const controlsHeight=Array.from(controls||[]).reduce((sum,el)=>sum+el.offsetHeight,0);
            const minH=isModule(b)?Math.min(board.height,Math.max(224,controlsHeight+48)):48;
            return {minW,minH};
        }
        function geometry(b,action,dx,dy) {
            const step=layout.snap?16:1;
            const round=n=>Math.round(n/step)*step;
            if(action==='move') return {...b,x:clamp(round(b.x+dx),0,width-b.w),y:clamp(round(b.y+dy),0,board.height-b.h)};
            const {minW,minH}=minimumSize(b);
            const w=clamp(round(b.w+dx),minW,width);
            const h=clamp(round(b.h+dy),minH,board.height);
            return {...b,x:Math.min(b.x,width-w),y:Math.min(b.y,board.height-h),w,h};
        }
        function resizedTextFits(b, next, action) {
            if(action!=='resize' || !isText(b)) return true;
            const source=nodes.get(b.id).querySelector('.layout-copy');
            const probe=source.cloneNode(true);
            const frame=element('div','layout-box');
            Object.assign(frame.style,{visibility:'hidden',pointerEvents:'none',transition:'none',width:(stage.clientWidth*next.w/width)+'px',height:next.h+'px'});
            probe.style.fontSize='12px';
            frame.append(probe);stage.append(frame);
            const ok=fits(probe);
            frame.remove();
            return ok;
        }
        // Keep placement history local to this mounted draft. Never roll back content.
        const past=[],future=[];
        const undo=button('Undo',()=>restore(past,future));
        const redo=button('Redo',()=>restore(future,past));
        const readout=element('span','layout-measure','');
        function refreshHistory(){
            undo.disabled=!past.length;redo.disabled=!future.length;
        }
        function restore(from,to){
            if(!api.editable()||!section.isConnected||endGesture||!from.length)return;
            to.push(board.boxes);board.boxes=from.pop();readout.textContent="";
            draw(board.boxes);refreshHistory();api.save();
        }
        function place(next){
            if(!next||JSON.stringify(next)===JSON.stringify(board.boxes))return;
            past.push(board.boxes);if(past.length>30)past.shift();
            future.length=0;board.boxes=next;
            draw(next);refreshHistory();api.save();
        }
        function measure(box){
            readout.textContent='X '+box.x+'   Y '+box.y+'   ·   '+box.w+' × '+box.h;
            stage.classList.toggle('guide-x',2*box.x+box.w===width);
            stage.classList.toggle('guide-y',2*box.y+box.h===board.height);
        }
        let selectedBox;
        function precision() {
            if(!api.editable() || endGesture || !section.isConnected) return;
            const initial=board.boxes;
            const visible=initial.filter(b=>nodes.has(b.id));
            if(!visible.length) return api.notice('Place a box first.');
            const fields=[['x','X (left)'],['y','Y (top)'],['w','Width'],['h','Height']];
            const body=layoutModal(api,{
                title:'Precise placement',saveLabel:'Apply',
                bodyHTML:'<div class="layout-precision"><label>Box<select class="input"></select></label>'+
                    '<p>Measure from the top left. The canvas is '+width+' units wide and '+board.height+' px tall. Typed values skip grid snapping. Nearby boxes may move.</p>'+
                    '<div class="layout-coordinates">'+fields.map(([name,label])=>
                        '<label>'+label+'<input class="input" type="number" inputmode="decimal" step="1" required data-axis="'+name+'"></label>').join('')+
                    '</div><p data-minimum></p><p role="alert"></p></div>',
                onSave:()=>{
                    if(!api.editable() || !section.isConnected || endGesture || board.boxes!==initial || layout.sections[key]!==board)
                        return fail('Layout changed. Close this panel and reopen it.');
                    const b=visible[select.selectedIndex];
                    const next={...b};
                    const bounds=limits(b);
                    for(const [name,label] of fields){
                        const input=inputs[name],raw=input.valueAsNumber;
                        const flip=name==='w'?'flipX':name==='h'?'flipY':null;
                        const value=flip?Math.abs(raw):raw;
                        if(flip){if(raw<0)next[flip]=true;else delete next[flip];}
                        const [min,max]=bounds[name];
                        if(!Number.isInteger(value)||value<min||value>max){
                            input.focus();
                            return fail(label+' must be a whole number from '+min+' to '+max+'.');
                        }
                        next[name]=value;
                    }
                    if(next.x+next.w>width) return fail('X plus width must be at most '+width+'.');
                    if(next.y+next.h>board.height) return fail('Y plus height must be at most '+board.height+'.');
                    if(fields.every(([k])=>next[k]===b[k]) && !!next.flipX===!!b.flipX && !!next.flipY===!!b.flipY) return;
                    if((next.w!==b.w || next.h!==b.h) && !resizedTextFits(b,next,'resize'))
                        return fail('The text needs more room. Increase width or height.');
                    const result=arrangeVisible(initial,next);
                    const placed=result?.find(v=>v.id===b.id);
                    if(!placed) return fail('No room here. Move a nearby box or increase the canvas height.');
                    if(placed.x!==next.x || placed.y!==next.y) return fail('This title would move to fit a text box. Choose a position fully inside or outside it.');
                    selectedBox=b.id;
                    place(result);
                    readout.textContent='X '+placed.x+'   Y '+placed.y+'   ·   '+placed.w+' × '+placed.h;
                }
            });
            const panel=body.querySelector('.layout-precision');
            const select=panel.querySelector('select');
            const error=panel.querySelector('[role="alert"]');
            function fail(message){error.textContent=message;return false;}
            const inputs=Object.fromEntries([...panel.querySelectorAll('input')].map(input=>[input.dataset.axis,input]));
            visible.forEach((b,i)=>{
                const name=(b.text || nodes.get(b.id).firstElementChild.textContent || '').trim().replace(/\s+/g,' ').slice(0,36);
                select.add(new Option((i+1)+'. '+b.kind+' · '+name+' ('+b.x+', '+b.y+')',b.id));
            });
            if(visible.some(b=>b.id===selectedBox)) select.value=selectedBox;
            function limits(b){
                const {minW,minH}=minimumSize(b);
                return {x:[0,width-minW],y:[0,board.height-minH],w:[minW,width],h:[minH,board.height]};
            }
            function populate(){
                const b=visible[select.selectedIndex];
                const bounds=limits(b);
                for(const [name] of fields){
                    const input=inputs[name];
                    input.value=(name==='w'&&b.flipX||name==='h'&&b.flipY)?-b[name]:b[name];
                    input.min=['w','h'].includes(name)?-bounds[name][1]:bounds[name][0];
                    input.max=bounds[name][1];
                }
                panel.querySelector('[data-minimum]').textContent='Minimum size here is '+bounds.w[0]+' × '+bounds.h[0]+'. Use Undo to reverse a placement.';
                error.textContent='';
            }
            select.onchange=populate;
            populate();
        }
        function handles(handle,id,action) {
            const help='Use arrow keys for fine control.';
            handle.title=handle.getAttribute('aria-label')+'. '+help;
            handle.onkeydown=e=>{
                const dirs={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]};
                if(!Object.hasOwn(dirs,e.key)||!api.editable()) return;
                e.preventDefault();
                const b=board.boxes.find(v=>v.id===id);
                const step=layout.snap?16:e.shiftKey?10:1;
                const [x,y]=dirs[e.key];
                const proposed=geometry(b,action,x*step,y*step);
                if(!resizedTextFits(b,proposed,action)) return api.notice('The text needs more room.');
                const result=arrangeVisible(board.boxes,proposed);
                if(result){place(result);measure(result.find(v=>v.id===id));}
                else api.notice('No room here. Move a nearby box or increase the canvas height.');
            };
            handle.onblur=()=>stage.classList.remove('guide-x','guide-y');
            handle.onpointerdown=e=>{
                if(e.button!==0 || !e.isPrimary || !api.editable()) return;
                e.preventDefault();endGesture?.();
                const initial=board.boxes;
                const b=initial.find(v=>v.id===id);
                const node=nodes.get(id);
                const rect=stage.getBoundingClientRect();
                const startX=e.clientX, startY=e.clientY;
                const trash=action==='move' && isText(b)?showTrash():null;
                let pending=initial, overTrash=false, frame=0, moved=false;
                const pane=document.getElementById('main-pane');
                let scrollFrame=0, latest;
                function edgeScroll() {
                    if(!latest || !moved || overTrash || !pane) return;
                    const viewport=pane.getBoundingClientRect();
                    const y=latest.clientY;
                    const delta=y<viewport.top+36 ? -8 : y>viewport.bottom-36 ? 8 : 0;
                    if(!delta) return;
                    const old=pane.scrollTop;
                    pane.scrollTop+=delta;
                    if(old===pane.scrollTop) return;
                    update(latest);
                    scrollFrame=requestAnimationFrame(edgeScroll);
                }
                const pointer=e.pointerId;
                handle.setPointerCapture(pointer);
                node.classList.add('layout-moving');
                function update(event) {
                    const x=event.clientX,y=event.clientY;
                    if(Math.abs(x-startX)+Math.abs(y-startY)>2) moved=true;
                    overTrash=Boolean(trash && pointInside(trash.getBoundingClientRect(),x,y));
                    trash?.classList.toggle('over',overTrash);
                    if(overTrash || !moved) return;
                    const next=geometry(b,action,(x-startX)*width/rect.width,y-startY+rect.top-stage.getBoundingClientRect().top);
                    if(resizedTextFits(b,next,action)) pending=arrangeVisible(initial,next) || pending;
                    measure(pending.find(v=>v.id===id));
                    draw(pending);
                }
                function stop() {
                    cancelAnimationFrame(frame);
                    cancelAnimationFrame(scrollFrame);
                    handle.onpointermove=handle.onpointerup=handle.onpointercancel=handle.onlostpointercapture=null;
                    if(handle.hasPointerCapture(pointer)) handle.releasePointerCapture(pointer);
                    trash?.remove();node.classList.remove('layout-moving');draw(board.boxes);
                    stage.classList.remove('guide-x','guide-y');
                    endGesture=null;
                }
                endGesture=stop;
                handle.onpointermove=event=>{
                    if(event.pointerId!==pointer) return;
                    latest=event;
                    cancelAnimationFrame(frame);cancelAnimationFrame(scrollFrame);
                    frame=requestAnimationFrame(()=>{update(event);scrollFrame=requestAnimationFrame(edgeScroll);});
                };
                handle.onpointerup=event=>{
                    if(event.pointerId!==pointer) return;
                    update(event);stop();
                    if(!api.editable()||!moved) return;
                    if(overTrash){remove(b);return;}
                    place(pending);
                };
                handle.onpointercancel=handle.onlostpointercapture=stop;
            };
        }

        if(editable) {
            refreshHistory();
            tools.classList.add('layout-workbench');
            tools.append(button('Save layout',async event=>{
                const control=event.currentTarget;
                if(!api.editable())return;
                control.disabled=true;
                try {await api.flushSave();if(!section.isConnected)return;arranging.delete(api.portfolio);api.redraw();api.notice('Layout saved to draft.');}
                catch(error){api.notice(error.message);}
                finally{control.disabled=false;}
            }),undo,redo,button('Precise placement',precision),button('Import module',()=>importModule()),button('+ Shape',()=>add('shape')),button('+ Text box',()=>add('text')),button('+ Title',()=>add('title')),
                button('Section settings',()=>{
                    const body=layoutModal(api,{title:'Section layout',bodyHTML:
                        '<label>Canvas height (px)<input class="input" type="number" data-height min="240" max="16000"></label>'+
                        '<p>Drag a title into a text box to group them. Overlap turns off collisions and grouping. New text follows the visibility of this section.</p>'+
                        '<button type="button" class="btn btn-surface experimental-control" data-reset>Reset this section</button>',
                        onSave:()=>{
                            if(!api.editable()||!section.isConnected) return false;
                            const n=body.querySelector('[data-height]').valueAsNumber;
                            if(!Number.isInteger(n)||n<Math.max(240,...board.boxes.map(b=>b.y+b.h))||n>16000) {
                                api.notice('Choose a height that contains every box, up to 16,000 px.');return false;
                            }
                            board.height=n;api.commit();
                        }});
                    body.querySelector('[data-height]').value=board.height;
                    body.querySelector('[data-reset]').onclick=()=>{
                        if(api.editable() && confirm('Reset this section? Custom boxes and placements will be removed. Original module content will stay.')){
                            delete layout.sections[key];api.closeModal();api.commit();
                        }
                    };
                }),readout);
            undo.title='Undo move or resize';redo.title='Redo move or resize';
        }
        for(const b of board.boxes) {
            const node=element('div','layout-box');
            let content;
            if(b.kind==='import'){
                const refs=[b.ref,b.secondRef].filter(ref=>ref&&api.visible.includes(ref)&&api.portfolio.customSections?.some(s=>s.id===ref));
                if(!refs.length&&!editable)continue;
                content=element('div','layout-copy layout-import');
                content.dataset.shape=b.shape;
                if(!refs.length){
                    content.classList.add('layout-placeholder');
                    content.append(button('Insert module',()=>importModule(board.boxes.find(v=>v.id===b.id))));
                }else{
                    const group=element('div','layout-split');
                    content.append(group);
                    for(const ref of refs){
                        const inner=element('div','layout-import-content');
                        group.append(inner);api.renderModule(inner,ref);
                    }
                }
            } else if(b.kind==='text' || b.kind==='title') {
                content=element('div','layout-copy');
                content.append(element(b.kind==='title'?'strong':'span'));
                textStyle(content,b);
            } else {
                const part=parts.find(p=>p.kind===b.kind && p.ref===b.ref && !p.placed);
                if(!part) continue;
                part.placed=true;
                content=element('div',b.kind==='item'?'layout-copy layout-item':'layout-native');
                content.append(part.node);
                if(b.kind==='item') textStyle(content,b);
            }
            if(canJoin(b))content.classList.add('layout-module-frame');
            node.append(content);
            nodes.set(b.id,node);
            stage.append(node);
            if(editable) {
                node.addEventListener('pointerdown',()=>{selectedBox=b.id;},true);
                node.addEventListener('focusin',()=>{selectedBox=b.id;});
                const bar=element('div','layout-box-tools');
                const move=button('⠿',null,'layout-handle');
                move.setAttribute('aria-label','Move '+b.kind);
                handles(move,b.id,'move');
                const edit=button('Edit',()=>configure(board.boxes.find(v=>v.id===b.id)),'layout-edit');
                edit.setAttribute('aria-label','Edit '+b.kind+' placement');
                if(b.kind==='import'&&b.ref){
                    const insert=button('Insert',()=>importModule(board.boxes.find(v=>v.id===b.id)),'layout-edit');
                    insert.setAttribute('aria-label','Choose modules for frame');
                    bar.append(insert);
                }
                const resize=button('↘',null,'layout-handle layout-resize');
                resize.setAttribute('aria-label','Resize '+b.kind);
                handles(resize,b.id,'resize');
                if(b.kind!=='project')bar.append(move);
                if(b.kind!=='import'||canJoin(b)||!b.ref)bar.append(edit);
                node.append(bar);
                node.append(resize);
            }
        }
        if(!whole && native.parentNode===section) {
            native.before(tools,stage);
            const heading=native.querySelector(':scope > .section-head');
            if(heading) section.prepend(heading);
            if(!editable && !tools.childElementCount) tools.remove();
        }
        if(editable && parts.some(p=>!p.placed && p.kind!=='module')) {
            tools.append(button('Place remaining items',()=>{
                if(!api.editable()) return;
                const remaining=parts.filter(p=>!p.placed && p.kind!=='module');
                for(const part of remaining) if(part.item && !part.ref) part.ref=part.item.layoutId=uid();
                const count=board.boxes.length;
                seed(board,remaining);
                if(board.boxes.length===count) return api.notice('The canvas has reached its size or box limit.');
                api.commit();
            }));
        }
        draw(board.boxes);
        const observer=new ResizeObserver(entries=>{
            for(const entry of entries){
                const b=board.boxes.find(v=>v.id===entry.target.dataset.layoutFit);
                if(b) fit(entry.target,b);
            }
        });
        for(const [id,node] of nodes) {
            const copy=node.querySelector(':scope > .layout-copy:not(.layout-import)');
            if(copy){copy.dataset.layoutFit=id;observer.observe(copy);}
        }
        const visibleBottom=Math.max(0,...board.boxes.filter(box=>nodes.has(box.id)).map(box=>box.y+box.h));
        stage.style.height=(editable?board.height:visibleBottom)+'px';
        stage.hidden=!editable && !visibleBottom;
        return ()=>observer.disconnect();
    }
    return {controls,mount};
})();

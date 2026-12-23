(() => {
    'use strict';

    const labels = {
        book:'Book library', showreel:'Showreel', animation:'Animation projects',
        'visual-design':'Brand case studies', 'product-design':'Product case studies', 'client-brief':'Client brief'
    };
    const designFields = {
        'visual-design': {context:'Brief and visual identity', print:'Print applications', web:'Web applications',
            packaging:'Packaging applications', outcome:'Outcome'},
        'product-design': {context:'Product challenge', research:'User research', prototype:'Prototypes',
            testing:'Testing and what changed', outcome:'Outcome'}
    };
    const IMAGE = /^\/media\/image\/[a-f0-9]{40}\.(?:jpg|jpeg|png|gif|webp)$/;
    const VIDEO = /^\/media\/video\/[a-f0-9]{40}\.(?:mp4|mov|webm)$/;
    const audienceNames = {private:'Samples only', account:'Full book for signed-in accounts', public:'Public book'};
    const empty = kind => kind === 'client-brief' ? {kind,prompt:''} : {kind,entries:[]};
    const newChapter = () => ({title:'Chapter 1',pages:[]});
    const newPage = index => ({title:'Page '+(index+1),text:'',image:'',sample:false});

    function link(value, esc) {
        try {
            const url = new URL(value);
            if (url.protocol === 'https:' && !url.username && !url.password) {
                return '<a class="btn btn-surface" href="'+esc(url.href)+'" rel="noopener noreferrer nofollow ugc" target="_blank">Visit creator’s website</a>';
            }
        } catch { /* Optional destination. */ }
        return '';
    }

    function media(value, type, esc, alt='') {
        if (type === 'image' && IMAGE.test(value)) return '<img class="creative-media" src="'+esc(value)+'" alt="'+esc(alt)+'" loading="lazy">';
        if (type === 'video' && VIDEO.test(value)) return '<video class="creative-media" src="'+esc(value)+'" controls playsinline preload="metadata"></video>';
        return '';
    }

    function field(esc, label, key, value, max, multiline=false) {
        const input = multiline ? '<textarea rows="4" class="input" data-field="'+key+'" maxlength="'+max+'">'+esc(value||'')+'</textarea>'
            : '<input class="input" data-field="'+key+'" maxlength="'+max+'" value="'+esc(value||'')+'">';
        return '<label class="creative-field">'+label+input+'</label>';
    }

    function fileField(label, key, value, type, esc) {
        const allowed = type === 'image' ? 'image/jpeg,image/png,image/webp,image/gif' : 'video/mp4,video/webm,video/quicktime';
        return '<div class="creative-field"><label>'+label+'<input type="file" data-upload="'+key+'" data-type="'+type+'" accept="'+allowed+'"></label>'
            +media(value,type,esc,label)+(value?'<button type="button" class="btn btn-surface btn-sm" data-clear-file="'+key+'">Remove file</button>':'')+'</div>';
    }

    function bindFiles(root, targetFor, ctx, redraw, pending) {
        root.querySelectorAll('[data-upload]').forEach(input => input.onchange = async () => {
            const file = input.files[0];
            if (!file || pending.value) return;
            const key = input.dataset.upload, target = targetFor(input);
            pending.value = true;
            input.disabled = true;
            try {
                const result = await ctx.readMediaFile(file);
                if (result?.kind !== input.dataset.type) { ctx.showToast('Choose a '+input.dataset.type+' file.'); return; }
                if (root.isConnected) { target[key] = result.data; redraw(); }
            } catch { /* Upload UI reports the error. */ }
            finally { pending.value = false; if (input.isConnected) input.disabled = false; }
        });
        root.querySelectorAll('[data-clear-file]').forEach(button => button.onclick = () => {
            if (pending.value) return;
            targetFor(button)[button.dataset.clearFile] = '';
            redraw();
        });
    }

    function bindFields(root, targetFor) {
        root.querySelectorAll('[data-field]').forEach(input => input.oninput = () => {
            targetFor(input)[input.dataset.field] = input.type === 'checkbox' ? input.checked : input.value;
        });
    }

    function move(items,index,amount) {
        if (index+amount<0 || index+amount>=items.length) return;
        const [item] = items.splice(index,1);
        items.splice(index+amount,0,item);
    }

    function renderBookEditor(section, item, ctx, save) {
        const {esc} = ctx, book = item ? structuredClone(item) : {title:'',audience:'private',website:'',chapters:[newChapter()]};
        const pending = {value:false};
        let active = 0, imported = [];
        const modal = ctx.openModal({title:item?'Edit book':'Add book',wide:true,bodyHTML:'<div data-creative-editor></div>',saveLabel:'Save book',onSave:()=>{
            if (pending.value || !ctx.canSave()) return false;
            if (!book.title.trim() || book.chapters.some(chapter => !chapter.title.trim() ||
                chapter.pages.some(page=>!page.title.trim()||(!page.text.trim()&&!page.image)))) {
                ctx.showToast('Enter a book and chapter title, and add text or an image to each page.');
                return false;
            }
            return save(book,imported);
        }});
        const root = modal.querySelector('[data-creative-editor]');
        function draw() {
            const chapter = book.chapters[active];
            root.innerHTML = '<div data-book>'
                +field(esc,'Book title','title',book.title,120)
                +'<label class="creative-field">Full book visibility<select class="input" data-field="audience">'
                +Object.entries(audienceNames).map(([key,title])=>'<option value="'+key+'"'+(key===book.audience?' selected':'')+'>'+title+'</option>').join('')
                +'</select></label><p>Pages marked as samples can be read by visitors once this module and portfolio are published. To keep the entire book private, leave all sample boxes clear and use Samples only.</p>'
                +field(esc,'Creator’s website or book listing (HTTPS)','website',book.website,512)+'</div>'
                +'<div class="creative-toolbar"><button type="button" class="btn btn-surface" data-add-chapter>Add chapter</button>'
                +(ctx.legacyPages.some(page=>!imported.includes(page))?'<button type="button" class="btn btn-surface" data-import-pages>Move existing book pages</button>':'')+'</div>'
                +(chapter?'<label class="creative-field">Chapter<select class="input" data-chapter-select>'
                    +book.chapters.map((row,i)=>'<option value="'+i+'"'+(i===active?' selected':'')+'>'+esc(row.title)+'</option>').join('')
                    +'</select></label><div data-chapter>'+field(esc,'Chapter title','title',chapter.title,120)+'</div>'
                    +'<div class="creative-toolbar"><button type="button" class="btn btn-surface" data-chapter-move="-1">Move chapter earlier</button>'
                    +'<button type="button" class="btn btn-surface" data-chapter-move="1">Move chapter later</button>'
                    +'<button type="button" class="btn btn-surface" data-remove-chapter>Remove chapter</button>'
                    +'<button type="button" class="btn btn-primary" data-add-page>Add page</button></div>'
                    +chapter.pages.map((page,i)=>'<details class="card creative-page-edit" data-page="'+i+'"><summary>'+esc(page.title)+'</summary>'
                        +field(esc,'Page title','title',page.title,120)+field(esc,'Page text','text',page.text,20000,true)
                        +fileField('Page image','image',page.image,'image',esc)
                        +'<label><input type="checkbox" data-field="sample"'+(page.sample?' checked':'')+'> Let visitors read this sample page</label>'
                        +'<div class="creative-toolbar"><button type="button" class="btn btn-surface" data-page-move="-1">Move page earlier</button>'
                        +'<button type="button" class="btn btn-surface" data-page-move="1">Move page later</button>'
                        +'<button type="button" class="btn btn-surface" data-remove-page>Remove page</button></div></details>').join(''):'');
            const target = el => el.closest('[data-book]') ? book : el.closest('[data-page]') ? chapter.pages[el.closest('[data-page]').dataset.page] : chapter;
            bindFields(root,target);
            bindFiles(root,target,ctx,draw,pending);
            const click = (selector, action) => root.querySelectorAll(selector).forEach(button=>button.onclick=()=>{
                if (pending.value) return;
                const change = action(button);
                if (change !== false) draw();
            });
            click('[data-add-chapter]', () => {
                if (book.chapters.length>=30) { ctx.showToast('This book can contain up to 30 chapters.'); return false; }
                active=book.chapters.length;
                book.chapters.push({title:'Chapter '+(active+1),pages:[]});
            });
            click('[data-import-pages]', () => {
                if (!ctx.confirm('Move existing pages into this book when you save? Their new visibility will apply when you publish.')) return false;
                const pages = ctx.legacyPages.filter(page=>!imported.includes(page)).filter(page=>page.note?.trim()||IMAGE.test(page.image||''));
                if (!pages.length || book.chapters.length>=30 || pages.length>80) { ctx.showToast('Import up to 80 supported pages into a new chapter.'); return false; }
                imported = imported.concat(pages);
                active=book.chapters.length;
                book.chapters.push({title:'Imported pages',pages:pages.map((page,index)=>({
                    title:String(page.title||'Page '+(index+1)).slice(0,120),text:String(page.note||'').slice(0,20000),
                    image:IMAGE.test(page.image||'')?page.image:'',sample:false
                }))});
            });
            const chapterSelect=root.querySelector('[data-chapter-select]');
            if (chapterSelect) chapterSelect.onchange=()=>{if(!pending.value){active=Number(chapterSelect.value);draw();}};
            click('[data-chapter-move]', button=>{
                const next=active+Number(button.dataset.chapterMove);
                if(next<0||next>=book.chapters.length)return false;
                move(book.chapters,active,next-active);active=next;
            });
            click('[data-remove-chapter]',()=>{
                if(!ctx.confirm('Remove this chapter and its pages?'))return false;
                book.chapters.splice(active,1);active=Math.max(0,active-1);
            });
            click('[data-add-page]',()=>{
                if (chapter.pages.length>=80) { ctx.showToast('This chapter can contain up to 80 pages.'); return false; }
                chapter.pages.push(newPage(chapter.pages.length));
                draw();
                root.querySelector('.creative-page-edit:last-child')?.setAttribute('open','');
                return false;
            });
            click('[data-page-move]',button=>move(chapter.pages,Number(button.closest('[data-page]').dataset.page),Number(button.dataset.pageMove)));
            click('[data-remove-page]',button=>{
                if(!ctx.confirm('Remove this page?'))return false;
                chapter.pages.splice(Number(button.closest('[data-page]').dataset.page),1);
            });
        }
        draw();
    }

    function readBook(book, ctx) {
        const {esc} = ctx;
        const pages = book.chapters.flatMap((chapter,index)=>chapter.pages.map(page=>({chapter:chapter.title,index,page})));
        if (!pages.length) return;
        let position = 0;
        const modal = ctx.openModal({title:book.title,wide:true,bodyHTML:'<div class="creative-reader" data-creative-reader></div>'});
        const reader = modal.querySelector('[data-creative-reader]');
        function draw() {
            const current = pages[position], page=current.page;
            reader.innerHTML = '<div class="creative-toolbar"><label>Chapter <select class="input" data-reader-chapter>'
                +book.chapters.map((chapter,index)=>chapter.pages.length?'<option value="'+index+'"'+(index===current.index?' selected':'')+'>'+esc(chapter.title)+'</option>':'').join('')
                +'</select></label><button type="button" class="btn btn-surface" data-read-step="-1" '+(position===0?'disabled':'')+'>Previous page</button>'
                +'<button type="button" class="btn btn-surface" data-read-step="1" '+(position+1===pages.length?'disabled':'')+'>Next page</button>'
                +'<span role="status">Page '+(position+1)+' of '+pages.length+'</span></div>'
                +'<article class="card creative-reading-page"><h3 tabindex="-1">'+esc(page.title)+'</h3>'
                +media(page.image,'image',esc,page.title)+(page.text?'<p>'+esc(page.text)+'</p>':'')+'</article>';
            reader.querySelector('[data-reader-chapter]').onchange=event=>{
                position=pages.findIndex(row=>row.index===Number(event.target.value));draw();
                reader.querySelector('[data-reader-chapter]').focus();
            };
            reader.querySelectorAll('[data-read-step]').forEach(button=>button.onclick=()=>{
                const step=Number(button.dataset.readStep);position+=step;draw();
                const target=reader.querySelector('[data-read-step="'+step+'"]');
                if(!target.disabled)target.focus();else reader.querySelector('h3').focus();
            });
        }
        draw();
    }

    function showTimestamp(at) {
        return Math.floor(at/60)+':'+String(at%60).padStart(2,'0');
    }

    function parseMarkers(value) {
        const lines=value.trim().split('\n').map(line=>line.trim()).filter(Boolean);
        if(lines.length>40)return null;
        const markers=[];
        for(const line of lines){
            const match=line.match(/^(\d{1,4}):([0-5]\d)\s+(.{1,120})$/);
            if(!match)return null;
            const at=Number(match[1])*60+Number(match[2]);
            if(at>86400)return null;
            markers.push({at,label:match[3]});
        }
        return markers.sort((a,b)=>a.at-b.at);
    }

    function editEntry(kind,item,ctx,save) {
        const {esc}=ctx, design=designFields[kind];
        const entry=item?structuredClone(item):design?{title:'',image:'',website:'',...Object.fromEntries(Object.keys(design).map(key=>[key,'']))}
            :{title:'',website:'',credits:'',preview:'',clip:'',...(kind==='showreel'?{markers:[]}:{storyboard:'',animatic:''})};
        const pending={value:false};
        let markerText=entry.markers?.map(mark=>showTimestamp(mark.at)+' '+mark.label).join('\n')||'';
        const dialog=ctx.openModal({title:item?'Edit work':'Add work',wide:true,bodyHTML:'<div data-work-editor></div>',saveLabel:'Save work',onSave:()=>{
            if(pending.value||!ctx.canSave())return false;
            if(!entry.title.trim()){ctx.showToast('Enter a title.');return false;}
            if(kind==='showreel'){
                const markers=parseMarkers(markerText);
                if(!markers){ctx.showToast('Use one timestamp per line, for example 0:32 Camera work.');return false;}
                entry.markers=markers;
            }
            return save(entry);
        }});
        const root=dialog.querySelector('[data-work-editor]');
        function draw(){
            root.innerHTML=field(esc,'Title','title',entry.title,120)+field(esc,'Creator’s website or full work (HTTPS)','website',entry.website,512)
                +(design?Object.entries(design).map(([key,label])=>field(esc,label,key,entry[key],4000,true)).join('')+fileField('Case study image','image',entry.image,'image',esc)
                    :field(esc,'Credits','credits',entry.credits,3000,true)
                      +fileField('Short public preview','preview',entry.preview,'video',esc)
                      +(kind==='animation'?fileField('Storyboard','storyboard',entry.storyboard,'image',esc)+fileField('Animatic','animatic',entry.animatic,'video',esc):'')
                      +fileField(kind==='animation'?'Final cut':'Showreel','clip',entry.clip,'video',esc)
                      +(kind==='showreel'?'<label class="creative-field">Timestamps (one per line)<textarea class="input" rows="5" data-markers placeholder="0:32 Camera work">'+esc(markerText)+'</textarea></label>':''));
            bindFields(root,()=>entry);bindFiles(root,()=>entry,ctx,draw,pending);
            const markers=root.querySelector('[data-markers]');
            if(markers)markers.oninput=()=>{markerText=markers.value;};
        }
        draw();
    }

    function showEntry(entry,kind,ctx) {
        const {esc}=ctx, design=designFields[kind];
        const mediaSection=(title,type,value)=>value?'<figure><figcaption>'+title+'</figcaption>'+media(value,type,esc,title)+'</figure>':'';
        const markers=(entry.markers||[]).map(mark=>'<button type="button" class="btn btn-surface btn-sm" data-seek="'+mark.at+'">'+showTimestamp(mark.at)+' '+esc(mark.label)+'</button>').join('');
        const modal=ctx.openModal({title:entry.title,wide:true,bodyHTML:'<article class="creative-reader">'
            +(design?mediaSection('Case study image','image',entry.image)+Object.entries(design).filter(([key])=>entry[key]).map(([key,label])=>'<section><h3>'+label+'</h3><p>'+esc(entry[key])+'</p></section>').join('')
                :mediaSection('Preview','video',entry.preview)
                  +mediaSection('Storyboard','image',entry.storyboard)
                  +mediaSection('Animatic','video',entry.animatic)
                  +'<div data-reel-clip>'+mediaSection(kind==='animation'?'Final cut':'Showreel','video',entry.clip)+'</div>'
                  +(entry.clip&&markers?'<div class="creative-toolbar" aria-label="Showreel timestamps">'+markers+'</div>':'')
                  +(entry.credits?'<section><h3>Credits</h3><p>'+esc(entry.credits)+'</p></section>':''))
            +link(entry.website,esc)+'</article>'});
        modal.querySelectorAll('[data-seek]').forEach(button=>button.onclick=()=>{
            const video=modal.querySelector('[data-reel-clip] video'), at=Number(button.dataset.seek);
            const seek=()=>{video.currentTime=Math.min(at,Number.isFinite(video.duration)?video.duration:at);};
            if(video.readyState)seek();else {video.addEventListener('loadedmetadata',seek,{once:true});video.load();}
        });
    }

    function render(root, section, ctx) {
        const {kind}=section.creativeWork, {esc}=ctx;
        if(kind==='client-brief'){
            root.innerHTML='<div class="section-head">'+ctx.heading()+'</div><div class="card"><p class="creative-copy">'+esc(section.creativeWork.prompt||'Describe what you need, your expected timeline and budget range.')+'</p>'
                +(ctx.editable?'<button type="button" class="btn btn-surface" data-edit-brief>Edit brief instructions</button> ':'')
                +'<a class="btn btn-primary" href="/client-brief/'+encodeURIComponent(ctx.portfolio)+'/'+encodeURIComponent(section.id)+'">'+(ctx.editable?'Manage enquiries':'Open client brief')+'</a></div>';
            root.querySelector('[data-edit-brief]')?.addEventListener('click',()=>{
                const dialog=ctx.openModal({title:'Edit brief instructions',bodyHTML:field(esc,'What should clients include?','prompt',section.creativeWork.prompt,1500,true),saveLabel:'Save brief',onSave:()=>{
                    if(!ctx.canSave())return false;
                    section.creativeWork.prompt=dialog.querySelector('[data-field]').value.trim();
                    ctx.save();
                }});
            });
            return;
        }
        const entries=section.creativeWork.entries;
        root.innerHTML='<div class="section-head">'+ctx.heading()+(ctx.editable?'<button type="button" class="btn btn-primary" data-new-entry>'+ (kind==='book'?'Add book':'Add work')+'</button>':'')+'</div>'
            +(entries.length?'<div class="creative-grid">'+entries.map((entry,index)=>{
                const book=kind==='book', pageCount=book?entry.chapters.reduce((count,chapter)=>count+chapter.pages.length,0):0;
                return '<article class="card"><h4>'+esc(entry.title)+'</h4>'
                    +(book?'<p>'+esc(audienceNames[entry.audience])+'</p>':'')
                    +'<div class="creative-toolbar">'
                    +(book&&!pageCount?'':'<button type="button" class="btn btn-primary" data-open-entry="'+index+'">'+(book?'Read book':'View work')+'</button>')
                    +(book?link(entry.website,esc):'')
                    +(ctx.editable?'<button type="button" class="btn btn-surface" data-edit-entry="'+index+'">Edit</button><button type="button" class="btn btn-surface" data-delete-entry="'+index+'">Remove</button>':'')
                    +'</div></article>';
            }).join('')+'</div>':'<div class="card section-empty">Nothing added yet.</div>');
        function edit(index) {
            if (!ctx.canSave()) return;
            if (index===entries.length && entries.length>=20){ctx.showToast('This module can hold up to 20 entries.');return;}
            const save=(entry,imported)=>{
                if(entry.website&&!link(entry.website,esc)){ctx.showToast('Enter a valid HTTPS website.');return false;}
                if(index===entries.length)entries.push(entry);else entries[index]=entry;
                if(imported?.length)ctx.removeLegacy(imported);
                ctx.save();
            };
            if(kind==='book')renderBookEditor(section,entries[index],ctx,save);else editEntry(kind,entries[index],ctx,save);
        }
        root.querySelector('[data-new-entry]')?.addEventListener('click',()=>edit(entries.length));
        root.querySelectorAll('[data-edit-entry]').forEach(button=>button.onclick=()=>edit(Number(button.dataset.editEntry)));
        root.querySelectorAll('[data-delete-entry]').forEach(button=>button.onclick=()=>{
            if(ctx.canSave()&&ctx.confirm('Remove this entry?')){
                entries.splice(Number(button.dataset.deleteEntry),1);ctx.save();
            }
        });
        root.querySelectorAll('[data-open-entry]').forEach(button=>button.onclick=()=>{
            const entry=entries[Number(button.dataset.openEntry)];
            if(kind==='book')readBook(entry,ctx);else showEntry(entry,kind,ctx);
        });
    }

    window.NexoviaCreativeLibrary={labels,empty,render};
})();

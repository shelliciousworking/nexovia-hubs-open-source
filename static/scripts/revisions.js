(() => {
    function element(tag,text) {
        const node=document.createElement(tag);
        if(text!==undefined) node.textContent=text;
        return node;
    }
    function selector(title,versions,index) {
        const label=element('label',title);
        const select=element('select');
        select.className='input';
        versions.forEach((v,i)=>select.append(new Option(v.label,String(i))));
        select.selectedIndex=index;
        label.append(select);
        return {label,select};
    }
    function compareBooks(before,after,view) {
        const oldSheets=new Map(before.sheets.map(s=>[s.name,s.rows]));
        const newSheets=new Map(after.sheets.map(s=>[s.name,s.rows]));
        const summary=element('p');
        const list=element('ul');
        let changes=0;
        function record(description) {
            changes++;
            if(changes<=100) list.append(element('li',description));
        }
        for(const name of new Set([...oldSheets.keys(),...newSheets.keys()])) {
            if(!oldSheets.has(name)||!newSheets.has(name)) record(name+' · worksheet '+(oldSheets.has(name)?'removed':'added'));
            const a=oldSheets.get(name)||[], b=newSheets.get(name)||[];
            for(let row=0;row<Math.max(a.length,b.length);row++) {
                const x=a[row]||[],y=b[row]||[];
                for(let col=0;col<Math.max(x.length,y.length);col++) {
                    if((x[col]??'')!==(y[col]??'')) record(name+' '+String.fromCharCode(65+col)+(row+1)+' · '+(x[col]||'(empty)')+' → '+(y[col]||'(empty)'));
                }
            }
        }
        summary.textContent=changes?changes+(changes===1?' difference':' differences')+(changes>100?' · showing first 100':''):'These worksheet names and cell values match.';
        view.append(summary,list);
    }
    function exportDataset(version) {
        const quote=value=>'"'+String(value??'').replace(/^[\s]*[=+@-]/,"'$&").replace(/"/g,'""')+'"';
        const text=version.book.sheets.map(sheet=>[quote(sheet.name),...sheet.rows.map(row=>row.map(quote).join(','))].join('\r\n')).join('\r\n\r\n');
        const url=URL.createObjectURL(new Blob([text],{type:'text/csv;charset=utf-8'}));
        const link=element('a');link.href=url;link.download='dataset.csv';link.click();
        setTimeout(()=>URL.revokeObjectURL(url),1000);
    }
    function preview(version, allowDownload, portfolio) {
        const box=element('article');
        box.style.minWidth='0';
        box.append(element('h4',version.label),element('p',version.note));
        if(version.image) {
            const img=element('img');img.src=version.image;img.alt=version.label;img.loading='lazy';
            img.style.cssText='max-width:100%;max-height:55vh;object-fit:contain';
            box.append(img);
        } else {
            for(const sheet of version.book.sheets) {
                const details=element('details'),table=element('table');
                details.append(element('summary',sheet.name+' · '+sheet.rows.length+' rows'));
                details.style.overflowX='auto';
                details.addEventListener('toggle',()=>{
                    if(!details.open||table.rows.length)return;
                    for(const row of sheet.rows){const tr=table.insertRow();for(const cell of row)tr.insertCell().textContent=cell;}
                });
                details.append(table);box.append(details);
            }
        }
        if(allowDownload){
            const download=element(version.image?'a':'button','Download '+(version.image?'drawing':'CSV'));
            download.className='btn btn-surface';
            if(version.image)download.href=version.image+'?download=1&portfolio='+encodeURIComponent(portfolio);
            else {download.type='button';download.onclick=()=>exportDataset(version);}
            box.append(download);
        }
        return box;
    }
    function render(sec,s,edit) {
        sec.querySelector('[data-edit-versions]')?.addEventListener('click',edit);
        const versions=s.versions;
        if(!versions.length){sec.append(element('p','No versions yet.'));return;}
        const left=selector('First version',versions,Math.max(0,versions.length-2)),right=selector('Current version',versions,versions.length-1);
        const card=element('div');card.className='card';card.append(right.label);
        const result=element('div');
        if(versions.length>1)card.prepend(left.label);
        function show() {
            const a=versions[left.select.selectedIndex],b=versions[right.select.selectedIndex];
            result.replaceChildren();
            if(a!==b&&s.revisionKind==='dataset')compareBooks(a.book,b.book,result);
            const grid=element('div');grid.style.cssText='display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,230px),1fr));gap:1rem;overflow-wrap:anywhere';
            if(a!==b)grid.append(preview(a,s.allowDownload,sec.dataset.downloadPortfolio));
            grid.append(preview(b,s.allowDownload,sec.dataset.downloadPortfolio));result.append(grid);
        }
        left.select.onchange=right.select.onchange=show;card.append(result);sec.append(card);show();
    }
    function edit(section,{openModal,api,readMediaFile,showToast,pid,canSave,save,remove}) {
        const versions=[...section.versions], dataset=section.revisionKind==='dataset';
        let pending=null,busy=false;
        const body=openModal({title:dataset?'Manage dataset versions':'Manage drawing revisions',wide:true,
            bodyHTML:'<label>Module title<input class="input" data-title maxlength="100"></label><label><input type="checkbox" data-private> Private module</label><label><input type="checkbox" data-download> Allow viewer downloads</label><p>Publishing this module with public visibility shares all its saved versions.</p><div data-list></div><fieldset><legend>Add a version</legend><label>Version name<input class="input" data-label maxlength="60" placeholder="Revision 1"></label><label>What changed?<textarea data-note maxlength="300"></textarea></label><label data-pick></label><p data-status role="status"></p></fieldset><button type="button" class="btn btn-danger" data-delete>Delete module</button>',
            onSave:()=>{
                if(!canSave()||busy)return false;
                const label=body.querySelector('[data-label]').value.trim(),note=body.querySelector('[data-note]').value.trim();
                const title=body.querySelector('[data-title]').value.trim();
                if(!title){showToast('Enter a module title.');return false;}
                if(pending||label||note){
                    if(!pending||!label){showToast('Choose a file and enter a version name.');return false;}
                    if(versions.length>=5||versions.some(v=>v.label.toLowerCase()===label.toLowerCase())){showToast('Use a unique version name. Keep up to five versions.');return false;}
                    versions.push({label,note,...pending});
                }
                section.title=title;section.private=body.querySelector('[data-private]').checked;section.versions=versions;section.allowDownload=body.querySelector('[data-download]').checked;save();
            }});
        body.querySelector('[data-title]').value=section.title;
        body.querySelector('[data-private]').checked=section.private;
        body.querySelector('[data-download]').checked=section.allowDownload===true;
        const list=body.querySelector('[data-list]'),pick=body.querySelector('[data-pick]'),file=element('input'),status=body.querySelector('[data-status]');
        function draw() {
            list.replaceChildren(element('p',versions.length+' of 5 versions'));
            for(const v of versions){
                const row=element('p',v.label+' '),del=element('button','Remove version');
                del.type='button';del.className='btn btn-surface btn-sm';
                del.onclick=()=>{versions.splice(versions.indexOf(v),1);draw();};row.append(del);list.append(row);
            }
            file.disabled=versions.length>=5||busy;
        }
        pick.textContent=dataset?'Excel workbook (.xlsx, up to 2 MB)':'Drawing image (PNG, JPEG or WebP)';
        file.type='file';file.accept=dataset?'.xlsx':'image/png,image/jpeg,image/webp';pick.append(file);draw();
        body.querySelector('[data-delete]').onclick=()=>{if(canSave()&&!busy&&confirm('Delete this module and its version list?'))remove();};
        file.onchange=async()=>{
            const f=file.files[0];pending=null;if(!f)return;
            busy=true;draw();status.textContent='Reading file…';
            try {
                if(dataset){
                    if(f.size>2000000)throw Error('Use an Excel file under 2 MB.');
                    const form=new FormData();form.append('file',f);form.append('pid',pid);
                    const book=await api('/api/spreadsheet-preview',{method:'POST',body:form});pending={book:{sheets:book.sheets}};
                } else {
                    if(!['image/png','image/jpeg','image/webp'].includes(f.type))throw Error('Choose a PNG, JPEG or WebP image.');
                    const image=await readMediaFile(f);
                    if(image?.kind!=='image')throw Error('Choose a drawing image.');
                    pending={image:image.data};
                }
                status.textContent='Ready to save.';
            } catch(error){status.textContent=error.message;}finally{busy=false;draw();}
        };
    }
    window.NexoviaVersions={render,edit};
})();

(() => {
    'use strict';
    const videoPath=/^\/media\/video\/[a-f0-9]{40}\.(mp4|webm)$/;
    const maxCourses=30;

    function render(host,portfolio,{esc,openModal,openConfirmModal,readMediaFile,renderMediaThumbHTML,showToast,title,canEdit,save}) {
        const courses=portfolio.courses;
        const editing=canEdit();
        host.innerHTML=`<div class="section-head">${title}${editing?'<button type="button" class="btn btn-primary btn-sm" data-add-course>Add course</button>':''}</div>
            <div class="grid-2 course-grid">${courses.map((course,index)=>{
                const payment='/offer/'+encodeURIComponent(portfolio.id)+'/course/'+encodeURIComponent(course.id)+'/payment';
                return `<article class="card course-card"><h4>${esc(course.title)}</h4><p>${esc(course.description)}</p>
                    ${videoPath.test(course.video)?renderMediaThumbHTML(course.video,'Course video'):''}
                    <a class="btn btn-surface" href="${payment}${editing?'?edit=1':''}">${editing?'Manage payment link':'Payment details'}</a>
                    ${editing?`<div class="row"><button type="button" class="btn btn-surface btn-sm" data-edit-course="${index}">Edit course</button><button type="button" class="btn btn-ghost btn-sm" data-remove-course="${index}">Remove course</button></div>`:''}</article>`;
            }).join('')||'<div class="card section-empty">Nothing added yet.</div>'}</div>`;
        if(!editing)return;
        host.querySelector('[data-add-course]').onclick=()=>edit();
        host.querySelectorAll('[data-edit-course]').forEach(button=>button.onclick=()=>edit(courses[Number(button.dataset.editCourse)]));
        host.querySelectorAll('[data-remove-course]').forEach(button=>button.onclick=()=>{
            const entry=courses[Number(button.dataset.removeCourse)];
            openConfirmModal('Remove this course from the module?',()=>{
                if(!canEdit()||!courses.includes(entry))return;
                courses.splice(courses.indexOf(entry),1);
                save();
            });
        });

        function edit(existing) {
            if(!existing&&courses.length>=maxCourses)return showToast('Maximum 30 courses per portfolio');
            const entry=existing||{title:'',description:'',checkout:'',video:''};
            let saving=false;
            const form=openModal({title:existing?'Edit course':'Add course',saveLabel:'Save course',bodyHTML:`
                <div class="field"><label for="course-title">Course title</label><input id="course-title" class="input" maxlength="120" value="${esc(entry.title)}"></div>
                <div class="field"><label for="course-description">Description</label><textarea id="course-description" class="textarea" maxlength="4000">${esc(entry.description)}</textarea></div>
                <div class="field"><label for="course-video">Video (MP4, WebM or MOV)</label><input id="course-video" type="file" accept=".mp4,.webm,.mov">
                ${existing?'<small>Leave the file empty to keep the current video.</small>':''}
                <small>For a paid course, upload a preview. Save the course, then choose Manage payment link to submit your checkout for review.</small></div>`,
                onSave:async()=>{
                    if(saving||!canEdit())return false;
                    const titleInput=form.querySelector('#course-title');
                    const name=titleInput.value.trim();
                    const description=form.querySelector('#course-description').value.trim();
                    const file=form.querySelector('#course-video').files[0];
                    const checkout="";
                    if(!name||(!file&&!entry.video)){showToast('Enter a course title and choose a video.');return false;}
                    if(file&&!/\.(mp4|webm|mov)$/i.test(file.name)){showToast('Choose an MP4, WebM or MOV video.');return false;}
                    saving=true;
                    let video=entry.video;
                    try{
                        if(file)video=(await readMediaFile(file)).data;
                        if(!canEdit()||!titleInput.isConnected||titleInput.closest('.modal-overlay')?.classList.contains('hidden'))return false;
                        if(!videoPath.test(video)){showToast('The upload did not return a playable video.');return false;}
                        const next={id:entry.id||crypto.randomUUID(),title:name,description,video,checkout};
                        if(existing){
                            const index=courses.indexOf(existing);
                            if(index<0)return false;
                            courses[index]=next;
                        }else courses.push(next);
                        save();
                    }finally{saving=false;}
                }});
        }
    }

    window.NexoviaCourses=Object.freeze({render});
})();

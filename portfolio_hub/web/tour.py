"""Owner publishing and range-aware delivery for the public introduction."""
from contextlib import closing
import re
import secrets
from flask import abort, redirect, render_template, request, send_file, send_from_directory

from .intro import TOUR
from .pages import public_home
from .tour_video import release_cards, release_video

MAX_VIDEO = 24 * 1024 * 1024
DEFAULT_BLURB = 'See what each template lets you do, from sharing creative work to running a classroom or documenting a team project.'
CUE = re.compile(r'(\d{2}):([0-5]\d):([0-5]\d)\.(\d{3}) --> (\d{2}):([0-5]\d):([0-5]\d)\.(\d{3})')


def captions_text(raw):
    text=raw.replace('\r\n','\n').strip()
    if not text.startswith('WEBVTT\n\n') or len(text)>90_000:
        raise ValueError('Provide English WebVTT captions beginning with WEBVTT and a blank line.')
    cues=[]
    last_end=0
    for block in re.split(r'\n[ \t]*\n',text)[1:]:
        timing,_,words=block.partition('\n')
        match=CUE.fullmatch(timing)
        if not match or not words.strip() or any(ch in words for ch in '<>\0'):
            raise ValueError('Use plain-text cues with hh:mm:ss.mmm timestamps.')
        h,m,s,ms,h2,m2,s2,ms2=map(int,match.groups())
        start=((h*60+m)*60+s)*1000+ms
        end=((h2*60+m2)*60+s2)*1000+ms2
        if start<last_end or start>=end:raise ValueError('Keep captions in playback order.')
        last_end=end
        cues.append(' '.join(words.split()))
    if not cues:raise ValueError('Add at least one caption.')
    return ' '.join(cues)


def mp4_container(raw):
    offset=0
    boxes=set()
    while offset+8<=len(raw):
        size=int.from_bytes(raw[offset:offset+4],'big')
        kind=raw[offset+4:offset+8]
        if offset==0 and kind!=b'ftyp':return False
        header=8
        if size==1:
            size=int.from_bytes(raw[offset+8:offset+16],'big')
            header=16
        elif size==0:size=len(raw)-offset
        if size<header or offset+size>len(raw):return False
        boxes.add(kind)
        offset+=size
    return offset==len(raw) and {b'ftyp',b'mdat',b'moov'}<=boxes


def tour_tables(c):
    c.execute("""CREATE TABLE IF NOT EXISTS introduction(id INTEGER PRIMARY KEY CHECK(id=1),
      revision INTEGER NOT NULL,blurb TEXT NOT NULL,preview INTEGER NOT NULL,captions TEXT,video BLOB)""")


def metadata(c):
    tour_tables(c)
    row=c.execute('SELECT revision,blurb,preview,captions,video IS NOT NULL FROM introduction WHERE id=1').fetchone()
    return row or (0,DEFAULT_BLURB,1,None,0)


def featured_examples(snapshot):
    items=[]
    for portfolio in snapshot.get('portfolios',[]):
        if not (portfolio.get('showcased') or portfolio.get('showcasedProjects')):
            continue
        banner=portfolio.get('banner') or {}
        image=banner.get('image','')
        if not isinstance(image,str) or not re.fullmatch(r'/media/image/[a-f0-9]{40}\.(?:jpg|jpeg|png|webp|gif)',image):
            image=''
        items.append({'id':portfolio['id'],'title':banner.get('title') or 'Featured portfolio',
                      'subtitle':banner.get('subtitle',''),'image':image})
        if len(items)==3:
            break
    return items


def register_tour(app,root,db,is_owner,owner_recent,csrf,public_snapshot):
    shipped=root/'static'/'intro'
    default_captions=(shipped/'nexovia-tour.vtt').read_text(encoding='utf-8-sig')

    @app.get('/intro')
    def intro_page():
        with closing(db()) as c:
            revision,blurb,preview,captions,_=metadata(c)
        return render_template('intro.html',title='Getting started with Nexovia Hub',home=public_home(),tour=TOUR,
            custom_text=captions_text(captions) if captions else '',blurb=blurb,preview=preview,
            editor=is_owner(),cards=release_cards(root),revision=revision,
            examples=featured_examples(public_snapshot()))

    @app.route('/intro/edit',methods=['GET','POST'])
    def edit_intro():
        if not is_owner():abort(403)
        if request.method=='POST' and not owner_recent():abort(403,'Verify your owner two-factor authentication and retry.')
        with closing(db()) as c,c:
            if request.method=='GET':
                revision,blurb,preview,captions,custom=metadata(c)
                return render_template('intro_edit.html',title='Edit introduction',revision=revision,blurb=blurb,
                    preview=preview,captions=captions or default_captions,custom=custom,csrf=csrf())
            request.max_content_length=MAX_VIDEO+350_000
            form=request.form
            if not secrets.compare_digest(form.get('csrf','').encode(),csrf().encode()):abort(403)
            revision=form.get('revision',type=int)
            reset=form.get('action')=='restore'
            blurb=form.get('blurb','').strip()
            preview=int(form.get('preview')=='1')
            raw=None
            captions=form.get('captions','').replace('\r\n','\n').strip()+'\n'
            if not reset:
                if not 1<=len(blurb)<=380:abort(400,'Enter a description of up to 380 characters.')
                try:captions_text(captions)
                except ValueError as exc:abort(400,str(exc))
                upload=request.files.get('movie')
                if upload and upload.filename:
                    from portfolio_hub.upload_scan import scan_upload
                    scan_upload(upload, MAX_VIDEO)
                    raw=upload.stream.read(MAX_VIDEO+1)
                    if len(raw)>MAX_VIDEO:abort(413)
                    if not mp4_container(raw):abort(400,'Choose an MP4 video.')
                    if form.get('matched')!='1':abort(400,'Confirm the captions match the new video.')
            tour_tables(c)
            c.execute('BEGIN IMMEDIATE')
            current=metadata(c)
            if revision!=current[0]:abort(409,'Another edit was saved. Reload before publishing.')
            c.execute('INSERT OR IGNORE INTO introduction VALUES (1,0,?,1,NULL,NULL)',(DEFAULT_BLURB,))
            if reset:
                c.execute('UPDATE introduction SET revision=revision+1,blurb=?,preview=1,captions=NULL,video=NULL WHERE id=1',(DEFAULT_BLURB,))
            else:
                stored=None if raw is None and not current[4] and captions.strip()==default_captions.strip() else captions
                c.execute('UPDATE introduction SET revision=revision+1,blurb=?,preview=?,captions=?,video=COALESCE(?,video) WHERE id=1',(blurb,preview,stored,raw))
        return redirect('/intro',303)

    @app.get('/intro-video')
    def intro_video():
        with closing(db()) as c,c:
            tour_tables(c)
            c.execute('BEGIN')
            row=c.execute('SELECT length(video),revision FROM introduction WHERE id=1').fetchone()
            if row and row[0]:
                length,revision=row
                etag='intro-'+str(revision)
                requested=request.range
                if request.headers.get('If-Range') and request.if_range.etag!=etag:
                    requested=None
                bounds=requested.range_for_length(length) if requested else (0,length)
                if bounds is None:
                    return '',416,{'Content-Range':f'bytes */{length}'}
                start,end=bounds
                body=b''
                if request.method!='HEAD':
                    body=c.execute('SELECT substr(video,?,?) FROM introduction WHERE id=1',(start+1,end-start)).fetchone()[0]
                response=app.response_class(body,status=206 if requested else 200,mimetype='video/mp4')
                response.content_length=end-start
                response.headers['Accept-Ranges']='bytes'
                response.set_etag(etag)
                if requested:response.headers['Content-Range']=f'bytes {start}-{end-1}/{length}'
                return response
        return send_from_directory(shipped,'nexovia-tour.mp4',mimetype='video/mp4',conditional=True)

    @app.get('/intro-captions')
    def intro_captions():
        with closing(db()) as c:
            captions=metadata(c)[3] or default_captions
        return app.response_class(captions,mimetype='text/vtt')

    @app.get('/intro-updates.mp4')
    def intro_updates():
        cards=release_cards(root)
        if not cards:abort(404)
        movie=release_video(cards,request.args.get('theme')=='dark')
        return send_file(movie,mimetype='video/mp4',download_name='nexovia-release-tour.mp4',conditional=True)


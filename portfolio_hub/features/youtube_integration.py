"""YouTube consent, streaming workspace, and account-scoped Analytics routes."""
import hashlib
import json
import os
import re
import secrets
import time
from collections import OrderedDict, deque
from contextlib import closing
from datetime import datetime
from threading import Lock
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request
from portfolio_hub.web.outbound import urlopen

from flask import Blueprint, abort, jsonify, request, session

from . import youtube_analytics as youtube_oauth
from .youtube_connections import CredentialCipher, read_connection, record_consent, remove_connection, save_credential


STREAM_REFRESH_DEFAULT=60
STREAM_REFRESH_FASTEST=30
STREAM_REFRESH_SLOWEST=300
STREAM_METADATA_LOCK=Lock()
STREAM_METADATA=OrderedDict()
STREAM_METADATA_IN_FLIGHT=set()
STREAM_METADATA_REQUESTS=deque()
YOUTUBE_REVIEWED_REVISION='2026-12-15'
YOUTUBE_POLICY_VERSION='youtube-2026-12-16-v3'
YOUTUBE_POLICY_HISTORY='https://developers.google.com/youtube/terms/revision-history?hl=en'
YOUTUBE_POLICY_MONTHS='January February March April May June July August September October November December'.split()
YOUTUBE_POLICY_LOCK=Lock()
YOUTUBE_POLICY_CACHE={'state':'unchecked','observed':None,'next_check':0}


def youtube_policy_revision(html):
    dates=[]
    for heading in re.findall(r'<h3\b[^>]*>(.*?)</h3>',html,re.I|re.S):
        text=re.sub(r'<[^>]+>','',heading).strip()
        match=re.fullmatch(r'([A-Za-z]+) (\d{1,2}), (\d{4})',text)
        if match and match[1] in YOUTUBE_POLICY_MONTHS:
            dates.append(datetime(int(match[3]),YOUTUBE_POLICY_MONTHS.index(match[1])+1,int(match[2])).date().isoformat())
    return max(dates,default=None)


def youtube_enabled():
    return os.environ.get('YOUTUBE_INTEGRATION_ENABLED')=='1' and os.environ.get('YOUTUBE_INTEGRATION_DISABLED')!='1'


def youtube_policy_status():
    if not youtube_enabled():
        return {'state':'disabled','observed':None}
    now=time.monotonic()
    with YOUTUBE_POLICY_LOCK:
        if now>=YOUTUBE_POLICY_CACHE['next_check']:
            observed=None
            try:
                page=Request(YOUTUBE_POLICY_HISTORY,headers={'Accept-Language':'en','User-Agent':'Nexovia-Hub/1.0'})
                with urlopen(page,timeout=4) as response:
                    observed=youtube_policy_revision(response.read(2_000_000).decode('utf-8',errors='replace'))
            except HTTPError as error:
                error.close()
            except (OSError,ValueError):
                pass
            state='unverified' if not observed else 'review_required' if observed!=YOUTUBE_REVIEWED_REVISION else 'ready'
            YOUTUBE_POLICY_CACHE.update(state=state,observed=observed,next_check=now+(21600 if observed else 300))
        return {key:YOUTUBE_POLICY_CACHE[key] for key in ('state','observed')}


YOUTUBE_ANALYTICS_LOCK=Lock()
YOUTUBE_ANALYTICS_FLOWS={}
YOUTUBE_ANALYTICS_TOKENS={}


def prune_youtube_analytics(now):
    for entries in (YOUTUBE_ANALYTICS_FLOWS,YOUTUBE_ANALYTICS_TOKENS):
        for key in [key for key,entry in entries.items() if entry['expires']<=now]:
            del entries[key]


def forget_youtube_analytics(sid):
    if not sid:
        return None
    with YOUTUBE_ANALYTICS_LOCK:
        for key in [key for key,entry in YOUTUBE_ANALYTICS_FLOWS.items() if entry['sid']==sid]:
            del YOUTUBE_ANALYTICS_FLOWS[key]
        entry=YOUTUBE_ANALYTICS_TOKENS.pop(sid,None)
        return entry['token'] if entry else None






def stream_video_id(value):
    if not isinstance(value,str) or len(value)>500:
        return ''
    try:
        url=urlsplit(value.strip())
        if url.scheme!='https' or url.username or url.password or url.port is not None:
            return ''
    except ValueError:
        return ''
    if url.hostname=='youtu.be':
        match=re.fullmatch(r'/([A-Za-z0-9_-]{11})/?',url.path)
        return match[1] if match else ''
    if url.hostname not in ('youtube.com','www.youtube.com','m.youtube.com'):
        return ''
    if url.path=='/watch':
        values=parse_qs(url.query).get('v',[])
        return values[0] if len(values)==1 and re.fullmatch(r'[A-Za-z0-9_-]{11}',values[0]) else ''
    match=re.fullmatch(r'/(?:live|shorts|embed)/([A-Za-z0-9_-]{11})/?',url.path)
    return match[1] if match else ''


def youtube_stream_metadata(video,refresh,api_key):
    now=time.monotonic()
    with STREAM_METADATA_LOCK:
        while STREAM_METADATA and now-next(iter(STREAM_METADATA.values()))[0]>=3600:
            STREAM_METADATA.popitem(last=False)
        cached=STREAM_METADATA.get(video)
        ttl=max(refresh,120) if cached and cached[1]['state']=='unavailable' else refresh
        if cached and now-cached[0]<ttl:
            return cached[1]
        while STREAM_METADATA_REQUESTS and now-STREAM_METADATA_REQUESTS[0]>=3600:
            STREAM_METADATA_REQUESTS.popleft()
        if video in STREAM_METADATA_IN_FLIGHT or len(STREAM_METADATA_REQUESTS)>=120:
            if cached and now-cached[0]<3600:
                return {**cached[1],'stale':True}
            return {'state':'waiting'}
        STREAM_METADATA_REQUESTS.append(now)
        STREAM_METADATA_IN_FLIGHT.add(video)
    result={'state':'unavailable'}
    try:
        query=urlencode({'part':'snippet,liveStreamingDetails,status','id':video,
                         'fields':'items(snippet(title,liveBroadcastContent),liveStreamingDetails(actualStartTime,actualEndTime,scheduledStartTime),status(embeddable,madeForKids))'})
        api_request=Request('https://www.googleapis.com/youtube/v3/videos?'+query,
                            headers={'X-Goog-Api-Key':api_key})
        with urlopen(api_request,timeout=5) as response:
            items=json.loads(response.read(65536)).get('items',[])
        if items:
            snippet=items[0].get('snippet',{})
            details=items[0].get('liveStreamingDetails',{})
            kind=snippet.get('liveBroadcastContent')
            if details.get('actualEndTime'):
                state='ended'
            elif kind=='live' or details.get('actualStartTime'):
                state='live'
            elif kind=='upcoming' or details.get('scheduledStartTime'):
                state='upcoming'
            else:
                state='video'
            status=items[0].get('status',{})
            result={'state':state,'title':snippet.get('title',''),
                    'embeddable':status.get('embeddable'),'made_for_kids':status.get('madeForKids'),
                    'starts_at':details.get('scheduledStartTime'),'checked_at':time.time()}
        else:
            result={'state':'unavailable'}
    except HTTPError as error:
        error.close()
    except (OSError,ValueError,TypeError):
        pass
    finally:
        with STREAM_METADATA_LOCK:
            STREAM_METADATA[video]=(time.monotonic(),result)
            STREAM_METADATA.move_to_end(video)
            while len(STREAM_METADATA)>256:
                STREAM_METADATA.popitem(last=False)
            STREAM_METADATA_IN_FLIGHT.discard(video)
    return result


def create_youtube_blueprint(
    *,db,csrf,profile_actor,access_tables,access_identity,account_preset,
    workspace_tables,account_overrides,access_event,account_quota,secret_key,
):
    bp=Blueprint('youtube_integration',__name__)

    credentials=CredentialCipher(secret_key)

    def youtube_agreed(connection=None, account=None):
        if connection is None:
            with closing(db()) as connection, connection:
                account,_=profile_actor(connection)
                return youtube_agreed(connection,account)
        if not account:
            return session.get('youtube_policy')==YOUTUBE_POLICY_VERSION
        agreement=read_connection(connection,account)
        return bool(agreement and agreement[0]==YOUTUBE_POLICY_VERSION)

    def disconnect(account):
        session.pop('youtube_policy',None)
        session.pop('youtube_analytics_state',None)
        if not account:
            return True
        with closing(db()) as connection, connection:
            removed=remove_connection(connection,account)
            workspace_tables(connection)
            connection.execute("UPDATE streaming_workspaces SET video='' WHERE kid=?",(account,))
        with YOUTUBE_ANALYTICS_LOCK:
            for entries in (YOUTUBE_ANALYTICS_FLOWS,YOUTUBE_ANALYTICS_TOKENS):
                for key in [key for key,entry in entries.items() if entry['kid']==account]:
                    del entries[key]
        token=credentials.open(account,removed[0]) if removed else None
        return youtube_oauth.revoke(token) if token else True

    @bp.route('/api/youtube-policy',methods=['GET','POST'])
    def youtube_policy():
        if request.method=='POST':
            if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):
                return jsonify(error='Invalid security token.'),403
            body=request.get_json(silent=True)
            if not isinstance(body,dict) or body.get('action') not in ('accept','revoke'):
                return jsonify(error='Invalid YouTube policy action.'),400
            if body['action']=='revoke':
                with closing(db()) as connection, connection:
                    account,_=profile_actor(connection)
                return jsonify(accepted=False,google_revoked=disconnect(account))
            if body.get('version')!=YOUTUBE_POLICY_VERSION:
                return jsonify(error='The YouTube policy changed. Reopen it before you agree.'),409
            if youtube_policy_status()['state']!='ready':
                return jsonify(error='YouTube features are paused while the platform checks the current policies.'),503
            with closing(db()) as connection, connection:
                account,_=profile_actor(connection)
                if account:
                    record_consent(connection,account,YOUTUBE_POLICY_VERSION)
                else:
                    session['youtube_policy']=YOUTUBE_POLICY_VERSION
        status=youtube_policy_status()
        return jsonify(version=YOUTUBE_POLICY_VERSION,reviewed_revision=YOUTUBE_REVIEWED_REVISION,
                       accepted=youtube_agreed(),player_configured=bool(os.environ.get('YOUTUBE_DATA_API_KEY')),**status)

    @bp.post('/api/youtube-player')
    def youtube_player():
        if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):
            return jsonify(error='Invalid security token.'),403
        if not youtube_agreed():
            return jsonify(error='Agree to the YouTube policy before loading the player.'),428
        if youtube_policy_status()['state']!='ready':
            return jsonify(error='Embedded playback is paused while the platform checks YouTube’s policies.'),503
        body=request.get_json(silent=True)
        video=body.get('video') if isinstance(body,dict) else None
        if not isinstance(video,str) or not re.fullmatch(r'[A-Za-z0-9_-]{11}',video):
            return jsonify(error='Invalid YouTube video.'),400
        api_key=os.environ.get('YOUTUBE_DATA_API_KEY')
        if not api_key:
            return jsonify(error='The site cannot verify playback eligibility yet. Open the video on YouTube.'),503
        info=youtube_stream_metadata(video,STREAM_REFRESH_DEFAULT,api_key)
        if info.get('stale') or info.get('made_for_kids') is not False or info.get('embeddable') is not True:
            return jsonify(error='This video is available as an external link. In-site playback eligibility could not be confirmed.'),409
        return jsonify(src='https://www.youtube-nocookie.com/embed/'+video)

    @bp.get(youtube_oauth.CALLBACK_PATH)
    def youtube_analytics_callback():
        # This first request can arrive without the Strict session cookie.
        # It records the provider's response but never exchanges it for a token.
        if not youtube_enabled():return 'The YouTube integration is paused.',503
        key=request.args.get('state','')
        code=request.args.get('code','')
        with YOUTUBE_ANALYTICS_LOCK:
            prune_youtube_analytics(time.time())
            flow=YOUTUBE_ANALYTICS_FLOWS.get(key)
            if not flow or 'code' in flow:
                return 'This YouTube connection expired. Start again from Nexovia Hub.',400
            flow['code']=code if 1<=len(code)<=4096 and not request.args.get('error') else ''
        return """<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1"><title>Return to Nexovia Hub</title>
    <main><h1>Return to Nexovia Hub</h1><p>Finish the YouTube connection from your original signed-in session.</p>
    <a href="/?youtube_analytics=return">Continue to Nexovia Hub</a></main></html>"""

    @bp.route('/api/youtube-analytics',methods=['GET','POST'])
    def youtube_private_analytics():
        with closing(db()) as connection, connection:
            actor,identity=profile_actor(connection)
            if not actor:
                abort(403)
            saved=read_connection(connection,actor)
            streaming=bool(identity and account_preset(connection,actor)=='special_creator')
        sid=session.get('sid' if actor=='owner' else 'access_sid')
        if not sid:
            abort(403)
        config=youtube_oauth.configuration()
        now=time.time()
        accepted=bool(saved and saved[0]==YOUTUBE_POLICY_VERSION)
        generation=saved[1] if saved else None
        refresh_token=credentials.open(actor,saved[2],config[0]) if saved and config else None
        if request.method=='GET' and request.args.get('report')!='1':
            return jsonify(configured=bool(config),connected=bool(refresh_token),accepted=accepted,
                           stored=bool(saved and saved[2]),streaming=streaming,paused=not youtube_enabled())
        if request.method=='POST':
            if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):
                abort(403)
            body=request.get_json(silent=True)
            action=body.get('action') if isinstance(body,dict) else None
            if action=='disconnect':
                return jsonify(connected=False,accepted=False,google_revoked=disconnect(actor))
            if action not in ('connect','finish'):
                return jsonify(error='Invalid YouTube Analytics action.'),400
        if not youtube_enabled():return jsonify(error='The YouTube integration is paused.'),503
        if not config:
            return jsonify(error='YouTube Analytics is not configured.'),503
        if not accepted:
            return jsonify(error='Agree to the YouTube integration policy first.'),428
        if youtube_policy_status()['state']!='ready':
            return jsonify(error='YouTube Analytics is paused pending policy review.'),503

        def still_connected(connection):
            active,_=profile_actor(connection)
            current=read_connection(connection,actor)
            return active==actor and current and current[1]==generation

        if request.method=='GET':
            if not refresh_token:
                return jsonify(error='Connect your YouTube account first.'),409
            with YOUTUBE_ANALYTICS_LOCK:
                prune_youtube_analytics(now)
                entry=YOUTUBE_ANALYTICS_TOKENS.get(sid)
                if not entry or entry['kid']!=actor or entry['generation']!=generation:
                    entry={'kid':actor,'generation':generation,'token':None,'expires':now+3600,'last_report':0}
                    if len(YOUTUBE_ANALYTICS_TOKENS)>=256:
                        YOUTUBE_ANALYTICS_TOKENS.pop(next(iter(YOUTUBE_ANALYTICS_TOKENS)))
                    YOUTUBE_ANALYTICS_TOKENS[sid]=entry
                if now-entry['last_report']<15:
                    return jsonify(error='Wait 15 seconds before refreshing the report.'),429
                entry['last_report']=now
                token=entry['token']
            if not token:
                try:
                    token,ttl,replacement=youtube_oauth.refresh(config,refresh_token)
                except youtube_oauth.GoogleError as error:
                    if error.status in (400,401):
                        with closing(db()) as connection, connection:
                            connection.execute("""UPDATE youtube_connections SET credential=NULL
                                WHERE kid=? AND generation=? AND credential=?""",(actor,generation,saved[2]))
                        return jsonify(error='Google authorization expired. Reconnect your YouTube account.'),403
                    return jsonify(error='Google could not refresh the connection. Try again later.'),502
                with closing(db()) as connection, connection:
                    if not still_connected(connection):
                        return jsonify(error='The YouTube connection changed. Try again.'),409
                    if replacement:
                        credential=credentials.seal(actor,config[0],replacement)
                        save_credential(connection,actor,generation,saved[2],credential)
                with YOUTUBE_ANALYTICS_LOCK:
                    if YOUTUBE_ANALYTICS_TOKENS.get(sid) is not entry:
                        return jsonify(error='The YouTube session changed. Try again.'),409
                    entry.update(token=token,expires=time.time()+max(1,ttl-10))
            try:
                report=youtube_oauth.channel_report(token)
            except youtube_oauth.GoogleError as error:
                if error.status==401:
                    forget_youtube_analytics(sid)
                    return jsonify(error='The Google access token expired. Refresh the report to retry.'),409
                return jsonify(error='Google could not return a channel report. Check channel access and API setup.'),502
            with closing(db()) as connection, connection:
                if not still_connected(connection):
                    return jsonify(error='The YouTube connection changed before the report finished.'),409
            return jsonify(report)
        if action=='connect':
            if refresh_token:
                return jsonify(error='Disconnect the current YouTube account first.'),409
            state=secrets.token_urlsafe(32)
            verifier=secrets.token_urlsafe(48)
            with YOUTUBE_ANALYTICS_LOCK:
                prune_youtube_analytics(now)
                for key in [key for key,entry in YOUTUBE_ANALYTICS_FLOWS.items() if entry['sid']==sid]:
                    del YOUTUBE_ANALYTICS_FLOWS[key]
                if len(YOUTUBE_ANALYTICS_FLOWS)>=256:
                    return jsonify(error='YouTube connections are temporarily busy.'),503
                YOUTUBE_ANALYTICS_FLOWS[state]={'sid':sid,'kid':actor,'generation':generation,
                                                'verifier':verifier,'expires':now+600}
            session['youtube_analytics_state']=state
            return jsonify(url=youtube_oauth.authorize_url(config,state,verifier))
        state=session.get('youtube_analytics_state','')
        with YOUTUBE_ANALYTICS_LOCK:
            prune_youtube_analytics(now)
            flow=YOUTUBE_ANALYTICS_FLOWS.get(state)
            if (not flow or flow['sid']!=sid or flow['kid']!=actor or flow['generation']!=generation
                    or 'code' not in flow):
                return jsonify(error='No completed Google approval exists for this session. Start again.'),409
            del YOUTUBE_ANALYTICS_FLOWS[state]
        session.pop('youtube_analytics_state',None)
        if not flow['code']:
            return jsonify(error='Google approval was cancelled.'),400
        try:
            token,ttl,refresh_token=youtube_oauth.exchange(config,flow['code'],flow['verifier'])
        except youtube_oauth.GoogleError:
            return jsonify(error='Google approval could not be completed. Check the redirect and permissions.'),502
        credential=credentials.seal(actor,config[0],refresh_token)
        with closing(db()) as connection, connection:
            if not still_connected(connection) or not save_credential(connection,actor,generation,saved[2],credential):
                return jsonify(error='The YouTube connection changed. Try again.'),409
        with YOUTUBE_ANALYTICS_LOCK:
            prune_youtube_analytics(time.time())
            if len(YOUTUBE_ANALYTICS_TOKENS)>=256:
                YOUTUBE_ANALYTICS_TOKENS.pop(next(iter(YOUTUBE_ANALYTICS_TOKENS)))
            YOUTUBE_ANALYTICS_TOKENS[sid]={'kid':actor,'generation':generation,'token':token,
                                         'expires':time.time()+max(1,ttl-10),'last_report':0}
        return jsonify(connected=True)

    @bp.route('/api/streaming-workspace',methods=['GET','POST'])
    def streaming_workspace():
        with closing(db()) as c,c:
            access_tables(c)
            if request.method=='POST':
                c.execute('BEGIN IMMEDIATE')
            identity=access_identity(c)
            if not identity or account_preset(c,identity[0])!='special_creator':
                return jsonify(error='Verified Creator access is required.'),403
            kid=identity[0]
            workspace_tables(c)
            overrides=account_overrides(c,kid)
            minimum=overrides.get('stream_refresh_min') or STREAM_REFRESH_DEFAULT
            row=c.execute('SELECT video,refresh FROM streaming_workspaces WHERE kid=?',(kid,)).fetchone()
            video,refresh=row if row else ('',max(minimum,STREAM_REFRESH_DEFAULT))
            if request.method=='POST':
                if not secrets.compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):
                    return jsonify(error='Invalid security token.'),403
                body=request.get_json(silent=True)
                if not isinstance(body,dict):
                    return jsonify(error='Invalid stream settings.'),400
                url=body.get('url')
                video=stream_video_id(url)
                refresh=body.get('refresh')
                if url!='' and not video:
                    return jsonify(error='Enter a direct HTTPS YouTube video or livestream link.'),400
                if type(refresh) is not int or not minimum<=refresh<=STREAM_REFRESH_SLOWEST:
                    return jsonify(error=f'Choose a refresh interval from {minimum} to {STREAM_REFRESH_SLOWEST} seconds.'),400
                if video and (not youtube_agreed(c,kid) or youtube_policy_status()['state']!='ready'):
                    return jsonify(error='A current YouTube agreement is required to connect a stream.'),428
                c.execute('INSERT OR REPLACE INTO streaming_workspaces VALUES (?,?,?)',(kid,video,refresh))
                access_event(c,kid,'streaming workspace settings updated')
            refresh=max(minimum,refresh)
            storage=account_quota(c,kid)
            used=c.execute("SELECT COALESCE(SUM(size),0) FROM account_media WHERE kid=? AND team=''",(kid,)).fetchone()[0]
        api_key=os.environ.get('YOUTUBE_DATA_API_KEY')
        if request.method=='POST':
            return jsonify(ok=True)
        integration_ready=youtube_agreed() and youtube_policy_status()['state']=='ready'
        metadata=youtube_stream_metadata(video,refresh,api_key) if video and api_key and integration_ready else None
        return jsonify(video=video,refresh=refresh,min_refresh=minimum,max_refresh=STREAM_REFRESH_SLOWEST,
                       metadata_enabled=bool(api_key) and integration_ready,metadata=metadata,storage_limit=storage,storage_used=used,
                       upload_override_mb=overrides.get('upload'))

    return bp

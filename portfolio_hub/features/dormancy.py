"""Creator inactivity notices and expiry after two delivered reminders."""
from contextlib import closing
from datetime import datetime, timezone
from calendar import monthrange
import json
import time
from ..web.origin import public_origin

DAY = 86400
PREFIX = 'dormant-creator:'
ELIGIBLE = """
    SELECT k.id,COALESCE(k.last_login,k.created) AS activity,e.address
    FROM access_keys k
    JOIN account_credentials a ON a.kid=k.id
    JOIN account_email e ON e.kid=k.id
    WHERE COALESCE(k.last_login,k.created)<=? AND k.id!='owner' AND k.status='active' AND e.address IS NOT NULL AND e.address!=''
    AND NOT EXISTS (SELECT 1 FROM managers m WHERE m.kid=k.id)
    AND NOT EXISTS (SELECT 1 FROM access_sessions s WHERE s.kid=k.id AND s.expires>?)
    AND NOT EXISTS (SELECT 1 FROM auth_incidents i WHERE i.kid=k.id AND i.restriction!='none')
    AND NOT EXISTS (SELECT 1 FROM creator_deletion_requests d WHERE d.kid=k.id)
"""


def anniversary(activity):
    start = datetime.fromtimestamp(activity,timezone.utc)
    year = start.year + 3
    return start.replace(year=year,day=min(start.day,monthrange(year,start.month)[1])).timestamp()


def eligible(c, now):
    return c.execute(ELIGIBLE,(now-(3*365-31)*DAY,now)).fetchall()


def records(c):
    return {key.removeprefix(PREFIX):json.loads(value) for key,value in
            c.execute('SELECT name,value FROM state WHERE name LIKE ?',(PREFIX+'%',))}


def read(c,kid):
    row=c.execute('SELECT value FROM state WHERE name=?',(PREFIX+kid,)).fetchone()
    return json.loads(row[0]) if row else None


def write(c,kid,notice):
    c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(PREFIX+kid,json.dumps(notice)))


def reminders(db,send,can_expire,clock=time.time):
    now=clock()
    with closing(db()) as c,c:
        candidates=[]
        previous=records(c)
        for kid,activity,address in eligible(c,now):
            if anniversary(activity)>now+30*DAY or not can_expire(c,kid):
                continue
            seen,first,final,retry=previous.get(kid,[None,None,None,0])
            if seen!=activity:
                first=final=None
            elif retry>now:
                continue
            if final is None and (first is None or first+23*DAY<=now):
                candidates.append((kid,activity,address,30 if first is None else 7))
            if len(candidates)>=20:
                break
    for kid,activity,address,days in candidates:
        with closing(db()) as c,c:
            c.execute('BEGIN IMMEDIATE')
            notice=read(c,kid)
            if notice is None or notice[0]!=activity:
                notice=[activity,None,None,0]
            if notice[3]>now or (notice[1] is not None if days==30 else notice[2] is not None):
                continue
            notice[3]=now+3600
            write(c,kid,notice)
        try:
            send(address,'Your inactive Nexovia Hub account',
                 f'Your account is scheduled for deletion after at least {days} days because it has been inactive for about three years. '
                 'To keep it, sign in at '+public_origin()+'/sign-in. '
                 'If you need help, use '+public_origin()+'/privacy-request. Never share sign-in codes.',
                 idempotency_key=f'dormancy-{kid}-{activity}-{days}')
        except Exception:
            continue
        with closing(db()) as c,c:
            c.execute('BEGIN IMMEDIATE')
            notice=read(c,kid)
            if notice and notice[0]==activity and notice[3]==now+3600:
                notice[1 if days==30 else 2]=clock()
                write(c,kid,notice)


def due(c,now,can_expire):
    notified={kid:activity for kid,(activity,_,final,_) in records(c).items()
              if final is not None and final<=now-7*DAY}
    if not notified:
        return []
    return [kid for kid,activity,_ in eligible(c,now)
            if notified.get(kid)==activity and anniversary(activity)<=now and can_expire(c,kid)][:20]

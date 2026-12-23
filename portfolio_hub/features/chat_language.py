"""Apply language rules to direct and team messages before saving their text."""

from collections import Counter
import json
import math
import re
import time

from flask import abort, jsonify

from . import content_language
from .age_safety import managed_age_status


# Whole phrases avoid flagging ordinary discussions of these topics.
ABUSE = (
    "i will kill you",
    "i will hurt you",
    "i will dox you",
    "i will doxx you",
    "i will leak your address",
    "i will leak your photos",
    "i will find and hurt you",
    "i hope you die",
    "you deserve to die",
    "go die in a fire",
    "drop dead already",
    "you are worthless",
    "you are a waste of space",
    "nobody wants you here",
    "everyone hates you",
    "you are human trash",
    "you are a pathetic loser",
    "you worthless idiot",
    "you disgusting freak",
    "you piece of garbage",
    "you piece of shit",
    "go back to your country",
    "send me nudes",
    "send your nudes",
    "ik vermoord je",
    "ik maak je af",
    "ik ga je vermoorden",
    "ik ga je pijn doen",
    "ik ga je doxen",
    "ik ga je doxxen",
    "ik lek je adres",
    "ik hoop dat je doodgaat",
    "je verdient de dood",
    "val toch dood",
    "rot toch op",
    "je bent waardeloos",
    "niemand wil jou hier",
    "iedereen haat je",
    "je bent een mislukkeling",
    "je bent een stuk vuil",
    "ga terug naar je eigen land",
    "stuur me naaktfoto's",
    "kankerlijer",
    "kankerwijf",
    "kankermongool",
    "tyfuslijer",
    "tyfuswijf",
    "teringlijer",
    "teringwijf",
    "kutmongool",
    "kkmongool",
    "kkhond",
    'kys', 'kill yourself', 'go kill yourself', 'pleeg zelfmoord', 'maak jezelf dood',
         'retard', 'retarded', 'kutwijf', 'hoerenjong', 'kkr', 'kkwijf', 'kkhoer', 'stfu', 'gtfo')
ADULT_ONLY = ('fuck', 'fucks', 'fucking', 'fucked', 'fucker', 'fuckers', 'motherfucker',
              'motherfuckers', 'cunt', 'cunts', 'shit', 'shits', 'shitty', 'bullshit',
              'bitch', 'bitches', 'asshole', 'assholes', 'kut', 'klote', 'godverdomme')
SUPPORT = ('suicide', 'suicidal', 'self harm', 'self-harm', 'kill myself', 'end my life',
           'want to die', 'zelfmoord', 'zelfdoding', 'suïcidaal', 'zelfbeschadiging',
           'mezelf doden', 'ik wil dood')
SUPPORT_WINDOW = 600
BAN_THRESHOLD = 15
SUSPENSION = 48 * 3600
REPEAT_WINDOW = 30
REPEAT_LIMIT = 4
REPEAT_WORDS = ('lmao', 'lmfao')
CONTEXTS = ('always', 'adults-only', 'repeat')
FAST_SEND_LIMIT = 8
FAST_SEND_WINDOW = 60
FAST_SEND_SUSPENSION = 30 * 60


def pattern(terms):
    phrases=sorted(terms,key=len,reverse=True)
    return re.compile(r'(?<!\w)(?:'+'|'.join(re.escape(term).replace(r'\ ',r'\s+') for term in phrases)+r')(?!\w)',re.IGNORECASE)


ABUSE_PATTERN=pattern(ABUSE)
ADULT_PATTERN=pattern(ADULT_ONLY)
SUPPORT_PATTERN=pattern(SUPPORT)


def tables(c):
    c.execute('CREATE TABLE IF NOT EXISTS chat_filter_terms (term TEXT PRIMARY KEY)')
    c.execute('''CREATE TABLE IF NOT EXISTS chat_language_state (
        kid TEXT PRIMARY KEY, violations INTEGER NOT NULL DEFAULT 0, suspended_until REAL,
        support_count INTEGER NOT NULL DEFAULT 0, support_started REAL NOT NULL DEFAULT 0
    )''')


def settings(c):
    row=c.execute('SELECT value FROM state WHERE name=?',('chat_filter_settings',)).fetchone()
    return json.loads(row[0]) if row else {'repeat_limit':REPEAT_LIMIT,'contexts':{}}


def configured_terms(c):
    contexts=settings(c)['contexts']
    return {term:contexts.get(term,'always') for term, in c.execute('SELECT term FROM chat_filter_terms ORDER BY term')}


def custom_terms(c, context='always'):
    return [term for term, mode in configured_terms(c).items() if mode==context]


def change_settings(c, limit):
    if type(limit) is not int or not 2<=limit<=12:
        abort(400,'Set the repetition limit between 2 and 12.')
    values=settings(c)
    values['repeat_limit']=limit
    c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('chat_filter_settings',json.dumps(values)))


def change_term(c, raw, action, context='always'):
    if not isinstance(raw,str) or len(raw)>100 or action not in ('add','remove') or context not in CONTEXTS:
        abort(400,'Enter a word or short phrase and choose a filter context.')
    term=' '.join(content_language.normalized(raw).casefold().split())
    if not re.fullmatch(r'[^\W_]+(?:[ -][^\W_]+){0,4}',term) or len(term)>60:
        abort(400,'Use letters or numbers in a word or short phrase.')
    values=settings(c)
    if action=='remove':
        c.execute('DELETE FROM chat_filter_terms WHERE term=?',(term,))
        values['contexts'].pop(term,None)
    else:
        terms=configured_terms(c)
        if term not in terms and len(terms)>=200:abort(409,'The custom list can hold up to 200 entries.')
        c.execute('INSERT OR IGNORE INTO chat_filter_terms VALUES (?)',(term,))
        values['contexts'][term]=context
    c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('chat_filter_settings',json.dumps(values)))


def repeated(c, text, actor, scope, channel, excluded=0):
    rules=configured_terms(c)
    words={word for word in REPEAT_WORDS if word not in rules}
    words.update(word for word,mode in rules.items() if mode=='repeat')
    if not words:return False
    matcher=pattern(words)
    counts=Counter(' '.join(match.group().casefold().split()) for match in matcher.finditer(text))
    if not counts:return False
    limit=settings(c)['repeat_limit']
    if max(counts.values())>=limit:return True
    table,room,sender={'team':('team_chat','pid','kid'),'dm':('direct_messages','recipient','sender')}[channel]
    for (body,) in c.execute(f'SELECT body FROM {table} WHERE {sender}=? AND {room}=? AND created>? AND id!=? ORDER BY id DESC LIMIT 12',
                             (actor,scope,time.time()-REPEAT_WINDOW,excluded)):
        for match in matcher.finditer(content_language.normalized(body)):
            word=' '.join(match.group().casefold().split())
            if word in counts:
                counts[word]+=1
                if counts[word]>=limit:return True
    return False


def delay_remaining(c, actor, delay, last=0, attempt=False):
    """Report a cooldown or a chat-only suspension, without ending the session."""
    now=time.time()
    key='chat_send_throttle:'+actor
    row=c.execute('SELECT value FROM state WHERE name=?',(key,)).fetchone()
    record=json.loads(row[0]) if row else {}
    until=record.get('until',0)
    if until>now:
        return math.ceil(until-now),True
    remaining=max(0,math.ceil(last+delay-now)) if delay else 0
    if attempt:
        started=record.get('started',0)
        if remaining:
            count=record.get('count',0)+1 if now-started<FAST_SEND_WINDOW else 1
            if count==1:started=now
            until=now+FAST_SEND_SUSPENSION if count>=FAST_SEND_LIMIT else 0
            c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(key,json.dumps(dict(started=started,count=count,until=until))))
            if until:return FAST_SEND_SUSPENSION,True
        elif row and now-started>=FAST_SEND_WINDOW:
            c.execute('DELETE FROM state WHERE name=?',(key,))
    return remaining,False


def delay_response(remaining, suspended):
    if suspended:
        return jsonify(error=f'Chat sending is paused for {math.ceil(remaining/60)} more minutes after repeated attempts during the delay.',
                       reason='chat_speed_suspended',remaining=remaining),429
    unit='second' if remaining==1 else 'seconds'
    return jsonify(error=f'Wait {remaining} {unit} before sending again.',reason='chat_cooldown',remaining=remaining),429


def adults_only(c, sender, recipient):
    return all(managed_age_status(c,kid)=='adult' for kid in (sender,recipient))


def mask_existing(value, allow_profanity, custom):
    text=content_language.normalized(value)
    clean=ABUSE_PATTERN.sub('****',content_language.PATTERN.sub('****',text))
    if not allow_profanity:clean=ADULT_PATTERN.sub('****',clean)
    if custom:clean=custom.sub('****',clean)
    return value if clean==text else clean


def check(c, kid, value, allow_profanity, access_event, channel=None, scope=None, excluded=0):
    """Return a rejection response, or None when the message may be stored."""
    tables(c)
    text=content_language.normalized(value)
    custom=custom_terms(c)
    if not allow_profanity:custom+=custom_terms(c,'adults-only')
    abusive=content_language.PATTERN.search(text) or ABUSE_PATTERN.search(text)
    crisis=SUPPORT_PATTERN.search(text)
    # A safety disclosure should never add a conduct strike.
    if crisis and not abusive:
        now=time.time()
        c.execute('INSERT OR IGNORE INTO chat_language_state (kid) VALUES (?)',(kid,))
        count,started=c.execute('SELECT support_count,support_started FROM chat_language_state WHERE kid=?',(kid,)).fetchone()
        count=count+1 if now-started<SUPPORT_WINDOW else 1
        if count<=3:
            c.execute('UPDATE chat_language_state SET support_count=?,support_started=? WHERE kid=?',
                      (count,started if count>1 else now,kid))
        return jsonify(error='This message wasn’t sent. If you’re struggling, you can reach out to someone you trust.',
                       reason='chat_support' if count==3 else 'chat_support_held'),422
    if not (abusive or (custom and pattern(custom).search(text)) or (not allow_profanity and ADULT_PATTERN.search(text))):
        if channel and repeated(c,text,kid,scope,channel,excluded):
            return jsonify(error='That word or phrase was repeated too often. Send a shorter message or try again shortly.',
                           reason='chat_repetition'),422
        return None
    if kid=='owner':
        return jsonify(error='This message contains language that is blocked in this chat.'),422
    c.execute('INSERT OR IGNORE INTO chat_language_state (kid) VALUES (?)',(kid,))
    count=c.execute('UPDATE chat_language_state SET violations=violations+1 WHERE kid=? RETURNING violations',(kid,)).fetchone()[0]
    if count==5:
        access_event(c,kid,'Chat language warning')
        return jsonify(error='Warning: five messages were blocked for language. At ten, your account is suspended for 48 hours.',reason='chat_warning'),422
    if count==10 or count>=BAN_THRESHOLD:
        now=time.time()
        banned=count>=BAN_THRESHOLD
        if not banned:
            c.execute('UPDATE chat_language_state SET suspended_until=? WHERE kid=?',(now+SUSPENSION,kid))
        c.execute("UPDATE access_keys SET status=? WHERE id=? AND status='active'",
                  ('banned' if banned else 'chat-suspended',kid))
        c.execute('DELETE FROM access_sessions WHERE kid=?',(kid,))
        access_event(c,kid,'Chat language ban' if banned else 'Chat language 48-hour suspension')
        message=f'Your account was banned after {BAN_THRESHOLD} blocked messages.' if banned else 'Your account is suspended for 48 hours after ten blocked messages.'
        return jsonify(error=message+' You can appeal an account restriction.',reason='chat_restriction'),403
    return jsonify(error='This message contains language that is blocked in this chat.',reason='chat_language'),422


def restore_expired(c, now, kid=None):
    scope=' AND kid=?' if kid is not None else ''
    args=(now,kid) if kid is not None else (now,)
    rows=c.execute('SELECT kid FROM chat_language_state WHERE suspended_until<=?'+scope,args).fetchall()
    for (account,) in rows:
        c.execute("UPDATE access_keys SET status='active' WHERE id=? AND status='chat-suspended'",(account,))
        c.execute('UPDATE chat_language_state SET suspended_until=NULL WHERE kid=?',(account,))
    if kid is None:
        before=now-SUPPORT_WINDOW
        c.execute('DELETE FROM chat_language_state WHERE violations=0 AND support_started<=?',(before,))
        c.execute('UPDATE chat_language_state SET support_count=0,support_started=0 WHERE support_count>0 AND support_started<=?',(before,))

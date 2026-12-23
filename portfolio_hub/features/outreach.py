"""Private moderation report rooms."""
from contextlib import closing
import base64
import hashlib
import hmac
import json
import time

from cryptography.fernet import Fernet


def digest(key, value):
    return hmac.new(key.encode(), ('outreach-v1:'+value).encode(), hashlib.sha256).hexdigest()


def cipher(key):
    return Fernet(base64.urlsafe_b64encode(bytes.fromhex(digest(key, 'notice-key'))))


def clear_room(c, room):
    c.execute('DELETE FROM staff_chat WHERE pid=?', (room,))
    c.execute('DELETE FROM staff_chat_reads WHERE pid=?', (room,))


def case_rooms(c, key, actor, staff):
    rooms = {}

    def add(kind, ref, reporter, respondent):
        for side, person in (('Reporter', reporter), ('Respondent', respondent)):
            if not person or person in ('guest', 'anonymous', 'Publication protection'):
                continue
            if actor is not None and actor != person and (not staff or actor in (reporter, respondent)):
                continue
            code = digest(key, json.dumps([kind, ref, side, person]))
            title = 'Moderation · ' + kind + ' ' + code[:6].upper()
            if staff and actor != person:
                suffix = digest(key, str(ref))[:6] if kind == 'Account' else '#' + str(ref)
                title += ' · ' + side + ' · ' + suffix
            ref_label = digest(key, str(ref))[:6] if kind == 'Account' else str(ref)
            rooms['review:' + code] = (title, person, kind, side, ref_label)

    def rows(sql):
        if staff:
            return c.execute(sql)
        return c.execute('SELECT * FROM (' + sql + ') AS cases WHERE a=? OR b=?', (actor, actor))

    for ref, reporter, respondent in rows(
            'SELECT id,reporter AS a,sender AS b FROM message_reports WHERE resolved=0'):
        add('Chat', ref, reporter, respondent)
    for ref, reporter, respondent in rows(
            'SELECT at,reporter AS a,target AS b FROM account_reports'):
        add('Account', ref, reporter, respondent)
    for ref, reporter, respondent in rows(
            'SELECT m.id,m.reporter AS a,o.kid AS b FROM moderation_cases m '
            'JOIN portfolio_owners o ON o.pid=m.portfolio WHERE m.resolved=0'):
        add('Portfolio', ref, reporter, respondent)
    return rooms


def rooms(c, key, actor, staff, roles, restricted):
    return case_rooms(c, key, actor, staff)


def cleanup(c, key):
    c.execute("DELETE FROM staff_chat WHERE pid LIKE 'review:%' AND created<?", (time.time() - 30 * 86400,))
    c.execute("DELETE FROM staff_chat WHERE pid LIKE 'offer:%'")
    c.execute("DELETE FROM staff_chat_reads WHERE pid LIKE 'offer:%'")
    c.execute("DELETE FROM state WHERE name LIKE 'ftc-offers:%' OR name='sponsor-windows'")
    existing = {row[0] for row in c.execute(
        "SELECT DISTINCT pid FROM staff_chat WHERE pid LIKE 'review:%'")}
    existing.update(row[0] for row in c.execute(
        "SELECT DISTINCT pid FROM staff_chat_reads WHERE pid LIKE 'review:%'"))
    live = set(case_rooms(c, key, None, True))
    for room in existing - live:
        clear_room(c, room)

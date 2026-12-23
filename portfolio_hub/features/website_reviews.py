"""Opt-in website reviews. The support inbox keeps its private feedback workflow."""

from contextlib import closing
from decimal import Decimal
import json
import re
import secrets
import time

from flask import abort, redirect, render_template, request, url_for
from . import public_language


# Keep details in the existing review record so moderation, withdrawal and
# account erasure always apply to the entire submission, including old rows.
PREFIX = 'Nexovia-review-v2|'
WORKFLOWS = {
    'general': ('General use', 'Finding work', 'Ease of use', 'Reliability'),
    'ftc': ('FTC teams', 'Engineering notes', 'Team collaboration', 'Portfolio presentation'),
    'frc': ('FRC teams', 'Robot documentation', 'Team collaboration', 'Event history'),
    'fll': ('FLL teams', 'Project research', 'Mission notes', 'Team presentation'),
    'creative': ('Art & design', 'Layout tools', 'Showcasing work', 'Commissions'),
    'media': ('Photo, film & music', 'Media uploads', 'Playback & previews', 'Credits'),
    'writing': ('Writing & publishing', 'Chapter tools', 'Reader experience', 'Samples'),
    'tech': ('Development & engineering', 'Project tracking', 'Technical documentation', 'Collaboration'),
    'education': ('Teaching & research', 'Organising resources', 'Sharing work', 'Collaboration'),
    'business': ('Freelance & business', 'Service listings', 'Enquiries', 'Follow-up'),
}


def breakdown(body):
    if body.startswith(PREFIX):
        try:
            experience, improve, scores = json.loads(body[len(PREFIX):])
            if (isinstance(experience,str) and isinstance(improve,str) and isinstance(scores,dict)
                    and scores and all(k in WORKFLOWS and isinstance(v,list) and len(v)==3
                    and all(type(n) is int and 0<=n<=50 for n in v) for k,v in scores.items())):
                return dict(body=experience, improve=improve, scores=scores)
        except (ValueError,TypeError,RecursionError):
            pass
    return dict(body=body, improve='', scores={})


PAGE_SIZE = 20
REVIEW_REASONS = (
    'Personal or confidential information',
    'Threats, harassment or abusive language',
    'Spam or unrelated content',
    'No firsthand experience described',
)
REVIEW_DDL = ('CREATE TABLE IF NOT EXISTS website_reviews (kid TEXT PRIMARY KEY, score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 50), '
              'body TEXT NOT NULL, named INTEGER NOT NULL, status TEXT NOT NULL, updated REAL NOT NULL, '
              'revision INTEGER NOT NULL, reason TEXT NOT NULL, labels INTEGER NOT NULL DEFAULT 0)')
REVIEW_INDEX = 'CREATE INDEX IF NOT EXISTS website_reviews_queue ON website_reviews(status,updated,kid)'


def tables(connection):
    connection.execute(REVIEW_DDL)
    connection.execute(REVIEW_INDEX)


def rating(score):
    return f'{Decimal(score) / 10:.1f}'


def published_count(connection):
    tables(connection)
    return connection.execute("SELECT COUNT(*) FROM website_reviews WHERE status='published'").fetchone()[0]


def page_number():
    number = request.args.get('page', 1, type=int)
    if number < 1 or number > 10000:
        abort(404)
    return number


def register(app, db, profile_actor, profile_name, profile_data, managed_age_status,
             public_badges, can_moderate, csrf, policy_accepted, public_home, access_event):

    def display_name(connection, kid):
        if managed_age_status(connection, kid) != 'adult':
            return None
        if profile_data(connection, kid).get('visibility') != 'public':
            return None
        return profile_name(connection, kid)

    def verify_form():
        if not secrets.compare_digest(request.form.get('csrf', '').encode(), csrf().encode()):
            abort(403)

    @app.get('/reviews')
    def website_review_page():
        page = page_number()
        with closing(db()) as connection:
            count = published_count(connection)
            groups = []
            for name, condition in (('Positive reviews', 'score>=40'), ('Critical and mixed reviews', 'score<40')):
                rows = connection.execute(
                    "SELECT kid,score,body,named,labels FROM website_reviews WHERE status='published' AND "
                    + condition + ' ORDER BY updated DESC,kid LIMIT ? OFFSET ?',
                    (PAGE_SIZE+1, (page-1)*PAGE_SIZE),
                ).fetchall()
                items = []
                for kid, score, body, named, labels in rows[:PAGE_SIZE]:
                    eligible_name = display_name(connection, kid) if named or labels else None
                    items.append(dict(score=rating(score), **breakdown(body), author=eligible_name if named else None,
                                      badges=public_badges(connection, kid) if labels and eligible_name else ()))
                groups.append(dict(name=name, reviews=items, more=len(rows)>PAGE_SIZE))
            if page > 1 and not any(group['reviews'] for group in groups):
                abort(404)
            return render_template('website_reviews.html', title='Nexovia Hub reviews', groups=groups, workflows=WORKFLOWS,
                                   count=count, page=page, home=public_home())

    @app.route('/reviews/write', methods=['GET', 'POST'])
    def write_website_review():
        with closing(db()) as connection, connection:
            kid, _ = profile_actor(connection)
            eligible = bool(kid and kid != 'owner' and profile_name(connection, kid))
            if not eligible:
                if request.method == 'POST':
                    abort(403)
                return render_template('website_review_form.html', title='Review Nexovia Hub', eligible=False)
            tables(connection)
            if request.method == 'POST':
                verify_form()
                connection.commit()
                connection.execute('BEGIN IMMEDIATE')
            row = connection.execute('SELECT score,body,named,status,revision,reason,labels FROM website_reviews WHERE kid=?',
                                     (kid,)).fetchone()
            review = dict(zip(('score','body','named','status','revision','reason','labels'),row)) if row else {}
            if review:
                review['score'] = rating(review['score'])
                review.update(breakdown(review['body']))
            name = display_name(connection, kid)
            badges = public_badges(connection, kid) if name else ()
            accepted = policy_accepted(connection, kid)

            def form(error='', status=200):
                return render_template('website_review_form.html', title='Review Nexovia Hub', eligible=True,
                                       name=name, badges=badges, workflows=WORKFLOWS, review=review, csrf=csrf(), accepted=accepted, error=error), status

            if request.method == 'GET':
                return form()
            revision = request.form.get('revision', type=int)
            if revision != (row[4] if row else 0):
                return form('This review changed. Refresh and try again.', 409)
            if request.form.get('action') == 'withdraw' and row:
                connection.execute('DELETE FROM website_reviews WHERE kid=?', (kid,))
                return redirect(url_for('write_website_review', withdrawn=1), 303)
            if request.form.get('action') != 'submit' or not accepted:
                abort(403)
            raw = request.form.get('score', '').strip()
            body = request.form.get('body', '').strip()
            named = request.form.get('named') == '1'
            labels = request.form.get('labels') == '1'
            improve = request.form.get('improve','').strip()
            scores = {}
            review.update(score=raw, body=body, named=named, labels=labels, improve=improve, scores=scores)
            if 'detailed' in request.form or 'workflow' in request.form:
                selected=request.form.getlist('workflow')
                if not selected or len(selected)>len(WORKFLOWS) or any(k not in WORKFLOWS for k in selected):
                    return form('Choose at least one area you have used.',400)
                for key in selected:
                    values=request.form.getlist('rating_'+key)
                    if len(values)!=3 or any(not re.fullmatch(r'(?:[0-4](?:\.[0-9])?|5(?:\.0)?)',v) for v in values):
                        return form('Rate all three criteria in each selected area from 0 to 5.',400)
                    scores[key]=[int(Decimal(v)*10) for v in values]
                count=3*len(scores)
                raw=rating((sum(map(sum,scores.values()))+count//2)//count)
            if len(improve)>750 or body.startswith(PREFIX) or (improve and not scores):
                return form('Use the detailed form and keep suggestions within 750 characters.',400)
            if not re.fullmatch(r'(?:[0-4](?:\.[0-9])?|5(?:\.0)?)', raw):
                return form('Enter 0 to 5 stars with up to one decimal place.', 400)
            if not 1 <= len(body) <= 1500 or request.form.get('consent') != '1':
                return form('Describe your experience and confirm that it may be published.', 400)
            if (named or labels) and not name:
                return form('Sharing names or badges requires verified adult status and a public profile.', 400)
            if public_language.blocked_text(connection,body) or (improve and public_language.blocked_text(connection,improve)):
                return form('Remove restricted wording before submitting a public review.',422)
            if scores:
                body=PREFIX+json.dumps([body,improve,scores],ensure_ascii=False)
            connection.execute("""INSERT INTO website_reviews (kid,score,body,named,status,updated,revision,reason,labels) VALUES (?,?,?,?,?,?,?,?,?)
                ON CONFLICT(kid) DO UPDATE SET score=excluded.score,body=excluded.body,named=excluded.named,
                status=excluded.status,updated=excluded.updated,revision=excluded.revision,reason='',labels=excluded.labels""",
                (kid, int(Decimal(raw)*10), body, int(named), 'pending', time.time(),
                 revision+1 if row else secrets.randbits(30)+1, '', int(labels)))
            return redirect(url_for('write_website_review', submitted=1), 303)

    @app.route('/management/website-reviews', methods=['GET', 'POST'])
    def moderate_website_reviews():
        with closing(db()) as connection, connection:
            actor, _ = profile_actor(connection)
            if not actor or not can_moderate(connection):
                abort(403)
            tables(connection)
            if request.method == 'POST':
                verify_form()
                action = request.form.get('action')
                kid = request.form.get('kid', '')
                reason = request.form.get('reason', '')
                version = request.form.get('revision', type=int)
                if kid == actor or action not in ('publish','decline','reopen','delete') or version is None:
                    abort(403)
                if action in ('decline','delete') and reason not in REVIEW_REASONS:
                    abort(400)
                if action in ('publish','reopen'):
                    reason = ''
                if action == 'delete' and request.form.get('confirm_delete') != '1':
                    abort(400,'Confirm permanent deletion.')
                connection.commit()
                connection.execute('BEGIN IMMEDIATE')
                states={'publish':('published','pending','pending'),
                        'decline':('declined','pending','published'),
                        'reopen':('pending','declined','published')}
                if action == 'delete':
                    state='deleted'
                    changed=connection.execute('DELETE FROM website_reviews WHERE kid=? AND revision=?',
                                               (kid,version)).rowcount
                else:
                    state,previous,other=states[action]
                    changed=connection.execute('''UPDATE website_reviews SET status=?,reason=?,revision=revision+1
                        WHERE kid=? AND revision=? AND status IN (?,?)''',
                        (state,reason,kid,version,previous,other)).rowcount
                if not changed:
                    abort(409)
                access_event(connection, actor, 'Website review '+state)
                return redirect(url_for('moderate_website_reviews'), 303)
            state = request.args.get('view','pending')
            if state not in ('published','declined'):
                state='pending'
            page = page_number()
            rows = connection.execute("""SELECT kid,score,body,named,revision,labels FROM website_reviews
                WHERE status=? ORDER BY updated DESC,kid LIMIT ? OFFSET ?""",
                (state, PAGE_SIZE+1, (page-1)*PAGE_SIZE)).fetchall()
            items = [dict(kid=kid, score=rating(score), **breakdown(body), named=bool(named), labels=bool(labels), revision=revision)
                     for kid,score,body,named,revision,labels in rows[:PAGE_SIZE]]
            return render_template('website_reviews_moderation.html', title='Moderate website reviews', items=items, workflows=WORKFLOWS,
                                   state=state, page=page, more=len(rows)>PAGE_SIZE, actor=actor,
                                   reasons=REVIEW_REASONS, csrf=csrf())

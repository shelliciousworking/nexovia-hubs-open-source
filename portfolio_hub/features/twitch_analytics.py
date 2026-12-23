"""On-demand performance snapshots for a linked Twitch channel."""
from collections import OrderedDict
from contextlib import closing
from datetime import datetime, timezone
import re
from threading import Lock
from time import monotonic
from urllib.error import HTTPError
from urllib.parse import urlencode

from flask import abort, render_template

from .identity_connections import config, link_tables, provider_json


class TwitchPerformance:
    def __init__(self):
        self.token_lock = Lock()
        self.token = ''
        self.expires = 0
        self.cache = OrderedDict()
        self.cache_lock = Lock()
        self.channel_locks = [Lock() for _ in range(16)]

    def app_token(self, client, secret):
        with self.token_lock:
            if self.expires <= monotonic():
                result = provider_json('https://id.twitch.tv/oauth2/token', {
                    'client_id': client, 'client_secret': secret, 'grant_type': 'client_credentials'
                })
                token, lifetime = result.get('access_token'), result.get('expires_in')
                if not isinstance(token, str) or not token or type(lifetime) is not int or lifetime <= 0:
                    raise ValueError('Invalid Twitch app token')
                self.token = token
                self.expires = monotonic() + min(3500, max(0, lifetime - 60))
            return self.token

    def helix(self, endpoint, query, client, secret):
        for attempt in range(2):
            token = self.app_token(client, secret)
            try:
                data = provider_json('https://api.twitch.tv/helix/' + endpoint + '?' + urlencode(query),
                                     token=token, client_id=client).get('data')
            except HTTPError as exc:
                if exc.code != 401 or attempt:raise
                with self.token_lock:
                    if self.token == token:self.expires = 0
                continue
            if not isinstance(data, list):raise ValueError('Invalid Twitch response')
            return data

    def snapshot(self, subject, client, secret):
        with self.channel_locks[hash(subject) % len(self.channel_locks)]:
            with self.cache_lock:
                cached = self.cache.get(subject)
                if cached and cached[0] > monotonic():return cached[1]
            try:
                query = {'user_id': subject}
                streams = self.helix('streams', query, client, secret)
                archives = self.helix('videos', {**query, 'type': 'archive', 'sort': 'time', 'first': 10}, client, secret)
                stream = next((s for s in streams if s['user_id'] == subject), None)
                videos = [v for v in archives if v['user_id'] == subject and v['type'] == 'archive'
                          and v.get('viewable') == 'public' and re.fullmatch(r'[0-9]+',v['id'])]
                data = dict(stream=stream, videos=videos, views=sum(v['view_count'] for v in videos),
                            highest=max((v['view_count'] for v in videos),default=0),
                            updated=datetime.now(timezone.utc).strftime('%H:%M UTC'))
                result = data, '', 200
            except HTTPError as exc:
                result = None, ('Twitch is limiting requests. Try again in a minute.' if exc.code == 429
                                else 'Twitch could not load your channel data. Try again in a minute.'), 503
            except (OSError, ValueError, KeyError, TypeError):
                result = None, 'Twitch is unavailable. Try again in a minute.', 503
            with self.cache_lock:
                self.cache[subject] = monotonic() + 60, result
                self.cache.move_to_end(subject)
                if len(self.cache) > 256:self.cache.popitem(last=False)
            return result


def register_twitch_analytics(app, db, profile_actor, policy_accepted):
    performance = TwitchPerformance()

    @app.get('/external/twitch/analytics')
    def twitch_analytics():
        def linked(c):
            actor, _ = profile_actor(c)
            if not actor or not policy_accepted(c,actor):abort(403)
            link_tables(c)
            row = c.execute("SELECT subject,label FROM external_identities WHERE kid=? AND provider='twitch'",
                            (actor,)).fetchone()
            return (actor, *row) if row else None
        context = dict(title='Twitch stream performance')
        with closing(db()) as c,c:
            identity = linked(c)
        if not identity or not re.fullmatch(r'[0-9]{1,30}',identity[1]):
            return render_template('twitch_analytics.html', **context, error='Connect your Twitch account in Manage External Apps.'), 409
        client, secret = config('twitch')
        if not client or not secret:
            return render_template('twitch_analytics.html', **context, error='Twitch setup is pending.'), 503
        data, error, status = performance.snapshot(identity[1],client,secret)
        with closing(db()) as c,c:
            if linked(c) != identity:abort(403)
        return render_template('twitch_analytics.html', **context, channel=identity[2], data=data, error=error), status

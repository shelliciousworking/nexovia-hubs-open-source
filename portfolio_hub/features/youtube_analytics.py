"""Google OAuth and read-only reports for the signed-in YouTube channel."""
import base64
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request
from portfolio_hub.web.outbound import urlopen


CALLBACK_PATH = '/youtube-analytics/callback'
SCOPES = (
    'https://www.googleapis.com/auth/youtube.readonly',
    'https://www.googleapis.com/auth/yt-analytics.readonly',
)
METRICS = ('views', 'estimatedMinutesWatched', 'likes', 'subscribersGained')


class GoogleError(Exception):
    def __init__(self, status=None):
        self.status = status


def configuration():
    client = os.environ.get('YOUTUBE_OAUTH_CLIENT_ID', '')
    secret = os.environ.get('YOUTUBE_OAUTH_CLIENT_SECRET', '')
    redirect = os.environ.get('YOUTUBE_OAUTH_REDIRECT_URI', '')
    if not client or not secret or not redirect:
        return None
    try:
        uri = urlsplit(redirect)
        if (uri.scheme != 'https' or not uri.hostname or uri.port is not None
                or uri.username or uri.password or uri.path != CALLBACK_PATH or uri.query or uri.fragment):
            return None
    except ValueError:
        return None
    return client, secret, redirect


def authorize_url(config, state, verifier):
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    return 'https://accounts.google.com/o/oauth2/v2/auth?' + urlencode({
        'client_id': config[0], 'redirect_uri': config[2], 'response_type': 'code',
        'scope': ' '.join(SCOPES), 'state': state, 'code_challenge': challenge,
        'code_challenge_method': 'S256', 'access_type': 'offline', 'prompt': 'consent select_account',
    })


def _call(url, fields=None, token=None):
    headers = {'Accept': 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    data = urlencode(fields).encode('ascii') if fields is not None else None
    if data is not None:
        headers['Content-Type'] = 'application/x-www-form-urlencoded'
    try:
        with urlopen(Request(url, data=data, headers=headers), timeout=7) as response:
            raw = response.read(200_000)
        return json.loads(raw) if raw else {}
    except HTTPError as error:
        error.close()
        raise GoogleError(error.code) from None
    except (OSError, ValueError):
        raise GoogleError() from None


def exchange(config, code, verifier):
    result = _call('https://oauth2.googleapis.com/token', {
        'code': code, 'code_verifier': verifier, 'client_id': config[0],
        'client_secret': config[1], 'redirect_uri': config[2], 'grant_type': 'authorization_code',
    })
    token, seconds, refresh_token = parse_tokens(result)
    if set(SCOPES)!=set(str(result.get('scope', '')).split()):
        revoke(refresh_token or token)
        raise GoogleError(403)
    if not refresh_token:
        revoke(token)
        raise GoogleError()
    return token, seconds, refresh_token


def refresh(config, refresh_token):
    result = _call('https://oauth2.googleapis.com/token', {
        'refresh_token': refresh_token, 'client_id': config[0],
        'client_secret': config[1], 'grant_type': 'refresh_token',
    })
    if 'scope' in result and set(SCOPES)!=set(str(result['scope']).split()):raise GoogleError(403)
    return parse_tokens(result)


def parse_tokens(result):
    if not isinstance(result, dict):
        raise GoogleError()
    token, seconds = result.get('access_token'), result.get('expires_in')
    refresh_token = result.get('refresh_token')
    if (not isinstance(token, str) or not 1 <= len(token) <= 8192
            or type(seconds) is not int or seconds <= 0
            or (refresh_token is not None
                and (not isinstance(refresh_token, str) or not 1 <= len(refresh_token) <= 8192))):
        raise GoogleError()
    return token, min(seconds, 3600), refresh_token


def revoke(token):
    try:
        _call('https://oauth2.googleapis.com/revoke', {'token': token})
        return True
    except GoogleError:
        return False


def channel_report(token):
    end = datetime.now(timezone.utc).date() - timedelta(days=1)
    start = end - timedelta(days=27)
    query = urlencode({
        'ids': 'channel==MINE', 'startDate': start.isoformat(), 'endDate': end.isoformat(),
        'metrics': ','.join(METRICS), 'dimensions': 'day', 'sort': 'day',
    })
    result = _call('https://youtubeanalytics.googleapis.com/v2/reports?' + query, token=token)
    if not isinstance(result, dict):
        raise GoogleError()
    rows = result.get('rows', [])
    if not isinstance(rows, list) or len(rows) > 28:
        raise GoogleError()
    columns = result.get('columnHeaders', [])
    if rows and [entry.get('name') for entry in columns if isinstance(entry, dict)] != ['day', *METRICS]:
        raise GoogleError()
    if any(not isinstance(row, list) or len(row) != 5 or not isinstance(row[0], str)
           or any(type(value) is not int or value < 0 for value in row[1:]) for row in rows):
        raise GoogleError()
    return {
        'from_date': start.isoformat(), 'to_date': end.isoformat(), 'rows': rows,
        'totals': {metric: sum(row[i] for row in rows) for i, metric in enumerate(METRICS, 1)},
    }

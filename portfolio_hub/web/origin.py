"""Canonical public URLs are set by the deployment, never by request headers."""

import os
import re
from urllib.parse import quote, quote_from_bytes, urlsplit

from werkzeug.wrappers import Request, Response


DEFAULT_HOST = 'nexovia.example'
LEGACY_HOST = os.getenv('LEGACY_PUBLIC_DOMAIN','').strip().lower()
HOST = re.compile(r'(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', re.I)


def public_host(default=DEFAULT_HOST):
    for name in ('PUBLIC_DOMAIN', 'RAILWAY_PUBLIC_DOMAIN'):
        value = os.getenv(name, '').strip().lower()
        if HOST.fullmatch(value):
            return value
    return default


def public_origin():
    return 'https://' + public_host()


def _origin_tuple(value, *, referer=False):
    if not value or '\\' in value or any(ord(char) <= 32 or ord(char) == 127 for char in value):
        return None
    try:
        url = urlsplit(value)
        if url.scheme not in ('http', 'https') or not url.hostname or url.username is not None:
            return None
        if not referer and (url.path or '?' in value or '#' in value):
            return None
        port = url.port
    except ValueError:
        return None
    return url.scheme, url.hostname, port if port is not None else (443 if url.scheme == 'https' else 80)


def trusted_write_source(headers, expected_origin):
    """Supplement the session token when the browser supplies origin information."""
    if headers.get('Sec-Fetch-Site') in ('cross-site', 'same-site'):
        return False
    expected = _origin_tuple(expected_origin)
    if expected is None:
        return False
    origin = headers.get('Origin')
    if origin is not None and origin != 'null':
        return _origin_tuple(origin) == expected
    referer = headers.get('Referer')
    if referer is not None:
        return _origin_tuple(referer, referer=True) == expected
    # Nexovia sets Referrer-Policy: no-referrer. Browsers can hide both values on
    # legitimate form submissions. The session token or OAuth state is still required.
    return True


def move_legacy_domain(application):
    """Move browser bookmarks before opening a session on the retired hostname."""
    def dispatch(environ, start_response):
        request = Request(environ)
        if not LEGACY_HOST or request.host.partition(':')[0].lower().rstrip('.') != LEGACY_HOST:
            return application(environ, start_response)

        # Existing signed provider deliveries can finish during the migration.
        if request.method == 'POST' and request.path in ('/stripe/webhook', '/security/provider-incident'):
            return application(environ, start_response)

        origin = 'https://' + DEFAULT_HOST
        if request.method in ('GET', 'HEAD'):
            path = quote(request.path, safe="/:@!$&'()*+,;=-._~")
            query = quote_from_bytes(request.query_string, safe="!$&'()*+,;=:/?@%~-._")
            target = origin + path + ('?' + query if query else '')
            status = 308
            if request.path.endswith('/callback'):
                # OAuth state belongs to the browser session that started on the old host.
                target = origin + ('/github/callback?moved=1' if request.path=='/github/callback' else '/')
                status = 302
            response = Response(status=status, headers={'Location':target})
        else:
            response = Response(
                '<p>Nexovia Hub has moved. Open <a href="'+origin+'/">'+DEFAULT_HOST+'</a>, '
                'sign in there and retry your action.</p>', status=409, mimetype='text/html')
        response.headers.update({'Cache-Control':'no-store','Referrer-Policy':'no-referrer',
                                 'X-Content-Type-Options':'nosniff','Strict-Transport-Security':'max-age=31536000'})
        return response(environ, start_response)
    return dispatch

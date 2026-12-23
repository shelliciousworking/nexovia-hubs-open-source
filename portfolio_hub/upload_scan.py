"""Optional synchronous quarantine. Only release the exact stream ClamAV cleared."""
import os
import re
import socket
import struct
import threading
import time

from werkzeug.exceptions import RequestEntityTooLarge, ServiceUnavailable, UnprocessableEntity


SLOTS = threading.BoundedSemaphore(2)
UNAVAILABLE = 'File checks are temporarily unavailable. Nothing was saved. Try again later.'
REJECTED = 'The file did not pass the safety check. Nothing was saved.'
CHUNK = 64 * 1024


class ScanUnavailable(ServiceUnavailable):
    description = UNAVAILABLE


class ScanRejected(UnprocessableEntity):
    description = REJECTED


def register_errors(app):
    from flask import jsonify, render_template, request

    @app.errorhandler(ScanRejected)
    @app.errorhandler(ScanUnavailable)
    def handle_scan_error(error):
        if request.path.startswith('/api/'):
            response = jsonify(error=error.description)
        else:
            response = app.make_response(render_template('scan_error.html', title='Upload paused'
                                         if error.code == 503 else 'Upload blocked', message=error.description))
        response.status_code = error.code
        response.headers['Cache-Control'] = 'private, no-store'
        if error.code == 503:
            response.headers['Retry-After'] = '60'
        return response


def enabled():
    required = os.environ.get('NEXOVIA_CLAMAV_REQUIRED', '').strip().lower()
    return bool(os.environ.get('NEXOVIA_CLAMAV_HOST') or required not in ('', '0', 'false', 'off', 'no'))


def endpoint():
    host = os.environ.get('NEXOVIA_CLAMAV_HOST', '').lower()
    if host not in ('127.0.0.1', '::1') and not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,62}\.railway\.internal', host):
        raise ScanUnavailable()
    return host, 3310


def check_stream(stream, size, address):
    deadline = time.monotonic() + 10

    def remaining():
        seconds = deadline - time.monotonic()
        if seconds <= 0:
            raise TimeoutError
        return seconds

    with socket.create_connection(address, timeout=2) as connection:
        connection.sendall(b'zINSTREAM\0')
        pending = size
        while pending:
            block = stream.read(min(CHUNK, pending))
            if not block:
                raise OSError('Incomplete input')
            connection.settimeout(remaining())
            connection.sendall(struct.pack('!I', len(block)) + block)
            pending -= len(block)
        connection.settimeout(remaining())
        connection.sendall(b'\0\0\0\0')
        reply = bytearray()
        while len(reply) < 512 and b'\0' not in reply:
            connection.settimeout(remaining())
            part = connection.recv(512 - len(reply))
            if not part:
                break
            reply.extend(part)
        if reply == b'stream: OK\0':
            return
        if reply.startswith(b'stream: ') and reply.endswith(b' FOUND\0'):
            raise ScanRejected()
        raise ScanUnavailable()


def scan_upload(file, limit):
    """The request owns the private spool. Never create an object, URL or DB row here."""
    if not enabled():
        return
    if not SLOTS.acquire(blocking=False):
        raise ScanUnavailable()
    try:
        stream = file.stream
        stream.seek(0, 2)
        size = stream.tell()
        stream.seek(0)
        if size > limit:
            raise RequestEntityTooLarge()
        if not size:
            raise ScanRejected()
        try:
            check_stream(stream, size, endpoint())
        finally:
            stream.seek(0)
    except OSError:
        raise ScanUnavailable() from None
    finally:
        SLOTS.release()

"""A read-only deployment probe independent of visitor sessions and maintenance."""
import logging
from threading import Lock
from time import monotonic

from werkzeug.wrappers import Response


def with_readiness(application, check):
    lock = Lock()
    expires = 0.0
    healthy = None
    log = logging.getLogger(__name__)

    def dispatch(environ, start_response):
        nonlocal expires, healthy
        if environ.get('PATH_INFO') != '/health/ready':
            return application(environ, start_response)
        headers = {'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'}
        if environ.get('REQUEST_METHOD') not in ('GET', 'HEAD'):
            return Response(status=405, headers={**headers, 'Allow': 'GET, HEAD'})(environ, start_response)
        # One probe per process every two seconds, even when many clients poll.
        if monotonic() >= expires and lock.acquire(blocking=False):
            try:
                if monotonic() >= expires:
                    try:
                        check()
                        result = True
                    except Exception:
                        result = False
                    if result != healthy:
                        if result:
                            log.info('Database readiness check passed')
                        else:
                            log.warning('Database readiness check failed')
                    healthy = result
                    expires = monotonic() + 2
            finally:
                lock.release()
        ready = healthy and monotonic() < expires
        response = Response('ready' if ready else 'unavailable', status=200 if ready else 503,
                            mimetype='text/plain', headers=headers)
        return response(environ, start_response)

    return dispatch

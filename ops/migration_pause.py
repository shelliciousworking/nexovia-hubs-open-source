"""Temporary WSGI entry point while the production database is being migrated."""
def app(environ, start_response):
    body = b'<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><title>Nexovia Hub maintenance</title><main><h1>Nexovia Hub is updating its database</h1><p>Your work is saved. Please try again in a few minutes.</p></main>'
    start_response('503 Service Unavailable', [('Content-Type','text/html; charset=utf-8'),
                   ('Content-Length',str(len(body))),('Cache-Control','no-store'),('Retry-After','60')])
    return [] if environ['REQUEST_METHOD']=='HEAD' else [body]

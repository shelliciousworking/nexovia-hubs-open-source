"""HTTPS egress for fixed vendor APIs. Never resolve a user-provided destination."""
import http.client
import ipaddress
import re
import socket
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import build_opener, HTTPSHandler, HTTPRedirectHandler, ProxyHandler, Request

HOSTS = frozenset({
    'api.resend.com', 'api.stripe.com', 'github.com', 'api.github.com',
    'oauth2.googleapis.com', 'www.googleapis.com', 'youtubeanalytics.googleapis.com',
    'developers.google.com', 'www.ecb.europa.eu', 'id.twitch.tv', 'api.twitch.tv',
    'discord.com', 'www.linkedin.com', 'api.linkedin.com',
})


def public_socket(address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None):
    host, port = address
    if host not in HOSTS or port != 443:
        raise OSError('Destination refused')
    resolved = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    for _, _, _, _, addr in resolved:
        ip = ipaddress.ip_address(addr[0])
        if not ip.is_global or ip.is_multicast or getattr(ip,'ipv4_mapped',None):
            raise OSError('Destination refused')
    for family, kind, proto, _, addr in resolved:
        channel = socket.socket(family, kind, proto)
        try:
            if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
                channel.settimeout(timeout)
            if source_address:
                channel.bind(source_address)
            channel.connect(addr)  # pin the validated IP, preserve original TLS hostname
            return channel
        except OSError:
            channel.close()
    raise OSError('Service unavailable')


class VendorConnection(http.client.HTTPSConnection):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self._create_connection = public_socket


class VendorTLS(HTTPSHandler):
    def https_open(self, request):
        return self.do_open(VendorConnection, request)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise URLError('Provider redirects are disabled')


def urlopen(resource, timeout=8):
    url = resource.full_url if isinstance(resource,Request) else resource
    try:
        parts = urlsplit(url)
        if (parts.scheme != 'https' or parts.netloc not in HOSTS or parts.fragment
                or re.search(r'[\s\\\x00-\x1f\x7f]',url)):
            raise ValueError()
    except (ValueError,TypeError):
        raise URLError('Destination refused') from None
    return build_opener(ProxyHandler({}),VendorTLS(),NoRedirect()).open(resource,timeout=timeout)

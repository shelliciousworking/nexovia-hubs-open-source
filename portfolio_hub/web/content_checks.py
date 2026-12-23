"""Validate link-bearing fields before saving. Rendering must still escape text."""
import re
from html import unescape
from urllib.parse import urlsplit

ACTIVE = re.compile(r'<\s*/?\s*(?:script|iframe|object|embed|svg|math|base|meta|applet|link|style)\b|<[^<>]{0,4096}?\bon[a-z]{2,40}\s*=',re.I)
BAD_SCHEME = re.compile(r'^(?:javascript|vbscript|file|data|blob):',re.I)
LOCAL_MEDIA = re.compile(r'/media/(?:image|audio|video|pdf)/[a-f0-9]{40}\.[a-z0-9]+')
URL_KEYS={'url','href','src','link','website','externalurl','websiteurl','paymentlink','sourceurl','linkurl'}
TEXT_FIELDS={'bio','headline','skills','body','message','description','summary','note','title',
             'display','name','subject','text','comment','feedback','caption','reason','reply','details'}


def unsafe_content(name,value):
    if not isinstance(value,str):return False
    key=name.lower()
    if key in TEXT_FIELDS:return not safe_text(value)
    if key in URL_KEYS or key.endswith(('url','href','_link')):
        return not safe_field('url',value)
    return False


def safe_text(text):
    if '\0' in text:return False
    value=unescape(text) if '&' in text else text
    return not ('<' in value and ACTIVE.search(value)) and not BAD_SCHEME.match(
        value.lstrip().replace('\t','').replace('\r','').replace('\n',''))


def safe_field(name,value):
    if not isinstance(value,str) or not value:return True
    key=name.lower()
    if key not in URL_KEYS and not key.endswith(('url','href')):return True
    if LOCAL_MEDIA.fullmatch(value):return True
    try:
        parts=urlsplit(value)
        return bool(len(value)<=2048 and parts.scheme in ('http','https') and parts.hostname
                    and not parts.username and not parts.password and '@' not in parts.netloc
                    and (parts.port is None or 0<parts.port<65536)
                    and not re.search(r'[\s\\\x00-\x1f\x7f<>"\x27]',value))
    except ValueError:
        return False

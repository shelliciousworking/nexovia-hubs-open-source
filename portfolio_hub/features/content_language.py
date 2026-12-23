"""Conservative word matching for search, publishing and messages."""

import re
import unicodedata

# Exact whole words keep common profanity and unrelated words usable.
BLOCKED_TERMS = ('faggot', 'faggots', 'kike', 'kikes', 'nigger', 'niggers', 'nigga', 'niggas',
                 'chink', 'chinks', 'tranny', 'trannies', 'mongool', 'mongolen', 'kankerhoer')
PATTERN = re.compile(r'(?<!\w)(?:' + '|'.join(BLOCKED_TERMS) + r')(?!\w)', re.IGNORECASE)
CHILD_MESSAGE_TERMS = re.compile(r'(?<!\w)(?:cunt|motherfucker)(?!\w)', re.IGNORECASE)
FORMAT_CONTROLS = dict.fromkeys(map(ord, '\u200b\u200c\u200d\u2060\ufeff'))
EMOJI = re.compile(r'[\U0001f300-\U0001faff\u2600-\u27bf]')
MAX_EMOJI = 20
TEXT_FIELDS = frozenset(('title', 'subtitle', 'text', 'body', 'note', 'description',
                         'bio', 'name', 'headline', 'skills', 'label', 'content', 'intro', 'summary', 'history', 'matches'))


def normalized(value):
    return unicodedata.normalize('NFKC', value).translate(FORMAT_CONTROLS)


def blocked(value):
    return bool(PATTERN.search(normalized(value)))


def mask_message(value, younger=False):
    text = normalized(value)
    if not PATTERN.search(text) and not (younger and CHILD_MESSAGE_TERMS.search(text)):
        return value
    text = PATTERN.sub('****', text)
    return CHILD_MESSAGE_TERMS.sub('****', text) if younger else text


def emoji_limit_exceeded(value):
    return sum(1 for _ in EMOJI.finditer(value)) > MAX_EMOJI


def has_public_language_issue(content, text_field=False,emoji_only=False):
    if isinstance(content, dict):
        return any(has_public_language_issue(value, key in TEXT_FIELDS,emoji_only) for key,value in content.items())
    if isinstance(content, list):
        return any(has_public_language_issue(value, text_field,emoji_only) for value in content)
    return isinstance(content, str) and text_field and ((not emoji_only and blocked(content)) or emoji_limit_exceeded(content))

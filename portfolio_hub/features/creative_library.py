"""Validate and project the dedicated writing, media and design modules."""

import re
from urllib.parse import urlsplit

from .photo_gallery import IMAGE_PATH
from .seller_checkout import MISPLACED


VIDEO_PATH = re.compile(r'/media/video/[a-f0-9]{40}\.(?:mp4|mov|webm)')
KINDS = ('book', 'showreel', 'animation', 'visual-design', 'product-design', 'client-brief')
DESIGN_FIELDS = {
    'visual-design': ('context', 'print', 'web', 'packaging', 'outcome'),
    'product-design': ('context', 'research', 'prototype', 'testing', 'outcome'),
}
COMPETING_FIELDS = ('saleListingId', 'engineering', 'revisionKind', 'spreadsheet', 'format',
                    'photoGallery', 'document', 'ftcTeam', 'commissionSet')


def text(value, limit, required=False):
    return isinstance(value, str) and len(value) <= limit and (not required or bool(value.strip()))


def media(value, pattern):
    return isinstance(value, str) and (not value or bool(pattern.fullmatch(value)))


def website(value):
    if not text(value, 512) or any(c.isspace() or c in '\\<>"' for c in value) or MISPLACED.search(value):
        return False
    if not value:
        return True
    try:
        parts = urlsplit(value)
        return bool(parts.scheme == 'https' and parts.hostname and parts.username is None and parts.password is None
                    and parts.port in (None, 443))
    except ValueError:
        return False


def record(value, fields):
    return isinstance(value, dict) and value.keys() == set(fields)


def rows(value, bound):
    return isinstance(value, list) and len(value) <= bound


def valid_book(book):
    if (not record(book, ('title', 'audience', 'website', 'chapters')) or not text(book['title'], 120, True)
            or book['audience'] not in ('public', 'account', 'private') or not website(book['website'])
            or not rows(book['chapters'], 30)):
        return False
    for chapter in book['chapters']:
        if (not record(chapter, ('title', 'pages')) or not text(chapter['title'], 120, True)
                or not rows(chapter['pages'], 80)):
            return False
        for page in chapter['pages']:
            if (not record(page, ('title', 'text', 'image', 'sample')) or not text(page['title'], 120, True)
                    or not text(page['text'], 20000) or not media(page['image'], IMAGE_PATH)
                    or type(page['sample']) is not bool or not (page['text'].strip() or page['image'])):
                return False
    return True


def valid_screen_work(kind, entry):
    fields = ('title', 'website', 'credits', 'preview', 'clip')
    extra = ('markers',) if kind == 'showreel' else ('storyboard', 'animatic')
    if (not record(entry, fields+extra) or not text(entry['title'], 120, True) or not website(entry['website'])
            or not text(entry['credits'], 3000)
            or not all(media(entry[key], VIDEO_PATH) for key in ('preview', 'clip'))):
        return False
    if kind == 'animation':
        return media(entry['storyboard'], IMAGE_PATH) and media(entry['animatic'], VIDEO_PATH)
    markers = entry['markers']
    return rows(markers, 40) and all(
        record(mark, ('at', 'label')) and type(mark['at']) is int and 0 <= mark['at'] <= 86400
        and text(mark['label'], 120, True) for mark in markers
    )


def valid_design(kind, entry):
    fields = DESIGN_FIELDS[kind]
    return (record(entry, ('title', 'image', 'website', *fields)) and text(entry['title'], 120, True)
            and media(entry['image'], IMAGE_PATH) and website(entry['website'])
            and all(text(entry[key], 4000) for key in fields))


def valid_module(section):
    work = section['creativeWork']
    if (section.get('items') != [] or any(key in section for key in COMPETING_FIELDS)
            or not isinstance(work, dict) or work.get('kind') not in KINDS):
        return False
    kind = work['kind']
    if kind == 'client-brief':
        return record(work, ('kind', 'prompt')) and text(work['prompt'], 1500)
    if not record(work, ('kind', 'entries')) or not rows(work['entries'], 20):
        return False
    if kind == 'book':
        return all(valid_book(entry) for entry in work['entries'])
    if kind in DESIGN_FIELDS:
        return all(valid_design(kind, entry) for entry in work['entries'])
    return all(valid_screen_work(kind, entry) for entry in work['entries'])


def filter_books(portfolio, audience):
    """Project book pages before they can leave a draft or an authenticated response."""
    for section in portfolio.get('customSections', []):
        work = section.get('creativeWork', {})
        if work.get('kind') != 'book':
            continue
        books = []
        for book in work.get('entries', []):
            access = book.get('audience')
            if access == 'public' or (access == 'account' and audience in ('publish', 'account')):
                books.append(book)
                continue
            chapters = [
                dict(title=chapter['title'], pages=[page for page in chapter['pages'] if page['sample']])
                for chapter in book['chapters']
            ]
            chapters = [chapter for chapter in chapters if chapter['pages']]
            if chapters or access == 'account':
                books.append({**book, 'chapters': chapters})
        work['entries'] = books


def account_image(portfolios, url):
    """Identify published full pages that need an authenticated media response."""
    return any(page.get('image') == url and not page.get('sample')
               for portfolio in portfolios for section in portfolio.get('customSections', [])
               if section.get('creativeWork', {}).get('kind') == 'book'
               for book in section['creativeWork']['entries'] if book.get('audience') == 'account'
               for chapter in book['chapters'] for page in chapter['pages'])

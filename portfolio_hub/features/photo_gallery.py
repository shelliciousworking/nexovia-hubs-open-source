import re


IMAGE_PATH = re.compile(r'/media/image/[a-f0-9]{40}\.(?:jpg|jpeg|png|gif|webp)')
TEXT_SHAPES = frozenset(('square', 'rounded', 'soft'))


def valid_photo_gallery(section):
    gallery = section['photoGallery']
    if (section.get('items') != []
            or any(key in section for key in ('saleListingId', 'engineering', 'revisionKind',
                                               'spreadsheet', 'format'))
            or not isinstance(gallery, dict)
            or set(gallery) != {'layout', 'width', 'height', 'photos'}
            or gallery['layout'] not in ('grid', 'triptych', 'showcase', 'custom')
            or any(type(gallery[key]) is not int or not 320 <= gallery[key] <= 1920
                   for key in ('width', 'height'))):
        return False
    photos = gallery['photos']
    if not isinstance(photos, list) or len(photos) > 24:
        return False
    for photo in photos:
        if (not isinstance(photo, dict) or set(photo) != {'src', 'alt', 'x', 'y', 'w', 'h'}
                or not isinstance(photo['src'], str) or not IMAGE_PATH.fullmatch(photo['src'])
                or not isinstance(photo['alt'], str) or len(photo['alt']) > 200
                or any(type(photo[key]) is not int for key in ('x', 'y', 'w', 'h'))
                or min(photo['x'], photo['y']) < 0 or min(photo['w'], photo['h']) < 4
                or photo['x'] + photo['w'] > 100 or photo['y'] + photo['h'] > 100):
            return False
    return True


def valid_text_shape(item):
    return 'shape' not in item or (isinstance(item['shape'], str) and item['shape'] in TEXT_SHAPES)

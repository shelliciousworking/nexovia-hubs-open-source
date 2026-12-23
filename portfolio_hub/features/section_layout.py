"""Bounds and publication rules for the optional workspace canvas."""
import re

BUILTINS = {'about', 'projects', 'archive', 'goals', 'upcoming', 'interests', 'todos',
            'certs', 'artworks', 'music', 'commissions', 'jobs', 'courses', 'finance', 'resources'}
TOKEN = re.compile(r'[A-Za-z0-9_-]{1,100}')


def number(value, lower, upper):
    return type(value) is int and lower <= value <= upper


def valid_marks(marks, text):
    # Browser selection offsets count UTF-16 code units.
    if not isinstance(marks, list) or len(marks) > 128:
        return False
    length = previous = 0
    splits = set()
    if text is None:
        length = 40000
    for ch in text or '':
        length += 1
        if ord(ch) > 0xffff:
            splits.add(length)
            length += 1
    for run in marks:
        if not isinstance(run, list) or len(run) != 3:
            return False
        start, end, style = run
        if (not number(start, previous, length) or not number(end, start+1, length)
                or start in splits or end in splits or not number(style, 1, 7)):
            return False
        previous = end
    return True


def valid_section_layout(portfolio):
    if 'sectionLayout' not in portfolio:
        return True
    layout = portfolio['sectionLayout']
    if (not isinstance(layout, dict) or set(layout) != {'enabled', 'snap', 'sections'}
            or any(type(layout[k]) is not bool for k in ('enabled', 'snap'))):
        return False
    sections = layout['sections']
    if not isinstance(sections, dict) or len(sections) > 46:
        return False
    for key, board in sections.items():
        if key not in BUILTINS and not re.fullmatch(r'custom_[A-Za-z0-9_-]{1,90}', key):
            return False
        if not isinstance(board, dict) or set(board) != {'height', 'boxes'} or not number(board['height'], 240, 16000):
            return False
        boxes = board['boxes']
        if not isinstance(boxes, list) or len(boxes) > 100:
            return False
        by_id = {}
        native_refs = set()
        imported = set()
        for b in boxes:
            if not isinstance(b, dict):
                return False
            kind = b.get('kind')
            fields = {'id', 'kind', 'x', 'y', 'w', 'h', 'overlay'}
            for flag in ('flipX', 'flipY'):
                if flag in b:
                    if type(b[flag]) is not bool:
                        return False
                    fields.add(flag)
            if kind in ('text', 'title', 'item'):
                if 'clearBox' in b:
                    if type(b['clearBox']) is not bool:
                        return False
                    fields.add('clearBox')
                fields.update(('size', 'align', 'valign', 'color'))
                if 'backgroundImage' in b:
                    fields.add('backgroundImage')
                    image=b['backgroundImage']
                    if not isinstance(image,str) or not re.fullmatch(r'(?:/media/image/[a-f0-9]{40}\.(?:jpg|jpeg|png|webp|gif))?',image):
                        return False
                if 'shape' in b:
                    fields.add('shape')
                    if b['shape'] not in ('rectangle','g1','g2','circle','triangle','hexagon'):
                        return False
                if kind != 'item':
                    fields.add('text')
                    if not isinstance(b.get('text'), str) or len(b['text']) > 4000:
                        return False
                if 'marks' in b:
                    fields.add('marks')
                    if kind == 'item':
                        if not valid_marks(b['marks'], None):
                            return False
                    elif not valid_marks(b['marks'], b['text']):
                        return False
                if (not number(b.get('size'), 12, 96) or b.get('align') not in ('left', 'center', 'right')
                        or b.get('valign') not in ('start', 'center', 'end')
                        or not isinstance(b.get('color'), str) or not re.fullmatch(r'(?:#[0-9a-fA-F]{6})?', b['color'])):
                    return False
                if kind == 'title':
                    fields.add('parent')
                    if not isinstance(b.get('parent'), str):
                        return False
            if kind=='import':
                fields.add('shape')
                fields.add('ref')
                if b.get('shape') not in ('rectangle','g1','g2','circle','triangle','hexagon'):
                    return False
                refs = [b.get('ref')]
                if 'secondRef' in b:
                    fields.add('secondRef')
                    refs.append(b['secondRef'])
                if refs != ['']:
                    for ref in refs:
                        if (not isinstance(ref, str) or not re.fullmatch(r'custom_[A-Za-z0-9_-]{1,90}', ref)
                                or ref == key or ref in imported):
                            return False
                        imported.add(ref)
            if kind in ('project', 'item'):
                fields.add('ref')
                if not isinstance(b.get('ref'), str) or not TOKEN.fullmatch(b['ref']):
                    return False
            elif kind not in ('module','text','title','import'):
                return False
            if kind in ('module','project','import'):
                if 'corners' in b:
                    fields.add('corners')
                    if b['corners'] not in ('g1','g2'):
                        return False
                if 'joinCorners' in b:
                    fields.add('joinCorners')
                    if type(b['joinCorners']) is not bool:
                        return False
            if (set(b) != fields or not isinstance(b['id'], str) or not TOKEN.fullmatch(b['id'])
                    or b['id'] in by_id or type(b['overlay']) is not bool
                    or not number(b['w'], 80, 960) or not number(b['h'], 48, board['height'])
                    or not number(b['x'], 0, 960-b['w']) or not number(b['y'], 0, board['height']-b['h'])):
                return False
            if kind in ('module', 'project', 'item'):
                ref = (kind, b.get('ref'))
                if ref in native_refs:
                    return False
                native_refs.add(ref)
            by_id[b['id']] = b
        for b in boxes:
            if b.get('parent'):
                parent = by_id.get(b['parent'])
                if (not parent or parent['kind'] not in ('text','item') or parent['overlay'] or b['overlay']
                        or b['x'] < parent['x'] or b['y'] < parent['y']
                        or b['x']+b['w'] > parent['x']+parent['w'] or b['y']+b['h'] > parent['y']+parent['h']):
                    return False
    return True


def sanitize_section_layout(portfolio):
    layout = portfolio.get('sectionLayout')
    if not layout or not layout['enabled']:
        portfolio.pop('sectionLayout', None)
        return
    modules = portfolio.get('modules', {})
    allowed = {'about', 'projects', 'archive', 'goals', 'upcoming', 'interests'}
    for module, key in [('certs','certs'), ('art','artworks'), ('music','music'), ('commissions','commissions')]:
        if modules.get(module):
            allowed.add(key)
    if modules.get('jobs') or portfolio.get('template') == 'job-application' or portfolio.get('jobs'):
        allowed.add('jobs')
    for key in ('courses', 'resources', 'finance'):
        if modules.get(key) and portfolio.get(key+'Private', True) is False:
            allowed.add(key)
    if modules.get('todos') and portfolio.get('todoSettings', {}).get('private', True) is False:
        allowed.add('todos')
    custom = {s['id']: s for s in portfolio.get('customSections', []) if s.get('private') is False}
    allowed.update(custom)
    allowed.difference_update(portfolio.get('hiddenSections', []))
    projects = {p['id'] for p in portfolio.get('projects', [])}
    layout['sections'] = {k: v for k, v in layout['sections'].items() if k in allowed}
    for key, board in layout['sections'].items():
        items = {i.get('layoutId') for i in custom.get(key, {}).get('items', []) if isinstance(i.get('layoutId'), str)}
        for box in board['boxes']:
            if box['kind'] == 'import':
                refs = [r for r in (box['ref'], box.pop('secondRef', None)) if r in custom and r in allowed]
                box['ref'] = refs[0] if refs else ''
                if len(refs) == 2:
                    box['secondRef'] = refs[1]
        board['boxes'] = [b for b in board['boxes'] if (b['kind'] != 'project' or b['ref'] in projects)
                          and (b['kind'] != 'item' or b['ref'] in items)
                          and (b['kind'] != 'import' or b['ref'] in allowed)]
        kept = {b['id'] for b in board['boxes']}
        board['boxes'] = [b for b in board['boxes'] if not b.get('parent') or b['parent'] in kept]

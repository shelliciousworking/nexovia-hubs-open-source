"""Optimistic updates to one shared workspace from a client's last saved values."""
from copy import deepcopy
import json


class DraftConflict(ValueError):
    pass


MISSING = object()
LAYOUT_FIELDS = {'sectionOrder', 'sectionLayout', 'hiddenSections'}
IMMUTABLE_FIELDS = {'id', 'kind', 'onlinePublic'}


def value_at(parent, key):
    if isinstance(parent, dict) and isinstance(key, str):
        return parent.get(key, MISSING)
    if isinstance(parent, list) and isinstance(key, dict) and set(key) == {'id'}:
        items = [item for item in parent if isinstance(item, dict) and item.get('id') == key['id']]
        if len(items) <= 1:
            return items[0] if items else MISSING
    raise DraftConflict('That item changed. Your edits are still on this device.')


def same_value(left, right):
    if left is MISSING or right is MISSING:
        return left is right
    return json.dumps(left,sort_keys=True)==json.dumps(right,sort_keys=True)


def apply(portfolio, changes):
    draft = deepcopy(portfolio)
    for change in changes:
        path = change['path']
        parent = draft
        for key in path[:-1]:
            parent = value_at(parent, key)
            if parent is MISSING:
                raise DraftConflict('That section changed. Your edits are still on this device.')
        key = path[-1]
        old = value_at(parent, key)
        expected = change.get('before', MISSING)
        new = change.get('after', MISSING)
        if same_value(old,new):
            continue
        if not same_value(old,expected):
            raise DraftConflict('Someone changed the same part of this draft. Your edits are still on this device.')
        if isinstance(parent, dict):
            if new is MISSING:
                parent.pop(key)
            else:
                parent[key] = new
        else:
            if new is not MISSING and (not isinstance(new, dict) or new.get('id') != key['id']):
                raise ValueError('Invalid draft item.')
            if old is MISSING:
                anchor=change.get('insert_before')
                index=next((i for i,item in enumerate(parent)
                            if isinstance(item,dict) and item.get('id')==anchor),len(parent))
                parent.insert(index,new)
            elif new is MISSING:
                parent.remove(old)
            else:
                parent[parent.index(old)] = new
    return draft


def valid_changes(changes, valid_value):
    if not isinstance(changes, list) or not 1 <= len(changes) <= 1000:
        return False
    for change in changes:
        if not isinstance(change, dict) or not {'path'} < set(change) <= {'path','before','after','insert_before'}:
            return False
        path = change['path']
        if not isinstance(path, list) or not 1 <= len(path) <= 24 or not isinstance(path[0], str):
            return False
        if path[0] in IMMUTABLE_FIELDS:
            return False
        if not all((isinstance(key, str) and len(key) <= 200 and key not in ('__proto__','constructor','prototype')) or
                   (isinstance(key, dict) and set(key) == {'id'} and isinstance(key['id'], str) and 1 <= len(key['id']) <= 100)
                   for key in path):
            return False
        if 'insert_before' in change and (not isinstance(path[-1],dict) or 'before' in change or
                'after' not in change or not isinstance(change['insert_before'],str) or
                not 1<=len(change['insert_before'])<=100):
            return False
        if not any(field in change for field in ('before','after')):
            return False
        if not all(valid_value(change[field]) for field in ('before','after') if field in change):
            return False
    return True

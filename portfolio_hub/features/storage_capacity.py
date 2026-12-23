"""Conservative media promises, separate from actual bucket usage."""
import json
import time
from collections import defaultdict

from werkzeug.exceptions import Conflict

from . import first_roles
from .account_limits import (
    DEFAULT_PERSONAL_STORAGE_MB,
    DEFAULT_SHARED_STORAGE_MB,
    VERIFIED_CREATOR_POOL_BYTES,
)
from .verification import VERIFIED_CREATOR

MB = 1_000_000
ALLOCATION_PERCENT = 80
HOST_TARGET_PERCENT = 90
DEFAULT_CAPACITY = 10_000 * MB
PAUSE_MESSAGE = 'New uploads and messages are paused while storage capacity is reviewed. Existing content remains available.'
MAX_BYTES = 8_000_000_000_000_000
UNITS = {'MB': MB, 'GB': 1000*MB, 'TB': 1000**2*MB, 'PB': 1000**3*MB}


def format_bytes(size):
    for unit, multiplier in reversed(tuple(UNITS.items())):
        if size >= multiplier or unit == 'MB':
            return f'{size/multiplier:,.3f}'.rstrip('0').rstrip('.') + ' ' + unit


def parse_size(raw, unit):
    import re
    from decimal import Decimal
    if not isinstance(raw, str) or not re.fullmatch(r'[0-9]{1,10}(?:[.,][0-9]{1,6})?', raw) or unit not in UNITS:
        raise ValueError('Enter an amount with at most six decimal places and choose MB, GB, TB or PB.')
    size = Decimal(raw.replace(',', '.')) * UNITS[unit]
    if not MB <= size <= MAX_BYTES or size != size.to_integral_value():
        raise ValueError('Storage must be between 1 MB and 8 PB.')
    return int(size)


def state_value(c, name, default=None):
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='state'").fetchone():
        return default
    row = c.execute('SELECT value FROM state WHERE name=?', (name,)).fetchone()
    return json.loads(row[0]) if row else default


def pause_writes(c):
    if state_value(c, 'storage_allocation_paused', False):
        raise StorageAllocationConflict(PAUSE_MESSAGE)


class StorageAllocationConflict(Conflict):
    description = 'This change would exceed the media allocation cap. Free up an existing allocation or raise the media capacity.'


def policy_limit(capacity, percent, host):
    assigned = capacity * percent // 100
    return min(assigned, host * HOST_TARGET_PERCENT // 100) if host is not None else assigned


def summary(c, now=None):
    now = time.time() if now is None else now
    config = {
        name: json.loads(value)
        for name, value in c.execute(
            "SELECT name,value FROM state WHERE name IN ('storage_settings','team_limits')"
        )
    }
    capacity = config.get('storage_settings', {}).get('limit_bytes', DEFAULT_CAPACITY)
    percent = state_value(c, 'storage_allocation_percent', ALLOCATION_PERCENT)
    host = state_value(c, 'storage_host_capacity')
    limit = policy_limit(capacity, percent, host)
    default_team = config.get('team_limits', {}).get('mb', 500)
    tables = {name for name, in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    personal_overrides = dict(c.execute('SELECT kid,bytes FROM account_quotas')) if 'account_quotas' in tables else {}
    support = {
        kid: json.loads(raw).get('support_storage_mb') or 0
        for kid, raw in c.execute('SELECT kid,data FROM account_overrides')
    } if 'account_overrides' in tables else {}
    team_overrides = dict(c.execute('SELECT pid,mb FROM team_quota_overrides')) if 'team_quota_overrides' in tables else {}
    separate_teams = defaultdict(int)
    if 'portfolio_owners' in tables:
        for pid, kid in c.execute('SELECT pid,kid FROM portfolio_owners'):
            if pid in team_overrides:
                separate_teams[kid] += team_overrides[pid] * MB

    personal_used, shared_used, separate_used = (defaultdict(int) for _ in range(3))
    if 'account_media' in tables and 'portfolio_owners' in tables:
        for kid, team, size in c.execute("""SELECT COALESCE(o.kid,m.kid),m.team,SUM(m.size)
            FROM account_media m LEFT JOIN portfolio_owners o ON o.pid=m.team
            GROUP BY COALESCE(o.kid,m.kid),m.team"""):
            usage = personal_used if not team else separate_used if team in team_overrides else shared_used
            usage[kid] += int(size)

    accounts = pending = reserved = 0
    standard_personal = standard_shared = verified_pool = 0
    makers = {owner for owner, _, _ in first_roles.approvals(c).values()} if 'portfolio_owners' in tables else set()
    if 'access_keys' in tables:
        for kid, preset, created in c.execute("""SELECT k.id,COALESCE(p.preset,'creator'),
                CASE WHEN k.used>0 OR a.consumed IS NOT NULL OR d.kid IS NOT NULL THEN 1 ELSE 0 END
            FROM access_keys k LEFT JOIN account_presets p ON p.kid=k.id
            LEFT JOIN activation_keys a ON a.kid=k.id LEFT JOIN account_credentials d ON d.kid=k.id
            WHERE k.id!='owner' AND k.status NOT IN ('revoked','banned')
            AND (k.expires IS NULL OR k.expires>?)
            AND (k.used>0 OR a.consumed IS NOT NULL OR d.kid IS NOT NULL OR COALESCE(a.expires,k.created+86400)>?)""",
                               (now, now)):
            accounts += 1
            pending += int(not created)
            personal = personal_used.pop(kid, 0)
            shared = shared_used.pop(kid, 0)
            separate = separate_used.pop(kid, 0)
            if preset == first_roles.MEMBER:
                reserved += personal + shared + separate
            elif preset == VERIFIED_CREATOR or kid in makers:
                verified_pool += 1
                reserved += max(VERIFIED_CREATOR_POOL_BYTES, personal + shared + separate)
            else:
                standard_shared += 1
                standard_personal += int(kid not in personal_overrides)
                personal_limit = personal_overrides.get(kid, DEFAULT_PERSONAL_STORAGE_MB * MB)
                personal_limit += support.get(kid, 0) * MB
                reserved += (
                    max(personal_limit, personal)
                    + max(DEFAULT_SHARED_STORAGE_MB * MB, shared)
                    + max(separate_teams[kid], separate)
                )
    reserved += sum(sum(usage.values()) for usage in (personal_used, shared_used, separate_used))
    headroom = max(0, limit - reserved)

    def default_estimate(current_mb, recipients):
        increase_mb = headroom // (recipients * MB) if recipients else None
        return dict(
            current_mb=current_mb,
            recipients=recipients,
            increase_mb=increase_mb,
            max_mb=current_mb + increase_mb if increase_mb is not None else None,
        )

    defaults = {
        'standard_personal': default_estimate(DEFAULT_PERSONAL_STORAGE_MB, standard_personal),
        'standard_shared': default_estimate(DEFAULT_SHARED_STORAGE_MB, standard_shared),
        'verified_pool': default_estimate(VERIFIED_CREATOR_POOL_BYTES // MB, verified_pool),
    }
    creator_bytes = (DEFAULT_PERSONAL_STORAGE_MB + DEFAULT_SHARED_STORAGE_MB) * MB
    return dict(
        capacity=capacity,
        limit=limit,
        percent=percent,
        reserved=reserved,
        headroom=headroom,
        over=max(0, reserved-limit),
        accounts=accounts,
        pending=pending,
        host_capacity=host,
        host_target=host*HOST_TARGET_PERCENT//100 if host is not None else None,
        assigned_limit=capacity*percent//100,
        default_estimates=defaults,
        creator_bytes=creator_bytes,
        creator_slots=headroom//creator_bytes,
        verified_slots=headroom//VERIFIED_CREATOR_POOL_BYTES,
    )


def check(c, before):
    """Call within the same write transaction as the proposed change."""
    after = summary(c)
    if after['over'] > before['over']:
        raise StorageAllocationConflict()
    return after

"""Conservative media promises, separate from actual bucket usage."""
import json
import time
from collections import defaultdict

from werkzeug.exceptions import Conflict

from .membership import COMBINED_PLANS, PLANS, VERIFIED_CREATOR_POOL_BYTES
from .verification import VERIFIED_CREATOR
from . import first_roles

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


def state_value(c,name,default=None):
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='state'").fetchone():
        return default
    row=c.execute('SELECT value FROM state WHERE name=?',(name,)).fetchone()
    return json.loads(row[0]) if row else default


def pause_writes(c):
    if state_value(c,'storage_allocation_paused',False):
        raise StorageAllocationConflict(PAUSE_MESSAGE)


class StorageAllocationConflict(Conflict):
    description = 'This change would exceed the media allocation cap. Free up an existing allocation or raise the media capacity.'


def policy_limit(capacity, percent, host):
    assigned = capacity * percent // 100
    return min(assigned, host * HOST_TARGET_PERCENT // 100) if host is not None else assigned


def require_world_capacity(media):
    if media['host_capacity'] is None:
        raise StorageAllocationConflict('World checkout is paused until hosting capacity is configured.')
    if media['over']:
        raise StorageAllocationConflict('World is unavailable because its storage increase exceeds available capacity.')


def summary(c, now=None, *, extra_world=False):
    now = time.time() if now is None else now
    config = {name: json.loads(value) for name, value in c.execute(
        "SELECT name,value FROM state WHERE name IN ('storage_settings','team_limits')"
    )}
    capacity = config.get('storage_settings', {}).get('limit_bytes', DEFAULT_CAPACITY)
    percent = state_value(c, "storage_allocation_percent", ALLOCATION_PERCENT)
    host = state_value(c, 'storage_host_capacity')
    limit = policy_limit(capacity, percent, host)
    default_team = config.get('team_limits', {}).get('mb', 500)
    tables = {name for name, in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assignments = defaultdict(dict)
    if 'storage_plan_assignments' in tables:
        for kind, target, mb in c.execute('SELECT kind,target,mb FROM storage_plan_assignments'):
            assignments[kind][target] = mb
    plans = defaultdict(set)
    if 'subscription_payments' in tables:
        for account, plan in c.execute("SELECT kid,plan FROM subscription_payments WHERE expires>? AND refund!='refunded'", (now,)):
            if plan in PLANS:
                plans[account].add(plan)
    if 'plan_orders' in tables:
        for account, plan in c.execute("SELECT actor,plan FROM plan_orders WHERE state='open'"):
            if plan in PLANS:
                plans[account].add(plan)
        if 'monthly_orders' in tables:
            for account, plan in c.execute("""SELECT o.actor,o.plan FROM plan_orders o JOIN monthly_orders m ON m.id=o.id
                WHERE m.subscription IS NOT NULL AND m.ended=0"""):
                if plan in PLANS:
                    plans[account].add(plan)
    unlocked = (
        'plan_growth' in tables and c.execute('SELECT 1 FROM plan_growth WHERE id=1').fetchone() is not None
    )
    growth = extra_world or unlocked or any('world' in options for options in plans.values())
    def plan_mb(plan, index, grown):
        quota = PLANS[plan][index]
        return quota if grown else quota * 9 // 10

    def plan_bytes(plan, index):
        return plan_mb(plan, index, growth) * MB

    personal_overrides = dict(c.execute('SELECT kid,bytes FROM account_quotas')) if 'account_quotas' in tables else {}
    support = {kid: json.loads(raw).get('support_storage_mb') or 0
               for kid, raw in c.execute('SELECT kid,data FROM account_overrides')} if 'account_overrides' in tables else {}
    team_overrides = dict(c.execute('SELECT pid,mb FROM team_quota_overrides')) if 'team_quota_overrides' in tables else {}
    separate_teams = defaultdict(int)
    if 'portfolio_owners' in tables:
        for pid, kid in c.execute('SELECT pid,kid FROM portfolio_owners'):
            if pid in team_overrides or pid in assignments['team']:
                separate_teams[kid] += (team_overrides.get(pid, default_team) + assignments['team'].get(pid, 0)) * MB

    personal_used, shared_used, separate_used = (defaultdict(int) for _ in range(3))
    if 'account_media' in tables and 'portfolio_owners' in tables:
        for kid,team,size in c.execute("""SELECT COALESCE(o.kid,m.kid),m.team,SUM(m.size)
            FROM account_media m LEFT JOIN portfolio_owners o ON o.pid=m.team
            GROUP BY COALESCE(o.kid,m.kid),m.team"""):
            usage = personal_used if not team else separate_used if team in team_overrides or team in assignments['team'] else shared_used
            usage[kid] += int(size)
    accounts = 0
    reserved = 0
    pending = 0
    standard_personal = standard_shared = verified_pool = 0
    plan_recipients = defaultdict(int)
    plan_personal_recipients = defaultdict(int)
    makers={o for o,_,_ in first_roles.approvals(c).values()} if 'portfolio_owners' in tables else set()
    if 'access_keys' in tables:
        for kid, preset, created in c.execute("""SELECT k.id,COALESCE(p.preset,'creator'),
                CASE WHEN k.used>0 OR a.consumed IS NOT NULL OR d.kid IS NOT NULL THEN 1 ELSE 0 END
            FROM access_keys k LEFT JOIN account_presets p ON p.kid=k.id
            LEFT JOIN activation_keys a ON a.kid=k.id LEFT JOIN account_credentials d ON d.kid=k.id
            WHERE k.id!='owner' AND k.status NOT IN ('revoked','banned')
            AND (k.expires IS NULL OR k.expires>?)
            AND (k.used>0 OR a.consumed IS NOT NULL OR d.kid IS NOT NULL OR COALESCE(a.expires,k.created+86400)>?)""", (now, now)):
            accounts += 1
            pending += int(not created)
            if preset == VERIFIED_CREATOR or kid in makers:
                verified_pool += 1
            elif preset != first_roles.MEMBER:
                standard_shared += 1
                standard_personal += int(kid not in personal_overrides)
            options = []
            personal_in_use=personal_used.pop(kid,0)
            shared_in_use=shared_used.pop(kid,0)
            separate_in_use=separate_used.pop(kid,0)
            for plan in plans.get(kid, set()) | {'free'}:
                if plan != 'free':
                    plan_recipients[plan] += 1
                    plan_personal_recipients[plan] += int(kid not in personal_overrides)
                if preset==first_roles.MEMBER:
                    options.append(personal_in_use+shared_in_use+separate_in_use)
                elif plan == 'free' and (preset == VERIFIED_CREATOR or kid in makers):
                    options.append(max(VERIFIED_CREATOR_POOL_BYTES,personal_in_use+shared_in_use+separate_in_use))
                elif plan in COMBINED_PLANS:
                    options.append(max(plan_bytes(plan,3),personal_in_use+shared_in_use+separate_in_use))
                else:
                    personal = personal_overrides.get(kid, plan_bytes(plan,3))
                    personal += (support.get(kid,0)+assignments['personal'].get(kid,0))*MB
                    options.append(max(personal,personal_in_use)+max(plan_bytes(plan,4),shared_in_use)+max(separate_teams[kid],separate_in_use))
            reserved += max(options)
    reserved += sum(sum(usage.values()) for usage in (personal_used,shared_used,separate_used))
    if extra_world:
        reserved += plan_bytes('world',3)
    headroom = max(0, limit - reserved)
    creator_bytes = plan_bytes('free',3) + plan_bytes('free',4)
    def default_estimate(current_mb, recipients):
        # Budget the full increase for each account or invitation that can use this default.
        increase_mb = headroom // (recipients * MB) if recipients else None
        return dict(current_mb=current_mb, recipients=recipients, increase_mb=increase_mb,
                    max_mb=current_mb + increase_mb if increase_mb is not None else None)

    defaults = dict(
        standard_personal=default_estimate(plan_mb('free', 3, unlocked), standard_personal),
        standard_shared=default_estimate(plan_mb('free', 4, unlocked), standard_shared),
        verified_pool=default_estimate(VERIFIED_CREATOR_POOL_BYTES // MB, verified_pool),
    )
    paid_defaults = []
    for plan, details in PLANS.items():
        if plan == 'free':
            continue
        if plan in COMBINED_PLANS:
            allowances = dict(combined=default_estimate(plan_mb(plan, 3, unlocked), plan_recipients[plan]))
        else:
            allowances = dict(
                personal=default_estimate(plan_mb(plan, 3, unlocked), plan_personal_recipients[plan]),
                shared=default_estimate(plan_mb(plan, 4, unlocked), plan_recipients[plan]),
            )
        paid_defaults.append(dict(plan=plan, name=details[1], allowances=allowances))
    return dict(capacity=capacity, limit=limit, percent=percent, reserved=reserved,
                headroom=headroom, over=max(0,reserved-limit), accounts=accounts, pending=pending,
                host_capacity=host, host_target=host*HOST_TARGET_PERCENT//100 if host is not None else None,
                assigned_limit=capacity*percent//100, growth_unlocked=unlocked,
                default_estimates=defaults, plan_estimates=paid_defaults,
                creator_bytes=creator_bytes, creator_slots=headroom//creator_bytes,
                verified_slots=headroom//VERIFIED_CREATOR_POOL_BYTES)


def check(c, before, *, world=False):
    """Call within the same write transaction as the proposed change."""
    after = summary(c)
    if world:
        require_world_capacity(after)
    if after['over'] > before['over']:
        raise StorageAllocationConflict()
    return after


"""Owner-only billing snapshots and storage projections."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import json
import os
from portfolio_hub.web.outbound import urlopen
from xml.etree import ElementTree

from .storage_capacity import MB, state_value

BUCKET_USD_PER_GB = Decimal('0.015')
STORAGE_REVENUE_SHARE = Decimal('0.90')
HOBBY_MINIMUM_USD = Decimal('5')  # Hobby minimum when the import omits plan details.
SERVICE_FIELDS = ('cpuDollars', 'memoryDollars', 'egressDollars', 'volumeDollars', 'backupDollars', 'totalDollars')


def decimal_amount(value):
    if not isinstance(value, (str, int, float, Decimal)) or isinstance(value, bool):
        raise ValueError('Invalid amount.')
    try:
        amount = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError('Invalid amount.') from exc
    if not amount.is_finite() or not 0 <= amount <= 1_000_000:
        raise ValueError('Invalid amount.')
    return amount


def reference_rate():
    url = 'https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml'
    with urlopen(url, timeout=4) as response:
        data = response.read(32768)
    root = ElementTree.fromstring(data)
    day = root.find('.//*[@time]')
    rate = decimal_amount(day.find("./*[@currency='USD']").attrib['rate'])
    if not Decimal('0.5') <= rate <= 2:
        raise ValueError('The ECB reference rate is unavailable.')
    return dict(day=day.attrib['time'], usd_per_eur=str(rate))


def timestamp(value):
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError('Invalid billing date.')
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError('Billing dates need a time zone.')
    return stamp.astimezone(timezone.utc)


def service_snapshot(payload, now):
    if not isinstance(payload, dict) or not isinstance(payload.get('billingPeriod'), dict):
        raise ValueError('Paste current Railway project usage JSON.')
    project = payload.get('project')
    expected_project = os.getenv('RAILWAY_PROJECT_ID')
    if expected_project and (not isinstance(project, dict) or project.get('id') != expected_project):
        raise ValueError('Choose this Railway project when exporting usage.')
    period = payload['billingPeriod']
    start, end = timestamp(period.get('start')), timestamp(period.get('end'))
    if not start <= now < end or end-start > timedelta(days=40):
        raise ValueError('Import usage for the current Railway billing period.')
    services = payload.get('services')
    if not isinstance(services, list) or not 0 < len(services) <= 100:
        raise ValueError('The export must include the service breakdown.')
    rows = []
    for service in services:
        name = service.get('name') if isinstance(service, dict) else None
        if not isinstance(name, str) or not name.strip() or len(name) > 160:
            raise ValueError('Invalid Railway service name.')
        amounts = {key: str(decimal_amount(service.get(key))) for key in SERVICE_FIELDS}
        rows.append(dict(name=name, **amounts))
    return dict(start=start.isoformat(), end=end.isoformat(), captured=now.isoformat(),
                services=rows, usage=str(decimal_amount(payload.get('currentUsageDollars'))))


def bill_reference(now):
    """Only show the provider's own figures for the active billing cycle."""
    try:
        raw = json.loads(os.getenv('NEXOVIA_BILL_REFERENCE','{}'))
        start, end, captured = (timestamp(raw[k]) for k in ('start','end','captured'))
        if not start.timestamp() <= captured.timestamp() <= now < end.timestamp():
            return None
        values = {k:float(decimal_amount(raw[k])) for k in
                  ('usage','projected_usage','current_bill','projected_bill')}
        # A comparison only. Keep the provider's recorded bills unchanged.
        values['hobby_estimate'] = max(float(HOBBY_MINIMUM_USD), values['usage'], values['projected_usage'])
        if raw.get('plan') == 'hobby':
            values['plan'] = 'hobby'
            for key in ('plan_fee','credits_applied','credit_balance','hard_limit'):
                if raw.get(key) is not None:
                    values[key] = float(decimal_amount(raw[key]))
            if 'plan_fee' in values:
                values['hobby_estimate'] = max(values['plan_fee'],values['usage'],values['projected_usage'])
            storage = raw.get('storage')
            fields = ('media','recovery','db_used','db_size','web_used','web_size')
            if isinstance(storage,dict) and all(type(storage.get(k)) is int and 0 <= storage[k] <= 10**15 for k in fields):
                used = storage['media'] + storage['recovery']
                values['storage'] = {k:storage[k] for k in fields}
                values['storage'].update(bucket_free=max(0,10**12-used),bucket_limit=10**12)
        return dict(start=start.isoformat(),end=end.isoformat(),captured=captured.isoformat(),**values)
    except (ValueError,TypeError,KeyError,OverflowError):
        return None


def billing_snapshot(c):
    try:
        initial = json.loads(os.getenv('RAILWAY_BILLING_SNAPSHOT', '{}'))
    except (ValueError, TypeError):
        initial = {}
    if not isinstance(initial, dict):
        initial = {}
    stored = state_value(c, 'railway_service_costs')
    if stored and stored['captured'] >= initial.get('captured', ''):
        initial = {**(initial if initial.get('start') == stored['start'] else {}), **stored}
    # Service usage and workspace billing are independent observations.
    ref = bill_reference(datetime.now(timezone.utc).timestamp())
    if initial and ref and ref.get('plan') == 'hobby':
        try:
            same_cycle = timestamp(initial['start']) == timestamp(ref['start'])
            prior = initial.get('bill_captured') or initial.get('start')
            if same_cycle and timestamp(prior) <= timestamp(ref['captured']):
                initial.update(bill_captured=ref['captured'], **{
                    k: ref[k] for k in ('plan_fee','current_bill','projected_bill','projected_usage','hard_limit')
                    if k in ref})
                initial['workspace_usage'] = ref['usage']
        except (KeyError, ValueError, TypeError):
            pass
    return initial or None


def storage_funding(snapshot, gross_cents, projected_bytes, now):
    if not snapshot or 'fx' not in snapshot:
        return None
    rate_date = datetime.fromisoformat(snapshot['fx']['day']).date()
    if not 0 <= (now.date()-rate_date).days <= 7 or now >= timestamp(snapshot['end']):
        return None
    rate = decimal_amount(snapshot['fx']['usd_per_eur'])
    # Keep part of receipts available for transfers and performance. Count the
    # existing bill or projection as a baseline before allocating more storage.
    fee_cents = (gross_cents*35+500)//1000
    proceeds = Decimal(gross_cents-fee_cents)/100*rate
    baseline = max(decimal_amount(snapshot.get('plan_fee',HOBBY_MINIMUM_USD)), decimal_amount(snapshot['usage']),
                   decimal_amount(snapshot.get('projected_usage') or 0),
                   decimal_amount(snapshot.get('workspace_usage') or 0),
                   decimal_amount(snapshot.get('current_bill') or 0),
                   decimal_amount(snapshot.get('projected_bill') or 0))
    storage_usd = max(Decimal(0), proceeds*STORAGE_REVENUE_SHARE-baseline)
    hard_limit = snapshot.get('hard_limit')
    if hard_limit is not None:
        metered = max(decimal_amount(snapshot['usage']), decimal_amount(snapshot.get('workspace_usage') or 0),
                      decimal_amount(snapshot.get('projected_usage') or 0))
        storage_usd = min(storage_usd,max(Decimal(0),decimal_amount(hard_limit)-metered))
    funded_gb = int(storage_usd/BUCKET_USD_PER_GB)
    projected_gb = (projected_bytes+1000*MB-1)//(1000*MB)
    cost = Decimal(projected_gb)*BUCKET_USD_PER_GB
    return dict(funded_bytes=funded_gb*1000*MB, fits=cost <= storage_usd,
                storage_cents=int((cost*100).quantize(Decimal(1), rounding=ROUND_HALF_UP)))

'''Meter the running web replica. Never post projections to the payments ledger.'''
from contextlib import closing
from datetime import datetime
import json
import os
import time

from .membership import BILLING_ZONE
from .spending import window
from .railway_costs import bill_reference
from .storage_capacity import state_value

# Railway container pricing, USD per vCPU-minute and GiB-minute.
CPU = 0.000463
RAM = 0.000231
STATE = 'hosting_compute_window'


def samples(monitor):
    with monitor.lock:
        return list(monitor.history)


def integrate(rows, start, end):
    duration = cpu = memory = 0.0
    for previous, row in zip(rows, rows[1:]):
        if row['at'] <= start or previous['at'] >= end or row['ram'] is None:
            continue
        dt = min(row['at'], end) - max(previous['at'], start)
        if dt <= 0 or row['at'] - previous['at'] > 15:
            continue
        duration += dt
        cpu += max(0, row['cpu']) / 100 * dt
        memory += max(0, row['ram']) / 1024 * dt
    return duration, cpu, memory


def totals(c, rows, period, start, now):
    saved = state_value(c,STATE,{}) or {}
    if saved.get('period') != period:
        saved = {}
    cursor = max(start,saved.get('through',start))
    seconds,cpu,ram = integrate(rows,cursor,now)
    return dict(period=period,through=max(cursor,min(now,rows[-1]['at'])) if rows else cursor,
                seconds=saved.get('seconds',0)+seconds,
                cpu=saved.get('cpu',0)+cpu,ram=saved.get('ram',0)+ram)


def checkpoint(db, monitor):
    # Reuse the maintenance cycle. Store just one aggregate, never a request log.
    rows = samples(monitor)
    if len(rows)<2:
        return
    now = time.time()
    period = datetime.fromtimestamp(now,BILLING_ZONE).strftime('%Y-%m')
    with closing(db()) as c,c:
        c.execute('BEGIN IMMEDIATE')
        data = totals(c,rows,period,window(period)[0],now)
        c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(STATE,json.dumps(data)))


def replica_load(rows, now):
    """Time-weighted percentages over the last 30 seconds, independent of billing."""
    cpu = ram = cpu_time = ram_time = 0.0
    for previous, row in zip(rows, rows[1:]):
        interval = row['at'] - previous['at']
        dt = min(now, row['at']) - max(previous['at'], now-30)
        if dt <= 0 or not 0 < interval <= 15:
            continue
        limit = row.get('cpu_limit')
        start, end = previous.get('container_seconds'), row.get('container_seconds')
        if limit and previous.get('cpu_limit') == limit and start is not None and end is not None and end >= start:
            cpu += (end-start) * dt / (interval * limit)
            cpu_time += dt
        if row.get('ram_limit') and row.get('ram') is not None:
            ram += row['ram'] * dt / row['ram_limit']
            ram_time += dt
    return dict(cpu=round(100*cpu/cpu_time, 3) if cpu_time else None,
                ram=round(100*ram/ram_time, 3) if ram_time else None)


def estimate(c,monitor,owner,now=None):
    now = time.time() if now is None else now
    month = datetime.fromtimestamp(now,BILLING_ZONE).strftime('%Y-%m')
    start,_ = window(month)
    rows = samples(monitor)
    result = dict(ready=False,period=month)
    if owner:
        result['reference'] = bill_reference(now)
    seconds,cpu,ram = integrate(rows,max(start,now-300),now)
    if not seconds or now-rows[-1]['at']>15:
        return result
    result["load"] = replica_load(rows[-20:], now)
    total = totals(c,rows,month,start,now)
    # Price only observed intervals. Gaps and future load are unknown.
    measured = (total['cpu']*CPU+total['ram']*RAM)/60
    recent = (cpu*CPU+ram*RAM)/60
    result.update(ready=True,at=int(rows[-1]['at']),seconds=round(seconds),
                  cpu=round(cpu/seconds,4),ram=round(ram/seconds,4),
                  recent=round(recent,8),sampled=round(measured,8),
                  coverage=round(100*min(1,total['seconds']/max(1,now-start)),2))
    return result

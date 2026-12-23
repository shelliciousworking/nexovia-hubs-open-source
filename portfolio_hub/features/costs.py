"""Owner-entered monthly hosting usage snapshots."""
from contextlib import closing
from datetime import datetime, timezone
import json
import re
from secrets import compare_digest
from xml.etree.ElementTree import ParseError
import time
from .finance import active_plan_counts, hosting_tables
from .membership import BILLING_ZONE, tables as membership_tables
from flask import abort, jsonify, request
from .railway_costs import billing_snapshot, reference_rate, service_snapshot
from . import spending, live_costs, storage_capacity


def register_owner_costs(app,db,is_owner,csrf,is_manager,monitor):
    @app.route('/api/owner-costs',methods=['GET','POST'])
    def owner_costs():
        if request.method=='GET' and request.args.get('live')=='1':
            owner=is_owner()
            with closing(db()) as c,c:
                if not owner and not is_manager(c):abort(403)
                return jsonify(live_costs.estimate(c,monitor,owner))
        if not is_owner():
            if request.method!='GET':abort(403)
            with closing(db()) as c,c:
                if not is_manager(c):abort(403)
                snapshot=billing_snapshot(c)
                fields=('usage','services','start','end','captured','fx')
                return jsonify(read_only=True,railway={key:snapshot[key] for key in fields if key in snapshot} if snapshot else None)
        if request.method=='POST':
            if not compare_digest(request.headers.get('X-CSRF-Token',''),csrf()):abort(403)
            data=request.get_json(silent=True)
            if not isinstance(data,dict):abort(400)
            if data.get('action')=='import-railway':
                payload=data.get('usage')
                if not isinstance(payload,str) or len(payload)>256000:abort(400)
                try:
                    snapshot=service_snapshot(json.loads(payload),datetime.now(timezone.utc))
                except (ValueError,TypeError) as exc:
                    return jsonify(error=str(exc)),400
                try:
                    snapshot['fx']=reference_rate()
                except (OSError,ValueError,TypeError,AttributeError,ParseError):
                    pass
                with closing(db()) as c,c:
                    c.execute('BEGIN IMMEDIATE')
                    previous=billing_snapshot(c)
                    if 'fx' not in snapshot and previous and 'fx' in previous:
                        snapshot['fx']=previous['fx']
                    c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',('railway_service_costs',json.dumps(snapshot)))
                return jsonify(ok=True)
        with closing(db()) as c,c:
            hosting_tables(c)
            membership_tables(c)
            if request.method=='POST' and data.get('action')=='spend-adjustment':
                period=data.get('period')
                category=data.get('category')
                cents=data.get('cents')
                if (not isinstance(period,str) or not spending.PERIOD.fullmatch(period)
                        or category not in ('cost','revenue','malware') or type(cents) is not int
                        or abs(cents)>10_000_000):
                    abort(400,'Enter a month, category and amount within the allowed range.')
                c.execute('BEGIN IMMEDIATE')
                key='spending:'+period
                amounts=spending.state_value(c,key,{})
                total=amounts.get(category,0)+cents
                if abs(total)>100_000_000 or category=='malware' and total<0:
                    abort(400,'The resulting amount is outside the allowed range.')
                amounts[category]=total
                c.execute('INSERT OR REPLACE INTO state VALUES (?,?)',(key,json.dumps(amounts)))
                return jsonify(ok=True)
            if request.method=='POST':
                period,cents=data.get('period'),data.get('cents')
                if data.get('action')=='estimate':
                    if type(cents) is not int or not 0<=cents<=10_000_000:abort(400,'Enter a valid EUR estimate.')
                    c.execute('INSERT OR REPLACE INTO hosting_forecast VALUES (1,?)',(cents,))
                    return jsonify(ok=True)
                if (not isinstance(period,str) or not re.fullmatch(r'20[0-9]{2}-(0[1-9]|1[0-2])',period)
                        or type(cents) is not int or not 0<=cents<=10_000_000):
                    return jsonify(error='Enter a billing month and a USD amount with up to two decimals.'),400
                c.execute('INSERT INTO hosting_costs VALUES (?,?,?) ON CONFLICT(period) DO UPDATE SET cents=excluded.cents,recorded=excluded.recorded',
                          (period,cents,datetime.now(timezone.utc).isoformat(timespec='seconds')))
            rows=c.execute('SELECT period,cents,recorded FROM hosting_costs ORDER BY period DESC').fetchall()
            estimated=c.execute('SELECT cents FROM hosting_forecast WHERE id=1').fetchone()
            railway=billing_snapshot(c)
            from .payments import payment_tables
            payment_tables(c)
            month=datetime.now(BILLING_ZONE).strftime('%Y-%m')
            report_month=request.args.get('period',month)
            if not spending.PERIOD.fullmatch(report_month):abort(400)
            calculation=spending.report(c,report_month,railway)
            media=storage_capacity.summary(c)
            allocation={k:media[k] for k in ('limit','reserved','headroom','over')}
            allocation['paused']=storage_capacity.state_value(c,'storage_allocation_paused',False)
            counts=active_plan_counts(c,time.time())
            subscribers=sum(count for (_,cents),count in counts.items() if cents)
            gross=sum(count*cents for (_,cents),count in counts.items())
        return jsonify(total=sum(r[1] for r in rows),month=datetime.now(timezone.utc).strftime('%Y-%m'),
                       allocation=allocation,railway=railway,report=calculation,estimate=estimated[0] if estimated else None,active_subscribers=subscribers,plan_mrr=gross,net_plan_mrr=gross-(gross*35+500)//1000,
                       items=[dict(period=p,cents=n,recorded=t) for p,n,t in rows])

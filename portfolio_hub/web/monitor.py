# Process-local telemetry with periodic persistence for security counters.
import logging
from collections import deque
from threading import Lock, Thread
import time, shutil
from statistics import median
from pathlib import Path

def container_cpu(root=Path('/sys/fs/cgroup')):
    """Return cumulative CPU seconds across all workers and the replica quota."""
    try:
        quota, period = (root/'cpu.max').read_text().split()
        used = dict(line.split() for line in (root/'cpu.stat').read_text().splitlines())['usage_usec']
        limit = int(quota) / int(period)
        if limit > 0:
            return int(used) / 1_000_000, limit
    except (OSError, KeyError, ValueError, ZeroDivisionError, OverflowError):
        pass
    return None, None


class Monitor:
    def __init__(self, data, settings=None, *, signals=None):
        self.signals = signals
        self.data=Path(data); self.lock=Lock(); self.history=deque(maxlen=1800); self.events=deque(maxlen=100)
        self.settings={'enabled':False,'adaptive':True,'threshold':100,'duration':10,'restricted':0,'refresh':5,**(settings or {})}
        self.started=time.monotonic(); self.last=self.started; self.cpu=time.process_time(); self.seq=0
        self.incoming=self.public_incoming=self.accepted=self.rejected=self.active=self.errors=0; self.latencies=deque(maxlen=2048)
        self.baseline=deque(maxlen=450)
        self.trend=None
        self.severe_since=None
        self.restart_hold=self.data/'traffic-recovery.hold'
        self.status_checks=self.assets=0
        self.flood_watch=None
        self.flood_high_since=None
        self.surge_since=None; self.pause_limit=None; self.pause_reason=None
        self.locked=False; self.over_since=None; self.quiet_since=None; self.last_allowed=-1; self.running=False; self.disk=None
        if self.restart_hold.is_file():
            self.locked=True
            self.pause_reason='restart_review'
    def start(self):
        with self.lock:
            if self.running:return
            self.running=True
            Thread(target=self.loop,daemon=True,name='diagnostics').start()
    def enter(self, exempt=False, *, channel=None):
        with self.lock:
            self.incoming+=1
            if channel=='status': self.status_checks+=1
            if channel=='asset': self.assets+=1
            if not exempt:self.public_incoming+=1
            now=int(time.monotonic())
            if self.locked and not exempt:
                if self.pause_reason=='suspected_flood' or not self.settings['restricted'] or self.last_allowed==now:
                    self.rejected+=1
                    if self.pause_reason=='suspected_flood':
                        self.flood_watch['blocked']+=1
                        if self.signals is not None:self.signals.record('flood_block')
                    return False
                self.last_allowed=now
            self.accepted+=1;self.active+=1;return True
    def record_status_check(self):
        with self.lock:
            self.incoming+=1
            self.accepted+=1
            self.status_checks+=1

    def leave(self, elapsed, status, public=True):
        with self.lock:
            self.active=max(0,self.active-1)
            if public:
                self.latencies.append(elapsed*1000)
                self.errors+=int(status>=500)
    def loop(self):
        while True:
            time.sleep(2)
            try:self.sample()
            except Exception: pass
            if self.signals is not None and self.seq % 8 == 0:
                try:
                    self.signals.flush()
                except Exception:
                    logging.getLogger(__name__).exception('Security counters could not be saved')
    def sample(self):
        now=time.monotonic(); cpu=time.process_time(); mem=limit=None
        try:
            mem=int(Path('/sys/fs/cgroup/memory.current').read_text())/1048576
            raw=Path('/sys/fs/cgroup/memory.max').read_text().strip();limit=int(raw)/1048576 if raw!='max' else None
        except (OSError,ValueError):
            try:
                import psutil
                mem=psutil.Process().memory_info().rss/1048576
            except (ImportError,OSError):pass
        if self.seq%30==0:
            try:self.disk=round(shutil.disk_usage(self.data).used/1048576,1)
            except OSError:pass
        container_seconds, cpu_limit = container_cpu()
        with self.lock:
            dt=max(.001,now-self.last);rate=self.incoming/dt; self.seq+=1
            ls=sorted(self.latencies)
            p95=ls[int(.95*(len(ls)-1))] if ls else None
            cpu_percent=100*(cpu-self.cpu)/dt
            pressure=cpu_percent>=75 or self.active>=8 or (p95 is not None and p95>=750)
            public_rate=self.public_incoming/dt
            self.update_admission(now,dt,public_rate,pressure)
            row=dict(seq=self.seq,at=time.time(),cpu=round(cpu_percent,2),ram=round(mem,2) if mem is not None else None,ram_limit=limit,incoming=round(rate,2),accepted=round(self.accepted/dt,2),rejected=round(self.rejected/dt,2),active=self.active,public_incoming=round(public_rate,2),status_checks=round(self.status_checks/dt,2),assets=round(self.assets/dt,2),latency=round(sum(ls)/len(ls),2) if ls else None,p95=round(p95,2) if p95 is not None else None,errors=self.errors,disk=self.disk,uptime=int(now-self.started))
            row.update(container_seconds=container_seconds, cpu_limit=cpu_limit)
            self.history.append(row)
            if self.seq%30==0:self.measure_trend(row['at'])
            self.last=now;self.cpu=cpu;self.incoming=self.public_incoming=self.accepted=self.rejected=self.errors=0;self.latencies.clear()
            self.status_checks=self.assets=0
    def update_admission(self, now, elapsed, rate, pressure=False):
        threshold=self.settings['threshold']
        if self.locked:
            if self.pause_reason=='restart_review':return
            adaptive=self.pause_reason=='suspected_flood'
            quiet_rate=threshold*.75
            if adaptive:
                # A sustained drop below the activation level can clear an
                # automatic pause once the server has room to serve traffic.
                quiet_rate=self.pause_limit*(.55 if pressure else .8)
                self.measure_flood_watch(now,elapsed,rate,quiet_rate)
                self.measure_severity(now,elapsed,rate,threshold)
            if rate>quiet_rate:
                self.quiet_since=None
                return
            if self.quiet_since is None or adaptive and elapsed>4:
                self.quiet_since=now-min(elapsed,3) if adaptive else now-elapsed
            quiet_for=20 if adaptive else max(10,self.settings['duration'])
            if now-self.quiet_since>=quiet_for:
                self.clear_restriction('Traffic protection cleared after sustained quiet')
            return

        # Use recent healthy process samples. Suspect or overloaded intervals
        # stay out of the reference so a flood cannot become the new normal.
        while self.baseline and now-self.baseline[0][0]>900:
            self.baseline.popleft()
        reference=0
        if len(self.baseline)>=20:
            rates=sorted(rate for _,rate in self.baseline)
            reference=rates[int(.90*(len(rates)-1))]
        adaptive_limit=max(20,threshold*.4,reference*4)
        if self.settings['adaptive'] and rate>=adaptive_limit and pressure:
            if self.surge_since is None or elapsed>4:
                self.surge_since=now-min(elapsed,3)
            if now-self.surge_since>=6:
                self.locked=True
                self.pause_reason='suspected_flood'
                if self.signals is not None:self.signals.record('flood_pause')
                self.pause_limit=adaptive_limit
                self.flood_watch={
                    'state':'measuring','started_at':time.time(),'ended_at':None,
                    'initial_rate':round(rate,2),'pause_rate':None,'blocked':0,
                    'sustained_observed':False,
                }
                self.flood_high_since=None
                self.events.append({'at':time.time(),'event':'Adaptive protection activated: unusual traffic and sustained server pressure'})
                return
        else:
            self.surge_since=None
            if not pressure:
                self.baseline.append((now,rate))

        if not self.settings['enabled'] or rate<=threshold:
            self.over_since=None
            return
        if self.over_since is None:
            self.over_since=now-elapsed
        if now-self.over_since>=self.settings['duration']:
            self.locked=True
            self.pause_reason='traffic'
            if self.signals is not None:self.signals.record('overload')
            self.events.append({'at':time.time(),'event':'Overload restriction activated'})

    def measure_trend(self,now):
        # Exclude incomplete windows so a short spike cannot masquerade as growth.
        windows=[[] for _ in range(6)]
        for row in self.history:
            age=now-row['at']
            if 0<=age<1800 and row['at']<now-60:
                windows[int(age//300)].append(row['public_incoming'])
        self.trend=None
        if any(len(window)<90 for window in windows):
            return
        recent,previous,earlier=(median(window) for window in windows[:3])
        baseline=median(value for window in windows[3:] for value in window)
        self.trend={'recent':round(recent,2),'baseline':round(baseline,2),
                    'rising':recent>previous*1.25>earlier*1.25**2
                             and recent>=max(earlier+5,baseline*2,self.settings['threshold']*.25)}

    def measure_severity(self,now,elapsed,rate,threshold):
        if rate<max(threshold,self.pause_limit*2):
            self.severe_since=None
            return
        if self.severe_since is None or elapsed>4:
            self.severe_since=now
        if now-self.severe_since>=30 and not self.restart_hold.exists():
            try:
                self.restart_hold.touch(exist_ok=True)
            except OSError:
                self.severe_since=now
                self.events.append({'at':time.time(),'event':'Traffic restart safeguard could not be saved'})

    def measure_flood_watch(self, now, elapsed, rate, quiet_rate):
        watch=self.flood_watch
        watch['pause_rate']=round(rate,2)
        if rate<=quiet_rate:
            self.flood_high_since=None
            watch['state']='settling'
        elif rate<self.pause_limit:
            self.flood_high_since=None
            watch['state']='measuring'
        else:
            if self.flood_high_since is None or elapsed>4:
                self.flood_high_since=now-min(elapsed,3)
            if now-self.flood_high_since>=8:
                watch['state']='continuing'
                if not watch['sustained_observed']:
                    watch['sustained_observed']=True
                    if self.signals is not None:self.signals.record('flood_persisted')
                    self.events.append({'at':time.time(),'event':'High public request volume persisted during the automatic pause'})
            else:
                watch['state']='measuring'

    def public_pause_reason(self):
        with self.lock:
            return (self.pause_reason or 'traffic') if self.locked else None

    def clear_restriction(self, event):
        if self.pause_reason=='suspected_flood' and self.flood_watch:
            self.flood_watch.update(state='ended',ended_at=time.time())
        self.restart_hold.unlink(missing_ok=True)
        self.severe_since=None
        self.flood_high_since=None
        self.locked=False
        self.over_since=self.quiet_since=self.surge_since=None
        self.pause_limit=self.pause_reason=None
        self.last_allowed=-1
        self.events.append({'at':time.time(),'event':event})

    def configure(self, settings):
        with self.lock:
            self.settings.update(settings)
            self.over_since=self.quiet_since=self.surge_since=None
            active_setting='adaptive' if self.pause_reason=='suspected_flood' else 'enabled'
            if self.locked and self.pause_reason!='restart_review' and not self.settings[active_setting]:
                self.clear_restriction('Traffic protection disabled by owner')

    def resume(self):
        with self.lock:
            self.clear_restriction('Owner resumed activity')
            self.incoming=self.public_incoming=self.status_checks=self.assets=self.accepted=self.rejected=self.errors=0
            self.latencies.clear()
            self.last=time.monotonic()
            self.cpu=time.process_time()

    def snapshot(self, after):
        with self.lock:return dict(settings=dict(self.settings),trend=self.trend,locked=self.locked,reason=self.pause_reason,traffic_watch=dict(self.flood_watch) if self.flood_watch else None,latest=self.history[-1] if self.history else None,samples=[r for r in self.history if r['seq']>after],events=list(self.events))

"""Observed wall time, including waits and retries; the target is not a quality gate."""
from datetime import datetime, timezone


def summarize(job, attempts, events, now=None):
    now=now or datetime.now(timezone.utc)
    ready=[e['at'] for e in events if e['type'] in ('video_ready','production_plan_ready')]
    end=max(ready) if ready and job['state'] in ('completed','ready_for_production') else now
    elapsed=max(0.,(end-job['created_at']).total_seconds())
    paused=0.;start=None
    for e in sorted(events,key=lambda r:r['at']):
        if e['at']>end:continue
        if e['type']=='pause' and start is None:start=e['at']
        elif e['type'] in ('resume','cancel') and start is not None:
            paused+=(e['at']-start).total_seconds();start=None
    if start is not None:paused+=(end-start).total_seconds()
    stages={}
    for a in attempts:
        key=a['stage_key'];stop=min(a.get('ended_at') or end,end)
        row=stages.setdefault(key,{'first':a['started_at'],'last':stop,'attempts':0,'execution_seconds':0.,'model_seconds':0.,'model_calls':0})
        row['first']=min(row['first'],a['started_at']);row['last']=max(row['last'],stop)
        row['attempts']+=1;row['execution_seconds']+=max(0.,(stop-a['started_at']).total_seconds())
        usage=a.get('usage') or {};row['model_seconds']+=usage.get('model_seconds',0.);row['model_calls']+=usage.get('model_calls',0)
    for row in stages.values():
        row['wall_seconds']=max(0.,(row.pop('last')-row.pop('first')).total_seconds())
        row['between_attempts_seconds']=max(0.,row['wall_seconds']-row['execution_seconds'])
        for key in ('wall_seconds','execution_seconds','between_attempts_seconds','model_seconds'):row[key]=round(row[key],3)
    return {'wall_seconds':round(elapsed,3),'user_pause_seconds':round(paused,3),'target_seconds':3600,
        'target_exceeded':elapsed>3600,'stages':stages,
        'scope':'Creation to final availability/current time; includes queues, providers, retries and pauses. Per-stage wall overlaps across parallel stages; do not sum. Missing historical model metrics are not zero-call evidence.'}


def read(c, job):
    attempts=c.execute('SELECT stage_key,state,started_at,ended_at,usage FROM attempts WHERE job_id=%s ORDER BY started_at',(job['id'],)).fetchall()
    events=c.execute("SELECT type,at FROM events WHERE job_id=%s AND type=ANY(%s) ORDER BY at",(job['id'],['pause','resume','cancel','video_ready','production_plan_ready'])).fetchall()
    return summarize(job,attempts,events)

"""Read evidence, promote bounded lessons, freeze them for future jobs only.

No media jobs, providers, model calls, shell patches, or production retries are created.
Unknown/code failures enter a review inbox; Codex prepares a separate tested patch.
"""
import argparse
import json
from pathlib import Path
from psycopg.types.json import Jsonb
from factory.contracts import digest
from factory.files import read_result, verified
from factory.graph import code_revision
from factory.store import Store
from . import VERSION
from .rules import RULES, classify, diagnostic, fingerprint, remedy


def install(store, path):
 store.migrate(path)
 with store.tx() as c:
  c.execute('''INSERT INTO learning_config(singleton,executor_sha256,baseline_event_id)
               SELECT true,%s,COALESCE(max(id),0) FROM events ON CONFLICT DO NOTHING''', (code_revision(),))


def result(base, stage):
 if not stage or stage['state'] != 'succeeded' or not stage.get('output'): return None
 value = read_result(base, stage['output'])
 return value.get('result',value)


def final_proof(base, job, stages):
 if job['state'] != 'completed': return None
 values = {k:result(base,stages.get(k)) for k in ('delivery','qa','critic_content','critic_visual')}
 if not all(values.values()): return None
 delivery = values['delivery']; sha = delivery.get('video',{}).get('sha256')
 if not sha or delivery.get('final_video_ready') is not True: return None
 verified(base,delivery['video'])
 measurements = values['qa'].get('measurements',{})
 if measurements.get('video_sha256') != sha or measurements.get('blank_frames') != []: return None
 for key, role in [('critic_content','content'),('critic_visual','visual')]:
  v=values[key]
  if v.get('decision')!='PASS' or v.get('issues')!=[] or v.get('video_sha256')!=sha or v.get('review_role')!=role: return None
 return {'job_id':str(job['id']), 'video_sha256':sha,
         'outputs':{k:stages[k]['output'] for k in values}, 'scope':'machine_verified_not_human_acceptance'}


def promote(c, job, name, proof, config):
 rule=RULES[name]; profile=job['manifest']['profile']
 # Rules are compatible with the tested installed executor, not every future version.
 c.execute('''INSERT INTO learning_rules(id,version,instruction,roles,executor_sha256,profile_id,profile_version,profile_sha256,state,evidence)
  VALUES(%s,1,%s,%s,%s,%s,%s,%s,'active',%s) ON CONFLICT(id) DO NOTHING''',
  (name,rule['instruction'],rule['roles'],config['executor_sha256'],profile['id'],profile['version'],job['manifest']['profile_sha256'],Jsonb(proof)))


def last_success(events, key):
 return max((e['id'] for e in events if e['type']=='succeeded' and e['stage_key']==key),default=0)


def inspect_job(store, c, job, config):
 jid=job['id']; base=store.settings.root/str(jid)
 stages={r['key']:r for r in c.execute('SELECT * FROM stages WHERE job_id=%s ORDER BY ordinal',(jid,))}
 events=c.execute('SELECT id,stage_key,type,data FROM events WHERE job_id=%s ORDER BY id',(jid,)).fetchall()
 # A later requested version invalidates visual success as general training evidence.
 superseded=bool(c.execute("SELECT 1 FROM jobs WHERE payload->'revision'->>'parent_job'=%s OR payload->'speech_parent'->>'parent_job'=%s LIMIT 1",(str(jid),str(jid))).fetchone())
 proof=final_proof(base,job,stages) if not superseded else None
 repairs=[s for s in stages.values() if s['spec']['kind']=='repair_agent']
 failed=[e for e in events if e['type']=='attempt_failed']
 for event in failed:
  key=event['stage_key']; category=event['data'].get('category','task')
  msg=diagnostic(event['data'].get('error','')); family=classify(key,category,msg)
  fp=fingerprint(key,category,msg); state='observed'; details={'family':family}
  if family=='external_dependency': state='external_dependency'
  elif last_success(events,key)>event['id']: state='resolved_unlearned'
  latest_failure=max(e['id'] for e in failed if e['stage_key']==key)
  # A remedy that did not resolve this incident cannot be promoted because a
  # different later remedy eventually delivered the video.
  eligible=[]
  for r in repairs:
   if r['spec'].get('failed_stage')!=key: continue
   started=max((e['id'] for e in events if e['type']=='repair_started' and e['stage_key']==r['key']),default=0)
   done=last_success(events,r['key'])
   if started>=event['id']-1 and done>event['id'] and done<last_success(events,key): eligible.append((done,r))
  if eligible and proof and event['id']==latest_failure:
   done,repair=max(eligible,key=lambda pair:pair[0]); plan=result(base,repair) or {}
   # A later unsuccessful repair for this same incident also prevents promotion.
   later=any(e['type']=='repair_started' and e['id']>done and any(r['key']==e['stage_key'] and r['spec'].get('failed_stage')==key for r in repairs) for e in events)
   lesson=remedy(plan,family) if not later else None
   if lesson:
    evidence=dict(proof,failure_event=event['id'],repair=repair['key'],diagnosis=repair['output'])
    promote(c,job,lesson,evidence,config)
    state='verified';details.update(rule_id=lesson,repair=repair['key'])
  if superseded: state='superseded_result'
  c.execute('''INSERT INTO learning_incidents(event_id,job_id,stage_key,category,fingerprint,diagnostic,status,details)
   VALUES(%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(event_id) DO UPDATE
   SET status=excluded.status,details=excluded.details,updated_at=now()''',
   (event['id'],jid,key,category,fp,msg,state,Jsonb(details)))
  # A known family recurring after a learned rule was applied quarantines that
  # rule for future jobs; frozen running jobs remain reproducible.
  family_rules={'crop_coverage':['exact_source_boundaries'],'alignment_aliases':['alignment_aliases']}.get(family,[])
  for rule_id in family_rules:
   applied=c.execute('SELECT 1 FROM learning_applied WHERE job_id=%s AND rule_id=%s',(jid,rule_id)).fetchone()
   if applied:
    c.execute("UPDATE learning_rules SET state='suspended',updated_at=now(),evidence=evidence||%s WHERE id=%s AND state='active'",
              (Jsonb({'suspension':{'reason':'recurrence_after_application','event_id':event['id'],'job_id':str(jid)}}),rule_id))
  # Backfill records old history without opening obsolete engineering work.
  if last_success(events,key)>event['id'] and stages.get(key,{}).get('state')=='succeeded':
   # A solved earlier stage is not a new code defect when a later stage fails.
   # Preserve its packet and leave any active engineering work under its owner.
   c.execute("""UPDATE learning_reviews SET state='resolved',result=%s,updated_at=now()
    WHERE fingerprint=%s AND job_id=%s AND event_id=%s AND state='pending'""",
    (Jsonb({'reason':'stage_succeeded_after_failure','success_event':last_success(events,key),
            'output':stages[key]['output']}),fp,jid,event['id']))
  if (event['id']>config['baseline_event_id'] and job['state']=='failed' and
      stages.get(key,{}).get('state')=='failed' and last_success(events,key)<event['id'] and
      event['id']==latest_failure and family!='external_dependency'):
   active=any(s['state'] in {'pending','running','waiting_account'} for s in repairs)
   if not active:
    packet={'job_id':str(jid),'failure_event':event['id'],'stage':key,'diagnostic':msg,'family':family,
            'manifest_sha256':digest(job['manifest']),'executor_sha256':config['executor_sha256'],
            'status':'needs_reproducer','requirements':['Reproduce the concrete defect in an isolated server checkout.',
             'Add a regression that fails before the proposed fix and passes after it.',
             'Preserve gates, immutable media, paid identities and account limits. Never deploy automatically.']}
    # A newly observed recurrence after a closed patch must not disappear behind
    # its old deduplication key. Retain the old engineering evidence separately.
    c.execute('''INSERT INTO learning_review_history(fingerprint,event_id,job_id,state,packet,result)
      SELECT fingerprint,event_id,job_id,state,packet,result FROM learning_reviews
      WHERE fingerprint=%s AND event_id<%s AND state IN ('applied','resolved')
      AND updated_at<(SELECT at FROM events WHERE id=%s)
      ON CONFLICT DO NOTHING''',(fp,event['id'],event['id']))
    c.execute('''INSERT INTO learning_reviews(fingerprint,job_id,event_id,packet) VALUES(%s,%s,%s,%s)
      ON CONFLICT(fingerprint) DO UPDATE SET job_id=excluded.job_id,event_id=excluded.event_id,
      packet=excluded.packet,state='pending',result=NULL,updated_at=now()
      WHERE learning_reviews.event_id<excluded.event_id AND learning_reviews.state IN ('applied','resolved')
      AND learning_reviews.updated_at<(SELECT at FROM events WHERE id=excluded.event_id)''',
      (fp,jid,event['id'],Jsonb(packet)))
 # Also learn from explicit measured visual corrections, not only repair agents.
 if proof and job['payload'].get('revision') and stages.get('compose'):
  compose=result(base,stages['compose']) or {}
  plan=compose.get('revision_plan') or {}
  masks=[m for s in plan.get('shots',[]) for m in s.get('caption_masks',[])]
  if masks and all(m.get('purpose')=='speech_subtitle' and m.get('end',0)>m.get('start',0) for m in masks):
   promote(c,job,'speech_caption_masks',dict(proof,correction=stages['compose']['output']),config)
 # Never reactivate a withdrawn rule merely because its old evidence still passes.
 for r in c.execute("SELECT id,evidence FROM learning_rules WHERE state='active'").fetchall():
  source=r['evidence'].get('job_id')
  if c.execute("SELECT 1 FROM jobs WHERE payload->'revision'->>'parent_job'=%s OR payload->'speech_parent'->>'parent_job'=%s LIMIT 1",(source,source)).fetchone():
   c.execute("UPDATE learning_rules SET state='suspended',updated_at=now(),evidence=evidence||%s WHERE id=%s",
    (Jsonb({'suspension':{'reason':'source_result_revised'}}),r['id']))


def run_once(store):
 with store.tx() as c:
  if not c.execute('SELECT pg_try_advisory_xact_lock(hashtext(%s)) ok',(store.settings.schema+':learning',)).fetchone()['ok']: return {'busy':True}
  config=c.execute('SELECT * FROM learning_config WHERE singleton FOR UPDATE').fetchone()
  if not config: raise ValueError('Learning schema not installed')
  end=c.execute('SELECT COALESCE(max(id),0) id FROM events').fetchone()['id']
  changed=c.execute('''SELECT j.* FROM jobs j WHERE EXISTS(SELECT 1 FROM events e WHERE e.job_id=j.id AND e.id>%s AND e.id<=%s)
                       OR EXISTS(SELECT 1 FROM learning_scans s WHERE s.job_id=j.id AND s.retry_at<=now())
                       ORDER BY j.created_at''',(config['cursor'],end)).fetchall()
  errors=[]
  for job in changed:
   try:
    with c.transaction():
     inspect_job(store,c,job,config)
     c.execute('DELETE FROM learning_scans WHERE job_id=%s',(job['id'],))
   except (OSError,ValueError,KeyError,TypeError) as exc:
    # Do not publish exception text, donor strings or provider internals.
    errors.append({'job_id':str(job['id']),'error':type(exc).__name__})
    c.execute('''INSERT INTO learning_scans(job_id,error,retry_at) VALUES(%s,%s,now()+interval '10 minutes')
                 ON CONFLICT(job_id) DO UPDATE SET error=excluded.error,retry_at=excluded.retry_at''',(job['id'],type(exc).__name__))
  c.execute('UPDATE learning_config SET cursor=%s,last_run=now(),last_error=%s WHERE singleton',
            (end,json.dumps(errors) if errors else None))
  return {'version':VERSION,'jobs_examined':len(changed),'cursor':end,'errors':errors}


def status(store):
 with store.tx() as c:
  config=c.execute('SELECT enabled,cursor,last_run,last_error,executor_sha256 FROM learning_config').fetchone()
  rules=c.execute('SELECT id,version,state,evidence FROM learning_rules ORDER BY id').fetchall()
  counts=c.execute('SELECT status,count(*) n FROM learning_incidents GROUP BY status ORDER BY status').fetchall()
  reviews=c.execute("SELECT fingerprint,job_id,event_id,state,packet,result FROM learning_reviews WHERE state IN ('pending','preparing','ready') ORDER BY created_at").fetchall()
  applied=c.execute('SELECT count(*) n FROM learning_applied').fetchone()['n']
  errors=c.execute('SELECT job_id,error,retry_at FROM learning_scans ORDER BY retry_at').fetchall()
 return {'version':VERSION,'config':config,'rules':rules,'incidents':counts,'reviews':reviews,'applied':applied,'evidence_errors':errors}


def main():
 ap=argparse.ArgumentParser();ap.add_argument('--status',action='store_true');ap.add_argument('--install',type=Path)
 args=ap.parse_args();store=Store()
 if args.install: install(store,args.install)
 print(json.dumps(status(store) if args.status else run_once(store),ensure_ascii=False,default=str))


if __name__=='__main__': main()

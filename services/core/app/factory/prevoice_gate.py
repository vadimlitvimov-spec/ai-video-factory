"""Bind pre-voice editorial review to the actual script and acquired visual files.

This checks presence and identity, not artistic quality. The server reviewer must
inspect the named files; inventing a positive review does not satisfy the process.
"""
from pathlib import Path
import hashlib,json

VISUAL_POLICY='product_action_result_v1'
VISUAL_ROLES={'product_ui','action_capture','actual_result','explanatory_animation','presenter'}
LICENSED_POLICY='licensed_donor_reedit_v1'

def sha(data):return hashlib.sha256(data).hexdigest()

def validate_prevoice(base,contract):
 base=Path(base).resolve();errors=[]
 def local_file(rel):
  p=(base/rel).resolve()
  if not p.is_relative_to(base)or not p.is_file():return None
  return p
 script=local_file('narration.txt')
 current=sha(script.read_text(encoding='utf-8-sig').strip().encode())if script else None
 if not current or current!=contract.get('script_sha256'):errors.append('PREVOICE_SCRIPT_CHANGED')
 policy=contract.get('visual_policy')
 if policy not in(VISUAL_POLICY,LICENSED_POLICY):errors.append('PREVOICE_VISUAL_POLICY_MISSING')
 roles=VISUAL_ROLES if policy!=LICENSED_POLICY else {'licensed_donor_footage','presenter'}
 if policy==LICENSED_POLICY:
  rights=contract.get('donor_authorization',{})
  source=local_file(rights.get('source_path',''))
  if rights.get('user_confirmed_rights')is not True or not rights.get('instruction_excerpt'):errors.append('PREVOICE_DONOR_AUTHORIZATION_MISSING')
  if not source or sha(source.read_bytes())!=rights.get('source_sha256'):errors.append('PREVOICE_DONOR_SOURCE_CHANGED')
 rows=[];beats=contract.get('beats',[]);ids=[b.get('id')for b in beats]
 if not beats or len(set(ids))!=len(ids)or set(ids)!=set(contract.get('required_beat_ids',[])):errors.append('PREVOICE_BEAT_COVERAGE')
 for beat in beats:
  assets=beat.get('visual_assets',[])
  if not assets:errors.append('PREVOICE_VISUAL_NOT_ACQUIRED')
  if not beat.get('spoken_excerpt')or not script or beat['spoken_excerpt']not in script.read_text(encoding='utf-8-sig'):errors.append('PREVOICE_EXCERPT_MISMATCH')
  for a in assets:
   role=a.get('visual_role')
   if role not in roles:errors.append('PREVOICE_VISUAL_ROLE_NOT_ALLOWED')
   if policy==LICENSED_POLICY and role=='licensed_donor_footage' and (a.get('path')!=contract.get('donor_authorization',{}).get('source_path') or a.get('sha256')!=contract.get('donor_authorization',{}).get('source_sha256')):errors.append('PREVOICE_DONOR_ASSET_MISMATCH')
   p=local_file(a.get('path',''))
   if not p or p.suffix.lower()not in('.png','.jpg','.jpeg','.webp','.mp4','.mov'):errors.append('PREVOICE_VISUAL_NOT_ACQUIRED');continue
   digest=sha(p.read_bytes())
   if digest!=a.get('sha256'):errors.append('PREVOICE_VISUAL_CHANGED')
   rows.append({'beat':beat.get('id'),'path':a['path'],'sha256':digest,'visual_role':role,'visual_policy':contract.get('visual_policy')})
 binding=sha(json.dumps(sorted(rows,key=lambda x:(str(x['beat']),x['path'])),sort_keys=True,separators=(',',':')).encode())
 review=contract.get('editorial_review',{})
 if review.get('script_sha256')!=current or review.get('visual_binding_sha256')!=binding:errors.append('PREVOICE_REVIEW_STALE')
 rp=local_file(review.get('report_path',''))
 if not rp or sha(rp.read_bytes())!=review.get('report_sha256'):errors.append('PREVOICE_REVIEW_MISSING_OR_CHANGED')
 if review.get('decision')!='READY_FOR_VOICE' or review.get('unresolved_major_issues'):errors.append('PREVOICE_EDITORIAL_UNRESOLVED')
 return sorted(set(errors))

def require_prevoice(base):
 path=Path(base)/'planning/prevoice-readiness.json'
 if not path.is_file():raise SystemExit('No acquired-visual editorial contract. Complete planning/prevoice-readiness.json before a new paid take. No network request made.')
 errors=validate_prevoice(base,json.loads(path.read_text(encoding='utf-8')))
 if errors:raise SystemExit('Pre-voice gate failed: '+', '.join(errors)+'. No network request made.')

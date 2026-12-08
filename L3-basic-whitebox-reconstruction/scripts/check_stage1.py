"""Validate concrete stage-1 artifacts; never grants visual/user approval."""
from pathlib import Path
import argparse,json,math,hashlib,sys

def run(manifest_path):
 p=Path(manifest_path).resolve();m=json.loads(p.read_text(encoding='utf-8-sig'));root=p.parent;errors=[];checks={}
 def percentile95(values):
  v=sorted(values);index=.95*(len(v)-1);lo=math.floor(index);hi=math.ceil(index);return v[lo]*(hi-index)+v[hi]*(index-lo) if hi!=lo else v[lo]
 def need(key):
  target=root/m['files'][key]
  if not target.is_file():raise ValueError('Missing artifact: '+str(target))
  return json.loads(target.read_text(encoding='utf-8-sig'))
 n=m['frame_count'];shots=m['shots'];coverage=[]
 for s in shots:coverage.extend(range(s['start'],s['end']))
 if coverage!=list(range(n)):errors.append('Shot ranges must cover exactly all source frames without gap/overlap.')
 cameras=need('cameras')['frames'];controls=need('controls')['frames']
 for name,rows in [('cameras',cameras),('controls',controls)]:
  if [r['frame0'] for r in rows]!=list(range(n)):errors.append(name+' missing/duplicate/out-of-order frame.')
 for c in cameras:
  f=c['frame0'];shot=next((s['id'] for s in shots if s['start']<=f<s['end']),None)
  if c['shot_id']!=shot:errors.append(f'Camera shot mismatch at {f}')
  vals=c['position']+c['rotation_wxyz']+[c['lens_mm']]
  if not all(math.isfinite(v) for v in vals) or c['lens_mm']<=0:errors.append(f'Invalid camera at {f}')
  if abs(sum(v*v for v in c['rotation_wxyz'])-1)>1e-4:errors.append(f'Non-unit camera quaternion at {f}')
 for row in controls:
  for a in row['actors']:
   if 'source' not in a or 'occluded_or_insufficient' not in a:errors.append('Missing control provenance/visibility')
   for part in ['head','chest']:
    q=a['parts'][part]['rotation_world_wxyz']
    if not all(math.isfinite(v) for v in q) or abs(sum(v*v for v in q)-1)>1e-4:errors.append('Invalid independent part rotation')
 pts=need('media_pts');ts=[float(r['best_effort_timestamp_time']) for r in pts['frames'] if 'best_effort_timestamp_time' in r]
 if len(ts)!=n or any(b<=a for a,b in zip(ts,ts[1:])):errors.append('PTS count/order mismatch')
 checks['max_pts_step_deviation_seconds']=max(abs((b-a)-1/m['fps']) for a,b in zip(ts,ts[1:]))
 if checks['max_pts_step_deviation_seconds']>2e-5:errors.append('Source is not verified CFR at declared fps; preserve explicit time mapping.')
 for shot in shots:
  es=need('errors_'+shot['id']);held=[r['error_px'] for r in es if r['split']=='heldout_time'];by={}
  for r in es:by.setdefault(r['frame0'],[]).append(r['error_px'])
  if set(by)!=set(range(shot['start'],shot['end'])):errors.append(shot['id']+' background evidence does not cover every frame')
  if not held:errors.append(shot['id']+' has no held-out time evidence');continue
  held=sorted(held);q=percentile95(held);mx=max(held)
  checks[shot['id']]={'heldout_p95_px':q,'heldout_max_px':mx,'min_tracks_per_frame':min(map(len,by.values()))}
  if q>m['camera_thresholds']['p95_px'] or mx>m['camera_thresholds']['max_px']:errors.append(shot['id']+' camera heldout error exceeds declared thresholds')
 for item in m.get('evidence',[]):
  f=root/item['path']
  if not f.is_file():errors.append('Missing visible evidence '+str(f))
  elif item.get('sha256') and hashlib.sha256(f.read_bytes()).hexdigest()!=item['sha256']:errors.append('Evidence changed after review '+item['path'])
 for field in ['camera_visual_review','orientation_visual_review','composition_visual_review']:
  if not m.get(field,{}).get('frames'):errors.append('Missing actual visual review scope: '+field)
  if not m.get(field,{}).get('status','').startswith('reviewed_'):errors.append('Visual review is pending: '+field)
 if 'structure_errors' not in m['files']:errors.append('Missing global structure evidence; local features alone cannot pass.')
 else:
  se=need('structure_errors');limits=m.get('structure_thresholds',{})
  for shot in shots:
   group=[r for r in se if r['shot_id']==shot['id']];held=sorted(r['error_px'] for r in group if r['split']=='heldout_time')
   if not held:errors.append(shot['id']+' missing heldout structure');continue
   p95=percentile95(held);mx=max(r['error_px'] for r in group)
   checks[shot['id']+'_structure']={'heldout_p95_px':p95,'all_max_px':mx}
   if p95>limits.get('p95_px',0) or mx>limits.get('max_px',0):errors.append(shot['id']+' major structure exceeds thresholds')
 if 'orientation_holdout' not in m['files']:errors.append('Missing independent head/body view review')
 else:
  oo=need('orientation_holdout')['frames']
  if not oo:errors.append('No heldout orientation checks')
  for r in oo:
   if not r['head_category_compatible'] or not r['chest_category_compatible']:errors.append('Direction contradiction at frame '+str(r['frame0']))
 result={'technical_status':'pass' if not errors else 'needs_revision','checks':checks,'errors':errors,'visual_approval':'not granted by this script','user_approval':'not granted by this script'}
 return result

if __name__=='__main__':
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('manifest');ap.add_argument('--out');a=ap.parse_args()
 try:r=run(a.manifest)
 except Exception as e:r={'technical_status':'needs_revision','errors':[str(e)]}
 if a.out:Path(a.out).write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf8')
 print(json.dumps(r,ensure_ascii=False,indent=2));sys.exit(0 if r['technical_status']=='pass' else 2)

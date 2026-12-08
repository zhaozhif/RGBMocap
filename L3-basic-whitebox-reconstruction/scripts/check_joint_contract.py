"""Validate exported rigid L0/L1 joint invariants; does not grade visual matching."""
import argparse,json,math
from pathlib import Path
def validate(data):
 errors=[];fixed={}
 for r in data.get('checks',[]):
  key=r.get('actor');label=f"{key}@{r.get('frame0')}"
  try:
   xy=r['neck_local_xy'];pivot=r['head_pivot_local'];offset=r['head_mesh_offset_local'];scale=r['torso_scale']
   if not all(math.isfinite(float(v)) for a in [xy,pivot,offset,scale] for v in a):raise ValueError('nonfinite value')
   if len(xy)!=2 or len(pivot)!=3 or len(offset)!=3 or len(scale)!=3:raise ValueError('invalid vector shape')
   if max(abs(float(v)) for v in xy+list(pivot[:2])+list(offset[:2]))>1e-6:errors.append(label+': lateral head/neck displacement')
   if pivot[2]<=0 or offset[2]<=0 or min(scale)<=0:errors.append(label+': invalid dimensions')
   signature=list(pivot)+list(offset)+list(scale)
   if key in fixed and max(abs(x-y) for x,y in zip(signature,fixed[key]))>1e-6:errors.append(label+': changing joint or torso scale')
   fixed.setdefault(key,signature)
  except (KeyError,TypeError,ValueError) as e:errors.append(label+': '+str(e))
 if not data.get('checks'):errors.append('no checks')
 return {'status':'pass' if not errors else 'fail','errors':errors,'scope':'rig invariants only; no visual/pose/light approval'}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('input',type=Path);p.add_argument('--output',type=Path);a=p.parse_args();result=validate(json.loads(a.input.read_text(encoding='utf8')));text=json.dumps(result,ensure_ascii=False,indent=2)
 if a.output:a.output.write_text(text,encoding='utf8')
 print(text);raise SystemExit(bool(result['errors']))

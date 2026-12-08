"""Fit static-scene camera/points from verified observations and explicit initial hypotheses.

Input JSON: image_size [w,h], fx,fy,cx,cy, camera_keys [{frame0,rotvec,translation}],
landmarks_world {id:[x,y,z]}, observations [{frame0,id,uv_px,split:'fit'|'heldout'}].
Observations marked heldout do not enter optimization. Coordinates use CV +Z forward.
Requires numpy/scipy. This tool neither detects landmarks nor proves their static identity.
"""
from pathlib import Path
import argparse,json

def fit(data,max_nfev=150):
 import numpy as np
 from scipy.optimize import least_squares
 from scipy.sparse import lil_matrix,eye
 from scipy.spatial.transform import Rotation,Slerp
 keys=data['camera_keys'];times=[r['frame0'] for r in keys]
 if times!=sorted(set(times)):raise ValueError('Camera key times must be unique and increasing')
 ids=list(data['landmarks_world']);pi={k:i for i,k in enumerate(ids)};ki={f:i for i,f in enumerate(times)}
 c0=np.array([r['rotvec']+r['translation'] for r in keys],float);p0=np.array([data['landmarks_world'][k] for k in ids],float)
 obs=[r for r in data['observations'] if r['split']=='fit'];held=[r for r in data['observations'] if r['split']=='heldout']
 if not obs or not held:raise ValueError('Both fit and heldout evidence are required')
 if any(r['frame0'] not in ki for r in obs):raise ValueError('Fit observation requires a camera key')
 if min(r['frame0'] for r in obs)!=times[0] or max(r['frame0'] for r in obs)!=times[-1]:raise ValueError('Both shot endpoints require fit evidence, not extrapolation')
 for r in obs+held:
  if r['id'] not in pi or not times[0]<=r['frame0']<=times[-1]:raise ValueError('Unknown landmark/time')
 nc=len(keys);nm=(nc-1)*6;base=np.r_[c0[1:].ravel(),p0.ravel()];ci=np.array([ki[r['frame0']] for r in obs]);pj=np.array([pi[r['id']] for r in obs]);uv=np.array([r['uv_px'] for r in obs])
 def unpack(x):return np.vstack([c0[0],x[:nm].reshape(-1,6)]),x[nm:].reshape(-1,3)
 def project(c,p,a,b):
  R=Rotation.from_rotvec(c[:,:3]).as_matrix();q=np.einsum('nij,nj->ni',R[a],p[b])+c[a,3:];z=np.maximum(q[:,2],.05)
  return np.c_[data['cx']+data['fx']*q[:,0]/z,data['cy']+data['fy']*q[:,1]/z]
 def residual(x):
  c,p=unpack(x);smooth=np.diff(c,n=2,axis=0)*[18,18,18,3,3,3]
  return np.r_[(project(c,p,ci,pj)-uv).ravel(),smooth.ravel(),(x-base)*.002]
 sp=lil_matrix((len(obs)*2+(nc-2)*6+len(base),len(base)),dtype=int)
 for j,(a,b) in enumerate(zip(ci,pj)):
  if a:sp[j*2:j*2+2,(a-1)*6:a*6]=1
  sp[j*2:j*2+2,nm+b*3:nm+(b+1)*3]=1
 off=len(obs)*2
 for i in range(nc-2):
  for a in [i,i+1,i+2]:
   if a:sp[off+i*6:off+(i+1)*6,(a-1)*6:a*6]=1
 off+=(nc-2)*6;sp[off:,:]=eye(len(base))
 opt=least_squares(residual,base,jac_sparsity=sp.tocsr(),loss='soft_l1',f_scale=2,max_nfev=max_nfev)
 c,p=unpack(opt.x);frames=np.arange(times[0],times[-1]+1);rotation=Slerp(times,Rotation.from_rotvec(c[:,:3]))(frames);t=np.column_stack([np.interp(frames,times,c[:,j]) for j in [3,4,5]]);allc=np.c_[rotation.as_rotvec(),t];errs=[]
 for r in obs+held:
  i=r['frame0']-times[0];xy=project(allc,p,np.array([i]),np.array([pi[r['id']]]))[0];errs.append(dict(r,projected_px=xy.tolist(),error_px=float(np.linalg.norm(xy-r['uv_px']))))
 return {'solver_success':bool(opt.success),'solver_message':opt.message,'frames':[{'frame0':int(f),'rotvec':allc[i,:3].tolist(),'translation':t[i].tolist()} for i,f in enumerate(frames)],'landmarks_world':{k:p[i].tolist() for i,k in enumerate(ids)},'errors':errs,'limitations':['Intrinsics and gauge/metric scale are hypotheses.','Low residual does not prove landmark identity or actual camera metadata.','Optimizer success and external visual validation are separate.']}

if __name__=='__main__':
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--input',required=True);ap.add_argument('--out',required=True);ap.add_argument('--max-nfev',type=int,default=150);a=ap.parse_args()
 dest=Path(a.out)
 if dest.exists():raise FileExistsError('Preserve earlier candidates: choose a new output path')
 result=fit(json.loads(Path(a.input).read_text(encoding='utf-8-sig')),a.max_nfev);dest.write_text(json.dumps(result,ensure_ascii=False),encoding='utf8')
 print(json.dumps({'solver_success':result['solver_success'],'observations':len(result['errors'])}))

"""Jointly refine a camera/point candidate with one fixed 3D elliptical structure.

Input extends fit_background JSON with ellipse_seed [cx,cy,cz,rx,ry,rz,a,b]
and boundary_observations [{frame0,uv_px,split:fit|heldout}]. Camera keys must
contain every fit time. All units are explicit hypotheses. Occluded arcs MUST
NOT be supplied as observations. Requires numpy/scipy. An ellipse is only an
appropriate hypothesis for an actual ring/opening; do not force other shapes.
"""
from pathlib import Path
import argparse,json

def fit(d,max_nfev=600):
 import numpy as np
 from scipy.optimize import least_squares
 from scipy.sparse import lil_matrix,eye
 from scipy.spatial.transform import Rotation,Slerp
 keys=d['camera_keys'];times=[r['frame0'] for r in keys]
 if times!=sorted(set(times)):raise ValueError('Unique increasing camera keys required')
 ki={f:i for i,f in enumerate(times)};ids=list(d['landmarks_world']);pi={k:i for i,k in enumerate(ids)}
 obs=[r for r in d['observations'] if r['split']=='fit'];arc=[r for r in d['boundary_observations'] if r['split']=='fit']
 if not obs or not arc or not any(r['split']=='heldout' for r in d['boundary_observations']):raise ValueError('Fit points, fit structure and heldout structure are required')
 if not any(r['split']=='heldout' for r in d['observations']):raise ValueError('Heldout background evidence is required')
 if any(r['frame0'] not in ki for r in obs+arc):raise ValueError('Every fitted observation requires a camera key')
 if {times[0],times[-1]}-set(r['frame0'] for r in obs):raise ValueError('Fit evidence at both endpoints required')
 c0=np.array([r['rotvec']+r['translation'] for r in keys],float);p0=np.array([d['landmarks_world'][k] for k in ids]);seed=np.array(d['ellipse_seed'],float)
 nc=len(keys);nm=(nc-1)*6;roff=nm+len(ids)*3;theta=np.linspace(0,2*np.pi,720,endpoint=False)
 def ring(r,a):return np.c_[np.cos(a)*r[6],np.sin(a)*r[7],np.zeros(len(a))]@Rotation.from_rotvec(r[3:6]).as_matrix().T+r[:3]
 def proj(c,p,ci,pj):
  R=Rotation.from_rotvec(c[:,:3]).as_matrix();q=np.einsum('nij,nj->ni',R[ci],p[pj])+c[ci,3:]
  return np.c_[d['cx']+d['fx']*q[:,0]/q[:,2],d['cy']+d['fy']*q[:,1]/q[:,2]]
 angles=[]
 for r in arc:
  xy=proj(c0,ring(seed,theta),np.full(len(theta),ki[r['frame0']]),np.arange(len(theta)));angles.append(theta[np.argmin(np.linalg.norm(xy-r['uv_px'],axis=1))])
 base=np.r_[c0[1:].ravel(),p0.ravel(),seed,angles];ci=np.array([ki[r['frame0']] for r in obs]);pj=np.array([pi[r['id']] for r in obs]);uv=np.array([r['uv_px'] for r in obs]);ai=np.array([ki[r['frame0']] for r in arc]);au=np.array([r['uv_px'] for r in arc])
 def unpack(x):return np.vstack([c0[0],x[:nm].reshape(-1,6)]),x[nm:roff].reshape(-1,3),x[roff:roff+8],x[roff+8:]
 def residual(x):
  c,p,r,a=unpack(x);vel=np.diff(c,axis=0)/np.diff(times)[:,None];smooth=np.diff(vel,axis=0)*np.array(d.get('smoothness_weights',[1800,1800,1800,300,300,300]))
  return np.r_[(proj(c,p,ci,pj)-uv).ravel(),(proj(c,ring(r,a),ai,np.arange(len(arc)))-au).ravel()*2,smooth.ravel(),(x-base)*.002]
 sp=lil_matrix((len(obs)*2+len(arc)*2+(nc-2)*6+len(base),len(base)),dtype=int)
 for j,(a,b) in enumerate(zip(ci,pj)):
  if a:sp[j*2:j*2+2,(a-1)*6:a*6]=1
  sp[j*2:j*2+2,nm+b*3:nm+(b+1)*3]=1
 off=len(obs)*2
 for j,a in enumerate(ai):
  if a:sp[off+j*2:off+j*2+2,(a-1)*6:a*6]=1
  sp[off+j*2:off+j*2+2,roff:roff+8]=1;sp[off+j*2:off+j*2+2,roff+8+j]=1
 off+=len(arc)*2
 for i in range(nc-2):
  for a in [i,i+1,i+2]:
   if a:sp[off+i*6:off+(i+1)*6,(a-1)*6:a*6]=1
 off+=(nc-2)*6;sp[off:,:]=eye(len(base))
 opt=least_squares(residual,base,jac_sparsity=sp.tocsr(),loss='soft_l1',f_scale=2,max_nfev=max_nfev)
 c,p,r,a=unpack(opt.x);fs=np.arange(times[0],times[-1]+1);rot=Slerp(times,Rotation.from_rotvec(c[:,:3]))(fs);t=np.column_stack([np.interp(fs,times,c[:,j]) for j in [3,4,5]]);allc=np.c_[rot.as_rotvec(),t];errors=[];boundary_errors=[]
 for v in d['observations']:
  xy=proj(allc,p,np.array([v['frame0']-times[0]]),np.array([pi[v['id']]]))[0];errors.append(dict(v,projected_px=xy.tolist(),error_px=float(np.linalg.norm(xy-v['uv_px']))))
 for v in d['boundary_observations']:
  xy=proj(allc,ring(r,theta),np.full(len(theta),v['frame0']-times[0]),np.arange(len(theta)));boundary_errors.append(dict(v,error_px=float(np.min(np.linalg.norm(xy-v['uv_px'],axis=1)))))
 return {'solver_success':bool(opt.success),'solver_message':opt.message,'frames':[{'frame0':int(f),'rotvec':allc[i,:3].tolist(),'translation':t[i].tolist()}for i,f in enumerate(fs)],'landmarks_world':{k:p[i].tolist()for i,k in enumerate(ids)},'ellipse_parameters':r.tolist(),'world_polyline':ring(r,theta[::4]).tolist(),'errors':errors,'boundary_errors':boundary_errors,'limitations':['Local feature fit does not prove global shape; score both separately.','Manual boundaries have annotation uncertainty.','Hidden arcs are hypothesis, not source evidence.','Unknown physical scale and focal length remain assumptions.']}

if __name__=='__main__':
 ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--input',required=True);ap.add_argument('--out',required=True);ap.add_argument('--max-nfev',type=int,default=600);a=ap.parse_args();dest=Path(a.out)
 if dest.exists():raise FileExistsError('Preserve prior candidates; use a new output name')
 result=fit(json.loads(Path(a.input).read_text(encoding='utf-8-sig')),a.max_nfev);dest.write_text(json.dumps(result,ensure_ascii=False),encoding='utf8');print(json.dumps({'solver_success':result['solver_success'],'points':len(result['errors']),'boundary_points':len(result['boundary_errors'])}))

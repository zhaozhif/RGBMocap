from pathlib import Path
import json,cv2,numpy as np
import argparse
ap=argparse.ArgumentParser(description='Track manually anchored head/chest image regions; not 3D orientation.');ap.add_argument('--observations',required=True);ap.add_argument('--frames',required=True);ap.add_argument('--out',required=True);ap.add_argument('--frame-count',type=int,required=True);args=ap.parse_args();F=Path(args.frames);obs=json.loads(Path(args.observations).read_text(encoding='utf-8-sig'))['observations']
if Path(args.out).exists():raise FileExistsError('Use a new output path to preserve previous tracks')
cl=cv2.createCLAHE(2,(8,8));ims=[cl.apply(cv2.imdecode(np.fromfile(F/f'{f:06}.jpg',dtype=np.uint8),0)) for f in range(args.frame_count)]
def walk(start,end,shape,kind):
 step=1 if end>start else -1;out={start:(np.array(shape,float),True)};current=np.array(shape,float)
 for f in range(start,end,step):
  mask=np.zeros_like(ims[f],dtype=np.uint8)
  if kind=='head':
   x,y,rx,ry=current;cv2.ellipse(mask,(round(x),round(y)),(max(1,round(rx*.8)),max(1,round(ry*.8))),0,0,360,255,-1)
  else:cv2.fillConvexPoly(mask,np.int32(current),255)
  pts=cv2.goodFeaturesToTrack(ims[f],maxCorners=100,qualityLevel=.02,minDistance=5,mask=mask);ok=False
  if pts is not None and len(pts)>=6:
   nxt,status,_=cv2.calcOpticalFlowPyrLK(ims[f],ims[f+step],pts,None,winSize=(31,31),maxLevel=3);back,st2,_=cv2.calcOpticalFlowPyrLK(ims[f+step],ims[f],nxt,None,winSize=(31,31),maxLevel=3);valid=(status.ravel()>0)&(st2.ravel()>0)&(np.linalg.norm(back-pts,axis=2).ravel()<1.5)
   if valid.sum()>=6:
    M,inl=cv2.estimateAffinePartial2D(pts[valid],nxt[valid],method=cv2.RANSAC,ransacReprojThreshold=2.5)
    if M is not None:
     scale=np.linalg.norm(M[:,0]);ok=.92<scale<1.08 and inl.sum()>=6
     if ok:
      if kind=='head':current=np.r_[M[:,:2]@current[:2]+M[:,2],current[2:]*scale]
      else:current=current@M[:,:2].T+M[:,2]
  out[f+step]=(current.copy(),ok)
 return out
result=[]
for aid,sid in sorted(set((r['actor_id'],r['shot_id']) for r in obs)):
 seq=sorted([r for r in obs if r['actor_id']==aid and r['shot_id']==sid],key=lambda r:r['frame0'])
 for key,kind in [('head_ellipse_px','head'),('torso_quad_px','chest')]:
  for a,b in zip(seq,seq[1:]):
   if a[key] is None or b[key] is None:continue
   lo,hi=a['frame0'],b['frame0'];fw=walk(lo,hi,a[key],kind);bw=walk(hi,lo,b[key],kind)
   for f in range(lo,hi+1):
    t=(f-lo)/(hi-lo);shape=(1-t)*fw[f][0]+t*bw[f][0];good=fw[f][1] and bw[f][1]
    if not good:shape=(1-t)*np.array(a[key])+t*np.array(b[key])
    result.append({'frame0':f,'actor_id':aid,'shot_id':sid,'part':kind,'shape':shape.tolist(),'basis':'manual_anchor' if f in [lo,hi] else ('bidirectional_LK_affine_blend' if good else 'linear_fallback'),'anchor_frames':[lo,hi],'limits':'Affine image tracking locates a coarse region; does not measure 3D orientation or guarantee shape segmentation.'})
Path(args.out).write_text(json.dumps({'records':result,'method':'source grayscale CLAHE, sparse LK forward/backward 1.5px consistency, RANSAC affine 2.5px, endpoint-anchored blend; unknown spans not tracked'},ensure_ascii=False),encoding='utf8')
print('actor shape records',len(result),'fallback',sum(r['basis']=='linear_fallback' for r in result))

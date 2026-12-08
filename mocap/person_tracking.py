"""Disk-streamed multi-person discovery with BoT-SORT and small OSNet ReID.

All CUDA, detector and appearance work runs in a separate processing worker.
Only observations are saved: long absences become separate reconstruction takes.
"""
from __future__ import annotations
import gc
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sqlite3
from types import SimpleNamespace
import uuid

from .paths import ROOT, UPSTREAM
from .people_store import (VERSION, load_people, media_receipt, person_color, safe_child,
                           save_people, visible_runs)
from .storage import atomic_json, sha256


class AppearanceEncoder:
    def __init__(self, checkpoint):
        import torch
        spec = importlib.util.spec_from_file_location('rgb_person_osnet', UPSTREAM/'OSNet/osnet.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.torch = torch
        self.model = module.osnet_x0_25(num_classes=4101, pretrained=False).eval().cuda()
        self.model.load_state_dict(torch.load(checkpoint, map_location='cpu', weights_only=True), strict=True)
        self.mean = torch.tensor([.485, .456, .406], device='cuda')[None, :, None, None]
        self.std = torch.tensor([.229, .224, .225], device='cuda')[None, :, None, None]

    def inference(self, frame, boxes):
        import cv2
        import numpy as np
        torch = self.torch
        result = []
        def run(first, count):
            crops = []
            for box in boxes[first:first+count]:
                x1,y1,x2,y2 = np.asarray(box[:4]).astype(int)
                x1,y1 = max(0,x1),max(0,y1)
                x2,y2 = min(frame.shape[1],max(x1+1,x2)),min(frame.shape[0],max(y1+1,y2))
                crop = frame[y1:y2,x1:x2]
                if not crop.size:
                    crop = np.zeros((256,128,3),np.uint8)
                crops.append(cv2.resize(crop,(128,256))[:,:,::-1].copy())
            tensor = torch.from_numpy(np.stack(crops)).permute(0,3,1,2).cuda().float().div_(255)
            with torch.inference_mode():
                embedding = torch.nn.functional.normalize(self.model((tensor-self.mean)/self.std), dim=1)
            return embedding.cpu().numpy()
        # A small model; bounded batches and retry outside the OOM exception scope.
        from .memory_mode import effective_mode
        batch = 4 if effective_mode() == 'low_memory' else 16
        first = 0
        while first < len(boxes):
            failed = False
            try:
                values = run(first,min(batch,len(boxes)-first))
            except torch.cuda.OutOfMemoryError:
                if batch == 1:
                    raise RuntimeError('Not enough GPU memory for person identification.') from None
                failed = True
            if failed:
                batch = max(1,batch//2)
                gc.collect();torch.cuda.empty_cache()
                continue
            result.append(values)
            first += len(values)
        return np.concatenate(result) if result else np.empty((0,512),np.float32)


class IdentityRegistry:
    """Reconnect disjoint short tracker IDs conservatively, with bounded galleries."""
    def __init__(self, fps, max_people=256):
        self.fps = fps
        self.max_people = max_people
        self.aliases = {}
        self.people = {}
        self.decisions = []
        self.merge_log = []

    def identify(self, track_id, frame, box, feature, occupied=(), color=None):
        import numpy as np
        if track_id in self.aliases:
            return self.aliases[track_id]
        scores = []
        feature = np.asarray(feature, dtype=np.float32)
        for ident, person in self.people.items():
            gap = frame - person['last']
            if ident in occupied or gap <= 0 or gap > self.fps * 60:
                continue
            similarity = max(float(feature @ ref) for ref in person['gallery'])
            # A briefly occluded person may be detected as only a head/torso.
            # Compare color only against *currently occupied* people (not stale
            # fragments of the same person) and default competing to 0.0 when
            # no other active identity exists.
            local_recovery = False
            own = competing = distance = height = None
            if color is not None and box is not None and person.get('box') is not None and gap <= self.fps * .75:
                old = np.asarray(person['box']); box_arr = np.asarray(box)
                distance = float(np.linalg.norm((old[:2] + old[2:] - box_arr[:2] - box_arr[2:]) * .5))
                height = float(max(1, old[3] - old[1], box_arr[3] - box_arr[1]))
                anchor = person.get('color_anchor')
                own = float(color @ anchor) if anchor is not None else 0.0
                competing = max(
                    (float(color @ other['color_anchor'])
                     for other_id, other in self.people.items()
                     if other_id != ident and other_id in occupied and other.get('color_anchor') is not None),
                    default=0.0,
                )
                local_recovery = distance <= height * .75 and own >= .45 and own - competing >= .10 and similarity >= .38
            self.decisions.append(dict(frame=frame, tracker=track_id, candidate=ident, similarity=similarity,
                gap=gap, color=own, competing_color=competing, distance=distance, height=height, recovered=local_recovery))
            self.decisions = self.decisions[-256:]
            if similarity >= .84 or local_recovery:
                scores.append((similarity, ident))
        scores.sort(reverse=True)
        if scores and (len(scores) == 1 or scores[0][0] - scores[1][0] >= .08):
            ident = scores[0][1]
        else:
            if len(self.people) >= self.max_people:
                raise RuntimeError('Too many person tracks. Trim the video into shorter scenes and retry.')
            ident = len(self.people) + 1
            self.people[ident] = dict(
                last=frame, gallery=[feature.copy()], count=0,
                all_feats=[feature.copy()],
                colors=[color.copy()] if color is not None else [], box=box,
                color_anchor=color.copy() if color is not None else None, anchor_confirmed=False,
            )
        self.aliases[track_id] = ident
        return ident

    def observe(self, ident, frame, feature, clear=True, color=None, box=None):
        import numpy as np
        person = self.people[ident]
        person['last'] = frame
        person['count'] += 1
        feat = np.asarray(feature, dtype=np.float32)
        if box is not None:
            person['box'] = np.asarray(box).copy()
        if clear and color is not None and not person['anchor_confirmed']:
            person['color_anchor'] = color.copy(); person['anchor_confirmed'] = True
        if clear and (len(person['all_feats']) < 64 and (person['count'] <= 4 or person['count'] % 3 == 0)):
            person['all_feats'].append(feat.copy())
        if clear and frame - person.get('gallery_frame', -10000) >= max(1, round(self.fps / 3)):
            person['gallery'].append(feat.copy())
            if len(person['gallery']) > 16:
                person['gallery'] = person['gallery'][:2] + person['gallery'][-14:]
            person['gallery_frame'] = frame
            if color is not None:
                person['colors'].append(color.copy()); person['colors'] = person['colors'][-16:]


def _l2_mean(vectors):
    import numpy as np
    if not vectors:
        return None
    arr = np.asarray(vectors, dtype=np.float32)
    mean = arr.mean(axis=0)
    norm = float(np.linalg.norm(mean))
    return mean / norm if norm > 1e-8 else mean


def merge_fragmented_people(db, people, registry, project, fps, total_frames, max_people_hint=None, frame_width=None):
    """Offline global tracklet merger using multi-frame ReID means & temporal non-overlap."""
    import numpy as np

    def load_stats():
        stats = {}
        for ident, entry in list(people.items()):
            rows = list(db.execute(
                'SELECT frame,x1,y1,x2,y2,score FROM observations WHERE person=? ORDER BY frame', (ident,)))
            if len(rows) < 3:
                continue
            arr = np.asarray(rows, dtype=np.float32)
            frames = set(arr[:, 0].astype(int).tolist())
            ws = np.maximum(1.0, arr[:, 3] - arr[:, 1])
            hs = np.maximum(1.0, arr[:, 4] - arr[:, 2])
            cxs = (arr[:, 1] + arr[:, 3]) * 0.5
            reg = registry.people.get(ident, {})
            feats = reg.get('all_feats') or reg.get('gallery') or []
            gal = reg.get('gallery') or feats
            cols = reg.get('colors') or ([reg['color_anchor']] if reg.get('color_anchor') is not None else [])
            mean_f = _l2_mean(feats)
            gal_arr = np.asarray(gal, dtype=np.float32) if gal else None
            if gal_arr is not None and gal_arr.ndim == 2:
                norms = np.linalg.norm(gal_arr, axis=1, keepdims=True)
                gal_arr = gal_arr / np.maximum(norms, 1e-8)
            mean_c = _l2_mean(cols)
            stats[ident] = dict(
                frames=frames,
                count=len(rows),
                first=int(arr[0, 0]),
                last=int(arr[-1, 0]),
                first_box=arr[0, 1:5],
                last_box=arr[-1, 1:5],
                median_w=float(np.median(ws)),
                median_h=float(np.median(hs)),
                median_cx=float(np.median(cxs)),
                median_area=float(np.median(ws * hs)),
                mean_feat=mean_f,
                gallery=gal_arr,
                mean_color=mean_c,
            )
        return stats

    def pair_affinity(sa, sb, max_overlap_ratio=0.05, max_overlap_frames=3):
        overlap = len(sa['frames'] & sb['frames'])
        limit = min(max_overlap_frames, int(max_overlap_ratio * min(sa['count'], sb['count'])))
        if overlap > limit:
            return None
        emb_sim = float(sa['mean_feat'] @ sb['mean_feat']) if sa['mean_feat'] is not None and sb['mean_feat'] is not None else 0.0
        gal_sim = float((sa['gallery'] @ sb['gallery'].T).max()) if sa['gallery'] is not None and sb['gallery'] is not None else emb_sim
        col_sim = float(sa['mean_color'] @ sb['mean_color']) if sa['mean_color'] is not None and sb['mean_color'] is not None else 0.0
        score = 0.50 * emb_sim + 0.40 * gal_sim + 0.10 * col_sim
        earlier, later = (sa, sb) if sa['first'] <= sb['first'] else (sb, sa)
        gap = later['first'] - earlier['last']
        norm_dist = 999.0
        if -max_overlap_frames <= gap <= max(15, round(fps * 1.5)):
            c1 = (earlier['last_box'][:2] + earlier['last_box'][2:]) * 0.5
            c2 = (later['first_box'][:2] + later['first_box'][2:]) * 0.5
            h = max(1.0, float(earlier['last_box'][3] - earlier['last_box'][1]),
                    float(later['first_box'][3] - later['first_box'][1]))
            norm_dist = float(np.linalg.norm(c1 - c2)) / h
            if norm_dist <= 0.80:
                score += 0.07 * (1.0 - norm_dist / 0.80)
        return dict(score=score, emb_sim=emb_sim, gal_sim=gal_sim, col_sim=col_sim,
                    overlap=overlap, gap=gap, norm_dist=norm_dist)

    def do_merge(dst, src, reason, metrics):
        # Keep higher-confidence observation on any overlapping handoff frames.
        overlap_rows = list(db.execute(
            'SELECT a.frame, a.score, b.score FROM observations a '
            'JOIN observations b ON a.frame=b.frame WHERE a.person=? AND b.person=?',
            (dst, src),
        ))
        for frame_idx, dst_score, src_score in overlap_rows:
            if src_score > dst_score:
                db.execute('DELETE FROM observations WHERE person=? AND frame=?', (dst, frame_idx))
            else:
                db.execute('DELETE FROM observations WHERE person=? AND frame=?', (src, frame_idx))
        db.execute('UPDATE observations SET person=? WHERE person=?', (dst, src))
        src_entry = people.pop(src)
        dst_entry = people[dst]
        dst_entry['first'] = min(dst_entry['first'], src_entry['first'])
        dst_entry['last'] = max(dst_entry['last'], src_entry['last'])
        dst_entry['observations'] = int(db.execute(
            'SELECT COUNT(*) FROM observations WHERE person=?', (dst,)).fetchone()[0])
        if src_entry.get('_thumbnail_quality', 0) > dst_entry.get('_thumbnail_quality', 0):
            dst_entry['_thumbnail_quality'] = src_entry['_thumbnail_quality']
            src_thumb = safe_child(project, src_entry['preview']) / 'thumbnail.png'
            dst_dir = safe_child(project, dst_entry['preview']); dst_dir.mkdir(parents=True, exist_ok=True)
            if src_thumb.is_file():
                shutil.copy2(src_thumb, dst_dir / 'thumbnail.png')
        src_dir = safe_child(project, src_entry['preview'])
        if src_dir.is_dir():
            shutil.rmtree(src_dir, ignore_errors=True)
        reg_dst = registry.people.get(dst)
        reg_src = registry.people.pop(src, None)
        if reg_dst is not None and reg_src is not None:
            reg_dst['all_feats'] = (reg_dst.get('all_feats', []) + reg_src.get('all_feats', []))[:128]
            reg_dst['gallery'] = (reg_dst.get('gallery', []) + reg_src.get('gallery', []))[:24]
            reg_dst['colors'] = (reg_dst.get('colors', []) + reg_src.get('colors', []))[:24]
        registry.merge_log.append(dict(dst=dst, src=src, reason=reason, **{
            k: round(float(v), 4) if isinstance(v, (int, float)) else v for k, v in metrics.items()
        }))

    # Phase 0: Drop duplicate concurrent boxes wrapping the exact same person (high spatial IoU on shared frames).
    def _box_iou(b1, b2):
        ix1 = max(float(b1[0]), float(b2[0])); iy1 = max(float(b1[1]), float(b2[1]))
        ix2 = min(float(b1[2]), float(b2[2])); iy2 = min(float(b1[3]), float(b2[3]))
        inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
        if inter <= 0.0:
            return 0.0
        a1 = max(1.0, float(b1[2] - b1[0]) * float(b1[3] - b1[1]))
        a2 = max(1.0, float(b2[2] - b2[0]) * float(b2[3] - b2[1]))
        return inter / max(1.0, a1 + a2 - inter)

    stats = load_stats()
    box_by_id = {}
    for ident in stats:
        box_by_id[ident] = {
            int(r[0]): (float(r[1]), float(r[2]), float(r[3]), float(r[4]))
            for r in db.execute('SELECT frame,x1,y1,x2,y2 FROM observations WHERE person=?', (ident,))
        }
    dup_dropped = set()
    ordered_ids = sorted(stats.keys(), key=lambda k: (stats[k]['count'], stats[k]['median_area']), reverse=True)
    for i, a in enumerate(ordered_ids):
        if a in dup_dropped:
            continue
        for b in ordered_ids[i + 1:]:
            if b in dup_dropped:
                continue
            shared = stats[a]['frames'] & stats[b]['frames']
            if len(shared) < max(3, int(0.40 * min(stats[a]['count'], stats[b]['count']))):
                continue
            ious = [_box_iou(box_by_id[a][f], box_by_id[b][f]) for f in shared]
            med_iou = float(np.median(ious))
            # Also check high containment of smaller box inside larger box on shared frames
            conts = []
            for f in shared:
                b1, b2 = box_by_id[a][f], box_by_id[b][f]
                ix1 = max(b1[0], b2[0]); iy1 = max(b1[1], b2[1])
                ix2 = min(b1[2], b2[2]); iy2 = min(b1[3], b2[3])
                inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
                a1 = max(1.0, (b1[2] - b1[0]) * (b1[3] - b1[1]))
                a2 = max(1.0, (b2[2] - b2[0]) * (b2[3] - b2[1]))
                conts.append(inter / min(a1, a2))
            med_cont = float(np.median(conts))
            if med_iou >= 0.68:
                db.execute('DELETE FROM observations WHERE person=?', (b,))
                pruned = people.pop(b, None)
                registry.people.pop(b, None)
                if pruned is not None:
                    pdir = safe_child(project, pruned['preview'])
                    if pdir.is_dir():
                        shutil.rmtree(pdir, ignore_errors=True)
                dup_dropped.add(b)
                registry.merge_log.append(dict(dst=a, src=b, reason='pruned_duplicate_overlapping_box',
                    median_iou=round(med_iou, 3), median_containment=round(med_cont, 3), shared=len(shared)))

    # Phase 1: Automatic high-confidence tracklet merging across occlusions & shot cuts.
    while True:
        stats = load_stats()
        ids = sorted(stats)
        best = None
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                m = pair_affinity(stats[a], stats[b])
                if m is None:
                    continue
                ok = (
                    (m['score'] >= 0.70 and m['emb_sim'] >= 0.58)
                    or (m['gal_sim'] >= 0.76 and m['emb_sim'] >= 0.60)
                    or (m['overlap'] == 0 and 0 <= m['gap'] <= max(12, round(fps * 0.6))
                        and m['norm_dist'] <= 0.55 and m['score'] >= 0.58)
                )
                if ok and (best is None or m['score'] > best[0]):
                    best = (m['score'], a, b, m)
        if best is None:
            break
        _, a, b, m = best
        dst, src = (a, b) if (stats[a]['count'], -a) >= (stats[b]['count'], -b) else (b, a)
        do_merge(dst, src, 'auto_reid_merge', m)

    # Phase 2: Optional max_people consolidation (used when shot actor count is known).
    if max_people_hint is not None and max_people_hint >= 1:
        # Step 2.0: Prune obvious distant/edge bystanders when huge foreground actors dominate.
        stats = load_stats()
        if len(stats) > 1:
            max_area = max(s['median_area'] for s in stats.values())
            fw = float(frame_width or 1080)
            for src in list(stats.keys()):
                if len(stats) <= 1:
                    break
                s = stats[src]
                # Tiny skinny background person (e.g. distant spectator/soldier at edge)
                at_edge = s['median_cx'] < 0.14 * fw or s['median_cx'] > 0.86 * fw
                if s['median_area'] < 0.18 * max_area and (s['median_w'] < 0.16 * fw or (at_edge and s['median_w'] < 0.20 * fw)):
                    db.execute('DELETE FROM observations WHERE person=?', (src,))
                    pruned = people.pop(src, None)
                    registry.people.pop(src, None)
                    if pruned is not None:
                        pdir = safe_child(project, pruned['preview'])
                        if pdir.is_dir():
                            shutil.rmtree(pdir, ignore_errors=True)
                    registry.merge_log.append(dict(dst=None, src=src, reason='pruned_background_bystander',
                        median_w=round(s['median_w'], 1), median_area=round(s['median_area'], 1), count=s['count']))
                    stats.pop(src, None)

        # Step 2a: Relaxed merge of temporally compatible foreground fragments.
        while True:
            stats = load_stats()
            if len(stats) <= max_people_hint:
                break
            max_h = max(s['median_h'] for s in stats.values())
            ids = sorted(stats)
            best = None
            for i, a in enumerate(ids):
                for b in ids[i + 1:]:
                    m = pair_affinity(stats[a], stats[b], max_overlap_ratio=0.08, max_overlap_frames=4)
                    if m is None:
                        continue
                    min_h_ratio = min(stats[a]['median_h'], stats[b]['median_h']) / max(1.0, max_h)
                    thresh = 0.25 if (max_people_hint == 1 and min_h_ratio >= 0.45) else 0.42
                    if m['score'] >= thresh and (best is None or m['score'] > best[0]):
                        best = (m['score'], a, b, m)
            if best is None:
                break
            _, a, b, m = best
            dst, src = (a, b) if (stats[a]['count'], -a) >= (stats[b]['count'], -b) else (b, a)
            do_merge(dst, src, 'max_people_relaxed_merge', m)

        # Step 2b: Keep top K most salient foreground anchors; absorb compatible
        # foreground fragments and prune tiny background bystanders.
        stats = load_stats()
        if len(stats) > max_people_hint:
            ranked = sorted(
                stats.keys(),
                key=lambda k: (stats[k]['count'] * (stats[k]['median_area'] ** 0.75), stats[k]['count']),
                reverse=True,
            )
            anchors = ranked[:max_people_hint]
            min_anchor_h = min(stats[k]['median_h'] for k in anchors)
            for src in ranked[max_people_hint:]:
                if src not in people:
                    continue
                # Refresh stats after prior merges.
                stats = load_stats()
                if src not in stats:
                    continue
                is_fg = stats[src]['median_h'] >= 0.45 * min_anchor_h
                best_anchor = None
                if is_fg:
                    for anc in anchors:
                        if anc not in stats:
                            continue
                        m = pair_affinity(stats[anc], stats[src], max_overlap_ratio=0.10, max_overlap_frames=4)
                        if m is not None and (best_anchor is None or m['score'] > best_anchor[0]):
                            best_anchor = (m['score'], anc, m)
                if best_anchor is not None and best_anchor[0] >= 0.30:
                    do_merge(best_anchor[1], src, 'max_people_anchor_absorb', best_anchor[2])
                else:
                    # Prune distant bystander / unmergeable ghost beyond max_people_hint.
                    db.execute('DELETE FROM observations WHERE person=?', (src,))
                    pruned = people.pop(src, None)
                    registry.people.pop(src, None)
                    if pruned is not None:
                        pdir = safe_child(project, pruned['preview'])
                        if pdir.is_dir():
                            shutil.rmtree(pdir, ignore_errors=True)
                    registry.merge_log.append(dict(dst=None, src=src, reason='pruned_beyond_max_people',
                        median_h=round(stats[src]['median_h'], 1), count=stats[src]['count']))
    db.commit()


def color_signature(frame,box):
    """Bounded upper-body color cue; supplementary to learned appearance."""
    import cv2
    import numpy as np
    x1,y1,x2,y2=box[:4];width=x2-x1;height=y2-y1
    x1,y1,x2,y2=map(int,(x1+width*.2,y1+height*.05,x2-width*.2,y1+height*.5))
    crop=frame[max(0,y1):min(frame.shape[0],y2),max(0,x1):min(frame.shape[1],x2)]
    if not crop.size:return np.zeros(144,np.float32)
    hsv=cv2.cvtColor(cv2.resize(crop,(64,96)),cv2.COLOR_BGR2HSV)
    hist=cv2.calcHist([hsv],[0,1],None,[18,8],[0,180,0,256]).reshape(-1)
    return np.sqrt(hist/max(1,float(hist.sum())))


def _link(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if target.samefile(source):
            return
        if target.stat().st_size==source.stat().st_size and sha256(target)==sha256(source):
            return  # A prior cross-volume or permission fallback made an ordinary copy.
        raise RuntimeError('Existing person media does not match the source.')
    try:
        os.link(source,target)
    except OSError:
        shutil.copy2(source,target)


def discover(project, emit, *, detector=None, encoder=None):
    import cv2
    import numpy as np
    import torch
    from ultralytics import YOLO
    import ultralytics
    import ultralytics.nn.tasks as tasks
    from ultralytics.trackers.bot_sort import BOTSORT
    from .models import BY_KEY
    project = Path(project)
    manifest = json.loads((project/'project.json').read_text(encoding='utf-8'))
    raw_max = os.environ.get('RGB_MOCAP_MAX_PEOPLE', '').strip()
    max_people_hint = int(raw_max) if raw_max.isdigit() and int(raw_max) >= 1 else None
    from .cache_compat import discovery_identity
    digest = hashlib.sha256(json.dumps([media_receipt(project),str(torch.__version__),
        torch.version.cuda,cv2.__version__,ultralytics.__version__,torch.cuda.get_device_name(),
        discovery_identity(Path(__file__)),sha256(UPSTREAM/'OSNet/osnet.py'),
        max_people_hint,
        *[sha256(BY_KEY[key].path) for key in ('yolo','person_reid')]]).encode()).hexdigest()
    try:old = load_people(project) if (project/'people.json').exists() else None
    except (OSError,ValueError,KeyError):old = None
    if old and old.get('fingerprint') == digest:
        if all((safe_child(project,p['preview'])/'tracking.npz').is_file() for p in old['people']):
            emit('people_found',project=str(project),count=len(old['people']),cached=True)
            return project/'people.json'
    owns_models = detector is None or encoder is None
    if detector is None:
        def load(weight):
            selected = Path(weight).resolve()
            if selected != BY_KEY['yolo'].path.resolve():
                raise ValueError('Unexpected person detector checkpoint')
            return torch.load(selected,map_location='cpu',weights_only=False),str(selected)
        tasks.torch_safe_load = load
        detector = YOLO(str(BY_KEY['yolo'].path))
    if encoder is None:
        encoder = AppearanceEncoder(BY_KEY['person_reid'].path)
    args = SimpleNamespace(track_high_thresh=.35,track_low_thresh=.1,new_track_thresh=.42,
        track_buffer=60,match_thresh=.8,gmc_method='sparseOptFlow',with_reid=True,
        proximity_thresh=.5,appearance_thresh=.25,fuse_score=True)
    tracker = BOTSORT(args,frame_rate=manifest['fps'])
    tracker.encoder = encoder
    registry = IdentityRegistry(manifest['fps'])
    generation = 'people/'+uuid.uuid4().hex
    folder = safe_child(project,generation)
    folder.mkdir(parents=True)
    capture = cv2.VideoCapture(str(project/'input.mp4'))
    db = sqlite3.connect(folder/'observations.sqlite')
    db.execute('CREATE TABLE observations(person INTEGER, frame INTEGER, x1 REAL,y1 REAL,x2 REAL,y2 REAL, score REAL, PRIMARY KEY(person,frame))')
    people = {}
    try:
        if not capture.isOpened():
            raise RuntimeError('Cannot open the video for person detection.')
        for index in range(manifest['frames']):
            ok,frame = capture.read()
            if not ok:
                raise RuntimeError(f'Cannot read video frame {index}.')
            prediction = detector.predict(frame,device=0,conf=.12,iou=.65,classes=0,verbose=False,max_det=128)[0]
            # Upstream calls this encoder only for high-confidence candidates.
            tracks = tracker.update(prediction.boxes.cpu().numpy(),frame)
            lookup = {int(t.track_id):t for t in tracker.tracked_stracks}
            occupied = set()
            # Existing identities must reserve their ID before new tracklets reconnect.
            occupied.update(registry.aliases[int(row[4])] for row in tracks if int(row[4]) in registry.aliases)
            for row in tracks:
                tid = int(row[4]); tracked = lookup.get(tid)
                if tracked is None or tracked.smooth_feat is None:
                    continue
                feature = tracked.smooth_feat
                color=color_signature(frame,row[:4])
                ident = registry.identify(tid,index,row[:4],feature,occupied,color)
                if ident in people and people[ident].get('last_frame') == index:
                    continue
                occupied.add(ident)
                x1,y1,x2,y2 = np.clip(row[:4],[0,0,0,0],[frame.shape[1],frame.shape[0]]*2)
                if x2-x1 < 2 or y2-y1 < 2:
                    continue
                others = tracks[tracks[:,4] != tid,:4]
                clear = True
                if len(others):
                    intersection = np.maximum(0,np.minimum(others[:,2:],[x2,y2])-np.maximum(others[:,:2],[x1,y1])).prod(1)
                    other_areas=(others[:,2]-others[:,0])*(others[:,3]-others[:,1])
                    clear = bool(np.max(intersection/np.maximum(1,np.minimum((x2-x1)*(y2-y1),other_areas))) < .15)
                registry.observe(ident,index,feature,clear,color,row[:4])
                db.execute('INSERT INTO observations VALUES(?,?,?,?,?,?,?)',(ident,index,float(x1),float(y1),float(x2),float(y2),float(row[5])))
                entry = people.setdefault(ident,dict(id=ident,name=f'Person {ident}',color=person_color(ident),checked=ident==1,
                    first=index,last=index+1,observations=0,preview=f'{generation}/person_{ident:04d}',takes=[]))
                entry['last'] = index+1;entry['last_frame'] = index;entry['observations'] += 1
                quality = float(row[5])*(y2-y1)*(1 if clear else .25)
                if quality > entry.get('_thumbnail_quality',0):
                    entry['_thumbnail_quality'] = quality
                    target = safe_child(project,entry['preview']);target.mkdir(exist_ok=True)
                    crop = frame[int(y1):int(y2),int(x1):int(x2)]
                    scale = min(96/max(1,crop.shape[1]),144/max(1,crop.shape[0]))
                    thumb = cv2.resize(crop,(max(1,round(crop.shape[1]*scale)),max(1,round(crop.shape[0]*scale))))
                    success,encoded = cv2.imencode('.png',thumb)
                    if success:encoded.tofile(str(target/'thumbnail.png'))
            tracker.removed_stracks = tracker.removed_stracks[-128:]
            # Expired short IDs do not need to remain resident for the entire recording.
            live = {int(t.track_id) for t in tracker.tracked_stracks+tracker.lost_stracks}
            registry.aliases = {key:value for key,value in registry.aliases.items() if key in live}
            if index%30 == 0 or index+1 == manifest['frames']:
                db.commit()
                emit('progress',stage='people',current=index+1,total=manifest['frames'],message=f'Finding people: {len(people)} tracks')
        db.commit()
        merge_fragmented_people(db, people, registry, project, manifest['fps'], manifest['frames'],
                                max_people_hint=max_people_hint, frame_width=manifest['width'])
        atomic_json(folder/'identity_decisions.json',registry.decisions)
        atomic_json(folder/'merge_log.json',registry.merge_log)
        selected = publish_discovery(project, manifest, db, people, generation, digest,
                                     'BoT-SORT (GMC) + OSNet x0.25 + Offline Tracklet Merge',
                                     registry=registry)
    finally:
        capture.release();db.close()
        del tracker
        if owns_models:
            del detector,encoder
            gc.collect();torch.cuda.empty_cache()
    emit('people_found',project=str(project),count=len(selected),cached=False)
    return project/'people.json'


def publish_discovery(project, manifest, db, people, generation, digest, method, registry=None):
    import numpy as np
    selected = []
    focal = float(np.hypot(manifest['width'],manifest['height']))
    K = np.array([[focal,0,manifest['width']/2],[0,focal,manifest['height']/2],[0,0,1]],np.float32)
    for ident,entry in people.items():
        if entry['observations'] < 3:
            continue
        target = safe_child(project,entry['preview'])
        target.mkdir(parents=True, exist_ok=True)
        boxes = np.lib.format.open_memmap(target/'boxes.partial.npy',mode='w+',dtype=np.float32,shape=(manifest['frames'],4))
        seen = np.lib.format.open_memmap(target/'seen.partial.npy',mode='w+',dtype=np.bool_,shape=(manifest['frames'],))
        boxes[:] = np.nan;seen[:] = False
        for row in db.execute('SELECT frame,x1,y1,x2,y2 FROM observations WHERE person=? ORDER BY frame',(ident,)):
            boxes[row[0]] = row[1:];seen[row[0]] = True
        np.savez_compressed(target/'tracking.npz',boxes=boxes,observed=seen,K=K)
        boxes._mmap.close();seen._mmap.close()
        (target/'boxes.partial.npy').unlink();(target/'seen.partial.npy').unlink()
        if registry is not None and ident in registry.people:
            reg = registry.people[ident]
            mean_f = _l2_mean(reg.get('all_feats') or reg.get('gallery') or [])
            mean_c = _l2_mean(reg.get('colors') or ([reg['color_anchor']] if reg.get('color_anchor') is not None else []))
            if mean_f is not None:
                np.save(target/'embedding.npy', mean_f.astype(np.float32))
            if mean_c is not None:
                np.save(target/'color.npy', mean_c.astype(np.float32))
        entry['observation_id']=ident
        entry['id']=len(selected)+1
        entry['name']=f"Person {entry['id']}"
        child = {**manifest,'stages':{},'people_root':os.path.relpath(project,target),'person_id':entry['id'],'person_preview':True}
        from .project_storage import inherit_storage
        inherit_storage(project,target,child)
        atomic_json(target/'project.json',child)
        for name in ('input.mp4','preview.mp4','preview.json'):
            if (project/name).is_file():_link(project/name,target/name)
        entry.pop('last_frame',None);entry.pop('_thumbnail_quality',None)
        selected.append(entry)
    if not selected:
        raise RuntimeError('No stable person was found. Use a clip with a visible person for at least a few frames.')
    # First displayed person is gray and checked even if short-lived ghosts were filtered.
    selected[0]['checked'] = True;selected[0]['color'] = '#b5b5b5'
    state = dict(version=VERSION,input=media_receipt(project),fingerprint=digest,people=selected,
        observations=f'{generation}/observations.sqlite',active=selected[0]['id'],
        method=method,max_gap_seconds=.5)
    save_people(project,state)
    return selected


def prepare_person(project, ident, first, end, result, options, emit):
    """Create independent, camera-preserving takes with shared source media."""
    import numpy as np
    import torch
    from .video import prepare_people_clip
    root = Path(project)
    state = load_people(root)
    person = next((p for p in state['people'] if p['id']==ident),None) if state else None
    if person is None:
        raise ValueError('Person no longer exists. Run Find person again.')
    observation_id=person.get('observation_id',ident)
    manifest = json.loads((root/'project.json').read_text(encoding='utf-8'))
    from .motion_tools import require_supported_project
    motion_tool=require_supported_project(root).key
    first,end = max(0,int(first)),min(manifest['frames'],int(end))
    raw_gap = os.environ.get('RGB_MOCAP_MAX_GAP_SECONDS', '').strip()
    try:
        max_gap_s = float(raw_gap) if raw_gap else 0.5
    except ValueError:
        max_gap_s = 0.5
    db = sqlite3.connect(safe_child(root,state['observations']).as_uri()+'?mode=ro',uri=True)
    try:
        indices = (row[0] for row in db.execute('SELECT frame FROM observations WHERE person=? AND frame>=? AND frame<? ORDER BY frame',(observation_id,first,end)))
        runs = visible_runs(indices,manifest['fps'],first,end,max_gap_seconds=max_gap_s)
        if not runs:
            raise ValueError(f'{person["name"]} has no visible reconstruction interval in this trim range.')
        projects = []
        for begin,finish in runs:
            # Each output uses only a continuous visible interval. Short holes alone are interpolated.
            target = safe_child(root,person['preview'])/f'takes/{begin:09d}_{finish:09d}'
            if (target/'project.json').exists() and require_supported_project(target).key!=motion_tool:
                raise ValueError('This person take belongs to a different motion model; its files were preserved.')
            # Keep old resampled media and its inference intact. New partial
            # takes use the scene frame grid and cannot mix with those caches.
            if begin!=0 or finish!=manifest['frames']:
                target=target.with_name(target.name+'_scene_v1')
                if (target/'project.json').exists() and require_supported_project(target).key!=motion_tool:
                    raise ValueError('This person take belongs to a different motion model; its files were preserved.')
            shared = prepare_people_clip(root,begin,finish)
            shared_manifest = json.loads((shared/'project.json').read_text(encoding='utf-8'))
            if shared_manifest['frames']!=finish-begin:
                raise ValueError('Person take frame count does not match its scene interval')
            target.mkdir(parents=True,exist_ok=True)
            for name in ('input.mp4','preview.mp4','preview.json'):
                if (shared/name).is_file():_link(shared/name,target/name)
            rows = np.asarray(list(db.execute('SELECT frame,x1,y1,x2,y2 FROM observations WHERE person=? AND frame>=? AND frame<? ORDER BY frame',(observation_id,begin,finish))),np.float32)
            count = shared_manifest['frames']
            times = np.arange(count)*manifest['fps']/shared_manifest['fps']+begin
            boxes = np.column_stack([np.interp(times,rows[:,0],rows[:,j]) for j in range(1,5)]).astype(np.float32)
            observed = np.isin(np.rint(times).astype(int),rows[:,0].astype(int))
            with np.load(safe_child(root,person['preview'])/'tracking.npz') as data:K=data['K']
            tracking = target/'tracking.npz'
            valid=False
            if tracking.exists():
                try:
                    with np.load(tracking,allow_pickle=False) as saved:
                        valid=np.array_equal(saved['boxes'],boxes) and np.array_equal(saved['observed'],observed) and np.array_equal(saved['K'],K)
                except (OSError,ValueError,KeyError):pass
            if not valid:
                temporary=target/'tracking.partial.npz'
                np.savez_compressed(temporary,boxes=boxes,observed=observed,K=K)
                os.replace(temporary,tracking)
            camera = target/'camera.pt'
            if not camera.exists():torch.save({'K':torch.from_numpy(K)},camera)
            path = target/'project.json'
            child = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
            child = {**child, **shared_manifest, 'stages': child.get('stages',{})}
            from .project_storage import inherit_storage
            inherit_storage(shared,target,child)
            child.update(people_root=os.path.relpath(root,target),person_id=ident,person_preview=False,
                person_frames=[begin,finish],person_fingerprint=state['fingerprint'],
                person_media_version=1,pipeline={'model':motion_tool,'result':result},correction=options)
            if motion_tool=='exmr':child['exmr_options']=manifest.get('exmr_options',{})
            atomic_json(path,child)
            relative = target.relative_to(root).as_posix()
            take = dict(project=relative,first=begin,end=finish)
            person['takes'] = [t for t in person['takes'] if t['project']!=relative and
                               (t['first'],t['end'])!=(begin,finish)]+[take]
            projects.append(str(target))
        save_people(root,state)
    finally:
        db.close()
    emit('person_prepared',project=str(root),person_id=ident,projects=projects,result=result)
    return root/'people.json'

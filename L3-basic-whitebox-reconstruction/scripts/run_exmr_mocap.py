"""Headless multi-shot ExMR mocap runner for L3 whitebox reconstruction.

Workflow:
  1. Probe source video (native FPS/resolution/frame count) and detect hard shot cuts.
  2. Slice per-shot clips (with optional tail padding for ultra-short shots < 8 frames).
  3. Run RGBMocap's upgraded person discovery (BoT-SORT GMC + OSNet + Offline Tracklet Merge)
     independently per shot so shot cuts never shatter identities or corrupt SimpleVO camera rotation.
  4. Match actors across shots via OSNet embeddings + color signatures using 1-to-1 linear sum
     assignment, producing `actor_map.json` and a visual `actor_identity_sheet.png` for instant verification.
  5. Run a single resident `exmr_batch` session across all (shot, actor) takes (Sapiens2 + SAM3D + HaMeR + ExMR).
  6. Export lightweight pure-NumPy `l3_motion.npz` payloads (incam + global SMPL-X rotations, 30 finger joints,
     true pelvis & 22-joint 3D coordinates, SimpleVO camera rotations, K intrinsics, neutral height).

Reuses the local RGBMocap_clone installation read-only (no weights copied into the skill or work dir).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

DEFAULT_MOCAP_ROOT = Path(r"D:\code\python\huludao\白膜\ExMR\RGBMocap_clone")


def resolve_mocap_root(cli_value: str | None) -> Path:
    candidates = [
        cli_value,
        os.environ.get("WHITEBOX_EXMR_ROOT"),
        str(DEFAULT_MOCAP_ROOT),
    ]
    for c in candidates:
        if c:
            p = Path(c).resolve()
            if (p / "worker_boot.py").is_file() and (p / "runtime" / "python.exe").is_file() and (
                p / "runtime_exmr" / "python.exe"
            ).is_file():
                return p
    raise FileNotFoundError(
        "RGBMocap_clone runtime not found. Pass --mocap-root or set WHITEBOX_EXMR_ROOT."
    )


def find_media_tools(mocap_root: Path) -> tuple[Path, Path]:
    ff = mocap_root / "tools" / "bin" / "ffmpeg.exe"
    fp = mocap_root / "tools" / "bin" / "ffprobe.exe"
    if not ff.is_file():
        found = shutil.which("ffmpeg")
        if not found:
            raise FileNotFoundError("ffmpeg not found")
        ff = Path(found)
    if not fp.is_file():
        found = shutil.which("ffprobe")
        if not found:
            raise FileNotFoundError("ffprobe not found")
        fp = Path(found)
    return ff, fp


def run_checked(cmd: list[str], *, env: dict | None = None, cwd: Path | None = None, desc: str = ""):
    print(f"[run_exmr_mocap] {desc or 'exec'}: {' '.join(map(str, cmd))}", flush=True)
    proc = subprocess.run(
        [str(x) for x in cmd],
        env=env,
        cwd=str(cwd) if cwd else None,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Command failed (rc={proc.returncode}) during {desc}: {cmd}")


def probe_video(ffprobe: Path, source: Path) -> dict:
    raw = subprocess.check_output(
        [
            str(ffprobe),
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height,r_frame_rate,avg_frame_rate,nb_frames,duration:format=duration",
            "-of",
            "json",
            str(source),
        ],
        text=True,
        encoding="utf-8",
    )
    data = json.loads(raw)
    stream = data["streams"][0]
    num, den = map(float, stream["r_frame_rate"].split("/"))
    fps = num / den if den else 30.0
    duration = float(stream.get("duration") or data["format"].get("duration") or 0.0)
    nb_frames = int(stream["nb_frames"]) if stream.get("nb_frames", "").isdigit() else 0
    return {
        "width": int(stream["width"]),
        "height": int(stream["height"]),
        "fps": fps,
        "duration": duration,
        "nb_frames": nb_frames,
    }


def detect_shots_via_runtime(
    runtime_py: Path,
    source: Path,
    shots_out: Path,
    *,
    no_split: bool,
    min_shot_frames: int,
    hist_thresh: float,
    lab_thresh: float,
) -> dict:
    script = r"""
import json, sys
from pathlib import Path
import cv2, numpy as np

source, out_path, no_split, min_len, h_thr, l_thr = (
    Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3] == '1',
    int(sys.argv[4]), float(sys.argv[5]), float(sys.argv[6]),
)
cap = cv2.VideoCapture(str(source))
if not cap.isOpened():
    raise RuntimeError(f'Cannot open video: {source}')
w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)

prev_small = None
prev_hist = None
cuts = []
idx = 0
while True:
    ok, frame = cap.read()
    if not ok:
        break
    small = cv2.resize(frame, (160, max(64, round(160 * h / max(1, w)))))
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [32, 16], [0, 180, 0, 256]).flatten()
    hist = (hist / max(1.0, float(hist.sum()))).astype(np.float32)
    lab = cv2.cvtColor(small, cv2.COLOR_BGR2LAB).astype(np.float32)
    if prev_hist is not None and not no_split:
        dh = float(cv2.compareHist(prev_hist, hist, cv2.HISTCMP_BHATTACHARYYA))
        da = float(np.mean(np.abs(prev_small - lab)))
        is_cut = (
            (dh >= h_thr and da >= l_thr)
            or (dh >= h_thr + 0.15 and da >= l_thr * 0.72)
            or (da >= l_thr + 10.0 and dh >= h_thr * 0.72)
        )
        if is_cut:
            last_cut = cuts[-1]['frame0'] if cuts else 0
            if idx - last_cut >= min_len:
                cuts.append({'frame0': idx, 'hist': round(dh, 4), 'lab_mad': round(da, 2)})
    prev_hist = hist
    prev_small = lab
    idx += 1
cap.release()

total = idx
# Merge ultra-short trailing stub (<3 frames) into previous shot to avoid 1-2 frame slivers.
if cuts and total - cuts[-1]['frame0'] < 3:
    cuts.pop()

boundaries = [0] + [c['frame0'] for c in cuts] + [total]
cut_meta = {c['frame0']: c for c in cuts}
shots = []
for s_idx in range(len(boundaries) - 1):
    s0, s1 = boundaries[s_idx], boundaries[s_idx + 1]
    meta = cut_meta.get(s0, {})
    shots.append({
        'shot_id': s_idx,
        'name': f'shot_{s_idx:02d}',
        'start_frame0': s0,
        'end_frame0': s1,
        'frame_count': s1 - s0,
        'cut_hist': meta.get('hist'),
        'cut_lab_mad': meta.get('lab_mad'),
    })

payload = {
    'source': str(source.resolve()),
    'width': w,
    'height': h,
    'fps': fps,
    'total_frames': total,
    'shots': shots,
}
out_path.parent.mkdir(parents=True, exist_ok=True)
out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
print(f'Detected {len(shots)} shots across {total} frames ({w}x{h} @ {fps:.3f} fps)')
for sh in shots:
    print(f"  {sh['name']}: [{sh['start_frame0']}, {sh['end_frame0']}) len={sh['frame_count']}")
"""
    run_checked(
        [
            str(runtime_py),
            "-c",
            script,
            str(source),
            str(shots_out),
            "1" if no_split else "0",
            str(min_shot_frames),
            str(hist_thresh),
            str(lab_thresh),
        ],
        desc="detect shots",
    )
    return json.loads(shots_out.read_text(encoding="utf-8"))


def slice_shots(
    runtime_py: Path,
    ffmpeg: Path,
    source: Path,
    shots_data: dict,
    work_dir: Path,
    *,
    min_infer_frames: int = 8,
    static_camera: bool = False,
) -> list[dict]:
    """Slice exact frame intervals into work/shots/shot_XX/input.mp4.

    If a shot has fewer than `min_infer_frames` frames (e.g. a 4-frame punch cut),
    pad the tail by duplicating the last frame for stable ExMR inference and record
    `pad_tail` so outputs are trimmed back to exact native frames afterwards.
    """
    script = r"""
import json, subprocess, sys
from pathlib import Path
import cv2

source = Path(sys.argv[1])
shots_json = Path(sys.argv[2])
work_dir = Path(sys.argv[3])
ffmpeg = sys.argv[4]
min_infer = int(sys.argv[5])
static_cam = sys.argv[6] == '1'

data = json.loads(shots_json.read_text(encoding='utf-8'))
w, h, fps = data['width'], data['height'], data['fps']

cap = cv2.VideoCapture(str(source))
frames = []
while True:
    ok, f = cap.read()
    if not ok:
        break
    frames.append(f)
cap.release()
if len(frames) != data['total_frames']:
    raise RuntimeError(f"Decoded {len(frames)} frames != expected {data['total_frames']}")

for sh in data['shots']:
    shot_dir = work_dir / 'shots' / sh['name']
    shot_dir.mkdir(parents=True, exist_ok=True)
    s0, s1 = sh['start_frame0'], sh['end_frame0']
    seg = frames[s0:s1]
    pad_tail = max(0, min_infer - len(seg))
    padded = seg + [seg[-1]] * pad_tail
    sh['pad_tail'] = pad_tail
    sh['padded_frames'] = len(padded)
    sh['shot_dir'] = str(shot_dir)

    mp4 = shot_dir / 'input.mp4'
    pj = shot_dir / 'project.json'
    need_write = True
    if mp4.is_file() and pj.is_file():
        try:
            old = json.loads(pj.read_text(encoding='utf-8'))
            if old.get('frames') == len(padded) and old.get('width') == w and old.get('height') == h:
                need_write = False
        except Exception:
            pass
    if need_write:
        proc = subprocess.Popen(
            [
                ffmpeg, '-v', 'error', '-y',
                '-f', 'rawvideo', '-pix_fmt', 'bgr24',
                '-s', f'{w}x{h}', '-r', f'{fps:.6f}', '-i', 'pipe:0',
                '-an', '-c:v', 'libx264', '-preset', 'fast', '-crf', '14',
                '-pix_fmt', 'yuv420p', str(mp4),
            ],
            stdin=subprocess.PIPE,
        )
        assert proc.stdin is not None
        for frm in padded:
            proc.stdin.write(frm.tobytes())
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError(f'ffmpeg failed writing {mp4}')

    state = {
        'version': 1,
        'workflow': 'exmr',
        'model_version': 3,
        'pipeline': {'model': 'exmr'},
        'frames': len(padded),
        'width': w,
        'height': h,
        'start': 0.0,
        'end': float(len(padded)) / fps,
        'fps': fps,
        'exmr_options': {'static_camera': static_cam, 'smoothing': 'global'},
        'source_shot': {'shot_id': sh['shot_id'], 'start_frame0': s0, 'end_frame0': s1, 'pad_tail': pad_tail},
    }
    pj.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding='utf-8')

shots_json.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
print(f"Prepared {len(data['shots'])} shot clips under {work_dir / 'shots'}")
"""
    run_checked(
        [
            str(runtime_py),
            "-c",
            script,
            str(source),
            str(work_dir / "shots.json"),
            str(work_dir),
            str(ffmpeg),
            str(min_infer_frames),
            "1" if static_camera else "0",
        ],
        desc="slice per-shot clips",
    )
    return json.loads((work_dir / "shots.json").read_text(encoding="utf-8"))["shots"]


def run_per_shot_discovery(
    mocap_root: Path,
    shots: list[dict],
    *,
    max_actors: int | None,
):
    """Run upgraded person discovery across all shots in ONE resident Python/GPU session."""
    shared_py = mocap_root / "runtime" / "python.exe"
    env = os.environ.copy()
    env["RGB_MOCAP_MANAGED"] = "1"
    if max_actors is not None and max_actors >= 1:
        env["RGB_MOCAP_MAX_PEOPLE"] = str(max_actors)
    else:
        env.pop("RGB_MOCAP_MAX_PEOPLE", None)

    batch_script = r"""
import gc, json, sys
from pathlib import Path
import torch

mocap_root = Path(sys.argv[1])
shot_dirs = [Path(p) for p in json.loads(sys.argv[2])]
sys.path.insert(0, str(mocap_root))

from mocap.models import BY_KEY
from mocap.person_tracking import AppearanceEncoder, discover
from ultralytics import YOLO
import ultralytics.nn.tasks as tasks

def load_yolo(weight):
    selected = Path(weight).resolve()
    if selected != BY_KEY['yolo'].path.resolve():
        raise ValueError('Unexpected person detector checkpoint')
    return torch.load(selected, map_location='cpu', weights_only=False), str(selected)

tasks.torch_safe_load = load_yolo
detector = YOLO(str(BY_KEY['yolo'].path))
encoder = AppearanceEncoder(BY_KEY['person_reid'].path)

def emit(kind, **kw):
    if kind in ('people_found', 'complete'):
        print(f"[discover] {kind}: {kw}", flush=True)

try:
    for sd in shot_dirs:
        print(f"[discover] Processing {sd.name} ...", flush=True)
        discover(sd, emit, detector=detector, encoder=encoder)
finally:
    del detector, encoder
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
"""
    run_checked(
        [
            str(shared_py),
            "-I",
            "-X",
            "utf8",
            "-c",
            batch_script,
            str(mocap_root),
            json.dumps([sh["shot_dir"] for sh in shots]),
        ],
        env=env,
        cwd=mocap_root,
        desc=f"resident multi-shot person discovery ({len(shots)} shots)",
    )


def match_actors_across_shots(
    runtime_py: Path,
    work_dir: Path,
    *,
    max_actors: int | None,
    override_map_path: Path | None,
) -> dict:
    """Match per-shot person IDs to unified global Actor_01..Actor_K and render visual check sheet."""
    script = r"""
import json, sys
from pathlib import Path
import cv2, numpy as np
from scipy.optimize import linear_sum_assignment

work_dir = Path(sys.argv[1])
max_actors = int(sys.argv[2]) if sys.argv[2] else None
override_path = Path(sys.argv[3]) if sys.argv[3] else None

shots_data = json.loads((work_dir / 'shots.json').read_text(encoding='utf-8'))
shots = shots_data['shots']
width = shots_data['width']

per_shot = []
for sh in shots:
    shot_dir = Path(sh['shot_dir'])
    pjson = json.loads((shot_dir / 'people.json').read_text(encoding='utf-8'))
    entries = []
    for p in pjson['people']:
        pdir = shot_dir / p['preview']
        trk = np.load(pdir / 'tracking.npz', allow_pickle=False)
        boxes = trk['boxes']
        obs = trk['observed']
        valid = boxes[obs]
        mean_cx = float(np.nanmean((valid[:, 0] + valid[:, 2]) * 0.5) / max(1, width)) if len(valid) else 0.5
        mean_area = float(np.nanmean((valid[:, 2] - valid[:, 0]) * (valid[:, 3] - valid[:, 1]))) if len(valid) else 0.0
        emb_p = pdir / 'embedding.npy'
        col_p = pdir / 'color.npy'
        emb = np.load(emb_p).astype(np.float32) if emb_p.is_file() else None
        col = np.load(col_p).astype(np.float32) if col_p.is_file() else None
        if emb is not None:
            n = float(np.linalg.norm(emb))
            emb = emb / n if n > 1e-8 else emb
        if col is not None:
            n = float(np.linalg.norm(col))
            col = col / n if n > 1e-8 else col
        entries.append({
            'local_id': int(p['id']),
            'observation_id': int(p.get('observation_id', p['id'])),
            'first': int(p['first']),
            'last': int(p['last']),
            'observations': int(p['observations']),
            'preview': p['preview'],
            'thumb': str(pdir / 'thumbnail.png'),
            'mean_cx': mean_cx,
            'mean_area': mean_area,
            'emb': emb,
            'col': col,
        })
    # Sort within each shot left-to-right for deterministic initialization
    entries.sort(key=lambda e: (e['mean_cx'], -e['mean_area']))
    per_shot.append((sh, entries))

if override_path and override_path.is_file():
    actor_map = json.loads(override_path.read_text(encoding='utf-8'))
else:
    globals_list = []  # each: {'actor_id': 'Actor_01', 'embs': [], 'cols': [], 'cxs': []}
    shot_assignments = {}

    for s_idx, (sh, entries) in enumerate(per_shot):
        sname = sh['name']
        if not globals_list:
            shot_assignments[sname] = {}
            for e in entries:
                aid = f'Actor_{len(globals_list) + 1:02d}'
                globals_list.append({
                    'actor_id': aid,
                    'embs': [e['emb']] if e['emb'] is not None else [],
                    'cols': [e['col']] if e['col'] is not None else [],
                    'cxs': [e['mean_cx']],
                })
                shot_assignments[sname][str(e['local_id'])] = {'actor_id': aid, 'score': 1.0, 'mean_cx': round(e['mean_cx'], 3)}
            continue

        G = len(globals_list)
        P = len(entries)
        sim_mat = np.zeros((P, G), dtype=np.float64)
        for i, e in enumerate(entries):
            for j, g in enumerate(globals_list):
                emb_max = max((float(e['emb'] @ ge) for ge in g['embs']), default=0.0) if e['emb'] is not None else 0.0
                if e['emb'] is not None and g['embs']:
                    gm = np.mean(g['embs'], axis=0)
                    gm /= max(1e-8, float(np.linalg.norm(gm)))
                    emb_mean = float(e['emb'] @ gm)
                else:
                    emb_mean = 0.0
                col_sim = max((float(e['col'] @ gc) for gc in g['cols']), default=0.0) if e['col'] is not None else 0.0
                # Mild spatial side continuity prior (helps when both actors wear similar clothing)
                cx_diff = abs(e['mean_cx'] - float(np.median(g['cxs'])))
                cx_bonus = max(0.0, 1.0 - cx_diff * 2.0) * 0.08
                sim_mat[i, j] = 0.55 * emb_max + 0.30 * emb_mean + 0.07 * col_sim + cx_bonus

        rows, cols = linear_sum_assignment(-sim_mat)
        shot_assignments[sname] = {}
        assigned_local = set()
        for r, c in zip(rows, cols):
            e = entries[r]
            sc = float(sim_mat[r, c])
            must_reuse = (max_actors is not None and len(globals_list) >= max_actors)
            if must_reuse or sc >= 0.56:
                g = globals_list[c]
                aid = g['actor_id']
                if e['emb'] is not None:
                    g['embs'].append(e['emb'])
                if e['col'] is not None:
                    g['cols'].append(e['col'])
                g['cxs'].append(e['mean_cx'])
                shot_assignments[sname][str(e['local_id'])] = {'actor_id': aid, 'score': round(sc, 4), 'mean_cx': round(e['mean_cx'], 3)}
                assigned_local.add(r)

        for r, e in enumerate(entries):
            if r in assigned_local:
                continue
            if max_actors is not None and len(globals_list) >= max_actors:
                # Pick highest-sim unused global if any; else skip overflow
                used = {v['actor_id'] for v in shot_assignments[sname].values()}
                free_g = [j for j, g in enumerate(globals_list) if g['actor_id'] not in used]
                if free_g:
                    best_j = max(free_g, key=lambda j: sim_mat[r, j])
                    aid = globals_list[best_j]['actor_id']
                    shot_assignments[sname][str(e['local_id'])] = {'actor_id': aid, 'score': round(float(sim_mat[r, best_j]), 4), 'mean_cx': round(e['mean_cx'], 3)}
                continue
            aid = f'Actor_{len(globals_list) + 1:02d}'
            globals_list.append({
                'actor_id': aid,
                'embs': [e['emb']] if e['emb'] is not None else [],
                'cols': [e['col']] if e['col'] is not None else [],
                'cxs': [e['mean_cx']],
            })
            shot_assignments[sname][str(e['local_id'])] = {'actor_id': aid, 'score': 1.0, 'mean_cx': round(e['mean_cx'], 3)}

    actor_map = {
        'actors': [g['actor_id'] for g in globals_list],
        'shots': shot_assignments,
    }

(work_dir / 'actor_map.json').write_text(json.dumps(actor_map, ensure_ascii=False, indent=2), encoding='utf-8')

# Render visual identity verification sheet: rows = global actors, cols = shots
actors = actor_map['actors']
cell_w, cell_h = 150, 210
header_h = 32
left_w = 110
canvas = np.full((header_h + max(1, len(actors)) * cell_h, left_w + max(1, len(shots)) * cell_w, 3), 28, dtype=np.uint8)

for s_idx, (sh, entries) in enumerate(per_shot):
    x0 = left_w + s_idx * cell_w
    cv2.putText(canvas, f"{sh['name']} ({sh['start_frame0']}-{sh['end_frame0']-1})", (x0 + 6, 22),
                cv2.FONT_HERSHEY_SIMPLEX, 0.42, (230, 230, 230), 1, cv2.LINE_AA)
    entry_by_id = {str(e['local_id']): e for e in entries}
    smap = actor_map['shots'].get(sh['name'], {})
    for a_idx, aid in enumerate(actors):
        y0 = header_h + a_idx * cell_h
        if s_idx == 0:
            cv2.putText(canvas, aid, (10, y0 + 100), cv2.FONT_HERSHEY_SIMPLEX, 0.62, (90, 220, 255), 2, cv2.LINE_AA)
        cv2.rectangle(canvas, (x0, y0), (x0 + cell_w - 1, y0 + cell_h - 1), (60, 60, 60), 1)
        matched = [(lid, info) for lid, info in smap.items() if info['actor_id'] == aid]
        if matched:
            lid, info = matched[0]
            e = entry_by_id.get(lid)
            if e and Path(e['thumb']).is_file():
                img = cv2.imdecode(np.fromfile(e['thumb'], dtype=np.uint8), cv2.IMREAD_COLOR)
                if img is not None:
                    sc = min((cell_w - 16) / max(1, img.shape[1]), (cell_h - 50) / max(1, img.shape[0]))
                    tw, th = max(1, round(img.shape[1] * sc)), max(1, round(img.shape[0] * sc))
                    rs = cv2.resize(img, (tw, th))
                    ox = x0 + (cell_w - tw) // 2
                    oy = y0 + 8 + ((cell_h - 50) - th) // 2
                    canvas[oy:oy + th, ox:ox + tw] = rs
            cv2.putText(canvas, f"P{lid} s={info.get('score', 0):.2f} cx={info.get('mean_cx', 0):.2f}",
                        (x0 + 6, y0 + cell_h - 14), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (160, 255, 160), 1, cv2.LINE_AA)
        else:
            cv2.putText(canvas, 'absent', (x0 + 46, y0 + 105), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (120, 120, 120), 1, cv2.LINE_AA)

sheet_path = work_dir / 'actor_identity_sheet.png'
ok, buf = cv2.imencode('.png', canvas)
if ok:
    sheet_path.write_bytes(buf.tobytes())
print(f"Matched {len(actors)} global actors across {len(shots)} shots -> {sheet_path}")
"""
    run_checked(
        [
            str(runtime_py),
            "-c",
            script,
            str(work_dir),
            str(max_actors) if max_actors else "",
            str(override_map_path) if override_map_path else "",
        ],
        desc="cross-shot actor matching",
    )
    return json.loads((work_dir / "actor_map.json").read_text(encoding="utf-8"))


def prepare_actor_takes(
    runtime_py: Path,
    work_dir: Path,
    *,
    static_camera: bool,
) -> list[dict]:
    """Create one continuous ExMR take per (shot, local_person) spanning its visible range.

    Internal tracking gaps inside a single shot are smoothly interpolated so each actor
    produces a single continuous ExMR inference job sharing the shot's SimpleVO camera.
    """
    script = r"""
import json, os, shutil, sys
from pathlib import Path
import numpy as np

work_dir = Path(sys.argv[1])
static_cam = sys.argv[2] == '1'
shots_data = json.loads((work_dir / 'shots.json').read_text(encoding='utf-8'))
actor_map = json.loads((work_dir / 'actor_map.json').read_text(encoding='utf-8'))

takes = []
for sh in shots_data['shots']:
    shot_dir = Path(sh['shot_dir'])
    shot_manifest = json.loads((shot_dir / 'project.json').read_text(encoding='utf-8'))
    pjson = json.loads((shot_dir / 'people.json').read_text(encoding='utf-8'))
    smap = actor_map['shots'].get(sh['name'], {})
    by_lid = {str(p['id']): p for p in pjson['people']}

    for lid, info in smap.items():
        p = by_lid.get(lid)
        if p is None:
            continue
        pdir = shot_dir / p['preview']
        with np.load(pdir / 'tracking.npz', allow_pickle=False) as trk:
            raw_boxes = trk['boxes'].copy()
            raw_obs = trk['observed'].copy()
            K = trk['K'].copy()
        n = shot_manifest['frames']
        vis = np.flatnonzero(raw_obs)
        if len(vis) < 2:
            continue
        # Interpolate internal gaps; extrapolate tiny <=4 frame boundary edges to cover full shot cleanly.
        first_vis = int(vis[0])
        last_vis = int(vis[-1]) + 1
        local_start = 0 if first_vis <= 4 else first_vis
        local_end = n if (n - last_vis) <= 4 else last_vis
        seg_len = local_end - local_start
        if seg_len < 4:
            local_start, local_end, seg_len = 0, n, n

        xs = np.arange(local_start, local_end)
        interp_boxes = np.column_stack([
            np.interp(xs, vis, raw_boxes[vis, j]) for j in range(4)
        ]).astype(np.float32)
        seg_obs = raw_obs[local_start:local_end].astype(bool)

        take_dir = shot_dir / 'exmr_takes' / f"local_p{int(lid):02d}"
        take_dir.mkdir(parents=True, exist_ok=True)

        # Link or slice shot video for this take
        take_mp4 = take_dir / 'input.mp4'
        if local_start == 0 and local_end == n:
            if not take_mp4.exists():
                try:
                    os.link(shot_dir / 'input.mp4', take_mp4)
                except OSError:
                    shutil.copy2(shot_dir / 'input.mp4', take_mp4)
        else:
            import cv2, subprocess
            ffmpeg = str(Path(sys.executable).resolve().parents[1] / 'tools' / 'bin' / 'ffmpeg.exe')
            cap = cv2.VideoCapture(str(shot_dir / 'input.mp4'))
            w, h, fps = shot_manifest['width'], shot_manifest['height'], shot_manifest['fps']
            proc = subprocess.Popen(
                [ffmpeg, '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'bgr24',
                 '-s', f'{w}x{h}', '-r', f'{fps:.6f}', '-i', 'pipe:0',
                 '-an', '-c:v', 'libx264', '-preset', 'fast', '-crf', '14',
                 '-pix_fmt', 'yuv420p', str(take_mp4)],
                stdin=subprocess.PIPE,
            )
            idx = 0
            while True:
                ok, frm = cap.read()
                if not ok:
                    break
                if local_start <= idx < local_end:
                    proc.stdin.write(frm.tobytes())
                idx += 1
            cap.release()
            proc.stdin.close()
            if proc.wait() != 0:
                raise RuntimeError(f'ffmpeg failed slicing {take_mp4}')

        np.savez_compressed(take_dir / 'tracking.npz', boxes=interp_boxes, observed=seg_obs, K=K)

        child = {
            'version': 1,
            'workflow': 'exmr',
            'model_version': 3,
            'pipeline': {'model': 'exmr', 'result': 'auto'},
            'frames': seg_len,
            'width': shot_manifest['width'],
            'height': shot_manifest['height'],
            'start': 0.0,
            'end': float(seg_len) / shot_manifest['fps'],
            'fps': shot_manifest['fps'],
            'people_root': os.path.relpath(shot_dir, take_dir),
            'person_id': int(lid),
            'person_preview': False,
            'person_frames': [local_start, local_end],
            'exmr_options': {'static_camera': static_cam, 'smoothing': 'global'},
            'stages': {},
        }
        (take_dir / 'project.json').write_text(json.dumps(child, ensure_ascii=False, indent=2), encoding='utf-8')
        takes.append({
            'shot_id': sh['shot_id'],
            'shot_name': sh['name'],
            'shot_start_frame0': sh['start_frame0'],
            'shot_end_frame0': sh['end_frame0'],
            'shot_frame_count': sh['frame_count'],
            'pad_tail': sh['pad_tail'],
            'local_person_id': int(lid),
            'actor_id': info['actor_id'],
            'local_start': local_start,
            'local_end': local_end,
            'take_dir': str(take_dir),
            'shot_dir': str(shot_dir),
        })

(work_dir / 'exmr_takes.json').write_text(json.dumps(takes, ensure_ascii=False, indent=2), encoding='utf-8')
print(f"Prepared {len(takes)} ExMR take jobs")
"""
    run_checked(
        [str(runtime_py), "-c", script, str(work_dir), "1" if static_camera else "0"],
        desc="prepare ExMR actor takes",
    )
    return json.loads((work_dir / "exmr_takes.json").read_text(encoding="utf-8"))


def run_exmr_batch(mocap_root: Path, work_dir: Path, takes: list[dict], *, force: bool = False):
    exmr_py = mocap_root / "runtime_exmr" / "python.exe"
    req_path = work_dir / "exmr_batch_request.json"
    req_payload = {
        "version": 1,
        "root": str(work_dir.resolve()),
        "phase": "all",
        "jobs": [
            {"project": t["take_dir"], "result": "auto", "force": force}
            for t in takes
        ],
    }
    req_path.write_text(json.dumps(req_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    env = os.environ.copy()
    env["RGB_MOCAP_MANAGED"] = "1"
    run_checked(
        [
            str(exmr_py),
            "-I",
            "-X",
            "utf8",
            str(mocap_root / "worker_boot.py"),
            "exmr_batch",
            "--request",
            str(req_path),
            "--project",
            takes[0]["take_dir"],
            "--result",
            "auto",
        ],
        env=env,
        cwd=mocap_root,
        desc=f"ExMR batch inference ({len(takes)} takes)",
    )


def export_l3_motion_payloads(mocap_root: Path, work_dir: Path):
    """Evaluate exact SMPL-X 3D pelvis, 22 body joints, and standing height into pure-NumPy .npz files."""
    exmr_py = mocap_root / "runtime_exmr" / "python.exe"
    script = r"""
import json, sys
from pathlib import Path
import numpy as np
import torch
import smplx

mocap_root = Path(sys.argv[1])
work_dir = Path(sys.argv[2])

smplx_path = mocap_root / 'models' / 'body_models' / 'smplx' / 'SMPLX_NEUTRAL.npz'
if not smplx_path.is_file():
    candidates = list((mocap_root / 'models').rglob('SMPLX_NEUTRAL.npz'))
    if not candidates:
        raise FileNotFoundError('SMPLX_NEUTRAL.npz not found under RGBMocap_clone/models')
    smplx_path = candidates[0]

body = smplx.SMPLX(str(smplx_path), flat_hand_mean=True, use_pca=False).eval()
shots_data = json.loads((work_dir / 'shots.json').read_text(encoding='utf-8'))
actor_map = json.loads((work_dir / 'actor_map.json').read_text(encoding='utf-8'))
takes = json.loads((work_dir / 'exmr_takes.json').read_text(encoding='utf-8'))

manifest_takes = []
with torch.no_grad():
    for t in takes:
        take_dir = Path(t['take_dir'])
        shot_dir = Path(t['shot_dir'])
        res = torch.load(take_dir / 'exmr_results.pt', map_location='cpu', weights_only=False)
        cam_R_full = np.load(shot_dir / 'exmr_camera.npy', allow_pickle=False).astype(np.float32)

        incam = res['smplx_incam']
        glob = res['smplx_global']
        local_start = int(t['local_start'])
        local_end = int(t['local_end'])
        native_end = min(local_end, int(t['shot_frame_count']))
        valid_len = max(1, native_end - local_start)

        # Compute actor neutral T-pose height & pelvis rest offset from betas
        betas0 = incam['betas'][:1].float()
        neutral = body(
            betas=betas0,
            global_orient=torch.zeros(1, 3),
            body_pose=torch.zeros(1, 63),
            left_hand_pose=torch.zeros(1, 45),
            right_hand_pose=torch.zeros(1, 45),
            transl=torch.zeros(1, 3),
        )
        v_neutral = neutral.vertices[0].numpy()
        j_neutral = neutral.joints[0, :22].numpy()
        height_m = float(v_neutral[:, 1].max() - v_neutral[:, 1].min())
        hip_height_m = float(j_neutral[0, 1] - v_neutral[:, 1].min())
        rest_pelvis = j_neutral[0].astype(np.float32)

        def eval_joints(params_dict, length):
            all_j = []
            for s in range(0, length, 64):
                e = min(length, s + 64)
                b = e - s
                out = body(
                    betas=params_dict['betas'][s:e].float(),
                    global_orient=params_dict['global_orient'][s:e].float(),
                    body_pose=params_dict['body_pose'][s:e].float(),
                    left_hand_pose=params_dict['left_hand_pose'][s:e].float(),
                    right_hand_pose=params_dict['right_hand_pose'][s:e].float(),
                    transl=params_dict['transl'][s:e].float(),
                    jaw_pose=torch.zeros(b, 3),
                    leye_pose=torch.zeros(b, 3),
                    reye_pose=torch.zeros(b, 3),
                    expression=torch.zeros(b, 10),
                )
                all_j.append(out.joints[:, :22].numpy())
            return np.concatenate(all_j, axis=0).astype(np.float32)

        joints_incam = eval_joints(incam, valid_len)
        joints_global = eval_joints(glob, valid_len)
        pelvis_incam = joints_incam[:, 0, :].copy()
        pelvis_global = joints_global[:, 0, :].copy()

        cam_R = cam_R_full[local_start:local_start + valid_len]
        K_full = res['K_fullimg'][:valid_len].numpy().astype(np.float32)
        bbx = res['bbx_xyxy'][:valid_len].numpy().astype(np.float32)
        contacts = res['static_conf_logits'][:valid_len].numpy().astype(np.float32)

        npz_path = take_dir / 'l3_motion.npz'
        np.savez_compressed(
            npz_path,
            global_orient_incam=incam['global_orient'][:valid_len].numpy().astype(np.float32),
            global_orient_global=glob['global_orient'][:valid_len].numpy().astype(np.float32),
            body_pose=incam['body_pose'][:valid_len].numpy().astype(np.float32),
            left_hand_pose=incam['left_hand_pose'][:valid_len].numpy().astype(np.float32),
            right_hand_pose=incam['right_hand_pose'][:valid_len].numpy().astype(np.float32),
            pelvis_incam=pelvis_incam,
            pelvis_global=pelvis_global,
            joints_incam=joints_incam,
            joints_global=joints_global,
            rest_pelvis=rest_pelvis,
            static_conf_logits=contacts,
            K_fullimg=K_full,
            cam_R=cam_R,
            bbx_xyxy=bbx,
            height_m=np.array(height_m, dtype=np.float32),
            hip_height_m=np.array(hip_height_m, dtype=np.float32),
            global_start_frame0=np.array(int(t['shot_start_frame0']) + local_start, dtype=np.int32),
            valid_len=np.array(valid_len, dtype=np.int32),
        )

        # Always reflect current actor_map mapping so actor_map edits never require re-running ExMR
        cur_actor = actor_map['shots'].get(t['shot_name'], {}).get(str(t['local_person_id']), {}).get('actor_id', t['actor_id'])
        manifest_takes.append({
            **t,
            'actor_id': cur_actor,
            'global_start_frame0': int(t['shot_start_frame0']) + local_start,
            'global_end_frame0': int(t['shot_start_frame0']) + local_start + valid_len,
            'valid_len': valid_len,
            'height_m': round(height_m, 4),
            'hip_height_m': round(hip_height_m, 4),
            'motion_npz': str(npz_path),
        })

manifest = {
    'version': 1,
    'source': shots_data['source'],
    'width': shots_data['width'],
    'height': shots_data['height'],
    'fps': shots_data['fps'],
    'total_frames': shots_data['total_frames'],
    'actors': actor_map['actors'],
    'actor_map_path': str(work_dir / 'actor_map.json'),
    'identity_sheet_path': str(work_dir / 'actor_identity_sheet.png'),
    'shots': shots_data['shots'],
    'takes': manifest_takes,
}
out_path = work_dir / 'mocap_manifest.json'
out_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
print(f"Exported {len(manifest_takes)} L3 motion payloads -> {out_path}")
"""
    run_checked(
        [str(exmr_py), "-c", script, str(mocap_root), str(work_dir)],
        desc="export L3 NumPy motion payloads",
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--source", required=True, type=Path, help="Input reference video (.mp4/.mov/...)")
    ap.add_argument("--work", required=True, type=Path, help="Working directory for shot slices and ExMR caches")
    ap.add_argument("--mocap-root", default=None, help="Path to RGBMocap_clone (or set WHITEBOX_EXMR_ROOT)")
    ap.add_argument("--max-actors", type=int, default=None, help="Known upper bound of foreground actors per shot (e.g. 1 or 2)")
    ap.add_argument("--shots-json", type=Path, default=None, help="Optional pre-verified shots.json")
    ap.add_argument("--actor-map", type=Path, default=None, help="Optional pre-verified actor_map.json")
    ap.add_argument("--no-split", action="store_true", help="Treat the entire video as a single shot")
    ap.add_argument("--min-shot-frames", type=int, default=4, help="Minimum frames between automatic shot cuts")
    ap.add_argument("--cut-hist-thresh", type=float, default=0.30, help="HSV Bhattacharyya cut threshold")
    ap.add_argument("--cut-lab-thresh", type=float, default=24.0, help="LAB mean-abs-diff cut threshold")
    ap.add_argument("--static-camera", action="store_true", help="Force static camera mode in ExMR")
    ap.add_argument("--discover-only", action="store_true", help="Stop after per-shot tracking and cross-shot actor_identity_sheet.png")
    ap.add_argument("--skip-discover", action="store_true", help="Reuse existing per-shot people.json caches without reloading YOLO/OSNet")
    ap.add_argument("--export-only", action="store_true", help="Skip discovery and ExMR inference; re-export l3_motion.npz and mocap_manifest.json")
    ap.add_argument("--force", action="store_true", help="Force re-running ExMR stages")
    args = ap.parse_args()

    source = args.source.resolve(strict=True)
    work_dir = args.work.resolve()
    work_dir.mkdir(parents=True, exist_ok=True)

    mocap_root = resolve_mocap_root(args.mocap_root)
    ffmpeg, ffprobe = find_media_tools(mocap_root)
    shared_py = mocap_root / "runtime" / "python.exe"

    probe = probe_video(ffprobe, source)
    print(f"[run_exmr_mocap] Source: {source} ({probe['width']}x{probe['height']} @ {probe['fps']:.3f} fps)")

    if args.export_only:
        export_l3_motion_payloads(mocap_root, work_dir)
        print(f"[run_exmr_mocap] DONE (export-only) -> {work_dir / 'mocap_manifest.json'}")
        return

    shots_json = work_dir / "shots.json"
    if args.shots_json:
        src_shots = args.shots_json.resolve(strict=True)
        if src_shots != shots_json.resolve():
            shutil.copy2(src_shots, shots_json)
        shots_data = json.loads(shots_json.read_text(encoding="utf-8"))
    else:
        shots_data = detect_shots_via_runtime(
            shared_py,
            source,
            shots_json,
            no_split=args.no_split,
            min_shot_frames=args.min_shot_frames,
            hist_thresh=args.cut_hist_thresh,
            lab_thresh=args.cut_lab_thresh,
        )

    shots = slice_shots(shared_py, ffmpeg, source, shots_data, work_dir, static_camera=args.static_camera)
    if not (args.skip_discover and all((Path(sh["shot_dir"]) / "people.json").is_file() for sh in shots)):
        run_per_shot_discovery(mocap_root, shots, max_actors=args.max_actors)
    match_actors_across_shots(shared_py, work_dir, max_actors=args.max_actors, override_map_path=args.actor_map)

    if args.discover_only:
        print(f"[run_exmr_mocap] Discovery complete. Inspect {work_dir / 'actor_identity_sheet.png'} and {work_dir / 'actor_map.json'}")
        return

    takes = prepare_actor_takes(shared_py, work_dir, static_camera=args.static_camera)
    if not takes:
        raise RuntimeError("No valid actor takes prepared for ExMR inference.")

    run_exmr_batch(mocap_root, work_dir, takes, force=args.force)
    export_l3_motion_payloads(mocap_root, work_dir)
    print(f"[run_exmr_mocap] DONE -> {work_dir / 'mocap_manifest.json'}")


if __name__ == "__main__":
    main()

"""Track user-selected points in one uninterrupted shot. Coordinates are image fractions."""
import argparse
import json
import math
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw


def track(previous, current, points, width, height, tolerance):
    new, forward, _ = cv2.calcOpticalFlowPyrLK(previous, current, points, None)
    if new is None:
        return points, np.zeros(len(points), dtype=bool)
    back, reverse, _ = cv2.calcOpticalFlowPyrLK(current, previous, new, None)
    if back is None:
        return points, np.zeros(len(points), dtype=bool)
    xy = new.reshape(-1, 2)
    valid = forward.ravel().astype(bool) & reverse.ravel().astype(bool)
    valid &= np.linalg.norm((back - points).reshape(-1, 2), axis=1) <= tolerance
    valid &= (xy[:, 0] >= 0) & (xy[:, 0] < width) & (xy[:, 1] >= 0) & (xy[:, 1] < height)
    return new, valid


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('video', type=Path)
    ap.add_argument('labels', type=Path, help='JSON: start, end (one-based), points {label: [u,v]}, anchor')
    ap.add_argument('output', type=Path, help='new directory')
    ap.add_argument('--fb-px', type=float, default=1.5)
    args = ap.parse_args()
    cfg = json.loads(args.labels.read_text(encoding='utf-8'))
    start, end = cfg['start'], cfg['end']
    if not 1 <= start <= end or not math.isfinite(args.fb_px) or args.fb_px <= 0:
        ap.error('invalid interval or tracking tolerance')
    names = list(cfg['points'])
    anchor = names.index(cfg['anchor'])
    uv = np.array(list(cfg['points'].values()), dtype=np.float32)
    if len(names) < 2 or uv.shape != (len(names), 2) or not ((0 <= uv) & (uv < 1)).all():
        ap.error('supply one fixed scene anchor and at least one other point; coordinates in [0,1)')
    corrections = {}
    for key, labels in cfg.get('corrections', {}).items():
        frame = int(key)
        if not start < frame <= end:
            ap.error(f'correction frame outside interval: {frame}')
        for label, value in labels.items():
            coord = np.asarray(value, dtype=np.float32)
            if label not in names or coord.shape != (2,) or not ((coord >= 0) & (coord < 1)).all():
                ap.error(f'invalid corrected point: {frame} {label}')
            corrections.setdefault(frame, {})[names.index(label)] = coord
    cap = cv2.VideoCapture(str(args.video))
    rows, previews = [], []
    selected = set(np.linspace(start, end, min(12, end-start+1), dtype=int))
    valid = np.ones(len(names), dtype=bool)
    previous = None
    try:
        if not cap.isOpened():
            raise ValueError('cannot open video')
        # Sequential advance avoids codec-dependent seek offsets.
        for _ in range(start-1):
            if not cap.grab():
                raise ValueError('start beyond end of video')
        for frame in range(start, end+1):
            ok, bgr = cap.read()
            if not ok:
                raise ValueError(f'cannot decode frame {frame}')
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            h, w = gray.shape
            size = np.array([w, h], dtype=np.float32)
            if previous is None:
                points = (uv*size).reshape(-1, 1, 2)
            elif valid.any():
                tracked, accepted = track(previous, gray, points[valid], w, h, args.fb_px)
                indices = np.flatnonzero(valid)
                points[indices] = tracked
                valid[indices] = accepted
            manual = list(names) if frame == start else []
            for i, coord in corrections.get(frame, {}).items():
                points[i, 0] = coord * size
                valid[i] = True
                manual.append(names[i])
            xy = points.reshape(-1, 2)
            coords = {name: (xy[i]/size).tolist() if valid[i] else None for i, name in enumerate(names)}
            relative = {name: ((xy[i]-xy[anchor])/size).tolist() if valid[i] and valid[anchor] else None
                        for i, name in enumerate(names) if i != anchor}
            rows.append(dict(frame=frame, points=coords, relative=relative, manually_marked=manual))
            if frame in selected:
                im = Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
                im.thumbnail((320, 200))
                tile = Image.new('RGB', (320, 220))
                tile.paste(im)
                draw = ImageDraw.Draw(tile)
                for i, name in enumerate(names):
                    if valid[i]:
                        x, y = np.array(coords[name])*im.size
                        color = 'yellow' if i == anchor else 'cyan'
                        draw.ellipse((x-3, y-3, x+3, y+3), outline=color, width=2)
                        draw.text((x+4, y), str(i+1), fill=color)
                draw.text((4, 201), f'F{frame}   visible tracks {valid.sum()}/{len(valid)}', fill='white')
                previews.append(tile)
            previous = gray
    finally:
        cap.release()
    args.output.mkdir(parents=True, exist_ok=False)
    sheet = Image.new('RGB', (min(3,len(previews))*320, math.ceil(len(previews)/3)*220))
    for i, tile in enumerate(previews):
        sheet.paste(tile, ((i%3)*320, (i//3)*220))
    sheet.save(args.output/'tracks.jpg')
    (args.output/'tracks.json').write_text(json.dumps(
        dict(anchor=cfg['anchor'], legend=names, size=[w,h], rows=rows), ensure_ascii=False), encoding='utf-8')


if __name__ == '__main__':
    main()

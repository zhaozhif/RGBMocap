"""Check frame-aligned support, travel and occlusion measurements (Python 3.9+)."""

import argparse
import json
import math
import sys
from pathlib import Path


class Invalid(ValueError):
    def __init__(self, check, message, frame=None):
        super().__init__(message)
        self.check = check
        self.frame = frame


def issue(check, frame, message):
    return {"check": check, "frame": frame, "message": message}


def numeric(value):
    if type(value) not in (float, int):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def series(event, group, name, valid):
    frames = event["frames"]
    values = event[group].get(name)
    key = group + "." + name
    if not isinstance(values, list):
        raise Invalid(key, "missing sample array", frames[0])
    if len(values) != len(frames):
        frame = frames[len(values)] if len(values) < len(frames) else frames[-1]
        raise Invalid(key, f"expected {len(frames)} samples, got {len(values)}", frame)
    for frame, value in zip(frames, values):
        if not valid(value):
            raise Invalid(key, "invalid or missing sample", frame)
    return values


def threshold(event, group, name, positive=False):
    value = event[group].get(name)
    if not numeric(value) or value < 0 or (positive and value == 0):
        raise Invalid(group + "." + name, "expected a finite valid threshold")
    return value


def vector(value, dims):
    return isinstance(value, list) and len(value) in dims and all(map(numeric, value))


def support(event, metrics, issues):
    mode = event["expected"].get("contact")
    if mode not in ("planted", "sliding", "uncertain"):
        raise Invalid("expected.contact", "expected planted, sliding or uncertain")
    ref = series(event, "expected", "background", lambda v: vector(v, (2,)))
    actual = series(event, "actual", "background", lambda v: vector(v, (2,)))
    bg_limit = threshold(event, "tolerance", "background")
    calibrated = "world" in event["expected"]
    if calibrated and mode != "sliding":
        raise Invalid("expected.world", "reference world travel applies to calibrated sliding contacts")
    world = []
    ref_world = []
    if mode == "planted" or calibrated or "world" in event["actual"]:
        world = series(event, "actual", "world", lambda v: vector(v, (2, 3)))
    if calibrated:
        ref_world = series(event, "expected", "world", lambda v: vector(v, (len(world[0]),)))
    world_limit = threshold(event, "tolerance", "world") if mode == "planted" or calibrated else None

    def displacement(sequence, i):
        return [v - start for v, start in zip(sequence[i], sequence[0])]

    def record(metric, check, value, frame, limit=None):
        if not numeric(value):
            raise Invalid(check, "non-finite derived measurement", frame)
        metrics[metric] = max(metrics.get(metric, 0), value)
        if limit is not None and value > limit:
            issues.append(issue(check, frame, f"{value:g} exceeds {limit:g}"))

    for i, frame in enumerate(event["frames"]):
        error = math.dist(displacement(actual, i), displacement(ref, i))
        record("max_background_error", "support.background", error, frame, bg_limit)
        if world:
            if len(world[i]) != len(world[0]):
                raise Invalid("actual.world", "world coordinate dimension changed", frame)
            drift = math.dist(world[i], world[0])
            record("max_world_drift", "support.world", drift, frame, world_limit if mode == "planted" else None)
            if calibrated:
                world_error = math.dist(displacement(world, i), displacement(ref_world, i))
                record("max_world_error", "support.world", world_error, frame, world_limit)


def travel(event, metrics, issues):
    progress = series(event, "actual", "progress", numeric)
    min_net = threshold(event, "expected", "min_net", positive=True)
    limit = threshold(event, "tolerance", "backtrack")
    peak = progress[0]
    worst = 0
    for frame, value in zip(event["frames"], progress):
        peak = max(peak, value)
        drawdown = peak - value
        if not numeric(drawdown):
            raise Invalid("travel.backtrack", "non-finite drawdown", frame)
        worst = max(worst, drawdown)
        if drawdown > limit:
            issues.append(issue("travel.backtrack", frame, f"{drawdown:g} exceeds {limit:g}"))
    net = progress[-1] - progress[0]
    if not numeric(net):
        raise Invalid("travel.net", "non-finite net progress", event["frames"][-1])
    metrics.update(max_backtrack=worst, net_progress=net)
    if net < min_net:
        issues.append(issue("travel.net", event["frames"][-1], f"{net:g} below {min_net:g}"))


def crossing(event, metrics, issues):
    def identity(value):
        return isinstance(value, str) and bool(value.strip())

    front = event["expected"].get("front")
    if not identity(front):
        raise Invalid("expected.front", "expected a foreground identity")
    gaps = series(event, "actual", "depth_gap", lambda v: v is None or numeric(v))
    pixels = series(event, "actual", "overlap_px", lambda v: type(v) is int and v >= 0)
    owners = series(event, "actual", "owner", lambda v: v is None or identity(v))
    limit = threshold(event, "tolerance", "depth")
    metrics.update(min_depth_gap=min((gap for gap, n in zip(gaps, pixels) if n and gap is not None), default=None), min_overlap_px=min(pixels))
    for frame, gap, overlap, owner in zip(event["frames"], gaps, pixels, owners):
        if overlap == 0:
            issues.append(issue("crossing.overlap", frame, "no shared screen pixel"))
            continue
        if gap is None or gap <= limit:
            issues.append(issue("crossing.depth", frame, f"{gap} must exceed {limit:g}"))
        if owner != front:
            issues.append(issue("crossing.owner", frame, f"expected {front!r}, observed {owner!r}"))


CHECKS = {"support": support, "travel": travel, "crossing": crossing}


def audit_event(event, seen):
    event = event if isinstance(event, dict) else {}
    name, kind = event.get("id"), event.get("kind")
    issues, metrics = [], {}
    try:
        if not isinstance(name, str) or not name.strip() or name in seen:
            raise Invalid("id", "expected a unique nonempty event id")
        seen.add(name)
        if not isinstance(kind, str) or kind not in CHECKS:
            raise Invalid("kind", "unknown relation kind")
        frames = event.get("frames")
        if not isinstance(frames, list) or not frames:
            raise Invalid("frames", "expected a nonempty frame array")
        for i, frame in enumerate(frames):
            if type(frame) is not int or frame < 1:
                raise Invalid("frames", f"invalid frame at sample {i}")
            if i and frame != frames[i - 1] + 1:
                raise Invalid("frames", "frames must be contiguous and ascending", frames[i - 1] + 1)
        if kind != "crossing" and len(frames) < 2:
            raise Invalid("frames", "at least two frames needed to measure motion", frames[0])
        for group in ("expected", "actual", "tolerance"):
            if not isinstance(event.get(group), dict):
                raise Invalid(group, "expected a measurement or configuration object", frames[0])
        CHECKS[kind](event, metrics, issues)
    except Invalid as exc:
        issues.append(issue(exc.check, exc.frame, str(exc)))
    return {"id": name if isinstance(name, str) else None, "kind": kind if isinstance(kind, str) else None,
            "passed": not issues, "issues": issues, "metrics": metrics}


def audit(data):
    events = data.get("events") if isinstance(data, dict) else None
    if not isinstance(events, list) or not events:
        return {"passed": False, "events": [], "issues": [issue("events", None, "expected nonempty events")]}
    seen = set()
    results = [audit_event(event, seen) for event in events]
    return {"passed": all(r["passed"] for r in results), "events": results, "issues": []}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        report = audit(json.loads(args.input.read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        report = {"passed": False, "events": [], "issues": [issue("input", None, str(exc))]}
    output = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    if args.output:
        args.output.write_text(output + "\n", encoding="utf-8")
    print(output)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())

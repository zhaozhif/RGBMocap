"""Fail-closed release entry for full-video basic whitebox reconstructions.

prepare: independently verify final files and build a canonical synchronized comparison.
release: repeat verification, require a review of those exact files, and package a new release.
The visual review is declared evidence, not machine-certified source similarity.
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from fractions import Fraction
from pathlib import Path



HERE = Path(__file__).resolve().parent
REQUIRED_VISUAL = ("composition_space", "camera", "head_body", "action", "occlusion", "lighting")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def run(argv, label, timeout=3600):
    try:
        result = subprocess.run(argv, text=True, encoding="utf-8", errors="replace",
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GateError(f"{label}: {exc}") from exc
    if result.returncode:
        raise GateError(f"{label} failed (exit {result.returncode}):\n{result.stdout[-4000:]}")
    return result.stdout


class GateError(Exception):
    pass


def path_from_manifest(base, value, label):
    if not isinstance(value, str) or not value.strip():
        raise GateError(f"{label} path is missing")
    path = Path(value)
    if not path.is_absolute():
        path = base / path
    path = path.resolve()
    if not path.is_file() or path.stat().st_size == 0:
        raise GateError(f"{label} missing or empty: {path}")
    return path


def probe(ffprobe, path):
    raw = run([ffprobe, "-v", "error", "-select_streams", "v:0", "-count_frames",
               "-show_entries", "stream=width,height,avg_frame_rate,r_frame_rate,nb_read_frames",
               "-of", "json", str(path)], f"probe {path}")
    streams = json.loads(raw).get("streams", [])
    if len(streams) != 1:
        raise GateError(f"no readable primary video stream: {path}")
    row = streams[0]
    try:
        count = int(row["nb_read_frames"])
        fps = Fraction(row["avg_frame_rate"])
        width, height = int(row["width"]), int(row["height"])
    except (ValueError, KeyError, ZeroDivisionError) as exc:
        raise GateError(f"unusable media timing: {path}: {exc}") from exc
    if count < 1 or width < 1 or height < 1 or fps <= 0:
        raise GateError(f"invalid video dimensions, count or frame rate: {path}")
    return {"frames": count, "fps": str(fps), "width": width, "height": height,
            "r_frame_rate": row.get("r_frame_rate")}


def check_frame_pts(ffprobe, path, info):
    raw = run([ffprobe, "-v", "error", "-select_streams", "v:0", "-show_frames",
               "-show_entries", "frame=best_effort_timestamp_time", "-of", "json", str(path)],
              f"frame timestamps {path}")
    rows = json.loads(raw).get("frames", [])
    if len(rows) != info["frames"]:
        raise GateError(f"frame timestamps incomplete: {path}")
    try:
        times = [float(row["best_effort_timestamp_time"]) for row in rows]
    except (ValueError, KeyError) as exc:
        raise GateError(f"frame timestamp missing: {path}") from exc
    step = 1 / float(Fraction(info["fps"]))
    tolerance = min(0.0015, step * 0.1)
    for index, (before, after) in enumerate(zip(times, times[1:]), start=1):
        if abs((after - before) - step) > tolerance:
            raise GateError(f"nonuniform video PTS near frame0 {index}: {path}")


def check_media(ffprobe, ffmpeg, source, render, crop):
    original = probe(ffprobe, source)
    whitebox = probe(ffprobe, render)
    if original["frames"] != whitebox["frames"]:
        raise GateError(f"frame mismatch: source {original['frames']}, render {whitebox['frames']}")
    if original["fps"] != whitebox["fps"]:
        raise GateError(f"frame-rate mismatch: source {original['fps']}, render {whitebox['fps']}")
    # VFR inputs need explicit PTS-based resampling, which this gate does not guess.
    if (Fraction(original["fps"]) != Fraction(original["r_frame_rate"])
            or Fraction(whitebox["fps"]) != Fraction(whitebox["r_frame_rate"])):
        raise GateError("variable/ambiguous frame rate; normalize with documented PTS mapping first")
    check_frame_pts(ffprobe, source, original)
    check_frame_pts(ffprobe, render, whitebox)
    for label, media in (("source", source), ("render", render)):
        run([ffmpeg, "-v", "error", "-xerror", "-i", str(media), "-f", "null", "-"],
            f"full decode {label}")
    if crop is not None:
        if (not isinstance(crop, list) or len(crop) != 4
                or any(not isinstance(v, int) for v in crop)):
            raise GateError("source_crop must be [x,y,width,height] integers")
        x, y, w, h = crop
        if x < 0 or y < 0 or w < 1 or h < 1 or x + w > original["width"] or y + h > original["height"]:
            raise GateError("source_crop falls outside source image")
    else:
        w, h = original["width"], original["height"]
    if abs(w / h - whitebox["width"] / whitebox["height"]) > 0.005:
        raise GateError("source and render aspect ratios differ; specify the exact source_crop")
    return original, whitebox


def validate_shots(dynamic, count):
    shots = dynamic.get("shots")
    if not isinstance(shots, list) or not shots:
        raise GateError("dynamic config has no shots")
    cursor = 0
    for index, shot in enumerate(shots):
        start, end = shot.get("start_frame0"), shot.get("end_frame0")
        if not isinstance(start, int) or not isinstance(end, int) or start != cursor or end <= start:
            raise GateError(f"shot {index} has a gap, overlap or invalid range")
        if "actors" not in shot or "collision_pairs" not in shot:
            raise GateError(f"shot {index} must explicitly declare actors and collision pairs")
        if shot["actors"] and not shot["collision_pairs"]:
            raise GateError(f"shot {index} has actors but no collision-pair coverage")
        cursor = end
    if cursor != count:
        raise GateError(f"shot audit ends at {cursor}, but video has {count} frames")
    return shots


def run_blender_audits(blender, blend, actor_config, dynamic_config, work, shots):
    actor_out = work / "actor_audit.json"
    dynamic_out = work / "dynamic_audit.json"
    for label, script, config, output in (
        ("standard actor", "audit_standard_actor.py", actor_config, actor_out),
        ("dynamic geometry", "audit_dynamic_blend.py", dynamic_config, dynamic_out),
    ):
        run([blender, "-b", str(blend), "--disable-autoexec", "--python-exit-code", "10",
             "--python", str(HERE / script), "--", "--config", str(config), "--out", str(output)],
            label)
    actor = read_json(actor_out)
    dynamic = read_json(dynamic_out)
    if actor.get("status") != "standard_model_contract_clear_visual_review_required":
        raise GateError("standard actor audit did not clear")
    inspected = dynamic.get("shots", [])
    if len(inspected) != len(shots):
        raise GateError("dynamic report shot count differs from configured shot count")
    for wanted, actual in zip(shots, inspected):
        if (actual.get("start_frame0") != wanted["start_frame0"]
                or actual.get("end_frame0") != wanted["end_frame0"]
                or actual.get("frames_checked") != wanted["end_frame0"] - wanted["start_frame0"]
                or actual.get("technical_status") not in (
                    "selected_checks_clear_visual_review_required",
                    "environment_only_visual_review_required")):
            raise GateError(f"dynamic audit incomplete/failed for {wanted.get('scene')}")
    return actor, dynamic


def sample_frames(shots):
    result = set()
    for shot in shots:
        start, end = shot["start_frame0"], shot["end_frame0"]
        result.update((start, (start + end - 1) // 2, end - 1))
        if end - start > 2:
            result.update((start + 1, end - 2))
    return sorted(result)


def make_comparison(ffmpeg, source, render, crop, render_info, count, work):
    out = work / "comparison_canonical.mp4"
    src_filter = "setpts=PTS-STARTPTS"
    if crop is not None:
        x, y, w, h = crop
        src_filter += f",crop={w}:{h}:{x}:{y}"
    src_filter += f",scale={render_info['width']}:{render_info['height']}:flags=lanczos,setsar=1"
    filter_graph = f"[0:v]{src_filter}[s];[1:v]setpts=PTS-STARTPTS,setsar=1[w];[s][w]vstack=inputs=2[v]"
    run([ffmpeg, "-y", "-v", "error", "-xerror", "-i", str(source), "-i", str(render),
         "-filter_complex", filter_graph, "-map", "[v]", "-frames:v", str(count),
         "-an", "-c:v", "libx264", "-preset", "fast", "-crf", "18", str(out)],
        "build canonical comparison")
    return out


def make_evidence_frames(ffmpeg, comparison, frames, work):
    folder = work / "comparison_frames"
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir()
    selection = "+".join(f"eq(n\\,{frame})" for frame in frames)
    run([ffmpeg, "-y", "-v", "error", "-xerror", "-i", str(comparison),
         "-vf", f"select={selection}", "-fps_mode", "vfr", str(folder / "sample_%04d.png")],
        "extract required comparison frames")
    files = sorted(folder.glob("sample_*.png"))
    if len(files) != len(frames):
        raise GateError(f"comparison evidence frame count {len(files)} != {len(frames)}")
    index = [{"frame0": frame, "path": str(path), "sha256": sha256(path)}
             for frame, path in zip(frames, files)]
    write_json(work / "comparison_frame_index.json", index)
    return index


def verify_render_identity(blender, ffmpeg, blend, render, dynamic_config, shots, work):
    try:
        from PIL import Image, ImageChops, ImageStat
    except ImportError as exc:
        raise GateError("Pillow is required for final .blend/video frame identity checks") from exc
    frames = sorted({point for shot in shots for point in (
        shot["start_frame0"], (shot["start_frame0"] + shot["end_frame0"] - 1) // 2,
        shot["end_frame0"] - 1)})
    sample_json = work / "identity_frames.json"
    write_json(sample_json, frames)
    from_blend = work / "rendered_from_blend"
    if from_blend.exists():
        shutil.rmtree(from_blend)
    run([blender, "-b", str(blend), "--disable-autoexec", "--python-exit-code", "10",
         "--python", str(HERE / "render_gate_samples.py"), "--",
         "--config", str(dynamic_config), "--frames", str(sample_json), "--out", str(from_blend)],
        "re-render final blend samples", timeout=7200)
    from_video = work / "decoded_render_samples"
    if from_video.exists():
        shutil.rmtree(from_video)
    from_video.mkdir()
    selection = "+".join(f"eq(n\\,{frame})" for frame in frames)
    run([ffmpeg, "-y", "-v", "error", "-xerror", "-i", str(render),
         "-vf", f"select={selection}", "-fps_mode", "vfr",
         str(from_video / "sample_%04d.png")], "decode rendered-video sample frames")
    video_files = sorted(from_video.glob("sample_*.png"))
    if len(video_files) != len(frames):
        raise GateError("video sample frame extraction incomplete")
    comparisons = []
    for frame0, video_file in zip(frames, video_files):
        blend_file = from_blend / f"frame_{frame0:06d}.png"
        if not blend_file.is_file():
            raise GateError(f"missing Blender rerender at frame0 {frame0}")
        with Image.open(blend_file) as first, Image.open(video_file) as second:
            if first.size != second.size:
                raise GateError(f"Blender/video frame size differs at frame0 {frame0}")
            diff = ImageChops.difference(first.convert("RGB"), second.convert("RGB"))
            mean_abs = sum(ImageStat.Stat(diff).mean) / 3
        comparisons.append({"frame0": frame0, "mean_absolute_rgb_8bit": round(mean_abs, 3)})
        if mean_abs > 12:
            raise GateError(f"final .blend does not match rendered video at frame0 {frame0}: "
                            f"mean absolute RGB difference {mean_abs:.2f}/255 > 12")
    write_json(work / "render_identity.json", comparisons)
    return comparisons


def validate_review(review, hashes, shots, required_frames):
    if not isinstance(review, dict) or review.get("asset_hashes") != hashes:
        raise GateError("visual review is missing or bound to different final files")
    rows = review.get("shots")
    if not isinstance(rows, list) or len(rows) != len(shots):
        raise GateError("visual review must cover each shot")
    for index, (shot, row) in enumerate(zip(shots, rows)):
        if row.get("start_frame0") != shot["start_frame0"] or row.get("end_frame0") != shot["end_frame0"]:
            raise GateError(f"visual review range mismatch at shot {index}")
        frames = row.get("frames_viewed")
        minimum = {f for f in required_frames if shot["start_frame0"] <= f < shot["end_frame0"]}
        if not isinstance(frames, list) or not all(isinstance(f, int) for f in frames) or not minimum.issubset(frames):
            raise GateError(f"visual review lacks required comparison frames at shot {index}")
        if any(f < shot["start_frame0"] or f >= shot["end_frame0"] for f in frames):
            raise GateError(f"visual review contains frame outside shot {index}")
        checks = row.get("checks", {})
        for key in REQUIRED_VISUAL:
            verdict = checks.get(key)
            if (not isinstance(verdict, dict) or verdict.get("status") != "pass"
                    or len(str(verdict.get("evidence", "")).strip()) < 12):
                raise GateError(f"visual {key} unverified/failed at shot {index}")
        if row.get("unresolved_problem_frames"):
            raise GateError(f"unresolved visual problem frames at shot {index}")
    if review.get("full_comparison_watched") is not True:
        raise GateError("complete comparison playback has not been declared")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", "release"))
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--release-dir", type=Path)
    parser.add_argument("--blender", default="blender")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    opts = parser.parse_args()
    manifest_path = opts.manifest.resolve()
    work = opts.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    report_path = work / "gate_report.json"
    report = {"status": "failed", "visual_verification": "not_machine_certified", "errors": []}
    try:
        manifest = read_json(manifest_path)
        base = manifest_path.parent
        paths = {key: path_from_manifest(base, manifest.get(key), key)
                 for key in ("source", "blend", "render", "actor_config", "dynamic_config", "stage1_manifest")}
        original, whitebox = check_media(opts.ffprobe, opts.ffmpeg,
                                          paths["source"], paths["render"], manifest.get("source_crop"))
        shots = validate_shots(read_json(paths["dynamic_config"]), original["frames"])
        actor_spec = read_json(paths["actor_config"])
        audited_scenes = actor_spec.get("scenes")
        if (not isinstance(audited_scenes, list) or not audited_scenes
                or not {shot["scene"] for shot in shots}.issubset(set(audited_scenes))):
            raise GateError("actor audit scene list must include every rendered shot scene")
        if len({a.get("id") for a in actor_spec.get("actors", [])}) != len(actor_spec.get("actors", [])):
            raise GateError("actor audit has duplicate actor IDs")
        stage1_spec = read_json(paths["stage1_manifest"])
        if stage1_spec.get("frame_count") != original["frames"]:
            raise GateError("stage 1 frame count differs from actual source")
        if Fraction(str(stage1_spec.get("fps", 0))) != Fraction(original["fps"]):
            raise GateError("stage 1 frame rate differs from actual source")
        stage1_ranges = [(s.get("start"), s.get("end")) for s in stage1_spec.get("shots", [])]
        dynamic_ranges = [(s["start_frame0"], s["end_frame0"]) for s in shots]
        if stage1_ranges != dynamic_ranges:
            raise GateError("stage 1 shot ranges differ from final dynamic scenes")
        stage1_out = work / "stage1_audit.json"
        run([sys.executable, str(HERE / "check_stage1.py"), str(paths["stage1_manifest"]),
             "--out", str(stage1_out)], "stage 1 analysis")
        if read_json(stage1_out).get("technical_status") != "pass":
            raise GateError("stage 1 audit did not pass")
        run_blender_audits(opts.blender, paths["blend"], paths["actor_config"],
                           paths["dynamic_config"], work, shots)
        identity = verify_render_identity(opts.blender, opts.ffmpeg, paths["blend"],
                                          paths["render"], paths["dynamic_config"], shots, work)
        comparison = make_comparison(opts.ffmpeg, paths["source"], paths["render"],
                                     manifest.get("source_crop"), whitebox,
                                     original["frames"], work)
        compare_info = probe(opts.ffprobe, comparison)
        if (compare_info["frames"] != original["frames"]
                or compare_info["width"] != whitebox["width"]
                or compare_info["height"] != whitebox["height"] * 2):
            raise GateError("canonical comparison dimensions or frame count failed")
        run([opts.ffmpeg, "-v", "error", "-xerror", "-i", str(comparison),
             "-f", "null", "-"], "full decode canonical comparison")
        hashes = {key: sha256(path) for key, path in paths.items()}
        for key, relative in read_json(paths["stage1_manifest"]).get("files", {}).items():
            evidence_path = path_from_manifest(paths["stage1_manifest"].parent,
                                               relative, f"stage1 file {key}")
            hashes[f"stage1/{key}"] = sha256(evidence_path)
        for name in ("release_gate.py", "render_gate_samples.py", "audit_standard_actor.py",
                     "audit_dynamic_blend.py", "check_stage1.py"):
            hashes[f"gate_code/{name}"] = sha256(HERE / name)
        hashes["standard_model/limbed"] = sha256(HERE.parent / "assets" / "models" / "limbed.blend")
        hashes["standard_model/segmented"] = sha256(HERE.parent / "assets" / "models" / "segmented.blend")
        hashes["comparison"] = sha256(comparison)
        required = sample_frames(shots)
        evidence_index = make_evidence_frames(opts.ffmpeg, comparison, required, work)
        report.update(status="technical_checks_clear_visual_review_required",
                      files={key: str(path) for key, path in paths.items()},
                      hashes=hashes, source_media=original, render_media=whitebox,
                      required_visual_frames=required, evidence_frames=evidence_index,
                      render_identity=identity, errors=[])
        if opts.mode == "prepare":
            template = {
                "asset_hashes": hashes, "full_comparison_watched": False,
                "shots": [{"start_frame0": s["start_frame0"], "end_frame0": s["end_frame0"],
                           "frames_viewed": [], "unresolved_problem_frames": [],
                           "checks": {key: {"status": "pending", "evidence": ""}
                                      for key in REQUIRED_VISUAL}} for s in shots],
            }
            write_json(work / "visual_review_template.json", template)
        else:
            if opts.release_dir is None:
                raise GateError("--release-dir is required for release mode")
            release_dir = opts.release_dir.resolve()
            if release_dir.exists():
                raise GateError(f"release directory already exists: {release_dir}")
            review_path = path_from_manifest(base, manifest.get("visual_review"), "visual_review")
            validate_review(read_json(review_path), hashes, shots, required)
            report["status"] = "released_with_declared_visual_review"
            report["visual_verification"] = "review_declaration_and_frame_coverage_checked; visual accuracy not machine certified"
            release_dir.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="whitebox-release-", dir=release_dir.parent) as temp:
                stage = Path(temp) / "package"
                stage.mkdir()
                for key in ("blend", "render"):
                    shutil.copy2(paths[key], stage / paths[key].name)
                shutil.copy2(comparison, stage / "comparison_canonical.mp4")
                shutil.copytree(work / "comparison_frames", stage / "comparison_frames")
                shutil.copy2(work / "comparison_frame_index.json", stage / "comparison_frame_index.json")
                shutil.copy2(work / "render_identity.json", stage / "render_identity.json")
                shutil.copy2(review_path, stage / "visual_review.json")
                write_json(stage / "gate_report.json", report)
                stage.rename(release_dir)
        write_json(report_path, report)
        print(json.dumps({"status": report["status"], "report": str(report_path)}, ensure_ascii=False))
        return 0
    except (GateError, OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        report["errors"].append(str(exc))
        write_json(report_path, report)
        print(json.dumps({"status": "failed", "errors": report["errors"],
                          "report": str(report_path)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

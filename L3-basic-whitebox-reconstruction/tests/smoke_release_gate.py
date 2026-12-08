"""End-to-end release-gate smoke test with a three-frame synthetic clip.

Run from the installed skill directory: python tests/smoke_release_gate.py --blender <Blender executable>
"""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


SKILL = Path(__file__).resolve().parents[1]
GATE = SKILL / "scripts" / "release_gate.py"
ASSET = SKILL / "assets" / "models" / "limbed.blend"
STEM = "Scene_02_Limbed"
PARTS = ("Torso", "ChestFront", "Head", "HeadFront", "LeftArm", "LeftForeArm",
         "LeftUpLeg", "LeftLeg", "RightArm", "RightForeArm", "RightUpLeg", "RightLeg")


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")


def call(argv, must_pass=True):
    result = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace", check=False)
    if (result.returncode == 0) != must_pass:
        raise AssertionError(f"command exit {result.returncode}: {' '.join(map(str, argv))}\n{result.stdout[-5000:]}")
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--blender", default="blender")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory(prefix="whitebox-gate-smoke-") as tmp:
        root = Path(tmp)
        source, render, blend = root / "source.mp4", root / "render.mp4", root / "candidate.blend"
        call(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
              "color=c=red:s=160x90:r=3:d=1", "-c:v", "libx264", "-pix_fmt",
              "yuv420p", str(source)])
        shutil.copy2(ASSET, blend)
        call([args.blender, "-b", str(blend), "--python-exit-code", "10", "--python-expr",
              "import bpy\ns = bpy.context.scene\n"
              "try:\n    s.render.engine = 'BLENDER_EEVEE'\n"
              "except TypeError:\n    s.render.engine = 'BLENDER_EEVEE_NEXT'\n"
              "s.render.resolution_x = 160\ns.render.resolution_y = 90\n"
              "s.render.resolution_percentage = 100\ns.eevee.taa_render_samples = 8\n"
              "bpy.ops.wm.save_as_mainfile(filepath=bpy.data.filepath)"])
        actor_path = root / "actors.json"
        write(actor_path, {"template": "limbed", "scenes": ["Scene"], "actors": [{
            "id": "A", "collection": STEM, "prefix": STEM}]})
        dynamic_path = root / "dynamic.json"
        write(dynamic_path, {"shots": [{
            "scene": "Scene", "start_frame0": 0, "end_frame0": 3, "actors": [{
                "id": "A", "root": STEM + "_Rig", "head": STEM + "_Head",
                "body": STEM + "_Torso",
                "meshes": {"names": [STEM + "_" + part for part in PARTS]},
                "required_parts": {role: {"names": [STEM + "_" + role]}
                                   for role in ("LeftArm", "LeftForeArm", "RightArm", "RightForeArm")},
                "rigid_meshes": {"names": [STEM + "_" + role for role in
                                          ("LeftArm", "LeftForeArm", "RightArm", "RightForeArm")]}}],
            "collision_pairs": [{"id": "head_to_leg",
                                 "left": {"names": [STEM + "_Head"]},
                                 "right": {"names": [STEM + "_LeftLeg"]}}]}]})
        frames_json = root / "render_frames.json"
        write(frames_json, [0, 1, 2])
        render_folder = root / "blender_frames"
        call([args.blender, "-b", str(blend), "--disable-autoexec", "--python-exit-code", "10",
              "--python", str(SKILL / "scripts" / "render_gate_samples.py"), "--",
              "--config", str(dynamic_path), "--frames", str(frames_json),
              "--out", str(render_folder)])
        call(["ffmpeg", "-y", "-v", "error", "-framerate", "3", "-i",
              str(render_folder / "frame_%06d.png"), "-c:v", "libx264", "-crf", "18",
              "-pix_fmt", "yuv420p", str(render)])
        frames = list(range(3))
        write(root / "cameras.json", {"frames": [{"frame0": f, "shot_id": "S01",
              "position": [0, 0, 0], "rotation_wxyz": [1, 0, 0, 0], "lens_mm": 40}
              for f in frames]})
        write(root / "controls.json", {"frames": [{"frame0": f, "actors": [{
              "source": "observed", "occluded_or_insufficient": False,
              "parts": {part: {"rotation_world_wxyz": [1, 0, 0, 0]}
                        for part in ("head", "chest")}}]} for f in frames]})
        write(root / "media_pts.json", {"frames": [{"best_effort_timestamp_time": str(f / 3)}
                                               for f in frames]})
        write(root / "errors_S01.json", [{"frame0": f, "split": "heldout_time",
                                          "error_px": 0} for f in frames])
        write(root / "structure_errors.json", [{"shot_id": "S01", "split": "heldout_time",
                  "frame0": f, "error_px": 0} for f in frames])
        write(root / "orientation_holdout.json", {"frames": [{
            "frame0": 1, "head_category_compatible": True,
            "chest_category_compatible": True}]})
        stage_path = root / "stage1.json"
        write(stage_path, {"frame_count": 3, "fps": 3, "shots": [{"id": "S01", "start": 0, "end": 3}],
            "files": {"cameras": "cameras.json", "controls": "controls.json",
                      "media_pts": "media_pts.json", "errors_S01": "errors_S01.json",
                      "structure_errors": "structure_errors.json",
                      "orientation_holdout": "orientation_holdout.json"},
            "camera_thresholds": {"p95_px": 1, "max_px": 1},
            "structure_thresholds": {"p95_px": 1, "max_px": 1},
            "camera_visual_review": {"frames": [1], "status": "reviewed_ok"},
            "orientation_visual_review": {"frames": [1], "status": "reviewed_ok"},
            "composition_visual_review": {"frames": [1], "status": "reviewed_ok"}})
        manifest_path, review_path = root / "gate.json", root / "review.json"
        write(manifest_path, {"source": str(source), "blend": str(blend), "render": str(render),
              "actor_config": str(actor_path), "dynamic_config": str(dynamic_path),
              "stage1_manifest": str(stage_path), "visual_review": str(review_path)})
        command = [sys.executable, str(GATE)]
        common = ["--manifest", str(manifest_path), "--work", str(root / "gate_work"),
                  "--blender", args.blender]
        call(command + ["prepare"] + common)
        work = root / "gate_work"
        prepared = json.loads((work / "gate_report.json").read_text(encoding="utf-8"))
        assert prepared["status"] == "technical_checks_clear_visual_review_required"
        assert len(prepared["evidence_frames"]) == 3
        # No self-declared visual review means no final release.
        release = root / "released"
        call(command + ["release"] + common + ["--release-dir", str(release)], must_pass=False)
        assert not release.exists()
        review = json.loads((work / "visual_review_template.json").read_text(encoding="utf-8"))
        review["full_comparison_watched"] = True
        review["shots"][0]["frames_viewed"] = [0, 1, 2]
        for check in review["shots"][0]["checks"].values():
            check.update(status="pass", evidence="Synthetic smoke-test comparison checked.")
        write(review_path, review)
        call(command + ["release"] + common + ["--release-dir", str(release)])
        assert (release / "candidate.blend").is_file()
        assert (release / "render.mp4").is_file()
        assert (release / "comparison_canonical.mp4").is_file()
        assert json.loads((release / "gate_report.json").read_text(encoding="utf-8"))["status"] == "released_with_declared_visual_review"
        # Any edit to the final render invalidates its old visual review hash.
        render.write_bytes(render.read_bytes() + b"changed")
        call(command + ["release"] + common + ["--release-dir", str(root / "released2")], must_pass=False)
        assert not (root / "released2").exists()
        call(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
              "color=c=blue:s=160x90:r=3:d=1", "-c:v", "libx264", "-pix_fmt",
              "yuv420p", str(render)])
        call(command + ["prepare"] + common, must_pass=False)
        assert json.loads((work / "gate_report.json").read_text(encoding="utf-8"))["status"] == "failed"
        bad_blend = root / "extra_joint.blend"
        call([args.blender, "-b", str(blend), "--python-exit-code", "10", "--python-expr",
              "import bpy;bpy.ops.mesh.primitive_uv_sphere_add();o=bpy.context.object;"
              "o.name='Added_Shoulder_Ball';bpy.data.collections['Scene_02_Limbed'].objects.link(o);"
              f"bpy.ops.wm.save_as_mainfile(filepath=r'{bad_blend}')"])
        bad_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        bad_manifest["blend"] = str(bad_blend)
        write(manifest_path, bad_manifest)
        call(command + ["prepare"] + common, must_pass=False)
        errors = json.loads((work / "gate_report.json").read_text(encoding="utf-8"))["errors"]
        assert any("standard actor" in error for error in errors), errors
        print("release gate smoke: pass, including review, wrong-video and extra-joint rejection")


if __name__ == "__main__":
    main()

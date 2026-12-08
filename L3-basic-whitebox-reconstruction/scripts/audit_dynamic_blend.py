"""Audit evaluated Blender animation for jumps, render toggles, and mesh intersections.

Run with Blender in background mode on an existing .blend:
  blender -b scene.blend --python audit_dynamic_blend.py -- --config audit.json --out audit-result.json

The JSON report locates technical problems; it never grants visual/source-match approval.
All frame ranges in config and report are half-open source frame0 intervals.
"""

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils.bvhtree import BVHTree


def select_objects(scene, selector):
    names = selector.get("names", [])
    prefixes = selector.get("prefixes", [])
    found = [ob for ob in scene.objects
             if ob.name in names or any(ob.name.startswith(p) for p in prefixes)]
    missing = [name for name in names if name not in scene.objects]
    if missing or not found:
        raise ValueError(f"selector {selector}: missing names {missing}; matches {len(found)}")
    return found


def mesh_tree(ob, depsgraph):
    evaluated = ob.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        if mesh is None or not mesh.polygons:
            return None
        vertices = [evaluated.matrix_world @ v.co for v in mesh.vertices]
        polygons = [tuple(p.vertices) for p in mesh.polygons]
        return BVHTree.FromPolygons(vertices, polygons, epsilon=0.0001)
    finally:
        evaluated.to_mesh_clear()


def world_edge_lengths(ob, depsgraph):
    """Lengths stay constant for a rigid segment, regardless of its rotation."""
    evaluated = ob.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        points = [evaluated.matrix_world @ v.co for v in mesh.vertices]
        return [(points[e.vertices[0]] - points[e.vertices[1]]).length for e in mesh.edges]
    finally:
        evaluated.to_mesh_clear()


def angle_deg(a, b):
    return math.degrees(a.rotation_difference(b).angle)


def top_steps(rows, field, count=10):
    return sorted(({"frame0": row["frame0"], "value": row[field]}
                   for row in rows if row[field] is not None),
                  key=lambda item: item["value"], reverse=True)[:count]


def audit_shot(spec):
    scene = bpy.data.scenes[spec["scene"]]
    if bpy.context.window:
        bpy.context.window.scene = scene
    camera = scene.camera
    if camera is None:
        raise ValueError(f"{scene.name}: no active camera")
    start, end = spec["start_frame0"], spec["end_frame0"]
    offset = spec.get("blender_frame_offset", 1)
    if not isinstance(start, int) or not isinstance(end, int) or start >= end:
        raise ValueError("invalid half-open frame0 range")

    actors = {}
    for item in spec.get("actors", []):
        ident = item["id"]
        required_parts = {part: [ob.name for ob in select_objects(scene, selector)]
                          for part, selector in item.get("required_parts", {}).items()}
        rigid_meshes = ([ob for ob in select_objects(scene, item["rigid_meshes"])
                         if ob.type == "MESH"] if "rigid_meshes" in item else [])
        actors[ident] = {
            "root": scene.objects[item["root"]],
            "head": scene.objects[item["head"]],
            "body": scene.objects[item.get("body", item["root"])],
            "meshes": select_objects(scene, item["meshes"]),
            "frames": [], "visibility_changes": [], "prior": None,
            "required_parts": required_parts,
            "rigid_meshes": rigid_meshes, "rigid_baseline": {},
            "deformation_frames": [], "rigid_tolerance": item.get("rigid_tolerance", 0.01),
            "limb_bones": item.get("limb_bones", [
                "Character1_LeftArm", "Character1_LeftForeArm",
                "Character1_RightArm", "Character1_RightForeArm",
                "Character1_LeftUpLeg", "Character1_LeftLeg",
                "Character1_RightUpLeg", "Character1_RightLeg",
                "Character1_Spine2", "Character1_Head",
            ]),
            "prior_limb_quats": None,
            "limb_steps": [],
            "min_limb_deg_mean": item.get("min_limb_deg_mean", None),
        }
    listed_roots = {item["root"] for item in spec["actors"]}
    unlisted_rigs = [ob.name for ob in scene.objects
                     if ob.type == "ARMATURE" and not ob.hide_render and ob.name not in listed_roots]
    if unlisted_rigs:
        raise ValueError(f"unlisted visible character rigs in {scene.name}: {unlisted_rigs}")

    pairs = []
    for item in spec.get("collision_pairs", []):
        left = [ob for ob in select_objects(scene, item["left"]) if ob.type == "MESH"]
        right = [ob for ob in select_objects(scene, item["right"]) if ob.type == "MESH"]
        if not left or not right:
            raise ValueError(f"{item['id']}: collision selectors must contain meshes")
        pairs.append({"id": item["id"], "left": left, "right": right,
                      "hit_frames": [], "active_frame_count": 0})
    if actors and not pairs:
        raise ValueError("a shot with actors requires at least one collision pair")

    width = scene.render.resolution_x * scene.render.resolution_percentage / 100
    height = scene.render.resolution_y * scene.render.resolution_percentage / 100
    watched_meshes = set(ob for pair in pairs for side in ("left", "right") for ob in pair[side])
    for actor in actors.values():
        watched_meshes.update(actor["meshes"])

    for frame0 in range(start, end):
        scene.frame_set(frame0 + offset)
        depsgraph = bpy.context.evaluated_depsgraph_get()
        depsgraph.update()
        trees = {}
        for ob in watched_meshes:
            if ob.type == "MESH" and not ob.hide_render:
                trees[ob.name] = mesh_tree(ob, depsgraph)

        for actor in actors.values():
            root = actor["root"]
            head = actor["head"]
            body = actor["body"]
            point = head.matrix_world.translation.copy()
            uv = world_to_camera_view(scene, camera, point)
            current = {
                "root": root.matrix_world.translation.copy(),
                "uv": (uv.x * width, (1 - uv.y) * height),
                "body_rotation": body.matrix_world.to_quaternion(),
                "head_rotation": head.matrix_world.to_quaternion(),
                "body_visible": not body.hide_render,
                "head_visible": not head.hide_render,
                "visible": {ob.name: not ob.hide_render for ob in actor["meshes"]},
            }
            prior = actor["prior"]
            row = {"frame0": frame0, "root_world_step": None,
                   "head_screen_px_step": None, "body_deg_step": None,
                   "head_deg_step": None}
            if prior is not None:
                row.update({
                    "root_world_step": (current["root"] - prior["root"]).length,
                    "head_screen_px_step": (math.dist(current["uv"], prior["uv"])
                                            if current["head_visible"] and prior["head_visible"]
                                            else None),
                    "body_deg_step": (angle_deg(prior["body_rotation"], current["body_rotation"])
                                      if current["body_visible"] and prior["body_visible"]
                                      else None),
                    "head_deg_step": (angle_deg(prior["head_rotation"], current["head_rotation"])
                                      if current["head_visible"] and prior["head_visible"]
                                      else None),
                })
                for name, visible in current["visible"].items():
                    if visible != prior["visible"][name]:
                        actor["visibility_changes"].append({
                            "frame0": frame0, "object": name, "visible": visible})
            actor["frames"].append(row)
            actor["prior"] = current
            if root.type == "ARMATURE":
                eval_rig = root.evaluated_get(depsgraph)
                cur_quats = {
                    bname: eval_rig.pose.bones[bname].matrix.to_quaternion()
                    for bname in actor["limb_bones"]
                    if bname in eval_rig.pose.bones
                }
                if actor["prior_limb_quats"] is not None and cur_quats:
                    diffs = [
                        angle_deg(actor["prior_limb_quats"][k], cur_quats[k])
                        for k in cur_quats if k in actor["prior_limb_quats"]
                    ]
                    if diffs:
                        actor["limb_steps"].append({
                            "frame0": frame0,
                            "mean_deg": sum(diffs) / len(diffs),
                            "max_deg": max(diffs),
                        })
                actor["prior_limb_quats"] = cur_quats
            for ob in actor["rigid_meshes"]:
                lengths = world_edge_lengths(ob, depsgraph)
                baseline = actor["rigid_baseline"].setdefault(ob.name, lengths)
                if len(lengths) != len(baseline):
                    actor["deformation_frames"].append({
                        "frame0": frame0, "object": ob.name, "problem": "edge_count_changed"})
                    continue
                maximum = max((abs(now - first) / first for now, first in zip(lengths, baseline)
                               if first > 1e-8), default=0.0)
                if maximum > actor["rigid_tolerance"]:
                    actor["deformation_frames"].append({
                        "frame0": frame0, "object": ob.name,
                        "max_relative_edge_change": maximum})

        for pair in pairs:
            hits = []
            if any(trees.get(ob.name) is not None for ob in pair["left"]) and any(
                    trees.get(ob.name) is not None for ob in pair["right"]):
                pair["active_frame_count"] += 1
            for left in pair["left"]:
                tree_left = trees.get(left.name)
                if tree_left is None:
                    continue
                for right in pair["right"]:
                    if left == right:
                        continue
                    tree_right = trees.get(right.name)
                    if tree_right is None:
                        continue
                    count = len(tree_left.overlap(tree_right))
                    if count:
                        hits.append({"left": left.name, "right": right.name,
                                     "triangle_pairs": count})
            if hits:
                pair["hit_frames"].append({"frame0": frame0, "objects": hits,
                                           "total_triangle_pairs": sum(h["triangle_pairs"] for h in hits)})

    actor_results = {}
    frozen_actors = []
    for ident, actor in actors.items():
        rows = actor["frames"]
        lsteps = actor["limb_steps"]
        mean_limb = (sum(s["mean_deg"] for s in lsteps) / len(lsteps)) if lsteps else None
        max_limb = max((s["max_deg"] for s in lsteps), default=None)
        longest_freeze = cur_freeze = 0
        for s in lsteps:
            if s["max_deg"] < 0.05:
                cur_freeze += 1
                longest_freeze = max(longest_freeze, cur_freeze)
            else:
                cur_freeze = 0
        is_frozen = (
            actor["min_limb_deg_mean"] is not None
            and mean_limb is not None
            and mean_limb < float(actor["min_limb_deg_mean"])
        )
        if is_frozen:
            frozen_actors.append(ident)
        actor_results[ident] = {
            "worst_steps": {field: top_steps(rows, field) for field in
                            ("root_world_step", "head_screen_px_step",
                             "body_deg_step", "head_deg_step")},
            "limb_motion_summary": {
                "samples": len(lsteps),
                "mean_deg_per_frame": round(mean_limb, 4) if mean_limb is not None else None,
                "max_deg_per_frame": round(max_limb, 4) if max_limb is not None else None,
                "longest_static_run_frames": longest_freeze,
                "frozen_flagged": is_frozen,
            },
            "visibility_changes": actor["visibility_changes"],
            "required_parts_found": actor["required_parts"],
            "rigid_meshes_checked": [ob.name for ob in actor["rigid_meshes"]],
            "deformation_frames": actor["deformation_frames"],
            "per_frame_steps": rows,
        }
    pair_results = {}
    for pair in pairs:
        frames = pair["hit_frames"]
        pair_results[pair["id"]] = {
            "active_frame_count": pair["active_frame_count"],
            "collision_frame_count": len(frames),
            "hit_frames": frames,
            "worst_frame": max(frames, key=lambda x: x["total_triangle_pairs"]) if frames else None,
        }
    return {
        "scene": scene.name, "start_frame0": start, "end_frame0": end,
        "frames_checked": end - start, "camera": camera.name,
        "render_size_px": [width, height], "actors": actor_results,
        "collision_pairs": pair_results,
        "technical_status": (
            "environment_only_visual_review_required" if not actors and not pairs
            else "incomplete_pair_coverage" if any(p["active_frame_count"] == 0 for p in pairs)
            else "motion_frozen_detected" if frozen_actors
            else "collision_or_deformation_detected"
            if any(p["hit_frames"] for p in pairs)
            or any(a["deformation_frames"] for a in actors.values())
            else "selected_checks_clear_visual_review_required"),
        "limits": "No universal motion threshold: compare step outliers to source motion at the same frames.",
        "caveat": "BVH surface overlap can miss full containment; inspect final renders and source comparison.",
    }


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args(argv)
    config = json.loads(args.config.read_text(encoding="utf-8-sig"))
    result = {"source_blend": bpy.data.filepath,
              "shots": [audit_shot(shot) for shot in config["shots"]],
              "visual_approval": "not_granted_by_script"}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    for shot in result["shots"]:
        print("AUDIT_DYNAMIC", shot["scene"], shot["frames_checked"],
              shot["technical_status"],
              {key: value["collision_frame_count"]
               for key, value in shot["collision_pairs"].items()}, flush=True)
    if any(s["technical_status"] in ("collision_or_deformation_detected", "incomplete_pair_coverage", "motion_frozen_detected")
           for s in result["shots"]):
        raise SystemExit(2)


if __name__ == "__main__":
    main()

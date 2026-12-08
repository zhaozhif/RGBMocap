"""Check final Blender actors against the packaged, unmodified whitebox asset.

Run inside Blender: blender -b final.blend --python audit_standard_actor.py --
    --config actor_contract.json --out actor_contract_result.json
"""

import argparse
import json
import math
import sys
from pathlib import Path

import bpy

GEOMETRY_TYPES = {"MESH", "CURVE", "CURVES", "SURFACE", "META", "FONT", "GREASEPENCIL", "POINTCLOUD", "VOLUME"}


def args_after_separator():
    raw = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    return parser.parse_args(raw)


def color(material):
    if material is None:
        return None
    if material.use_nodes:
        for node in material.node_tree.nodes:
            if node.type == "BSDF_PRINCIPLED":
                return tuple(float(v) for v in node.inputs["Base Color"].default_value)
    return tuple(float(v) for v in material.diffuse_color)


def same_numbers(a, b, tolerance=1e-4):
    return len(a) == len(b) and all(abs(float(x) - float(y)) <= tolerance for x, y in zip(a, b))


def mesh_matches(actual, standard):
    a, b = actual.data, standard.data
    if len(a.vertices) != len(b.vertices) or len(a.polygons) != len(b.polygons):
        return False
    if any(not same_numbers(av.co, bv.co) for av, bv in zip(a.vertices, b.vertices)):
        return False
    if not (same_numbers(actual.scale, standard.scale)
            and same_numbers(actual.location, standard.location)
            and same_numbers(actual.rotation_euler, standard.rotation_euler)):
        return False
    am = [(mod.type, bool(mod.show_render)) for mod in actual.modifiers]
    bm = [(mod.type, bool(mod.show_render)) for mod in standard.modifiers]
    return am == bm


def rig_matches(actual, standard):
    a = {bone.name: bone for bone in actual.data.bones}
    b = {bone.name: bone for bone in standard.data.bones}
    if a.keys() != b.keys():
        return False
    return all(
        same_numbers(a[name].head_local, bone.head_local)
        and same_numbers(a[name].tail_local, bone.tail_local)
        and (a[name].parent.name if a[name].parent else None)
        == (bone.parent.name if bone.parent else None)
        for name, bone in b.items()
    )


def belongs_to_rig(obj, rig):
    parent = obj.parent
    while parent is not None:
        if parent == rig:
            return True
        parent = parent.parent
    return any(mod.type == "ARMATURE" and mod.object == rig for mod in obj.modifiers)


def disabled_for_render(obj):
    if not obj.hide_render:
        return False
    animation = obj.animation_data
    return animation is None or not (animation.action or animation.nla_tracks or animation.drivers)


def main():
    opts = args_after_separator()
    config = json.loads(opts.config.read_text(encoding="utf-8"))
    variant = config.get("template", "limbed")
    if variant not in {"limbed", "segmented"}:
        raise ValueError("template must be limbed or segmented")
    stem = "Scene_02_Limbed" if variant == "limbed" else "Scene_01_Segmented"
    asset = Path(__file__).resolve().parents[1] / "assets" / "models" / (variant + ".blend")

    # Load baseline datablocks without linking them into the rendered scene.
    with bpy.data.libraries.load(str(asset), link=False) as (source, loaded):
        baseline_names = tuple(name for name in source.objects if name.startswith(stem + "_"))
        loaded.objects = list(baseline_names)
    baseline = dict(zip(baseline_names, loaded.objects))
    template_parts = {name.removeprefix(stem + "_"): obj for name, obj in baseline.items() if obj.type == "MESH"}
    standard_rig = baseline.get(stem + "_Rig")
    if not template_parts or standard_rig is None:
        raise RuntimeError("packaged model is missing its expected objects")

    actors = config.get("actors")
    if not isinstance(actors, list) or not actors:
        raise ValueError("config must list every final actor")
    issues = []
    body_colors = {}
    listed_rigs = {actor.get("rig", actor.get("prefix", "") + "_Rig") for actor in actors}
    audit_scenes = config.get("scenes") or [scene.name for scene in bpy.data.scenes]
    for scene_name in audit_scenes:
        scene = bpy.data.scenes.get(scene_name)
        if scene is None:
            issues.append(["<scene>", "configured render scene missing", scene_name])
            continue
        for obj in scene.objects:
            if obj.type == "ARMATURE" and not obj.hide_render and obj.name not in listed_rigs:
                issues.append(["<scene>", "unlisted render armature", scene_name, obj.name])
    for actor in actors:
        actor_id = actor.get("id", "<missing id>")
        collection = bpy.data.collections.get(actor.get("collection", ""))
        prefix = actor.get("prefix", "")
        rig = bpy.data.objects.get(actor.get("rig", prefix + "_Rig"))
        mapped = actor.get("parts") or {role: prefix + "_" + role for role in template_parts}
        if collection is None:
            issues.append([actor_id, "actor collection missing"])
            continue
        if rig is None or rig.type != "ARMATURE" or rig.name not in collection.all_objects:
            issues.append([actor_id, "rig missing from actor collection"])
        elif not rig_matches(rig, standard_rig):
            issues.append([actor_id, "rest rig differs from standard asset"])
        if set(mapped) != set(template_parts):
            issues.append([actor_id, "part mapping incomplete or contains unknown roles",
                           sorted(set(template_parts) - set(mapped)), sorted(set(mapped) - set(template_parts))])
        permitted = set(mapped.values())
        in_collection = {obj.name for obj in collection.all_objects if obj.type in GEOMETRY_TYPES}
        for obj in bpy.data.objects:
            if obj.type not in GEOMETRY_TYPES or not obj.users_collection or obj.name in in_collection:
                continue
            bound_to_actor = rig is not None and belongs_to_rig(obj, rig)
            if bound_to_actor or (prefix and obj.name.startswith(prefix + "_")):
                issues.append([actor_id, "actor mesh outside dedicated collection", obj.name])
        for extra in sorted(in_collection - permitted):
            issues.append([actor_id, "extra actor mesh", extra])
        body_rgba = None
        for role, standard in template_parts.items():
            obj = bpy.data.objects.get(mapped.get(role, ""))
            if obj is None or obj.type != "MESH" or obj.name not in in_collection:
                issues.append([actor_id, "required part missing from actor collection", role])
                continue
            if disabled_for_render(obj):
                issues.append([actor_id, "required part statically disabled for render", role])
            if not mesh_matches(obj, standard):
                issues.append([actor_id, "part geometry, local transform or modifiers differ from standard", role])
            if len(obj.data.materials) != 1:
                issues.append([actor_id, "part must have exactly one material", role])
            for modifier in obj.modifiers:
                if modifier.type == "ARMATURE" and modifier.object != rig:
                    issues.append([actor_id, "part armature modifier points to wrong rig", role])
            mat = obj.data.materials[0] if obj.data.materials else None
            rgba = color(mat)
            if rgba is None:
                issues.append([actor_id, "part has no readable material", role])
                continue
            if role in {"HeadFront", "ChestFront"}:
                standard_mat = standard.data.materials[0] if standard.data.materials else None
                if not same_numbers(rgba, color(standard_mat), tolerance=0.002):
                    issues.append([actor_id, "front marker color changed", role, rgba])
            elif body_rgba is None:
                body_rgba = rgba
            elif not same_numbers(rgba, body_rgba, tolerance=0.002):
                issues.append([actor_id, "head/torso/limb body colors differ", role, rgba])
        if body_rgba is not None:
            body_colors[actor_id] = body_rgba

    ids = list(body_colors)
    for index, left in enumerate(ids):
        for right in ids[index + 1:]:
            distance = math.dist(body_colors[left][:3], body_colors[right][:3])
            if distance < 0.12:
                issues.append([left + "/" + right, "actor body colors insufficiently different numerically", round(distance, 4)])

    verified_status = (
        "standard_model_contract_clear_visual_review_required" if variant == "limbed"
        else "armless_previsualization_contract_clear_visual_review_required"
    )
    report = {
        "status": "failed" if issues else verified_status,
        "blend": bpy.data.filepath,
        "template": str(asset),
        "actors_checked": [actor.get("id") for actor in actors],
        "scenes_checked": audit_scenes,
        "issues": issues,
        "limits": "Checks actor geometry, static render-hide flags, rest rigs and material colors. Visual review covers animated visibility, unassociated geometry and projection.",
    }
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if opts.out:
        opts.out.parent.mkdir(parents=True, exist_ok=True)
        opts.out.write_text(payload, encoding="utf-8")
    print(payload)
    if issues:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

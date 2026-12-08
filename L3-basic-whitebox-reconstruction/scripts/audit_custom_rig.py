r"""Strict L3 contract audit verifying all actors in a .blend match relative template assets/models/L3.blend."""
import argparse
import json
import sys
from pathlib import Path
import bpy

SKILL_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_REL = Path("assets") / "models" / "L3.blend"
TEMPLATE = SKILL_ROOT / TEMPLATE_REL


def discover_actors():
    found = []
    for col in sorted(bpy.data.collections, key=lambda c: c.name):
        aid = col.name
        if bpy.data.objects.get(f"{aid}_Rig") and bpy.data.objects.get(f"{aid}_Mesh"):
            found.append(aid)
    return found


def body_material_index(mesh_data):
    counts = {}
    for poly in mesh_data.polygons:
        counts[poly.material_index] = counts.get(poly.material_index, 0) + 1
    return max(counts, key=lambda k: counts[k]) if counts else 0


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--actors", nargs="+", default=None, help="Actor collection prefixes; auto-discovered if omitted.")
    opts = ap.parse_args(argv)

    actors = opts.actors if opts.actors else discover_actors()
    issues = []
    checked = []
    seen_colors = {}

    if not TEMPLATE.exists():
        issues.append(["*", f"bundled L3 template missing at relative path {TEMPLATE_REL.as_posix()} ({TEMPLATE})"])

    if not actors:
        issues.append(["*", "no actor collections discovered (expected <ActorID>_Rig and <ActorID>_Mesh)"])

    for aid in actors:
        col = bpy.data.collections.get(aid)
        if col is None:
            issues.append([aid, "actor collection missing"])
            continue
        checked.append(aid)
        direct_objs = {f"{aid}_Rig", f"{aid}_Mesh"}
        wrapped_objs = {f"{aid}_Translate", f"{aid}_Height", f"{aid}_Rotate", f"{aid}_Rig", f"{aid}_Mesh"}
        actual_objs = {o.name for o in col.objects}
        if actual_objs not in (direct_objs, wrapped_objs):
            issues.append([aid, "unexpected objects in L3 actor collection (expected Rig+Mesh or Translate+Height+Rotate+Rig+Mesh)", sorted(actual_objs)])

        rig = bpy.data.objects.get(f"{aid}_Rig")
        mesh = bpy.data.objects.get(f"{aid}_Mesh")
        if rig is None or rig.type != "ARMATURE":
            issues.append([aid, "armature missing"])
            continue
        if len(rig.data.bones) != 48:
            issues.append([aid, f"expected 48 bones from assets/models/L3.blend, got {len(rig.data.bones)}"])
        if "Character1_Hips" not in rig.data.bones:
            issues.append([aid, "expected root bone 'Character1_Hips' from assets/models/L3.blend"])
        if mesh is None or mesh.type != "MESH":
            issues.append([aid, "mesh missing"])
            continue
        if len(mesh.data.vertices) != 3397 or len(mesh.data.polygons) != 3314:
            issues.append([aid, f"mesh topology modified: {len(mesh.data.vertices)}v/{len(mesh.data.polygons)}p (expected 3397v/3314p)"])
        arm_mods = [m for m in mesh.modifiers if m.type == "ARMATURE" and m.object == rig]
        if not arm_mods:
            issues.append([aid, "mesh missing ARMATURE modifier pointing to actor rig"])
        if mesh.hide_render or rig.hide_render:
            issues.append([aid, "actor hidden from render"])
        if len(mesh.data.materials) < 2:
            issues.append([aid, "expected 2 material slots (body + front marker)"])
        else:
            b_idx = body_material_index(mesh.data)
            m0 = mesh.data.materials[b_idx]
            bsdf = next((n for n in m0.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None) if (m0 and m0.node_tree) else None
            if bsdf:
                col_rgb = tuple(round(float(c), 3) for c in bsdf.inputs["Base Color"].default_value[:3])
                if col_rgb in seen_colors:
                    issues.append([aid, f"duplicate actor body color with {seen_colors[col_rgb]}: {col_rgb}"])
                seen_colors[col_rgb] = aid

    report = {
        "status": "custom_rig_contract_clear_visual_review_required" if not issues else "failed",
        "level": "L3",
        "blend": bpy.data.filepath,
        "template_rel": TEMPLATE_REL.as_posix(),
        "template_resolved": str(TEMPLATE),
        "actors_checked": checked,
        "issues": issues,
    }
    Path(opts.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if issues:
        sys.exit(1)


if __name__ == "__main__":
    main()

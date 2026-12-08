"""Retarget multi-shot ExMR SMPL-X motion payloads onto bundled L3.blend (48-bone Character1_*).

Run inside Blender background mode:
  blender -b --factory-startup --python-exit-code 10 --python scripts/retarget_exmr_to_l3.py -- \
    --manifest work/mocap_manifest.json --out work/l3_mocap.blend

Guarantees:
  - Appends unmodified assets/models/L3.blend (3397v / 3314p, 48 bones, 2 independent material slots)
    once per unique global actor (zero duplicated fragmented rigs across cuts/takes).
  - Exact World-Space Rest-Pose Conjugation: R_basis[j] = B_j^T @ R_arm_delta[j] @ B_j,
    immune to per-bone rest roll differences (LeftUpLeg vs RightUpLeg, tilted fingers, etc.).
  - Supports all 48 L3 bones (18 body bones + 30 five-finger bones in exact MANO/SMPL-X ordering).
  - Multi-shot stitching onto each actor's single Action with CONSTANT cut boundaries and
    quaternion sign continuity within every shot.
  - Camera intrinsics matched to ExMR K_fullimg; supports `incam_vo` (SimpleVO camera rotation +
    pixel-exact reprojection) and `incam` (pure camera-space pixel-exact reprojection).
  - Compliant with scripts/audit_custom_rig.py and Blender 5.2 Eevee + Slotted Actions.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree

SKILL_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE_BLEND = SKILL_ROOT / "assets" / "models" / "L3.blend"
L3_NEUTRAL_HEIGHT_M = 0.8677  # Body.001 rest Z span [0.0542, 0.9219]

# Semantic color palette from 验收原则.md & user-defaults-and-acceptance.md
# (body_hex, front_marker_hex)
# Slots 0..1 are reserved exclusively for primary leads (Red, Blue); crowd actors >=2 cycle slots 2..N.
ACTOR_PALETTE = [
    ("#D63E3E", "#F8E8A0"),  # Actor_01: Red + warm ivory-gold marker (Lead 1)
    ("#2E6BD8", "#4AE0EE"),  # Actor_02: Blue + bright cyan marker (Lead 2)
    ("#3F7D4C", "#DCE89B"),  # Actor_03: Military green + pale lime marker
    ("#C8962E", "#FFF2C2"),  # Actor_04: Ochre-gold + cream marker
    ("#6D52A8", "#DCC6FA"),  # Actor_05: Muted purple + lavender marker
    ("#2F8A8A", "#B8F5F5"),  # Actor_06: Teal + pale aqua marker
    ("#5A6E46", "#D9E4B0"),  # Actor_07: Olive drab + pale sage marker
    ("#8B6E4E", "#EFE0C8"),  # Actor_08: Warm khaki-brown + sand marker
    ("#4C7868", "#CBECE0"),  # Actor_09: Pine-slate + mint marker
    ("#7E6B42", "#ECE2BE"),  # Actor_10: Bronze-olive + straw marker
    ("#5E5A7A", "#D4D0EC"),  # Actor_11: Slate-indigo + mist marker
    ("#4F7358", "#CFE8D5"),  # Actor_12: Moss green + light jade marker
    ("#8C7A5B", "#F0E8D4"),  # Actor_13: Field tan + ivory marker
    ("#526B75", "#CBE0E8"),  # Actor_14: Steel-teal + ice marker
]

# SMPL-X body_pose (21 joints, indices 0..20 corresponding to joints 1..21) -> L3 bone names
# Foot/ToeBase (indices 6, 7, 9, 10) are omitted because L3.blend terminates legs at LeftLeg/RightLeg.
SMPLX_BODY_TO_L3 = [
    (0, "Character1_LeftUpLeg"),
    (1, "Character1_RightUpLeg"),
    (2, "Character1_Spine"),
    (3, "Character1_LeftLeg"),
    (4, "Character1_RightLeg"),
    (5, "Character1_Spine1"),
    # 6: LeftFoot (not in L3)
    # 7: RightFoot (not in L3)
    (8, "Character1_Spine2"),
    # 9: LeftToeBase (not in L3)
    # 10: RightToeBase (not in L3)
    (11, "Character1_Neck"),
    (12, "Character1_LeftShoulder"),
    (13, "Character1_RightShoulder"),
    (14, "Character1_Head"),
    (15, "Character1_LeftArm"),
    (16, "Character1_RightArm"),
    (17, "Character1_LeftForeArm"),
    (18, "Character1_RightForeArm"),
    (19, "Character1_LeftHand"),
    (20, "Character1_RightHand"),
]

# Exact MANO/SMPL-X 15-joint finger ordering: Index(0..2), Middle(3..5), Pinky(6..8), Ring(9..11), Thumb(12..14)
MANO_FINGER_ORDER = [
    ("Index", 0),
    ("Middle", 3),
    ("Pinky", 6),
    ("Ring", 9),
    ("Thumb", 12),
]

# Coordinate frame transforms (all proper rotations, det = +1)
# OpenCV camera (+X right, +Y down, +Z forward) -> Blender world (+X right, +Y forward, +Z up)
M_CV_TO_BL = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0], [0.0, -1.0, 0.0]], dtype=np.float64)
# SMPL-X rest (+X left, +Y up, +Z front) -> L3.blend rest (+X left, +Z up, -Y front)
M_SMPL_TO_L3 = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, -1.0], [0.0, 1.0, 0.0]], dtype=np.float64)
# Blender camera local (+X right, +Y up, -Z forward) -> OpenCV camera (+X right, -Y up, +Z forward)
C_BL_TO_CV = np.diag([1.0, -1.0, -1.0]).astype(np.float64)


def hex_to_linear_rgba(hex_str: str) -> tuple[float, float, float, float]:
    h = hex_str.lstrip("#")
    srgb = [int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]

    def s2l(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return (s2l(srgb[0]), s2l(srgb[1]), s2l(srgb[2]), 1.0)


def axis_angle_to_rotmat(aa: np.ndarray) -> np.ndarray:
    """Vectorized Rodrigues formula: (..., 3) -> (..., 3, 3)."""
    aa = np.asarray(aa, dtype=np.float64)
    shape = aa.shape[:-1]
    theta = np.linalg.norm(aa, axis=-1, keepdims=True)
    small = theta < 1e-8
    safe_theta = np.where(small, 1.0, theta)
    k = aa / safe_theta
    kx, ky, kz = k[..., 0], k[..., 1], k[..., 2]
    zero = np.zeros_like(kx)
    K = np.stack(
        [
            np.stack([zero, -kz, ky], axis=-1),
            np.stack([kz, zero, -kx], axis=-1),
            np.stack([-ky, kx, zero], axis=-1),
        ],
        axis=-2,
    )
    I = np.broadcast_to(np.eye(3, dtype=np.float64), (*shape, 3, 3))
    sin_t = np.sin(theta)[..., None]
    cos_t = np.cos(theta)[..., None]
    R = I + sin_t * K + (1.0 - cos_t) * (K @ K)
    # First-order approximation for tiny angles
    K_aa = np.stack(
        [
            np.stack([zero, -aa[..., 2], aa[..., 1]], axis=-1),
            np.stack([aa[..., 2], zero, -aa[..., 0]], axis=-1),
            np.stack([-aa[..., 1], aa[..., 0], zero], axis=-1),
        ],
        axis=-2,
    )
    return np.where(small[..., None], I + K_aa, R)


def mat3_to_quat(R: np.ndarray) -> Quaternion:
    return Matrix(R.tolist()).to_quaternion().normalized()


def iter_action_fcurves(action):
    """Yield all FCurves for both Blender 5.x (layered channelbags) and Blender 4.x."""
    if action is None:
        return
    if hasattr(action, "layers"):
        for layer in action.layers:
            for strip in layer.strips:
                for bag in getattr(strip, "channelbags", ()):
                    for fc in bag.fcurves:
                        yield fc
    elif hasattr(action, "fcurves"):
        for fc in action.fcurves:
            yield fc


def make_principled_material(name: str, hex_color: str, roughness: float = 0.58) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = hex_to_linear_rgba(hex_color)
    bsdf.inputs["Roughness"].default_value = roughness
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.25
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def append_l3_actor(actor_id: str, palette_index: int, scale: float) -> tuple[bpy.types.Object, bpy.types.Object]:
    """Append an independent unmodified L3.blend character into collection {actor_id}."""
    if not TEMPLATE_BLEND.is_file():
        raise FileNotFoundError(f"Bundled L3 template missing: {TEMPLATE_BLEND}")

    col = bpy.data.collections.get(actor_id)
    if col is None:
        col = bpy.data.collections.new(actor_id)
        bpy.context.scene.collection.children.link(col)

    existing_rig = bpy.data.objects.get(f"{actor_id}_Rig")
    existing_mesh = bpy.data.objects.get(f"{actor_id}_Mesh")
    if existing_rig and existing_mesh:
        existing_rig.scale = (scale, scale, scale)
        return existing_rig, existing_mesh

    with bpy.data.libraries.load(str(TEMPLATE_BLEND), link=False) as (data_from, data_to):
        data_to.objects = ["Character1_Reference", "Body.001"]

    rig = None
    mesh = None
    for obj in data_to.objects:
        if obj is None:
            continue
        if obj.type == "ARMATURE":
            rig = obj
        elif obj.type == "MESH":
            mesh = obj

    if rig is None or mesh is None:
        raise RuntimeError("Failed to append Character1_Reference and Body.001 from L3.blend")

    rig.name = f"{actor_id}_Rig"
    rig.data.name = f"{actor_id}_Armature"
    mesh.name = f"{actor_id}_Mesh"
    mesh.data.name = f"{actor_id}_BodyMesh"

    # Link only into actor's dedicated collection
    for obj in (rig, mesh):
        for c in list(obj.users_collection):
            c.objects.unlink(obj)
        col.objects.link(obj)

    mesh.parent = rig
    mesh.matrix_parent_inverse = Matrix.Identity(4)
    for mod in mesh.modifiers:
        if mod.type == "ARMATURE":
            mod.object = rig

    # Make independent semantic materials for slot 0 (body) and slot 1 (front marker)
    # Reserve Red (0) & Blue (1) strictly for the first two lead actors; extra/crowd actors cycle 2..N
    if palette_index < 2:
        pal_idx = palette_index
    else:
        pal_idx = 2 + ((palette_index - 2) % max(1, len(ACTOR_PALETTE) - 2))
    body_hex, marker_hex = ACTOR_PALETTE[pal_idx]
    mat_body = make_principled_material(f"{actor_id}_BodyMat", body_hex, roughness=0.55)
    mat_marker = make_principled_material(f"{actor_id}_FrontMarkerMat", marker_hex, roughness=0.40)

    # Identify majority material index (body = 3306 polys) vs marker (8 polys)
    counts = {}
    for p in mesh.data.polygons:
        counts[p.material_index] = counts.get(p.material_index, 0) + 1
    body_idx = max(counts, key=lambda k: counts[k]) if counts else 0
    while len(mesh.data.materials) < 2:
        mesh.data.materials.append(None)
    for slot_idx in range(len(mesh.data.materials)):
        mesh.data.materials[slot_idx] = mat_body if slot_idx == body_idx else mat_marker

    rig.location = (0.0, 0.0, 0.0)
    rig.rotation_mode = "QUATERNION"
    rig.rotation_quaternion = Quaternion((1.0, 0.0, 0.0, 0.0))
    rig.scale = (scale, scale, scale)

    for pb in rig.pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.location = (0.0, 0.0, 0.0)
        pb.scale = (1.0, 1.0, 1.0)

    return rig, mesh


def build_bone_rest_bases(rig: bpy.types.Object) -> tuple[dict[str, np.ndarray], np.ndarray]:
    """Return per-bone rest 3x3 rotation matrix B_j in armature space and Hips head offset."""
    bases = {}
    for b in rig.data.bones:
        bases[b.name] = np.array(b.matrix_local.to_3x3(), dtype=np.float64)
    hips_head = np.array(rig.data.bones["Character1_Hips"].head_local, dtype=np.float64)
    return bases, hips_head


def setup_reference_stage(scene: bpy.types.Scene, width: int, height: int, fps: float, total_frames: int, upscaled_1080p: bool):
    """Configure Eevee, frame range, neutral studio lighting, and reference floor plane."""
    scene.render.engine = "BLENDER_EEVEE"
    if upscaled_1080p and min(width, height) < 1080:
        scale = 1080.0 / float(min(width, height))
        rw = int(round(width * scale / 2.0) * 2)
        rh = int(round(height * scale / 2.0) * 2)
    else:
        rw, rh = width, height
    scene.render.resolution_x = rw
    scene.render.resolution_y = rh
    scene.render.resolution_percentage = 100
    scene.render.fps = int(round(fps))
    scene.render.fps_base = float(round(fps)) / float(fps) if abs(fps - round(fps)) > 1e-3 else 1.0
    scene.frame_start = 1
    scene.frame_end = total_frames
    scene.frame_current = 1

    # Clean neutral world background
    if scene.world is None:
        scene.world = bpy.data.worlds.new("World")
    scene.world.use_nodes = True
    bg = next((n for n in scene.world.node_tree.nodes if n.type == "BACKGROUND"), None)
    if bg:
        bg.inputs["Color"].default_value = (0.14, 0.16, 0.19, 1.0)
        bg.inputs["Strength"].default_value = 0.7

    scene.view_settings.view_transform = "Standard"
    scene.view_settings.exposure = 0.0

    # Reference floor and key/fill/rim lights in dedicated Stage collection
    stage_col = bpy.data.collections.get("Stage")
    if stage_col is None:
        stage_col = bpy.data.collections.new("Stage")
        scene.collection.children.link(stage_col)

    if bpy.data.objects.get("ReferenceFloor") is None:
        bpy.ops.mesh.primitive_plane_add(size=40.0, location=(0.0, 5.0, 0.0))
        floor = bpy.context.active_object
        floor.name = "ReferenceFloor"
        for c in list(floor.users_collection):
            c.objects.unlink(floor)
        stage_col.objects.link(floor)
        floor.data.materials.append(make_principled_material("FloorMat", "#7A8A88", roughness=0.85))

    def add_light(name: str, ltype: str, loc, rot_deg, energy: float, color=(1.0, 1.0, 1.0), size: float = 2.0):
        if bpy.data.objects.get(name) is not None:
            return
        ld = bpy.data.lights.new(name=name, type=ltype)
        ld.energy = energy
        ld.color = color
        if ltype == "AREA":
            ld.size = size
        obj = bpy.data.objects.new(name=name, object_data=ld)
        obj.location = loc
        obj.rotation_euler = tuple(math.radians(a) for a in rot_deg)
        stage_col.objects.link(obj)

    add_light("KeyLight", "AREA", (-2.5, -2.0, 4.5), (55.0, 0.0, -35.0), 450.0, (1.0, 0.96, 0.90), size=3.0)
    add_light("FillLight", "AREA", (3.5, -1.5, 2.8), (65.0, 0.0, 45.0), 180.0, (0.85, 0.92, 1.0), size=4.0)
    add_light("RimLight", "AREA", (0.0, 7.0, 3.5), (125.0, 0.0, 0.0), 220.0, (0.95, 0.97, 1.0), size=3.5)


def ensure_main_camera(scene: bpy.types.Scene) -> bpy.types.Object:
    cam = scene.camera or bpy.data.objects.get("MainCamera")
    if cam is None or cam.type != "CAMERA":
        cd = bpy.data.cameras.new("MainCamera")
        cam = bpy.data.objects.new("MainCamera", cd)
        scene.collection.objects.link(cam)
        scene.camera = cam
    cam.rotation_mode = "QUATERNION"
    cam.data.type = "PERSP"
    cam.data.sensor_fit = "HORIZONTAL"
    cam.data.sensor_width = 36.0
    cam.data.clip_start = 0.05
    cam.data.clip_end = 500.0
    return cam


def level_horizon_c2w(R_w2c: np.ndarray) -> np.ndarray:
    """Convert OpenCV world-to-camera R_w2c into a horizon-level camera-to-world rotation.

    Preserves SimpleVO yaw (pan/orbit) and pitch (tilt) while eliminating spurious optical-axis
    roll noise on textureless close-ups. Since the exact same R_c2w is applied to both camera
    and actors, camera-space 2D reprojection remains mathematically unchanged.
    """
    R_c2w = np.asarray(R_w2c, dtype=np.float64).T
    fwd_bl = M_CV_TO_BL @ R_c2w @ np.array([0.0, 0.0, 1.0], dtype=np.float64)
    norm_f = float(np.linalg.norm(fwd_bl))
    if norm_f < 1e-8:
        return np.eye(3, dtype=np.float64)
    fwd_bl /= norm_f
    world_up = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    right_bl = np.cross(fwd_bl, world_up)
    if float(np.linalg.norm(right_bl)) < 1e-4:
        return R_c2w
    right_bl /= float(np.linalg.norm(right_bl))
    up_bl = np.cross(right_bl, fwd_bl)
    # Assemble clean Blender camera matrix [right, up, -fwd] and map back to OpenCV R_c2w
    R_cam_bl = np.column_stack([right_bl, up_bl, -fwd_bl])
    return M_CV_TO_BL.T @ R_cam_bl @ C_BL_TO_CV.T


def eval_mesh_bvh(ob: bpy.types.Object, depsgraph) -> BVHTree | None:
    ev = ob.evaluated_get(depsgraph)
    me = ev.to_mesh()
    try:
        if me is None or not me.polygons:
            return None
        verts = [ev.matrix_world @ v.co for v in me.vertices]
        polys = [tuple(p.vertices) for p in me.polygons]
        return BVHTree.FromPolygons(verts, polys, epsilon=0.0001)
    finally:
        ev.to_mesh_clear()


def _box_iou_and_containment(b1: np.ndarray, b2: np.ndarray) -> tuple[float, float]:
    ix1 = max(float(b1[0]), float(b2[0]))
    iy1 = max(float(b1[1]), float(b2[1]))
    ix2 = min(float(b1[2]), float(b2[2]))
    iy2 = min(float(b1[3]), float(b2[3]))
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    if inter <= 0.0:
        return 0.0, 0.0
    a1 = max(1.0, float(b1[2] - b1[0]) * float(b1[3] - b1[1]))
    a2 = max(1.0, float(b2[2] - b2[0]) * float(b2[3] - b2[1]))
    return inter / max(1.0, a1 + a2 - inter), inter / min(a1, a2)


def filter_duplicate_shot_takes(
    loaded_takes: list[tuple[dict, dict]],
    src_w: int,
) -> list[tuple[dict, dict]]:
    """Drop duplicate clone takes in the same shot that wrap/reconstruct the exact same person.

    Prevents stacking two full-body L3 rigs on top of the exact same torso when a detector
    emits overlapping boxes on a tight close-up.
    """
    by_shot: dict[int, list[int]] = {}
    for idx, (t, _npz) in enumerate(loaded_takes):
        by_shot.setdefault(int(t["shot_id"]), []).append(idx)

    dropped: set[int] = set()
    for sid, indices in by_shot.items():
        if len(indices) < 2:
            continue
        # Prefer keeping Actor_01 / higher valid_len / narrower tighter foreground box
        indices.sort(key=lambda idx: (
            loaded_takes[idx][0]["actor_id"] != "Actor_01",
            -int(loaded_takes[idx][1]["valid_len"]),
        ))
        for i, ia in enumerate(indices):
            if ia in dropped:
                continue
            ta, npza = loaded_takes[ia]
            ga0, ga1 = int(ta["global_start_frame0"]), int(ta["global_end_frame0"])
            for ib in indices[i + 1 :]:
                if ib in dropped:
                    continue
                tb, npzb = loaded_takes[ib]
                gb0, gb1 = int(tb["global_start_frame0"]), int(tb["global_end_frame0"])
                ov0, ov1 = max(ga0, gb0), min(ga1, gb1)
                if ov1 - ov0 < 3:
                    continue
                ious, conts, p3ds, cxs = [], [], [], []
                for f0 in range(ov0, ov1):
                    fa, fb = f0 - ga0, f0 - gb0
                    ba, bb = npza["bbx_xyxy"][fa], npzb["bbx_xyxy"][fb]
                    iou, cont = _box_iou_and_containment(ba, bb)
                    ious.append(iou)
                    conts.append(cont)
                    p3ds.append(float(np.linalg.norm(npza["pelvis_incam"][fa] - npzb["pelvis_incam"][fb])))
                    cxs.append(abs(((ba[0] + ba[2]) - (bb[0] + bb[2])) * 0.5) / max(1.0, float(src_w)))
                med_iou = float(np.median(ious))
                med_cont = float(np.median(conts))
                med_p3d = float(np.median(p3ds))
                med_cx = float(np.median(cxs))
                # Require 3D pelvis coincidence so close-quarters fighters whose arms cross
                # in 2D boxes (pelvis3d >= 0.45m) are NEVER falsely pruned as duplicate clones.
                is_clone = (med_p3d < 0.28 and (med_iou >= 0.50 or med_cont >= 0.80)) or (med_p3d < 0.18 and med_cx < 0.12)
                if is_clone:
                    dropped.add(ib)
                    print(
                        f"[retarget_exmr_to_l3] Suppressed duplicate clone take in shot_{sid:02d}: "
                        f"{tb['actor_id']} (local P{tb['local_person_id']}) duplicates {ta['actor_id']} "
                        f"(iou={med_iou:.2f}, cont={med_cont:.2f}, pelvis3d={med_p3d:.2f}m, dcx={med_cx:.2f})"
                    )
    return [pair for idx, pair in enumerate(loaded_takes) if idx not in dropped]


def resolve_actor_collisions(
    scene: bpy.types.Scene,
    rig_map: dict[str, bpy.types.Object],
    mesh_map: dict[str, bpy.types.Object],
    manifest: dict,
    actor_frames_present: dict[str, set[int]],
    offset: int,
    cut_frames_before: set[int],
    max_shift_m: float = 1.6,
    step_m: float = 0.04,
):
    """Eliminate actor-vs-actor BVH mesh intersections via smooth camera-ray depth separation."""
    actors = list(rig_map.keys())
    if len(actors) < 2:
        return
    cam = scene.camera
    if cam is None:
        return

    # Record baseline locations per actor per global frame0
    total_frames = int(manifest["total_frames"])
    base_locs: dict[str, dict[int, Vector]] = {aid: {} for aid in actors}
    for f0 in range(total_frames):
        scene.frame_set(f0 + offset)
        for aid, rig in rig_map.items():
            if f0 in actor_frames_present[aid]:
                base_locs[aid][f0] = rig.location.copy()

    # Work shot-by-shot so smoothing never bleeds across hard cuts
    total_fixed_frames = 0
    for sh in manifest["shots"]:
        s0, s1 = int(sh["start_frame0"]), int(sh["end_frame0"])
        req_shift: dict[str, list[float]] = {aid: [0.0] * (s1 - s0) for aid in actors}
        ray_fwds: list[Vector] = []

        # Pass 1: determine consistent shot-wide front/back ordering per actor pair
        pair_depth_diffs: dict[tuple[str, str], list[float]] = {}
        for f0 in range(s0, s1):
            scene.frame_set(f0 + offset)
            deps = bpy.context.evaluated_depsgraph_get()
            cam_eval = cam.evaluated_get(deps)
            fwd = (cam_eval.matrix_world.to_3x3() @ Vector((0.0, 0.0, -1.0))).normalized()
            ray_fwds.append(fwd)
            active = [aid for aid in actors if f0 in actor_frames_present[aid]]
            for i in range(len(active)):
                for j in range(i + 1, len(active)):
                    a, b = active[i], active[j]
                    da = (rig_map[a].matrix_world.translation - cam_eval.matrix_world.translation).dot(fwd)
                    db = (rig_map[b].matrix_world.translation - cam_eval.matrix_world.translation).dot(fwd)
                    pair_depth_diffs.setdefault((a, b), []).append(db - da)

        # Lock consistent far_id per pair across the shot so front/back never flickers mid-shot
        pair_far: dict[tuple[str, str], str] = {}
        for (a, b), diffs in pair_depth_diffs.items():
            pair_far[(a, b)] = b if float(np.median(diffs)) >= 0.0 else a

        # Pass 2: measure required clearance per frame using the shot-consistent far_id
        for t_idx, f0 in enumerate(range(s0, s1)):
            bf = f0 + offset
            scene.frame_set(bf)
            deps = bpy.context.evaluated_depsgraph_get()
            fwd = ray_fwds[t_idx]
            active = [aid for aid in actors if f0 in actor_frames_present[aid]]
            if len(active) < 2:
                continue

            bvhs: dict[str, BVHTree | None] = {}
            for i in range(len(active)):
                for j in range(i + 1, len(active)):
                    a, b = active[i], active[j]
                    if (rig_map[a].location - rig_map[b].location).length > 2.6:
                        continue
                    if a not in bvhs:
                        bvhs[a] = eval_mesh_bvh(mesh_map[a], deps)
                    if b not in bvhs:
                        bvhs[b] = eval_mesh_bvh(mesh_map[b], deps)
                    ta, tb = bvhs[a], bvhs[b]
                    if ta is None or tb is None or not ta.overlap(tb):
                        continue
                    far_id = pair_far.get((a, b), b)
                    near_id = a if far_id == b else b
                    far_rig = rig_map[far_id]
                    orig = far_rig.location.copy()
                    needed = 0.0
                    s = step_m
                    while s <= max_shift_m:
                        far_rig.location = orig + fwd * s
                        deps.update()
                        t_far = eval_mesh_bvh(mesh_map[far_id], deps)
                        t_near = bvhs[near_id]
                        if t_far is None or t_near is None or not t_far.overlap(t_near):
                            needed = s + 0.02
                            break
                        s += step_m
                    else:
                        needed = max_shift_m
                    far_rig.location = orig
                    deps.update()
                    req_shift[far_id][t_idx] = max(req_shift[far_id][t_idx], needed)

        # Smooth upper envelope within the shot to prevent depth pumping/jitter
        shot_len = s1 - s0
        smooth_shift: dict[str, list[float]] = {}
        for aid in actors:
            raw = np.asarray(req_shift[aid], dtype=np.float64)
            if float(raw.max()) <= 0.0:
                smooth_shift[aid] = [0.0] * shot_len
                continue
            env = np.array([raw[max(0, k - 2):min(shot_len, k + 3)].max() for k in range(shot_len)])
            ker = np.array([0.15, 0.20, 0.30, 0.20, 0.15])
            padded = np.pad(env, 2, mode="edge")
            sm = np.convolve(padded, ker, mode="valid")
            sm = np.maximum(sm, raw)
            smooth_shift[aid] = sm.tolist()

        # Apply smooth shifts and do a final exact verification pass per frame
        for t_idx, f0 in enumerate(range(s0, s1)):
            bf = f0 + offset
            scene.frame_set(bf)
            changed = False
            for aid in actors:
                if f0 in base_locs[aid] and smooth_shift[aid][t_idx] > 0.0:
                    rig_map[aid].location = base_locs[aid][f0] + ray_fwds[t_idx] * smooth_shift[aid][t_idx]
                    changed = True
            deps = bpy.context.evaluated_depsgraph_get()
            deps.update()
            active = [aid for aid in actors if f0 in actor_frames_present[aid]]
            bvhs2: dict[str, BVHTree | None] = {}
            for i in range(len(active)):
                for j in range(i + 1, len(active)):
                    a, b = active[i], active[j]
                    if (rig_map[a].location - rig_map[b].location).length > 2.6:
                        continue
                    if a not in bvhs2:
                        bvhs2[a] = eval_mesh_bvh(mesh_map[a], deps)
                    if b not in bvhs2:
                        bvhs2[b] = eval_mesh_bvh(mesh_map[b], deps)
                    ta, tb = bvhs2[a], bvhs2[b]
                    if ta is not None and tb is not None and ta.overlap(tb):
                        fwd = ray_fwds[t_idx]
                        far_id = pair_far.get((a, b), b)
                        near_id = a if far_id == b else b
                        for _ in range(40):
                            rig_map[far_id].location = rig_map[far_id].location + fwd * 0.04
                            deps.update()
                            t1 = eval_mesh_bvh(mesh_map[far_id], deps)
                            t2 = bvhs2[near_id]
                            if t1 is None or t2 is None or not t1.overlap(t2):
                                bvhs2[far_id] = t1
                                changed = True
                                break
            if changed:
                total_fixed_frames += 1
                for aid in active:
                    rig_map[aid].keyframe_insert("location", frame=bf)

    # Restore CONSTANT interpolation at cut boundaries after re-keying locations
    for aid, rig in rig_map.items():
        absent_frames = sorted(set(range(total_frames)) - actor_frames_present[aid])
        extra_cuts = set(cut_frames_before)
        for f0 in absent_frames:
            bf = f0 + offset
            if (f0 - 1) in actor_frames_present[aid]:
                extra_cuts.add(bf - 1)
            if (f0 + 1) in actor_frames_present[aid]:
                extra_cuts.add(bf)
        set_cut_boundaries_constant(rig, extra_cuts)
    print(f"[retarget_exmr_to_l3] BVH collision resolver adjusted {total_fixed_frames} frames")


def set_cut_boundaries_constant(obj: bpy.types.Object, cut_frames_before: set[int]):
    """Set CONSTANT interpolation on frames immediately preceding hard shot cuts."""
    if not obj.animation_data or not obj.animation_data.action or not cut_frames_before:
        return
    for fc in iter_action_fcurves(obj.animation_data.action):
        for kp in fc.keyframe_points:
            if int(round(kp.co.x)) in cut_frames_before:
                kp.interpolation = "CONSTANT"
        fc.update()


def main():
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", required=True, type=Path, help="Path to mocap_manifest.json from run_exmr_mocap.py")
    ap.add_argument("--out", required=True, type=Path, help="Output .blend path")
    ap.add_argument("--base-blend", type=Path, default=None, help="Optional existing scene .blend to inject actors into")
    ap.add_argument("--actor-map", type=Path, default=None, help="Optional updated actor_map.json override (no ExMR rerun needed)")
    ap.add_argument("--space", choices=("incam_vo", "incam"), default="incam_vo",
                    help="incam_vo: apply SimpleVO camera rotation + pixel-exact reprojection; incam: fixed camera + pixel-exact reprojection")
    ap.add_argument("--frame-offset", type=int, default=1, help="Blender frame = source frame0 + offset (default 1)")
    ap.add_argument("--finger-scale", type=float, default=0.80,
                    help="Scale factor on SMPL-X finger axis-angle rotations to account for L3 relaxed finger rest pose")
    ap.add_argument("--setup-stage", action="store_true", help="Create default reference floor, lights, and Eevee settings")
    ap.add_argument("--native-res", action="store_true", help="Keep native source video resolution instead of 1080P aspect-preserving upscale")
    ap.add_argument("--skip-camera", action="store_true", help="Do not overwrite scene camera keyframes (when using an already locked camera)")
    ap.add_argument("--no-resolve-collisions", action="store_true", help="Disable automatic BVH ray-depth actor collision resolution")
    args = ap.parse_args(argv)

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    if args.base_blend:
        bpy.ops.wm.open_mainfile(filepath=str(args.base_blend.resolve()))
    else:
        # Remove default startup Cube/Light/Camera so scene is clean
        bpy.ops.wm.read_factory_settings(use_empty=True)

    scene = bpy.context.scene
    src_w = int(manifest["width"])
    src_h = int(manifest["height"])
    fps = float(manifest["fps"])
    total_frames = int(manifest["total_frames"])
    offset = int(args.frame_offset)

    if args.setup_stage or not args.base_blend:
        setup_reference_stage(scene, src_w, src_h, fps, total_frames, upscaled_1080p=not args.native_res)
    else:
        scene.render.engine = "BLENDER_EEVEE"
        scene.frame_start = offset
        scene.frame_end = total_frames - 1 + offset

    # Apply optional updated actor_map without re-running ExMR
    actor_map = None
    if args.actor_map and args.actor_map.is_file():
        actor_map = json.loads(args.actor_map.read_text(encoding="utf-8"))
    elif manifest.get("actor_map_path") and Path(manifest["actor_map_path"]).is_file():
        actor_map = json.loads(Path(manifest["actor_map_path"]).read_text(encoding="utf-8"))

    takes = list(manifest["takes"])
    if actor_map is not None:
        actors_order = list(actor_map["actors"])
        for t in takes:
            mapped = actor_map["shots"].get(t["shot_name"], {}).get(str(t["local_person_id"]))
            if mapped:
                t["actor_id"] = mapped["actor_id"]
    else:
        actors_order = list(manifest["actors"])

    # Pre-load all motion payloads once, and suppress any duplicate clone takes wrapping the same torso
    raw_loaded = []
    for t in takes:
        npz = dict(np.load(t["motion_npz"], allow_pickle=False))
        raw_loaded.append((t, npz))
    loaded_takes = filter_duplicate_shot_takes(raw_loaded, src_w)

    actor_heights: dict[str, list[float]] = {aid: [] for aid in actors_order}
    shot_takes: dict[int, list[tuple[dict, dict]]] = {}
    for t, npz in loaded_takes:
        aid = t["actor_id"]
        if aid not in actor_heights:
            actor_heights[aid] = []
            actors_order.append(aid)
        actor_heights[aid].append(float(npz["height_m"]))
        shot_takes.setdefault(int(t["shot_id"]), []).append((t, npz))

    # Compute per-shot vertical floor shift so lowest visible feet sit near Z = 0.0
    # while keeping exact camera-to-actor relative geometry (zero projection error).
    shot_floor_shift: dict[int, float] = {}
    shot_cam_R: dict[int, np.ndarray] = {}
    shot_K: dict[int, np.ndarray] = {}
    for sh in manifest["shots"]:
        sid = int(sh["shot_id"])
        st = shot_takes.get(sid, [])
        min_foot_z = []
        cam_R_arr = None
        K_arr = None
        for t, npz in st:
            vlen = int(npz["valid_len"])
            if cam_R_arr is None:
                cam_R_arr = npz["cam_R"]
                K_arr = npz["K_fullimg"]
            j_incam = npz["joints_incam"]  # (T, 22, 3)
            # Check ankles/toes (7, 8, 10, 11) transformed to Blender world Z
            for fi in range(vlen):
                R_c2w = level_horizon_c2w(npz["cam_R"][fi]) if args.space == "incam_vo" else np.eye(3)
                feet_bl = (M_CV_TO_BL @ (R_c2w @ j_incam[fi, [7, 8, 10, 11], :].T)).T
                min_foot_z.append(float(feet_bl[:, 2].min()))
        if min_foot_z:
            # 10th percentile avoids outlier flying-kick frames shifting the floor up
            floor_z = float(np.percentile(min_foot_z, 10)) - 0.06  # sole thickness below ankle/toe
            shot_floor_shift[sid] = -floor_z
        else:
            shot_floor_shift[sid] = 1.35
        if cam_R_arr is not None:
            shot_cam_R[sid] = cam_R_arr
            shot_K[sid] = K_arr

    # Shot cut boundary frames (Blender frame numbers just BEFORE each cut)
    cut_frames_before = {
        int(sh["start_frame0"]) + offset - 1
        for sh in manifest["shots"]
        if int(sh["start_frame0"]) > 0
    }

    # 1. Animate MainCamera across all shots
    if not args.skip_camera:
        cam = ensure_main_camera(scene)
        for sh in manifest["shots"]:
            sid = int(sh["shot_id"])
            s0 = int(sh["start_frame0"])
            s1 = int(sh["end_frame0"])
            z_shift = shot_floor_shift.get(sid, 1.35)
            cam_Rs = shot_cam_R.get(sid)
            Ks = shot_K.get(sid)
            prev_q = None
            for t_idx, f0 in enumerate(range(s0, s1)):
                bf = f0 + offset
                if cam_Rs is not None and t_idx < len(cam_Rs) and args.space == "incam_vo":
                    R_c2w = level_horizon_c2w(cam_Rs[t_idx])
                else:
                    R_c2w = np.eye(3, dtype=np.float64)
                R_cam = M_CV_TO_BL @ R_c2w @ C_BL_TO_CV
                q = mat3_to_quat(R_cam)
                if prev_q is not None and q.dot(prev_q) < 0.0:
                    q.negate()
                prev_q = q.copy()

                cam.location = (0.0, 0.0, z_shift)
                cam.rotation_quaternion = q
                cam.keyframe_insert("location", frame=bf)
                cam.keyframe_insert("rotation_quaternion", frame=bf)

                if Ks is not None and t_idx < len(Ks):
                    K = Ks[t_idx]
                    fx, cx, cy = float(K[0, 0]), float(K[0, 2]), float(K[1, 2])
                    cam.data.lens = fx * 36.0 / float(src_w)
                    cam.data.shift_x = (float(src_w) / 2.0 - cx) / float(src_w)
                    cam.data.shift_y = (cy - float(src_h) / 2.0) / float(src_w)
                    cam.data.keyframe_insert("lens", frame=bf)
                    cam.data.keyframe_insert("shift_x", frame=bf)
                    cam.data.keyframe_insert("shift_y", frame=bf)

        set_cut_boundaries_constant(cam, cut_frames_before)
        if cam.data.animation_data and cam.data.animation_data.action:
            for fc in iter_action_fcurves(cam.data.animation_data.action):
                for kp in fc.keyframe_points:
                    if int(round(kp.co.x)) in cut_frames_before:
                        kp.interpolation = "CONSTANT"
                fc.update()

    # 2. Create ONE L3 rig per global actor and bake ALL shots into its single Action
    rig_map: dict[str, bpy.types.Object] = {}
    mesh_map: dict[str, bpy.types.Object] = {}
    scale_map: dict[str, float] = {}
    bases_map: dict[str, dict[str, np.ndarray]] = {}
    hips_head_map: dict[str, np.ndarray] = {}

    for idx, aid in enumerate(actors_order):
        hs = actor_heights.get(aid) or [1.72]
        median_h = float(np.median(hs))
        scale = median_h / L3_NEUTRAL_HEIGHT_M
        rig, mesh = append_l3_actor(aid, idx, scale)
        bases, hips_head = build_bone_rest_bases(rig)
        rig_map[aid] = rig
        mesh_map[aid] = mesh
        scale_map[aid] = scale
        bases_map[aid] = bases
        hips_head_map[aid] = hips_head
        print(f"[retarget_exmr_to_l3] Actor {aid}: median_height={median_h:.3f}m -> uniform scale={scale:.4f}")

    # Pre-compute finger bone lookup
    finger_specs = []
    for side_idx, side in enumerate(("Left", "Right")):
        for fname, start_j in MANO_FINGER_ORDER:
            for seg in range(3):
                finger_specs.append((side_idx, start_j + seg, f"Character1_{side}Hand{fname}{seg + 1}"))

    # Track which global frames each actor is present on
    actor_frames_present: dict[str, set[int]] = {aid: set() for aid in actors_order}

    for aid in actors_order:
        rig = rig_map[aid]
        scale = scale_map[aid]
        bases = bases_map[aid]
        hips_head = hips_head_map[aid]
        B_hips = bases["Character1_Hips"]
        B_hips_T = B_hips.T

        # Sort this actor's takes chronologically
        my_takes = sorted(
            [(t, npz) for (t, npz) in loaded_takes if t["actor_id"] == aid],
            key=lambda pair: int(pair[0]["global_start_frame0"]),
        )

        for t, npz in my_takes:
            sid = int(t["shot_id"])
            g0 = int(t["global_start_frame0"])
            vlen = int(npz["valid_len"])
            z_shift = shot_floor_shift.get(sid, 1.35)

            go_incam = npz["global_orient_incam"]  # (T, 3)
            bpose = npz["body_pose"].reshape(vlen, 21, 3)
            lhand = npz["left_hand_pose"].reshape(vlen, 15, 3) * float(args.finger_scale)
            rhand = npz["right_hand_pose"].reshape(vlen, 15, 3) * float(args.finger_scale)
            pelvis_incam = npz["pelvis_incam"]  # (T, 3)
            cam_Rs = npz["cam_R"]  # (T, 3, 3)

            R_go_all = axis_angle_to_rotmat(go_incam)  # (T, 3, 3)
            R_body_all = axis_angle_to_rotmat(bpose)   # (T, 21, 3, 3)
            R_lh_all = axis_angle_to_rotmat(lhand)     # (T, 15, 3, 3)
            R_rh_all = axis_angle_to_rotmat(rhand)     # (T, 15, 3, 3)

            prev_bone_q: dict[str, Quaternion] = {}

            for fi in range(vlen):
                f0 = g0 + fi
                bf = f0 + offset
                actor_frames_present[aid].add(f0)

                R_c2w = level_horizon_c2w(cam_Rs[fi]) if args.space == "incam_vo" else np.eye(3, dtype=np.float64)

                # World position of SMPL-X pelvis -> align Character1_Hips head exactly to it
                p_hips_bl = M_CV_TO_BL @ (R_c2w @ pelvis_incam[fi].astype(np.float64))
                p_hips_bl[2] += z_shift
                rig_loc = p_hips_bl - scale * hips_head
                rig.location = tuple(float(v) for v in rig_loc)
                rig.keyframe_insert("location", frame=bf)

                # Root (Character1_Hips) world orientation
                R_hips_arm = M_CV_TO_BL @ R_c2w @ R_go_all[fi] @ M_SMPL_TO_L3.T
                R_hips_basis = B_hips_T @ R_hips_arm @ B_hips
                q_hips = mat3_to_quat(R_hips_basis)
                if "Character1_Hips" in prev_bone_q and q_hips.dot(prev_bone_q["Character1_Hips"]) < 0.0:
                    q_hips.negate()
                prev_bone_q["Character1_Hips"] = q_hips.copy()
                pb_hips = rig.pose.bones["Character1_Hips"]
                pb_hips.rotation_quaternion = q_hips
                pb_hips.keyframe_insert("rotation_quaternion", frame=bf)

                # 18 non-root body bones (exact conjugation in each bone's rest basis)
                for j_idx, bname in SMPLX_BODY_TO_L3:
                    B_j = bases[bname]
                    R_arm_delta = M_SMPL_TO_L3 @ R_body_all[fi, j_idx] @ M_SMPL_TO_L3.T
                    R_basis = B_j.T @ R_arm_delta @ B_j
                    q = mat3_to_quat(R_basis)
                    if bname in prev_bone_q and q.dot(prev_bone_q[bname]) < 0.0:
                        q.negate()
                    prev_bone_q[bname] = q.copy()
                    pb = rig.pose.bones[bname]
                    pb.rotation_quaternion = q
                    pb.keyframe_insert("rotation_quaternion", frame=bf)

                # 30 finger bones (exact MANO/SMPL-X ordering)
                for side_idx, j_idx, bname in finger_specs:
                    B_j = bases[bname]
                    R_src = R_lh_all[fi, j_idx] if side_idx == 0 else R_rh_all[fi, j_idx]
                    R_arm_delta = M_SMPL_TO_L3 @ R_src @ M_SMPL_TO_L3.T
                    R_basis = B_j.T @ R_arm_delta @ B_j
                    q = mat3_to_quat(R_basis)
                    if bname in prev_bone_q and q.dot(prev_bone_q[bname]) < 0.0:
                        q.negate()
                    prev_bone_q[bname] = q.copy()
                    pb = rig.pose.bones[bname]
                    pb.rotation_quaternion = q
                    pb.keyframe_insert("rotation_quaternion", frame=bf)

        # Park actor safely behind camera at a unique slot per actor (never colliding with other absent actors)
        actor_slot_idx = actors_order.index(aid)
        park_loc = (actor_slot_idx * 4.0, -25.0 - actor_slot_idx * 2.0, 0.0)
        absent_frames = sorted(set(range(total_frames)) - actor_frames_present[aid])
        if absent_frames:
            extra_cuts = set(cut_frames_before)
            for f0 in absent_frames:
                bf = f0 + offset
                rig.location = park_loc
                rig.keyframe_insert("location", frame=bf)
                if (f0 - 1) in actor_frames_present[aid]:
                    extra_cuts.add(bf - 1)
                if (f0 + 1) in actor_frames_present[aid]:
                    extra_cuts.add(bf)
            set_cut_boundaries_constant(rig, extra_cuts)
        else:
            set_cut_boundaries_constant(rig, cut_frames_before)

    # 3. Resolve multi-actor BVH mesh intersections smoothly along camera depth ray
    if not args.no_resolve_collisions and len(rig_map) >= 2:
        resolve_actor_collisions(
            scene, rig_map, mesh_map, manifest, actor_frames_present, offset, cut_frames_before
        )

    # Save result .blend
    args.out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(args.out.resolve()))
    print(f"[retarget_exmr_to_l3] Saved L3 scene -> {args.out.resolve()}")
    print(f"[retarget_exmr_to_l3] Actors: {actors_order}, Frames: {scene.frame_start}..{scene.frame_end}, Engine: {scene.render.engine}")


if __name__ == "__main__":
    main()

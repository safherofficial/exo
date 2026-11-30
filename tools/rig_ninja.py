#!/usr/bin/env python3
"""Build a game-ready skinned NightDude GLB with IDLE, WALK and RUN clips.

Run inside Blender:
  blender --background --python tools/rig_ninja.py -- --archive assets/ninja.zip \
    --output assets/nightdude-rigged.glb --report assets/nightdude-rig-report.json
"""
import argparse
import json
import math
import pathlib
import struct
import zipfile

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector


# Meshes exported by the source character are separate anatomical pieces.
# Restricting ambiguous garments/armor to the correct chain avoids the
# nearest-bone heuristic binding a shin to the cape or a tunic to the thighs.
PART_BONE_LIMITS = {
    "tripo_part_1": {"Chest", "CapeRoot", "CapeMid", "CapeTip"},
    "tripo_part_2": {"LowerLeg.R", "Foot.R", "Toe.R"},
    "tripo_part_3": {"UpperArm.R", "LowerArm.R"},
    "tripo_part_4": {"UpperLeg.R", "LowerLeg.R", "Foot.R", "Toe.R"},
    "tripo_part_6": {
        "Hips", "Spine", "Chest",
        "UpperArm.L", "LowerArm.L", "Hand.L",
        "UpperArm.R", "LowerArm.R", "Hand.R",
        "UpperLeg.L", "LowerLeg.L", "Foot.L",
        "UpperLeg.R", "LowerLeg.R", "Foot.R",
    },
    "tripo_part_8": {
        "Hips", "Spine", "Chest", "Neck", "Head", "CapeRoot",
        "Shoulder.L", "UpperArm.L", "LowerArm.L", "Hand.L",
        "Shoulder.R", "UpperArm.R", "LowerArm.R", "Hand.R",
    },
    "tripo_part_10": {"UpperLeg.L", "LowerLeg.L", "Foot.L", "Toe.L"},
}


def parse_args():
    import sys
    raw = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--report", required=True)
    return parser.parse_args(raw)


def object_world_bounds(obj):
    points = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
    lo = Vector(tuple(min(p[i] for p in points) for i in range(3)))
    hi = Vector(tuple(max(p[i] for p in points) for i in range(3)))
    return lo, hi, (lo + hi) * 0.5


def add_bone(edit_bones, name, head, tail, parent=None, deform=True):
    bone = edit_bones.new(name)
    bone.head = Vector(head)
    bone.tail = Vector(tail)
    bone.use_deform = deform
    bone.use_connect = False
    if parent:
        bone.parent = edit_bones[parent]
    return bone


def build_skeleton(scene, meshes, original_lo, original_hi, z_shift):
    cx = (original_lo.x + original_hi.x) * 0.5
    cy = (original_lo.y + original_hi.y) * 0.5
    height = original_hi.z - original_lo.z

    # The source mesh is centered vertically. Move it so the game root is at
    # floor level while keeping the silhouette and all relative transforms.
    for obj in meshes:
        obj.data.transform(Matrix.Translation(Vector((0.0, 0.0, z_shift))))
        obj.data.update()

    # Tripo's two lower-leg components identify the slightly staggered feet.
    centers = {obj.name: object_world_bounds(obj)[2] for obj in meshes}
    foot_a = centers.get("tripo_part_2", Vector((cx - 0.06, cy - 0.06, original_lo.z + 0.04)))
    if "tripo_part_4" in centers:
        foot_a = (foot_a + centers["tripo_part_4"]) * 0.5
    foot_b = centers.get("tripo_part_10", Vector((cx + 0.06, cy + 0.06, original_lo.z + 0.04)))

    # Character faces +X in the source GLB. Left/right are therefore separated
    # along Y; the positive-Y side is the character's left.
    if foot_a.y >= foot_b.y:
        foot_l, foot_r = foot_a, foot_b
    else:
        foot_l, foot_r = foot_b, foot_a

    def leg_chain(foot):
        dx = foot.x - cx
        dy = foot.y - cy
        return {
            "hip": (cx + dx * 0.32, cy + dy * 0.32, 0.355),
            "knee": (cx + dx * 0.66, cy + dy * 0.66, 0.225),
            "ankle": (cx + dx * 0.92, cy + dy * 0.92, 0.085),
            "toe": (foot.x + 0.075, foot.y, 0.035),
            "tip": (foot.x + 0.105, foot.y, 0.030),
        }

    L = leg_chain(foot_l)
    R = leg_chain(foot_r)

    arm_data = bpy.data.armatures.new("NightDude_Skeleton")
    arm_obj = bpy.data.objects.new("NightDude_Rig", arm_data)
    scene.collection.objects.link(arm_obj)
    bpy.context.view_layer.objects.active = arm_obj
    arm_obj.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm_data.edit_bones

    # Root-to-head axial skeleton. Bone coordinates are in the shifted,
    # ground-origin model space (Z-up in Blender).
    add_bone(eb, "Root", (cx, cy, 0.000), (cx, cy, 0.085), deform=False)
    add_bone(eb, "Hips", (cx, cy, 0.345), (cx, cy, 0.445), "Root")
    add_bone(eb, "Spine", (cx, cy, 0.445), (cx, cy, 0.600), "Hips")
    add_bone(eb, "Chest", (cx, cy, 0.600), (cx, cy, 0.735), "Spine")
    add_bone(eb, "Neck", (cx, cy, 0.735), (cx, cy, 0.835), "Chest")
    add_bone(eb, "Head", (cx, cy, 0.835), (cx, cy, 0.965), "Neck")

    # Arms, with separate upper/lower segments and hands.
    for suffix, side in (("L", 1.0), ("R", -1.0)):
        shoulder = (cx, cy + side * 0.092, 0.725)
        elbow = (cx - 0.005, cy + side * 0.125, 0.535)
        wrist = (cx + 0.005, cy + side * 0.137, 0.395)
        hand_tip = (cx + 0.026, cy + side * 0.139, 0.345)
        add_bone(eb, f"Shoulder.{suffix}", (cx, cy, 0.735), shoulder, "Chest")
        add_bone(eb, f"UpperArm.{suffix}", shoulder, elbow, f"Shoulder.{suffix}")
        add_bone(eb, f"LowerArm.{suffix}", elbow, wrist, f"UpperArm.{suffix}")
        add_bone(eb, f"Hand.{suffix}", wrist, hand_tip, f"LowerArm.{suffix}")

    # Legs and feet. The hip/knee/ankle positions follow the source model's
    # real foot spacing rather than forcing an artificial symmetric stance.
    for suffix, points in (("L", L), ("R", R)):
        add_bone(eb, f"UpperLeg.{suffix}", points["hip"], points["knee"], "Hips")
        add_bone(eb, f"LowerLeg.{suffix}", points["knee"], points["ankle"], f"UpperLeg.{suffix}")
        add_bone(eb, f"Foot.{suffix}", points["ankle"], points["toe"], f"LowerLeg.{suffix}")
        add_bone(eb, f"Toe.{suffix}", points["toe"], points["tip"], f"Foot.{suffix}")

    # Secondary cape chain for the long rear cloth panel.
    add_bone(eb, "CapeRoot", (cx - 0.075, cy - 0.075, 0.745),
             (cx - 0.105, cy - 0.095, 0.535), "Chest")
    add_bone(eb, "CapeMid", (cx - 0.105, cy - 0.095, 0.535),
             (cx - 0.125, cy - 0.110, 0.335), "CapeRoot")
    add_bone(eb, "CapeTip", (cx - 0.125, cy - 0.110, 0.335),
             (cx - 0.145, cy - 0.125, 0.135), "CapeMid")

    bpy.ops.object.mode_set(mode="OBJECT")
    arm_obj.show_in_front = True
    arm_data.display_type = "OCTAHEDRAL"
    arm_obj["rig_version"] = "1.0"
    arm_obj["source_character"] = "nightdude.glb"
    arm_obj["source_forward_axis"] = "+X"
    arm_obj["root_at_floor"] = True

    return arm_obj, {"L": L, "R": R, "center": (cx, cy), "height": height}


def assign_smooth_weights(arm_obj, meshes):
    """Assign stable, joint-aware weights by nearest deform-bone segments."""
    bones = [b for b in arm_obj.data.bones if b.use_deform]
    names = [b.name for b in bones]
    segments = [(np.array(b.head_local[:], dtype=np.float64),
                 np.array(b.tail_local[:], dtype=np.float64)) for b in bones]
    n_bones = len(bones)

    # Blend only between neighboring bones in the hierarchy. This prevents
    # unrelated nearby parts (for example a hand and a thigh) from bleeding.
    adjacency = np.zeros((n_bones, n_bones), dtype=bool)
    by_name = {b.name: i for i, b in enumerate(bones)}
    for i, bone in enumerate(bones):
        if bone.parent and bone.parent.name in by_name:
            j = by_name[bone.parent.name]
            adjacency[i, j] = adjacency[j, i] = True
    for i, bone_a in enumerate(bones):
        for j, bone_b in enumerate(bones):
            if i != j and bone_a.parent and bone_b.parent and bone_a.parent == bone_b.parent:
                adjacency[i, j] = adjacency[j, i] = True

    group_map = {}
    for obj in meshes:
        # The broad straw hat and its small ornaments remain rigidly attached
        # to the head; the long hanging rear panel uses its dedicated cape chain.
        if obj.name in {"tripo_part_7", "tripo_part_0", "tripo_part_5"}:
            group = obj.vertex_groups.new(name="Head")
            group.add(list(range(len(obj.data.vertices))), 1.0, "REPLACE")
            group_map[obj.name] = {"mode": "rigid_head", "vertices": len(obj.data.vertices)}
            mod = obj.modifiers.new(name="NightDude_Skin", type="ARMATURE")
            mod.object = arm_obj
            mod.use_vertex_groups = True
            mod.use_bone_envelopes = False
            mod.use_deform_preserve_volume = True
            obj.parent = arm_obj
            obj.matrix_parent_inverse = arm_obj.matrix_world.inverted()
            continue

        pts = np.empty((len(obj.data.vertices), 3), dtype=np.float64)
        for i, vert in enumerate(obj.data.vertices):
            p = obj.matrix_world @ vert.co
            pts[i] = (p.x, p.y, p.z)

        # Use semantic bone limits for meshes whose geometry overlaps
        # multiple anatomical regions. Unconstrained meshes still use the
        # nearest segment from the full deform skeleton.
        constrained_names = PART_BONE_LIMITS.get(obj.name)
        if constrained_names:
            allowed = [i for i, name in enumerate(names) if name in constrained_names]
            if not allowed:
                raise RuntimeError(f"No valid deform bones for constrained mesh {obj.name}")
        else:
            allowed = list(range(n_bones))

        distances = np.empty((len(pts), len(allowed)), dtype=np.float64)
        for col, bone_index in enumerate(allowed):
            a, b = segments[bone_index]
            ab = b - a
            denom = float(np.dot(ab, ab)) + 1e-12
            t = np.clip(np.sum((pts - a) * ab, axis=1) / denom, 0.0, 1.0)
            nearest = a + t[:, None] * ab
            distances[:, col] = np.linalg.norm(pts - nearest, axis=1)

        # Two influences at most. Neighbor blending is active only near a
        # joint, which keeps hats, belts, scabbards and armor from smearing.
        order = np.argsort(distances, axis=1)[:, :2]
        first_col = order[:, 0]
        second_col = order[:, 1]
        first_global = np.asarray(allowed, dtype=np.int32)[first_col]
        second_global = np.asarray(allowed, dtype=np.int32)[second_col]
        d1 = distances[np.arange(len(pts)), first_col]
        d2 = distances[np.arange(len(pts)), second_col]
        can_blend = adjacency[first_global, second_global] & ((d2 - d1) < 0.035)
        w1 = np.ones(len(pts), dtype=np.float64)
        w2 = np.zeros(len(pts), dtype=np.float64)
        denom = d1 + d2 + 1e-9
        w1[can_blend] = d2[can_blend] / denom[can_blend]
        w2[can_blend] = 1.0 - w1[can_blend]

        obj_groups = {}
        for global_index, name in enumerate(names):
            idx1 = np.where((first_global == global_index) & (w1 > 0.0))[0]
            idx2 = np.where((second_global == global_index) & (w2 > 0.0))[0]
            indices = np.concatenate((idx1, idx2))
            if len(indices) == 0:
                continue
            weights = np.concatenate((w1[idx1], w2[idx2]))
            group = obj.vertex_groups.new(name=name)
            # Blender's VertexGroup.add accepts one scalar weight per batch.
            # Quantize to 0.001 so thousands of vertices can be assigned in
            # one call while retaining smooth joint blending.
            weights_q = np.clip(np.round(weights, 3), 0.001, 1.0)
            for weight in np.unique(weights_q):
                selected = indices[weights_q == weight]
                group.add(selected.tolist(), float(weight), "REPLACE")
            obj_groups[name] = len(indices)

        # The construction above assigns every vertex to one or two nearby,
        # anatomically allowed bones. Keep per-group coverage in the report
        # so a bad binding is visible instead of hidden behind a group count.
        group_map[obj.name] = {
            "mode": "segment_distance",
            "vertices": len(pts),
            "groups": sorted(obj_groups),
            "group_vertex_counts": obj_groups,
            "allowed_bones": sorted(constrained_names) if constrained_names else "all_deform_bones",
        }

        mod = obj.modifiers.new(name="NightDude_Skin", type="ARMATURE")
        mod.object = arm_obj
        mod.use_vertex_groups = True
        mod.use_bone_envelopes = False
        mod.use_deform_preserve_volume = True
        obj.parent = arm_obj
        obj.matrix_parent_inverse = arm_obj.matrix_world.inverted()

    return group_map


def axis_angle_for_bone(arm_obj, bone_name, world_axis, degrees):
    bone = arm_obj.data.bones[bone_name]
    local_axis = bone.matrix_local.to_3x3().inverted() @ Vector(world_axis)
    return Quaternion(local_axis.normalized(), math.radians(degrees))


def evaluated_min_world_z(obj):
    """Return the lowest evaluated (armature-deformed) vertex in world space."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        matrix_world = evaluated.matrix_world
        return min((matrix_world @ vertex.co).z for vertex in mesh.vertices)
    finally:
        evaluated.to_mesh_clear()


def create_animation(arm_obj, scene, name, frame_count, pose_fn, meshes=None, foot_lock=False):
    action = bpy.data.actions.new(name=name)
    action.use_fake_user = True
    arm_obj.animation_data_create()
    arm_obj.animation_data.action = action

    hips_up_local = (arm_obj.data.bones["Hips"].matrix_local.to_3x3().inverted()
                     @ Vector((0.0, 0.0, 1.0))).normalized()

    mesh_by_name = {obj.name: obj for obj in (meshes or [])}
    if foot_lock and not {"tripo_part_2", "tripo_part_10"}.issubset(mesh_by_name):
        raise RuntimeError("WALK foot locking requires both sole meshes: tripo_part_2 and tripo_part_10")

    animated_bones = set()
    contact_corrections = []

    for frame in range(1, frame_count + 1):
        phase = 2.0 * math.pi * (frame - 1) / (frame_count - 1)
        scene.frame_set(frame)

        for pose_bone in arm_obj.pose.bones:
            pose_bone.rotation_mode = "QUATERNION"
            pose_bone.rotation_quaternion = Quaternion((1.0, 0.0, 0.0, 0.0))
            pose_bone.location = (0.0, 0.0, 0.0)

        pose = pose_fn(phase)
        for bone_name, axis, angle in pose.get("rotations", []):
            pb = arm_obj.pose.bones[bone_name]
            pb.rotation_mode = "QUATERNION"
            pb.rotation_quaternion = axis_angle_for_bone(arm_obj, bone_name, axis, angle)
            pb.keyframe_insert(data_path="rotation_quaternion", frame=frame, group=bone_name)
            if abs(angle) > 1e-5:
                animated_bones.add(bone_name)

        hips = arm_obj.pose.bones["Hips"]
        bob = pose.get("bob", 0.0)
        if foot_lock:
            # Alternate the planted foot with the gait. The knee flexion is
            # authored in the lift direction; this correction then keeps the
            # stance shoe on the floor instead of letting the whole character
            # float during the support phase.
            stance = pose.get("stance", "R" if math.sin(phase) >= 0.0 else "L")
            sole_name = "tripo_part_2" if stance == "R" else "tripo_part_10"
            hips.location = (0.0, 0.0, 0.0)
            bpy.context.view_layer.update()
            sole_min_z = evaluated_min_world_z(mesh_by_name[sole_name])
            correction = max(-0.06, min(0.06, -sole_min_z))
            bob += correction
            contact_corrections.append(abs(correction))
        hips.location = hips_up_local * bob
        hips.keyframe_insert(data_path="location", frame=frame, group="Hips")

    # Blender 5 stores channels in layered/slotted actions rather than the
    # legacy Action.fcurves collection. Keyframe insertion uses Bezier curves
    # by default; keep that native representation for the glTF exporter.

    action["loop"] = True
    action["clip_name"] = name
    action["animated_bones"] = json.dumps(sorted(animated_bones))
    action["foot_contact_lock"] = bool(foot_lock)
    action["max_foot_contact_correction"] = max(contact_corrections, default=0.0)
    return action


def build_animations(arm_obj, scene, meshes):
    def idle(phase):
        s = math.sin(phase)
        return {
            "bob": 0.0045 * (0.5 + 0.5 * s),
            "rotations": [
                ("Chest", (0, 1, 0), 0.8 * s),
                ("Head", (0, 0, 1), 0.9 * math.sin(phase + 0.6)),
                ("CapeRoot", (0, 1, 0), 1.5 * s),
                ("CapeMid", (0, 1, 0), 2.0 * math.sin(phase + 0.35)),
                ("CapeTip", (0, 1, 0), 2.8 * math.sin(phase + 0.7)),
            ],
        }

    def walk(phase):
        s = math.sin(phase)
        c = math.cos(phase)
        return {
            # Vertical position is corrected from the evaluated stance shoe
            # after posing, not guessed from a sine wave.
            "bob": 0.0,
            "stance": "R" if (s >= 0.0 or phase >= 2.0 * math.pi - 1e-6) else "L",
            "rotations": [
                ("Hips", (0, 1, 0), 1.8 * s),
                ("Spine", (0, 1, 0), -1.8 * s),
                ("Chest", (0, 0, 1), 2.0 * s),
                ("UpperLeg.L", (0, 1, 0), -28.0 * s),
                ("UpperLeg.R", (0, 1, 0), 28.0 * s),
                # Negative knee flexion lifts the swing foot. The previous
                # positive sign extended the knee and made both shoes float.
                ("LowerLeg.L", (0, 1, 0), -31.0 * max(0.0, s)),
                ("LowerLeg.R", (0, 1, 0), -31.0 * max(0.0, -s)),
                ("Foot.L", (0, 1, 0), 10.0 * s - 5.0 * max(0.0, s)),
                ("Foot.R", (0, 1, 0), -10.0 * s - 5.0 * max(0.0, -s)),
                ("UpperArm.L", (0, 0, 1), 20.0 * s),
                ("UpperArm.R", (0, 0, 1), -20.0 * s),
                ("LowerArm.L", (0, 0, 1), 12.0 + 9.0 * max(0.0, -s)),
                ("LowerArm.R", (0, 0, 1), 12.0 + 9.0 * max(0.0, s)),
                ("CapeRoot", (0, 1, 0), 4.5 * s),
                ("CapeMid", (0, 1, 0), 8.0 * s + 1.8 * c),
                ("CapeTip", (0, 1, 0), 12.0 * s + 2.8 * c),
            ],
        }

    def run(phase):
        s = math.sin(phase)
        c = math.cos(phase)
        return {
            "bob": 0.024 * (0.5 - 0.5 * math.cos(2.0 * phase)),
            "rotations": [
                ("Hips", (0, 1, 0), 7.0 + 2.0 * s),
                ("Spine", (0, 1, 0), 4.0 - 1.6 * s),
                ("Chest", (0, 0, 1), 3.8 * s),
                ("UpperLeg.L", (0, 1, 0), -39.0 * s),
                ("UpperLeg.R", (0, 1, 0), 39.0 * s),
                ("LowerLeg.L", (0, 1, 0), -60.0 * max(0.0, s)),
                ("LowerLeg.R", (0, 1, 0), -60.0 * max(0.0, -s)),
                ("Foot.L", (0, 1, 0), 18.0 * s - 8.0 * max(0.0, s)),
                ("Foot.R", (0, 1, 0), -18.0 * s - 8.0 * max(0.0, -s)),
                ("UpperArm.L", (0, 0, 1), 31.0 * s),
                ("UpperArm.R", (0, 0, 1), -31.0 * s),
                ("LowerArm.L", (0, 0, 1), 24.0 + 18.0 * max(0.0, -s)),
                ("LowerArm.R", (0, 0, 1), 24.0 + 18.0 * max(0.0, s)),
                ("CapeRoot", (0, 1, 0), 7.0 * s),
                ("CapeMid", (0, 1, 0), 12.0 * s + 2.5 * c),
                ("CapeTip", (0, 1, 0), 18.0 * s + 3.5 * c),
            ],
        }

    actions = [
        create_animation(arm_obj, scene, "IDLE", 49, idle, meshes=meshes),  # 2.0 s at 24 fps
        create_animation(arm_obj, scene, "WALK", 25, walk, meshes=meshes, foot_lock=True),  # 1.0 s at 24 fps
        create_animation(arm_obj, scene, "RUN", 17, run, meshes=meshes),    # 0.667 s at 24 fps
    ]

    # Store every clip as an independent NLA track for glTF export.
    arm_obj.animation_data.action = None
    for action in actions:
        track = arm_obj.animation_data.nla_tracks.new()
        track.name = action.name
        strip = track.strips.new(action.name, 1, action)
        strip.action_frame_start = action.frame_range[0]
        strip.action_frame_end = action.frame_range[1]
        strip.blend_type = "REPLACE"
        strip.extrapolation = "NOTHING"
        track.mute = False

    scene.render.fps = 24
    scene.frame_start = 1
    scene.frame_end = 49
    scene.frame_set(1)
    return actions


def export_and_validate(arm_obj, meshes, output_path):
    output_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    arm_obj.select_set(True)
    for obj in meshes:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj

    options = {
        "filepath": str(output_path),
        "export_format": "GLB",
        "use_selection": True,
        "export_animations": True,
        "export_animation_mode": "NLA_TRACKS",
        "export_nla_strips": True,
        "export_force_sampling": True,
        "export_frame_step": 1,
        "export_skins": True,
        "export_texcoords": True,
        "export_normals": True,
        "export_tangents": True,
        "export_materials": "EXPORT",
        "export_image_format": "AUTO",
        "export_cameras": False,
        "export_lights": False,
        "export_yup": True,
        "export_apply": False,
    }
    available = {p.identifier for p in bpy.ops.export_scene.gltf.get_rna_type().properties}
    filtered = {k: v for k, v in options.items() if k in available}
    bpy.ops.export_scene.gltf(**filtered)

    raw = output_path.read_bytes()
    if len(raw) < 20 or raw[:4] != b"glTF":
        raise RuntimeError("Export did not create a valid GLB header")
    version, total_len = struct.unpack_from("<II", raw, 4)
    chunk_len, chunk_type = struct.unpack_from("<I4s", raw, 12)
    if version != 2 or chunk_type != b"JSON":
        raise RuntimeError("Unexpected GLB version or JSON chunk")
    doc = json.loads(raw[20:20 + chunk_len].decode("utf-8"))
    skins = doc.get("skins", [])
    animations = doc.get("animations", [])
    mesh_primitives = [
        p for m in doc.get("meshes", []) for p in m.get("primitives", [])
    ]
    skinned_primitives = [
        p for p in mesh_primitives
        if "JOINTS_0" in p.get("attributes", {}) and "WEIGHTS_0" in p.get("attributes", {})
    ]
    clip_names = [a.get("name", "") for a in animations]
    required = {"IDLE", "WALK", "RUN"}
    missing = sorted(required - set(clip_names))
    report = {
        "source": "assets/ninja.zip :: source/nightdude.glb",
        "output": str(output_path),
        "size_bytes": len(raw),
        "gltf_version": version,
        "mesh_objects": len(meshes),
        "mesh_primitives": len(mesh_primitives),
        "skinned_primitives": len(skinned_primitives),
        "skins": len(skins),
        "joint_count": len(skins[0].get("joints", [])) if skins else 0,
        "animations": [{"name": a.get("name"), "channels": len(a.get("channels", []))}
                       for a in animations],
        "expected_clips": ["IDLE", "WALK", "RUN"],
        "missing_clips": missing,
        "fps": 24,
        "source_forward_axis": "+X",
        "root_origin": "floor",
        "source_geometry_preserved": True,
    }
    if len(skins) < 1:
        raise RuntimeError("Validation failed: exported GLB contains no skin")
    if len(skinned_primitives) < 1:
        raise RuntimeError("Validation failed: no mesh primitive has JOINTS_0/WEIGHTS_0")
    if missing:
        raise RuntimeError("Validation failed: missing animation clips " + ", ".join(missing))
    return report


def main():
    args = parse_args()
    archive = pathlib.Path(args.archive).resolve()
    output = pathlib.Path(args.output).resolve()
    report_path = pathlib.Path(args.report).resolve()
    # Reset Blender before extraction: read_factory_settings may clean its own
    # managed temp directory, so keep the unpacked source alongside the output.
    bpy.ops.wm.read_factory_settings(use_empty=True)
    temp_dir = (output.parent / "_nightdude_source").resolve()
    temp_dir.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(archive) as zf:
        zf.extractall(temp_dir)
    source_glb = (temp_dir / "source" / "nightdude.glb").resolve()
    if not source_glb.is_file():
        raise FileNotFoundError(f"Expected source GLB was not found: {source_glb}")
    if source_glb.stat().st_size < 20:
        raise RuntimeError(f"Source GLB is unexpectedly small: {source_glb}")

    print(f"Importing source character from {source_glb} ({source_glb.stat().st_size:,} bytes)")
    bpy.ops.import_scene.gltf(filepath=str(source_glb))
    meshes = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
    if not meshes:
        raise RuntimeError("Source GLB imported without mesh objects")

    all_points = []
    for obj in meshes:
        lo, hi, _ = object_world_bounds(obj)
        all_points.extend((lo, hi))
    original_lo = Vector(tuple(min(p[i] for p in all_points) for i in range(3)))
    original_hi = Vector(tuple(max(p[i] for p in all_points) for i in range(3)))
    z_shift = -original_lo.z

    scene = bpy.context.scene
    arm_obj, skeleton_info = build_skeleton(scene, meshes, original_lo, original_hi, z_shift)
    weight_report = assign_smooth_weights(arm_obj, meshes)
    actions = build_animations(arm_obj, scene, meshes)
    validation_report = export_and_validate(arm_obj, meshes, output)

    validation_report.update({
        "source_bounds": {
            "min": [round(float(v), 6) for v in original_lo],
            "max": [round(float(v), 6) for v in original_hi],
        },
        "source_height": round(float(skeleton_info["height"]), 6),
        "bone_names": [b.name for b in arm_obj.data.bones],
        "bone_count": len(arm_obj.data.bones),
        "weight_assignment": weight_report,
        "clip_durations_seconds": {"IDLE": 2.0, "WALK": 1.0, "RUN": round(16 / 24, 3)},
        "animation_rig_audit": [
            {
                "name": action.name,
                "animated_bones": json.loads(action.get("animated_bones", "[]")),
                "foot_contact_lock": bool(action.get("foot_contact_lock", False)),
                "max_foot_contact_correction": round(float(action.get("max_foot_contact_correction", 0.0)), 5),
            }
            for action in actions
        ],
    })
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(validation_report, indent=2), encoding="utf-8")
    print(json.dumps(validation_report, indent=2))


if __name__ == "__main__":
    main()

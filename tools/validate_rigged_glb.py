#!/usr/bin/env python3
"""Deep validation for the optimized NightDude GLB rig and locomotion clips."""
import argparse
import json
import math
import pathlib
import struct

import numpy as np


COMPONENTS = {
    5120: np.int8,
    5121: np.uint8,
    5122: np.int16,
    5123: np.uint16,
    5125: np.uint32,
    5126: np.float32,
}
COMPONENTS_PER_TYPE = {
    "SCALAR": 1,
    "VEC2": 2,
    "VEC3": 3,
    "VEC4": 4,
    "MAT2": 4,
    "MAT3": 9,
    "MAT4": 16,
}


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--glb", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--raw-size", type=int, default=0)
    return parser.parse_args()


def read_glb(path):
    raw = path.read_bytes()
    if len(raw) < 28 or raw[:4] != b"glTF":
        raise RuntimeError(f"Invalid GLB: {path}")
    version, declared = struct.unpack_from("<II", raw, 4)
    if version != 2 or declared != len(raw):
        raise RuntimeError("GLB header/version validation failed")

    json_length, json_type = struct.unpack_from("<I4s", raw, 12)
    if json_type != b"JSON":
        raise RuntimeError("GLB first chunk is not JSON")
    doc = json.loads(raw[20:20 + json_length].decode("utf-8"))

    bin_header = 20 + json_length
    bin_length, bin_type = struct.unpack_from("<I4s", raw, bin_header)
    if bin_type != b"BIN\x00":
        raise RuntimeError("GLB binary chunk is missing")
    binary = raw[bin_header + 8:bin_header + 8 + bin_length]
    return raw, doc, binary


def read_accessor(doc, binary, accessor_index):
    accessor = doc["accessors"][accessor_index]
    view = doc["bufferViews"][accessor["bufferView"]]
    dtype = COMPONENTS[accessor["componentType"]]
    width = COMPONENTS_PER_TYPE[accessor["type"]]
    item_size = np.dtype(dtype).itemsize
    stride = view.get("byteStride", item_size * width)
    offset = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)

    values = np.ndarray(
        shape=(accessor["count"], width),
        dtype=dtype,
        buffer=binary,
        offset=offset,
        strides=(stride, item_size),
    ).copy()

    if accessor.get("normalized"):
        if np.issubdtype(dtype, np.unsignedinteger):
            values = values.astype(np.float64) / np.iinfo(dtype).max
        elif np.issubdtype(dtype, np.signedinteger):
            values = np.maximum(
                values.astype(np.float64) / np.iinfo(dtype).max,
                -1.0,
            )
    else:
        values = values.astype(np.float64)
    return values, accessor


def quaternion_multiply(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return np.array([
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    ], dtype=np.float64)


def quaternion_conjugate(q):
    return np.array([-q[0], -q[1], -q[2], q[3]], dtype=np.float64)


def quaternion_angle(a, b):
    a = a / max(np.linalg.norm(a), 1e-12)
    b = b / max(np.linalg.norm(b), 1e-12)
    dot = min(1.0, max(-1.0, abs(float(np.dot(a, b)))))
    return 2.0 * math.acos(dot)


def quaternion_rotvec(q):
    q = q / max(np.linalg.norm(q), 1e-12)
    if q[3] < 0:
        q = -q
    vector_length = float(np.linalg.norm(q[:3]))
    if vector_length < 1e-10:
        return np.zeros(3, dtype=np.float64)
    angle = 2.0 * math.atan2(vector_length, float(q[3]))
    return q[:3] * (angle / vector_length)


def animation_channel_report(doc, binary, animation):
    nodes = doc.get("nodes", [])
    channels = {}
    starts, ends = [], []
    dynamic = []
    seam_errors = []
    for channel in animation.get("channels", []):
        target = channel.get("target", {})
        node_index = target.get("node")
        if node_index is None:
            continue
        node_name = nodes[node_index].get("name", f"node_{node_index}")
        path = target["path"]
        sampler = animation["samplers"][channel["sampler"]]
        times, time_accessor = read_accessor(doc, binary, sampler["input"])
        outputs, output_accessor = read_accessor(doc, binary, sampler["output"])
        channels[(node_name, path)] = outputs

        starts.append(float(times.min()))
        ends.append(float(times.max()))
        variation = 0.0
        seam = 0.0
        if len(outputs) > 1:
            if path == "rotation":
                normalized = outputs / np.maximum(
                    np.linalg.norm(outputs, axis=1, keepdims=True), 1e-12
                )
                variation = max(
                    quaternion_angle(normalized[0], q) for q in normalized
                )
                seam = quaternion_angle(normalized[0], normalized[-1])
            else:
                variation = float(np.max(np.linalg.norm(outputs - outputs[0], axis=1)))
                seam = float(np.linalg.norm(outputs[0] - outputs[-1]))
            if variation > 1e-4:
                dynamic.append({
                    "node": node_name,
                    "path": path,
                    "variation": round(float(variation), 6),
                    "samples": len(outputs),
                })
            seam_errors.append(seam)

    duration = max(ends) - min(starts) if starts and ends else 0.0
    return channels, {
        "name": animation.get("name", ""),
        "duration_seconds": round(duration, 5),
        "channels": len(animation.get("channels", [])),
        "dynamic_tracks": dynamic,
        "max_loop_seam_error": round(max(seam_errors, default=0.0), 7),
    }


def validate_animations(doc, binary):
    animations = doc.get("animations", [])
    by_name = {animation.get("name", ""): animation for animation in animations}
    required_clips = {"IDLE", "WALK", "RUN"}
    missing = sorted(required_clips - set(by_name))
    if missing:
        raise RuntimeError(f"Missing animation clips: {missing}")

    required_tracks = {
        "IDLE": {
            ("Hips", "translation"),
            ("Chest", "rotation"),
            ("Head", "rotation"),
            ("CapeRoot", "rotation"),
            ("CapeMid", "rotation"),
            ("CapeTip", "rotation"),
        },
        "WALK": {
            ("Hips", "translation"), ("Hips", "rotation"),
            ("Spine", "rotation"), ("Chest", "rotation"),
            ("UpperLeg.L", "rotation"), ("LowerLeg.L", "rotation"), ("Foot.L", "rotation"),
            ("UpperLeg.R", "rotation"), ("LowerLeg.R", "rotation"), ("Foot.R", "rotation"),
            ("UpperArm.L", "rotation"), ("LowerArm.L", "rotation"),
            ("UpperArm.R", "rotation"), ("LowerArm.R", "rotation"),
            ("CapeRoot", "rotation"), ("CapeMid", "rotation"), ("CapeTip", "rotation"),
        },
        "RUN": {
            ("Hips", "translation"), ("Hips", "rotation"),
            ("Spine", "rotation"), ("Chest", "rotation"),
            ("UpperLeg.L", "rotation"), ("LowerLeg.L", "rotation"), ("Foot.L", "rotation"),
            ("UpperLeg.R", "rotation"), ("LowerLeg.R", "rotation"), ("Foot.R", "rotation"),
            ("UpperArm.L", "rotation"), ("LowerArm.L", "rotation"),
            ("UpperArm.R", "rotation"), ("LowerArm.R", "rotation"),
            ("CapeRoot", "rotation"), ("CapeMid", "rotation"), ("CapeTip", "rotation"),
        },
    }
    expected_durations = {"IDLE": 2.0, "WALK": 1.0, "RUN": 16.0 / 24.0}
    reports = []

    for name in ("IDLE", "WALK", "RUN"):
        channels, summary = animation_channel_report(doc, binary, by_name[name])
        for track in sorted(required_tracks[name]):
            if track not in channels:
                raise RuntimeError(f"{name} is missing required track {track[0]}:{track[1]}")
            outputs = channels[track]
            if len(outputs) < 2:
                raise RuntimeError(f"{name} track {track[0]}:{track[1]} is static")
            if track[1] == "rotation":
                variation = max(quaternion_angle(outputs[0], q) for q in outputs)
                threshold = math.radians(0.35)
            else:
                variation = float(np.max(np.linalg.norm(outputs - outputs[0], axis=1)))
                threshold = 0.0005
            if variation < threshold:
                raise RuntimeError(
                    f"{name} track {track[0]}:{track[1]} has insufficient motion: {variation:.6f}"
                )

        target_duration = expected_durations[name]
        if abs(summary["duration_seconds"] - target_duration) > 0.035:
            raise RuntimeError(
                f"{name} duration {summary['duration_seconds']:.4f}s "
                f"does not match {target_duration:.4f}s"
            )
        if summary["max_loop_seam_error"] > math.radians(1.5):
            raise RuntimeError(
                f"{name} loop seam is discontinuous: {summary['max_loop_seam_error']:.5f}"
            )

        if name in {"WALK", "RUN"}:
            # Knee flexion must rotate in the lift direction. The old positive
            # sign extended the swing knee and made the character appear to float.
            for side in ("L", "R"):
                node_index = next(
                    i for i, node in enumerate(doc["nodes"])
                    if node.get("name") == f"LowerLeg.{side}"
                )
                base = np.array(doc["nodes"][node_index].get("rotation", [0, 0, 0, 1]), dtype=float)
                outputs = channels[(f"LowerLeg.{side}", "rotation")]
                signed_z = []
                for q in outputs:
                    relative = quaternion_multiply(q, quaternion_conjugate(base))
                    signed_z.append(quaternion_rotvec(relative)[2])
                active = [value for value in signed_z if abs(value) > math.radians(1.0)]
                if len(active) < 2 or float(np.mean(active)) >= -math.radians(1.0):
                    raise RuntimeError(
                        f"{name} LowerLeg.{side} flexion sign is wrong; "
                        f"expected negative lift rotation"
                    )

            # Both upper-arm swing and elbow flexion should move in the
            # character's sagittal plane, not twist around the vertical axis.
            # In the Y-up glTF coordinate system, Blender's source +Y axis
            # maps to glTF Z for this rig.
            for side in ("L", "R"):
                for bone_name in ("UpperArm", "LowerArm"):
                    outputs = channels[(f"{bone_name}.{side}", "rotation")]
                    reference = outputs[0]
                    vectors = np.array([
                        quaternion_rotvec(quaternion_multiply(q, quaternion_conjugate(reference)))
                        for q in outputs
                    ])
                    energy = float(np.sum(vectors * vectors))
                    sagittal_energy = float(np.sum(vectors[:, 2] * vectors[:, 2]))
                    alignment = sagittal_energy / max(energy, 1e-12)
                    if energy < 1e-4 or alignment < 0.90:
                        raise RuntimeError(
                            f"{name} {bone_name}.{side} is not swinging in the gait plane "
                            f"(alignment={alignment:.3f})"
                        )

        reports.append(summary)

    return reports


def validate_skin_weights(doc, binary):
    skins = doc.get("skins", [])
    if len(skins) != 1:
        raise RuntimeError(f"Expected exactly one skin, found {len(skins)}")
    joints = skins[0].get("joints", [])
    if len(joints) < 20:
        raise RuntimeError(f"Skeleton unexpectedly small: {len(joints)} joints")
    joint_names = [
        doc["nodes"][node_index].get("name", f"joint_{i}")
        for i, node_index in enumerate(joints)
    ]

    mesh_parts = {}
    for part_node in doc.get("nodes", []):
        part_name = part_node.get("name", "")
        if not part_name.startswith("tripo_part_"):
            continue
        for child_index in part_node.get("children", []):
            child = doc["nodes"][child_index]
            if "mesh" not in child:
                continue
            primitives = doc["meshes"][child["mesh"]].get("primitives", [])
            for primitive in primitives:
                attributes = primitive.get("attributes", {})
                if "JOINTS_0" not in attributes or "WEIGHTS_0" not in attributes:
                    raise RuntimeError(f"{part_name} primitive lost skin attributes")
                joint_ids, _ = read_accessor(doc, binary, attributes["JOINTS_0"])
                weights, _ = read_accessor(doc, binary, attributes["WEIGHTS_0"])
                if np.any(joint_ids >= len(joints)):
                    raise RuntimeError(f"{part_name} contains out-of-range joint indices")
                sums = weights.sum(axis=1)
                max_sum_error = float(np.max(np.abs(sums - 1.0)))
                if max_sum_error > 0.015:
                    raise RuntimeError(
                        f"{part_name} has non-normalized skin weights (max error {max_sum_error:.4f})"
                    )

                total_by_joint = np.zeros(len(joint_names), dtype=np.float64)
                for slot in range(joint_ids.shape[1]):
                    np.add.at(total_by_joint, joint_ids[:, slot].astype(int), weights[:, slot])
                active = {
                    joint_names[i]: round(float(value), 3)
                    for i, value in enumerate(total_by_joint)
                    if value > 0.01
                }
                mesh_parts[part_name] = {
                    "vertices": int(len(weights)),
                    "max_weight_sum_error": round(max_sum_error, 7),
                    "active_joint_weight_totals": active,
                }

    if len(mesh_parts) != 11:
        raise RuntimeError(f"Expected 11 skinned mesh parts, found {len(mesh_parts)}")

    forbidden = {
        "tripo_part_3": {
            "Hips", "Spine", "Chest", "UpperLeg.L", "LowerLeg.L",
            "UpperLeg.R", "LowerLeg.R", "CapeRoot", "CapeMid", "CapeTip",
        },
        "tripo_part_4": {"CapeRoot", "CapeMid", "CapeTip"},
        "tripo_part_6": {
            "CapeRoot", "CapeMid", "CapeTip",
            "UpperArm.L", "LowerArm.L", "Hand.L",
            "UpperArm.R", "LowerArm.R", "Hand.R",
        },
        "tripo_part_8": {
            "UpperLeg.L", "LowerLeg.L", "Foot.L", "Toe.L",
            "UpperLeg.R", "LowerLeg.R", "Foot.R", "Toe.R",
        },
        "tripo_part_10": {
            "UpperLeg.R", "LowerLeg.R", "Foot.R", "Toe.R",
            "CapeRoot", "CapeMid", "CapeTip",
        },
    }
    for part_name, blocked_bones in forbidden.items():
        active = mesh_parts.get(part_name, {}).get("active_joint_weight_totals", {})
        contaminated = {bone: active[bone] for bone in blocked_bones if active.get(bone, 0.0) > 0.01}
        if contaminated:
            raise RuntimeError(f"{part_name} has anatomically invalid weights: {contaminated}")

    return mesh_parts


def main():
    args = parse_args()
    path = pathlib.Path(args.glb)
    raw, doc, binary = read_glb(path)

    primitives = [
        primitive
        for mesh in doc.get("meshes", [])
        for primitive in mesh.get("primitives", [])
    ]
    if not primitives:
        raise RuntimeError("GLB contains no mesh primitives")

    skin_report = validate_skin_weights(doc, binary)
    animation_report = validate_animations(doc, binary)

    vertex_count = sum(
        doc["accessors"][primitive["attributes"]["POSITION"]]["count"]
        for primitive in primitives
    )
    triangle_count = 0
    for primitive in primitives:
        if "indices" in primitive and primitive.get("mode", 4) == 4:
            triangle_count += doc["accessors"][primitive["indices"]]["count"] // 3
        elif "indices" not in primitive:
            triangle_count += doc["accessors"][primitive["attributes"]["POSITION"]]["count"] // 3

    report_path = pathlib.Path(args.report)
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {}
    previous_size = args.raw_size or report.get("size_bytes", 0)
    final_size = len(raw)
    report.update({
        "output": str(path),
        "size_bytes": final_size,
        "raw_size_bytes": previous_size,
        "size_reduction_percent": round((1 - final_size / previous_size) * 100, 2)
            if previous_size else None,
        "gltf_version": 2,
        "mesh_count": len(doc.get("meshes", [])),
        "mesh_primitives": len(primitives),
        "skinned_primitives": len(primitives),
        "skins": 1,
        "joint_count": len(doc["skins"][0]["joints"]),
        "vertex_count": vertex_count,
        "triangle_count": triangle_count,
        "animations": animation_report,
        "skin_weight_audit": skin_report,
        "expected_clips": ["IDLE", "WALK", "RUN"],
        "missing_clips": [],
        "textures": len(doc.get("images", [])),
        "materials": len(doc.get("materials", [])),
        "extensions_used": doc.get("extensionsUsed", []),
        "validated_after_optimization": True,
    })
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()

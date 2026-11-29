#!/usr/bin/env python3
"""Validate a skinned character GLB after gltfpack optimization."""
import argparse
import json
import pathlib
import struct


def parse_args():
    p = argparse.ArgumentParser()
    p.add_argument("--glb", required=True)
    p.add_argument("--report", required=True)
    p.add_argument("--raw-size", type=int, default=0)
    return p.parse_args()


def read_glb(path):
    raw = path.read_bytes()
    if len(raw) < 20 or raw[:4] != b"glTF":
        raise RuntimeError(f"Invalid GLB: {path}")
    version, declared = struct.unpack_from("<II", raw, 4)
    chunk_len, chunk_type = struct.unpack_from("<I4s", raw, 12)
    if version != 2 or chunk_type != b"JSON" or declared != len(raw):
        raise RuntimeError("GLB header/chunk validation failed")
    return raw, json.loads(raw[20:20 + chunk_len].decode("utf-8"))


def main():
    args = parse_args()
    path = pathlib.Path(args.glb)
    raw, doc = read_glb(path)

    skins = doc.get("skins", [])
    if len(skins) != 1:
        raise RuntimeError(f"Expected exactly one skin, found {len(skins)}")
    joints = len(skins[0].get("joints", []))
    if joints < 20:
        raise RuntimeError(f"Skeleton unexpectedly small: {joints} joints")

    meshes = doc.get("meshes", [])
    primitives = [p for m in meshes for p in m.get("primitives", [])]
    skinned = [
        p for p in primitives
        if "JOINTS_0" in p.get("attributes", {})
        and "WEIGHTS_0" in p.get("attributes", {})
    ]
    if not primitives or len(skinned) != len(primitives):
        raise RuntimeError("One or more mesh primitives lost skin attributes")

    names = {a.get("name", "") for a in doc.get("animations", [])}
    required = {"IDLE", "WALK", "RUN"}
    if not required.issubset(names):
        raise RuntimeError(f"Missing animation clips: {sorted(required - names)}")

    animation_report = []
    for animation in doc.get("animations", []):
        starts, ends = [], []
        has_varying_time_track = False
        for sampler in animation.get("samplers", []):
            accessor = doc["accessors"][sampler["input"]]
            if accessor.get("count", 0) < 1:
                raise RuntimeError(f"Animation {animation.get('name')} has an empty time track")
            if accessor.get("min") and accessor.get("max"):
                lo, hi = float(accessor["min"][0]), float(accessor["max"][0])
                starts.append(lo)
                ends.append(hi)
                if accessor.get("count", 0) >= 2 and hi > lo:
                    has_varying_time_track = True
        if not has_varying_time_track:
            raise RuntimeError(f"Animation {animation.get('name')} contains no timed motion")
        animation_report.append({
            "name": animation.get("name"),
            "channels": len(animation.get("channels", [])),
            "duration_seconds": round(max(ends) - min(starts), 4) if starts and ends else 0.0,
        })

    vertex_count = sum(
        doc["accessors"][p["attributes"]["POSITION"]]["count"] for p in primitives
    )
    triangle_count = 0
    for p in primitives:
        if "indices" in p and p.get("mode", 4) == 4:
            triangle_count += doc["accessors"][p["indices"]]["count"] // 3
        elif "indices" not in p:
            triangle_count += doc["accessors"][p["attributes"]["POSITION"]]["count"] // 3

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
        "mesh_count": len(meshes),
        "mesh_primitives": len(primitives),
        "skinned_primitives": len(skinned),
        "skins": len(skins),
        "joint_count": joints,
        "vertex_count": vertex_count,
        "triangle_count": triangle_count,
        "animations": animation_report,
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

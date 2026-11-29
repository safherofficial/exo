import argparse
import json
import math
import pathlib
import struct
import zipfile

import bpy
from mathutils import Vector

def args_after_double_dash():
    import sys
    raw = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--archive", required=True)
    p.add_argument("--output", required=True)
    return p.parse_args(raw)

def world_bounds(objects):
    points = []
    for obj in objects:
        if obj.type != "MESH":
            continue
        points.extend(obj.matrix_world @ Vector(corner) for corner in obj.bound_box)
    if not points:
        raise RuntimeError("No mesh vertices found in imported GLB")
    minimum = Vector((min(v[i] for v in points) for i in range(3)))
    maximum = Vector((max(v[i] for v in points) for i in range(3)))
    return minimum, maximum

def aim_camera(camera, target, location):
    camera.location = location
    direction = Vector(target) - camera.location
    camera.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()

def main():
    a = args_after_double_dash()
    archive = pathlib.Path(a.archive)
    out = pathlib.Path(a.output)
    out.mkdir(parents=True, exist_ok=True)
    extract = out / "source"
    extract.mkdir(exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        z.extract("source/nightdude.glb", extract)
        for info in z.infolist():
            if info.filename.startswith("textures/") and not info.is_dir():
                z.extract(info, extract)

    glb = extract / "source/nightdude.glb"
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(glb))

    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not meshes:
        raise RuntimeError("GLB import produced no mesh objects")
    lo, hi = world_bounds(meshes)
    center = (lo + hi) * 0.5
    dims = hi - lo

    lines = [
        f"Source GLB: {glb}",
        f"Mesh objects: {len(meshes)}",
        f"Overall bounds min: ({lo.x:.5f}, {lo.y:.5f}, {lo.z:.5f})",
        f"Overall bounds max: ({hi.x:.5f}, {hi.y:.5f}, {hi.z:.5f})",
        f"Dimensions X/Y/Z: ({dims.x:.5f}, {dims.y:.5f}, {dims.z:.5f})",
        f"Height-to-width ratio: {dims.z / max(dims.x, 1e-6):.4f}",
        ""
    ]
    for obj in meshes:
        obj_points = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
        obj_min = Vector((min(v[i] for v in obj_points) for i in range(3)))
        obj_max = Vector((max(v[i] for v in obj_points) for i in range(3)))
        obj_center = (obj_min + obj_max) * 0.5
        lines.append(
            f"{obj.name}: center=({obj_center.x:.4f},{obj_center.y:.4f},{obj_center.z:.4f}) "
            f"bounds=({obj_min.x:.4f},{obj_min.y:.4f},{obj_min.z:.4f}).."
            f"({obj_max.x:.4f},{obj_max.y:.4f},{obj_max.z:.4f}) "
            f"verts={len(obj.data.vertices)} faces={len(obj.data.polygons)} "
            f"materials={[m.name if m else None for m in obj.data.materials]}"
        )
    report = "\n".join(lines)
    (out / "model-inspection.txt").write_text(report, encoding="utf-8")
    print(report)

    # Neutral studio render previews, preserving the imported model and materials.
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 720
    scene.render.resolution_y = 960
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False
    if scene.world is None:
        scene.world = bpy.data.worlds.new("InspectionWorld")
    scene.world.color = (0.055, 0.055, 0.065)
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "Medium High Contrast"
    scene.view_settings.exposure = 0
    scene.view_settings.gamma = 1

    # Lighting
    def add_area(name, loc, power, size):
        data = bpy.data.lights.new(name, "AREA")
        data.energy = power
        data.shape = "DISK"
        data.size = size
        obj = bpy.data.objects.new(name, data)
        scene.collection.objects.link(obj)
        obj.location = loc
        obj.rotation_euler = (Vector(center) - obj.location).to_track_quat("-Z", "Y").to_euler()

    span = max(dims.x, dims.y, dims.z)
    add_area("Key", (center.x - span, center.y - 2*span, center.z + 1.6*span), 1800, span)
    add_area("Fill", (center.x + 1.4*span, center.y - span, center.z + 0.4*span), 900, span*0.8)
    add_area("Rim", (center.x, center.y + 1.5*span, center.z + span), 1500, span*0.7)

    cam_data = bpy.data.cameras.new("InspectionCamera")
    cam = bpy.data.objects.new("InspectionCamera", cam_data)
    scene.collection.objects.link(cam)
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = max(dims.z, dims.x, dims.y) * 1.35
    scene.camera = cam

    distance = span * 3.2
    views = {
        "front": Vector((0, -1, 0)),
        "side": Vector((1, 0, 0)),
        "back": Vector((0, 1, 0)),
    }
    for name, direction in views.items():
        aim_camera(cam, center, center + direction * distance + Vector((0, 0, dims.z * 0.02)))
        scene.render.filepath = str(out / f"{name}.png")
        bpy.ops.render.render(write_still=True)

if __name__ == "__main__":
    main()

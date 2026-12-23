"""Export a prop from a .blend file as Starfield loose files. Runs inside Blender, without a window:

  blender -b prop.blend --factory-startup --python-exit-code 1 -P export_prop.py -- ^
      --name MyProp --folder MyMod --template vanilla.nif --addon <tool_export_mesh folder> --out <project>/Assets

The .blend needs a collection named "Prop" and a scene property "sf_materials": a JSON object that maps each
Blender material name to a Starfield material path (Materials\\...\\x.mat). Each material becomes one mesh part.
--addon is the tool_export_mesh folder from Starfield Geometry Bridge 1.5.3; only its .mesh writer is used.
--template lends its collision (see sfnif.py). Objects without a UV map get a box projection, one repeat per
--uv-metres. The prop is moved so that its lowest point is at Z = 0.

Writes <out>/meshes/<folder>/<name>.nif and one <out>/geometries/<20 hex>/<20 hex>.mesh for each part.
"""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import bpy

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent.parent / "hooks")]
import sfmod_config as cfg  # noqa: E402
import sfnif  # noqa: E402

# Geometry Bridge 1.5.3 calls these; Blender 4.1 dropped them because split normals are always up to date there.
for gone in ("calc_normals_split", "free_normals_split"):
    if not hasattr(bpy.types.Mesh, gone):
        setattr(bpy.types.Mesh, gone, lambda self: None)


class Log:
    def report(self, kind, message):
        if "INFO" not in kind:
            print("add-on:", message, file=sys.stderr)


def refuse(message):
    print(f"export_prop: {message}", file=sys.stderr)
    sys.exit(2)


def join(objects):
    bpy.ops.object.select_all(action="DESELECT")
    for ob in objects:
        ob.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]
    if len(objects) > 1:
        bpy.ops.object.join()
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    return objects[0]


def add_uv(ob, metres):
    ob.data.uv_layers.new(name="UVMap")
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.cube_project(cube_size=metres)
    bpy.ops.object.mode_set(mode="OBJECT")


def main():
    ap = argparse.ArgumentParser(prog="export_prop.py")
    for option in ("--name", "--folder", "--template", "--addon", "--out"):
        ap.add_argument(option, required=True)
    ap.add_argument("--uv-metres", type=float, default=0.25)
    args = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])

    out = Path(args.out).absolute()
    settings, _, _ = cfg.load_settings()
    reason = cfg.path_reason(str(out), None, cfg.guarded_roots(settings))
    if reason:
        refuse(f"{out} is in {reason}. Export to a project folder and install it with your mod manager")
    if not (Path(args.addon) / "MeshIO.py").is_file():
        refuse(f"{args.addon} has no MeshIO.py; give the add-on's tool_export_mesh folder")
    try:
        template = Path(args.template).read_bytes()
        problem = sfnif.check_template(template)
    except (OSError, sfnif.NifError) as e:
        refuse(e)
    if problem:
        refuse(f"the template can't lend its collision: {problem}")
    if "Prop" not in bpy.data.collections or "sf_materials" not in bpy.context.scene:
        refuse('the .blend needs a "Prop" collection and an "sf_materials" scene property')
    materials = json.loads(bpy.context.scene["sf_materials"])
    objects = [o for o in bpy.data.collections["Prop"].objects if o.type == "MESH"]
    for ob in objects:
        used = [m.name if m else None for m in ob.data.materials]
        if len(used) != 1 or used[0] not in materials:
            refuse(f"object {ob.name!r} must have exactly one material named in sf_materials; it has {used}")

    sys.path.insert(0, os.path.abspath(args.addon))
    import MeshIO

    floor = min((o.matrix_world @ v.co).z for o in objects for v in o.data.vertices)
    groups = {name: [o for o in objects if o.data.materials[0].name == name] for name in materials}  # joining removes objects
    parts = []
    for name, path in materials.items():
        mine = groups[name]
        if not mine:
            continue
        for ob in mine:
            if not ob.data.uv_layers and any(o.data.uv_layers for o in mine):
                add_uv(ob, args.uv_metres)  # joining needs a UV map on every object or on none
        ob = join(mine)
        for v in ob.data.vertices:
            v.co.z -= floor
        if not ob.data.uv_layers:
            add_uv(ob, args.uv_metres)
        ob.name = f"{args.name}:{len(parts)}"
        digest = hashlib.sha1(f"{args.name}/{name}".encode()).hexdigest()
        mesh = out / "geometries" / digest[:20] / f"{digest[20:]}.mesh"
        mesh.parent.mkdir(parents=True, exist_ok=True)
        options = SimpleNamespace(WEIGHTS=False, use_world_origin=False, max_border=0, use_secondary_uv=False,
                                  export_sf_mesh_hash_result=False, export_sf_mesh_open_folder=False)
        result, verts, indices, _ = MeshIO.ExportMesh(options, bpy.context, str(mesh), Log())
        if "FINISHED" not in result:
            refuse(f"the add-on couldn't write the mesh for {name}")
        points = [v.co for v in ob.data.vertices]
        parts.append({"name": ob.name, "material": path, "mesh": f"{digest[:20]}\\{digest[20:]}", "indices": indices,
                      "verts": verts, "lo": [min(p[i] for p in points) for i in range(3)],
                      "hi": [max(p[i] for p in points) for i in range(3)]})

    nif = out / "meshes" / args.folder / f"{args.name}.nif"
    nif.parent.mkdir(parents=True, exist_ok=True)
    nif.write_bytes(sfnif.build(sfnif.Nif(template), args.name, parts))
    total = sum(p["indices"] for p in parts) // 3
    print(f"RESULT: OK, {nif} ({len(parts)} parts, {total} triangles)")


if __name__ == "__main__":
    main()

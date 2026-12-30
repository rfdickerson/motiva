"""Regenerate the two static GLB fixtures with Blender and Assimp on PATH.

Both inputs describe a translated, quarter-turned spindle carrying two
instances of a textured vane. No Motiva or companion tools are involved.
"""
import base64
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import zlib

HERE = Path(__file__).resolve().parent


def checker():
    """A 2×2 opaque teal and yellow PNG."""
    def chunk(label, payload):
        return (struct.pack(">I", len(payload)) + label + payload
                + struct.pack(">I", zlib.crc32(label + payload)))

    rows = bytes.fromhex("00 00aa99 ffea22 00 ffea22 00aa99")
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows))
            + chunk(b"IEND", b""))


def blender_export():
    import bpy

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    rotor = bpy.data.objects.new("Rotor", None)
    scene.collection.objects.link(rotor)
    rotor.location = (1, 2, 3)
    rotor.rotation_euler.z = math.pi / 2
    rotor.scale.x = 2

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "checker.png"
        path.write_bytes(checker())
        paint = bpy.data.materials.new("Paint")
        paint.use_nodes = True
        nodes = paint.node_tree.nodes
        texture = nodes.new("ShaderNodeTexImage")
        texture.image = bpy.data.images.load(str(path))
        bsdf = nodes.get("Principled BSDF")
        paint.node_tree.links.new(texture.outputs["Color"], bsdf.inputs["Base Color"])
        bpy.ops.mesh.primitive_cube_add(size=.25)
        vane = bpy.context.object
        vane.name = "East"
        vane.parent = rotor
        vane.location.x = .5
        vane.data.materials.append(paint)
        other = vane.copy()
        other.name = "West"
        other.location.x = -.5
        scene.collection.objects.link(other)
        bpy.ops.export_scene.gltf(filepath=str(HERE / "blender.glb"), export_format="GLB",
                                  export_animations=False)


def assimp_export():
    # Independent Y-up source with shared textured triangles. Let Assimp
    # choose the GLB layout, image packing, node order and transform format.
    def uri(mime, data):
        return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")

    data = struct.pack("<15f", -.125, 0, 0, .125, 0, 0, 0, .25, 0, 0, 0, 1, 0, .5, 1)
    model = {
        "asset": {"version": "2.0"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [
            {"name": "Rotor", "translation": [1, 3, -2],
             "rotation": [0, math.sqrt(.5), 0, math.sqrt(.5)],
             "scale": [2, 1, 1], "children": [1, 2]},
            {"name": "East", "mesh": 0, "translation": [.5, 0, 0]},
            {"name": "West", "mesh": 0, "translation": [-.5, 0, 0]}],
        "meshes": [{"name": "Vane", "primitives": [{
            "attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "material": 0}]}],
        "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
        "textures": [{"source": 0}],
        "images": [{"uri": uri("image/png", checker())}],
        "buffers": [{"byteLength": len(data), "uri": uri("application/octet-stream", data)}],
        "bufferViews": [{"buffer": 0, "byteLength": 36},
                        {"buffer": 0, "byteLength": 24, "byteOffset": 36}],
        "accessors": [
            {"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3",
             "min": [-.125, 0, 0], "max": [.125, .25, 0]},
            {"bufferView": 1, "componentType": 5126, "count": 3, "type": "VEC2"}],
    }
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "rotor.gltf"
        source.write_text(json.dumps(model), encoding="utf-8")
        subprocess.run(["assimp", "export", str(source), str(HERE / "assimp.glb"),
                        "-fglb2"], check=True)


if __name__ == "__main__":
    if "bpy" in sys.modules:
        blender_export()
    else:
        subprocess.run(["blender", "--background", "--factory-startup",
                        "--python-exit-code", "1", "--python", str(Path(__file__).resolve())],
                       check=True)
        assimp_export()

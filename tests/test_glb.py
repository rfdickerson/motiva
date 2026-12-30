"""Independent small geometry for checking Sculta-to-glTF conversion and rig motion."""

import math
import struct
import unittest

from motiva.glb import Clip, Joint, Scene, _pack, matrix, unpack


REST = ((0, 0, 0), (0, 0, 0, 1))


def assembly():
    # Two instances share a mesh beneath a translated, non-uniformly scaled
    # group. A third instance is a separate scene root.
    h = math.sqrt(.5)
    vertices = struct.pack("<9f", 0, 0, 0, 1, 1, 0, 0, 2, -1)
    return _pack({
        "asset": {"version": "2.0", "extras": {"sculta_unit": "mm"}},
        "scenes": [{"nodes": [0, 3]}],
        "nodes": [
            {"name": "Stage", "children": [1, 2],
             "matrix": [2, 0, 0, 0, 0, 1, 0, 0, 0, 0, 3, 0, 1, 2, -3, 1]},
            {"name": "left", "mesh": 0, "translation": [.5, 1, -1]},
            {"name": "right", "mesh": 0, "rotation": [0, h, 0, h], "scale": [1, 2, .5]},
            {"name": "panel", "mesh": 0, "translation": [1, 2, -3]},
        ],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
        "accessors": [{"bufferView": 0, "componentType": 5126, "type": "VEC3",
                       "count": 3, "min": [0, 0, -1], "max": [1, 2, 0]}],
        "bufferViews": [{"buffer": 0, "byteLength": len(vertices)}],
        "buffers": [{}],
    }, bytearray(vertices + b"x"))  # an odd byte length to test padding


def position(doc, node_id, local=(0, 0, 0)):
    """Read the transformed point by walking from a mesh up to its root."""
    nodes = doc["nodes"]
    parents = {c: i for i, node in enumerate(nodes) for c in node.get("children", [])}
    v = (*local, 1)
    while node_id is not None:
        v = tuple(sum(a*b for a, b in zip(row, v)) for row in matrix(nodes[node_id]))
        node_id = parents.get(node_id)
    return v[0], -v[2], v[1]


def values(doc, data, index):
    a = doc["accessors"][index]
    view = doc["bufferViews"][a["bufferView"]]
    start = view["byteOffset"]
    width = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}[a["type"]]
    return list(struct.iter_unpack(f"<{width}f", data[start:start + view["byteLength"]]))


class GLBTests(unittest.TestCase):
    def assertPoint(self, actual, expected):
        self.assertLess(math.dist(actual, expected), 1e-6)

    def test_inspect(self):
        scene = Scene(assembly())
        self.assertEqual(scene.unit, "mm")
        self.assertEqual(scene.children, {0: [1, 2], 1: [], 2: [], 3: []})
        self.assertEqual(scene.nodes[1].path, "Stage/left")
        self.assertPoint(scene.nodes[0].pivot, (1, 3, 2))
        self.assertPoint(scene.nodes[1].pivot, (2, 6, 3))
        self.assertPoint(scene.nodes[2].bounds[0], (0, 3, 2))
        self.assertPoint(scene.nodes[2].bounds[1], (1, 6, 6))
        self.assertPoint(scene.nodes[0].bounds[0], (0, 3, 2))
        self.assertPoint(scene.nodes[0].bounds[1], (4, 9, 6))

    def test_pivot_chain_with_shared_geometry_and_static_sibling(self):
        scene = Scene(assembly())
        rig = [Joint("base", set(), (1, 3, 2)), Joint("left", {1, 3}, (2, 6, 3), "base")]
        # Deliberately use a negative, non-unit quaternion for the child.
        clip = Clip("lift", [0, .7], {
            "base": [REST, ((0, 0, 0), (0, 0, 1, 1))],
            "left": [REST, ((0, 1, 0), (-1, 0, 0, -1))],
        }, {"loop": False, "markers": [{"time": .7, "name": "up"}]})
        glb = scene.export(rig, [clip])
        self.assertEqual(glb, scene.export(rig, [clip]))
        doc, data = unpack(glb)
        before, original = unpack(assembly())
        self.assertEqual(doc["meshes"], before["meshes"])
        self.assertTrue(data.startswith(original))
        self.assertEqual(sum("mesh" in n for n in doc["nodes"]), 3)
        self.assertEqual(len(set(n["name"] for n in doc["nodes"])), len(doc["nodes"]))
        for i in (1, 2, 3):
            self.assertPoint(position(doc, i, (1, 1, 0)), position(before, i, (1, 1, 0)))

        anim, = doc["animations"]
        self.assertEqual(anim["extras"], clip.extras)
        self.assertEqual(len(anim["channels"]), 3)
        for ch in anim["channels"]:
            sampler = anim["samplers"][ch["sampler"]]
            self.assertEqual(sampler["interpolation"], "LINEAR")
            times = values(doc, data, sampler["input"])
            self.assertEqual(doc["accessors"][sampler["input"]]["max"], [times[-1][0]])
            target = ch["target"]
            keys = values(doc, data, sampler["output"])
            if target["path"] == "rotation":
                self.assertGreater(keys[-1][-1], 0)
                self.assertAlmostEqual(math.hypot(*keys[-1]), 1)
            doc["nodes"][target["node"]][target["path"]] = keys[-1]

        # First rotate +90 about local X and translate +1 Y. Then apply the
        # virtual parent's +90 turn about Z around (1, 3, 2), in Sculta space.
        self.assertPoint(position(doc, 1), (-3, 4, 3))
        self.assertPoint(position(doc, 1, (1, 1, 0)), (-2, 6, 3))
        self.assertPoint(position(doc, 3), (-4, 3, 0))
        self.assertPoint(position(doc, 2, (0, 2, -1)), position(before, 2, (0, 2, -1)))

    def test_invalid_inputs(self):
        with self.assertRaisesRegex(ValueError, "complete"):
            Scene(assembly()[:-4])
        doc, data = unpack(assembly())
        doc["nodes"][2]["children"] = [0]
        with self.assertRaisesRegex(ValueError, "cycle"):
            Scene(_pack(doc, bytearray(data)))
        scene = Scene(assembly())
        joint = Joint("a", {1}, (0, 0, 0))
        clip = Clip("turn", [0, 1], {"a": [REST, REST]})
        with self.assertRaisesRegex(ValueError, "belongs to both"):
            scene.export([joint, Joint("b", {1}, (0, 0, 0))], [clip])
        with self.assertRaisesRegex(ValueError, "Cycle"):
            scene.export([Joint("a", {1}, (0, 0, 0), "a")], [clip])
        clip.times = [1, 1+1e-10]
        with self.assertRaisesRegex(ValueError, "float32"):
            scene.export([joint], [clip])

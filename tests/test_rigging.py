"""Generate rig text, then apply it through the actual parser and evaluator."""
import unittest

from motiva.glb import Scene, _pack, unpack
from motiva.language import Program
from motiva.rigging import auto_rig, retarget, skeleton
from tests.test_glb import assembly


def tree(nodes, roots, unit="mm"):
    doc, binary = unpack(assembly())
    doc["nodes"] = nodes
    doc["scenes"][0]["nodes"] = roots
    doc["asset"]["extras"]["sculta_unit"] = unit
    return Scene(_pack(doc, bytearray(binary)))


class RiggingTests(unittest.TestCase):
    def setUp(self):
        self.model = Scene(assembly())

    def test_skeleton_parent_order_and_virtual_root(self):
        text = skeleton([
            {"name": "pin", "parts": ["Stage/right", "panel"], "parent": "arm", "pivot": [1, 2, 3]},
            {"name": "arm", "parts": "Stage", "exclude": "right", "parent": "root"},
            {"name": "root"},
        ])
        p = Program(self.model, text)
        self.assertEqual(list(p.joints), ["root", "arm", "pin"])
        self.assertEqual(p.owners, {1: "arm", 2: "pin", 3: "pin"})
        self.assertEqual(p.joints["pin"].parent, "arm")
        self.assertEqual(p.joints["pin"].pivot, (.001, .002, .003))
        self.assertEqual(p.report()["warnings"], [])

    def test_validation(self):
        for spec in [
            [], [{"name": "x"}], [{"name": "j\nmark"}], [{"name": "j", "parts": []}],
            [{"name": "j", "parts": [1]}], [{"name": "j"}, {"name": "j"}],
            [{"name": "j", "pivot": [1, 2, True]}], [{"name": "j", "part": "wrong field"}],
            [{"name": "j", "parent": "other"}], [{"name": "j", "parent": "j"}],
        ]:
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                skeleton(spec)

    def test_nested_assemblies_preserve_pivots_and_exclude_subgroups(self):
        s = tree([
            {"name": "Machine", "children": [1], "translation": [0, 1, 0]},
            {"name": "Upper", "children": [2, 3], "translation": [2, 0, -1]},
            {"name": "tube", "mesh": 0},
            {"name": "Lower", "children": [4], "translation": [3, .1, -.5]},
            {"name": "fingers", "mesh": 0},
        ], [0])
        text = auto_rig(s)
        p = Program(s, text)
        self.assertIn('exclude=["Machine/Upper/Lower"]', text)
        self.assertEqual(p.owners, {2: "upper", 4: "lower"})
        for i, name in [(0, "machine"), (1, "upper"), (3, "lower")]:
            self.assertEqual(p.joints[name].pivot, s.nodes[i].pivot)
        self.assertEqual(p.joints["lower"].parent, "upper")
        self.assertEqual(p.joints["upper"].parent, "machine")

    def test_flat_mesh_center_pivots_and_unique_aliases(self):
        names = ['x', 'joint', 'pose', 'play', 'sequence', 'use', '2 foot', 'elbow-1', 'elbow[1]', 'elbow?1', 'a "bolt"', 'elbow*1']
        scene = tree([{"name": n, "mesh": 0} for n in names], list(range(len(names))))
        code = auto_rig(scene)
        self.assertEqual(code, auto_rig(scene))
        p = Program(scene, code)
        self.assertEqual(len(p.joints), len(names))
        for i in scene.nodes:
            self.assertEqual(p.joints[p.owners[i]].parts, {i})
            self.assertEqual(p.joints[p.owners[i]].pivot, (.5, .5, 1))

    def test_retarget_replaces_only_joint_declarations(self):
        code = '''# left, right and tip
part = "panel"
root = joint("left")
tip = joint(
    part, parent=root, pivot=(4,5,6))  # parent stays

clip("test", duration=1)
tip | hinge(x, 30)
mark("tip = joint()", at=.5)'''
        p = Program(self.model, code)
        self.assertEqual(retarget(p, self.model, {}), code)
        text = retarget(p, self.model, {"tip": "Stage/right"})
        expected = code.replace('joint(\n    part, parent=root, pivot=(4,5,6))',
                                'joint("Stage/right", parent=root)')
        self.assertEqual(text, expected)
        result = Program(self.model, text)
        self.assertEqual(result.joints["tip"].pivot, self.model.nodes[2].pivot)
        self.assertEqual(p.joints["tip"].parts, {3})
        for mapping in [{"missing": "left"}, {"root": "panel"}, {"tip": "absent"},
                        {"tip": {"parts": "right", "parent": "root"}}]:
            with self.subTest(mapping=mapping), self.assertRaises(ValueError):
                retarget(p, self.model, mapping)

    def test_retarget_ik_across_source_units(self):
        parts = ["left", "right", "panel"]
        pivots = [[0, 0, 0], [1000, 0, 0], [2000, 0, 0]]
        specs = [{"name": f"j{i}", "pivot": pivots[i], "parts": part,
                  "parent": f"j{i-1}" if i else None} for i, part in enumerate(parts)]
        code = skeleton(specs) + '''clip("reach", 1)
j2 | ik(target=(1000,1000,0), pole=(0,1000,0))
'''
        p = Program(self.model, code)
        target = tree([{"name": f"new{i}", "mesh": 0} for i in range(3)], [0,1,2], unit="m")
        mapping = {f"j{i}": {"parts": f"new{i}", "pivot": pivots[i]} for i in range(3)}
        result = retarget(p, target, mapping)
        self.assertTrue(result.startswith('units("mm")'))
        rebound = Program(target, result)
        self.assertEqual(rebound.clips[0].tracks, p.clips[0].tracks)
        self.assertEqual(rebound.owners, {0: "j0", 1: "j1", 2: "j2"})

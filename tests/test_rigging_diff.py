"""Compare resolved bindings across exporters and across edited model revisions."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from motiva.glb import Scene, _pack, unpack
from motiva.language import Program
from motiva.rigging import binding_diff, check_binding, retarget
from tests.test_glb import assembly
from tests.test_mcp import invoke, MOTIVA, record
from tests.test_preflight import FIXTURES
from tests.test_rigging import tree


RIG = '''units("mm")
rotor = joint(pivot=anchor("Rotor", at="origin"))
east = joint("Rotor/East", parent=rotor)
west = joint("West", parent=rotor)
'''
CLIPS = '''clip("spin", 2, loop=True)
rotor | spin(z, turns=2)
east | piston(x, stroke=40)
mark("pulse", at=1)
'''


class RevisionTests(unittest.TestCase):
    def setUp(self):
        self.blender = (FIXTURES / "blender.glb").read_bytes()
        self.assimp = (FIXTURES / "assimp.glb").read_bytes()
        self.p = Program(Scene(self.blender), RIG + CLIPS)
        doc, data = unpack(self.assimp)
        for node in doc["nodes"]:
            if node["name"] == "East":
                node["name"] = "Lever"
            if node["name"] == "West":
                node["matrix"][13] += .25
        self.revision = _pack(doc, bytearray(data))

    def test_renumbered_mesh_instances_keep_their_bindings(self):
        diff, candidate = check_binding(self.p, Scene(self.assimp))
        self.assertTrue(diff["ok"])
        self.assertEqual(diff["diagnostics"], [])
        self.assertEqual(diff["changed"], [])
        self.assertEqual(candidate.joints["east"].parts, {1})
        self.assertEqual(self.p.joints["east"].parts, {0})
        self.assertEqual(candidate.clips, self.p.clips)

    def test_reports_missing_and_moved_then_proposes_bindings_without_committing(self):
        source = Scene(self.revision)
        diff, candidate = check_binding(self.p, source)
        self.assertIsNone(candidate)
        self.assertEqual(diff["missing"], ["east"])
        self.assertEqual(diff["moved"], ["west"])
        self.assertEqual(diff["unit"], "mm")
        self.assertEqual(diff["joints"][2]["distance"], 250)
        before = self.p.export()
        mapping = {"east": "Rotor/Lever", "west": {"parts": "West", "pivot": [1000, 1000, 3000]}}
        fixed, candidate = check_binding(self.p, source, mapping)
        self.assertEqual(candidate.code, retarget(self.p, source, mapping))
        self.assertTrue(fixed["ok"])
        self.assertEqual(fixed["changed"], ["east"])
        self.assertEqual(fixed["joints"][1]["removed"], ["Rotor/East"])
        self.assertEqual(fixed["joints"][1]["added"], ["Rotor/Lever"])
        self.assertEqual(fixed["moved"], [])
        self.assertEqual(self.p.export(), before)

    def test_missing_anchor_and_unresolved_children_are_all_reported(self):
        p = Program(Scene(assembly()), '''axle = anchor("Stage", at="origin")
mount = joint(pivot=axle)
lever = joint("left", parent=mount)
pad = joint("right", parent=lever, pivot=anchor("panel"))
''')
        model = tree([{"name": "right", "mesh": 0}], [0])
        result = binding_diff(p, model)
        self.assertEqual(result["missing"], ["mount", "lever", "pad"])
        self.assertEqual([e["code"] for e in result["diagnostics"]],
                         ["missing_anchor", "missing_selector", "missing_anchor"])
        self.assertTrue(all(j["after"] is None for j in result["joints"]))

    def test_conflict_is_different_from_missing_selector(self):
        diff, candidate = check_binding(self.p, self.p.scene, {"west": "East"})
        self.assertFalse(diff["ok"])
        self.assertIsNone(candidate)
        self.assertEqual(diff["missing"], [])
        self.assertEqual(diff["diagnostics"][0]["code"], "invalid_binding")
        self.assertIn("already belongs", diff["diagnostics"][0]["message"])
        result = binding_diff(self.p, self.p.scene, {"unknown": "East"})
        self.assertEqual(result["diagnostics"][0]["code"], "invalid_mapping")

    def test_wildcard_can_lose_a_member_without_losing_the_joint(self):
        original = Program(Scene(assembly()), 'bar = joint("Stage/*", pivot=(0,0,0))')
        model = tree([{"name": "Stage", "children": [1]}, {"name": "left", "mesh": 0}], [0])
        diff = binding_diff(original, model)
        self.assertTrue(diff["ok"])
        self.assertEqual(diff["changed"], ["bar"])
        self.assertEqual(diff["joints"][0]["removed"], ["Stage/right"])

    def test_rejected_remap_preserves_active_two_file_rig_and_undo_history(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"PATH": ""}):
            root = Path(tmp)
            (root / "v1.glb").write_bytes(self.blender)
            (root / "v2.glb").write_bytes(self.revision)
            (root / "vane.rig.motiva").write_text(RIG, encoding="utf8")
            (root / "spin.motiva").write_text(CLIPS, encoding="utf8")
            request = {"source": "v1.glb", "rig_file": "vane.rig.motiva", "motion_file": "spin.motiva"}
            fixed = {"source": "v2.glb", "mapping": {"east": "Rotor/Lever"}}
            initial, bad, failed, trial, before, committed, undo, after = invoke(MOTIVA, root,
                ("eval", request),
                ("retarget", {"source": "v2.glb", "dry_run": True}),
                ("retarget", {"source": "v2.glb"}),
                ("retarget", {**fixed, "dry_run": True}),
                ("inspect", {"code": True}),
                ("retarget", fixed),
                ("tx", {"action": "undo"}),
                ("inspect", {"code": True}))
            self.assertEqual(record(initial)["source"], "v1.glb")
            self.assertEqual(record(bad)["binding_diff"]["missing"], ["east"])
            self.assertTrue(failed["isError"])
            self.assertEqual(record(trial)["binding_diff"]["moved"], ["west"])
            self.assertEqual(record(before)["code"], RIG + CLIPS)
            self.assertEqual(record(committed)["source"], "v2.glb")
            self.assertEqual(record(undo)["source"], "v1.glb")
            self.assertEqual(record(after), record(before))

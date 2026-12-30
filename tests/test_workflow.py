"""Structured authoring through one live Motiva stdio session per workflow."""
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from motiva.glb import _pack, metrics, unpack
from tests.test_glb import assembly
from tests.test_mcp import MOTIVA, invoke, record


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="Motiva Workflow ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        original = assembly()
        (self.root / "model.glb").write_bytes(original)
        # Revised parts, group pivot, and distance metadata on a second asset.
        doc, data = unpack(original)
        doc["asset"]["extras"]["sculta_unit"] = "m"
        doc["nodes"][0]["matrix"][13] = 3.5
        for node, name in zip(doc["nodes"], ["Base", "upper", "lower", "guard"], strict=True):
            node["name"] = name
        (self.root / "variant.glb").write_bytes(_pack(doc, bytearray(data)))

    def send(self, *requests):
        return invoke(MOTIVA, self.root, *requests)

    def test_pose_retarget_optimized_export_and_replay(self):
        pose = {"name": "lift", "transforms": [
            {"joint": "stage", "translation": [0, 0, 100]},
            {"joint": "panel", "rotation": [0, 0, 60]},
        ]}
        motion = {"name": "open", "duration": 2, "fps": 60, "loop": True, "ease": "linear",
                  "keyframes": [{"time": 0, "pose": "rest", "ease": "ease_in"},
                                {"time": 1, "pose": "lift"}, {"time": 2, "pose": "rest"}]}
        variant = {"source": "variant.glb", "mapping": {
            "stage": "Base", "panel": {"parts": ["guard"], "pivot": [0, 20, 100]},
        }}
        rig, stored, clip, trial, active, mapped, samples, undo, redo, dense, saved, replay = map(record, self.send(
            ("auto_rig", {"source": "model.glb"}),
            ("define_pose", pose),
            ("create_motion", motion),
            ("retarget", {**variant, "dry_run": True}),
            ("inspect", {"code": True}),
            ("retarget", variant),
            ("sample", {"times": [0, .5, 1, 1.5, 2]}),
            ("tx", {"action": "undo"}),
            ("tx", {"action": "redo"}),
            ("export", {"paths": ["dense.glb"]}),
            ("export", {"optimize": True, "paths": ["game.glb", "game.json", "game.motiva"]}),
            ("eval", {"source": "variant.glb", "motion_file": "game.motiva",
                      "optimize": True, "paths": ["replay.glb"]})))
        self.assertEqual(rig["bound"], 3)
        self.assertEqual(stored["poses"], ["lift"])
        self.assertEqual(clip["clips"][0]["motions"], ["play"])
        self.assertTrue(trial["dry_run"])
        self.assertEqual(active["code"], clip["code"])
        self.assertEqual(trial["code"], mapped["code"])
        self.assertEqual(mapped["units"], "mm")
        self.assertEqual([p["world"]["stage"]["pivot"][2] for p in samples["poses"]],
                         [3500, 3525, 3600, 3550, 3500])
        panel = samples["poses"][2]["world"]["panel"]
        self.assertEqual(panel["pivot"], [0, 20, 100])
        self.assertAlmostEqual(panel["rotation_xyzw"][2], .5)
        self.assertEqual((undo["source"], redo["source"]), ("model.glb", "variant.glb"))
        self.assertEqual(dense["paths"], ["dense.glb"])
        emitted = (self.root / "game.glb").read_bytes()
        self.assertEqual(emitted, (self.root / "replay.glb").read_bytes())
        self.assertEqual((self.root / "game.motiva").read_text(), mapped["code"])
        self.assertEqual(metrics(emitted), saved["game"])
        self.assertEqual(saved["game"], replay["game"])
        self.assertEqual(json.loads((self.root / "game.json").read_text())["game"], saved["game"])
        self.assertLess(saved["game"]["animation_bytes"], metrics((self.root / "dense.glb").read_bytes())["animation_bytes"])

    def test_ik_timed_and_constant_targets_retargeted_to_longer_links(self):
        joints = [{"name": "tip", "parts": "panel", "parent": "mid", "pivot": [200, 0, 0]},
                  {"name": "mid", "parts": "right", "parent": "base", "pivot": [100, 0, 0]},
                  {"name": "base", "parts": "left", "pivot": [0, 0, 0]}]
        solve = {"name": "place", "duration": 1, "effector": "tip", "pole": [0, 0, 100]}
        timed = [{"time": 0, "point": [50, 100, 0], "ease": "linear"},
                 {"time": 1, "point": [100, 100, 0]}]
        mapping = {name: {"parts": part, "pivot": [i * 150, 0, 0]}
                   for i, (name, part) in enumerate([("base", "upper"), ("mid", "lower"), ("tip", "guard")])}
        rig, solved, before, failed, current, clamped, redirected, after, saved = self.send(
            ("create_skeleton", {"source": "model.glb", "units": "mm", "joints": joints}),
            ("solve_ik", {**solve, "target": timed}),
            ("sample", {"times": [.5]}),
            ("solve_ik", {**solve, "name": "hold", "target": [250, 0, 0]}),
            ("inspect", {"code": True}),
            ("solve_ik", {**solve, "name": "hold", "target": [250, 0, 0], "unreachable": "clamp"}),
            ("retarget", {"source": "variant.glb", "mapping": mapping}),
            ("sample", {"clip": "hold", "times": [.5]}),
            ("export", {"paths": ["ik.glb"], "optimize": True}))
        self.assertEqual([j["name"] for j in record(rig)["joints"]], ["base", "mid", "tip"])
        self.assertEqual(record(solved)["clips"][0]["motions"], ["ik"])
        self.assertEqual(record(before)["poses"][0]["world"]["tip"]["pivot"], [75, 100, 0])
        self.assertTrue(failed["isError"])
        self.assertIn("unreachable", failed["content"][0]["text"])
        self.assertEqual(record(current)["code"], record(solved)["code"])
        self.assertAlmostEqual(record(clamped)["clips"][1]["ik"][0]["max_error"], 50)
        self.assertEqual(record(redirected)["warnings"], [])
        world = record(after)["poses"][0]["world"]
        self.assertEqual(world["tip"]["pivot"], [250, 0, 0])
        self.assertAlmostEqual(math.hypot(*world["mid"]["pivot"]), 150, places=5)
        self.assertEqual([c["name"] for c in record(saved)["game"]["clips"]], ["place", "hold"])
        doc, _ = unpack((self.root / "ik.glb").read_bytes())
        for clip in doc["animations"]:
            self.assertEqual([ch["target"]["path"] for ch in clip["channels"]], ["rotation", "rotation"])

    def test_failed_edits_and_dry_runs_do_not_pollute_history(self):
        first, motion, *tail = self.send(
            ("auto_rig", {"source": "model.glb"}),
            ("create_motion", {"name": "reel", "duration": 1, "code": "panel | spin(y)"}),
            ("create_skeleton", {"joints": [{"name": "link", "parts": "missing"}]}),
            ("define_pose", {"name": "bad", "transforms": [{"joint": "panel", "rotation": [1, 2]}]}),
            ("define_pose", {"name": "empty", "transforms": [{"joint": "panel"}]}),
            ("create_motion", {"name": "bad", "duration": 1, "keyframes": [
                {"time": 0, "pose": "rest"}, {"time": 1, "pose": "not-defined"}]}),
            ("solve_ik", {"name": "bad", "duration": 1, "effector": "panel",
                          "pole": [0, 1, 0], "target": [1, 0, 0]}),
            ("retarget", {"source": "variant.glb", "mapping": {"stage": {"parts": 5}}}),
            ("export", {"paths": ["bad.glb"], "optimize": "yes"}),
            ("auto_rig", {"source": "variant.glb", "dry_run": True}),
            ("inspect", {"code": True}),
            ("tx", {"action": "undo"}))
        for invalid in tail[:-3]:
            self.assertTrue(invalid["isError"], invalid)
        self.assertTrue(record(tail[-3])["dry_run"])
        self.assertEqual(record(tail[-2])["code"], record(motion)["code"])
        self.assertEqual(record(tail[-1])["clips"], record(first)["clips"])
        self.assertFalse((self.root / "bad.glb").exists())

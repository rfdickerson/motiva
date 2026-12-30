"""Replay the eight agent steps displayed on the demo page, without hidden edits."""
import base64
import json
from pathlib import Path
import shutil
import struct
from tempfile import TemporaryDirectory
import unittest

from motiva.glb import Scene, metrics, unpack
from motiva.language import Program
from motiva.session import read_model
from tests.test_mcp import MOTIVA, PREVIEW, ROOT, invoke, record

WORKFLOW = json.loads((ROOT / "examples/workflow.json").read_text(encoding="utf-8"))
ROOK = ROOT / "assets/rook.sculta"
if not ROOK.is_file():
    ROOK = ROOT / "docs/demos/rook.sculta"


class DemoWorkflowTests(unittest.TestCase):
    def test_steps(self):
        self.assertEqual([s["method"] for s in WORKFLOW], [
            "auto_rig", "create_skeleton", "define_pose", "create_motion", "solve_ik",
            "retarget", "preview", "export",
        ])
        for step in WORKFLOW:
            self.assertTrue(step["hint"].strip())
            self.assertIsInstance(step["args"], dict)

    @unittest.skipUnless(PREVIEW and shutil.which("sculta") and ROOK.is_file(),
                         "needs Rook, Sculta and preview dependencies")
    def test_rook_game_export(self):
        with TemporaryDirectory(prefix="Motiva Demo ") as directory:
            root = Path(directory)
            source = ROOK.read_text(encoding="utf-8")
            self.assertEqual(source.count("_low = 0"), 1)
            (root / "rook.sculta").write_text(source, encoding="utf-8")
            revised = root / "revised.sculta"
            revised.write_text(source.replace("_low = 0", "_low = 1"), encoding="utf-8")

            calls = [(step["method"], step["args"]) for step in WORKFLOW]
            results = invoke(MOTIVA, root, *calls)
            auto, skeleton, pose, motion, scan, game, preview, saved = map(record, results)
            self.assertEqual(auto["bound"], 212)
            self.assertEqual([j["name"] for j in skeleton["joints"]], ["probe", "elbow", "lamp"])
            self.assertEqual(pose["poses"], ["lift"])
            self.assertEqual(motion["clips"][0]["motions"], ["play"])
            self.assertEqual(scan["clips"][1]["ik"][0]["max_error"], 0)
            self.assertEqual(game["source"], "revised.sculta")
            self.assertEqual(game["joints"], skeleton["joints"])
            self.assertEqual(game["warnings"], [])
            self.assertEqual(preview["clip"], "scan")
            image = base64.b64decode(results[6]["content"][1]["data"], validate=True)
            self.assertEqual(image[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack_from(">II", image, 16), (1280, 320))

            glb = (root / "out/rook.glb").read_bytes()
            code = (root / "out/rook.motiva").read_text(encoding="utf-8")
            self.assertEqual(code, game["code"])
            self.assertEqual(metrics(glb), saved["game"])
            self.assertEqual(saved["game"]["triangles"], 28072)
            self.assertEqual([c["name"] for c in saved["game"]["clips"]], ["raise", "scan"])
            for clip in unpack(glb)[0]["animations"]:
                self.assertTrue(clip["extras"]["loop"])
                self.assertTrue(all(c["target"]["path"] == "rotation" for c in clip["channels"]))

            # Verify the editable file reproduces the exact export and the
            # wrist travels vertically along the entire 20 cm seam.
            program = Program(Scene(read_model(revised)), code)
            self.assertEqual(program.export(optimize=True), glb)
            self.assertLess(saved["game"]["keys"], metrics(program.export())["keys"])
            for t, height in [(1.7, 1.34), (2.25, 1.24), (2.8, 1.14)]:
                pose = program.take("scan").sample(list(program.joints.values()), t, program.unit)
                self.assertEqual(pose["world"]["lamp"]["pivot"], [-.823, .52, height])

"""Exercise the real stdio process, including optional Sculta and Patina servers."""
import base64
from importlib.util import find_spec
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from motiva.glb import unpack
from tests.test_glb import assembly

ROOT = Path(__file__).resolve().parents[1]
MOTIVA = [sys.executable, str(ROOT / "motiva-mcp"), "--root", "."]
PREVIEW = find_spec("numpy") and find_spec("PIL")
CODE = '''arm = joint("Stage/left")
clip("pump", duration=2, loop=True)
arm | piston(z, stroke=20)
'''


def invoke(command, cwd, *requests):
    client = {"protocolVersion": "2024-11-05", "clientInfo": {"name": "motiva-test", "version": "1"},
              "capabilities": {}}
    messages = [{"method": "initialize", "id": 0, "params": client},
                {"method": "notifications/initialized", "params": {}}]
    for i, (method, params) in enumerate(requests, 1):
        if "/" not in method and method != "ping":
            method, params = "tools/call", {"name": method, "arguments": params}
        messages.append({"method": method, "id": i, "params": params})
    lines = "".join(json.dumps(dict(m, jsonrpc="2.0")) + "\n" for m in messages)
    proc = subprocess.run(command, input=lines, cwd=cwd, text=True, timeout=60, capture_output=True)
    assert not proc.returncode, proc.stderr
    responses = [json.loads(s) for s in proc.stdout.splitlines()]
    assert [r["id"] for r in responses] == list(range(len(requests)+1)), proc.stdout[:500]
    assert responses[0]["result"]["protocolVersion"] == client["protocolVersion"]
    assert all("error" not in r for r in responses), str(responses)[:500]
    return [r["result"] for r in responses[1:]]


def record(result):
    assert not result.get("isError"), str(result)[:500]
    return json.loads(result["content"][0]["text"])


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="Motion Test ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "model.glb").write_bytes(assembly())

    def send(self, *requests):
        return invoke(MOTIVA, self.root, *requests)

    def test_discovery(self):
        tools, res, dynamics, pong = self.send(
            ("tools/list", {}), ("resources/list", {}),
            ("resources/read", {"uri": "motiva://spec/dynamics"}), ("ping", {}))
        self.assertEqual({t["name"] for t in tools["tools"]},
                         {"preflight", "inspect", "eval", "preview", "sample", "export", "tx", "create_skeleton",
                          "auto_rig", "define_pose", "create_motion", "solve_ik", "retarget"})
        self.assertIn("motiva://spec/grammar", [r["uri"] for r in res["resources"]])
        self.assertIn("ease_in", dynamics["contents"][0]["text"])
        self.assertEqual(pong, {})

    def test_edits_rollback_replay_and_sampling(self):
        change = {"find": "stroke=20", "code": "stroke=50"}
        outputs = ["build/pump.glb", "build/pump.motiva", "build/pump.json"]
        opened, first, dry, unchanged, bad, changed, pose, undone, before, redone, saved, replay = self.send(
            ("inspect", {"source": "model.glb", "part": "Stage/*", "offset": 1, "limit": 1}),
            ("eval", {"code": CODE}),
            ("eval", {**change, "dry_run": True}),
            ("inspect", {"code": True}),
            ("eval", {"code": "arm | screw(z,2,pitch=5)"}),
            ("eval", change),
            ("sample", {"times": [1], "joint": "arm"}),
            ("tx", {"action": "undo"}),
            ("sample", {"times": [1], "joint": "arm"}),
            ("tx", {"action": "redo"}),
            ("export", {"paths": outputs}),
            ("eval", {"source": "model.glb", "motion_file": outputs[1], "paths": ["rebuilt.glb"]}))
        self.assertEqual(record(opened)["matches"]["items"][0]["path"], "Stage/right")
        self.assertEqual(record(first)["bound"], 1)
        self.assertTrue(record(dry)["dry_run"])
        self.assertEqual(record(unchanged)["code"], CODE)
        self.assertTrue(bad["isError"])
        self.assertIn("does not close", bad["content"][0]["text"])
        self.assertEqual(record(changed)["source"], "model.glb")
        self.assertEqual(record(pose)["poses"][0]["world"]["arm"]["pivot"][2], 3050)
        self.assertEqual(record(pose)["channels"][0]["values"], [50])
        self.assertEqual(record(undone)["redo"], 1)
        self.assertEqual(record(before)["poses"][0]["world"]["arm"]["pivot"][2], 3020)
        self.assertEqual(record(redone)["redo"], 0)
        self.assertEqual(record(saved)["paths"], outputs)
        self.assertEqual(record(replay)["paths"], ["rebuilt.glb"])
        self.assertEqual((self.root / outputs[0]).read_bytes(), (self.root / "rebuilt.glb").read_bytes())
        self.assertEqual(json.loads((self.root / outputs[2]).read_text())["clips"][0]["name"], "pump")

    def test_no_clobber_root_or_partial_edits(self):
        outside = TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        if os.name == "nt":
            subprocess.run(["cmd", "/c", "mklink", "/J", str(self.root / "escape"), outside.name],
                           capture_output=True, check=True)
        else:
            (self.root / "escape").symlink_to(outside.name, target_is_directory=True)
        original = (self.root / "model.glb").read_bytes()
        results = self.send(
            ("eval", {"source": "model.glb", "code": CODE}),
            ("eval", {"find": "arm", "code": "leg"}),
            ("eval", {"code": "arm | spin(x)", "paths": ["new.json", "model.glb"]}),
            ("export", {"paths": ["../leak.glb"]}),
            ("export", {"paths": ["escape/other.glb"]}),
            ("eval", {"source": str(self.root / "model.glb")}),
            ("eval", {"source": "model.glb", "code": "__import__('os')"}),
            ("preview", {"size": True}),
            ("inspect", {"code": True}))
        self.assertEqual(record(results[0])["bound"], 1)
        for r in results[1:-1]:
            self.assertTrue(r["isError"], r)
        self.assertEqual(record(results[-1])["code"], CODE)
        self.assertFalse((self.root / "new.json").exists())
        self.assertFalse(list(Path(outside.name).iterdir()))
        self.assertEqual((self.root / "model.glb").read_bytes(), original)

    @unittest.skipUnless(PREVIEW, "needs preview extras")
    def test_preview_matches_export(self):
        options = {"size": 96, "view": "front", "times": [0, .25]}
        a, b, saved = self.send(("eval", {"source": "model.glb", "code": CODE, "preview": True, **options}),
                                ("preview", options), ("export", {"paths": ["image.png", "loop.webp"], **options}))
        self.assertEqual(record(saved)["paths"], ["image.png", "loop.webp"])
        for result in (a, b):
            record(result)
            image = result["content"][1]
            self.assertEqual(image["mimeType"], "image/png")
            self.assertEqual(base64.b64decode(image["data"]), (self.root / "image.png").read_bytes())
        self.assertIn(b"ANIM", (self.root / "loop.webp").read_bytes()[:100])

    @unittest.skipUnless(shutil.which("sculta-mcp") and shutil.which("sculta") and shutil.which("patina"),
                         "needs Sculta and Patina on PATH")
    def test_three_server_workflow(self):
        design = '''units("mm")
plinth = box(200,100,20) | group("Stand/Frame")
disc = cyl(42,10) | move(0,0,25) | group("Stand/Wheel", pivot=(0,0,25))
'''
        (self.root / "model.sculta").write_text(design)
        built, = invoke(["sculta-mcp"], self.root,
                        ("eval", {"code": design, "scene": True, "out": ["source.glb"]}))
        self.assertFalse(built.get("isError"), built)
        painted, = invoke(["patina", "mcp", "--root", str(self.root)], self.root,
                          ("eval", {"source": "source.glb", "resolution": 256,
                                    "code": "paint wheel part=disc color=#D45324", "out": ["finish.glb"]}))
        record(painted)
        code = 'wheel=joint("Stand/Wheel")\nclip("drive",1,loop=True)\nwheel | spin(z,turns=2)'
        initial, failed, rebound, undone = self.send(
            ("eval", {"source": "model.sculta", "code": code}),
            ("eval", {"source": "model.glb", "rebind": True}),
            ("eval", {"source": "finish.glb", "rebind": True, "paths": ["game.glb"]}),
            ("tx", {"action": "undo"}))
        self.assertTrue(failed["isError"])
        self.assertAlmostEqual(record(initial)["joints"][0]["pivot"][2], 25, places=4)
        self.assertEqual(record(initial)["joints"], record(rebound)["joints"])
        self.assertEqual(record(undone)["source"], "model.sculta")
        source, rest = unpack((self.root / "finish.glb").read_bytes())
        game, animated = unpack((self.root / "game.glb").read_bytes())
        self.assertTrue(animated.startswith(rest))
        self.assertEqual(game["images"], source["images"])
        self.assertEqual(game["animations"][0]["name"], "drive")

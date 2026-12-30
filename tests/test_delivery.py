import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from tests.test_mcp import invoke, record, ROOT, MOTIVA


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        shutil.copyfile(ROOT / "tests/fixtures/blender.glb", self.root / "blade.glb")
        (self.root / "rig.motiva").write_text('blade = joint("Rotor/East")')
        (self.root / "clips.motiva").write_text(
            'clip("spin", 2, loop=True)\nblade | spin(y)\nmark("turn", .123)\n'
            'clip("stop", 1)\nblade | slide(x, .01)\n')

    def test_standalone_rig_and_limits(self):
        args = ["eval", str(self.root / "blade.glb"), "--rig", str(self.root / "rig.motiva"),
                "--motion", str(self.root / "clips.motiva"), "--optimize"]
        target = self.root / "asset.glb"
        cmd = [sys.executable, "-m", "motiva", *args, "--out", str(target), "--budget", "spin=5000"]
        failed = subprocess.run([*cmd,"--budget","stop=1"], cwd=ROOT, capture_output=True, text=True)
        self.assertIn("BUDGET_EXCEEDED", failed.stderr)
        self.assertFalse(target.exists())
        report = json.loads(subprocess.check_output([*cmd, "--budget", "stop=5000"], cwd=ROOT))
        self.assertEqual(report["schema"], "motiva.report/1")
        self.assertEqual(report["budgets"], {"spin": 5000, "stop": 5000})

    def test_manifest_consistency_and_rejected_edit(self):
        paths = ["a.glb", "a.json", "a.events.json", "a.motiva"]
        initial, rejected, current, written = invoke(MOTIVA, self.root,
            ("eval", {"source":"blade.glb", "rig_file":"rig.motiva", "motion_file":"clips.motiva"}),
            ("eval", {"code":'mark("oops", .5)', "budgets":{"stop":1}, "paths":paths}),
            ("inspect",{}), ("export", {"paths":paths, "budgets":{"spin":5000}, "optimize":True}))
        self.assertTrue(rejected["isError"])
        self.assertEqual(record(initial)["clips"], record(current)["clips"])
        self.assertEqual(record(written)["schema"], "motiva.export/1")
        manifest = json.loads((self.root/"a.events.json").read_text())
        self.assertEqual(manifest["schema"], "motiva.events/1")
        self.assertEqual(manifest["clips"][0]["markers"], [{"name":"turn","time":.123}])
        self.assertEqual(json.loads((self.root/"a.json").read_text())["game"], record(written)["game"])

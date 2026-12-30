"""Playback tests for composition and timing in standalone and Sculta scenes."""
from pathlib import Path
import shutil
import unittest

from motiva.glb import Scene, unpack
from motiva.language import Program
from motiva.session import read_model
from tests.test_glb import assembly

ROOT = Path(__file__).resolve().parents[1]
PAIR = """left = joint("left")
right = joint("right")
sequence("reach", duration=1)
left | slide(x, distance=10)
left | hinge(y, angle=30)
mark("contact", at=.8)
clip("transfer", duration=4)
"""


class SequenceTests(unittest.TestCase):
    def test_mirror_retime_remap_and_named_events(self):
        p = Program(Scene(assembly()), PAIR + '''
use("reach", period=1.5)
use("reach", at=event("contact")+.5, remap=[(left,right)], mirror=x)
mark("test", at=event("contact", 2))
''')
        t = p.take()
        self.assertEqual([m["name"] for m in t.markers], ["contact", "contact", "test"])
        self.assertAlmostEqual(t.markers[-1]["time"], 2.5)
        self.assertAlmostEqual(t.delta("left", .75)[0][0], .005)
        self.assertAlmostEqual(t.delta("right", 1.7)[0][0], 0.)
        self.assertAlmostEqual(t.delta("right", 3)[0][0], -.01)
        self.assertAlmostEqual(t.delta("right", 3)[1][1], -t.delta("left", 3)[1][1])
        self.assertEqual(p.report()["sequences"], ["reach"])
        doc, _ = unpack(p.export(optimize=True))
        self.assertEqual(doc["animations"][0]["extras"]["markers"], t.markers)

    def test_overlap_rejected_explicit_add_and_legacy_warning(self):
        for source in [
            'use("reach")\nuse("reach", at=.5)',
            'use("reach")\nleft | slide((-1,0,0), 4, start=.8)',
            'left | hinge(y, angle=10)\nuse("reach", at=1)',
        ]:
            with self.assertRaisesRegex(ValueError, "overlapping"):
                Program(Scene(assembly()), PAIR + source)
        p = Program(Scene(assembly()), PAIR + 'use("reach")\nuse("reach", at=.5, blend="add")')
        self.assertAlmostEqual(p.take().delta("left", 2)[0][0], .02)
        p = Program(Scene(assembly()), PAIR + 'left | slide(x, 1)\nleft | slide(x,2)')
        self.assertIn("overlapping", p.report()["warnings"][0])

    def test_invalid_placements(self):
        for line in ['use("reach", repeat=5)', 'use("reach", mirror=(0,0,0))',
                     'use("reach", at=-1)', 'use("bad")', 'use("reach", period=0)',
                     'use("reach", repeat=1.5)', 'use("reach", remap=[(left,"lost")])',
                     'use("reach", at=event("contact"))']:
            with self.subTest(line=line), self.assertRaises(ValueError):
                Program(Scene(assembly()), PAIR + line)

    @unittest.skipUnless(shutil.which("sculta"), "needs Sculta")
    def test_pip_two_speeds_contacts_turns_release(self):
        model = Scene(read_model(ROOT / "examples/bench.sculta"))
        src = (ROOT / "examples/sequence.motiva").read_text(encoding="utf-8")
        for cycle in (1.6, 2.1):
            p = Program(model, src.replace("cycle = 1.6", f"cycle = {cycle}"))
            take = p.take()
            self.assertEqual(len(take.markers), 2)
            for i, mark in enumerate(take.markers):
                t = mark["time"]
                self.assertAlmostEqual(t, .4+(.375+i)*cycle)
                pose = take.sample(list(p.joints.values()), t, p.unit)["world"]
                self.assertAlmostEqual(pose["ram"]["pivot"][2], 47, places=4)
            self.assertAlmostEqual(sum(c.value(take.duration) for c in take.curves["wheel"]), 720)
            self.assertAlmostEqual(sum(c.value(take.duration) for c in take.curves["lever"]), 0)
            self.assertTrue(take.loop)

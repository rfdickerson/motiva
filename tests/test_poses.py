"""Poses are shared between clips but contribute only the components used."""
import math
import unittest

from motiva.glb import Scene, unpack
from motiva.language import Program
from tests.test_glb import assembly

RIG = '''units("mm")
arm = joint("left", pivot=(0,0,0))
hand = joint("right", parent=arm, pivot=(100,0,0))
lamp = joint("panel", pivot=(0,0,0))
'''

POSES = '''pose("ready", [(arm,(0,0,90)), (hand,(0,0,0), (0,0,40))])
pose("palm", [("hand", (45,0,0))])
'''


class PoseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scene = Scene(assembly())

    def program(self, code):
        return Program(self.scene, RIG + code)

    def test_reuse_partial_poses_and_local_offsets(self):
        program = self.program(POSES + '''clip("wave", duration=3, loop=True)
play([(0,"rest"), (1,"ready"), (2,"palm"), (3,"rest")])
clip("raise", duration=1)
play([(0,"rest"), (1,"ready")])
''')
        self.assertEqual(set(program.poses), {"ready", "palm"})
        self.assertEqual(program.poses["ready"]["hand"], ((0,0,0),(0,0,40)))
        joints = list(program.joints.values())
        for name in ("wave", "raise"):
            hand = program.take(name).sample(joints, 1, program.unit)["world"]["hand"]
            self.assertEqual(hand["pivot"], [0,100,40])
        hand = program.take("wave").sample(joints, 2, program.unit)["world"]["hand"]
        self.assertEqual(hand["pivot"], [100,0,0])
        self.assertAlmostEqual(hand["rotation_xyzw"][0], math.sin(math.pi/8))
        self.assertEqual(len(program.take("wave").curves["hand"]), 2)
        self.assertEqual(len(program.take("raise").curves["hand"]), 1)
        self.assertNotIn("lamp", program.take().curves)
        self.assertEqual(program.report()["clips"][0]["motions"], ["play"])
        doc, _ = unpack(program.export())
        self.assertEqual([len(c["channels"]) for c in doc["animations"]], [3, 2])

    def test_per_key_easing_and_additive_motion(self):
        program = self.program(POSES + '''clip("reach", duration=2)
play([(0,"rest","ease_in"), (1,"ready"), (2,"rest")], ease="linear")
hand | slide(z, distance=20, ease="linear")
''')
        self.assertAlmostEqual(program.take().delta("hand", .5)[0][2], .015)
        self.assertAlmostEqual(program.take().delta("hand", 1.5)[0][2], .035)

    def test_xyz_rotation_and_spring(self):
        pose = self.program('''pose("turn", [(arm,(45,-60,23))])
clip("turn",1,fps=1)
play([(0,"rest"), (1,"turn")], ease=spring(cycles=2))
''')
        keys = self.program('''clip("turn",1,fps=1)
arm | hinge(x,45,ease=spring()) | hinge(y,-60,ease=spring()) | hinge(z,23,ease=spring())
''')
        self.assertTrue({0,.25,.5,.75,1}.issubset(pose.clips[0].times))
        self.assertEqual(pose.clips[0].times, keys.clips[0].times)
        self.assertEqual(pose.clips[0].tracks, keys.clips[0].tracks)

    def test_invalid_pose_or_sequence(self):
        start = POSES + 'clip("reach",1)\n'
        seq = 'play([(0,"rest"),(1,"ready")])'
        cases = [
            ('pose("rest", [(arm,x)])', "already defined"),
            ('pose("empty", [])', "nonempty list"),
            ('pose("new", [("unk",x)])', "unknown joint"),
            ('pose("new", [(arm,x),(arm,y)])', "duplicate joint"),
            ('pose("new", [(arm,123)])', "expected"),
            ('pose("new", [(arm,x,(1,2))])', "expected"),
            (POSES + POSES, "already defined"),
            (seq, "active clip"),
            (start + POSES, "before the first clip"),
            (start + 'play([(0,"rest")])', "at least two"),
            (start + 'play([(0,"rest"),(1,"missing")])', "unknown pose"),
            (start + 'play([(0,"rest"),(1,"rest")])', "nonzero"),
            (start + 'play([(1,"rest"),(0,"ready")])', "increase"),
            (start + 'play([(0,"ready"),(1,"rest")],ease="weird")', "ease"),
            (start + seq + "\n" + seq, "one play"),
            (start + 'arm | ballistic((0,0,1000))\n' + seq, "ballistic"),
            (start + seq + '\narm | ballistic((0,0,1000))', "ballistic"),
        ]
        for code, message in cases:
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, "line .*" + message):
                self.program(code)


if __name__ == "__main__":
    unittest.main()

"""Two-link IK coverage from source to exported quaternion channels."""
import math
from pathlib import Path
import unittest

from motiva.glb import Scene, unpack
from motiva.language import Program
from tests.test_glb import assembly, values


RIG = '''units("mm")
base = joint(pivot=(0,0,0))
shoulder = joint("left", parent=base, pivot=(0,0,0))
elbow = joint("right", parent=shoulder, pivot=(100,0,0))
tip = joint("panel", parent=elbow, pivot=(200,0,0))
'''
ROOT = Path(__file__).resolve().parents[1]


def sample(program, t):
    return program.take().sample(list(program.joints.values()), t, program.unit)


class IKTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scene = Scene(assembly())

    def test_spatial_target_and_pole(self):
        for side in (-1, 1):
            p = Program(self.scene, RIG + f'''clip("place",1)
tip | ik(target=(60,80,0), pole=(0,0,{side*100}))
''')
            world = sample(p, .3)["world"]
            self.assertEqual(world["tip"]["pivot"], [60,80,0])
            elbow = world["elbow"]["pivot"]
            self.assertLess(math.dist(elbow, (30,40,side*math.sqrt(7500))), 1e-6)
            self.assertAlmostEqual(math.dist(elbow, (60,80,0)), 100, places=6)

    def test_moving_parent_and_independent_tip_rotation(self):
        # The wrist stays on a fixed mark as the shoulder's frame turns and slides.
        p = Program(self.scene, RIG + '''clip("hold",2)
base | spin(z, turns=.5) | slide(x, distance=25)
shoulder | slide(y, distance=10)
tip | ik(target=(60,50,70), pole=(0,200,0)) | hinge(x, angle=65)
''')
        for i in range(21):
            pose = sample(p, i*.1)
            world = pose["world"]
            self.assertEqual(world["tip"]["pivot"], [60,50,70])
            self.assertAlmostEqual(pose["ik"]["tip"]["error"], 0)
            for a, b in [("shoulder", "elbow"), ("elbow", "tip")]:
                self.assertAlmostEqual(math.dist(world[a]["pivot"], world[b]["pivot"]), 100, places=5)
        self.assertNotEqual(world["tip"]["rotation_xyzw"], world["elbow"]["rotation_xyzw"])
        self.assertEqual(world["shoulder"]["pivot"], [25,-10,0])

    def test_bent_rest_and_keyed_track_bake(self):
        rig = RIG.replace("200,0,0", "100,100,0")
        p = Program(self.scene, rig + '''clip("arc",2,fps=3,loop=True)
tip | ik(target=[(0,(100,100,0),"ease_in"), (.5,(100,0,100)), (2,(100,100,0))],
         pole=(100,0,0), ease="linear")
''')
        self.assertEqual(sample(p, 0)["world"]["elbow"]["pivot"], [100,0,0])
        self.assertEqual(sample(p, .25)["world"]["tip"]["pivot"], [100,75,25])
        self.assertEqual(sample(p, 1.25)["world"]["tip"]["pivot"], [100,50,50])
        self.assertEqual(p.report()["warnings"], [])
        self.assertEqual(p.report()["clips"][0]["motions"], ["ik"])
        doc, data = unpack(p.export())
        anim, = doc["animations"]
        self.assertEqual(len(anim["channels"]), 2)
        driven = set()
        for ch in anim["channels"]:
            self.assertEqual(ch["target"]["path"], "rotation")
            driven.add(doc["nodes"][ch["target"]["node"]]["name"])
            sampler = anim["samplers"][ch["sampler"]]
            self.assertIn((.5,), values(doc, data, sampler["input"]))
            for q in values(doc, data, sampler["output"]):
                self.assertAlmostEqual(math.hypot(*q), 1, places=6)
        self.assertEqual(driven, {"shoulder","elbow"})

    def test_singularities(self):
        # Full fold, aligned pole, straight extension and an opposite ray.
        for target in [(0,0,0), (50,0,0), (200,0,0), (-200,0,0)]:
            p = Program(self.scene, RIG + f'''clip("align",1)
tip | ik(target={target}, pole=(100,0,0))
''')
            pose = sample(p, 0)["world"]
            self.assertEqual(pose["tip"]["pivot"], list(target))
            self.assertAlmostEqual(math.hypot(*pose["elbow"]["pivot"]), 100, places=6)
            for j in pose.values():
                self.assertAlmostEqual(math.hypot(*j["rotation_xyzw"]), 1, places=6)

    def test_clamping_bounds_and_error_units(self):
        rig = RIG.replace("200,0,0", "280,0,0")
        for x, limit in [(0,80), (30,80), (400,280)]:
            code = rig + f'''clip("reach",1)
tip | ik(target=({x},0,0), pole=(0,1,0)'''
            with self.assertRaisesRegex(ValueError, r"line 7: IK target for tip unreachable.*\[80, 280\] mm"):
                Program(self.scene, code + ")")
            p = Program(self.scene, code + ', unreachable="clamp")')
            pose = sample(p, .5)
            self.assertEqual(pose["world"]["tip"]["pivot"], [limit,0,0])
            self.assertAlmostEqual(pose["ik"]["tip"]["error"], abs(x-limit))
            self.assertAlmostEqual(p.report()["clips"][0]["ik"][0]["max_error"], abs(x-limit))
            self.assertIn("clamped tip", p.report()["warnings"][0])

    def test_invalid_constraints_and_peak_detection(self):
        code = RIG + 'clip("arc",1,fps=1)\n'
        solve = 'tip | ik(target=(60,80,0), pole=(0,0,100))'
        for op in ["elbow | spin(y)", "shoulder | hinge(x, 5)", "elbow | slide(z, 10)", "tip | slide(x, 10)"]:
            for order in [(op, solve), (solve, op)]:
                with self.assertRaisesRegex(ValueError, "conflicts with IK"):
                    Program(self.scene, code + "\n".join(order))
        with self.assertRaisesRegex(ValueError, "another IK chain"):
            Program(self.scene, code + solve + "\n" + solve)
        with self.assertRaisesRegex(ValueError, "zero-length"):
            Program(self.scene, (code + solve).replace("100,0,0", "0,0,0"))
        with self.assertRaisesRegex(ValueError, "grandparent"):
            Program(self.scene, code + solve.replace("tip |", "shoulder |"))
        with self.assertRaisesRegex(ValueError, "unreachable at 0.25s"):
            Program(self.scene, code + '''tip | ik(target=[(0,(50,0,0)),(1,(195,0,0))],
                pole=(0,1,0),ease=spring(cycles=2,damping=2))''')
        for bad in ['target=[(0,x), (0,y)]', 'target=[(.5,x)]', 'target=(1,2)',
                    'target=x, unreachable="jump"', 'target=x, ease="missing"']:
            with self.assertRaisesRegex(ValueError, "line 7"):
                Program(self.scene, code + f'tip | ik({bad}, pole=(0,1,0))')

    @unittest.skipUnless((ROOT / "assets/rook.glb").is_file(), "needs the staged Patina Rook")
    def test_rook_tracks_seam_and_holds_for_scan(self):
        p = Program(Scene((ROOT / "assets/rook.glb").read_bytes()),
                    (ROOT / "examples/reach.motiva").read_text(encoding="utf-8"))
        self.assertEqual(p.report()["warnings"], [])
        for t in (1.7, 2, 2.25, 2.8, 3.03, 3.35):
            pose = sample(p, t)
            self.assertEqual(pose["world"]["lamp"]["pivot"][:2], [-.823, .52])
            self.assertAlmostEqual(pose["ik"]["lamp"]["error"], 0)
        self.assertEqual(sample(p, 3.03)["world"]["lamp"]["pivot"][2], 1.14)


if __name__ == "__main__":
    unittest.main()

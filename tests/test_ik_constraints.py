"""Constrained reach, moving targets and world-space exported playback."""
import math
from pathlib import Path
import unittest

from motiva.glb import Scene, unpack
from motiva.ik import measure, playback
from motiva.language import Program
from motiva.server import call
from motiva.session import Session
from tests.test_glb import assembly
from tests.test_ik import RIG, ROOT, sample


class HingeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scene = Scene(assembly())

    def solve(self, arguments, rig=RIG, tail=""):
        return Program(self.scene, rig + 'clip("place",1,fps=10)\n'
                       + 'tip | ik(pole=(0,100,20), ' + arguments + ')\n' + tail)

    def test_skew_axes_and_moving_parent(self):
        # 90° on the first local Z hinge, −90° on local Y reaches straight up.
        p = self.solve('axes=((0,0,2),y), limits=((0,90),(-90,0)), target=(0,100,100)')
        diag, = p.report()["clips"][0]["ik"]
        self.assertEqual(diag["angles_deg"], {"shoulder": 90, "elbow": -90})
        self.assertIsNone(diag["limiting_joint"])
        self.assertEqual(sample(p, 0)["world"]["tip"]["pivot"], [0,100,100])
        # Attach the target offset to the moving base. Both local axes stay fixed.
        p = self.solve('axes=(z,y), limits=((0,90),(-90,0)), target=(0,100,100), target_joint=base',
                       tail='base | hinge(y,angle=90) | slide(x,distance=30)')
        self.assertEqual(sample(p, 1)["world"]["tip"]["pivot"], [130,100,0])
        for t in (0,.2,.5,.9,1):
            for joint, i in (("shoulder",2), ("elbow",1)):
                q = p.take().delta(joint, t)[1]
                self.assertAlmostEqual(abs(q[i]), 1/math.sqrt(2))
                self.assertAlmostEqual(q[3], 1/math.sqrt(2))

    def test_both_limits_checked_and_alternate_branch(self):
        # The positive-Y pole prefers a raised shoulder. The elbow stop
        # permits only the opposite branch, which still reaches exactly.
        p = self.solve('axes=(z,z), limits=((-45,45),(30,120)), target=(100,100,0)')
        self.assertEqual(sample(p,0)["world"]["elbow"]["pivot"], [100,0,0])
        self.assertEqual(sample(p,0)["world"]["tip"]["pivot"], [100,100,0])
        p = self.solve('axes=(z,z), limits=((-30,30),(0,0)), target=(0,200,0), unreachable="clamp"')
        item, = p.report()["clips"][0]["ik"]
        self.assertEqual(item["limiting_joint"], "shoulder")
        self.assertAlmostEqual(item["max_error"], 200)
        self.assertEqual(item["angles_deg"], {"shoulder":30, "elbow":0})

    def test_worst_miss_uses_authored_subframe_and_reports_units(self):
        args = ('axes=(z,z), limits=((-90,90),(-30,30)), '
                'target=[(0,(200,0,0)), (.625,(100,0,0)), (1,(180,0,0))]')
        for _ in range(2):
            with self.assertRaisesRegex(ValueError, r"unreachable at 0.625s, frame 6.25 .*elbow angle limit "
                                        r"\[-30, 30\].*remaining distance 93.18516\d+ mm"):
                self.solve(args)
        p = self.solve(args + ', unreachable="clamp"')
        item, = p.report()["clips"][0]["ik"]
        self.assertEqual((item["limiting_joint"], item["reason"]), ("elbow", "angle limit"))
        self.assertEqual((item["worst_time"], item["worst_frame"]), (.625, 6.25))
        self.assertAlmostEqual(item["max_error"], 200*math.cos(math.pi/12)-100)
        self.assertEqual(item["angles_deg"], {"shoulder":15, "elbow":-30})
        self.assertAlmostEqual(sample(p, .625)["ik"]["tip"]["error"], item["max_error"])
        sample(p, .3)
        self.assertEqual(p.report()["clips"][0]["ik"][0], item)

    def test_off_plane_clamp_respects_depth_and_fixed_axial_offset(self):
        rig = RIG.replace("100,0,0", "100,0,10").replace("200,0,0", "200,0,30")
        args = 'axes=(z,z), target=(100,0,80)'
        with self.assertRaisesRegex(ValueError, r"shoulder hinge axis.*50 mm"):
            self.solve(args, rig)
        p = self.solve(args+', unreachable="clamp"', rig)
        self.assertEqual(sample(p,0)["world"]["tip"]["pivot"], [100,0,30])
        self.assertAlmostEqual(sample(p,0)["ik"]["tip"]["error"], 50)

    def test_locked_dead_center_and_unsafe_interpolation(self):
        with self.assertRaisesRegex(ValueError, "elbow angle limit"):
            self.solve('axes=(z,z), limits=((-180,180),(0,0)), target=(100,0,0)')
        # The two allowed poses enclose a forbidden 20° gap. A shortest-arc
        # quaternion interpolation would move across the mechanical stop.
        with self.assertRaisesRegex(ValueError, "jumps through its angle limits"):
            self.solve('axes=(z,z), limits=((-170,170),(0,0)), '
                       'target=[(0,(-196.96,34.73,0)), (.1,(-196.96,-34.73,0))], '
                       'unreachable="clamp"')

    def test_skew_nearest_interior_point(self):
        # A tilted outer link traces a torus. The closest point in the meridian
        # to (150,0,100) sits on the ray from the elbow to that target.
        p = self.solve('axes=(z,y), target=(150,0,100), unreachable="clamp"')
        point = sample(p,0)["world"]["tip"]["pivot"]
        expected = (100+100/math.sqrt(5), 0, 200/math.sqrt(5))
        self.assertLess(math.dist(point, expected), 1e-6)
        self.assertAlmostEqual(sample(p,0)["ik"]["tip"]["error"], math.hypot(50,100)-100)

    def test_target_offset_follows_translated_rotating_frame(self):
        rig = RIG + 'fixture = joint(pivot=(60,0,0))\n'
        p = self.solve('axes=(z,z), target_joint=fixture, target=[(0,(10,0,0)), (1,(30,0,0))]',
                       rig, 'fixture | slide(y,distance=10) | hinge(z,angle=90)')
        for t, target in [(0,[70,0,0]), (.5,[60+10*math.sqrt(2),5+10*math.sqrt(2),0]), (1,[60,40,0])]:
            pose = sample(p,t)
            self.assertLess(math.dist(pose["ik"]["tip"]["target"],target), 1e-6)
            self.assertLess(math.dist(pose["world"]["tip"]["pivot"],target), 1e-6)
        report, = measure(p,p.export(optimize=True))
        self.assertEqual(report["units"], "mm")
        self.assertEqual(report["samples"], 121)
        self.assertLess(report["max_error"], 1)

    def test_validate_constraints_and_cyclic_targets(self):
        for bad, message in [('axes=(x,)', 'axes'), ('axes=(x,(0,0,0))', 'nonzero'),
                             ('limits=((0,1),(0,1))', 'require axes'),
                             ('axes=(z,z), limits=((2,1),(-10,10))', 'min <= max'),
                             ('axes=(z,z), limits=((-200,200),(0,0))', '360'),
                             ('target_joint="bad"', 'unknown IK target_joint'),
                             ('target_joint=tip', 'independent'),
                             ('target_joint=elbow', 'independent')]:
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, message):
                self.solve('target=(100,0,0), '+bad)

    def test_independent_modelers_without_sculta_metadata(self):
        rig = RIG.replace('"left"','"Rotor/East"').replace('"right"','"Rotor/West"').replace('"panel", ','')
        for model in ("blender", "assimp"):
            with self.subTest(model=model):
                data = (ROOT / "tests/fixtures" / (model+".glb")).read_bytes()
                self.assertNotIn("sculta_unit", unpack(data)[0]["asset"].get("extras", {}))
                p = Program(Scene(data), rig + '''clip("sweep",1,fps=60)
tip | ik(target=[(0,(100,100,0)), (1,(120,70,0))], pole=(0,100,0),
         axes=(z,z), limits=((-45,120),(-135,20)))''')
                result, = measure(p,p.export(optimize=True))
                self.assertLess(result["max_error"], .5)

    def test_structured_ik(self):
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "rig.glb").write_bytes(assembly())
            session = Session(root)
            call(session, "eval", {"source":"rig.glb", "code":RIG})
            report, _ = call(session, "solve_ik", {
                "name": "turn", "duration": 1, "effector": "tip", "target_joint": "base",
                "target": [0,100,100], "pole":[0,100,20],
                "axes":[[0,0,1],[0,1,0]], "limits":[[0,90],[-90,0]],
            })
            self.assertEqual(report["clips"][0]["ik"][0]["angles_deg"], {"shoulder":90, "elbow":-90})
            self.assertEqual(call(session, "sample", {"joint":"tip","times":[0]})[0]["poses"][0]
                             ["world"]["tip"]["pivot"], [0,100,100])

    @unittest.skipUnless((ROOT / "assets/rook.glb").is_file(), "needs staged Rook")
    def test_rook_optimized_contact_at_120_hz(self):
        source = Scene((ROOT / "assets/rook.glb").read_bytes())
        for name in ("constrained", "reach"):
            with self.subTest(clip=name):
                p = Program(source, (ROOT / "examples" / (name+".motiva")).read_text())
                glb = p.export(optimize=True)
                doc, data = unpack(glb)
                clip, = doc["animations"]
                pose = playback(doc, data, clip)
                self.assertLess(len(glb), len(p.export()))
                measured, = measure(p,glb)
                self.assertEqual((measured["hz"], measured["samples"]), (120,601))
                self.assertLess(measured["max_error"], .001)
                # Check against a separately specified 20 cm path, including
                # between original 30 fps keys and after coming to rest.
                for i in range(204,403):
                    t = i/120
                    z = 1.24 + .1*math.cos(math.pi*min(1., (t-1.7)/1.1))
                    self.assertLess(math.dist(pose("lamp",t)[0],(-.823,.52,z)), .001, f"{t:g}s")


if __name__ == "__main__":
    unittest.main()

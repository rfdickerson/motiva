"""Analytic contact and glTF playback, without requiring a physics runtime."""
from pathlib import Path
import math
import shutil
import tempfile
import unittest

from motiva.glb import Scene, metrics, unpack
from motiva.language import Program
from motiva.session import read_model
from tests.test_glb import assembly, values


def motion(args, height=1, duration=3, fps=30, unit="m"):
    return Program(Scene(assembly()), f'''units("{unit}")
body = joint("panel", pivot=(0,0,{height}))
clip("throw", duration={duration}, fps={fps})
body | ballistic({args})''')


def at(program, time):
    return program.take().delta("body", time)[0]


class PhysicsTests(unittest.TestCase):
    def test_impact_times_and_bounce_apexes_independent_of_frame_rate(self):
        # A 1 m fall in g=2 reaches the floor in 1 s. The first bounce
        # takes another second and reaches a quarter of the original height.
        profiles = []
        for fps in (1, 24, 60, 120):
            p = motion("gravity=2, restitution=.5, settle=.3, start=.1", fps=fps)
            clip, = p.clips
            markers = clip.extras["markers"]
            self.assertEqual([m["time"] for m in markers], [1.1, 2.1, 2.6])
            self.assertEqual([m["speed_m_s"] for m in markers], [2., 1., .5])
            self.assertEqual([m["settled"] for m in markers], [False, False, True])
            self.assertTrue({.1, 1.1, 1.6, 2.1, 2.35, 2.6}.issubset(clip.times))
            self.assertEqual(at(p, .05), (0,0,0))
            self.assertAlmostEqual(at(p, .6)[2], -.25)
            self.assertAlmostEqual(at(p, 1.6)[2], -.75)
            self.assertEqual(at(p, 3)[2], -1.)
            profile = [at(p, t/100)[2] for t in range(301)]
            self.assertGreaterEqual(min(profile), -1.)
            profiles.append(profile)
        self.assertTrue(all(x == profiles[0] for x in profiles))

    def test_units_velocity_and_friction(self):
        p = motion("velocity=(3000,4000,0), floor=250, gravity=2, restitution=0, friction=1",
                   unit="mm", height=1250)
        # After 1 s the 5 m/s initial speed loses 2 m/s to the normal
        # impulse. The subsequent 3 m/s slide ends at 2.5 s, without reversal.
        self.assertEqual(at(p, 1), (3, 4, -1))
        self.assertLess(math.dist(at(p, 2), (4.2, 5.6, -1)), 1e-12)
        self.assertLess(math.dist(at(p, 2.5), (4.35, 5.8, -1)), 1e-12)
        self.assertEqual(at(p, 2.5), at(p, 3))
        self.assertIn(2.5, p.clips[0].times)
        self.assertEqual(p.take().sample(list(p.joints.values()), 3, "mm")
                         ["world"]["body"]["pivot"], [4350,5800,250])

    def test_stopping_impulse_cannot_reverse_tangent_or_spin(self):
        p = motion("velocity=(-.25,0,0), gravity=2, spin=-90, restitution=.5, friction=.5, settle=.6")
        self.assertEqual(at(p, 1), (-.25, 0, -1))
        self.assertEqual(at(p, 3), (-.25, 0, -1))
        spin = next(c for c in p.take().curves["body"] if c.kind == "rot")
        self.assertAlmostEqual(spin.value(1), -90)
        self.assertAlmostEqual(spin.value(1.5), -112.5)
        self.assertAlmostEqual(spin.value(3), -135)

    def test_baked_glb_has_exact_contact_samples_and_preserves_world_frame(self):
        p = motion("velocity=(0,1,0), gravity=2, restitution=.5, spin=90, friction=0", fps=4)
        out = p.export()
        self.assertEqual(out, p.export())
        doc, buf = unpack(out)
        anim, = doc["animations"]
        self.assertEqual(anim["extras"]["markers"], p.take().markers)
        self.assertEqual({ch["target"]["path"] for ch in anim["channels"]}, {"translation", "rotation"})
        for channel in anim["channels"]:
            sampler = anim["samplers"][channel["sampler"]]
            self.assertEqual(sampler["interpolation"], "LINEAR")
            times = [time for time, in values(doc, buf, sampler["input"])]
            frames = values(doc, buf, sampler["output"])
            if channel["target"]["path"] == "translation":
                self.assertGreaterEqual(min(y for x, y, z in frames), 0.)
                self.assertEqual(frames[times.index(1.)], (0., 0., -1.))
                self.assertEqual(frames[times.index(1.5)], (0., .25, -1.5))
            else:
                q = frames[times.index(1.)]
                self.assertLess(math.dist(q, (0., math.sqrt(.5), 0., math.sqrt(.5))), 1e-6)

    def test_ground_initial_conditions_and_truncated_flight(self):
        launch = motion("velocity=(0,0,2), gravity=2, restitution=0", height=0, duration=2)
        self.assertEqual(at(launch, 1)[2], 1)
        self.assertEqual(launch.take().markers[0]["time"], 2.)
        inbound = motion("velocity=(0,0,-4), gravity=2, restitution=.5", height=0, duration=.8)
        self.assertEqual(inbound.take().markers[0]["time"], 0.)
        self.assertAlmostEqual(at(inbound, .8)[2], .96)
        rest = motion("velocity=(-1,0,0), friction=0", height=0)
        self.assertFalse(rest.take().markers)
        self.assertEqual(at(rest, 3), (-3,0,0))
        flight = motion("gravity=2", duration=.5)
        self.assertFalse(flight.take().markers)
        self.assertEqual(at(flight, .5), (0,0,-.25))

    def test_reject_nonphysical_parameters_and_incompatible_channels(self):
        for invalid in ["floor=2", "velocity=(1,2)", "velocity=(x,0,0)", "gravity=0",
                        "settle=-.1", "start=3", "friction=-1", "restitution=1.01"]:
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "line 4"):
                motion(invalid)
        with self.assertRaisesRegex(ValueError, "256 impacts"):
            motion("gravity=100, restitution=1", duration=600)
        for code in [
            'a=joint()\nb=joint("left",parent=a)\nclip("c",1)\nb | ballistic()',
            'b=joint("left")\nclip("c",1)\nb | spin(z) | ballistic()',
            'b=joint("left")\nclip("c",1)\nb | ballistic() | spin(z)',
        ]:
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, "ballistic"):
                Program(Scene(assembly()), code)

    @unittest.skipUnless(shutil.which("sculta"), "requires Sculta")
    def test_dock_07(self):
        examples = Path(__file__).resolve().parents[1] / "examples"
        source = examples / "drop.sculta"
        scene = Scene(read_model(source))
        code = (examples / "drop.motiva").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as temp:
            low = Path(temp) / "game.sculta"
            low.write_text(source.read_text(encoding="utf-8").replace("_low = 0", "_low = 1"),
                           encoding="utf-8")
            game = Scene(read_model(low))
        self.assertEqual({n.path for n in scene.nodes.values()}, {n.path for n in game.nodes.values()})
        a, b = (Program(s, code) for s in (scene, game))
        self.assertEqual(a.clips, b.clips)
        self.assertLess(metrics(b.export())["triangles"], metrics(a.export())["triangles"] // 2)
        for bounce, count in [(".12", 2), (".49", 6), (".66", 9)]:
            p = Program(scene, code.replace("restitution=.49", "restitution=" + bounce))
            take = p.take("drop")
            self.assertEqual(len(take.markers), count)
            last = take.markers[-1]
            self.assertTrue(last["settled"])
            self.assertLess(last["time"], take.duration)
            self.assertEqual(take.delta("pod", last["time"]), take.delta("pod", take.duration))
            self.assertAlmostEqual(p.joints["pod"].pivot[2] + take.delta("pod", take.duration)[0][2], .18)
            self.assertEqual(unpack(p.export())[0]["animations"][0]["name"], "drop")

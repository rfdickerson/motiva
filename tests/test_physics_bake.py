"""Contact and secondary release checks using only GLB data during playback."""
from pathlib import Path
import math
import shutil
import unittest

from motiva.glb import Scene, matrix, unpack
from motiva.language import Program
from motiva.session import read_model
from tests.test_glb import assembly, position, values
from tests.test_physics import at, motion
from tests.test_reduction import playback


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


def driver(args, fps=30):
    return Program(Scene(assembly()), f'''
head = joint("left")
tip = joint("right", parent=head)
clip("stop", 2, fps={fps})
head | rot(z, [(.1,0),(.6,45)], ease="linear")
tip | secondary(y, {args})''')


class SurfaceTests(unittest.TestCase):
    def test_equal_support_and_normal_rebound(self):
        # Each shape extends 0.5 m along -n. At z=1.625 the clearance is
        # 0.8 m. The normal component of gravity is 8 m/s².
        for collider in ['("sphere", .5)', '("box", (.6,1,.8))',
                         '("hull", [(-.3,0,-.4), (.2,0,.1)])']:
            with self.subTest(collider=collider):
                program = motion(f"gravity=10, normal=(3,0,4), collider={collider}, "
                                 "friction=1, restitution=.5", height=1.625)
                impact, second = program.take().markers[:2]
                self.assertAlmostEqual(impact["time"], math.sqrt(.2))
                self.assertAlmostEqual(impact["speed_m_s"], math.sqrt(12.8))
                self.assertAlmostEqual(second["time"], 2*impact["time"])
                self.assertAlmostEqual(at(program, impact["time"])[2], -1.)
                self.assertGreater(at(program, 1.5*impact["time"])[0], 0)
        mm = motion('normal=(3,0,4), collider=("sphere",500), gravity=10', 1625, unit="mm")
        self.assertAlmostEqual(mm.take().markers[0]["time"], math.sqrt(.2))

    def test_static_and_kinetic_friction(self):
        args = "gravity=10, normal=(3,0,4), "
        self.assertEqual(at(motion(args + "friction=1", height=0), 1), (0., 0., 0.))
        slide = motion(args + "friction=.5", height=0)
        self.assertLess(math.dist(at(slide, 1), (.8, 0., -.6)), 1e-12)
        free = motion(args + "friction=0, velocity=(-.8,1,.6)", height=0)
        self.assertLess(math.dist(at(free, 1), (1.6, 1., -1.2)), 1e-12)
        lateral = motion(args + "friction=1, velocity=(0,1,0)", height=0)
        self.assertGreater(at(lateral, 1)[0], 0)
        self.assertEqual(at(lateral, 1), at(lateral, 3))
        for i in range(101):
            x, y, z = at(lateral, i/100)
            self.assertAlmostEqual(.6*x + .8*z, 0.)

    def test_tangent_launch_has_no_glancing_phantom_impact(self):
        p = motion("normal=(.2,.3,1), velocity=(.4,.1,-.11)", height=0)
        self.assertEqual(p.take().markers, [])

    def test_reject_bad_surfaces_and_shapes(self):
        for args in ["normal=(0,0,0)", "normal=x", "normal=(0,0,-1)",
                     'collider=("sphere",2)', 'collider=("sphere",0)',
                     'collider=("box",(1,-1,1))', 'collider=("hull",[])',
                     'collider=("hull",[(1,2)])', 'collider=("mesh",1)']:
            with self.subTest(args=args), self.assertRaisesRegex(ValueError, "line 4"):
                motion(args)


class SecondaryTests(unittest.TestCase):
    def test_inertia_from_start_and_stop_impulses(self):
        for damping in (.25, 1.):
            omega = math.tau*2
            wd = omega*math.sqrt(1-damping*damping)

            def impulse(dt):
                if dt <= 0:
                    return 0
                return math.exp(-damping*omega*dt) * (math.sin(wd*dt)/wd if wd else dt)

            for fps in (1, 30, 60):
                p = driver(f"source_axis=z, frequency=2, gain=.5, damping={damping}", fps)
                curve, = p.take().curves["tip"]
                self.assertEqual(curve.axis, (0., 1., 0.))
                for i in range(201):
                    t = i/100
                    expected = 45 * (impulse(t-.6) - impulse(t-.1))
                    self.assertAlmostEqual(curve.value(t), expected)
                self.assertGreater(len(p.clips[0].times), 5)

    def test_bad_drivers(self):
        for args in ["frequency=3", "source_axis=z, damping=0", "source_axis=z, damping=2",
                     "source_axis=z, frequency=0", "source_axis=(0,0,0)"]:
            with self.subTest(args=args), self.assertRaisesRegex(ValueError, "line 6"):
                driver(args)
        with self.assertRaisesRegex(ValueError, "parent rotation"):
            Program(Scene(assembly()), 'tip=joint("left")\nclip("c",1)\ntip | secondary(x)')


def exports(scene, name):
    source = (EXAMPLES / f"{name}.motiva").read_text(encoding="utf-8")
    for fps in (30, 60):
        program = Program(scene, source.replace("fps=30", f"fps={fps}"))
        for optimized in (False, True):
            doc, binary = unpack(program.export(optimize=optimized))
            yield fps, optimized, doc, binary


def channels(doc, binary):
    """Read ordinary glTF LINEAR samplers. No Motiva evaluators or physics."""
    animation, = doc["animations"]
    result = {}
    for channel in animation["channels"]:
        sampler = animation["samplers"][channel["sampler"]]
        if sampler["interpolation"] != "LINEAR":
            raise AssertionError("unexpected interpolation")
        node = doc["nodes"][channel["target"]["node"]]
        times = [t for t, in values(doc, binary, sampler["input"])]
        data = values(doc, binary, sampler["output"])
        result[node["name"], channel["target"]["path"]] = times, data
    return result


def vertices(doc, binary, name):
    """All vertices of the actual mesh at rest in Sculta coordinates."""
    i, = (i for i, node in enumerate(doc["nodes"]) if node.get("name") == name)
    for prim in doc["meshes"][doc["nodes"][i]["mesh"]]["primitives"]:
        for xyz in values(doc, binary, prim["attributes"]["POSITION"]):
            yield position(doc, i, xyz)


def contact_profile(doc, binary):
    # Recover all four boots relative to the pivot from the GLB hierarchy.
    # Project the deck's top surface and each animated sole onto the same axis.
    streams = channels(doc, binary)
    translation = streams["pod", "translation"]
    rotation = streams["pod", "rotation"]
    x0, z0, ny0 = translation[1][0]
    boots = {(x, y): [] for x in (False, True) for y in (False, True)}
    for x, y, z in vertices(doc, binary, "boots"):
        boots[x>x0, y>-ny0].append((x-x0, z-z0, -y-ny0))
    sx, sz = math.sin(math.radians(13)), math.cos(math.radians(13))
    top = max(sx*x + sz*z for x, _, z in vertices(doc, binary, "deck"))
    # The unbroken landing surface ends at the raised white perimeter line.
    radius = min(math.hypot(sz*x - sx*(z-.53), y)
                 for x, y, z in vertices(doc, binary, "inner_line"))
    impacts = {m["time"] for m in doc["animations"][0]["extras"]["markers"]}
    times = set(translation[0]) | set(rotation[0]) | impacts
    times.update(i/240 for i in range(math.ceil(240*translation[0][-1])))
    for t in sorted(times):
        x, z, ny = playback(*translation, t)
        rows = matrix({"rotation": playback(*rotation, t)})
        # n·(p + Rv) = n·p + (Rᵀn)·v, with n in glTF's Y-up frame.
        a, b, c = (sx*rows[0][j] + sz*rows[1][j] for j in range(3))
        gap = sx*x + sz*z - top
        if t in impacts:
            u, v, w = (sz*rows[0][j] - sx*rows[1][j] for j in range(3))
            for foot in boots.values():
                for i, j, k in foot:
                    if gap + a*i + b*j + c*k < .002:
                        across = sz*x - sx*(z-.53) + u*i + v*j + w*k
                        depth = ny + rows[2][0]*i + rows[2][1]*j + rows[2][2]*k
                        if math.hypot(across, depth) >= radius:
                            raise AssertionError(f"boot touches raised trim at {t:g}s")
        yield t, [gap + min(a*i + b*j + c*k for i, j, k in foot) for foot in boots.values()]


class ReleaseChecks(unittest.TestCase):
    @unittest.skipUnless(shutil.which("sculta"), "requires Sculta to build the sloped pad")
    def test_slope_contacts_on_real_exported_boot_vertices(self):
        scene = Scene(read_model(EXAMPLES / "slope.sculta"))
        reference = None
        for fps, optimized, doc, binary in exports(scene, "slope"):
            with self.subTest(fps=fps, optimized=optimized):
                extras = doc["animations"][0]["extras"]
                self.assertEqual(extras["fps"], fps)
                self.assertTrue(extras["markers"][-1]["settled"])
                impacts = [m["time"] for m in extras["markers"]]
                self.assertEqual(len(impacts), 5)
                if reference is None:
                    reference = impacts
                clock = channels(doc, binary)["pod", "translation"][0]
                for a, b in zip(impacts, reference, strict=True):
                    self.assertLess(abs(a-b), .001)
                    self.assertLess(min(abs(t-b) for t in clock), .001)
                for t, gaps in contact_profile(doc, binary):
                    self.assertGreater(min(gaps), -.001, f"boot penetration at {t:g}s")
                    if t in impacts or t >= impacts[-1]:
                        self.assertLess(max(gaps), .001, f"floating boot at {t:g}s")

    def test_antenna_overshoots_reverses_and_settles(self):
        scene = Scene((ROOT / "assets/rook.glb").read_bytes())
        for fps, optimized, doc, binary in exports(scene, "antenna"):
            with self.subTest(fps=fps, optimized=optimized):
                extras = doc["animations"][0]["extras"]
                self.assertEqual(extras["fps"], fps)
                self.assertEqual(extras["markers"], [{"name": "brake", "time": .82}])
                streams = channels(doc, binary)

                def angle(name, t):
                    x, _, _, w = playback(*streams[name, "rotation"], t)
                    return math.degrees(2*math.atan2(x, w))

                for t in (.82, .91, 1.085, 2.9):
                    self.assertAlmostEqual(angle("head", t), -18, delta=.05)
                self.assertGreater(angle("whip", .82), 4)
                self.assertLess(angle("whip", .91), -15)
                self.assertGreater(angle("whip", 1.085), 7)
                self.assertLess(abs(angle("whip", 1.26)), 5)
                self.assertLess(abs(angle("whip", 3)), .02)

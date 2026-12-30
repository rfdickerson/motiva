"""Motion sidecars exercised from source text through bound and baked poses."""

import math
from textwrap import dedent
import unittest

from motiva.glb import Scene, _pack, unpack
from motiva.language import Program
from tests.test_glb import assembly


def world(program, t, clip=None):
    return program.take(clip).sample(list(program.joints.values()), t, program.unit)["world"]


class LanguageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scene = Scene(assembly())

    def parse(self, code):
        return Program(self.scene, dedent(code).strip())

    def motion(self, pipe, args='"test", 1'):
        return self.parse(f'arm = joint("left")\nclip({args})\narm | {pipe}')

    def test_anchors_group_globs_exclusions_and_units(self):
        p = self.parse("""
            # A group defaults to its original Sculta pivot.
            body = joint("Stage", exclude="r*")
            tip = joint("Stage/r?ght", parent=body, pivot="base")
            handle = joint("panel", pivot=anchor("Stage/left"))
        """)
        self.assertEqual(p.unit, "mm")
        self.assertEqual(p.owners, {1: "body", 2: "tip", 3: "handle"})
        self.assertEqual(p.report()["bound"], 3)
        self.assertEqual(p.anchor("Stage", at="origin"), (1000, 3000, 2000))
        self.assertEqual(p.anchor(["left", "right"]), (2000, 6000, 4000))
        self.assertEqual([j["pivot"] for j in p.report()["joints"]],
                         [[1000, 3000, 2000], [500, 4500, 2000], [3000, 7500, 4000]])
        p = self.parse('units("cm")\na = joint("Stage/*")')
        self.assertEqual(p.anchor("left", at="base"), (300, 750, 300))
        self.assertLess(math.dist(p.joints["a"].pivot, (2, 6, 4)), 1e-9)

    def test_ambiguous_name_requires_path_or_explicit_wildcard(self):
        doc, binary = unpack(assembly())
        doc["nodes"][3]["name"] = "left"
        scene = Scene(_pack(doc, bytearray(binary)))
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            Program(scene, 'arm=joint("left")')
        self.assertEqual(Program(scene, 'arm=joint("Stage/left")').owners, {1: "arm"})
        self.assertEqual(Program(scene, 'arm=joint("left*")').owners, {1: "arm", 3: "arm"})

    def test_virtual_parent_axes_and_expression_precedence(self):
        p = self.parse("""
            units("m")
            base = joint(pivot=(1, 2, 3))
            arm = joint("left", parent=base, pivot=(2, 2, 3))
            quarter = 120 - 5 * (2 + 4)
            travel = [(0, 0), (1, sqrt(16) / 2)]
            clip("lift", duration=1)
            base | hinge((0, 0, 4), quarter)
            arm | rot((sin(pi/2),cos(radians(90)),0),
                [(0, 0), (1, quarter)]) | move(y, travel, gain=-1)
        """)
        pose = world(p, 1)
        self.assertEqual(pose["base"]["pivot"], [1, 2, 3])
        self.assertEqual(pose["arm"]["pivot"], [3, 3, 3])
        self.assertEqual(pose["arm"]["rotation_xyzw"], [.5, .5, .5, .5])
        self.assertEqual(p.report()["warnings"], [])

    def test_clips_hold_edges_keys_markers_and_sparse_tracks(self):
        p = self.parse("""
            a=joint("left")
            b=joint("right")
            clip("push", 1, fps=2)
            a | move(x, [(.11,2,"linear"), (.31,10), (.81,30)], ease="in")
            mark("release", .8)
            mark("engage", .11)
            clip("rest", 2, loop=true)
            b | spin(z, turns=1)
        """)
        self.assertEqual(p.take().name, "push")
        self.assertEqual(p.clips[0].times, [0, .11, .31, .5, .81, 1])
        self.assertEqual([m["name"] for m in p.clips[0].extras["markers"]], ["engage", "release"])
        for t, dx in [(0, 2), (.21, 6), (.56, 15), (1, 30)]:
            self.assertAlmostEqual(world(p, t)["a"]["pivot"][0], 2000 + dx)
        self.assertEqual(world(p, 1, "rest")["a"]["pivot"], [2000, 6000, 3000])
        self.assertTrue(unpack(p.export())[0]["animations"][1]["extras"]["loop"])
        with self.assertRaisesRegex(ValueError, "unknown clip"):
            p.take("missing")
        with self.assertRaisesRegex(ValueError, "time"):
            world(p, 1.01)

    def test_float32_key_collisions(self):
        # Distinct authored times on one curve cannot silently lose the endpoint.
        with self.assertRaises(ValueError):
            self.motion("rot(z, [(0,0),(.9999999999,1),(1,90)])")
        with self.assertRaisesRegex(ValueError, "spring peaks"):
            self.motion('slide(z,10,start=499.99996,end=500,ease=spring())', '"drop",500,fps=1')
        # If only the sample grid collides, preserve the authored key instead.
        p = self.motion('move(x,[(.49999998,0),(.50000002,10),(.7,0)],ease="linear")',
                        '"pulse", 1, fps=2')
        self.assertAlmostEqual(max(pos[0] for pos, _ in p.clips[0].tracks["arm"]), .01)

    def test_easing_names_and_aliases(self):
        for mode, fraction in {
            "linear": .25, "ease_in": .0625, "in": .0625, "ease_out": .4375, "out": .4375,
            "ease_in_out": .15625, "smooth": .15625, "smoother": .103515625,
            "sine": (1 - math.sqrt(.5))/2,
        }.items():
            with self.subTest(mode=mode):
                p = self.motion(f'slide(x, 100, ease="{mode}")')
                self.assertAlmostEqual(world(p, .25)["arm"]["pivot"][0], 2000 + 100*fraction)

    def test_spring_extrema_and_limits_between_frames(self):
        # With a 1 Hz sample grid all three peaks/troughs are off-grid.
        command = 'move(z, [(0,0),(1,40)], gain=2, ease=spring(cycles=2, damping=4)'
        p = self.motion(command + ', limits=(0,120))', '"settle", 1, fps=1')
        self.assertEqual(p.clips[0].times, [0, .25, .5, .75, 1])
        peak = 80*(1 + math.exp(-1))/(1 - math.exp(-4))
        self.assertAlmostEqual(world(p, .25)["arm"]["pivot"][2], 3000 + peak)
        self.assertEqual(world(p, 1)["arm"]["pivot"][2], 3080)
        with self.assertRaisesRegex(ValueError, "overshoot"):
            self.motion(command + ', limits=(0,90))', '"settle", 1, fps=1')

    def test_fast_eased_spins_preserve_signed_turns_at_low_fps(self):
        for mode in ('"smoother"', 'spring(cycles=2, damping=3)'):
            with self.subTest(mode=mode):
                p = self.motion(f'spin(z, turns=-5, ease={mode})', '"wheel", 1, fps=1, loop=True')
                qs = [q for _, q in p.clips[0].tracks["arm"]]
                angles = [math.degrees(2*math.atan2(a[3]*b[2] - a[2]*b[3], a[2]*b[2] + a[3]*b[3]))
                          for a, b in zip(qs, qs[1:])]
                self.assertLessEqual(max(map(abs, angles)), 120.00001)
                self.assertAlmostEqual(sum(angles), -1800)

    def test_screw_translation_follows_keyed_signed_turns(self):
        p = self.motion('screw(y, [(0,0),(.4,-2),(.6,-2),(1,0)], pitch=8, ease="linear")',
                        '"screw", 1, loop=True')
        self.assertAlmostEqual(world(p, .05)["arm"]["rotation_xyzw"][1], -math.sqrt(.5))
        for t, y in [(0, 6000), (.05, 5998), (.5, 5984), (.9, 5996), (1, 6000)]:
            self.assertEqual(world(p, t)["arm"]["pivot"][1], y)

    def test_piston_dwell_and_separate_return_ease(self):
        p = self.motion('piston(z,-80,start=.2,end=4.2,cycles=2,dwell=.4,extend=.25,'
                        'ease="in",return_ease="out")', '"ram", 5, loop=True')
        for t, z in [(0, 3000), (.4, 2980), (.6, 2920), (.9, 2920), (1.6, 2980),
                     (2.2, 3000), (2.9, 2920), (4.5, 3000)]:
            self.assertAlmostEqual(world(p, t)["arm"]["pivot"][2], z)

    def test_syntax_and_binding_diagnostics(self):
        cases = [
            ('a=joint("left")\na=2', "already defined"),
            ('a=joint("left", pivot="base", pivot="center")', "duplicate"),
            ('a=joint("left", parent="missing")', "parent"),
            ('a=joint("left", exclude="right")', "outside"),
            ('a=joint("Stage", exclude="Stage/*")', "no mesh"),
            ('a=joint("Stage")\nb=joint("left")', "already belongs"),
            ('a=joint("lef")', "did you mean left"),
            ('a=joint("Stage/*",pivot="origin")', "one selected node"),
            ('a=joint(left)', "undefined name"),
            ('a=joint("left")\na | spin(z)', "start a clip"),
            ('units("m")\nunits("mm")', "units"),
            ('p=anchor("left")\nunits("m")\na=joint("left",pivot=p)', "units"),
            ('clip("empty",1)', "needs a motion"),
            ('clip("bad",1,fps=2.25)', "fps"),
            ('clip("bad",1)\nmark("late",2)', "within"),
            ('clip("bad",1)\nb=joint("panel")', "before"),
        ]
        for code, message in cases:
            with self.subTest(code=code), self.assertRaisesRegex(ValueError, "line .*" + message):
                self.parse(code)

    def test_rejected_channels_and_nonclosing_loops(self):
        cases = [
            ('jump(z,1)', "unknown motion"),
            ('spin((0,0,0))', "zero-length"),
            ('spin(x,turns=[(0,0),(1,1)],end=1)', "time span"),
            ('hinge(z,30,start=.5,end=.5)', "start"),
            ('screw(z,2,pitch=0)', "pitch"),
            ('piston(z,1,cycles=.5)', "cycles"),
            ('piston(z,1,cycles=2,dwell=.5)', "dwell"),
            ('slide(z,1,ease=spring(cycles=0))', "cycles"),
            ('slide(z,1,ease=spring(damping=0))', "damping"),
            ('rot(y,[(0,0),(1,1)],ease="bad")', "ease"),
            ('rot(y,[(0,0),(1,1)],gain=2,limits=(0,1))', "outside limits"),
            ('move(y,[(.1,0),(.1,1)])', "increase"),
            ('move(y,[(0,0),(2,1)])', "increase"),
        ]
        for pipe, message in cases:
            with self.subTest(pipe=pipe), self.assertRaisesRegex(ValueError, "line 3.*" + message):
                self.motion(pipe)
        for pipe in ('spin(x,turns=1.5)', 'slide(y,1)'):
            with self.subTest(pipe=pipe), self.assertRaisesRegex(ValueError, "does not close"):
                self.motion(pipe, '"loop",1,loop=True')

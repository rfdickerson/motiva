"""Read back reduced glTF channels and verify the error against the original bake."""
from bisect import bisect_left
import math
import unittest

from motiva.glb import Scene, metrics, unpack
from motiva.language import Program
from tests.test_glb import assembly, values


def unit(q):
    return tuple(a / math.hypot(*q) for a in q)


def dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def playback(clock, keys, t, *, nlerp=False):
    i = bisect_left(clock, t)
    if clock[i] == t:
        return keys[i]
    a, b = keys[i-1], keys[i]
    f = (t-clock[i-1]) / (clock[i]-clock[i-1])
    if len(a) == 3 or nlerp:
        return tuple(x + (y-x)*f for x, y in zip(a, b))
    a, b = unit(a), unit(b)
    if dot(a, b) < 0:
        b = tuple(-x for x in b)
    arc = math.acos(min(1., dot(a, b)))
    return unit(tuple(math.sin((1-f)*arc)*x + math.sin(f*arc)*y for x, y in zip(a, b))) if arc else a


class ReductionTests(unittest.TestCase):
    def compare(self, code):
        program = Program(Scene(assembly()), code)
        dense = program.export()
        reduced = program.scene.export(list(program.joints.values()), program.clips, optimize=True)
        self.assertLessEqual(len(reduced), len(dense))
        original, payload = unpack(assembly())
        doc, raw = unpack(dense)
        after, data = unpack(reduced)
        self.assertTrue(data.startswith(payload))
        self.assertEqual(after["meshes"], original["meshes"])
        self.assertEqual(len(doc["animations"]), len(after["animations"]))
        for a, b in zip(doc["animations"], after["animations"]):
            self.assertEqual(a["extras"], b["extras"])
            self.assertEqual(a["channels"], b["channels"])
            for src, dst in zip(a["samplers"], b["samplers"], strict=True):
                clock = [v for v, in values(doc, raw, src["input"])]
                out = [v for v, in values(after, data, dst["input"])]
                self.assertEqual((clock[0], clock[-1]), (out[0], out[-1]))
                samples = values(after, data, dst["output"])
                expected = values(doc, raw, src["output"])
                for t, key in zip(clock, expected, strict=True):
                    if len(key) == 4:
                        for nlerp in (False, True):
                            actual = playback(out, samples, t, nlerp=nlerp)
                            angle = math.acos(min(1., abs(dot(unit(actual), unit(key)))))
                            self.assertLessEqual(math.degrees(angle)*2, .05)
                    else:
                        self.assertLessEqual(math.dist(playback(out, samples, t), key), .0001)
        return dense, reduced

    def test_motion_and_metrics(self):
        before, after = self.compare('''
a=joint("left")
b=joint("right")
clip("reach", 3, loop=True)
a | piston((1,2,3), 30, start=.06, end=2.85, dwell=.27, ease=spring())
b | spin(z, turns=-5, ease="smoother")
mark("event", at=1.5)
clip("screw", 2)
a | screw(z, 3, pitch=4)
b | slide(z, 10, ease="linear")
''')
        report = metrics(after)
        self.assertEqual(report["file_bytes"], len(after))
        self.assertLess(report["animation_bytes"], metrics(before)["animation_bytes"])
        self.assertLess(report["keys"], metrics(before)["keys"])
        self.assertEqual((report["triangles"], report["meshes"], report["joints"]), (3, 3, 2))
        self.assertEqual(report["channels"], 5)
        self.assertEqual(report["clips"][0]["duration"], 3)
        self.assertTrue(report["clips"][0]["loop"])
        doc, data = unpack(after)
        for sampler in doc["animations"][0]["samplers"]:
            self.assertIn((1.5,), values(doc, data, sampler["input"]))

    def test_constant_spin_in_component_interpolators(self):
        # Two keys suffice for a 90° turn with SLERP, but Blender would play
        # the same keys at a nonuniform rate, missing by almost a degree.
        before, after = self.compare('''
a=joint("left")
clip("spin", 1, fps=30)
a | spin(z, turns=.25)
''')
        self.assertGreater(metrics(after)["keys"], 2)
        self.assertLess(metrics(after)["keys"], metrics(before)["keys"])

    def test_clocks_shared_only_once(self):
        _, after = self.compare('''
a=joint("left")
b=joint("panel")
clip("move", 3)
a | slide(x, 50, ease="linear")
b | slide(z, 25, ease="linear")
''')
        self.assertEqual(metrics(after)["animation_bytes"], 2 * (4 + 2*12))
        self.assertEqual(metrics(after)["keys"], 4)

    def test_small_bake_keeps_dense(self):
        dense, after = self.compare('''
a=joint("left")
clip("move", 1, fps=1)
a | slide(x, 50)
''')
        self.assertEqual(dense, after)

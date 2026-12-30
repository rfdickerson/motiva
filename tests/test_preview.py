"""A tiny animated GLB checks playback without Sculta, Patina, display, or example assets."""

from importlib.util import find_spec
from io import BytesIO
import math
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest

from motiva.glb import Clip, Joint, Scene, _pack
from motiva.language import Program

HAS_PREVIEW = find_spec("PIL") is not None and find_spec("numpy") is not None
if HAS_PREVIEW:
    import numpy as np
    from PIL import Image

    from motiva.preview import _Scene, frames, render


def animated_triangle():
    # Matrix uses glTF column order. The primitive has neither normals nor indices.
    vertices = bytearray(struct.pack("<9f", 0, 0, 0, 0, 1, 0, 1, 0, 0))
    data = _pack({
        "asset": {"version": "2.0"},
        "scenes": [{"nodes": [0]}],
        "nodes": [{"children": [1], "scale": [.5, .5, .5]},
                  {"name": "arrow", "mesh": 0,
                   "matrix": [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 2, 0, 0, 1]}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "material": 0}]}],
        "materials": [{"emissiveFactor": [1, 0, 0],
                       "pbrMetallicRoughness": {"baseColorFactor": [0, 0, 0, 1]}}],
        "accessors": [{"bufferView": 0, "type": "VEC3", "componentType": 5126,
                       "count": 3, "min": [0, 0, 0], "max": [1, 1, 0]}],
        "bufferViews": [{"buffer": 0, "byteLength": len(vertices)}],
        "buffers": [{}],
    }, vertices)
    rest = ((0, 0, 0), (0, 0, 0, 1))
    slide = ((1, 0, 0), rest[1])
    spin = (rest[0], (0, -1, 0, 0))
    return Scene(data).export([Joint("root", {1}, (0, 0, 0))], [
        Clip("slide", [0, 1], {"root": [rest, slide]}),
        Clip("spin", [0, 1], {"root": [rest, spin]}),
    ])


@unittest.skipUnless(HAS_PREVIEW, "requires the preview extras")
class PreviewTests(unittest.TestCase):
    def test_world_transform_and_slerp(self):
        scene = _Scene(animated_triangle(), "spin")
        # One quarter of a 180 degree sweep about glTF Z, applied after parent scale.
        positions, _ = scene.pose(.25)
        np.testing.assert_allclose(positions[0], [math.sqrt(.5), math.sqrt(.5), 0], atol=1e-6)
        np.testing.assert_allclose(positions[2], 1.5 * positions[0], atol=1e-6)

    def test_shared_framing_and_contact_sheet(self):
        strip = render(animated_triangle(), "slide", [0, .5, 1], 96, "front")
        image = Image.open(BytesIO(strip))
        self.assertEqual(image.format, "PNG")
        self.assertEqual(image.size, (288, 96))
        centers = []
        for tile in np.hsplit(np.asarray(image), 3):
            red = tile[:, :, 0] > tile[:, :, 1].astype(float) + 80
            self.assertGreater(red.sum(), 200)
            centers.append(np.where(red)[1].mean())
        # Looking down Sculta -Y, +X moves left. Reframing per pose would hide the motion.
        self.assertGreater(centers[0] - centers[1], 20)
        self.assertGreater(centers[1] - centers[2], 20)
        self.assertEqual(list(frames(animated_triangle(), None, [0], 64))[0].size, (64, 64))

    def test_bad_arguments(self):
        for clip, times in [("missing", [0]), ("spin", []), ("slide", [0] * 9), ("slide", [math.inf])]:
            with self.subTest(clip=clip, times=times), self.assertRaises(ValueError):
                render(animated_triangle(), clip, times, 96)

    @unittest.skipUnless(shutil.which("sculta"), "requires Sculta on PATH")
    def test_bench_contacts_and_loop(self):
        examples = Path(__file__).resolve().parents[1] / "examples"
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "bench.glb"
            subprocess.run(["sculta", "eval", "--no-fs", "--scene", "--out", source,
                            examples / "bench.sculta"], check=True, capture_output=True, timeout=30)
            model = Scene(source.read_bytes())
        code = (examples / "bench.motiva").read_text(encoding="utf-8")
        scene = _Scene(Program(model, code).export(), "stamp")
        die = scene.owner == next(i for i, n in model.nodes.items() if n.name == "die")
        blank = scene.owner == next(i for i, n in model.nodes.items() if n.name == "blank")
        start, _ = scene.pose(0)
        np.testing.assert_allclose(start, scene.pose(4)[0], atol=1e-6)
        for t in [1, 2.6]:
            pos, _ = scene.pose(t)
            # glTF Y is Sculta Z. Contact should occur exactly where the blank tops out.
            self.assertAlmostEqual(pos[die, 1].min(), pos[blank, 1].max(), places=6)
            self.assertAlmostEqual(start[die, 1].min() - pos[die, 1].min(), .044, places=6)

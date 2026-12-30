"""Standalone import and round-trip checks, run with no modeling tools installed."""
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from motiva.glb import Scene, _pack, unpack
from motiva.language import Program, matching
from motiva.preflight import preflight
from motiva.rigging import auto_rig
from tests.test_glb import assembly, position
from tests.test_mcp import MOTIVA, ROOT, invoke, record
from tests.test_rigging import tree


FIXTURES = Path(__file__).parent / "fixtures"


def image_bytes(doc, data):
    view = doc["bufferViews"][doc["images"][0]["bufferView"]]
    start = view.get("byteOffset", 0)
    return data[start:start + view["byteLength"]]


class PreflightTests(unittest.TestCase):
    def test_independent_exporters_rest_instances_and_texture(self):
        for stem in ("blender", "assimp"):
            with self.subTest(stem=stem):
                data = (FIXTURES / (stem + ".glb")).read_bytes()
                original, payload = unpack(data)
                self.assertIn(stem, original["asset"]["generator"].lower())
                self.assertNotIn("extras", original["asset"])
                self.assertTrue(image_bytes(original, payload).startswith(b"\x89PNG"))
                scene = Scene(data)
                self.assertEqual(preflight(data), preflight(scene))
                report = preflight(data)
                self.assertTrue(report["ok"])
                self.assertEqual((report["unit"], report["nodes"], report["parts"]), ("m", 3, 2))
                self.assertEqual(report["diagnostics"], [])
                expected = {"Rotor": (1, 2, 3), "Rotor/East": (1, 3, 3), "Rotor/West": (1, 1, 3)}
                for item in report["bindings"]:
                    self.assertLess(math.dist(item["pivot"], expected[item["path"]]), 1e-6)
                program = Program(scene, 'vane = joint("Rotor/East")\nclip("test", 1)\nvane | spin(z)\n')
                exported, binary = unpack(program.export(optimize=True))
                self.assertEqual(image_bytes(original, payload), image_bytes(exported, binary))
                self.assertTrue(binary.startswith(payload))
                self.assertEqual(exported["meshes"], original["meshes"])
                instances = [i for i, n in scene.nodes.items() if n.mesh]
                self.assertEqual([exported["nodes"][i]["mesh"] for i in instances], [0, 0])
                self.assertEqual(len([n for n in exported["nodes"] if "mesh" in n]), 2)
                for i in instances:
                    for vertex in [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)]:
                        self.assertLess(math.dist(position(original, i, vertex),
                                                  position(exported, i, vertex)), 1e-6)

    def test_usable_paths_for_duplicate_names_including_glob_characters(self):
        scene = tree([{"name": "a", "children": [1]}, {"name": "vane[5]*?", "mesh": 0},
                      {"name": "b", "children": [3]}, {"name": "vane[5]*?", "mesh": 0}], [0, 2])
        report = preflight(scene)
        self.assertTrue(report["ok"])
        duplicate, = [d for d in report["diagnostics"] if d["code"] == "duplicate_name"]
        for index, choice in zip([1, 3], duplicate["selectors"], strict=True):
            self.assertEqual(matching(scene, choice), {index})
        self.assertEqual(Program(scene, auto_rig(scene)).owners, {1: "a", 3: "b"})

    def test_rename_instructions_when_paths_collide(self):
        scene = tree([{"name": "assembly", "children": [1, 2]},
                      {"name": "bolt", "mesh": 0}, {"name": "bolt", "mesh": 0}], [0])
        report = preflight(scene)
        self.assertFalse(report["ok"])
        self.assertEqual([i["selector"] for i in report["bindings"]], ["assembly", None, None])
        failures = [d for d in report["diagnostics"] if d["code"] == "ambiguous_path"]
        self.assertEqual([d["node"] for d in failures], [1, 2])
        self.assertTrue(all("rename" in d["message"].lower() for d in failures))

    def test_units_names_and_pivots(self):
        scene = tree([{"mesh": 0, "translation": [2, 3, -4]}], [0], unit="unrecognized")
        report = preflight(scene)
        self.assertEqual(report["unit"], "m")
        self.assertEqual(report["bindings"][0]["pivot"], [2, 4, 3])
        self.assertEqual({d["code"] for d in report["diagnostics"]}, {"unknown_unit", "unnamed_node"})
        doc, payload = unpack(assembly())
        doc["accessors"][0]["min"][0] = .25
        report = preflight(_pack(doc, bytearray(payload)))
        self.assertEqual(report["bindings"][1]["pivot"], [2000, 6000, 3000])
        self.assertTrue(report["bindings"][1]["pivot_outside"])
        self.assertIn("pivot_outside", [d["code"] for d in report["diagnostics"]])

    def test_unsupported_or_invalid_glb_has_stable_diagnostic(self):
        for code, fields in [
            ("skinned_model", {"skins": [{}]}), ("animated_model", {"animations": [{}]}),
            ("scene_count", {"scenes": [{}, {}]}), ("external_image", {"images": [{"uri": "a.png"}]}),
            ("invalid_image", {"images": [{"bufferView": 99}]}),
            ("embedded_buffer_required", {"buffers": [{"uri": "a.bin"}]}),
            ("invalid_transform", {"nodes": [{"rotation": [0, 0, 0, 0]}]}),
            ("invalid_hierarchy", {"nodes": [{"children": [0]}]}),
            ("invalid_name", {"nodes": [{"name": None}]}),
            ("no_mesh", {"scenes": [{"nodes": []}]}),
        ]:
            with self.subTest(code=code):
                doc, payload = unpack(assembly())
                report = preflight(_pack({**doc, **fields}, bytearray(payload)))
                self.assertFalse(report["ok"])
                self.assertEqual(report["diagnostics"][0]["code"], code)
                self.assertEqual(report["diagnostics"][0]["severity"], "error")
                json.dumps(report, allow_nan=False)

    def test_cli_and_mcp_return_identical_diagnostics_without_companions(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"PATH": ""}):
            root = Path(tmp)
            (root / "working.glb").write_bytes((FIXTURES / "assimp.glb").read_bytes())
            (root / "broken.glb").write_bytes(b"broken")
            for name, status in [("working.glb", 0), ("broken.glb", 1)]:
                cli = subprocess.run([sys.executable, "-m", "motiva", "preflight", name],
                                     cwd=root, text=True, capture_output=True,
                                     env={**os.environ, "PYTHONPATH": str(ROOT)})
                self.assertEqual(cli.returncode, status, cli.stderr)
                response, = invoke(MOTIVA, root, ("preflight", {"source": name}))
                self.assertEqual(json.loads(cli.stdout), record(response))

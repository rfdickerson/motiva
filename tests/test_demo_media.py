"""Validate the offline gallery against the actual game assets, when built."""
from pathlib import Path
import json
import re
import shutil
import subprocess
import unittest

from motiva.glb import metrics

ROOT = Path(__file__).resolve().parents[1]
DEMOS = ROOT / "docs/demos"
INDEX = DEMOS / "shots.js"


@unittest.skipUnless(INDEX.exists(), "run scripts/build_demo.py to test the offline gallery")
class GalleryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        payload = INDEX.read_text(encoding="utf-8").strip()
        cls.shots = json.loads(payload.removeprefix("const shots=").removesuffix(";"))
        cls.workflow = cls.shots.pop("workflow")

    def test_offline_links_and_event_downloads(self):
        site = DEMOS.parent
        for page in [*site.glob("*.html"), *site.rglob("*.md")]:
            pattern = r'\]\(([^)]*)\)' if page.suffix == ".md" else r'(?:href|src|poster)="([^"]+)"'
            for url in re.findall(pattern, page.read_text(encoding="utf-8")):
                path = url.partition("#")[0]
                if path and "://" not in path:
                    with self.subTest(page=page.name, url=url):
                        target = (page.parent / path).resolve()
                        self.assertTrue(target.is_relative_to(site) and target.is_file())
        for name, shot in self.shots.items():
            events = json.loads((DEMOS / f"{name}.events.json").read_text(encoding="utf-8"))
            self.assertEqual(events["schema"], "motiva.events/1")
            self.assertEqual(events["time_unit"], "s")
            for event, clip in zip(events["clips"], shot["game"]["clips"], strict=True):
                # The glTF sampler stores the end time as a float32.
                self.assertAlmostEqual(event["duration"], clip["duration"], places=6)
                for field in ("name", "loop", "markers"):
                    self.assertEqual(event[field], clip[field])

    def test_game_downloads(self):
        self.assertEqual(self.workflow, json.loads((ROOT / "examples/workflow.json").read_text()))
        self.assertEqual(set(self.shots), {"rook", "keeper", "crawler", "reach", "bench",
                                          "drop", "soft", "hard", "antenna", "slope", "constrained", "sequence"})
        for name, shot in self.shots.items():
            with self.subTest(asset=name):
                for ext in ("webp", "motiva", "glb", "mp4", "webm", "events.json"):
                    self.assertGreater((DEMOS / f"{name}.{ext}").stat().st_size, 0)
                self.assertEqual(shot["game"], metrics((DEMOS / f"{name}.glb").read_bytes()))
                self.assertLessEqual(shot["game"]["animation_bytes"], shot["dense"]["animation_bytes"])
                if shot["clip"] == "drop":
                    for marker in shot["markers"]:
                        t, height = min(shot["path"], key=lambda p: abs(p[0] - marker["time"]))
                        self.assertAlmostEqual(t, marker["time"], places=5)
                        self.assertAlmostEqual(height, 0, places=5)

    @unittest.skipUnless(shutil.which("ffprobe"), "needs ffprobe")
    def test_both_encodings_decode_all_frames(self):
        for name, shot in self.shots.items():
            for ext, codec in (("mp4", "h264"), ("webm", "vp9")):
                with self.subTest(asset=name, format=ext):
                    result = subprocess.run([
                        "ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0",
                        "-show_entries", "stream=codec_name,nb_read_frames,width,height",
                        "-of", "json", str(DEMOS / f"{name}.{ext}")
                    ], text=True, capture_output=True, check=True, timeout=30)
                    self.assertFalse(result.stderr)
                    stream, = json.loads(result.stdout)["streams"]
                    self.assertEqual(stream["codec_name"], codec)
                    self.assertEqual((stream["width"], stream["height"]), (960, 720))
                    self.assertEqual(int(stream["nb_read_frames"]), round(shot["duration"] * shot["fps"]))

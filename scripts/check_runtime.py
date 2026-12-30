"""Relocate the package and replay the public workflow on a clean project."""
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from motiva import __version__
from motiva.glb import metrics
from tests.test_mcp import invoke, record


def check(root, standalone):
    archive = root / "motiva.pyz"
    shutil.copyfile(ROOT / "dist/motiva.pyz", archive)
    assert archive.read_bytes() == (ROOT / "docs/demos/motiva.pyz").read_bytes(), "stale demo runtime"
    cmd = [sys.executable, "-I", *(["-S"] if standalone else []), str(archive)]

    def cli(*args):
        return subprocess.check_output([*cmd, *args], cwd=root, encoding="utf-8").strip()

    assert cli("--version") == "motiva " + __version__
    runtime = [*cmd, "mcp", "--root", str(root)]
    if standalone:
        os.environ["PATH"] = ""
        shutil.copyfile(ROOT / "tests/fixtures/assimp.glb", root / "model.glb")
        code = 'blade = joint("Rotor/East")\nclip("turn",2)\nblade | spin(y,turns=3)'
        rig, movie = invoke(runtime, root, ("preflight", {"source": "model.glb"}),
                           ("eval", {"source": "model.glb", "code": code, "paths": ["game.glb"]}))
        assert record(rig)["ok"] and record(movie)["paths"] == ["game.glb"]
        cli("eval", "model.glb", "--code", code, "--out", "cli.glb")
        names = ["turn"]
    else:
        for name in ("rook.sculta", "revised.sculta"):
            shutil.copyfile(ROOT / "docs/demos" / name, root / name)
        calls = json.loads((ROOT / "examples/workflow.json").read_text(encoding="utf-8"))
        steps = invoke(runtime, root, *((step["method"], step["args"]) for step in calls))
        results = [record(result) for result in steps]
        assert len(results) == 8 and steps[6]["content"][1]["mimeType"] == "image/png"
        cli("eval", "revised.sculta", "--motion", "out/rook.motiva", "--optimize",
            "--out", "cli.glb", "--out", "cli.events.json")
        manifest = json.loads((root / "cli.events.json").read_text())
        assert [m["markers"] for m in manifest["clips"]] == [c["markers"] for c in results[-1]["game"]["clips"]]
        names = ["raise", "scan"]
    exported = (root / ("game.glb" if standalone else "out/rook.glb")).read_bytes()
    assert exported == (root / "cli.glb").read_bytes(), "CLI playback differs from MCP"
    measured = metrics(exported)
    assert [c["name"] for c in measured["clips"]] == names
    return measured


if __name__ == "__main__":
    standalone = sys.argv[1:] == ["--standalone"]
    with TemporaryDirectory(prefix="Motiva v1 ") as folder:
        info = check(Path(folder), standalone)
    result = dict(version=__version__, python=platform.python_version(), platform=platform.platform(),
                  standalone=standalone, game=info)
    print(json.dumps(result))
    target = ROOT / "build/check" / ("standalone.json" if standalone else "workflow.json")
    target.parent.mkdir(exist_ok=True, parents=True)
    target.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")

"""Regenerate downloadable assets, projected paths and local movies for docs/."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from multiprocessing import get_context
import os
from pathlib import Path
import shutil
import sys

os.environ["OPENBLAS_NUM_THREADS"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from studio import Stage
from video_formats import publish
from motiva.glb import Scene, metrics
from motiva.language import Program
from motiva.preview import _Scene
from motiva.session import read_model

DEST = ROOT / "docs" / "demos"
# Source, clip, camera and paused poster time.
SHOTS = {
    "rook": ("rook", "signal", "iso", .92),
    "keeper": ("keeper", "greet", "iso", 2.60),
    "crawler": ("crawler", "survey", "rear-iso", .65),
    "reach": ("rook", "reach", (-1,.20,-.49), 1.70),
    "bench": ("bench", "stamp", "iso", .7),
    "drop": ("drop", "drop", "iso", .45),
    "soft": ("drop", "drop", "iso", .45),
    "hard": ("drop", "drop", "iso", .45),
    "slope": ("slope", "slope", "iso", .61),
    "antenna": ("rook", "antenna", "iso", .97),
    "constrained": ("rook", "constrained", (-1,.20,-.49), 1.7),
    "sequence": ("bench", "stamp", "iso", 1.0),
}


def build(key):
    model, clip, camera, poster = SHOTS[key]
    source = ROOT / "assets" / (model + ".glb")
    if not source.exists():
        source = ROOT / "examples" / (model + ".sculta")
        shutil.copyfile(source, DEST / source.name)
    author = "drop" if clip == "drop" else key
    code = (ROOT / "examples" / (author + ".motiva")).read_text()
    if clip == "drop":
        value = {"soft": ".12", "drop": ".49", "hard": ".66"}[key]
        code = code.replace("restitution=.49", "restitution=" + value)
    data = read_model(source)
    program = Program(Scene(data), code)
    take = program.take(clip)
    dense = program.export()
    game = program.export(optimize=True)
    (DEST / (key + ".motiva")).write_text(code)
    (DEST / (key + ".glb")).write_bytes(game)
    if key in ("reach", "drop"):
        (ROOT / "out").mkdir(exist_ok=True)
        (ROOT / "out" / (key + ".glb")).write_bytes(dense)
    info = dict(clip=clip, duration=take.duration, fps=take.fps, markers=take.markers,
                poster=poster, dense=metrics(dense), game=metrics(game))
    times = [i/take.fps for i in range(round(take.duration*take.fps))]
    stage = Stage(game, clip, times, camera)
    if key == "reach":
        names = ["probe","elbow","lamp"]
        ids = {n.get("extras",{}).get("motiva_joint"):i for i,n in enumerate(stage.scene.nodes)}
        trajectory = []
        for t in times+[take.duration]:
            transforms = stage.scene.transforms(t)
            def point(name):
                x,z,neg_y = transforms[ids[name],:3,3]
                return (float(x), -float(neg_y), float(z))
            trajectory.append([stage.project(point(n)) for n in names] +
                              [stage.project(take.chains[0].target_at(t)),round(point("lamp")[2],6)])
        info["path"] = trajectory
    print(f'{key}: {len(game)} bytes, {info["game"]["keys"]} keys',flush=True)
    with publish(DEST / (key + ".mp4")) as movie:
        stage.encode(movie, times, take.fps, poster)
    print(f"{key} ready",flush=True)
    (DEST / (key + ".json")).write_text(json.dumps(info,separators=(",",":")))


def index():
    data = {}
    for name in SHOTS:
        path = DEST / (name + ".json")
        if path.exists():
            data[name] = json.loads(path.read_text())
            data[name]["poster"] = SHOTS[name][3]
            clips = data[name]["game"]["clips"]
            entries = [{k: c[k] for k in ("name", "duration", "loop", "markers")} for c in clips]
            for entry in entries:
                entry["duration"] = round(entry["duration"], 6)
            events = dict(schema="motiva.events/1", time_unit="s", clips=entries)
            (DEST / f"{name}.events.json").write_text(json.dumps(events, indent=2) + "\n", encoding="utf-8")
            if data[name]["clip"] == "drop":
                # Use every exported position key, including contacts between video frames.
                scene = _Scene((DEST / f"{name}.glb").read_bytes(), "drop")
                node = next(i for i,n in enumerate(scene.nodes)
                            if n.get("extras",{}).get("motiva_joint") == "pod")
                times, positions = scene.tracks[node]["translation"]
                data[name]["path"] = [[float(t), round(float(p[1]) - .18, 6)]
                                      for t,p in zip(times, positions)]
    if "bench" in data:
        code = (DEST / "bench.motiva").read_text()
        program = Program(Scene(read_model(DEST / "bench.sculta")), code)
        take = program.take("stamp")
        values = {}
        for name, curves in take.curves.items():
            kind = "move" if name in ("spindle", "ram") else "rot"
            factor = 1000 if kind == "move" else 1
            values[curves[0].verb] = [
                round(sum(c.value(i / take.fps) for c in curves if c.kind == kind) * factor, 3)
                for i in range(round(take.fps * take.duration) + 1)]
        data["bench"].update(values=values, code=code)
    data["workflow"] = json.loads((ROOT / "examples/workflow.json").read_text())
    # Keep relative links usable when opening the guides from the offline demo.
    for item in ("AGENT_GUIDE.md", "REFERENCE.md", "ASSETS.md", "ROADMAP.md", "RIGS.md", "IK.md", "PHYSICS.md",
                 "COMPATIBILITY.md", "RELEASE.md"):
        guide = (ROOT / item).read_text(encoding="utf-8")
        guide = guide.replace("](tests/fixtures/", "](").replace("](docs/demos/", "](")
        guide = guide.replace("](README.md)", "](../index.html#recommended-stack)")
        guide = guide.replace("](examples/README.md)", "](EXAMPLES.md)").replace("](examples/", "](")
        (DEST / item).write_text(guide, encoding="utf-8")
    examples = (ROOT / "examples/README.md").read_text(encoding="utf-8")
    examples = examples.replace("](../", "](").replace("](README.md", "](../index.html")
    (DEST / "EXAMPLES.md").write_text(examples, encoding="utf-8")
    for item in ("workflow.json", "budgets.json"):
        shutil.copyfile(ROOT / "examples" / item, DEST / item)
    contract_dir = DEST / "contracts"
    contract_dir.mkdir(exist_ok=True)
    for path in (ROOT / "contracts").iterdir():
        if path.is_file():
            shutil.copyfile(path, contract_dir / path.name)
    for fixture in ("assimp.glb", "blender.glb"):
        shutil.copyfile(ROOT / "tests" / "fixtures" / fixture, DEST / fixture)
    for model in ("rook", "keeper", "crawler"):
        shutil.copyfile(ROOT / f"assets/{model}.sculta", DEST / f"{model}.sculta")
        for kind in ("rig", "clips"):
            file = f"{model}.{kind}.motiva"
            shutil.copyfile(ROOT / "examples" / file, DEST / file)
    source = (DEST / "rook.sculta").read_text()
    (DEST / "revised.sculta").write_text(source.replace("_low = 0", "_low = 1", 1))
    (DEST / "shots.js").write_text("const shots=" + json.dumps(data,separators=(",",":")) + ";\n")
    shutil.copyfile(ROOT / "dist/motiva.pyz", DEST / "motiva.pyz")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shots",nargs="*")
    parser.add_argument("--index-only",action="store_true")
    args = parser.parse_args()
    DEST.mkdir(parents=True,exist_ok=True)
    if not args.index_only:
        with ProcessPoolExecutor(4, mp_context=get_context("spawn")) as pool:
            list(pool.map(build,args.shots or SHOTS))
    index()

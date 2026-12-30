"""Check Motiva GLBs with Blender's glTF importer and animation playback.

From a Motiva checkout containing the robot, reach and drop exports, run
in a fresh background Blender 5 process with Sculta on PATH.

    blender -b --factory-startup --python-exit-code 1 -P scripts/check_blender.py

Append `-- reach drop` for a subset, or `-- --game` to test optimized GLBs
and their matching sidecars in docs/demos. After running scripts/check_game.py,
append `-- --suite build/check` to test the full dense and optimized release
corpus. The script resets Blender's scene for each file. It never saves a
.blend or modifies the GLBs.
"""

import argparse
import json
import math
from pathlib import Path
import sys

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from motiva.glb import Scene
from motiva.language import Program
from motiva.reduce import ANGLE_DEG, POSITION_M
from motiva.session import read_model, read_motion
from motiva.timeline import IDENTITY, METRES, ZERO
from scripts.check_game import MODELS

DEFAULT = ["keeper", "rook", "crawler", "reach", "drop"]
DEMO = [*DEFAULT, "bench", "soft", "hard"]


def select_clip(joints, name):
    """Enable the imported NLA strips and account for Blender's frame offset."""
    starts = set()
    for obj in joints.values():
        data = obj.animation_data
        if data is None:
            continue
        data.action = None
        for track in data.nla_tracks:
            track.mute = track.name != name
            if not track.mute:
                starts.add(track.strips[0].frame_start)
    if len(starts) != 1:
        raise ValueError(f"{name} needs matching strips with a common start, got {starts}")
    return starts.pop()


def orientation_error(actual, expected):
    # Blender stores w first. Opposite quaternion signs are equivalent.
    x, y, z, w = expected
    chord = min(math.dist(actual, (w, x, y, z)), math.dist(actual, (-w, -x, -y, -z)))
    return math.degrees(4 * math.asin(min(1., chord/2)))


def check(stem, game, suite=None):
    if suite:
        directory = suite / ("game" if game else "dense")
    else:
        directory = ROOT / "docs/demos" if game else ROOT / "out"
    print(f"Checking {directory.name}/{stem}", flush=True)
    model = MODELS.get(stem, stem)
    source = ROOT / "assets" / f"{model}.glb"
    if not source.exists():
        source = ROOT / "examples" / f"{model}.sculta"
    demo = (game and not suite) or stem in ("soft", "hard")
    motion = ROOT / ("docs/demos" if demo else "examples") / f"{stem}.motiva"
    program = Program(Scene(read_model(source)), read_motion(motion))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    if not game:
        # Blender can merge F-curve keys within .01 frame. Preserve the
        # dense pod's sub-frame apex beside the nominal 1 s key. Check
        # reduced clips at Blender's factory frame rate.
        scene.render.fps = 240
    path = directory / f"{stem}.glb"
    bpy.ops.import_scene.gltf(filepath=str(path))
    joints = {o["motiva_joint"]: o for o in scene.objects if "motiva_joint" in o}
    if joints.keys() != program.joints.keys() or set(bpy.data.actions.keys()) != program.takes.keys():
        raise ValueError(f"{stem} joint or action names differ after import")
    if sum(o.type == "MESH" for o in scene.objects) != sum(n.mesh for n in program.scene.nodes.values()):
        raise ValueError(f"{stem} mesh count changed after import")

    # Dense clips are checked in world coordinates. The game exporter bounds
    # local channel errors. Parent motion can amplify these at an end effector.
    max_translation = 1e-5 + (POSITION_M if game else 0.)
    max_rotation = .001 + (ANGLE_DEG if game else 0.)
    for clip in program.clips:
        take = program.take(clip.name)
        start = select_clip(joints, clip.name)
        max_dist = max_error = 0.0
        for i, t in enumerate(clip.times):
            frame = start + t * scene.render.fps / scene.render.fps_base
            scene.frame_set(int(frame), subframe=frame % 1)
            if not game:
                expected = take.sample(list(program.joints.values()), t, program.unit)["world"]
            for name, obj in joints.items():
                if game:
                    joint = program.joints[name]
                    parent = program.joints[joint.parent].pivot if joint.parent else ZERO
                    delta, rotation = clip.tracks[name][i] if name in clip.tracks else (ZERO, IDENTITY)
                    pivot = [p - a + d for p, a, d in zip(joint.pivot, parent, delta)]
                    transform = obj.matrix_local
                else:
                    pivot = [v * METRES[program.unit] for v in expected[name]["pivot"]]
                    rotation = expected[name]["rotation_xyzw"]
                    transform = obj.matrix_world
                dist = math.dist(transform.translation, pivot)
                err = orientation_error(transform.to_quaternion(), rotation)
                if dist > max_translation or err > max_rotation:
                    raise ValueError(f"{stem}/{clip.name}/{name} at {t}s, error {dist:g} m, rotation {err:g}°")
                max_dist = max(max_dist, dist)
                max_error = max(max_error, err)
        space = "local" if game else "world"
        print(f"{stem}/{clip.name} passed {len(clip.times)} samples over {len(joints)} joints "
              f"(max {space} error {max_dist:.3g} m, rotation {max_error:.3g}°)", flush=True)


if __name__ == "__main__":
    if not bpy.app.background:
        raise RuntimeError("Run this script in background mode in a fresh process")
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--game", action="store_true", help="Test the optimized assets under docs/demos.")
    mode.add_argument("--suite", type=Path, metavar="DIR",
                      help="Check both DIR/dense and DIR/game from scripts/check_game.py.")
    parser.add_argument("examples", nargs="*", help="Limit playback checks to these example names.")
    args = parser.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    if args.suite:
        choices = json.loads((ROOT / "examples/budgets.json").read_text(encoding="utf-8"))
        modes = (False, True)
    else:
        choices = DEMO if args.game else [*DEFAULT, "bench"]
        modes = (args.game,)
    names = args.examples or (choices if args.suite or args.game else DEFAULT)
    for example in names:
        if example not in choices:
            parser.error(f"unknown or unavailable example {example!r}")
    for game in modes:
        for example in names:
            check(example, game, args.suite)

"""Build out/index.html next to the five MP4 loops. No server or network is needed."""
from collections import defaultdict
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from motiva.glb import Scene
from motiva.language import Program
from motiva.session import read_model, read_motion

OUT = ROOT / "out"
SHOTS = [
    ("keeper", "Harbor Keeper", "greet", "arms"),
    ("rook", "Rook-12", "signal", "bearing"),
    ("rook", "Rook-12", "service", "hatch"),
    ("crawler", "Seabed Crawler", "survey", "sweep"),
    ("bench", "Pip", "stamp", "ram"),
]


def statement(lines, number):
    """Select the original pipe, including its indented continuation lines."""
    block = [lines[number-1]]
    for line in lines[number:]:
        if not line.startswith((" ", "\t")):
            break
        block.append(line)
    return "\n".join(block)


def review(stem, model, clip, default):
    path = ROOT / "examples" / f"{stem}.motiva"
    source = ROOT / "assets" / f"{stem}.glb"
    if not source.exists():
        source = path.with_suffix(".sculta")
    program = Program(Scene(read_model(source)), read_motion(path))
    take = program.take(clip)
    lines = program.code.splitlines()
    tracks = []
    clock = next(c.times for c in program.clips if c.name == clip)
    for joint, curves in take.curves.items():
        # Multiple pipes on a common axis add, e.g. hatch open and hatch close.
        groups = defaultdict(list)
        for curve in curves:
            groups[curve.kind, curve.axis].append(curve)
        for (kind, axis), group in groups.items():
            rotation = kind == "rot"
            scale = 1 if rotation else 1000  # metres to millimetres
            def sample(t):
                return round(scale * sum(c.value(t) for c in group), 5)
            knots = sorted({t for c in group for t, _, _ in c.keys})
            # Use the GLB's time grid so keys between nominal video frames and
            # spring peaks stay visible when scrubbing or jumping to a mark.
            values = [sample(t) for t in clock]
            modes = dict.fromkeys(m if isinstance(m, str) else "spring"
                                  for c in group for _, _, m in c.keys[:-1])
            rows = sorted({c.line for c in group})
            direction = "XYZ"[axis.index(1)] if 1 in axis else "(%+.2f, %+.2f, %+.2f)" % axis
            verb = group[0].verb
            label = "rotation" if rotation else "travel"
            if verb == "screw":
                label = "screw " + label
            elif verb not in ("rot", "move"):
                label = verb
            tracks.append(dict(joint=joint, label=label, axis=direction, unit="°" if rotation else " mm",
                               values=values, keys=[[t, sample(t)] for t in knots],
                               ease="  /  ".join(modes), rows=rows,
                               code="\n".join(statement(lines, i) for i in rows)))
    return dict(model=model, clip=clip, stem=stem, fps=take.fps, duration=take.duration,
                times=clock, tracks=tracks, default=default, marks=take.markers)


if __name__ == "__main__":
    data = [review(*spec) for spec in SHOTS]
    payload = json.dumps(data, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")
    page = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    OUT.mkdir(exist_ok=True)
    (OUT / "index.html").write_text(page.replace("/*CLIPS*/", payload), encoding="utf-8")
    print(OUT / "index.html")

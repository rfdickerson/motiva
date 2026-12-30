"""Stage Patina's named robot models and build their Motiva animations locally.

    python3 scripts/build_robots.py
    python3 scripts/build_robots.py --patina /path/to/patina --robot rook

Use --replace to update changed files in this checkout's assets/ and out/.
The Patina checkout is read-only. A missing painted GLB falls back to Sculta.
"""

import argparse
from collections import Counter
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from motiva.glb import Scene
from motiva.language import Program
from motiva.session import read_model, read_motion

# Prefer the demo finishes. The merged Crawler-Game.glb has no joint targets.
ROBOTS = {
    "keeper": ("examples/harbor-keeper/keeper.sculta",
               "docs/demos/hk-08.glb", "docs/demos/harbor-keeper.glb"),
    "rook": ("examples/rook-12/rook-12.sculta",
             "out/rook-12-lod/baked/model.glb", "out/rook-12/rook-12.glb"),
    "crawler": ("examples/seabed-crawler/crawler.sculta",
                "docs/demos/field-notes/crawler.glb", "examples/seabed-crawler/Crawler.glb"),
}


def bindings(program):
    """Compare by Sculta path, including fixed parts, independent of node order."""
    return Counter((node.path, program.owners.get(i)) for i, node in program.scene.nodes.items()
                   if node.mesh)


def build(patina, name):
    source, *finishes = ROBOTS[name]
    model = patina / source
    painted = next((patina / p for p in finishes if (patina / p).is_file()), None)
    motion = read_motion(ROOT / "examples" / f"{name}.motiva")
    files = {}
    raw = None
    if model.is_file():
        files[ROOT / "assets" / f"{name}.sculta"] = model.read_bytes()
        if shutil.which("sculta"):
            raw = read_model(model)
            files[ROOT / "out" / f"{name}-static.glb"] = raw

    if painted:
        data = read_model(painted)
        origin = painted.relative_to(patina)
    elif raw:
        data = raw
        origin = f"{source} (unpainted)"
    else:
        raise ValueError(f"{name} needs a named Patina GLB ({finishes[0]}) "
                         f"or {model} with sculta on PATH")

    program = Program(Scene(data), motion)
    if painted and raw:
        expected = bindings(Program(Scene(raw), motion))
        actual = bindings(program)
        if expected != actual:
            path, owner = next(iter((expected - actual) or (actual - expected)))
            raise ValueError(f"{name} Sculta and Patina part bindings disagree at {path} "
                             f"(joint {owner or 'fixed'})")
        print(f"{name} verified {expected.total()} matching part paths and joint assignments")
    elif painted:
        print(f"{name} skipped source comparison (requires {source} and sculta on PATH)")

    files[ROOT / "assets" / f"{name}.glb"] = data
    files[ROOT / "out" / f"{name}.glb"] = program.export()
    print(f"{origin} -> out/{name}.glb ({', '.join(program.takes)})")
    return files


def publish(files, replace):
    # Check all conflicts before writing any files. Never follow an output symlink.
    changed = {}
    for dest, data in files.items():
        if dest.parent.is_symlink() or dest.is_symlink():
            raise ValueError(f"refusing to write through a symlink at {dest}")
        if dest.exists():
            if dest.read_bytes() == data:
                continue
            if not replace:
                raise ValueError(f"{dest} differs, pass --replace to update local copies")
        changed[dest] = data

    for dest, data in changed.items():
        dest.parent.mkdir(exist_ok=True)
        if replace:
            # Rename a new inode so even a hard-linked copy cannot alter the source.
            with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
                staged = Path(tmp) / dest.name
                staged.write_bytes(data)
                staged.replace(dest)
        else:
            with dest.open("xb") as f:
                f.write(data)
    print(f"Wrote {len(changed)} files and reused {len(files) - len(changed)} identical files")


def main():
    parser = argparse.ArgumentParser(description="Build robot animations from a local Patina checkout.")
    parser.add_argument("--patina", type=Path, default=ROOT.parent / "patina",
                        help="Patina checkout (default: sibling patina directory)")
    parser.add_argument("--robot", choices=ROBOTS, help="Build one robot (default: all three)")
    parser.add_argument("--replace", action="store_true", help="Update changed local assets and GLBs")
    args = parser.parse_args()
    try:
        patina = args.patina.resolve(strict=True)
        files = {}
        for name in [args.robot] if args.robot else ROBOTS:
            files.update(build(patina, name))
        publish(files, args.replace)
    except (OSError, ValueError) as error:
        parser.exit(1, f"build_robots: {error}\n")


if __name__ == "__main__":
    main()

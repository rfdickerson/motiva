"""Strict Sculta → Patina → Motiva release check. Run with python -X utf8.

Requires both companion CLIs on PATH and all six staged models in assets/.
The only persistent output is a success report in build/check/stack.json.
"""
from collections import Counter
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from motiva import __version__
from motiva.glb import metrics, unpack
from motiva.ik import measure, playback
from motiva.session import Session, read_model
from motiva.timeline import IDENTITY, METRES, rotate

PARTS = {"rook": "probe_joint", "keeper": "objective_rim", "crawler": "focus_ring"}
REPORT = ROOT / "build" / "check" / "stack.json"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def cli(name, *args, cwd):
    executable = shutil.which(name)
    require(executable, f"missing {name} on PATH")
    run = subprocess.run([executable, *args], cwd=cwd, capture_output=True,
                         encoding="utf-8", errors="replace", timeout=300)
    if run.returncode:
        raise ValueError(f"{name} failed in {cwd.name}: {(run.stderr or run.stdout).strip()[:1200]}")
    return run.stdout.strip()


def images(doc, data):
    for image in doc.get("images", []):
        view = doc["bufferViews"][image["bufferView"]]
        start = view.get("byteOffset", 0)
        blob = data[start:start+view["byteLength"]]
        require(blob and len(blob) == view["byteLength"], "missing embedded image bytes")
        yield blob


def check_texture(source, result, label, painted):
    before, raw = unpack(source)
    after, baked = result
    if painted:
        require(before.get("images") and before.get("textures"), f"{label} is unpainted")
    for field in ("materials", "images", "textures", "samplers"):
        require(before.get(field) == after.get(field), f"{label} changed {field} on export")
    require(list(images(before, raw)) == list(images(after, baked)), f"{label} changed image bytes")
    return len(before.get("images", []))


def bindings(program):
    return Counter((n.path, program.owners.get(i)) for i, n in program.scene.nodes.items() if n.mesh)


def compare(reference, actual, result, label):
    """Check the rig in metres and play exported channels at every authored event."""
    paths, observed = bindings(reference), bindings(actual)
    if paths != observed:
        bad = next(iter((paths-observed) or (observed-paths)))
        raise ValueError(f"{label} binding changed at {bad}")
    require(actual.joints.keys() == reference.joints.keys(), f"{label} joint names changed")
    for name, joint in reference.joints.items():
        other = actual.joints[name]
        require(joint.parent == other.parent and math.dist(joint.pivot, other.pivot) <= 1e-6,
                f"{label} parent or pivot changed on {name}")

    doc, data = result
    animations = {a["name"]: a for a in doc["animations"]}
    require(animations.keys() == reference.takes.keys(), f"{label} clip names changed")
    peak_m = peak_axis = 0.
    for name, take in reference.takes.items():
        animation = animations[name]
        markers = animation["extras"]["markers"]
        require(markers and markers == sorted(take.markers, key=lambda m: m["time"]),
                f"{label}/{name} missing or changed markers")
        pose = playback(doc, data, animation)
        other = actual.take(name)
        for marker in markers:
            t = marker["time"]
            mark = f"{label}/{name}/{marker['name']}"
            world = take.sample(list(reference.joints.values()), t, reference.unit)["world"]
            for joint, target in world.items():
                pos, q = pose(joint, t)
                want = [x*METRES[reference.unit] for x in target["pivot"]]
                distance = math.dist(pos, want)
                peak_m = max(peak_m, distance)
                require(distance <= 1e-5, f"{mark}/{joint} world position off by {distance:g} m")
                # Quaternions q and −q represent the same orientation.
                expected = target["rotation_xyzw"]
                error = min(math.dist(q, expected), math.dist(q, [-v for v in expected]))
                require(error <= 1e-5, f"{mark}/{joint} world orientation changed")
            for joint, curves in take.curves.items():
                parent = reference.joints[joint].parent
                ref_q = world[parent]["rotation_xyzw"] if parent else IDENTITY
                got_q = pose(parent, t)[1] if parent else IDENTITY
                for a, b in zip(curves, other.curves[joint], strict=True):
                    delta = math.dist(rotate(ref_q, a.axis), rotate(got_q, b.axis))
                    peak_axis = max(peak_axis, delta)
                    require(a.kind == b.kind and delta <= 1e-5, f"{mark}/{joint} world axis changed")
    return {"peak_position_mm": round(peak_m*1000, 7), "peak_axis_delta": round(peak_axis, 9)}


def robot(name, part, folder):
    assets = ROOT / "assets"
    source = assets / (name+".sculta")
    folder.mkdir()
    raw = folder / "detailed.glb"
    raw.write_bytes(read_model(source))  # executes sculta eval --scene --no-fs
    fresh = folder / "fresh.glb"
    cli("patina", "eval", raw.name, "--code", f"paint finish part={part} color=#D45324",
        "--resolution", "512", "--uv-padding", "1", "--out", fresh.name, cwd=folder)
    variants = {"detailed": raw, "fresh": fresh, "painted": assets / (name+".glb")}
    if name == "rook":
        text = source.read_text(encoding="utf-8")
        require(text.count("_low = 0") == 1, "expected a detailed Rook with one _low switch")
        lower = folder / "lightweight.sculta"
        lower.write_text(text.replace("_low = 0", "_low = 1"), encoding="utf-8")
        variants["lightweight"] = folder / "lightweight.glb"
        variants["lightweight"].write_bytes(read_model(lower))

    examples = ROOT / "examples"
    reference = None
    checks = {}
    session = Session()
    for kind, model in variants.items():
        label = f"{name}/{kind}"
        session.evaluate(source=str(model), rig_file=str(examples / f"{name}.rig.motiva"),
                         motion_file=str(examples / f"{name}.clips.motiva"))
        program = session.current().program
        if reference is None:
            reference = program
        glb = program.export(optimize=True)
        result = unpack(glb)
        checks[kind] = {
            "triangles": metrics(glb)["triangles"],
            "images": check_texture(model.read_bytes(), result, label, kind in ("fresh", "painted")),
            **compare(reference, program, result, label),
        }
        if name == "rook":
            session.evaluate(motion_file=str(examples / "constrained.motiva"))
            scan = session.current().program
            verification, = measure(scan, scan.export(optimize=True), hz=120)
            require(verification["units"] == "m" and verification["max_error"] <= .001,
                    f"{label} world reach exceeded 1 mm at {verification['worst_time']} s")
            checks[kind]["peak_ik_mm"] = round(verification["max_error"]*1000, 6)
    if name == "rook":
        require(checks["lightweight"]["triangles"] < checks["detailed"]["triangles"],
                "lightweight Rook did not reduce geometry")
    return {"parts": bindings(reference).total(), "joints": len(reference.joints),
            "clips": {n: [m["name"] for m in t.markers] for n, t in reference.takes.items()},
            "variants": checks}


def main():
    for name in PARTS:
        for ext in ("sculta", "glb"):
            path = ROOT / "assets" / f"{name}.{ext}"
            require(path.is_file(), f"required reference asset missing: {path}")
    with TemporaryDirectory(prefix="motiva stack ") as temp:
        root = Path(temp)
        result = {"motiva": __version__, "sculta": cli("sculta", "--version", cwd=root),
                  "patina": cli("patina", "--version", cwd=root), "robots": {}}
        for name, part in PARTS.items():
            result["robots"][name] = robot(name, part, root/name)
            print(f"{name} passed Sculta, Patina and Motiva checks", flush=True)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(result, indent=2, allow_nan=False)+"\n", encoding="utf-8")
    print(REPORT)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f"Stack check failed: {exc}")

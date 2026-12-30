"""Local authoring session shared by the command line and the stdio server."""
from __future__ import annotations

from dataclasses import dataclass
import io
import json
import math
from pathlib import Path
import shutil
import subprocess
import tempfile

from .glb import Scene
from .delivery import delivery_report, event_manifest
from .language import Program, matching
from .timeline import METRES


def read_model(path: Path) -> bytes:
    if not path.is_file():
        raise ValueError(f"model file not found: {path.name}")
    if path.suffix.lower() == ".glb":
        return path.read_bytes()
    if path.suffix.lower() != ".sculta":
        raise ValueError("source must be a .sculta or .glb file")
    sculta = shutil.which("sculta")
    if not sculta:
        raise ValueError("put sculta on PATH or supply a GLB exported with scene=true")
    with tempfile.TemporaryDirectory(prefix="motiva-") as folder:
        target = Path(folder) / "model.glb"
        try:
            result = subprocess.run(
                [str(Path(sculta).resolve()), "eval", "--no-fs", "--scene", "--out", str(target), "-"],
                input=path.read_bytes(), capture_output=True, cwd=folder, timeout=90)
        except subprocess.TimeoutExpired:
            raise ValueError("Sculta compilation exceeded 90 s") from None
        if result.returncode or not target.exists():
            reason = (result.stderr or result.stdout).decode("utf-8", "replace")[-1800:]
            raise ValueError(f"Sculta could not compile {path.name}: {reason}")
        return target.read_bytes()


def read_motion(path):
    if path.suffix.lower() != ".motiva" or not path.is_file():
        raise ValueError(f"expected a .motiva file: {path.name}")
    if path.stat().st_size > 512_000:
        raise ValueError("motion file too large")
    return path.read_text(encoding="utf-8")


@dataclass
class State:
    source: str
    program: Program

    def report(self):
        return {"schema": "motiva.report/1", "source": self.source, **self.program.report()}

    def inspect(self, part=None, offset=0, limit=32, code=False):
        info = self.report()
        p = self.program
        if code:
            info["code"] = p.code
        if part is not None:
            ids = sorted(matching(p.scene, part))
            items = []
            for i in ids[offset:offset+limit]:
                n = p.scene.nodes[i]
                items.append({"path": n.path, "type": "mesh" if n.mesh else "group",
                              "pivot": p.distances(n.pivot),
                              "bounds": [p.distances(v) for v in n.bounds] if n.bounds else None,
                              "joint": p.owners.get(i)})
            info["matches"] = {"total": len(ids), "offset": offset, "items": items}
        else:
            info["groups"] = [n.path for n in p.scene.nodes.values() if not n.mesh][:64]
        return info

    def times(self, clip=None, times=None):
        take = self.program.take(clip)
        if times is None:
            times = [i*take.duration/(4 if take.loop else 3) for i in range(4)]
        if not 1 <= len(times) <= 8 or any(not 0 <= t <= take.duration for t in times):
            raise ValueError(f"provide 1–8 times between 0 and {take.duration} s")
        return take, times

    def sample(self, clip=None, times=None, joint=None):
        take, times = self.times(clip, times)
        p = self.program
        if joint is not None and joint not in p.joints:
            raise ValueError(f"no joint {joint!r}")
        poses = [take.sample(list(p.joints.values()), t, p.unit) for t in times]
        result = {"poses": poses}
        if joint is not None:
            for pose in poses:
                pose["world"] = {joint: pose["world"][joint]}
            # Preserve signed turns in the report. A quaternion alone loses
            # the distinction between 0, 360 and 720 degrees.
            result["channels"] = [
                {"motion": c.verb, "line": c.line, "axis": c.axis, "kind": c.kind,
                 "unit": "degrees" if c.kind == "rot" else p.unit,
                 "values": [round(c.value(t) / (1 if c.kind == "rot" else METRES[p.unit]), 7)
                            for t in times]}
                for c in take.curves.get(joint, ())
            ]
        return result

    def preview(self, clip=None, times=None, size=320, view="iso", glb=None):
        try:
            from .preview import render
        except ImportError as e:
            raise ValueError("preview requires NumPy and Pillow, install motiva[preview]") from e
        take, times = self.times(clip, times)
        image = render(glb or self.program.export(), take.name, times, size, view)
        return {"clip": take.name, "times": times, "view": view, "size": size}, image

    def animation(self, glb, clip=None, size=320, view="iso"):
        try:
            from .preview import frames
        except ImportError as e:
            raise ValueError("WebP requires NumPy and Pillow, install motiva[preview]") from e
        take = self.program.take(clip)
        count = max(2, math.ceil(take.duration * min(24, take.fps)))
        if count > 240 or size > 640:
            raise ValueError("WebP preview supports at most 240 frames and size <= 640")
        times = [i*take.duration/(count if take.loop else count-1) for i in range(count)]
        sequence = frames(glb, take.name, times, size, view)
        stream = io.BytesIO()
        ticks = [round(t*1000) for t in times] + [round(take.duration*1000)]
        durations = [max(1, b-a) for a, b in zip(ticks, ticks[1:])]
        next(sequence).save(stream, "WEBP", save_all=True, append_images=list(sequence),
                            loop=0 if take.loop else 1, duration=durations, quality=90)
        return stream.getvalue()


class Session:
    """MCP paths are rooted. CLI paths follow the invoking shell."""
    def __init__(self, root: Path | None = None):
        self.root = root.resolve(strict=True) if root is not None else None
        if self.root is not None and not self.root.is_dir():
            raise ValueError("MCP root must be a directory")
        self.active: State | None = None
        self.undo = []
        self.redo = []

    def path(self, name: str):
        p = Path(name)
        if self.root is not None:
            if p.is_absolute() or ".." in p.parts or p.drive:
                raise ValueError("use paths relative to the MCP root without '..'")
            p = self.root / p
            if not p.resolve().is_relative_to(self.root):
                raise ValueError("path resolves outside the MCP root")
        return p

    def current(self):
        if self.active is None:
            raise ValueError("open a source with inspect or eval first")
        return self.active

    def commit(self, candidate):
        if self.active:
            self.undo.append(self.active)
            del self.undo[:-16]
        self.active = candidate
        self.redo.clear()

    def tx(self, action):
        if action == "reset":
            old = self.current()
            self.commit(State(old.source, Program(old.program.scene, "")))
        else:
            src, dst = (self.undo, self.redo) if action == "undo" else (self.redo, self.undo)
            if not src:
                raise ValueError(f"nothing to {action}")
            dst.append(self.current())
            self.active = src.pop()
        return {**self.current().report(), "undo": len(self.undo), "redo": len(self.redo)}

    def evaluate(self, source=None, motion_file=None, code=None, replace=False, rebind=False,
                 find=None, dry_run=False, preview=False, paths=None, optimize=False, rig_file=None, budgets=None, **options):
        if rig_file is not None and (rebind or find is not None):
            raise ValueError("rig_file replaces declarations, do not combine with rebind or find")
        if rebind and (not source or not self.active or replace or motion_file is not None):
            raise ValueError("rebind needs a new source and an active motion to keep")
        if dry_run and paths is not None:
            raise ValueError("dry_run cannot write outputs")
        if find is not None and (not find or code is None or replace or motion_file is not None):
            raise ValueError("find requires nonempty text and replacement code")
        if source is not None:
            scene = Scene(read_model(self.path(source)))
            text = self.current().program.code if rebind else ""
        else:
            previous = self.current()
            source, scene = previous.source, previous.program.scene
            text = previous.program.code
        if replace:
            text = ""
        if motion_file is not None:
            text = read_motion(self.path(motion_file))
        if rig_file is not None:
            prefix = read_motion(self.path(rig_file))
            if Program(scene, prefix).takes:
                raise ValueError("rig_file must contain declarations without clips")
            text = prefix.rstrip() + "\n" + (text if motion_file is not None else "")
        if find is not None:
            if text.count(find) != 1:
                raise ValueError("find must match exactly once in active motion")
            text = text.replace(find, code, 1)
        elif code is not None:
            text += ("\n" if text and not text.endswith("\n") else "") + code
        candidate = State(source, Program(scene, text))
        report = candidate.report()
        image = None
        glb = candidate.program.export(optimize=optimize) if optimize or preview or budgets else None
        if paths is None and (optimize or budgets):
            report.update(delivery_report(candidate.program, glb, budgets))
        if preview:
            report["preview"], image = candidate.preview(glb=glb, **options)
        if paths is not None:
            exported = self.export(paths, candidate, optimize=optimize, glb=glb, budgets=budgets, **options)
            exported.pop("schema")
            report.update(exported)
        if dry_run:
            report["dry_run"] = True
        else:
            self.commit(candidate)
        return report, image

    def export(self, paths, state=None, clip=None, times=None, size=320, view="iso", optimize=False, glb=None, budgets=None):
        state = state or self.current()
        files = {}
        for name in paths:
            dest = self.path(name)
            ext = ".events.json" if dest.name.lower().endswith(".events.json") else dest.suffix.lower()
            if ext not in (".glb", ".motiva", ".json", ".events.json", ".png", ".webp"):
                raise ValueError("use .glb, .motiva, .json, .events.json, .png or .webp")
            if ext in files:
                raise ValueError(f"only one {ext} per export")
            if dest.exists() or dest.is_symlink():
                raise ValueError(f"output already exists: {name}")
            files[ext] = dest
        p = state.program
        if clip is not None:
            p.take(clip)
        if glb is None and (optimize or budgets or files.keys() & {".glb", ".png", ".webp"}):
            glb = p.export(optimize=optimize)
        info = delivery_report(p, glb, budgets) if optimize or budgets else {}
        data = {}
        if ".glb" in files:
            data[".glb"] = glb
        if ".motiva" in files:
            data[".motiva"] = p.code.encode()
        if ".events.json" in files:
            data[".events.json"] = (json.dumps(event_manifest(p), indent=2, allow_nan=False) + "\n").encode()
        if ".json" in files:
            data[".json"] = (json.dumps({**state.report(), **info}, indent=2, allow_nan=False) + "\n").encode()
        if ".png" in files:
            _, data[".png"] = state.preview(clip, times, size, view, glb)
        if ".webp" in files:
            data[".webp"] = state.animation(glb, clip, size, view)

        # Generate everything first. Exclusive creation never overwrites an input.
        created = []
        try:
            for ext, dest in files.items():
                dest.parent.mkdir(parents=True, exist_ok=True)
                with dest.open("xb") as f:
                    created.append(dest)
                    f.write(data[ext])
        except OSError:
            for path in created:
                path.unlink(missing_ok=True)
            raise
        return {"schema": "motiva.export/1", "paths": paths, **info}

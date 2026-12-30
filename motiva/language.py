"""Semantics of a motion sidecar, from part binding to baked clips."""
from __future__ import annotations

from difflib import get_close_matches
from fnmatch import fnmatchcase
from functools import partial
import math

from .glb import Scene, Joint
from . import ik, composition
from .physics import expand_ballistic
from .syntax import Parser, Call, number
from .timeline import Take, Curve, METRES, ZERO, MAX_SAMPLES
from .dynamics import easing
from .mechanisms import expand


def vector(v):
    if not isinstance(v, (tuple, list)) or len(v) != 3:
        raise ValueError("expected (x, y, z)")
    return tuple(map(number, v))


def label(name):
    if not isinstance(name, str) or not name.strip() or len(name) > 128:
        raise ValueError("expected a nonempty name up to 128 characters")
    return name


def matching(scene, pattern):
    """A bare selector matches node names, a slash-qualified one matches paths."""
    if not isinstance(pattern, str) or not pattern:
        raise ValueError("expected a quoted part name, path or glob")
    return {i for i, n in scene.nodes.items()
            if fnmatchcase(n.path if "/" in pattern else n.name, pattern)}


def resolve(scene, selectors):
    nodes = set()
    for pattern in selectors if isinstance(selectors, list) else [selectors]:
        found = matching(scene, pattern)
        if not found:
            names = [n.path if "/" in pattern else n.name for n in scene.nodes.values()]
            near = get_close_matches(pattern, names, n=3)
            hint = f", did you mean {', '.join(near)}?" if near else ", inspect the part list"
            raise ValueError(f"no match for {pattern!r}{hint}")
        if len(found) > 1 and not any(c in pattern for c in "*?["):
            raise ValueError(f"ambiguous name {pattern!r}, use a full path or explicit wildcard")
        nodes.update(found)
    if not nodes:
        raise ValueError("empty selection")
    return nodes


def meshes(scene, nodes):
    found = set()
    todo = list(nodes)
    while todo:
        i = todo.pop()
        if i not in found:
            found.add(i)
            todo.extend(scene.children[i])
    return {i for i in found if scene.nodes[i].mesh}


def point(scene, nodes, parts, mode):
    if mode == "origin":
        if len(nodes) != 1:
            raise ValueError("origin requires one selected node")
        return scene.nodes[next(iter(nodes))].pivot
    if mode not in ("center", "base") or not parts:
        raise ValueError('expected pivot="origin", "center", "base", anchor(...) or (x,y,z)')
    boxes = [scene.nodes[i].bounds for i in parts]
    lo = [min(xs) for xs in zip(*(b[0] for b in boxes))]
    hi = [max(xs) for xs in zip(*(b[1] for b in boxes))]
    mid = [(a+b)/2 for a, b in zip(lo, hi)]
    return (mid[0], mid[1], lo[2] if mode == "base" else mid[2])


class Program:
    """Bound, validated program. No filesystem access or user code execution."""
    def __init__(self, scene: Scene, code: str):
        self.scene = scene
        self.code = code
        self.unit = scene.unit if scene.unit in METRES else "m"
        self.joints: dict[str, Joint] = {}
        self.owners: dict[int, str] = {}
        self.takes: dict[str, Take] = {}
        self.poses = {}
        self.sequences = {}
        self.warnings = []
        self.active = None
        self.has_units = False
        self.used_anchor = False
        self.key_count = 0
        Parser(code, self.anchor).parse(self)
        for seq in self.sequences.values():
            if not seq.curves:
                raise ValueError(f"line {seq.line}: empty sequence {seq.name!r}")
        self.clips = []
        count = 0
        for take in self.takes.values():
            self.warnings.extend(composition.conflicts(take))
            clip = take.bake()
            count += len(clip.times) * len(clip.tracks)
            if count > MAX_SAMPLES:
                raise ValueError("motion exceeds 120000 joint samples, split clips or reduce fps")
            self.clips.append(clip)

    def distances(self, v):
        return [round(c / METRES[self.unit], 7) for c in v]

    def anchor(self, selector, at="center"):
        self.used_anchor = True
        nodes = resolve(self.scene, selector)
        return tuple(self.distances(point(self.scene, nodes, meshes(self.scene, nodes), at)))

    def joint(self, name, parts=None, *, pivot=None, parent=None, exclude=None):
        if self.active:
            raise ValueError("declare joints before the first clip")
        if len(self.joints) >= 256:
            raise ValueError("maximum 256 joints")
        if parent is not None and (not isinstance(parent, str) or parent not in self.joints):
            raise ValueError("parent must be a previously declared joint")
        nodes = resolve(self.scene, parts) if parts is not None else set()
        selected = meshes(self.scene, nodes)
        if exclude is not None:
            omit = meshes(self.scene, resolve(self.scene, exclude))
            if omit - selected:
                bad = self.scene.nodes[min(omit - selected)].path
                raise ValueError(f"excluded part {bad!r} is outside the selection")
            selected -= omit
        if nodes and not selected:
            raise ValueError(f"joint {name!r} has no mesh after exclusions")
        for i in sorted(selected):
            if i in self.owners:
                raise ValueError(f"{self.scene.nodes[i].path!r} already belongs to {self.owners[i]!r}, "
                                 f"use exclude= to give it to {name!r}")
            self.owners[i] = name
        if pivot is None:
            pivot = ("origin" if len(nodes) == 1 else "center") if nodes else ZERO
        if isinstance(pivot, str):
            p = point(self.scene, nodes, selected, pivot)
        else:
            p = tuple(c * METRES[self.unit] for c in vector(pivot))
        self.joints[name] = Joint(name, selected, p, parent)

    def statement(self, c: Call):
        if c.name == "units":
            if self.has_units or self.used_anchor or self.joints or self.takes or len(c.args) != 1 or c.kwargs:
                raise ValueError('use units("mm") once before anchors and joints')
            unit = c.args[0]
            if not isinstance(unit, str) or unit not in METRES:
                raise ValueError("expected unit m, cm, mm, ft or in")
            self.unit, self.has_units = unit, True
        elif c.name == "sequence":
            composition.begin(self, c.line, *c.args, **c.kwargs)
        elif c.name == "use":
            composition.use(self, c.line, *c.args, **c.kwargs)
        elif c.name == "clip":
            self.clip(c.line, *c.args, **c.kwargs)
        elif c.name == "pose":
            from .poses import define
            define(self, c)
        elif c.name == "play":
            from .poses import play
            play(self, c)
        elif c.name == "mark":
            self.mark(*c.args, **c.kwargs)

    def clip(self, line, name, duration, *, fps=30, loop=False):
        if label(name) in self.takes:
            raise ValueError(f"duplicate clip {name!r}")
        duration, fps = number(duration), number(fps)
        if not .001 <= duration <= 600 or not 1 <= fps <= 240 or not fps.is_integer():
            raise ValueError("duration must be .001–600 s, fps an integer 1–240")
        if not isinstance(loop, bool):
            raise ValueError("loop must be True or False")
        self.active = Take(name, duration, int(fps), loop, line)
        self.takes[name] = self.active

    def mark(self, name, at):
        if not self.active or not 0 <= number(at) <= self.active.duration:
            raise ValueError("mark must be inside a clip and within its duration")
        if len(self.active.markers) >= 16000:
            raise ValueError("too many marks")
        self.active.markers.append({"name": label(name), "time": at})

    def motion(self, name, c):
        if not self.active:
            raise ValueError('start a clip first, e.g. clip("scan", duration=2)')
        if name not in self.joints:
            raise ValueError(f"unknown joint {name!r}")
        take = self.active
        if name in take.ballistic:
            raise ValueError(f"{name} is already driven by ballistic motion")
        if not self.takes and c.name in ("ik", "ballistic", "secondary"):
            raise ValueError(f"apply {c.name} in the destination clip after composing sequences")
        if c.name == "ik":
            chain = ik.bind(self.joints, name, take.duration, self.unit, c.line, *c.args, **c.kwargs)
            self.add_keys(len(chain.tracks[0].keys))
            take.chains.append(chain)
        elif c.name == "ballistic":
            joint = self.joints[name]
            if joint.parent or name in take.curves:
                raise ValueError("ballistic needs an unanimated root joint")
            curves, events = expand_ballistic(c, take.duration, joint, METRES[self.unit])
            self.add_keys(sum(len(curve.keys) for curve in curves))
            take.ballistic.add(name)
            take.curves[name] = curves
            take.markers.extend(events)
        elif c.name == "secondary":
            from .physics import expand_secondary
            curve = expand_secondary(c, take.duration, self.joints[name], take.curves)
            self.add_keys(len(curve.keys))
            take.curves.setdefault(name, []).append(curve)
        elif c.name in ("rot", "move"):
            self.channel(name, c, c.name, *c.args, **c.kwargs)
        else:
            expand(c, self.active.duration, partial(self.channel, name, c))

    def add_keys(self, count):
        self.key_count += count
        if self.key_count > 16000:
            raise ValueError("maximum 16000 keyframes per program")

    def channel(self, name, call, kind, axis, keys, *, ease="smooth", gain=1, limits=None):
        axis = vector(axis)
        length = math.hypot(*axis)
        if not length:
            raise ValueError("zero-length axis")
        axis = tuple(v / length for v in axis)
        if not isinstance(keys, list) or len(keys) < 2:
            raise ValueError("provide at least two keys, e.g. [(0,0), (1,45)]")
        easing(ease)
        gain = number(gain)
        self.add_keys(len(keys))
        if limits is not None:
            if not isinstance(limits, tuple) or len(limits) != 2:
                raise ValueError("expected limits=(min,max)")
            low, high = map(number, limits)
        result = []
        for k in keys:
            if not isinstance(k, tuple) or len(k) not in (2, 3):
                raise ValueError('expected (time,value) or (time,value,"ease")')
            time, value = number(k[0]), number(number(k[1]) * gain)
            mode = k[2] if len(k) == 3 else ease
            easing(mode)
            if limits is not None and not low <= value <= high:
                raise ValueError(f"{name} at {time}s: {value} outside limits [{low}, {high}]")
            if not 0 <= time <= self.active.duration or (result and time <= result[-1][0]):
                raise ValueError(f"{name} keys must increase strictly inside [0, {self.active.duration}] s")
            if kind == "move":
                value *= METRES[self.unit]
            result.append((time, value, mode))
        curve = Curve(kind, axis, result, call.line, call.name)
        if limits is not None:
            for t in curve.extrema():
                v = curve.value(t) / (METRES[self.unit] if kind == "move" else 1)
                if not low <= v <= high:
                    raise ValueError(f"{name} overshoots limits at {t:g}s ({v:g})")
        self.active.curves.setdefault(name, []).append(curve)

    def take(self, name=None):
        if not self.takes:
            raise ValueError("no clips defined")
        if name is None:
            return next(iter(self.takes.values()))
        if name not in self.takes:
            raise ValueError(f"unknown clip {name!r}, choose from {', '.join(self.takes)}")
        return self.takes[name]

    def export(self, *, optimize=False):
        return self.scene.export(list(self.joints.values()), self.clips, optimize=optimize)

    def report(self):
        live = {j.name for j in self.joints.values() if j.parts}
        live.update(j.name for take in self.takes.values() for c in take.chains for j in c.target_path)
        for j in reversed(self.joints.values()):
            if j.name in live and j.parent:
                live.add(j.parent)
        warnings = [f"{name} has no geometry or bound descendants" for name in self.joints if name not in live]
        for take, clip in zip(self.takes.values(), self.clips):
            for tip, error in take.ik_errors.items():
                if error > 1e-9:
                    warnings.append(f"{take.name}: IK clamped {tip} by up to {error/METRES[self.unit]:.6g} {self.unit}")
            if not live.intersection(clip.tracks):
                warnings.append(f"{take.name} has no channels affecting geometry")
        return {
            "units": self.unit, "up": "z", "parts": sum(n.mesh for n in self.scene.nodes.values()),
            "bound": len(self.owners), "poses": list(self.poses),
            "joints": [{"name": j.name, "parent": j.parent, "parts": len(j.parts),
                        "pivot": self.distances(j.pivot)} for j in self.joints.values()],
            "clips": [{"name": t.name, "duration": t.duration, "fps": t.fps, "loop": t.loop,
                       "samples": len(c.times), "channels": sum(map(len, t.curves.values())) + 2 * len(t.chains),
                       "motions": sorted({ch.verb for curves in t.curves.values() for ch in curves}
                                         | ({"ik"} if t.chains else set())),
                       "ik": [{"root": k.root, "mid": k.mid, "tip": k.tip,
                               "max_error": t.ik_errors[k.tip] / METRES[self.unit], **k.diagnostics(t.fps)} for k in t.chains],
                       "markers": c.extras["markers"]} for t, c in zip(self.takes.values(), self.clips)],
            "warnings": warnings + self.warnings, "sequences": list(self.sequences),
        }

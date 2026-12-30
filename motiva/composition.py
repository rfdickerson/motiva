"""Named sequences lower to the same continuous curves as directly authored pipes."""
from collections import defaultdict
import math

from .syntax import number
from .timeline import Curve, Take


def begin(program, line, name, duration):
    from .language import label
    if program.takes:
        raise ValueError("declare sequences before clips")
    if label(name) in program.sequences:
        raise ValueError(f"duplicate sequence {name!r}")
    duration = number(duration)
    if not .001 <= duration <= 600:
        raise ValueError("sequence duration must be .001–600 s")
    program.active = Take(name, duration, 30, False, line)
    program.sequences[name] = program.active


def event(program, name, occurrence=1):
    if not program.active:
        raise ValueError("event needs an active sequence or clip")
    occurrence = number(occurrence)
    matches = sorted(m["time"] for m in program.active.markers if m["name"] == name)
    if not occurrence.is_integer() or not 1 <= occurrence <= len(matches):
        raise ValueError(f"no preceding event {name!r} at occurrence {occurrence:g}")
    return matches[int(occurrence)-1]


def reflect(axis, normal, rotation):
    # Translation is a polar vector. An axis of rotation is an axial vector.
    dot = sum(a*b for a,b in zip(axis, normal))
    scale = -1 if rotation else 1
    return tuple(scale * (a - 2*dot*b) for a,b in zip(axis, normal))


def use(program, line, name, *, at=0, repeat=1, period=None, mirror=None,
        remap=(), blend="error"):
    from .language import label, vector
    dest = program.active
    source = program.sequences.get(label(name))
    if not dest or not source or dest is source:
        raise ValueError("use needs an active clip and a previously defined sequence")
    if blend not in ("error", "add"):
        raise ValueError('blend must be "error" or "add"')
    at, repeat = number(at), number(repeat)
    period = source.duration if period is None else number(period)
    if not repeat.is_integer() or not 1 <= repeat <= 1000 or period <= 0:
        raise ValueError("repeat must be an integer 1–1000 and period must be positive")
    repeat = int(repeat)
    if at < 0 or at+period*repeat > dest.duration + 1e-10:
        raise ValueError(f"sequence {name!r} exceeds {dest.name!r} duration")
    if mirror is not None:
        mirror = vector(mirror)
        length = math.hypot(*mirror)
        if not length:
            raise ValueError("mirror plane needs a nonzero normal")
        mirror = tuple(v/length for v in mirror)
    mapping = {}
    for old, new in remap:
        if old in mapping or old not in source.curves or new not in program.joints:
            raise ValueError(f"invalid sequence remap {old!r} to {new!r}")
        mapping[old] = new
    program.add_keys(repeat * (len(source.markers) + sum(
        len(c.keys) for group in source.curves.values() for c in group)))

    for iteration in range(repeat):
        def clock(t):
            return min(dest.duration, at + period*(iteration + t/source.duration))

        for joint, curves in source.curves.items():
            target = mapping.get(joint, joint)
            if target in dest.ballistic:
                raise ValueError(f"{target} is already driven by ballistic motion")
            for c in curves:
                axis = c.axis if mirror is None else reflect(c.axis, mirror, c.kind == "rot")
                if c.keys[0][1] != 0:
                    raise ValueError(f"sequence {name!r} on {joint} must start at zero offset")
                keys = [(clock(t), v, mode) for t,v,mode in c.keys]
                dest.curves.setdefault(target, []).append(
                    Curve(c.kind, axis, keys, line, c.verb, blend))
        dest.markers.extend({**m, "time": clock(m["time"])} for m in source.markers)


def conflicts(take):
    """Direct pipes retain additive v0.2 behavior. Flag overlaps for the author."""
    groups = defaultdict(list)
    for name, curves in take.curves.items():
        for c in curves:
            start, end = c.keys[0][0], c.keys[-1][0]
            axis = tuple(round(x, 10) for x in c.axis)
            inverse = tuple(-x for x in axis)
            groups[name, c.kind, min(axis, inverse)].append((start, end, c))
    warnings = []
    for (name, kind, _), spans in groups.items():
        active = None
        for start, end, c in sorted(spans, key=lambda entry: entry[0]):
            if active and start < active[0] - 1e-10:
                other = active[1]
                text = (f"{take.name}: overlapping {kind} on {name} at {start:g}s "
                        f"(lines {other.line} and {c.line})")
                modes = {getattr(curve, "blend", "pipe") for curve in (c, other)}
                if "error" in modes and "add" not in modes:
                    raise ValueError(text + ', move one action or use blend="add"')
                if "add" not in modes and c.line != other.line:
                    warnings.append(text + ", combined additively")
            if not active or end > active[0]:
                active = (end, c)
    return warnings

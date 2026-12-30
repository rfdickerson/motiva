"""Reusable joint poses lowered to ordinary keyed channels."""
from .dynamics import easing
from .language import label, vector
from .syntax import number
from .timeline import ZERO


def define(program, c):
    _define(program, *c.args, **c.kwargs)


def _define(program, /, name, joints):
    if program.active:
        raise ValueError("declare poses before the first clip")
    if label(name) == "rest" or name in program.poses:
        raise ValueError(f"pose {name!r} already defined")
    if not isinstance(joints, list) or not joints:
        raise ValueError("expected a nonempty list of posed joints")
    pose = {}
    for entry in joints:
        if not isinstance(entry, tuple) or len(entry) not in (2, 3):
            raise ValueError("expected (joint, (rx,ry,rz)[, (dx,dy,dz)])")
        joint = entry[0]
        if not isinstance(joint, str) or joint not in program.joints:
            raise ValueError(f"unknown joint in pose {name!r}")
        if joint in pose:
            raise ValueError(f"duplicate joint {joint!r} in pose {name!r}")
        pose[joint] = (vector(entry[1]), vector(entry[2]) if len(entry) == 3 else ZERO)
    program.poses[name] = pose


def play(program, c):
    _play(program, c, *c.args, **c.kwargs)


def _play(program, c, /, keys, *, ease="smooth"):
    take = program.active
    if not take:
        raise ValueError("play needs an active clip")
    if any(curve.verb == "play" for group in take.curves.values() for curve in group):
        raise ValueError("use one play sequence per clip")
    if not isinstance(keys, list) or len(keys) < 2:
        raise ValueError("play needs at least two timed poses")
    easing(ease)
    sequence = []
    for key in keys:
        if not isinstance(key, tuple) or len(key) not in (2, 3):
            raise ValueError('expected (time, "pose"[, "ease"])')
        time, name = number(key[0]), label(key[1])
        if name != "rest" and name not in program.poses:
            raise ValueError(f"unknown pose {name!r}")
        mode = key[2] if len(key) == 3 else ease
        easing(mode)
        sequence.append((time, program.poses.get(name, {}), mode))

    # Missing joints always return to rest. Emit only authored components
    # so an unrelated motion (e.g. an IK arm) can still run in this clip.
    axes = ((1,0,0), (0,1,0), (0,0,1))
    emitted = False
    for joint in program.joints:
        if not any(joint in pose for _, pose, _ in sequence):
            continue
        for i, kind in enumerate(("rot", "move")):
            for j, axis in enumerate(axes):
                values = [(t, pose.get(joint, (ZERO, ZERO))[i][j], mode)
                          for t, pose, mode in sequence]
                if any(v for _, v, _ in values):
                    if joint in take.ballistic:
                        raise ValueError(f"{joint} is already driven by ballistic motion")
                    program.channel(joint, c, kind, axis, values)
                    emitted = True
    if not emitted:
        raise ValueError("play needs at least one nonzero pose component")

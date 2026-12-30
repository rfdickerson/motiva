"""Key reduction for glTF LINEAR samplers at their original float32 timestamps."""

import math

POSITION_M = .0001
ANGLE_DEG = .05
# The angle between unit quaternions is half the rotation between orientations.
_ROTATION_ERROR = 1 - math.cos(math.radians(ANGLE_DEG) / 2)


def _dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def _unit(q):
    n = math.hypot(*q)
    return tuple(v/n for v in q)


def key_indices(times, values, markers, rotation):
    """Keep both endpoints, sampled events and enough keys to bound local error.

    Input quaternions have already been sign-adjusted for continuity in the
    dense stream. Never interpolate over a change of hemisphere. Comparing the
    signed dot product also preserves winding across complete turns.
    """
    if rotation:
        values = [_unit(q) for q in values]
    keep = [0, *(i for i in range(1, len(times) - 1) if times[i] in markers)]
    if len(times) > 1:
        keep.append(len(times) - 1)
    todo = list(zip(keep, keep[1:]))
    while todo:
        lo, hi = todo.pop()
        if hi <= lo + 1:
            continue
        a, b = values[lo], values[hi]
        if rotation and _dot(a, b) < .5:
            # Keep each reduced rotation within the baker's 120-degree limit.
            split = (lo + hi) // 2
        else:
            if rotation:
                arc = math.acos(min(1, _dot(a, b)))
                sine = math.sin(arc)
            worst = _ROTATION_ERROR if rotation else POSITION_M
            split = None
            for i in range(lo + 1, hi):
                t = (times[i] - times[lo]) / (times[hi] - times[lo])
                if rotation:
                    # glTF quaternion LINEAR playback uses shortest-arc SLERP.
                    if sine < 1e-8:
                        predicted = a
                    else:
                        left = math.sin((1-t)*arc) / sine
                        right = math.sin(t*arc) / sine
                        predicted = tuple(left*x + right*y for x, y in zip(a, b))
                    # Blender's imported F-curves interpolate components
                    # before normalization (NLERP). Bound both playback paths.
                    linear = _unit(tuple(x + (y-x)*t for x, y in zip(a, b)))
                    error = 1 - min(_dot(predicted, values[i]), _dot(linear, values[i]))
                else:
                    predicted = tuple(x + (y-x)*t for x, y in zip(a, b))
                    error = math.dist(predicted, values[i])
                if error > worst:
                    worst, split = error, i
            if split is None:
                continue
            # Bound the cost on long sawtooth signals whose worst offending
            # sample repeatedly occurs at one end. Both halves are rechecked.
            if hi - lo > 64 and min(split-lo, hi-split) * 16 < hi - lo:
                split = (lo + hi) // 2
        keep.append(split)
        todo.extend(((lo, split), (split, hi)))
    return tuple(sorted(keep))

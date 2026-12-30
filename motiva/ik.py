"""Analytic two-link IK in Sculta coordinates. All solver distances are metres."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
import math
from struct import Struct, pack

from .dynamics import easing
from .glb import Joint, unpack
from .syntax import number
from .timeline import Curve, IDENTITY, METRES, ZERO, XYZ, multiply, rotate


def _sub(a, b):
    return tuple(x-y for x, y in zip(a, b))


def _dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def _cross(a, b):
    x, y, z = a
    i, j, k = b
    return y*k - z*j, z*i - x*k, x*j - y*i


def _unit(v):
    length = math.hypot(*v)
    return tuple(c / length for c in v)


def _normal(axis, hint, fallback):
    """Choose an elbow plane even when the pole lies on the target ray."""
    n = _cross(axis, hint)
    if math.hypot(*n) > 1e-10 * math.hypot(*hint):
        return _unit(n)
    # Preserve as much of the original plane as possible at a singularity.
    n = _cross(axis, _cross(fallback, axis))
    if math.hypot(*n) < 1e-10:
        i = min(range(3), key=lambda j: abs(axis[j]))
        n = _cross(axis, tuple(int(j == i) for j in range(3)))
    return _unit(n)


def _axis_angle(axis, radians):
    return (*(v * math.sin(radians/2) for v in axis), math.cos(radians/2))


def _align(old, new, old_normal, normal):
    """Swing onto the new upper link, then set its twist from the elbow plane."""
    q = (*_cross(old, new), 1 + _dot(old, new))
    swing = _unit(q) if math.hypot(*q) > 1e-10 else (*old_normal, 0.)
    current = rotate(swing, old_normal)
    twist = math.atan2(_dot(new, _cross(current, normal)), _dot(current, normal))
    return multiply(_axis_angle(new, twist), swing)


def _point(value, scale):
    if not isinstance(value, (tuple, list)) or len(value) != 3:
        raise ValueError("IK expects a world point (x,y,z)")
    return tuple(number(c) * scale for c in value)


def _tracks(target, duration, scale, line, ease):
    """Vector keys share one timing law, including any spring overshoot."""
    easing(ease)
    if isinstance(target, tuple):
        target = [(0., target), (duration, target)]
    if not isinstance(target, list) or not 2 <= len(target) <= 16000:
        raise ValueError("IK target must be a world point or 2–16000 timed points")
    keys = []
    for key in target:
        if not isinstance(key, tuple) or len(key) not in (2, 3):
            raise ValueError('IK keys must be (seconds, (x,y,z)[, "ease"])')
        t = number(key[0])
        if not 0 <= t <= duration or (keys and t <= keys[-1][0]):
            raise ValueError(f"IK times must increase strictly inside [0, {duration}] s")
        mode = key[2] if len(key) == 3 else ease
        easing(mode)
        keys.append((t, _point(key[1], scale), mode))
    return tuple(Curve("move", axis, [(t, p[i], mode) for t, p, mode in keys], line, "ik")
                 for i, axis in enumerate(((1., 0., 0.), (0., 1., 0.), (0., 0., 1.))))


def _add(a, b):
    return tuple(x+y for x, y in zip(a, b))


def _scale(v, s):
    return tuple(x*s for x in v)


def _radial(v, axis):
    return _sub(v, _scale(axis, _dot(v, axis)))


def _frame(path, deltas):
    """World position and orientation of a joint in Sculta space."""
    origin, rest, orientation = ZERO, ZERO, IDENTITY
    for j in path:
        move, q = deltas.get(j.name, (ZERO, IDENTITY))
        offset = _add(_sub(j.pivot, rest), move)
        origin = _add(origin, rotate(orientation, offset))
        orientation, rest = multiply(orientation, q), j.pivot
    return origin, orientation


def _pair(value, field):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError(f"IK {field} requires two entries")
    return value


def _axis(value):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError("IK hinge axes require two nonzero XYZ directions")
    v = tuple(map(number, value))
    if not math.hypot(*v):
        raise ValueError("IK hinge axes must be nonzero")
    return _unit(v)


def _limit(value):
    lo, hi = map(number, _pair(value, "angle limit"))
    if not 0 <= hi-lo <= 360:
        raise ValueError("IK angle limits require min <= max and at most 360 degrees of travel")
    return math.radians(lo), math.radians(hi)


def _allowed(angle, bounds):
    """Return an equivalent angle in the interval, or None if outside."""
    lo, hi = bounds
    middle = (lo+hi)*.5
    value = middle + math.remainder(angle-middle, math.tau)
    if lo-1e-11 <= value <= hi+1e-11:
        return max(lo, min(hi, value))


def _azimuth(axis, v, toward):
    return math.atan2(_dot(axis, _cross(v, toward)), _dot(_radial(v, axis), toward))


def _roots(poly):
    """Real roots on [-1,1] by splitting into monotone intervals."""
    scale = max(map(abs, poly))
    if not scale:
        return
    p = [x/scale for x in poly]
    while abs(p[-1]) < 1e-14:
        p.pop()
    if len(p) == 1:
        return

    def at(t):
        y = 0.
        for c in reversed(p):
            y = y*t+c
        return y

    left = -1.
    points = [*_roots([i*c for i, c in enumerate(p) if i]), 1.]
    if abs(at(left)) < 1e-12:
        yield left
    for right in points:
        a, b = left, right
        fa, fb = at(a), at(b)
        if fa*fb < 0:
            for _ in range(50):
                mid = (a+b)*.5
                if at(mid)*fa > 0:
                    a = mid
                else:
                    b = mid
            yield (a+b)*.5
        if abs(fb) < 1e-12:
            yield right  # repeated root, including an exact joint singularity
        left = right


def _product(a, b):
    result = [0.]*(len(a)+len(b)-1)
    for i, x in enumerate(a):
        for j, y in enumerate(b):
            result[i+j] += x*y
    return result


def _stationary(p, z, height, radius):
    """Elbow candidates for the closest point on a pair of skew hinges.

    After turning the shoulder to align azimuths, squared error is
    P - 2 h Z - 2 r sqrt(P-Z²) + |target|². P=|wrist|² and Z=axis·wrist
    are first harmonics of elbow angle. The squared derivative equation has
    degree at most eight under t=tan(angle/2). Split the circle into two
    halves to keep |t| <= 1. Check every candidate in the original metric.
    """
    for sign, shift in [(1, 0.), (-1, math.pi)]:
        def harmonic(coefficients):
            a, b, c = coefficients
            return (a+sign*b, 2*sign*c, a-sign*b), (sign*c, -2*sign*b, -sign*c)

        length, dl = harmonic(p)
        axial, dz = harmonic(z)
        denom = (1., 0., 1.)
        rho2 = _sub(_product(length, denom), _product(axial, axial))
        drho2 = _sub(_product(dl, denom), _scale(_product(axial, dz), 2))
        lhs = _sub(dl, _scale(dz, 2*height))
        eq = _sub(_product(_product(lhs, lhs), rho2), _scale(_product(drho2, drho2), radius**2))
        for t in _roots(eq):
            yield shift + 2*math.atan(t)


@dataclass(frozen=True)
class Hinges:
    upper: XYZ
    lower: XYZ
    axes: tuple[XYZ, XYZ]
    limits: tuple[tuple[float, float], tuple[float, float]]

    def solve(self, goal, pole):
        u, v = self.upper, self.lower
        n, m = self.axes
        shoulder, elbow = self.limits
        size = math.hypot(*u)+math.hypot(*v)
        best = None

        def consider(a, b):
            nonlocal best
            if a is None or b is None:
                return
            qa, qb = _axis_angle(n, a), _axis_angle(m, b)
            joint = rotate(qa, u)
            wrist = _add(joint, rotate(qa, rotate(qb, v)))
            error = math.dist(wrist, goal)
            # Pole selects between equally accurate branches. Prefer small rest
            # offsets when the arm is straight and the pole has no leverage.
            key = (round(error/size, 12), math.dist(joint, pole), abs(a)+abs(b))
            if best is None or key < best[0]:
                best = (key, error, a, b, joint, wrist)

        def align(b):
            b = _allowed(b, elbow)
            if b is None:
                return
            arm = _add(u, rotate(_axis_angle(m, b), v))
            if min(math.hypot(*_radial(arm, n)), math.hypot(*_radial(goal, n))) < 1e-12*size:
                angle = _azimuth(n, u, pole)
            else:
                angle = _azimuth(n, arm, goal)
            consider(_allowed(angle, shoulder), b)

        # Rodrigues' formula: wrist before the shoulder rotation is
        # C + V cos(b) + W sin(b), where V and W are orthogonal and equal.
        radial, tangent = _radial(v, m), _cross(m, v)
        center = _sub(_add(u, v), radial)
        p = (_dot(center, center)+_dot(radial, radial), 2*_dot(u, radial), 2*_dot(u, tangent))
        z = (_dot(n, center), _dot(n, radial), _dot(n, tangent))
        h, radius = _dot(n, goal), math.hypot(*_radial(goal, n))
        # Exact solutions obey both radius and height. Testing both equations
        # also covers axes for which one of the equations is constant.
        # In a fixed-height plane an unreachable target projects orthogonally.
        fixed_height = math.hypot(z[1], z[2]) <= 1e-12*size
        length2 = radius**2 + z[0]**2 if fixed_height else _dot(goal, goal)
        for (offset, x, y), value in ((p, length2), (z, h)):
            amplitude = math.hypot(x, y)
            if amplitude:
                phase = math.atan2(y, x)
                delta = math.acos(max(-1., min(1., (value-offset)/amplitude)))
                align(phase+delta)
                align(phase-delta)
                align(phase)
                align(phase+math.pi)
        align(0.)
        for b in elbow:
            align(b)
        # Boundary minima on a fixed shoulder are ordinary one-axis solves.
        for a in shoulder:
            local = _sub(rotate(_axis_angle(n, -a), goal), u)
            consider(a, _allowed(_azimuth(m, v, local), elbow))
            for b in elbow:
                consider(a, b)

        # Parallel axes give a planar annulus; its extrema were included above.
        if best[1] > 1e-10*size and not fixed_height:
            for b in _stationary(p, z, h, radius):
                align(b)
        _, error, a, b, joint, wrist = best
        # A saturated joint prevents a reach when turning farther would lower
        # the distance. Rank simultaneous stops by error gradient per radian.
        residual = _sub(wrist, goal)
        mid_axis = rotate(_axis_angle(n, a), m)
        gradients = [_dot(residual, _cross(n, wrist)),
                     _dot(residual, _cross(mid_axis, _sub(wrist, joint)))]
        active = []
        for i, (angle, (lo, hi), grad) in enumerate(zip((a, b), self.limits, gradients)):
            if hi-lo < math.tau and (abs(angle-lo) < 1e-9 or abs(angle-hi) < 1e-9):
                active.append((abs(grad), i))
        # At a dead centre the gradient vanishes even for a locked hinge.
        # Compare to the full hinge circles to distinguish a stop from an
        # unreachable axis geometry. Full circles have no active stops.
        if active and max(active)[0] <= 1e-12*size*max(size, error):
            active = []
            if error > 1e-10*size:
                free = Hinges(u, v, self.axes, ((-math.pi, math.pi),)*2)
                minimum, angles, _, _ = free.solve(goal, pole)
                if minimum < error-1e-10*size:
                    for i, angle in enumerate(angles):
                        if _allowed(angle, self.limits[i]) is None:
                            gap = min(abs(math.remainder(angle-x, math.tau)) for x in self.limits[i])
                            active.append((gap, i))
        if active:
            blocker, reason = max(active)[1], "angle limit"
        elif not abs(math.hypot(*u)-math.hypot(*v)) <= math.hypot(*goal) <= size:
            blocker, reason = 1, "link reach"
        elif abs(h - (z[0]+z[1]*math.cos(b)+z[2]*math.sin(b))) > size*1e-10:
            blocker, reason = 0, "hinge axis"
        else:
            blocker, reason = 1, "hinge axis"
        return error, (a, b), blocker, reason


@dataclass(frozen=True)
class Miss:
    time: float
    error: float
    joint: str
    reason: str
    angles: tuple[float, float] | None
    distance: float


@dataclass
class Chain:
    root: str
    mid: str
    tip: str
    line: int
    unit: str
    unreachable: str
    pole: XYZ
    times: list[float]
    tracks: tuple[Curve, ...]
    ancestors: list[Joint]  # includes the shoulder, in root-to-leaf order
    lengths: tuple[float, float]
    upper: XYZ
    rest_ray: XYZ
    rest_normal: XYZ
    rest_bend: float
    hinges: Hinges | None
    target_path: list[Joint]
    worst: Miss | None = None
    previous_angles: tuple[float, float] | None = None

    @property
    def depth(self):
        return len(self.ancestors)-1

    def target_at(self, time, deltas=None):
        point = tuple(c.value(time) for c in self.tracks)
        if not self.target_path:
            return point
        if deltas is None:
            raise ValueError("moving IK targets require the evaluated FK pose")
        origin, orientation = _frame(self.target_path, deltas)
        return _add(origin, rotate(orientation, point))

    def validate(self, curves, chains=()):
        self.worst = self.previous_angles = None
        driven = {name for c in chains for name in (c.root, c.mid)}
        if any(j.name in driven for j in self.target_path):
            raise ValueError(f"line {self.line}: target_joint for {self.tip} must be independent "
                             "of IK-driven rotations")
        for name, forbidden in ((self.root, "rot"), (self.mid, "rot"),
                                (self.mid, "move"), (self.tip, "move")):
            for c in curves.get(name, ()):
                if c.kind == forbidden:
                    raise ValueError(f"line {c.line}: {name} {forbidden} conflicts with "
                                     f"IK for {self.tip} on line {self.line}")

    def diagnostics(self, fps):
        m = self.worst
        result = {
            "worst_time": m.time, "worst_frame": round(m.time*fps, 9),
            "limiting_joint": m.joint if m.error else None,
            "reason": m.reason if m.error else None,
        }
        if self.target_path:
            result["target_joint"] = self.target_path[-1].name
        if m.angles:
            result["angles_deg"] = {name: round(math.degrees(angle), 9) for name, angle
                                     in zip((self.root, self.mid), m.angles)}
        return result

    def _reject(self, miss, fps=None):
        if not miss.error or self.unreachable == "clamp":
            return
        scale = METRES[self.unit]
        a, b = self.lengths
        frame = f", frame {miss.time*fps:.9g}" if fps else ""
        detail = f"{miss.joint} {miss.reason}"
        if miss.reason == "angle limit":
            stop = int(miss.joint == self.mid)
            lo, hi = map(math.degrees, self.hinges.limits[stop])
            detail += f" [{lo:.7g}, {hi:.7g}] degrees"
        if miss.reason == "link reach":
            detail += (f" ({miss.distance/scale:.7g} {self.unit} from {self.root}, "
                       f"reach [{abs(a-b)/scale:.7g}, {(a+b)/scale:.7g}] {self.unit})")
        raise ValueError(f"line {self.line}: IK target for {self.tip} unreachable at {miss.time:.9g}s{frame} "
                         f"({detail}, remaining distance {miss.error/scale:.9g} {self.unit}). "
                         'Move the target or set unreachable="clamp"')

    def finish(self, fps):
        """Raise once, at the largest sampled residual rather than the first."""
        self._reject(self.worst, fps)

    def apply(self, time, deltas, *, baking=False):
        """Replace two local rotations in a pose. Return any clamped distance."""
        # Upstream rotations transport both hinges. Work in the shoulder's
        # parent frame so that the result is directly usable as local TRS.
        origin, parent_q = _frame(self.ancestors, deltas)
        inverse = (-parent_q[0], -parent_q[1], -parent_q[2], parent_q[3])
        goal = rotate(inverse, _sub(self.target_at(time, deltas), origin))
        hint = rotate(inverse, _sub(self.pole, origin))
        move = deltas.get(self.root, (ZERO, IDENTITY))[0]
        if self.hinges:
            error, angles, blocker, reason = self.hinges.solve(goal, hint)
            qa, qb = (_axis_angle(axis, angle) for axis, angle in zip(self.hinges.axes, angles))
        else:
            error, qa, qb = self._free(goal, hint)
            angles, blocker, reason = None, 1, "link reach"
        if error < 1e-10*sum(self.lengths):
            error = 0.
        miss = Miss(time, error, (self.root, self.mid)[blocker], reason, angles, math.hypot(*goal))
        if baking:
            # glTF always interpolates along the shortest arc. A >180° jump on
            # a finite hinge would play through the forbidden side of the stop.
            if angles and self.previous_angles:
                for i, angle in enumerate(angles):
                    lo, hi = self.hinges.limits[i]
                    if hi-lo < math.tau and abs(angle-self.previous_angles[i]) > math.pi+1e-9:
                        joint = (self.root, self.mid)[i]
                        raise ValueError(f"line {self.line}: IK hinge {joint} jumps through its angle "
                                         f"limits at {time:g}s. Increase fps or adjust the target path.")
            self.previous_angles = angles
            if self.worst is None or error > self.worst.error:
                self.worst = miss
        else:
            self._reject(miss)
        deltas[self.root] = (move, qa)
        deltas[self.mid] = (ZERO, qb)
        return error

    def _free(self, goal, hint):
        a, b = self.lengths
        near, far = abs(a-b), a+b
        distance = math.hypot(*goal)
        reach = min(far, max(near, distance))
        error = abs(distance - reach)

        # Four times the triangle area (factored Heron formula). This goes
        # exactly to zero at the inner and outer limits of the reachable shell.
        area4 = math.sqrt((far+reach)*(far-reach)*(reach+near)*(reach-near))
        if reach == 0:
            # Equal links folded onto the shoulder. The pole alone locates the elbow.
            upper = _unit(hint) if math.hypot(*hint) else self.upper
            normal = _normal(upper, ZERO, self.rest_normal)
        else:
            ray = _unit(goal) if distance else self.rest_ray
            normal = _normal(ray, hint, self.rest_normal)
            toward = _cross(normal, ray)
            # Sphere intersection, factored to avoid cancellation for short reaches.
            cos_a, sin_a = _unit((reach*reach + (a-b)*(a+b), area4))
            upper = tuple(cos_a*x + sin_a*y for x, y in zip(ray, toward))

        # The relative rotation at the elbow stays on its original hinge axis.
        bend = math.atan2(area4, reach*reach-a*a-b*b)
        return (error, _align(self.upper, upper, self.rest_normal, normal),
                _axis_angle(self.rest_normal, self.rest_bend-bend))


def bind(joints, effector, duration, unit, line, target, pole, *, ease="smooth",
         unreachable="error", axes=None, limits=None, target_joint=None):
    """Resolve tip -> elbow -> shoulder and cache the unposed linkage."""
    if unreachable not in ("error", "clamp"):
        raise ValueError('IK unreachable must be "error" or "clamp"')
    tip = joints[effector]
    mid = joints.get(tip.parent)
    root = joints.get(mid.parent) if mid else None
    if not root:
        raise ValueError(f"IK for {effector} needs a parent and grandparent")
    ancestors = [root]
    while ancestors[-1].parent:
        ancestors.append(joints[ancestors[-1].parent])
    scale = METRES[unit]
    pole = _point(pole, scale)
    tracks = _tracks(target, duration, scale, line, ease)
    times = sorted([k[0] for k in tracks[0].keys] + list(tracks[0].extrema()))
    if len({pack("<f", t) for t in times}) < len(times):
        raise ValueError("IK keys or spring peaks collide at glTF float32 precision")

    u, v = _sub(mid.pivot, root.pivot), _sub(tip.pivot, mid.pivot)
    lengths = math.hypot(*u), math.hypot(*v)
    if min(lengths) < 1e-12:
        raise ValueError(f"IK chain for {effector} has a zero-length link")
    ray = _sub(tip.pivot, root.pivot)
    upper, lower = _unit(u), _unit(v)
    normal = _normal(upper, _sub(pole, root.pivot), ZERO)
    cross = _cross(lower, upper)
    if math.hypot(*cross) > 1e-10:
        normal = _unit(cross)
    hinges = None
    if axes is not None:
        axes = tuple(_axis(v) for v in _pair(axes, "axes"))
        if limits is None:
            limits = ((-180., 180.),)*2
        ranges = tuple(_limit(v) for v in _pair(limits, "limits"))
        hinges = Hinges(u, v, axes, ranges)
    elif limits is not None:
        raise ValueError("IK angle limits require axes=(shoulder_axis, elbow_axis)")
    targets = []
    if target_joint is not None:
        if not isinstance(target_joint, str) or target_joint not in joints:
            raise ValueError(f"unknown IK target_joint {target_joint!r}")
        targets.append(joints[target_joint])
        while targets[-1].parent:
            targets.append(joints[targets[-1].parent])
    return Chain(root.name, mid.name, tip.name, line, unit, unreachable, pole, times, tracks,
                 ancestors[::-1], lengths, upper, _unit(ray) if math.hypot(*ray) else upper,
                 normal, math.atan2(math.hypot(*cross), _dot(upper, lower)), hinges, targets[::-1])


def _sampler(doc, data, sampler, rotation):
    """Read Motiva's packed float32 samplers, including reduced clocks."""
    def read(index):
        accessor = doc["accessors"][index]
        view = doc["bufferViews"][accessor["bufferView"]]
        offset = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
        width = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}[accessor["type"]]
        row = Struct(f"<{width}f")
        return list(row.iter_unpack(memoryview(data)[offset:offset+row.size*accessor["count"]]))

    times = [t for t, in read(sampler["input"])]
    values = read(sampler["output"])
    if rotation:
        values = [_unit(q) for q in values]

    def sample(time):
        i = bisect_right(times, time)
        if not i:
            return values[0]
        if i == len(times):
            return values[-1]
        t = (time-times[i-1]) / (times[i]-times[i-1])
        a, b = values[i-1], values[i]
        if not rotation:
            return _add(_scale(a, 1-t), _scale(b, t))
        # glTF LINEAR rotation means shortest-arc spherical interpolation.
        dot = _dot(a, b)
        if dot < 0:
            b = _scale(b, -1.)
        angle = math.acos(min(1., abs(dot)))
        if angle < 1e-8:
            return _unit(_add(_scale(a, 1-t), _scale(b, t)))
        return _unit(_add(_scale(a, math.sin((1-t)*angle)), _scale(b, math.sin(t*angle))))

    return sample


def playback(doc, data, animation):
    """Evaluate actual glTF joint nodes, including static ancestors, in metres."""
    nodes = doc["nodes"]
    joints = {n["extras"]["motiva_joint"]: i for i, n in enumerate(nodes)
              if isinstance(n.get("extras"), dict) and "motiva_joint" in n["extras"]}
    parents = {child: i for i, node in enumerate(nodes) for child in node.get("children", ())}
    channels = {}
    for channel in animation["channels"]:
        target = channel["target"]
        sampler = animation["samplers"][channel["sampler"]]
        channels[target["node"], target["path"]] = _sampler(
            doc, data, sampler, target["path"] == "rotation")

    def pose(name, time):
        i = joints[name]
        point, orientation = ZERO, IDENTITY
        while i is not None:
            move = channels.get((i, "translation"))
            rotation = channels.get((i, "rotation"))
            translation = move(time) if move else nodes[i].get("translation", ZERO)
            q = rotation(time) if rotation else nodes[i].get("rotation", IDENTITY)
            point = _add(translation, rotate(q, point))
            orientation = multiply(q, orientation)
            i = parents.get(i)
        x, y, z = point
        a, b, c, w = orientation
        return (x, -z, y), (a, -c, b, w)

    return pose


def measure(program, glb, hz=120):
    """Measure exported world-space reach against the original target at fixed Hz."""
    if not any(take.chains for take in program.takes.values()):
        return []
    if type(hz) is not int or not 1 <= hz <= 1000:
        raise ValueError("IK measurement requires an integer frequency between 1 and 1000 Hz")
    doc, data = unpack(glb)
    clips = {animation["name"]: animation for animation in doc["animations"]}
    results = []
    for take in program.takes.values():
        if not take.chains:
            continue
        pose = playback(doc, data, clips[take.name])
        count = math.ceil(take.duration*hz)+1
        for chain in take.chains:
            maximum, worst = -1., 0.
            for i in range(count):
                t = min(i/hz, take.duration)
                # A target joint is FK-only. Evaluate its authored world position
                # independently of the quantized motion on the exported target.
                fk = {j.name: take._forward(j.name, t) for j in chain.target_path}
                goal = chain.target_at(t, fk)
                distance = math.dist(pose(chain.tip, t)[0], goal)
                if distance > maximum:
                    maximum, worst = distance, t
            results.append({"clip": take.name, "tip": chain.tip, "hz": hz, "samples": count,
                            "units": program.unit, "max_error": maximum/METRES[program.unit],
                            "worst_time": worst, "worst_frame": round(worst*take.fps, 9)})
    return results

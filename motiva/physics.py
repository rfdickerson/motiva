"""Deterministic contact and secondary motion baked to ordinary glTF channels."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
import math
from struct import pack

from .syntax import number

_ZERO = (0., 0., 0.)
_UP = (0., 0., 1.)
_AXES = ((1., 0., 0.), (0., 1., 0.), _UP)


def _vec(value, label):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError(f"{label} must be a vector (x, y, z)")
    return tuple(map(number, value))


def _unit(value, label):
    v = _vec(value, label)
    length = math.hypot(*v)
    if not length:
        raise ValueError(f"{label} must be nonzero")
    return tuple(x / length for x in v)


def _dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def _add(a, b, scale=1.):
    return tuple(x + scale*y for x, y in zip(a, b))


def _scale(a, factor):
    return tuple(x*factor for x in a)


def _support(collider, normal):
    """Signed extent below the pivot, in scene units along -normal.

    Rotation about the plane normal leaves this support distance invariant.
    The lowest projected vertex supports the entire convex hull.
    """
    if collider is None:
        return 0.
    if isinstance(collider, (list, tuple)) and len(collider) == 2:
        shape, params = collider
        if shape == "sphere":
            radius = number(params)
            if radius <= 0:
                raise ValueError("collider sphere radius must be positive")
            return radius
        if shape == "box":
            sides = _vec(params, "box dimensions")
            if min(sides) <= 0:
                raise ValueError("collider box dimensions must be positive")
            return .5 * sum(abs(v)*d for v, d in zip(normal, sides))
        if shape == "hull":
            if not isinstance(params, (tuple, list)) or not 1 <= len(params) <= 256:
                raise ValueError("collider hull requires 1–256 pivot-relative points")
            return -min(_dot(_vec(p, "hull point"), normal) for p in params)
    raise ValueError('expected collider=("sphere", radius), ("box", (w,d,h)) or ("hull", [points])')


@dataclass(frozen=True)
class _Span:
    """Constant acceleration and axial spin between events, in world metres."""
    t: float
    offset: tuple
    velocity: tuple
    accel: tuple
    angle: float
    spin: float

    def translation(self, time):
        dt = time - self.t
        return _add(self.offset, _add(self.velocity, self.accel, .5*dt), dt)

    def rotation(self, time):
        return self.angle + (time - self.t)*self.spin


class _Channel:
    verb = "ballistic"

    def __init__(self, spans, component, normal, line, times):
        self.kind = "rot" if component is None else "move"
        self.axis = normal if component is None else _AXES[component]
        self.line = line
        self._spans, self._component = spans, component
        self.keys = [(t, self.value(t), "linear") for t in times]

    def value(self, time):
        i = bisect_right(self._spans, time, key=lambda span: span.t)
        if not i:
            return 0.
        span = self._spans[i-1]
        if self._component is None:
            return span.rotation(time)
        return span.translation(time)[self._component]

    def extrema(self):
        # Peaks are explicit knots, as are changes of acceleration and impacts.
        return ()


def _slide(spans, knots, t, end, offset, angle, v, downhill, drag):
    """Coulomb sliding on the surface after normal rebounds cease.

    Motion along the fall line is analytic. For a cross-slope slide the
    friction direction turns with velocity. A fixed 240 Hz implicit friction
    impulse follows that turn without introducing a dependence on clip fps.
    """
    slope = math.hypot(*downhill)
    while t < end:
        speed = math.hypot(*v)
        if not speed:
            accel = _scale(downhill, 1 - drag/slope) if slope > drag else _ZERO
            spans.append(_Span(t, offset, v, accel, angle, 0.))
            return
        unit = _scale(v, 1/speed)
        along = _dot(downhill, unit)
        if not drag or math.hypot(*_add(downhill, unit, -along)) <= 1e-10:
            # Stop exactly at zero velocity, even on an uphill launch.
            accel = _add(downhill, unit, -drag)
            slide = _Span(t, offset, v, accel, angle, 0.)
            spans.append(slide)
            if not drag or drag <= along or t + speed/(drag-along) >= end:
                return
            t += speed/(drag-along)
            knots.add(t)
            offset, v = slide.translation(t), _ZERO
            continue
        dt = min(end-t, 1/240)
        free = _add(v, downhill, dt)
        magnitude = math.hypot(*free)
        if magnitude <= drag*dt:
            # The friction cone contains the remaining impulse. Split the
            # last step at the root of |v + a dt| = drag dt.
            root = math.sqrt(max(0., along*along + drag*drag - slope*slope))
            dt = min(dt, speed / (root-along))
            next_v = _ZERO
            knots.add(t+dt)
        else:
            next_v = _scale(free, 1 - drag*dt/magnitude)
        accel = _scale(_add(next_v, v, -1), 1/dt)
        slide = _Span(t, offset, v, accel, angle, 0.)
        spans.append(slide)
        t += dt
        offset, v = slide.translation(t), next_v


def expand_ballistic(call, duration, joint, scale):
    """Lower one root body to translation, spin and timed contact events."""
    return _flight(call.line, duration, joint, scale, *call.args, **call.kwargs)


def _flight(line, duration, joint, scale, /, velocity=_ZERO, *, floor=0,
            gravity=9.81, restitution=.45, friction=.3, spin=0, start=0, settle=.15,
            normal=_UP, collider=None):
    v = _scale(_vec(velocity, "ballistic velocity"), scale)
    floor, spin, start = number(floor)*scale, number(spin), number(start)
    gravity, restitution, friction, settle = map(number, (gravity, restitution, friction, settle))
    if gravity <= 0 or settle <= 0:
        raise ValueError("gravity and settle must be positive in m/s² and m/s respectively")
    if not 0 <= restitution <= 1 or friction < 0:
        raise ValueError("restitution must be in [0,1] and friction nonnegative")
    if not 0 <= start < duration:
        raise ValueError("ballistic start must be inside the clip, before its end")

    n = _unit(normal, "surface normal")
    g = gravity * n[2]
    if g <= 0:
        raise ValueError("surface normal must point upward (positive Z)")
    gravity_world = (0., 0., -gravity)
    downhill = _add(gravity_world, n, g)
    drag = friction*g
    level = floor*n[2] + _support(collider, n)*scale - _dot(joint.pivot, n)
    # Permit float32 rounding at the authored rest pose.
    tolerance = max(1e-8, abs(floor)*1e-7)
    if level > tolerance:
        raise ValueError("ballistic collider starts below the floor, check pivot, shape and units")
    if abs(level) <= tolerance:
        level = 0.

    yaw = bool(spin)
    t, offset, angle = start, _ZERO, 0.
    spans, markers, knots = [], [], {start, duration}
    gap = -level
    normal_speed = _dot(n, v)
    # An exactly tangential launch can acquire a tiny normal component
    # when the plane normal is normalized. Do not emit a spurious impact.
    if gap == 0 and abs(normal_speed) <= 8*math.ulp(math.hypot(*v)):
        v = _add(v, n, -normal_speed)
        normal_speed = 0.
    while t < duration:
        if gap == 0 and normal_speed == 0:
            _slide(spans, knots, t, duration, offset, angle, v, downhill, drag)
            break

        flight = _Span(t, offset, v, gravity_world, angle, spin)
        # Solve gap + v*t - g*t²/2 = 0 along the normal. Rationalize
        # downward launches to avoid cancellation for tiny clearances.
        incoming = math.hypot(normal_speed, math.sqrt(2*g*gap))
        dt = ((normal_speed + incoming)/g if normal_speed >= 0
              else 2*gap/(incoming - normal_speed))
        if dt > 0:
            spans.append(flight)
        if normal_speed > 0 and t + normal_speed/g < duration:
            knots.add(t + normal_speed/g)
        if t + dt > duration:
            break
        t += dt
        knots.add(t)
        offset, angle = flight.translation(t), flight.rotation(t)
        offset = _add(offset, n, level - _dot(n, offset))
        gap = 0.
        normal_speed = incoming * restitution
        if normal_speed < settle:
            normal_speed = 0.
        # Coulomb tangential impulse, clamped to prevent reversal.
        impact_v = _add(v, gravity_world, dt)
        tangent = _add(impact_v, n, -_dot(impact_v, n))
        speed = math.hypot(*tangent)
        after = max(0., speed - friction*(incoming + normal_speed))
        tangent = _scale(tangent, after/speed) if after else _ZERO
        v = _add(tangent, n, normal_speed)
        spin = spin * restitution if normal_speed else 0.
        if len(markers) >= 256:
            raise ValueError("ballistic exceeds 256 impacts, increase settle or reduce restitution")
        resting = not normal_speed and not after and math.hypot(*downhill) <= drag
        markers.append({"name": f"{joint.name}-impact-{len(markers)+1}",
                        "time": t, "speed_m_s": incoming, "settled": resting})
        if t == duration:
            spans.append(_Span(t, offset, _ZERO, _ZERO, angle, 0.))

    times = sorted(knots)
    components = [i for i in range(3) if i == 2 or any(
        s.offset[i] or s.velocity[i] or s.accel[i] for s in spans)]
    if yaw:
        components.append(None)
    return [_Channel(spans, i, n, line, times) for i in components], markers


@dataclass(frozen=True)
class _Oscillator:
    """Free motion between changes in base velocity. Angles are in degrees."""
    omega: float
    decay: float
    damped: float

    def advance(self, x, v, dt):
        factor = math.exp(-self.decay*dt)
        cosine = math.cos(self.damped*dt)
        sine = math.sin(self.damped*dt) / self.damped if self.damped else dt
        return (factor*(x*cosine + (v + self.decay*x)*sine),
                factor*(v*cosine - (self.omega**2*x + self.decay*v)*sine))

    def peaks(self, x, v, length):
        # Roots of the velocity, including the critically damped limit.
        b = self.omega**2*x + self.decay*v
        if not self.damped:
            if b and 0 < v/b < length:
                yield v/b
            return
        phase = math.atan2(v*self.damped, b) % math.pi
        dt = (phase or math.pi) / self.damped
        while dt < length:
            yield dt
            dt += math.pi / self.damped


class _Secondary:
    kind = "rot"
    verb = "secondary"

    def __init__(self, axis, line, spring, states, knots):
        self.axis, self.line = axis, line
        self._spring, self._states = spring, states
        self.keys = [(t, self.value(t), "linear") for t in knots]

    def extrema(self):
        return ()

    def value(self, time):
        i = bisect_right(self._states, time, key=lambda state: state[0])
        if not i:
            return 0.
        start, x, v, equilibrium = self._states[i-1]
        return equilibrium + self._spring.advance(x, v, time-start)[0]


def expand_secondary(call, duration, joint, curves):
    return _secondary(call.line, duration, joint, curves, *call.args, **call.kwargs)


def _secondary(line, duration, joint, curves, /, axis, *, source_axis=None,
               frequency=3, damping=.27, gain=1):
    axis = _unit(axis, "secondary axis")
    source = axis if source_axis is None else _unit(source_axis, "source axis")
    frequency, damping, gain = map(number, (frequency, damping, gain))
    if not .01 <= frequency <= 30 or not 0 < damping <= 1:
        raise ValueError("secondary frequency must be .01–30 Hz and damping in (0,1]")
    parent = [(c, _dot(c.axis, source)) for c in curves.get(joint.parent, ())
              if c.kind == "rot" and abs(_dot(c.axis, source)) > 1e-12]
    if not parent:
        raise ValueError("secondary needs a parent rotation along source_axis before this motion")

    # The parent is a scalar driver projected onto the authored axis. Each
    # linear interval is exact. Resolve changing eases on an fps-independent
    # clock that also contains all parent knots and spring peaks.
    authored = {0., duration}
    for curve, _ in parent:
        authored.update(k[0] for k in curve.keys)
        authored.update(curve.extrema())
    nonlinear = any(c.verb == "secondary" or any(k[2] != "linear" for k in c.keys)
                    for c, _ in parent)
    ticks = sorted(authored)
    times = [ticks[0]]
    for a, b in zip(ticks, ticks[1:]):
        steps = math.ceil((b-a)*240) if nonlinear else 1
        times.extend(a + (b-a)*i/steps for i in range(1, steps))
        times.append(b)
    if len(parent)*len(times) > 1_000_000:
        raise ValueError("secondary driver too complex, shorten the clip or simplify the parent")

    def motion(time):
        return sum(c.value(time)*weight for c, weight in parent)

    omega = math.tau*frequency
    spring = _Oscillator(omega, omega*damping, omega*math.sqrt(1-damping**2))
    states, knots = [], set()
    x = v = last_speed = 0.
    left = motion(0.)
    for a, b in zip(times, times[1:]):
        # Fit constant base acceleration through both ends and the midpoint.
        # The resulting forced oscillator is free about a shifted equilibrium.
        dt = b-a
        right = motion(b)
        speed = (right-left)/dt
        accel = 4*((right+left) - 2*motion((a+b)/2))/dt**2 if nonlinear else 0.
        equilibrium = -gain*accel/omega**2
        left = right
        # Preserve the tip's absolute angular velocity across a base impulse.
        incoming = v
        v -= (speed - .5*accel*dt - last_speed)*gain
        last_speed = speed + .5*accel*dt
        if incoming*v < 0:
            knots.add(a)
        states.append((a, x-equilibrium, v, equilibrium))
        if abs(x-equilibrium) + abs(v)/omega > 1e-9:
            knots.update(a + peak for peak in spring.peaks(x-equilibrium, v, dt))
        x, v = spring.advance(x-equilibrium, v, dt)
        x += equilibrium
    peaks = {pack("<f", t): t for t in sorted(knots)}
    peaks.update((pack("<f", t), t) for t in sorted(authored))
    return _Secondary(axis, line, spring, states, sorted(peaks.values()))

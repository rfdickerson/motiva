"""Continuous motion in Sculta's Z-up frame. Only the writer crosses into glTF space."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field
import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .ik import Chain
from struct import pack, unpack

from .glb import Clip, Joint
from .dynamics import Spring, easing

METRES = {"m": 1., "mm": .001, "cm": .01, "in": .0254, "ft": .3048}
MAX_SAMPLES = 120_000
XYZ = tuple[float, float, float]
Quat = tuple[float, float, float, float]
IDENTITY = (0., 0., 0., 1.)
ZERO = (0., 0., 0.)


def multiply(a: Quat, b: Quat) -> Quat:
    x, y, z, w = a
    i, j, k, r = b
    return (w*i + x*r + y*k - z*j, w*j - x*k + y*r + z*i,
            w*k + x*j - y*i + z*r, w*r - x*i - y*j - z*k)


def rotate(q: Quat, v: XYZ) -> XYZ:
    x, y, z, w = q
    return multiply(multiply(q, (*v, 0)), (-x, -y, -z, w))[:3]


@dataclass
class Curve:
    kind: str
    axis: XYZ
    keys: list[tuple[float, float, str | Spring]]
    line: int
    verb: str
    blend: str = "pipe"

    def extrema(self):
        for (a, _, mode), (b, _, _) in zip(self.keys, self.keys[1:]):
            if isinstance(mode, Spring):
                for u in mode.extrema():
                    yield a + (b-a)*u

    def value(self, time: float) -> float:
        i = bisect_right(self.keys, time, key=lambda k: k[0])
        if i == 0:
            return self.keys[0][1]
        start, a, ease = self.keys[i - 1]
        if i == len(self.keys):
            return a
        end, b, _ = self.keys[i]
        return a + (b - a) * easing(ease)((time - start) / (end - start))


@dataclass
class Take:
    name: str
    duration: float
    fps: int
    loop: bool
    line: int
    curves: dict[str, list[Curve]] = field(default_factory=dict)
    markers: list[dict] = field(default_factory=list)

    chains: list[Chain] = field(default_factory=list)
    ballistic: set[str] = field(default_factory=set)
    ik_errors: dict[str, float] = field(default_factory=dict)

    def solve(self, time, *, baking=False):
        """Evaluate FK first, then solve constraints in ancestor order."""
        deltas = {name: self._forward(name, time) for name in self.curves}
        residuals = {chain.tip: chain.apply(time, deltas, baking=baking) for chain in self.chains}
        return deltas, residuals

    def delta(self, joint: str, time: float) -> tuple[XYZ, Quat]:
        if self.chains:
            return self.solve(time)[0].get(joint, (ZERO, IDENTITY))
        return self._forward(joint, time)

    def _forward(self, joint: str, time: float) -> tuple[XYZ, Quat]:
        pos, rot = ZERO, IDENTITY
        for curve in self.curves.get(joint, ()):
            value = curve.value(time)
            if curve.kind == "rot":
                angle = math.radians(value) / 2
                q = (*(v * math.sin(angle) for v in curve.axis), math.cos(angle))
                rot = multiply(q, rot)
            else:
                pos = tuple(a + b * value for a, b in zip(pos, curve.axis))
        return pos, rot

    def sample(self, joints: list[Joint], time: float, unit: str) -> dict:
        """World pivot pose includes all ancestors, never the selected mesh's local TRS."""
        if not 0 <= time <= self.duration:
            raise ValueError(f"{self.name}: expected time between 0 and {self.duration} s")
        world, pose = {}, {}
        deltas, residuals = self.solve(time)
        for joint in joints:  # declared parent first
            pos, q = deltas.get(joint.name, (ZERO, IDENTITY))
            origin, parent_q, rest = world.get(joint.parent, (ZERO, IDENTITY, ZERO))
            offset = tuple(a + b - c for a, b, c in zip(joint.pivot, pos, rest))
            pivot = tuple(a + b for a, b in zip(origin, rotate(parent_q, offset)))
            orientation = multiply(parent_q, q)
            world[joint.name] = pivot, orientation, joint.pivot
            pose[joint.name] = {
                "pivot": [round(v / METRES[unit], 7) for v in pivot],
                "rotation_xyzw": [round(v, 8) for v in orientation],
            }
        result = {"clip": self.name, "time": time, "units": unit, "world": pose}
        if self.chains:
            result["ik"] = {
                c.tip: {"target": [v / METRES[unit] for v in c.target_at(time, deltas)],
                        "error": residuals[c.tip] / METRES[unit]}
                for c in self.chains
            }
        return result

    def times(self) -> list[float]:
        # Include every authored key, even between frames. glTF times are float32.
        def f32(t):
            return unpack("<f", pack("<f", t))[0]

        curves = [c for group in self.curves.values() for c in group]
        grid = {f32(i / self.fps): i / self.fps
                for i in range(math.ceil(self.duration * self.fps))}
        for curve in curves:
            points = [k[0] for k in curve.keys]
            points.extend(curve.extrema())
            ticks = {f32(t): t for t in points}
            if len(ticks) != len(points):
                raise ValueError(f"line {curve.line}: keys or spring peaks collide at glTF float32 precision")
            grid.update(ticks)
        for chain in self.chains:
            grid.update((f32(t), t) for t in chain.times)
        grid[f32(self.duration)] = self.duration
        ordered = sorted(grid.values())
        budget = MAX_SAMPLES // max(1, len(curves) + 2*len(self.chains))
        if len(ordered) > budget:
            raise ValueError(f"{self.name}: reduce duration, fps or channel count")

        # Never let shortest-path quaternion interpolation lose a fast turn.
        # Each scalar ease is monotone within this interval. Split until even
        # the sum of all component rotations of each joint is at most 120°.
        rotations = [[c for c in group if c.kind == "rot"] for group in self.curves.values()]
        result = [0.]

        def add_interval(a, b):
            if len(result) >= budget:
                raise ValueError(f"{self.name}: too many samples, reduce motion or fps")
            if any(sum(abs(c.value(b) - c.value(a)) for c in group) > 120 for group in rotations):
                mid = (a + b) / 2
                if not f32(a) < f32(mid) < f32(b):
                    raise ValueError(f"{self.name}: rotation too fast for glTF time precision")
                add_interval(a, mid)
                add_interval(mid, b)
            elif f32(b) > f32(result[-1]):
                result.append(b)
        for a, b in zip(ordered, ordered[1:]):
            add_interval(a, b)
        return result

    def bake(self) -> Clip:
        if not self.curves and not self.chains:
            raise ValueError(f"line {self.line}: clip {self.name!r} needs a motion channel")
        driven = set()
        self.chains.sort(key=lambda c: c.depth)
        for c in self.chains:
            c.validate(self.curves, self.chains)
            if driven.intersection((c.root, c.mid)):
                raise ValueError(f"line {c.line}: another IK chain already controls {c.root} or {c.mid}")
            if self.ballistic.intersection((c.root, c.mid, c.tip)):
                raise ValueError(f"line {c.line}: cannot drive a ballistic joint with IK")
            driven.update((c.root, c.mid))
        times = self.times()
        tracks = {}
        self.ik_errors.clear()
        for time in times:
            deltas, residuals = self.solve(time, baking=True)
            for name, error in residuals.items():
                self.ik_errors[name] = max(self.ik_errors.get(name, 0.), error)
            for name, delta in deltas.items():
                tracks.setdefault(name, []).append(delta)
        for c in self.chains:
            c.finish(self.fps)
        if self.loop:
            for name, track in tracks.items():
                (a, p), (b, q) = track[0], track[-1]
                if math.dist(a, b) > 1e-7 or abs(sum(x*y for x, y in zip(p, q))) < 1 - 1e-10:
                    raise ValueError(f"line {self.line}: loop {self.name!r} does not close on {name!r} "
                                     "(match the first and last poses or set loop=False)")
        extras = {"loop": self.loop, "fps": self.fps,
                  "markers": sorted(self.markers, key=lambda m: m["time"])}
        return Clip(self.name, times, tracks, extras)

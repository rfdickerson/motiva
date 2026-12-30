"""Timing laws shared by mechanisms and manually keyed motion."""
from dataclasses import dataclass
import math


def ease_in(t):
    return t*t


def ease_out(t):
    return t*(2-t)


def smooth(t):
    return t*t*(3-2*t)


EASES = {
    "linear": lambda t: t,
    "ease_in": ease_in,
    "ease_out": ease_out,
    "ease_in_out": smooth,
    "smoother": lambda t: t**3 * (t * (6*t - 15) + 10),
    "sine": lambda t: (1 - math.cos(math.pi*t)) / 2,
    "in": ease_in, "out": ease_out, "smooth": smooth,
}


@dataclass(frozen=True)
class Spring:
    """Normalized underdamped step response, zero velocity at both endpoints."""
    cycles: int = 2
    damping: float = 7

    def __post_init__(self):
        if type(self.cycles) not in (float, int) or not 1 <= self.cycles <= 12 or self.cycles % 1:
            raise ValueError("spring cycles must be an integer 1–12")
        if type(self.damping) not in (float, int) or not 1 <= self.damping <= 40:
            raise ValueError("spring damping must be 1–40")

    def __call__(self, t):
        w, a = math.tau * self.cycles, self.damping
        transient = math.exp(-a*t) * (math.cos(w*t) + a/w * math.sin(w*t))
        return (1 - transient) / (1 - math.exp(-a))

    def extrema(self):
        # The derivative is a positive multiple of exp(-a*t)*sin(w*t).
        return [i / (2*self.cycles) for i in range(1, 2*int(self.cycles))]


def easing(value):
    if isinstance(value, Spring):
        return value
    if isinstance(value, str) and value in EASES:
        return EASES[value]
    raise ValueError("expected spring(...) or ease in " + ", ".join(EASES))

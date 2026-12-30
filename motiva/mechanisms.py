"""Lower mechanical motion verbs into keyed scalar channels."""
from .syntax import number


def expand(call, duration, emit):
    def interval(start, end):
        a = number(start)
        b = duration if end is None else number(end)
        if not 0 <= a < b <= duration:
            raise ValueError(f"expected 0 <= start < end <= {duration}")
        return a, b

    def travel(kind, axis, amount, start, end, ease):
        a, b = interval(start, end)
        emit(kind, axis, [(a, 0), (b, number(amount))], ease=ease)

    def hinge(axis, angle, *, start=0, end=None, ease="smooth"):
        travel("rot", axis, angle, start, end, ease)

    def slide(axis, distance, *, start=0, end=None, ease="smooth"):
        travel("move", axis, distance, start, end, ease)

    def turns_track(turns, start, end):
        if isinstance(turns, list):
            if start != 0 or end is not None:
                raise ValueError("turns keys already specify the time span")
            return turns
        a, b = interval(start, end)
        return [(a, 0), (b, number(turns))]

    def spin(axis, turns=1, *, start=0, end=None, ease="linear"):
        emit("rot", axis, turns_track(turns, start, end), ease=ease, gain=360)

    def screw(axis, turns, pitch, *, start=0, end=None, ease="smooth"):
        if not number(pitch):
            raise ValueError("pitch must be nonzero, use spin for pure rotation")
        keys = turns_track(turns, start, end)
        emit("rot", axis, keys, ease=ease, gain=360)
        emit("move", axis, keys, ease=ease, gain=pitch)

    def piston(axis, stroke, *, start=0, end=None, cycles=1, dwell=0,
               ease="sine", return_ease=None, extend=.5):
        a, b = interval(start, end)
        cycles, stroke, dwell, extend = map(number, (cycles, stroke, dwell, extend))
        if not cycles.is_integer() or not 1 <= cycles <= 1000:
            raise ValueError("piston cycles must be an integer 1–1000")
        period = (b - a) / cycles
        if not 0 <= dwell < period or not 0 < extend < 1:
            raise ValueError("dwell must fit one cycle and extend must be a fraction in (0,1)")
        back = ease if return_ease is None else return_ease
        keys = []
        for i in range(int(cycles)):
            t = a + i*period
            peak = t + (period - dwell)*extend
            keys.append((t, 0, ease))
            keys.append((peak, stroke, "linear" if dwell else back))
            if dwell:
                keys.append((peak + dwell, stroke, back))
        emit("move", axis, [*keys, (b, 0)], ease=ease)

    verbs = {"spin": spin, "screw": screw, "piston": piston, "hinge": hinge, "slide": slide}
    if call.name not in verbs:
        raise ValueError(f"unknown motion {call.name!r}, expected rot, move, ik, ballistic, secondary, " + ", ".join(verbs))
    verbs[call.name](*call.args, **call.kwargs)

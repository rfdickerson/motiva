"""Check actual encoded payloads and generate an engine-neutral event manifest."""
from .glb import metrics


def event_manifest(program):
    return {
        "schema": "motiva.events/1",
        "time_unit": "s",
        "clips": [{"name": clip.name, "duration": program.takes[clip.name].duration,
                   "loop": clip.extras["loop"], "markers": clip.extras["markers"]}
                  for clip in program.clips],
    }


def delivery_report(program, glb, budgets=None):
    game = metrics(glb)
    sizes = {item["name"]: item["animation_bytes"] for item in game["clips"]}
    for name, limit in (budgets or {}).items():
        if name not in sizes:
            raise ValueError(f"no clip {name!r} for byte budget")
        if type(limit) is not int or limit < 1:
            raise ValueError("clip budgets must be positive integer byte counts")
        if sizes[name] > limit:
            raise ValueError(f"BUDGET_EXCEEDED: {name} uses {sizes[name]} animation bytes, limit {limit}")
    result = {"game": game}
    if budgets:
        result["budgets"] = budgets
    if any(t.chains for t in program.takes.values()):
        from .ik import measure
        result["ik_playback"] = measure(program, glb, hz=120)
    return result

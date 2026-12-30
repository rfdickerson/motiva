"""Build the release corpus and enforce budgets on the encoded GLBs."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from motiva.delivery import delivery_report, event_manifest
from motiva.glb import Scene
from motiva.language import Program
from motiva.session import read_model, read_motion

MODELS = {"reach": "rook", "soft": "drop", "hard": "drop",
          "constrained": "rook", "antenna": "rook", "sequence": "bench"}
DEST = ROOT / "build/check"


def build(name, budget):
    model = MODELS.get(name, name)
    source = (ROOT / "assets" / f"{model}.glb" if model in ("rook", "keeper", "crawler")
              else ROOT / "examples" / f"{model}.sculta")
    folder = "docs/demos" if name in ("soft", "hard") else "examples"
    code = read_motion(ROOT / folder / f"{name}.motiva")
    program = Program(Scene(read_model(source)), code)
    if set(program.takes) != set(budget):
        raise ValueError(f"{name}: each clip needs a budget")
    output = {}
    for mode in ("dense", "game"):
        dest = DEST / mode
        dest.mkdir(parents=True, exist_ok=True)
        payload = program.export(optimize=mode == "game")
        info = delivery_report(program, payload, budget if mode == "game" else None)
        for item in info.get("ik_playback", []):
            if item["units"] != "m" or item["max_error"] > .001:
                raise ValueError(f"{name}: exceeds 1 mm at 120 Hz: {item}")
        (dest / f"{name}.glb").write_bytes(payload)
        (dest / f"{name}.events.json").write_text(
            json.dumps(event_manifest(program), indent=2) + "\n", encoding="utf-8")
        output[mode] = info
    print(name, output["dense"]["game"]["animation_bytes"], "->",
          output["game"]["game"]["animation_bytes"], "bytes", flush=True)
    return output


if __name__ == "__main__":
    budgets = json.loads((ROOT / "examples/budgets.json").read_text(encoding="utf-8"))
    report = {name: build(name, limits) for name, limits in budgets.items()}
    (DEST / "metrics.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

"""Verify Motiva 1 grammar examples, MCP inputs and serialized delivery formats."""
import argparse
import json
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory

from jsonschema import Draft202012Validator as Validator

ROOT = Path(__file__).resolve().parents[1]
CONTRACTS = ROOT / "contracts"
sys.path.insert(0, str(ROOT))
from motiva.glb import metrics, unpack
from motiva.server import handle
from motiva.session import Session


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def request(session, method, **params):
    wire = handle(session, {"jsonrpc": "2.0", "method": method, "id": 1, "params": params})
    return json.loads(json.dumps(wire, allow_nan=False))["result"]


def tool(session, name, **arguments):
    result = request(session, "tools/call", name=name, arguments=arguments)
    text = result["content"][0]["text"]
    require(not result["isError"], f"{name} failed: {text[:500]}")
    require(json.loads(text) == result["structuredContent"], f"{name} text differs from structuredContent")
    return result["structuredContent"]


def schemas():
    validators, definitions = {}, {}
    for name in ("events", "export", "report"):
        schema = load(CONTRACTS / f"{name}.schema.json")
        Validator.check_schema(schema)
        validators[name] = Validator(schema)
        # Copies let downstream applications validate each schema offline.
        for key in ("marker", "game", "encodedClip", "playback"):
            if key in schema["$defs"]:
                value = schema["$defs"][key]
                require(definitions.setdefault(key, value) == value, f"Inconsistent definition {key}")
    return validators


def check_tools(update):
    path = CONTRACTS / "mcp-tools.json"
    tools = request(Session(), "tools/list")["tools"]
    live = {t["name"]: t["inputSchema"] for t in tools}
    require(len(live) == len(tools), "Duplicate tool name in MCP tools/list")
    for schema in live.values():
        Validator.check_schema(schema)
    if update:
        path.write_text(json.dumps(live, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
                        encoding="utf-8")
    expected = load(path)
    changed = [name for name in sorted(set(expected) | set(live)) if expected.get(name) != live.get(name)]
    require(not changed, f"MCP tool input schema changes need review: {', '.join(changed)}")
    print(f"{len(live)} MCP tool input schemas match {path.name}")


def check_example(validators, model, motion, expected):
    with TemporaryDirectory(prefix="motiva-contract-") as tmp:
        root = Path(tmp)
        shutil.copyfile(model, root / model.name)
        shutil.copyfile(motion, root / motion.name)
        session = Session(root)
        state = tool(session, "eval", source=model.name, motion_file=motion.name)
        validators["report"].validate(state)
        require([c["name"] for c in state["clips"]] == expected, f"Unexpected clips in {motion.name}")
        has_ik = any(c["ik"] for c in state["clips"])
        require(has_ik == (motion.stem in ("reach", "constrained")), f"Unexpected IK in {motion.name}")
        budgets = {name: 1_000_000 for name in expected}
        previous_events = None
        for mode, options in [("dense", {}), ("budgeted", {"budgets": budgets}),
                              ("optimized", {"optimize": True, "budgets": budgets})]:
            paths = [mode + ext for ext in (".glb", ".json", ".events.json")]
            exported = tool(session, "export", paths=paths, **options)
            report, events = load(root / paths[1]), load(root / paths[2])
            glb = (root / paths[0]).read_bytes()
            validators["export"].validate(exported)
            validators["report"].validate(report)
            validators["events"].validate(events)
            require(exported["paths"] == paths, "Exported paths differ from requested paths")
            require({key: report[key] for key in state} == state, "Report changed after export")
            require(events == previous_events or previous_events is None, "Delivery mode changed markers")
            previous_events = events
            require([c["name"] for c in events["clips"]] == expected, "Event clip names changed")
            doc, _ = unpack(glb)
            for event, clip, animation in zip(events["clips"], state["clips"], doc["animations"], strict=True):
                require(all(clip[key] == value for key, value in event.items()), "Manifest differs from source")
                require(animation["name"] == event["name"] and
                        animation["extras"]["markers"] == event["markers"], "Manifest differs from GLB")
            for actual in (exported, report):
                require(("game" in actual) == bool(options), "Unexpected game metric availability")
                require(("ik_playback" in actual) == (has_ik and bool(options)), "Unexpected playback metrics")
                if options:
                    require(actual["game"] == metrics(glb), "Metrics differ from written GLB")
                    require(actual["budgets"] == budgets, "Byte limits differ from submitted budgets")
            require(report.get("ik_playback") == exported.get("ik_playback"), "Playback reports differ")
        print(f"{motion.name} passed dense, budgeted and optimized exports")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--update-tools", action="store_true", help="Rewrite the MCP input schema snapshot")
    parser.add_argument("--robots", action="store_true", help="Also require and check assets/rook.glb")
    args = parser.parse_args()
    validators = schemas()
    grammar = (CONTRACTS / "grammar.ebnf").read_text(encoding="utf-8")
    keywords = set(re.findall(r'"([a-z]+)"', grammar))
    examples = [("blender", "rotor", ["cycle", "fold", "slide", "drop"]),
                ("assimp", "reach", ["trace", "stop"])]
    for exporter, stem, names in examples:
        model = ROOT / "tests" / "fixtures" / f"{exporter}.glb"
        motion = CONTRACTS / f"{stem}.motiva"
        keywords.difference_update(re.findall(r"\b([a-z]+)\s*\(", motion.read_text(encoding="utf-8")))
        check_example(validators, model, motion, names)
    require(not keywords, f"Grammar calls missing from examples: {sorted(keywords)}")
    if args.robots:
        for stem, names in [("rook", ["signal", "service"]), ("constrained", ["constrained"])]:
            check_example(validators, ROOT / "assets/rook.glb", ROOT / f"examples/{stem}.motiva", names)
    check_tools(args.update_tools)


if __name__ == "__main__":
    main()

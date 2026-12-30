"""Structured MCP authoring. Every edit becomes portable, human-readable Motiva source."""
from __future__ import annotations

import json

from .glb import Scene
from .language import Program, vector
from .rigging import auto_rig, check_binding, skeleton
from .session import read_model, State

STR = {"type": "string"}
BOOL = {"type": "boolean"}
NUMBER = {"type": "number"}
POINT = {"type": "array", "minItems": 3, "maxItems": 3, "items": NUMBER}
EASE = {**STR, "description": "linear, ease_in, ease_out, ease_in_out, smoother, smooth or sine"}
SELECT = {"oneOf": [STR, {"type": "array", "items": STR, "minItems": 1}]}
BIND = {"parts": SELECT, "exclude": SELECT,
        "pivot": {"oneOf": [POINT, {"type": "string", "enum": ["center", "base", "origin"]}]}}


def obj(properties, *required):
    return {"type": "object", "properties": properties, "required": list(required),
            "additionalProperties": False}


def array(spec, minimum=1, maximum=256):
    return {"type": "array", "items": spec, "minItems": minimum, "maxItems": maximum}


def tools(tool, source):
    dry = {"dry_run": {**BOOL, "description": "Validate and return generated motion without committing."}}
    timing = {"name": STR, "duration": NUMBER, "loop": BOOL, "fps": {"type": "integer"},
              "ease": EASE, **dry}
    targets = array(obj({"time": NUMBER, "point": POINT, "ease": EASE}, "time", "point"), 2, 16000)
    return [
        tool("create_skeleton", "Replace the rig with named rigid joints. Give parts, world pivots and parent names. Omit parts for virtual parents. Resets motion.", {
            **source, **dry, "units": STR, "joints": array(obj({"name": STR, "parent": STR, **BIND}, "name")),
        }, ["joints"]),
        tool("auto_rig", "Create an editable rigid skeleton from Sculta groups and pivots or loose GLB mesh nodes. Resets motion.", {
            **source, **dry,
        }),
        tool("define_pose", "Store a named pose. Omitted joints rest. Rotation is XYZ degrees, translation in scene units.", {
            "name": STR, **dry, "transforms": array(obj({
                "joint": STR, "rotation": POINT, "translation": POINT,
            }, "joint")),
        }, ["name", "transforms"]),
        tool("create_motion", "Append a clip using named pose keyframes or a Motiva body such as wheel | spin(y, turns=2). Use rest for identity.", {
            **timing, "code": STR, "keyframes": array(obj({
                "time": NUMBER, "pose": STR, "ease": EASE,
            }, "time", "pose"), 2, 16000),
        }, ["name", "duration"]),
        tool("solve_ik", "Bake a new two-bone IK clip. The effector's two ancestors bend toward world targets and a pole point. Request a constant point or timed targets.", {
            **timing, "effector": STR, "target": {"oneOf": [POINT, targets]},
            "axes": array(POINT, 2, 2), "limits": array(array(NUMBER, 2, 2), 2, 2),
            "target_joint": STR, "pole": POINT, "unreachable": {**STR, "enum": ["error", "clamp"]},
        }, ["name", "duration", "effector", "target", "pole"]),
        tool("retarget", "Apply the active rig and clips to a second source. Map joint labels to target paths or replacement bindings. IK is solved again on the new linkage.", {
            **source, **dry, "mapping": {"type": "object", "additionalProperties": {
                "oneOf": [STR, array(STR), obj(BIND)]}},
        }, ["source"]),
    ]


def literal(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def keys(specs, field):
    def key(k):
        v = literal(k[field]) if field == "pose" else repr(vector(k[field]))
        ease = ", " + literal(k["ease"]) if "ease" in k else ""
        return f'({k["time"]}, {v}{ease})'
    return "[" + ", ".join(key(k) for k in specs) + "]"


def pose(args):
    transforms = []
    for spec in args["transforms"]:
        if "rotation" not in spec and "translation" not in spec:
            raise ValueError("provide rotation or translation for each pose joint")
        r = vector(spec.get("rotation", (0, 0, 0)))
        t = ", " + repr(vector(spec["translation"])) if "translation" in spec else ""
        transforms.append(f'({literal(spec["joint"])}, {r!r}{t})')
    return f'pose({literal(args["name"])}, [{", ".join(transforms)}])\n'


def motion(method, args, program):
    fps, loop = args.get("fps", 30), args.get("loop", False)
    ease = literal(args.get("ease", "smooth"))
    body = [f'clip({literal(args["name"])}, duration={args["duration"]}, fps={fps}, loop={loop})']
    if method == "solve_ik":
        joint = args["effector"]
        if joint not in program.joints:
            raise ValueError(f"unknown effector {joint!r}")
        target = args["target"]
        positions = keys(target, "point") if isinstance(target[0], dict) else repr(vector(target))
        policy = literal(args.get("unreachable", "error"))
        options = ""
        for field in ("axes", "limits"):
            if field in args:
                options += f", {field}={tuple(map(tuple, args[field]))!r}"
        if "target_joint" in args:
            options += ", target_joint=" + literal(args["target_joint"])
        body.append(f'{joint} | ik(target={positions}, pole={vector(args["pole"])!r}, '
                    f'ease={ease}, unreachable={policy}{options})')
    else:
        if "keyframes" in args:
            body.append(f'play({keys(args["keyframes"], "pose")}, ease={ease})')
        if "code" in args:
            body.append(args["code"])
    return "\n".join(body) + "\n"


def edit(session, method, args):
    diff = candidate = None
    source = args.get("source")
    if source is not None:
        scene = Scene(read_model(session.path(source)))
    else:
        current = session.current()
        source, scene = current.source, current.program.scene
    if method == "auto_rig":
        code = auto_rig(scene)
    elif method == "create_skeleton":
        code = f'units({literal(args["units"])})\n' if "units" in args else ""
        code += skeleton(args["joints"])
    else:
        program = session.current().program
        if method == "retarget":
            diff, candidate = check_binding(program, scene, args.get("mapping", {}))
            if args.get("dry_run") and not diff["ok"]:
                return {"source": source, "dry_run": True, "binding_diff": diff}, None
            if candidate is None:
                raise ValueError(diff["diagnostics"][0]["message"])
            code = candidate.code
        elif method == "define_pose":
            # Definitions precede all clips, even when editing an existing library.
            first = next(iter(program.sequences.values()), None) or next(iter(program.takes.values()), None)
            lines = program.code.splitlines(keepends=True)
            lines.insert(first.line - 1 if first else len(lines), "\n" + pose(args))
            code = "".join(lines)
        else:
            code = program.code + "\n" + motion(method, args, program)
    state = State(source, candidate or Program(scene, code))
    if method in ("create_motion", "solve_ik"):
        if len(state.program.takes) != len(program.takes) + 1:
            raise ValueError("create one clip per call")
    report = state.report()
    report["code"] = code
    if diff is not None:
        report["binding_diff"] = diff
    if args.get("dry_run"):
        report["dry_run"] = True
    else:
        session.commit(state)
    return report, None

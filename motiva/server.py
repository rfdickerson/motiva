"""One local, stateful MCP session per newline-delimited JSON-RPC stream."""
from __future__ import annotations

import base64
import json
import math
import sys

from . import __version__, workflow
from .help import TOPICS
from .session import Session, read_model

VERSIONS = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
GUIDE = ("Inspect a named GLB or Sculta scene, then eval Motiva code with preview=true. "
         "Omit source to keep editing. Use inspect(topic='mechanisms') for spin, screw, piston, "
         "slide and hinge. Or use auto_rig, define_pose, create_motion, solve_ik and retarget. Paths are relative to the configured root.")
RESOURCE = "motiva://spec/"
STR = {"type": "string"}
BOOL = {"type": "boolean"}
SOURCE = {"source": {**STR, "description": "Open a fresh .glb or .sculta rest model."}}
TIMES = {
    "clip": {**STR, "description": "Defaults to the first clip."},
    "times": {"type": "array", "items": {"type": "number", "minimum": 0}, "minItems": 1,
              "maxItems": 8, "description": "Sample times in seconds. Default four poses."},
}
VIEW = {
    **TIMES, "size": {"type": "integer", "minimum": 64, "maximum": 1024},
    "view": {**STR, "enum": ["iso", "front", "side", "other", "back", "rear-iso"]},
}
OPTIMIZE = {"budgets": {"type": "object", "description": "Maximum animation bytes by clip name.",
                        "additionalProperties": {"type": "integer", "minimum": 1}},
            "optimize": {**BOOL, "description": "Reduce baked GLB keys with 0.1 mm and 0.05 degree local error tolerances."}}
PATHS = {"paths": {"type": "array", "items": STR, "minItems": 1, "maxItems": 6,
                   "description": "New output paths. One file per extension."}}


def tool(name, description, properties, required=()):
    return {"name": name, "description": description,
            "inputSchema": {"type": "object", "properties": properties,
                            "required": list(required), "additionalProperties": False}}


TOOLS = [
    tool("preflight", "Check names, pivots, units and GLB compatibility without changing the session.", SOURCE, ["source"]),
    tool("inspect", "Open or query a scene. Read help by topic, list matching group and part pivots, or return active code.", {
        **SOURCE, "topic": {**STR, "enum": list(TOPICS)}, "code": BOOL,
        "part": {**STR, "description": "Name or path glob, e.g. * or Keeper/Head/*."},
        "offset": {"type": "integer", "minimum": 0}, "limit": {"type": "integer", "minimum": 1, "maximum": 128},
    }),
    tool("eval", "Validate and edit motion atomically. Append code, load a motion_file, or find and replace. Failed calls leave the previous state intact.", {
        **SOURCE, "code": STR, "rig_file": {**STR, "description": "Load reusable declarations before motion_file."},
        "motion_file": {**STR, "description": "Load .motiva before optional code."},
        "find": {**STR, "description": "Replace this unique substring with code."},
        "replace": {**BOOL, "description": "Start with empty motion."},
        "rebind": {**BOOL, "description": "Keep motion when opening a revised model."},
        "dry_run": {**BOOL, "description": "Check and optionally preview without committing."},
        "preview": BOOL, **VIEW, **PATHS, **OPTIMIZE,
    }),
    tool("sample", "Evaluate world-space pivot positions and quaternion orientations in Sculta coordinates.", {
        **TIMES, "joint": {**STR, "description": "Filter to one joint and include signed motion values per channel."},
    }),
    tool("preview", "Render the exported animation at up to eight times as one PNG with a fixed camera.", VIEW),
    tool("export", "Write the active animation to fresh .glb, .motiva, .json, .events.json, .png or .webp paths.", {
        **PATHS, **VIEW, **OPTIMIZE,
    }, ["paths"]),
    tool("tx", "Undo, redo, or reset motion while retaining the model.", {
        "action": {**STR, "enum": ["undo", "redo", "reset"]},
    }, ["action"]),
]
WORKFLOW = workflow.tools(tool, SOURCE)
TOOLS.extend(WORKFLOW)
BY_NAME = {t["name"]: t for t in TOOLS}


def validate(schema, value, key):
    if "oneOf" in schema:
        for option in schema["oneOf"]:
            try:
                validate(option, value, key)
                return
            except ValueError:
                pass
        raise ValueError(f"invalid {key}, check the accepted shapes in the tool schema")
    kind = schema["type"]
    if type(value) not in {"array": (list,), "object": (dict,), "boolean": (bool,),
                           "string": (str,), "integer": (int,), "number": (int, float)}[kind]:
        raise ValueError(f"{key} must be {kind}")
    if kind == "object":
        for k in schema.get("required", ()):
            if k not in value:
                raise ValueError(f"missing {k}")
        for k, v in value.items():
            prop = schema.get("properties", {}).get(k, schema.get("additionalProperties"))
            if not prop:
                raise ValueError(f"unknown {key} argument {k}")
            validate(prop, v, k)
    if kind == "array":
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", 16000):
            raise ValueError(f"invalid number of {key}")
        for v in value:
            validate(schema["items"], v, key)
    if kind in ("integer", "number") and not (schema.get("minimum", -math.inf) <= value <=
                                             schema.get("maximum", math.inf) and math.isfinite(value)):
        raise ValueError(f"{key} outside allowed range")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"expected {key} in " + ", ".join(schema["enum"]))


def call(session, name, arguments):
    if name not in BY_NAME:
        raise ValueError(f"unknown tool {name!r}")
    validate(BY_NAME[name]["inputSchema"], arguments, name)
    args = arguments.copy()
    if BY_NAME[name] in WORKFLOW:
        return workflow.edit(session, name, args)
    if name == "preflight":
        from .preflight import preflight
        return preflight(read_model(session.path(args["source"]))), None
    if name == "inspect":
        if "topic" in args:
            if len(args) > 1:
                raise ValueError("pass a help topic alone")
            return TOPICS[args["topic"]], None
        if "source" in args:
            session.evaluate(source=args.pop("source"))
        return session.current().inspect(**args), None
    if name == "eval":
        return session.evaluate(**args)
    if name == "tx":
        return session.tx(**args), None
    if name == "export":
        return session.export(**args), None
    if name == "preview":
        return session.current().preview(**args)
    return session.current().sample(**args), None


def encode(value):
    return json.dumps(value, allow_nan=False, separators=(",", ":"))


def handle(session, msg):
    def error(code, message):
        return {"jsonrpc": "2.0", "id": ident, "error": {"code": code, "message": message}}

    ident = msg.get("id") if isinstance(msg, dict) else None
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0" or not isinstance(msg.get("method"), str):
        return error(-32600, "Invalid Request")
    if "id" not in msg:
        return None
    method, params = msg["method"], msg.get("params", {})
    if not isinstance(params, dict):
        return error(-32602, "Expected object params")
    if method == "initialize":
        v = params.get("protocolVersion")
        if not isinstance(v, str):
            return error(-32602, "Expected protocolVersion")
        result = {"protocolVersion": v if v in VERSIONS else VERSIONS[-1],
                  "capabilities": {"tools": {}, "resources": {}},
                  "serverInfo": {"name": "motiva", "version": __version__}, "instructions": GUIDE}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "resources/list":
        result = {"resources": [{"name": k, "uri": RESOURCE + k, "mimeType": "application/json"} for k in TOPICS]}
    elif method == "resources/templates/list":
        result = {"resourceTemplates": []}
    elif method == "resources/read":
        uri = params.get("uri")
        if not isinstance(uri, str) or not uri.startswith(RESOURCE) or uri[len(RESOURCE):] not in TOPICS:
            return error(-32002, "Unknown Motiva resource")
        result = {"contents": [{"uri": uri, "mimeType": "application/json",
                                "text": encode(TOPICS[uri[len(RESOURCE):]])}]}
    elif method == "tools/call":
        if not isinstance(params.get("name"), str):
            return error(-32602, "Expected tool name")
        try:
            report, image = call(session, params["name"], params.get("arguments", {}))
            content = [{"type": "text", "text": encode(report)}]
            if image:
                content.append({"type": "image", "mimeType": "image/png",
                                "data": base64.b64encode(image).decode("ascii")})
            result = {"content": content, "structuredContent": report, "isError": False}
        except (ValueError, OSError, TypeError, KeyError, RuntimeError, ArithmeticError, IndexError) as exc:
            result = {"isError": True, "content": [{"type": "text", "text": str(exc)}]}
    else:
        return error(-32601, "Method not found")
    return {"jsonrpc": "2.0", "id": ident, "result": result}


def serve(root):
    session = Session(root)
    for line in sys.stdin.buffer:
        try:
            result = handle(session, json.loads(line))
            if result is not None:
                print(encode(result), flush=True)
        except (ValueError, UnicodeError, RecursionError):
            print(encode({"jsonrpc": "2.0", "id": None,
                          "error": {"code": -32700, "message": "Parse error"}}), flush=True)

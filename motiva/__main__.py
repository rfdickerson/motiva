"""CLI and MCP entry point."""
import argparse
import json
from pathlib import Path
import sys

from . import __version__
from .server import VIEW, call, serve
from .session import Session


def parser():
    cli = argparse.ArgumentParser(prog="motiva", description="Animate named Sculta and Patina assemblies.")
    cli.add_argument("--version", action="version", version=f"motiva {__version__}")
    commands = cli.add_subparsers(dest="command", required=True)
    mcp = commands.add_parser("mcp", help="Serve MCP over stdio")
    mcp.add_argument("--root", type=Path, default=Path.cwd())
    for command, help_text in [
        ("preflight", "Report import diagnostics, names, units and pivots"),
        ("inspect", "List parts, group paths and rest pivots"),
        ("eval", "Validate motion and optionally write animated assets"),
        ("sample", "Evaluate world-space joint poses at specific times"),
        ("preview", "Render a PNG contact sheet or animated WebP"),
    ]:
        sub = commands.add_parser(command, help=help_text)
        sub.add_argument("source", help="Standalone .sculta file or static .glb")
        if command == "preflight":
            continue
        if command == "inspect":
            sub.add_argument("--part", default="*", help="Part or path glob")
            sub.add_argument("--limit", type=int, default=32)
            sub.add_argument("--offset", type=int, default=0)
            continue
        sub.add_argument("--rig", dest="rig_file", help="Load reusable .motiva declarations before motion")
        sub.add_argument("--motion", dest="motion_file", help="Load .motiva source")
        sub.add_argument("--code", help="Append inline motion, or - for stdin")
        sub.add_argument("--clip", help="Clip to sample or preview (GLB contains every clip)")
        sub.add_argument("--times", nargs="+", type=float, help="1–8 sample times in seconds")
        if command == "sample":
            sub.add_argument("--joint", help="Isolate a joint and report signed channel values")
        else:
            sub.add_argument("--budget", action="append", metavar="CLIP=BYTES", help="Limit animation bytes per clip")
            sub.add_argument("--optimize", action="store_true", help="Reduce redundant animation keys for game export")
            sub.add_argument("--view", choices=VIEW["view"]["enum"], default="iso")
            sub.add_argument("--size", type=int, default=320)
            sub.add_argument("--out", dest="paths", action="append", required=command == "preview",
                             help="New file (.glb, .motiva, .json, .events.json, .png, .webp). Repeat for more outputs.")
    return cli


def mcp_main():
    return main(["mcp", *sys.argv[1:]])


def main(argv=None):
    args = vars(parser().parse_args(argv))
    cmd = args.pop("command")
    try:
        if cmd == "mcp":
            serve(args["root"])
            return 0
        session = Session()
        args = {k: v for k, v in args.items() if v is not None}
        if "budget" in args:
            budgets = {}
            for item in args.pop("budget"):
                name, _, limit = item.rpartition("=")
                if not name or name in budgets or not limit.isdecimal():
                    raise ValueError("provide one --budget CLIP=BYTES per clip")
                budgets[name] = int(limit)
            args["budgets"] = budgets
        if cmd not in ("inspect", "preflight"):
            if "motion_file" not in args and "code" not in args and "rig_file" not in args:
                raise ValueError("provide --motion or --code")
            if args.get("code") == "-":
                args["code"] = sys.stdin.read()
        if cmd == "sample":
            query = {k: args.pop(k) for k in ("clip", "times", "joint") if k in args}
            call(session, "eval", args)
            report, _ = call(session, "sample", query)
        else:
            if cmd == "preview" and not any(p.endswith((".png", ".webp")) for p in args["paths"]):
                raise ValueError("preview requires a .png or .webp output")
            report, _ = call(session, "eval" if cmd == "preview" else cmd, args)
        print(json.dumps(report, indent=2, allow_nan=False))
        return 1 if cmd == "preflight" and not report["ok"] else 0
    except (OSError, ValueError, ArithmeticError, TypeError, KeyError, IndexError, RuntimeError) as e:
        print(f"motiva: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

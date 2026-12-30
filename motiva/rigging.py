"""Generate editable rigid-joint declarations and rebind them to another scene."""
from __future__ import annotations

from collections import Counter
from io import StringIO
import json
import math
import re
import tokenize

from .glb import Scene
from .language import Program, resolve, vector
from .preflight import literal_selectors
from .syntax import LITERALS
from .timeline import METRES

_RESERVED = set(LITERALS) | {"joint", "units", "clip", "mark", "pose", "play", "sequence", "use"}


def _name(value):
    if not isinstance(value, str) or not value.isidentifier() or value in _RESERVED:
        raise ValueError(f"invalid or reserved joint name {value!r}")
    return value


def _quote(value):
    return json.dumps(value, ensure_ascii=False)


def _selector(value):
    items = value if isinstance(value, list) else [value]
    if not items or not all(isinstance(s, str) and s.strip() for s in items):
        raise ValueError("expected a selector string or nonempty list of selectors")
    return _quote(value)


def _declaration(name, parent, binding):
    unknown = binding.keys() - {"parts", "exclude", "pivot"}
    if unknown:
        raise ValueError(f"unexpected binding field for {name}: {min(unknown)}")
    args = []
    if "parts" in binding:
        args.append(_selector(binding["parts"]))
    if parent is not None:
        args.append("parent=" + _name(parent))
    if "exclude" in binding:
        if "parts" not in binding:
            raise ValueError("exclude requires parts")
        args.append("exclude=" + _selector(binding["exclude"]))
    if "pivot" in binding:
        p = binding["pivot"]
        if isinstance(p, str):
            if p not in ("center", "base", "origin") or "parts" not in binding:
                raise ValueError("pivot must be center, base or origin on a selection, or a point")
            args.append("pivot=" + _quote(p))
        else:
            args.append("pivot=" + repr(vector(p)))
    return f"{_name(name)} = joint({', '.join(args)})"


def skeleton(joints: list[dict]) -> str:
    """Generate declarations from JSON data, resolving parent order before output."""
    if not isinstance(joints, list) or not 1 <= len(joints) <= 256:
        raise ValueError("provide a list of 1–256 joints")
    specs = {}
    for spec in joints:
        if not isinstance(spec, dict):
            raise ValueError("each joint needs a name and optional binding fields")
        name = _name(spec.get("name"))
        if name in specs:
            raise ValueError(f"duplicate joint {name!r}")
        specs[name] = spec
    lines, pending, done = [], set(), set()

    def declare(name):
        if name in done:
            return
        if name in pending:
            raise ValueError(f"joint hierarchy cycle at {name!r}")
        if name not in specs:
            raise ValueError(f"unknown parent joint {name!r}")
        pending.add(name)
        fields = dict(specs[name])
        fields.pop("name")
        parent = fields.pop("parent", None)
        if parent is not None:
            declare(_name(parent))
        lines.append(_declaration(name, parent, fields))
        pending.remove(name)
        done.add(name)

    for name in specs:
        declare(name)
    return "\n".join(lines) + "\n"


def auto_rig(scene: Scene) -> str:
    """Turn group transforms into joints, with individual center pivots for loose meshes."""
    used = _RESERVED.copy()
    lines = []
    children = {c for ids in scene.children.values() for c in ids}
    selectors = literal_selectors(scene)

    def selector(i):
        if selectors[i] is None:
            raise ValueError(f"ambiguous path {scene.nodes[i].path!r}, rename node {i} or its parent")
        return selectors[i]

    def visit(i, parent=None):
        node = scene.nodes[i]
        if node.bounds is None:  # camera or empty group
            return
        if len(lines) >= 256:
            raise ValueError("auto rig exceeds 256 joints, group related meshes in the source model")
        stem = re.sub(r"[^a-zA-Z0-9]+", "_", node.name).strip("_").lower() or "part"
        if stem[0].isdigit() or stem in _RESERVED:
            stem = "j_" + stem
        name, number = stem, 2
        while name in used:
            name, number = f"{stem}_{number}", number + 1
        used.add(name)
        ids = [j for j in scene.children[i] if scene.nodes[j].bounds]
        # A child assembly owns its subtree, a leaf mesh belongs to this group.
        subgroups = [j for j in ids if not scene.nodes[j].mesh or scene.children[j]]
        if not node.mesh and len(subgroups) == len(ids):
            # The parser does not allow a selection emptied by exclude. Keep
            # the group's pivot as a virtual hinge that drives the child rigs.
            args = f'pivot=anchor({_quote(selector(i))}, at="origin")'
            if parent is not None:
                args += ", parent=" + parent
            lines.append(f"{name} = joint({args})")
        else:
            fields = {"parts": selector(i)}
            if subgroups:
                fields["exclude"] = [selector(j) for j in subgroups]
            if node.mesh and not ids:
                fields["pivot"] = "center"
            lines.append(_declaration(name, parent, fields))
        for j in subgroups:
            visit(j, name)

    for i in scene.nodes:
        if i not in children:
            visit(i)
    text = "\n".join(lines) + "\n"
    Program(scene, text)
    return text


def _joint_spans(text):
    """Yield exact declaration spans, keeping trailing comments and non-rig code intact."""
    starts = [0]
    for line in StringIO(text):
        starts.append(starts[-1] + len(line))
    statement = []
    for token in tokenize.generate_tokens(StringIO(text).readline):
        if token.type in (tokenize.COMMENT, tokenize.NL, tokenize.INDENT, tokenize.DEDENT):
            continue
        if token.type != tokenize.NEWLINE:
            statement.append(token)
            continue
        if len(statement) >= 5 and statement[1].string == "=" and statement[2].string == "joint":
            first, last = statement[0], statement[-1]
            yield (first.string, starts[first.start[0]-1] + first.start[1],
                   starts[last.end[0]-1] + last.end[1])
        statement.clear()


def _remap(program: Program, source: Scene, mapping: dict) -> str:
    """Replace selected joint bindings only. Keep labels, parents and authoring units."""
    if not isinstance(mapping, dict):
        raise ValueError("mapping must be an object keyed by joint name")
    unknown = mapping.keys() - program.joints.keys()
    if unknown:
        raise ValueError(f"unknown joint {min(unknown)!r}")
    text = program.code
    pieces = []
    if not program.has_units and program.unit != (source.unit if source.unit in METRES else "m"):
        pieces.append(f'units("{program.unit}")\n')
    cursor = 0
    for name, start, end in _joint_spans(text):
        if name not in mapping:
            continue
        spec = mapping[name]
        if not isinstance(spec, dict):
            spec = {"parts": spec}
        if "parts" not in spec and program.joints[name].parts:
            raise ValueError(f"retarget binding for {name!r} requires parts")
        pieces.append(text[cursor:start])
        pieces.append(_declaration(name, program.joints[name].parent, spec))
        cursor = end
    pieces.append(text[cursor:])
    return "".join(pieces)


def retarget(program: Program, source: Scene, mapping: dict) -> str:
    """Return portable source after validating the entire rebound motion."""
    code = _remap(program, source, mapping)
    Program(source, code)
    return code


class _BindingProbe(Program):
    """Recover *all* broken bindings after validation fails on the first one.

    Reuse the ordinary evaluator up to the last joint. Preserve a failed
    anchor through a named constant until the joint using it is known.
    A placeholder lets child declarations be checked independently. This
    partial program never leaves the diagnostic path.
    """

    def __init__(self, scene, code):
        self.errors = {}
        end = max((end for _, _, end in _joint_spans(code)), default=0)
        super().__init__(scene, code[:end])

    def anchor(self, selector, at="center"):
        try:
            return super().anchor(selector, at)
        except ValueError as exc:
            return exc

    def joint(self, name, parts=None, *, pivot=None, parent=None, exclude=None):
        owners = self.owners.copy()
        try:
            if isinstance(pivot, ValueError):
                raise pivot
            super().joint(name, parts, pivot=pivot, parent=parent, exclude=exclude)
        except ValueError as exc:
            if isinstance(pivot, ValueError):
                code = "missing_anchor"
            else:
                code = "invalid_binding"
                for selector in (parts, exclude):
                    if selector is not None:
                        try:
                            resolve(self.scene, selector)
                        except ValueError:
                            code = "missing_selector"
                            break
            self.errors[name] = dict(code=code, severity="error", joint=name, message=f"{name}: {exc}")
            self.owners = owners
            super().joint(name, parent=parent)


def check_binding(program: Program, source: Scene, mapping: dict | None = None) -> tuple[dict, Program | None]:
    """Dry-run remapping. Return a JSON report and the full candidate, or None.

    Coordinates and distances use the original program's units. A micrometre
    of tolerance ignores ordinary float32 round-off across GLB exporters.
    """
    report = dict(ok=False, unit=program.unit, missing=[], moved=[], changed=[], joints=[], diagnostics=[])
    diagnostics = report["diagnostics"]
    try:
        code = _remap(program, source, {} if mapping is None else mapping)
    except ValueError as exc:
        diagnostics.append(dict(code="invalid_mapping", severity="error", message=str(exc)))
        return report, None
    failures = {}
    try:
        candidate = comparison = Program(source, code)
        report["ok"] = True
    except ValueError as exc:
        candidate = None
        try:
            comparison = _BindingProbe(source, code)
        except ValueError:
            diagnostics.append(dict(code="invalid_rig", severity="error", message=str(exc)))
            return report, None
        failures = comparison.errors
        if failures:
            diagnostics.extend(failures.values())
        else:
            diagnostics.append(dict(code="invalid_motion", severity="error", message=str(exc)))

    def describe(p, name):
        joint = p.joints[name]
        return dict(pivot=program.distances(joint.pivot),
                    parts=sorted(p.scene.nodes[i].path for i in joint.parts))

    for name, original in program.joints.items():
        before = describe(program, name)
        row = dict(name=name, before=before, after=None)
        report["joints"].append(row)
        if name in failures:
            row["status"] = "unresolved"
            if failures[name]["code"] in ("missing_selector", "missing_anchor"):
                report["missing"].append(name)
            continue
        after = row["after"] = describe(comparison, name)
        distance = math.dist(original.pivot, comparison.joints[name].pivot)
        row["distance"] = round(distance / METRES[program.unit], 7)
        moved = distance > 1e-6
        changed = before["parts"] != after["parts"]
        row["status"] = "moved" if moved else "changed" if changed else "unchanged"
        if moved:
            report["moved"].append(name)
            diagnostics.append(dict(code="moved_pivot", severity="warning", joint=name,
                                    message=f"{name} pivot moved {row['distance']:g} {program.unit}."))
        if changed:
            old, new = Counter(before["parts"]), Counter(after["parts"])
            row["removed"] = sorted((old - new).elements())
            row["added"] = sorted((new - old).elements())
        if changed or moved:
            report["changed"].append(name)
    return report, candidate


def binding_diff(program: Program, source: Scene, mapping: dict | None = None) -> dict:
    """Preview a revision without mutating the active rig or writing files."""
    return check_binding(program, source, mapping)[0]

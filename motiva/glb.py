"""Rigid glTF animation. Public distances are metres, in Sculta's Z-up frame.

A rig owns mesh *nodes*, never vertices or meshes. The original GLB binary
payload (including images and shared geometry) stays at its original offsets.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
import json
import math
import struct

from .reduce import key_indices

Vec = tuple[float, float, float]
Quat = tuple[float, float, float, float]
Bounds = tuple[Vec, Vec]
_ORIGIN = (0., 0., 0.)
_IDENTITY = (0., 0., 0., 1.)


@dataclass(frozen=True)
class Node:
    name: str
    path: str
    bounds: Bounds | None
    pivot: Vec
    mesh: bool


@dataclass
class Joint:
    name: str
    parts: set[int]
    pivot: Vec
    parent: str | None = None


@dataclass
class Clip:
    name: str
    times: list[float]
    tracks: dict[str, list[tuple[Vec, Quat]]]
    extras: dict = field(default_factory=dict)


class ImportDiagnostic(ValueError):
    """An import problem that clients can identify without parsing prose."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def unpack(data: bytes) -> tuple[dict, bytes]:
    """Read a self-contained GLB 2.0 with one embedded buffer."""
    if len(data) < 28 or struct.unpack_from("<4sII", data) != (b"glTF", 2, len(data)):
        raise ImportDiagnostic("invalid_glb", "Expected a complete glTF 2.0 binary (.glb)")
    size, tag = struct.unpack_from("<I4s", data, 12)
    start = 20 + size
    if tag != b"JSON" or size % 4 or start + 8 > len(data):
        raise ImportDiagnostic("invalid_glb", "Invalid GLB JSON chunk")
    length, tag = struct.unpack_from("<I4s", data, start)
    if tag != b"BIN\0" or length % 4 or start + 8 + length != len(data):
        raise ImportDiagnostic("embedded_buffer_required", "Expected a single GLB BIN chunk after JSON")
    doc = json.loads(data[20:start])
    if not isinstance(doc, dict) or not isinstance(doc.get("asset"), dict) or doc["asset"].get("version") != "2.0":
        raise ImportDiagnostic("invalid_glb", "Expected a glTF 2.0 asset")
    buffers = doc.get("buffers")
    if not isinstance(buffers, list) or len(buffers) != 1 or not isinstance(buffers[0], dict) or "uri" in buffers[0]:
        raise ImportDiagnostic("embedded_buffer_required", "Use one embedded buffer in the GLB")
    used = buffers[0].get("byteLength")
    if type(used) is not int or used < 0 or not 0 <= length - used <= 3:
        raise ImportDiagnostic("invalid_buffer", "GLB buffer length does not match BIN chunk")
    for image in doc.get("images", []):
        if "uri" in image and not image["uri"].startswith("data:"):
            raise ImportDiagnostic("external_image", "Embed images in the GLB before animating")
    return doc, data[start + 8:start + 8 + used]


def _pack(doc: dict, binary: bytearray) -> bytes:
    doc["buffers"][0]["byteLength"] = len(binary)
    head = json.dumps(doc, allow_nan=False, separators=(",", ":")).encode()
    head += b" " * (-len(head) % 4)
    binary.extend(b"\0" * (-len(binary) % 4))
    header = struct.pack("<4sIII4s", b"glTF", 2, 28 + len(head) + len(binary), len(head), b"JSON")
    return b"".join((header, head, struct.pack("<I4s", len(binary), b"BIN\0"), binary))


def _finite(values, n):
    if len(values) != n or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in values):
        raise ValueError(f"Expected {n} finite numeric components")
    return values


def _unit_quat(q):
    norm = math.hypot(*_finite(q, 4))
    if not norm or not math.isfinite(norm):
        raise ValueError("Invalid rotation quaternion")
    return tuple(v / norm for v in q)


def matrix(node: dict) -> tuple[tuple[float, ...], ...]:
    """Local glTF transform, row-major, for use with column vectors."""
    if "matrix" in node:
        values = _finite(node["matrix"], 16)
        return tuple(tuple(values[i::4]) for i in range(4))
    a, b, c = _finite(node.get("translation", _ORIGIN), 3)
    i, j, k = _finite(node.get("scale", (1., 1., 1.)), 3)
    x, y, z, w = _unit_quat(node.get("rotation", _IDENTITY))
    return (
        ((1-2*(y*y+z*z))*i, 2*(x*y-z*w)*j, 2*(x*z+y*w)*k, a),
        (2*(x*y+z*w)*i, (1-2*(x*x+z*z))*j, 2*(y*z-x*w)*k, b),
        (2*(x*z-y*w)*i, 2*(y*z+x*w)*j, (1-2*(x*x+y*y))*k, c),
        (0., 0., 0., 1.),
    )


def _multiply(a, b):
    columns = tuple(zip(*b))
    return tuple(tuple(sum(x*y for x, y in zip(row, col)) for col in columns) for row in a)


def _gltf(v: Vec) -> Vec:
    x, y, z = _finite(v, 3)
    return x, z, -y


def _subtract(a: Vec, b: Vec) -> Vec:
    return a[0]-b[0], a[1]-b[1], a[2]-b[2]


def _at(items, index, label):
    if type(index) is not int or not 0 <= index < len(items):
        raise ValueError(f"Invalid {label} index {index!r}")
    return items[index]


def _mesh_boxes(doc, mesh, world):
    """Transform local POSITION bounds, conservative for rotated geometry."""
    for primitive in mesh["primitives"]:
        pos = _at(doc["accessors"], primitive["attributes"]["POSITION"], "POSITION")
        lo, hi = _finite(pos["min"], 3), _finite(pos["max"], 3)
        if any(a > b for a, b in zip(lo, hi)):
            raise ImportDiagnostic("invalid_bounds", "Invalid POSITION bounds")
        # For each axis, pick the two extremal corners using the sign of
        # each coefficient. This also handles mirrored/scaled instances.
        pairs = []
        for row in world[:3]:
            terms = [(r*a, r*b) for r, a, b in zip(row, lo, hi)]
            pairs.append((row[3]+sum(map(min, terms)), row[3]+sum(map(max, terms))))
        yield tuple(zip(*pairs))


def _union(boxes):
    return tuple(min(axis) for axis in zip(*(b[0] for b in boxes))), \
        tuple(max(axis) for axis in zip(*(b[1] for b in boxes)))


class Scene:
    """One GLB scene, indexed by the original glTF node indices."""

    def __init__(self, data: bytes):
        self.nodes: dict[int, Node] = {}
        try:
            self._doc, self._binary = unpack(data)
            self._inspect()
        except (KeyError, TypeError, AttributeError, OverflowError, RecursionError) as exc:
            raise ValueError(f"Malformed GLB scene ({exc})") from exc

    def _inspect(self):
        doc = self._doc
        extras = doc["asset"].get("extras")
        self.unit = extras.get("sculta_unit", "m") if isinstance(extras, dict) else "m"
        if not isinstance(self.unit, str):
            raise ImportDiagnostic("invalid_unit", "Invalid sculta_unit")
        if len(doc["scenes"]) != 1 or doc.get("scene", 0) != 0:
            raise ImportDiagnostic("scene_count", "Provide a GLB with a single scene")
        if doc.get("skins") or any("skin" in n for n in doc["nodes"]):
            raise ImportDiagnostic("skinned_model", "Use a static, unskinned GLB as the rest model")
        if doc.get("animations"):
            raise ImportDiagnostic("animated_model", "Use a static, unskinned GLB as the rest model")
        seen = set()

        def visit(index, prefix, parent):
            n = _at(doc["nodes"], index, "node")
            if index in seen:
                raise ImportDiagnostic("invalid_hierarchy", "GLB hierarchy contains a cycle or a node with multiple parents")
            seen.add(index)
            try:
                world = _multiply(parent, matrix(n))
                if not all(math.isfinite(x) for row in world for x in row):
                    raise ValueError("Non-finite world transform")
            except (ValueError, TypeError, OverflowError) as exc:
                raise ImportDiagnostic("invalid_transform", f"Node {index} has an invalid transform ({exc})") from exc
            mesh = _at(doc["meshes"], n["mesh"], "mesh") if "mesh" in n else None
            name = n.get("name") or (mesh or {}).get("name") or f"node_{index}"
            if not isinstance(name, str) or not isinstance(n.get("name", ""), str):
                raise ImportDiagnostic("invalid_name", f"Give node {index} a string name")
            name.encode("utf8")
            path = prefix + name
            boxes = list(_mesh_boxes(doc, mesh, world)) if mesh is not None else []
            if mesh is not None and not boxes:
                raise ImportDiagnostic("no_mesh", f"Node {index} has an empty mesh")
            if any(not math.isfinite(x) for box in boxes for point in box for x in point):
                raise ImportDiagnostic("invalid_bounds", f"Node {index} has out-of-range bounds")
            for child in n.get("children", []):
                bounds = visit(child, path + "/", world)
                if bounds:
                    boxes.append(bounds)
            bounds = _union(boxes) if boxes else None
            self.nodes[index] = Node(name, path, bounds, tuple(r[3] for r in world[:3]), mesh is not None)
            return bounds

        # Premultiply by glTF -> Sculta (x, -z, y). glTF distances are
        # already metres regardless of the source's units() directive.
        z_up = ((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1))
        for root in doc["scenes"][0]["nodes"]:
            visit(root, "", z_up)
        if not any(n.mesh for n in self.nodes.values()):
            raise ImportDiagnostic("no_mesh", "GLB scene contains no mesh nodes")
        self.nodes = dict(sorted(self.nodes.items()))
        self.children: dict[int, list[int]] = {
            i: list(doc["nodes"][i].get("children", [])) for i in self.nodes
        }

    def export(self, joints: list[Joint], clips: list[Clip], *, optimize=False) -> bytes:
        """Return a new GLB with the rig and clips. Leave this scene reusable."""
        if not clips or len({c.name for c in clips}) != len(clips):
            raise ValueError("Provide at least one clip with unique names")
        doc = deepcopy(self._doc)
        targets = _bind(doc, self.nodes, joints)
        binary = bytearray(self._binary)
        binary.extend(b"\0" * (-len(binary) % 4))
        start = len(binary)
        doc["animations"] = [_animation(doc, binary, targets, clip) for clip in clips]
        if optimize:
            _compact(doc, binary, start, len(self._doc["accessors"]), len(self._doc["bufferViews"]))
        return _pack(doc, binary)


def _partition(doc, owners, fresh):
    """Split just the static parent paths shared by separate moving parts.

    Keeping those transforms in sequence avoids introducing shear by collapsing
    a rotated child beneath a non-uniformly scaled ancestor. A mesh node keeps
    its original index and metadata even when other instances move separately.
    """
    nodes = doc["nodes"]
    roots = doc["scenes"][0]["nodes"]

    def split(index):
        node = nodes[index]
        groups = {}
        for child in node.pop("children", []):
            for owner, branch in split(child).items():
                groups.setdefault(owner, []).append(branch)

        # A parent with geometry or a camera also has a life of its own.
        if not groups or "mesh" in node or "camera" in node or "extensions" in node:
            keep = owners.get(index)
            groups.setdefault(keep, [])
        else:
            keep = next(iter(groups))
        branches = {}
        for owner, children in groups.items():
            if owner == keep:
                branch = node
                branches[owner] = index
            else:
                branch = {k: node[k] for k in ("matrix", "translation", "rotation", "scale") if k in node}
                if node.get("name"):
                    branch["name"] = fresh(f"{node['name']}_{owner or 'static'}")
                branches[owner] = len(nodes)
                nodes.append(branch)
            if children:
                branch["children"] = children
        return branches

    trees = {}
    for root in roots:
        for owner, branch in split(root).items():
            trees.setdefault(owner, []).append(branch)
    return trees


def _bind(doc, parts, joints):
    nodes = doc["nodes"]
    rig = {j.name: j for j in joints}
    if len(rig) != len(joints):
        raise ValueError("Duplicate joint name")
    owners = {}
    for j in joints:
        path = set()
        current = j.name
        while current is not None:
            if current not in rig:
                raise ValueError(f"Unknown parent joint {current!r}")
            if current in path:
                raise ValueError(f"Cycle in rig at {current!r}")
            path.add(current)
            current = rig[current].parent
        for i in j.parts:
            if i not in parts or not parts[i].mesh:
                raise ValueError(f"Joint {j.name!r} needs mesh nodes, got {i}")
            if i in owners:
                raise ValueError(f"{parts[i].path} belongs to both {owners[i]!r} and {j.name!r}")
            owners[i] = j.name

    # Several players look up animation targets by name, despite glTF
    # addressing them by index. Never shadow an existing part or group.
    used = {n.get("name") for n in nodes}

    def fresh(base):
        name, serial = base, 1
        while name in used:
            serial += 1
            name = f"{base}_{serial}"
        used.add(name)
        return name

    names = {j.name: fresh(j.name) for j in joints}
    trees = _partition(doc, owners, fresh)
    roots = doc["scenes"][0]["nodes"] = trees.get(None, [])
    targets = {}
    for j in joints:
        parent = rig[j.parent].pivot if j.parent is not None else _ORIGIN
        targets[j.name] = len(nodes)
        nodes.append({"name": names[j.name], "translation": _gltf(_subtract(j.pivot, parent)),
                      "extras": {"motiva_joint": j.name}})

    # World-rest pivot P, parent rest pivot A and local motion (t, R):
    # T(P - A + t) R belongs to the joint, T(-P) to its source geometry
    # only. Child joints inherit the first transform and supply their own P.
    for j in joints:
        index = targets[j.name]
        if j.parent is None:
            roots.append(index)
        else:
            nodes[targets[j.parent]].setdefault("children", []).append(index)
        if j.parts:
            nodes[index].setdefault("children", []).append(len(nodes))
            nodes.append({
                "name": fresh(f"{j.name}_rest"),
                "translation": _gltf(_subtract(_ORIGIN, j.pivot)),
                "children": trees[j.name],
                "extras": {"motiva_paths": [parts[i].path for i in sorted(j.parts)]},
            })
    return targets


def _accessor(doc, binary, kind, values):
    width = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}[kind]
    start = len(binary)
    views, accessors = doc["bufferViews"], doc["accessors"]
    entry = {"bufferView": len(views), "componentType": 5126, "type": kind, "count": len(values)}
    try:
        row = struct.Struct("<" + "f" * width)
        for v in values:
            binary.extend(row.pack(*_finite(v, width)))
    except (OverflowError, struct.error) as exc:
        raise ValueError("Motion exceeds glTF float precision") from exc
    if kind == "SCALAR":
        times = [v for v, in row.iter_unpack(memoryview(binary)[start:])]
        if times[0] < 0 or any(a >= b for a, b in zip(times, times[1:])):
            raise ValueError("Clip times must increase at float32 precision and start at or after zero")
        entry.update(min=[times[0]], max=[times[-1]])
    views.append({"buffer": 0, "byteOffset": start, "byteLength": len(binary) - start})
    accessors.append(entry)
    return len(accessors) - 1


def _animation(doc, binary, targets, clip):
    if not clip.times or not clip.tracks:
        raise ValueError(f"Empty animation {clip.name!r}")
    clock = _accessor(doc, binary, "SCALAR", [(t,) for t in clip.times])
    channels, samplers = [], []

    def channel(index, path, values):
        kind = "VEC3" if path == "translation" else "VEC4"
        output = _accessor(doc, binary, kind, values)
        channels.append({"sampler": len(samplers), "target": {"node": index, "path": path}})
        samplers.append({"input": clock, "output": output, "interpolation": "LINEAR"})

    for name, keys in clip.tracks.items():
        if name not in targets or len(keys) != len(clip.times):
            raise ValueError(f"Invalid track {name!r} in {clip.name!r}")
        index = targets[name]
        base = doc["nodes"][index]["translation"]
        translations, rotations = [], []
        previous = _IDENTITY
        for t, q in keys:
            translations.append(tuple(a+b for a, b in zip(base, _gltf(t))))
            x, y, z, w = _unit_quat(q)
            q = (x, z, -y, w)
            if sum(a*b for a, b in zip(previous, q)) < 0:
                q = tuple(-v for v in q)
            rotations.append(q)
            previous = q
        moves = any(t != base for t in translations)
        if moves:
            channel(index, "translation", translations)
        if not moves or any(q != _IDENTITY for q in rotations):
            channel(index, "rotation", rotations)
    return {"name": clip.name, "samplers": samplers, "channels": channels, "extras": clip.extras}


def _compact(doc, binary, start, na, nv):
    """Try a reduced animation suffix, keeping all original mesh data in place.

    Work on the actual float32 samples after writing, so rounding a time or a
    position cannot invalidate a decision made in higher precision.
    """
    candidate = {"accessors": doc["accessors"][:na], "bufferViews": doc["bufferViews"][:nv],
                 "animations": []}
    data = bytearray()

    def read(index):
        accessor = doc["accessors"][index]
        view = doc["bufferViews"][accessor["bufferView"]]
        off = view["byteOffset"]
        width = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}[accessor["type"]]
        return list(struct.iter_unpack(f"<{width}f", memoryview(binary)[off:off+view["byteLength"]]))

    for animation in doc["animations"]:
        markers = {struct.unpack("<f", struct.pack("<f", m["time"]))[0]
                   for m in animation["extras"].get("markers", [])}
        times = [t for t, in read(animation["samplers"][0]["input"])]
        clocks = {}
        samplers = []
        for sampler in animation["samplers"]:
            index = sampler["output"]
            kind = doc["accessors"][index]["type"]
            values = read(index)
            keys = key_indices(times, values, markers, kind == "VEC4")
            if keys not in clocks:
                clocks[keys] = _accessor(candidate, data, "SCALAR", [(times[i],) for i in keys])
            output = _accessor(candidate, data, kind, [values[i] for i in keys])
            samplers.append({**sampler, "input": clocks[keys], "output": output})
        candidate["animations"].append({**animation, "samplers": samplers})

    if len(data) >= len(binary) - start:
        return
    for view in candidate["bufferViews"][nv:]:
        view["byteOffset"] += start

    # Per-channel clocks sometimes cost more metadata than the keys they save.
    def overhead(obj):
        suffix = [obj["accessors"][na:], obj["bufferViews"][nv:], obj["animations"]]
        return len(json.dumps(suffix, separators=(",", ":")))

    if overhead(candidate) + len(data) < overhead(doc) + len(binary) - start:
        doc.update(candidate)
        binary[start:] = data


def metrics(glb: bytes) -> dict:
    """Count mesh instances and the actual compressed or dense animation payload.

    Keys are per output channel. Animation bytes count distinct input and output
    buffer views, excluding geometry, images and JSON. Clocks shared by multiple
    channels are counted only once. Triangle counts include repeated instances.
    """
    doc, _ = unpack(glb)
    accessors = doc["accessors"]
    nodes = doc["nodes"]
    meshes = triangles = joints = 0
    for node in nodes:
        if "motiva_joint" in (node.get("extras") or {}):
            joints += 1
        if "mesh" not in node:
            continue
        meshes += 1
        for p in doc["meshes"][node["mesh"]]["primitives"]:
            count = accessors[p.get("indices", p["attributes"]["POSITION"])]["count"]
            mode = p.get("mode", 4)
            if mode == 4:
                triangles += count // 3
            elif mode in (5, 6):
                triangles += max(count - 2, 0)

    def view_bytes(indices):
        return sum(doc["bufferViews"][i]["byteLength"] for i in indices)

    clips, views = [], set()
    for animation in doc.get("animations", []):
        samplers = [animation["samplers"][c["sampler"]] for c in animation["channels"]]
        used = {accessors[s[io]]["bufferView"] for s in samplers for io in ("input", "output")}
        views.update(used)
        extras = animation.get("extras", {})
        clips.append({
            "name": animation.get("name"),
            "duration": max(accessors[s["input"]]["max"][0] for s in samplers),
            "fps": extras.get("fps"), "loop": extras.get("loop", False),
            "markers": extras.get("markers", []),
            "channels": len(samplers),
            "keys": sum(accessors[s["output"]]["count"] for s in samplers),
            "animation_bytes": view_bytes(used),
        })
    return {
        "file_bytes": len(glb), "animation_bytes": view_bytes(views),
        "channels": sum(c["channels"] for c in clips), "keys": sum(c["keys"] for c in clips),
        "triangles": triangles, "meshes": meshes, "joints": joints, "clips": clips,
    }

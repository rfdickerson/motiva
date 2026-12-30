"""Read-only compatibility and binding checks for a static GLB."""
from __future__ import annotations

from collections import Counter, defaultdict
import math

from .glb import Scene
from .timeline import METRES


def literal_selectors(scene: Scene) -> dict[int, str | None]:
    """Exact selectors under Motiva's bare-name and slash-path matching rules."""
    paths = Counter(n.path for n in scene.nodes.values())
    names = Counter(n.name for n in scene.nodes.values())
    escape = str.maketrans({"*": "[*]", "?": "[?]", "[": "[[]"})
    result = {}
    for i, n in scene.nodes.items():
        if "/" in n.path and paths[n.path] == 1:
            result[i] = n.path.translate(escape)
        elif "/" not in n.name and names[n.name] == 1:
            result[i] = n.name.translate(escape)
        else:
            result[i] = None
    return result


def _compatibility(doc, report):
    """Flag payloads that restrict preview or control of individual parts."""
    for i, view in enumerate(doc["bufferViews"]):
        start, length = view.get("byteOffset", 0), view["byteLength"]
        if (view["buffer"] != 0 or type(start) is not int or type(length) is not int
                or start < 0 or length <= 0 or start + length > doc["buffers"][0]["byteLength"]):
            report("invalid_buffer", "error", f"Buffer view {i} lies outside the embedded buffer.")
    for i, image in enumerate(doc.get("images", [])):
        if "uri" not in image:
            view = image.get("bufferView")
            if type(view) is not int or not 0 <= view < len(doc["bufferViews"]):
                report("invalid_image", "error", f"Embed the image bytes for image {i}.")
    primitives = [p for m in doc["meshes"] for p in m["primitives"]]
    if any(p.get("targets") for p in primitives):
        report("morph_targets", "warning", "Only rigid node transforms can be animated. Morph weights stay fixed.")
    if any(p.get("mode", 4) != 4 for p in primitives):
        report("preview_topology", "warning", "Triangulate meshes for Motiva's preview.")
    if any("sparse" in a for a in doc["accessors"]):
        report("preview_sparse", "warning", "Expand sparse accessors for Motiva's preview.")
    extensions = set(doc.get("extensionsUsed", [])) | set(doc.get("extensionsRequired", []))
    if "EXT_mesh_gpu_instancing" in extensions:
        report("gpu_instances", "warning", "Use separate nodes for GPU instances that should move independently.")
    if extensions & {"KHR_draco_mesh_compression", "EXT_meshopt_compression", "KHR_meshopt_compression"}:
        report("preview_compression", "warning", "Use uncompressed geometry for Motiva's preview.")


def preflight(data: bytes | Scene) -> dict:
    """Check an import without editing it. Pivots use the reported unit, Z up."""
    result = {"ok": True, "unit": None, "parts": 0, "nodes": 0, "diagnostics": [], "bindings": []}

    def report(code, severity, message, **details):
        result["diagnostics"].append(dict(code=code, severity=severity, message=message, **details))
        if severity == "error":
            result["ok"] = False

    try:
        scene = data if isinstance(data, Scene) else Scene(data)
        doc = scene._doc
        _compatibility(doc, report)
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, OverflowError) as exc:
        report(getattr(exc, "code", "invalid_glb"), "error", str(exc))
        return result

    unit = scene.unit if scene.unit in METRES else "m"
    if unit != scene.unit:
        report("unknown_unit", "warning", f"Unknown source unit {scene.unit!r}. Using metres. "
               "Declare units explicitly in the rig.")
    result.update(unit=unit, nodes=len(scene.nodes), parts=sum(n.mesh for n in scene.nodes.values()))
    selectors = literal_selectors(scene)
    names = defaultdict(list)
    outside = []
    for i, node in scene.nodes.items():
        names[node.name].append(i)
        if not doc["nodes"][i].get("name", "").strip():
            report("unnamed_node", "warning", f"Name node {i} explicitly. Its fallback is {node.name!r}.",
                   node=i, path=node.path)
        if selectors[i] is None:
            report("ambiguous_path", "error",
                   f"Rename node {i} ({node.path!r}) or its parent to give it a unique path.",
                   node=i, path=node.path)
        away = False
        if node.bounds:
            lo, hi = node.bounds
            away = any(x < a - 1e-6 or x > b + 1e-6 for x, a, b in zip(node.pivot, lo, hi))
            if away:
                outside.append(i)
        pivot = [round(v / METRES[unit], 7) for v in node.pivot]
        if not all(map(math.isfinite, pivot)):
            report("invalid_transform", "error", f"Node {i} has an out-of-range pivot.", node=i)
            pivot = None
        result["bindings"].append(dict(index=i, name=node.name, path=node.path, selector=selectors[i],
                                       pivot=pivot, mesh=node.mesh, pivot_outside=away))
    for name, indices in names.items():
        if len(indices) > 1:
            choices = [selectors[i] for i in indices if selectors[i] is not None]
            if choices:
                report("duplicate_name", "warning", f"Use full paths to select {name!r}.",
                       name=name, selectors=choices)
    if outside:
        report("pivot_outside", "warning", "Some origins are outside the part bounds. Verify the hinge "
               'or choose pivot="center", an anchor or an explicit pivot.', nodes=outside)
    return result

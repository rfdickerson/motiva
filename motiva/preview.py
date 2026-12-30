"""Headless glTF preview. Decode the *exported* channels as an independent playback check."""

import io
import math
from collections import defaultdict

import numpy as np
from PIL import Image, ImageFilter

from .glb import matrix, unpack


# Orthographic camera positions in glTF coordinates (Y up, Sculta +Y points to -Z).
VIEWS = {
    "front": (0, .05, -1),
    "iso": (-.58, .28, -1),
    "other": (.58, .28, -1),
    "side": (-1, .05, 0),
    "back": (0, .05, 1),
    "rear-iso": (.58, .28, 1),
}


def _unit(v):
    v = np.asarray(v, np.float32)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def _accessor(doc, data, index):
    a = doc["accessors"][index]
    if "sparse" in a:
        raise ValueError("Sparse glTF accessors cannot be previewed")
    view = doc["bufferViews"][a["bufferView"]]
    cols = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
    kind = np.dtype({5120: "i1", 5121: "u1", 5122: "<i2", 5123: "<u2",
                     5125: "<u4", 5126: "<f4"}[a["componentType"]])
    width = cols * kind.itemsize
    stride = view.get("byteStride", width)
    offset = a.get("byteOffset", 0)
    if (stride < width or offset < 0 or a["count"] < 1 or
            offset + (a["count"] - 1) * stride + width > view["byteLength"]):
        raise ValueError("Invalid glTF accessor range")
    result = np.ndarray((a["count"], cols), kind, data, view.get("byteOffset", 0) + offset,
                        (stride, kind.itemsize))
    if a.get("normalized"):
        return np.maximum(result.astype(np.float32) / np.iinfo(kind).max, -1)
    return result


def _sample(times, keys, t, rotation):
    """glTF LINEAR uses shortest-arc slerp for unit quaternions."""
    end = int(np.searchsorted(times, t))
    if end == 0 or end == len(times):
        return keys[0 if not end else -1]
    a, b = keys[end - 1], keys[end]
    f = (t - times[end - 1]) / (times[end] - times[end - 1])
    if rotation:
        dot = np.dot(a, b)
        if dot < 0:
            b, dot = -b, -dot
        if dot < .9995:
            arc = math.acos(dot)
            return (a * math.sin((1 - f) * arc) + b * math.sin(f * arc)) / math.sin(arc)
        return _unit(a + f * (b - a))
    return a + f * (b - a)


class _Scene:
    def __init__(self, glb, clip):
        doc, data = unpack(glb)
        self.nodes = doc["nodes"]
        self.local = np.array([matrix(n) for n in self.nodes], np.float32)
        self.order = []
        self.tracks = defaultdict(dict)

        def read(index):
            return _accessor(doc, data, index)

        animations = doc.get("animations", [])
        if clip is not None:
            animations = [a for a in animations if a.get("name") == clip]
            if not animations:
                raise ValueError(f"No animation named {clip!r}")
        if animations:
            animation = animations[0]
            for chan in animation["channels"]:
                s = animation["samplers"][chan["sampler"]]
                target = chan["target"]
                if s.get("interpolation", "LINEAR") != "LINEAR":
                    raise ValueError("Preview supports LINEAR glTF samplers only")
                self.tracks[target["node"]][target["path"]] = (
                    read(s["input"]).ravel(), read(s["output"]))

        # Flatten mesh instances into a single triangle list, keeping the node for each vertex.
        vertices, triangles, owners, materials = [], [], [], []
        start = 0
        visited = set()
        roots = doc["scenes"][doc.get("scene", 0)]["nodes"]
        stack = [(i, None) for i in roots]
        while stack:
            i, parent = stack.pop()
            if i in visited:
                raise ValueError("Expected a tree of glTF nodes")
            visited.add(i)
            self.order.append((i, parent))
            node = self.nodes[i]
            stack.extend((j, i) for j in node.get("children", []))
            if "mesh" not in node:
                continue
            for p in doc["meshes"][node["mesh"]]["primitives"]:
                if p.get("mode", 4) != 4:
                    raise ValueError("Preview requires triangle meshes")
                attr = p["attributes"]
                pos = read(attr["POSITION"])
                idx = read(p["indices"]) if "indices" in p else np.arange(len(pos))
                if np.min(idx) < 0 or np.max(idx) >= len(pos):
                    raise ValueError("Triangle index outside mesh")
                tri = idx.astype(np.int32).reshape(-1, 3)
                if "NORMAL" in attr:
                    normal = read(attr["NORMAL"])
                else:
                    a, b, c = pos[tri].transpose(1, 0, 2)
                    normal = np.zeros_like(pos, dtype=np.float32)
                    np.add.at(normal, tri, np.cross(b - a, c - a)[:, None])
                    normal = _unit(normal)
                tangent = read(attr["TANGENT"]) if "TANGENT" in attr else np.zeros((len(pos), 4))
                uv = read(attr["TEXCOORD_0"]) if "TEXCOORD_0" in attr else np.zeros((len(pos), 2))
                vertices.append(np.column_stack((pos, normal, tangent, uv)).astype(np.float32))
                triangles.append(tri + start)
                owners.append(np.full(len(pos), i, np.int32))
                materials.append(np.full(len(tri), p.get("material", -1), np.int32))
                start += len(pos)
        if not vertices:
            raise ValueError("No meshes to preview")
        self.vertices = np.concatenate(vertices)
        if self.vertices.shape[1] != 12 or not np.isfinite(self.vertices).all():
            raise ValueError("Expected finite positions, normals, tangents and texture coordinates")
        self.tri = np.concatenate(triangles)
        self.owner = np.concatenate(owners)
        self.material = np.concatenate(materials)
        self.materials = doc.get("materials", []) + [{}]
        factors, maps = [], []
        for material in self.materials:
            pbr = material.get("pbrMetallicRoughness", {})
            glow = material.get("extensions", {}).get("KHR_materials_emissive_strength", {})
            emit = np.array(material.get("emissiveFactor", (0, 0, 0))) * glow.get("emissiveStrength", 1)
            factors.append([*pbr.get("baseColorFactor", (1, 1, 1))[:3],
                            pbr.get("metallicFactor", 1), pbr.get("roughnessFactor", 1), *emit])
            maps.append([obj.get(name, {}).get("index", -1) for obj, name in (
                (pbr, "baseColorTexture"), (pbr, "metallicRoughnessTexture"),
                (material, "occlusionTexture"), (material, "normalTexture"))])
        self.factors = np.asarray(factors, np.float32)
        self.maps = np.asarray(maps, np.int32)
        self.textures = []
        for tex in doc.get("textures", []):
            img = doc["images"][tex["source"]]
            if "bufferView" not in img:
                raise ValueError("Preview requires embedded textures")
            buf = doc["bufferViews"][img["bufferView"]]
            at = buf.get("byteOffset", 0)
            with Image.open(io.BytesIO(data[at:at + buf["byteLength"]])) as im:
                self.textures.append(np.asarray(im.convert("RGB")))

    def transforms(self, time):
        world = self.local.copy()
        for i, track in self.tracks.items():
            node = self.nodes[i].copy()
            for name, (times, keys) in track.items():
                node[name] = _sample(times, keys, time, name == "rotation").tolist()
            world[i] = matrix(node)
        for i, parent in self.order:
            if parent is not None:
                world[i] = world[parent] @ world[i]
        return world

    def pose(self, time):
        world = self.transforms(time)
        affine = world[self.owner, :3]
        pos = np.einsum("ijk,ik->ij", affine[:, :, :3], self.vertices[:, :3]) + affine[:, :, 3]
        return pos, world[:, :3, :3]


def _expand(count):
    """Repeat integer indices by count and number each repetition without unbounded buffers."""
    end = count.cumsum()
    begin = end - count
    batch = 350_000
    for start in range(0, end[-1], batch):
        stop = min(start + batch, end[-1])
        first, last = np.searchsorted(end, [start, stop - 1], side="right")
        reps = count[first:last + 1].copy()
        reps[-1] -= end[last] - stop
        reps[0] -= start - begin[first]
        idx = np.repeat(np.arange(first, last + 1, dtype=np.int32), reps)
        yield idx, (np.arange(start, stop) - begin[idx]).astype(np.int32)


def _raster(xyz, tri, n):
    """Depth-test triangle scanlines in bounded batches, then shade only visible hits."""
    a, b, c = xyz[tri].transpose(1, 0, 2)
    v, w = b - a, c - a
    area = v[:, 0] * w[:, 1] - w[:, 0] * v[:, 1]
    depth = np.full(n * n, -np.inf, np.float32)
    face = np.full(n * n, -1, np.int32)
    u, q = np.empty((2, n * n), np.float32)

    # Split each triangle at its middle vertex. Intersect rows with the long
    # edge (bottom to top), then with the upper or lower short edge.
    order = np.argsort(xyz[tri, 1], axis=1)
    low, mid, high = xyz[np.take_along_axis(tri, order, axis=1)].transpose(1, 0, 2)
    first = np.ceil(low[:, 1].clip(0, n)).astype(np.int32)
    last = np.floor((high[:, 1] + 1).clip(0, n)).astype(np.int32)

    def slope(lo, hi):
        return (hi[:, 0] - lo[:, 0]) / np.maximum(hi[:, 1] - lo[:, 1], 1e-12)

    long, lower, upper = slope(low, high), slope(low, mid), slope(mid, high)
    for row_face, row in _expand((last - first) * (abs(area) > 1e-7)):
        row += first[row_face]
        y = row.astype(np.float32)
        left = low[row_face, 0] + long[row_face] * (y - low[row_face, 1])
        right = np.where((y < mid[row_face, 1]) | (mid[row_face, 1] == high[row_face, 1]),
                         low[row_face, 0] + lower[row_face] * (y - low[row_face, 1]),
                         high[row_face, 0] + upper[row_face] * (y - high[row_face, 1]))
        x0 = np.ceil(np.minimum(left, right).clip(0, n)).astype(np.int32)
        x1 = np.floor((np.maximum(left, right) + 1).clip(0, n)).astype(np.int32)
        for line, col in _expand(x1 - x0):
            col += x0[line]
            f = row_face[line]
            pix = row[line] * n + col
            dx = col.astype(np.float32) - a[f, 0]
            dy = row[line].astype(np.float32) - a[f, 1]
            s = (dx * w[f, 1] - dy * w[f, 0]) / area[f]
            t = (dy * v[f, 0] - dx * v[f, 1]) / area[f]
            z = a[f, 2] + s * v[f, 2] + t * w[f, 2]
            np.maximum.at(depth, pix, z)
            win = z >= depth[pix]
            dst = pix[win]
            face[dst], u[dst], q[dst] = f[win], s[win], t[win]
    pixels = np.flatnonzero(face >= 0)
    weights = np.column_stack((1 - u[pixels] - q[pixels], u[pixels], q[pixels]))
    return pixels, face[pixels], weights


def _sample_texture(texture, uv):
    # Patina bakes a clamped atlas, with glTF's origin at the top left.
    h, w = texture.shape[:2]
    xy = (uv * np.array((w, h), np.float32) - .5).clip(0, (w - 1, h - 1))
    x, y = xy.astype(np.int32).T
    rx, ry = np.minimum(x + 1, w - 1), np.minimum(y + 1, h - 1)
    fx, fy = (xy - np.column_stack((x, y))).astype(np.float32).T[:, :, None]
    top = texture[y, x] * (1 - fx) + texture[y, rx] * fx
    bottom = texture[ry, x] * (1 - fx) + texture[ry, rx] * fx
    return (top * (1 - fy) + bottom * fy) / 255


def _shade(scene, linear, camera, faces, weights):
    # World-space vertex frames. Normals need the inverse transpose under non-uniform scale.
    attr = scene.vertices[:, 3:].copy()
    attr[:, :3] = _unit(np.einsum("ikj,ik->ij", np.linalg.pinv(linear)[scene.owner], attr[:, :3]))
    attr[:, 3:6] = _unit(np.einsum("ijk,ik->ij", linear[scene.owner], attr[:, 3:6]))
    hits = np.einsum("ij,ijk->ik", weights, attr[scene.tri[faces]])
    normal, tangent, sign, uv = np.split(hits, [3, 6, 7], axis=1)
    indices = scene.material[faces]
    color, metal, rough, emit = np.split(scene.factors[indices], [3, 4, 5], axis=1)
    maps = scene.maps[indices]
    ao = np.ones_like(rough)
    for tex, texture in enumerate(scene.textures):
        use = maps == tex
        mask = use.any(axis=1)
        sample = _sample_texture(texture, uv[mask])
        base, rm, occlusion, bump = use[mask].T
        color[use[:, 0]] *= sample[base] ** 2.2
        rough[use[:, 1]] *= sample[rm, 1:2]
        metal[use[:, 1]] *= sample[rm, 2:3]
        ao[use[:, 2]] = sample[occlusion, 0:1]
        k = use[:, 3]
        if np.any(k):
            x, y, z = (sample[bump] * 2 - 1).T[:, :, None]
            normal[k] = (tangent[k] * x + np.cross(normal[k], tangent[k]) * sign[k] * y
                         + normal[k] * z)

    normal = _unit(normal) @ camera.T
    facing = normal[:, 2:3].clip(0, 1)
    # Large softboxes: warm key, sky fill and a narrow edge light for silhouette readability.
    diffuse = (.19 + .13 * normal[:, 1:2]) * np.array([.95, 1, 1.1], np.float32)
    spec = np.full_like(color, .06)
    for direction, rgb, size in [((-.63, .9, .65), (1.2, 1.12, 1), .1),
                                 ((.92, .35, .48), (.36, .45, .56), .23),
                                 ((.13, .7, -.86), (.95, 1.15, 1.25), .08)]:
        light = _unit(direction)
        half = _unit(light + [0, 0, 1])
        power = np.asarray(rgb, np.float32)
        ndl = (normal @ light[:, None]).clip(0, 1)
        ndh = (normal @ half[:, None]).clip(0, 1)
        blur = size + rough ** 3 * .65
        diffuse += power * ndl
        spec += power * ndl * (ndh ** (5 / blur)) * (1.4 / blur)
    reflect = .04 * (1 - metal) + color * metal
    fresnel = reflect + (1 - reflect) * (1 - facing) ** 5 * (1 - rough * .85)
    lit = (color * diffuse * (1 - metal * .72) + spec * fresnel) * ao + emit
    # Soft shoulder instead of clipping white paint and brass highlights.
    mapped = lit * (2.51 * lit + .03) / (lit * (2.43 * lit + .59) + .14)
    return (mapped.clip(0, 1) ** (1 / 2.2) * 255).astype(np.uint8)


def _studio(pos, ground, camera, center, scale, n):
    # Cast a broad ambient shadow and a sharper contact patch from near-floor vertices.
    floor = pos.copy()
    floor[:, 1] = ground
    # The soft penumbra does not need the supersampled image resolution.
    size, n = n, min(n, 384)
    scale *= n / size
    x, y = (((floor @ camera.T)[:, :2] - center) * scale + n / 2).astype(np.int32).T
    keep = (x >= 0) & (x < n) & (y >= 0) & (y < n)
    heights = (pos[keep, 1] - ground) * (scale / n)
    level = np.linspace(.97, .83, n, dtype=np.float32)[:, None]
    for radius, falloff, strength in [(.033, 3, .55), (.008, 36, .68)]:
        shadow = np.zeros((n, n), np.uint8)
        np.maximum.at(shadow, (y[keep], x[keep]), (255 * np.exp(-heights * falloff)).astype(np.uint8))
        mask = Image.fromarray(shadow).filter(ImageFilter.MaxFilter(3))
        level = level - np.asarray(mask.filter(ImageFilter.GaussianBlur(n * radius))) * (strength / 255)
    level = Image.fromarray(level.astype(np.float32)).resize((size, size), Image.Resampling.BILINEAR)
    return (np.asarray(level).clip(.2, 1)[:, :, None] * [228, 234, 239]).astype(np.uint8)


def frames(glb: bytes, clip: str | None, times: list[float], size: int = 384, view: str = "iso"):
    """Yield square RGB Pillow images, using one camera fit for the entire given sequence."""
    if view not in VIEWS or not 32 <= size <= 2048 or not len(times) or not np.isfinite(times).all():
        raise ValueError("Specify a valid view, frame size (32–2048), and finite sample times")
    scene = _Scene(glb, clip)
    eye = _unit(VIEWS[view])
    right = _unit(np.cross([0, 1, 0], eye))
    camera = np.array((right, np.cross(eye, right), eye))
    lo, hi, ground = np.inf, -np.inf, np.inf
    for time in times:
        pos, _ = scene.pose(time)
        xy = pos @ camera[:2].T
        lo, hi = np.minimum(lo, xy.min(0)), np.maximum(hi, xy.max(0))
        ground = min(ground, pos[:, 1].min())
    n = 2 * size if size <= 512 else size
    scale = n * .88 / max(np.max(hi - lo), 1e-8)
    center = (lo + hi) / 2
    for time in times:
        pos, linear = scene.pose(time)
        xyz = pos @ camera.T
        xyz[:, :2] = (xyz[:, :2] - center) * scale + (n - 1) / 2
        pixels, faces, weights = _raster(xyz, scene.tri, n)
        canvas = _studio(pos, ground, camera, center, scale, n)
        # Bound the temporary texture and lighting buffers on large previews.
        for start in range(0, len(pixels), 400_000):
            batch = slice(start, start + 400_000)
            colors = _shade(scene, linear, camera, faces[batch], weights[batch])
            canvas.reshape(-1, 3)[pixels[batch]] = colors
        yield Image.fromarray(canvas[::-1]).resize((size, size), Image.Resampling.LANCZOS)


def render(glb: bytes, clip: str | None, times: list[float], size: int = 384, view: str = "iso") -> bytes:
    """Return a PNG strip of up to eight poses in playback order."""
    if not 1 <= len(times) <= 8 or not 32 <= size <= 2048:
        raise ValueError("Preview takes 1–8 times and a size of 32–2048")
    cols = min(4, len(times))
    sheet = Image.new("RGB", (cols * size, math.ceil(len(times) / cols) * size), "#ced4da")
    for i, pose in enumerate(frames(glb, clip, times, size, view)):
        sheet.paste(pose, (i % cols * size, i // cols * size))
    out = io.BytesIO()
    sheet.save(out, format="PNG")
    return out.getvalue()

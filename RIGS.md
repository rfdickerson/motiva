# Check a model and reuse its rig

A Motiva rig binds joint labels to mesh **instances** in a static GLB. Each label has a parent and a world-space rest pivot. The clip library refers to labels. Revisions may change node order, shared geometry or textures without forcing you to rewrite every clip.

## Inspect a static GLB

Run a check before authoring a motion. These small fixtures work without Sculta, Patina or either exporter installed.

```sh
python3 -m motiva preflight tests/fixtures/blender.glb
python3 -m motiva preflight tests/fixtures/assimp.glb
```

The MCP tool `preflight` accepts `{"source":"tests/fixtures/blender.glb"}` and returns the same JSON. It leaves the active rig and undo history alone. The CLI returns exit status 1 when `ok` is false. Every diagnostic has a stable `code`, a `severity` and a human-readable `message`. Fix errors before binding. Warnings identify things to review.

- `unit` is the default for numeric coordinates. It comes from a recognized `asset.extras.sculta_unit` or defaults to metres. Motiva converts glTF coordinates to Z up. A rig can override the default with `units("mm")`.
- `parts` counts mesh instances. `nodes` includes groups. Each `bindings` entry gives the node index, name, path, literal selector, mesh flag, rest pivot and `pivot_outside` flag. Use the selector verbatim, including escapes for glob characters. Node indices are local to one GLB.
- A bare selector matches a name anywhere in the tree. A selector containing `/` matches a full path. Selecting a group includes its descendant meshes. Use `exclude` for subassemblies with their own joints. Two nodes may share a glTF mesh and move independently.

| Diagnostic code | Action |
| --- | --- |
| `duplicate_name` | Pick one of the returned `selectors` to disambiguate instances. |
| `ambiguous_path` | Rename the indicated node or its parent and re-export. No individual selector can identify it yet. |
| `unnamed_node`, `invalid_name` | Assign a stable string name in the modeler. An unnamed node may use its mesh name or a generated label. |
| `pivot_outside` | Check the identified origins. A hinge outside its mesh may be intentional. Choose a point, an anchor or `pivot="center"` when the modeled origin is unsuitable. |
| `unknown_unit`, `invalid_unit` | Correct the source unit tag. An unrecognized string falls back to metres. |
| `invalid_glb`, `invalid_buffer`, `invalid_image`, `embedded_buffer_required`, `external_image` | Export GLB 2.0 with one embedded binary buffer and embedded images. |
| `scene_count`, `no_mesh`, `invalid_hierarchy` | Export one scene with mesh nodes in a tree. Each instance needs its own node. |
| `invalid_transform`, `invalid_bounds` | Repair non-finite transforms, zero quaternions or invalid position bounds. |
| `skinned_model`, `animated_model` | Export the static, unskinned rest assembly. Keep the motion alongside the model. |
| `morph_targets`, `gpu_instances` | Split independently moving pieces into ordinary mesh nodes. |
| `preview_topology`, `preview_sparse`, `preview_compression` | Use uncompressed triangles with dense accessors for the built-in preview. |

The preflight checks cover Motiva's import and binding requirements. Use the Khronos glTF Validator separately for full glTF conformance.

## Keep a rig and its clips in separate files

Both example exporters place the same rotor at `(1, 2, 3)` metres. In `vane.rig.motiva`, bind an instance to its own hinge and drive the parent from an empty pivot.

```python
units("m")
hub = joint(pivot=anchor("Rotor", at="origin"))
vane = joint("Rotor/East", parent=hub)
```

In `turn.clips.motiva`, address the joint labels and define a loop.

```python
clip("turn", 2, loop=True)
hub | spin(z, turns=1)
vane | piston(x, stroke=.04)
mark("extended", at=1)
```

```sh
python3 -m motiva eval tests/fixtures/blender.glb --rig vane.rig.motiva --motion turn.clips.motiva --out out/vane.glb
python3 -m motiva eval tests/fixtures/assimp.glb --rig vane.rig.motiva --motion turn.clips.motiva --out out/triangle.glb
```

The rig may declare units, constants, axes and joints. The first clip belongs in the motion file. Motiva reads the rig first, so these constants are visible to every clip. An exported `.motiva` contains the combined program. Existing single-file programs still work with `--motion` alone.

| Assembly | Rig | Clip library |
| --- | --- | --- |
| Rook | [rook.rig.motiva](examples/rook.rig.motiva) | [Signal and service](examples/rook.clips.motiva) |
| Harbor Keeper | [keeper.rig.motiva](examples/keeper.rig.motiva) | [Greeting](examples/keeper.clips.motiva) |
| Seabed Crawler | [crawler.rig.motiva](examples/crawler.rig.motiva) | [Survey](examples/crawler.clips.motiva) |

For an installed robot asset, try `python3 -m motiva eval assets/rook.glb --rig examples/rook.rig.motiva --motion examples/rook.clips.motiva --optimize --out out/rook-rig.glb`.

## Review a revision through MCP

1. Call `eval` with `{"source":"tests/fixtures/blender.glb","rig_file":"vane.rig.motiva","motion_file":"turn.clips.motiva"}`.
2. Call `retarget` with `{"source":"tests/fixtures/assimp.glb","dry_run":true}`. The report compares the resolved bindings and validates the clips on the proposed model.
3. Review `binding_diff`. The two fixtures have different geometry and node indices, yet the same part paths and pivots. To try the other vane, pass `{"source":"tests/fixtures/assimp.glb","mapping":{"vane":"Rotor/West"},"dry_run":true}`. The pivot moves by 2 m.
4. Repeat the chosen call without `dry_run` to commit. Inspect a marker with `sample` before exporting. A rejected remap leaves the active model, code and undo history intact.

`missing` lists joints with unresolved selectors or anchors. `moved` reports a rest-pivot displacement greater than one micrometre. `changed` includes moved pivots and changes in part membership, even if a wildcard still matches. Each joint has a `before` and an `after` with sorted paths and world coordinates in the original program's `unit`. An unresolved joint has a null `after`. A change to a model origin may leave an explicit numeric pivot unchanged.

A mapping key is an existing joint label. A string or list replaces the selection and restores the default pivot. A binding object replaces the entire selection, exclusions and pivot. For example, `{"vane":{"parts":"Rotor/West","pivot":[1,1,3]}}` uses an explicit rest pivot. Labels, parent relationships, units and clip logic stay in place. Unmapped selectors and anchors must still resolve. Review reduced reach and any changes to marked poses after changing proportions.

## Reproduce the independent import checks

The fixtures are original two-vane models. Blender 5.3.1 exported the cube instances using translation, rotation and scale. Assimp 6.0 exported textured triangle instances from a separate glTF source using matrices. Both include an embedded 2×2 checker. Run `python3 tests/fixtures/regenerate.py` to regenerate them with Blender and Assimp on PATH. Run `python3 -m unittest tests.test_preflight tests.test_rigging tests.test_rigging_diff` against the checked-in GLBs on any supported platform.

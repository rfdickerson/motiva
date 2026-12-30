# Motiva for agents

Start with a named static GLB and Motiva alone, or use the [recommended stack](#recommended-stack) with [Sculta](https://github.com/wrong-nebula/sculta) for modeling and [Patina](https://github.com/rfdickerson/patina) for texturing. Connect only the servers you need. Keep the model, finish recipe and motion file separate so each can be revised independently.

## Connect a client

From the Motiva directory run the command for your client. The launcher works from a source checkout. Set `--root` to the project shared by the modeling, texturing and animation servers. The following examples use this directory.

```sh
codex mcp add motiva -- "$PWD/motiva-mcp" --root "$PWD"
```

```sh
claude mcp add --transport stdio --scope local motiva -- "$PWD/motiva-mcp" --root "$PWD"
```

Alternatively configure a stdio client to run `python3` with arguments `["/absolute/path/to/motiva-mcp","--root","/absolute/project"]`. With the package installed, launch `motiva mcp --root /absolute/project`. Use a Python environment with NumPy and Pillow for image tools. The core needs only Python 3.11+. Use root-relative paths and start a fresh client session after registration.

## First session

Call these tools in order on **Motiva**. The bench example needs `sculta` on PATH. For a session without images, omit `preview` and the PNG output. The two example machines work without Patina assets.

| Tool | Arguments | What to check |
| --- | --- | --- |
| `inspect` | `{"topic":"quickstart"}` | The server describes its editing workflow. |
| `inspect` | `{"source":"examples/bench.sculta","part":"Pip/*"}` | Check the group paths, limits of the model and original pivots in mm. |
| `eval` | `{"motion_file":"examples/bench.motiva","preview":true,"times":[0,0.6,1,3.3]}` | Inspect four poses. Both the group pivots and the die's base anchor should resolve. |
| `sample` | `{"clip":"stamp","joint":"ram","times":[0,1,2.6,4]}` | The die reaches 47 mm at both strikes. |
| `eval` | `{"find":"stroke=-44","code":"stroke=-32","dry_run":true,"preview":true,"times":[0,1]}` | Compare the shorter stroke without committing it. |
| `eval` | `{"find":"stroke=-44","code":"stroke=-32"}` | Commit only the matching edit. |
| `tx` | `{"action":"undo"}` | Return to the original stroke. |
| `export` | `{"paths":["demo/press.glb","demo/press.motiva","demo/press.json","demo/poses.png"],"optimize":true}` | Save reusable motion, all baked clips, report and a contact sheet. |

## Author with structured tools

The six authoring tools return the full editable `code` with the model and motion report. Set `dry_run=true` to check a proposed edit without committing it. Use `inspect(code=true)` to read the committed text. You can mix these tools with `eval` throughout the same session.

### Build a clip from poses

This sequence starts a fresh rig for Pip. The wheel turns independently while the handle and ram reach a shared pose.

| Tool | Arguments |
| --- | --- |
| `auto_rig` | `{"source":"examples/bench.sculta"}` |
| `define_pose` | `{"name":"press","transforms":[{"joint":"ram","translation":[0,0,-44]},{"joint":"handle","rotation":[0,64,0]}]}` |
| `create_motion` | `{"name":"strike","duration":2,"loop":true,"keyframes":[{"time":0,"pose":"rest","ease":"ease_in"},{"time":1,"pose":"press"},{"time":2,"pose":"rest"}],"code":"flywheel \| spin(y, turns=1)"}` |
| `sample` | `{"clip":"strike","joint":"ram","times":[0,1,2]}` |

`auto_rig` follows the model's group hierarchy and uses center pivots for loose mesh nodes. Leaf meshes in one group move together. Check the generated names, exclusions and pivots before animating. The ram group's pivot here is at Z = 0, so this sample reports 0, −44, 0 mm. The first session samples a different point on the same part, the die face.

`define_pose` inserts a [pose definition](REFERENCE.md#named-poses) before the clips. Give each joint a local XYZ rotation in degrees, a translation in scene units or both. Omitted joints return to rest. Use `rest` for all zero offsets. A pose can appear in several clips.

`create_motion` appends one clip. Supply `keyframes` for a `play` sequence, `code` for the clip body or both. Leave the `clip(...)` header out of `code`. An `ease` on a key controls the segment leaving that key. The tool's default easing applies to the pose sequence. Set a mechanism's easing on the operation itself, for example `wheel | spin(y, turns=2, ease="sine")`. Use Motiva code for `spring(...)` expressions.

### Bake a drop with a custom skeleton

`create_skeleton` replaces the rig, poses and clips, as does `auto_rig`. Both can use a supplied `source` or the active model. Each joint needs a unique identifier. Set `parent` to another joint name. Use `parts` and `exclude` for mesh ownership. Omit `parts` for a virtual joint. A `pivot` can be a world point or one of `origin`, `center` and `base` for selected parts.

| Tool | Arguments |
| --- | --- |
| `create_skeleton` | `{"source":"examples/drop.sculta","units":"m","joints":[{"name":"pod","parts":"Dock/Pod"}]}` |
| `create_motion` | `{"name":"drop","duration":3.2,"code":"pod \| ballistic(velocity=(-1,0,.25), floor=.18, start=.15, spin=140, restitution=.49, friction=.24)"}` |
| `sample` | `{"joint":"pod","times":[0.15,0.729,1.763,3.2]}` |

The group origin is at the feet. Inspect `clips[].markers` for the precise impact times, incoming speeds and settled state. [Ballistic motion](REFERENCE.md#baked-physics) drives an upright root joint against a horizontal plane. It owns that joint's motion. Children can animate independently. The GLB contains ordinary transforms, so turn off any live physics driving the same transform in the engine.

### Solve a reach and transfer it to a textured robot

These requests use [the staged Patina assets](../index.html#recommended-stack) and Rook's [inspection rig](reach.motiva). The first clip already contains the animated inspection. The second clip traces just the vertical seam. Specify the clip when sampling or previewing.

| Tool | Arguments |
| --- | --- |
| `eval` | `{"source":"assets/rook.sculta","motion_file":"examples/reach.motiva"}` |
| `solve_ik` | `{"name":"seam","duration":1,"effector":"lamp","target":[{"time":0,"point":[-0.823,0.52,1.34]},{"time":1,"point":[-0.823,0.52,1.14]}],"pole":[-0.823,-0.70,1.4],"ease":"sine"}` |
| `retarget` | `{"source":"assets/rook.glb","mapping":{"probe":{"parts":["probe_lift*","probe_joint","probe_endcap","probe_hex"],"pivot":[-0.823,0,1.04]}}}` |
| `sample` | `{"clip":"seam","joint":"lamp","times":[0,0.5,1]}` |
| `eval` | `{"clip":"seam","view":"side","times":[0,0.5,1],"optimize":true,"preview":true,"dry_run":true}` |

`solve_ik` appends a clip. Give the effector a fixed world point or at least two timed points. Place the pole toward the desired elbow bend, off the shoulder-to-target line. The solver rotates the parent and grandparent, here `elbow` and `probe`. For other actions in the same clip, use [the IK operation](REFERENCE.md#two-link-inverse-kinematics) in `create_motion` code or append with `eval`. You can aim the lamp independently. Keep both link lengths fixed.

Expect the lamp pivot to reach Z = 1.24 m halfway along the seam. Out-of-reach samples fail by default. Use `unreachable="clamp"` for the nearest reach and check `clips[].ik[].max_error` in scene units. The `sample` tool shows the target and error alongside the world transform.

`retarget` preserves joint names, hierarchy, units, poses and clips. Mapping keys are existing joint names. A string or list replaces the part selector with the default pivot. A binding object replaces the whole binding, so repeat any needed `exclude` and `pivot`. The example restates the probe binding on the textured model. Unmapped selectors and anchors must still resolve. Explicit coordinates and world targets keep their values. The solver recomputes the joint angles. Check contact and reach again after any change in proportions.

## Recommended stack

Each server can run independently. When using several servers, give them access to the same project folder and pass paths between calls. Only the files carry over to the next server.

1. **Model, if needed.** In [Sculta](https://github.com/wrong-nebula/sculta), name each moving part. Use `group("Robot/Arm", pivot=(...))` around an axle, or pick a named pin as an anchor later. Export `robot.glb` with `scene=true`. If a static GLB already exists, start at step 2.
2. In Motiva, call `inspect(source="robot.glb", part="*")`. Read `matches.total`. Request more with `offset` and `limit` or narrow the part glob. Group pivots and bounds use Sculta axes.
3. Build a short motion with `eval(code=...)`. Begin with one joint. Use `preview` at mechanical extremes and `sample` at named marks. A single `joint` filter adds the signed degree and distance values of each component, so you can verify screw pitch and multiple turns.
4. **Texture, if needed.** In [Patina](https://github.com/rfdickerson/patina), bake the static model to `painted.glb` while preserving node names, paths and pivots. Back in Motiva, call `eval` with `{"source":"painted.glb","rebind":true,"preview":true}`. This re-resolves all selectors and anchors against the new model. If a required part was lost, the old model and motion remain active. Check the bound counts and poses whenever the model changes. Use `retarget` for changed bindings. If the model already has its final finish, skip this step.
5. Call `export` with new paths. For another edit, return to the static source and the saved `.motiva` file. The animated GLB is a delivery asset.

## Session behavior

- `inspect(topic=...)` returns `quickstart`, `rigging`, `poses`, `grammar`, `mechanisms`, `dynamics`, `ik`, `physics` or `output`. These topics are also available as `motiva://spec/<topic>` resources. `inspect(code=true)` reads the active text. `inspect(source=...)` opens a **fresh** scene with empty motion.
- `eval` appends code by default. Supply `motion_file` to load the file before optional code. Use `replace=true` for a complete replacement, or `find` and `code` for one exact replacement. `dry_run=true` validates without committing or writing files. A failed edit, preview or write leaves the active state untouched.
- `tx` has `undo`, `redo` and `reset`. Reset clears the motion while keeping the model. Each process has one session and 16 undo steps. File exports persist after undo.
- `preview` returns one PNG strip or grid. Pass `times` in seconds, a `clip`, `size` from 64 to 1024 pixels per pose and `view` from `iso`, `other`, `front`, `side`, `back` or `rear-iso`. The renderer reads the actual baked GLB and frames up to eight poses together. Default is four poses in the first clip.
- `export` and `eval(paths=...)` accept one new file per extension. `.glb` includes every clip. `.motiva` is the editable source, `.json` a report, `.png` a pose sheet and `.webp` a moving preview of the selected clip. WebP can take longer than a pose sheet, with a maximum of 240 frames at up to 24 fps and 640 pixels.
- Tool failures return `isError=true` and a diagnostic. Fix the referenced line, inspect names and anchors, then retry. All paths must stay inside the configured root. Use separate output names for revisions.

## Check the game asset

Set `optimize=true` on `eval` or `export` to reduce redundant animation keys and include the `game` report. Compare `file_bytes`, `animation_bytes`, `triangles`, `channels` and `keys` with the asset budget. An optimized trial leaves the editable motion untouched. Request optimization again when exporting.

Reduction allows 0.1 mm of local translation error and 0.05° of local rotation error per channel at baked sample times. Small parent errors can move a distant tool tip farther in world space. `sample` and IK diagnostics describe the source motion before reduction. Use an optimized `eval` preview as above and verify critical contacts in the exported animation. Export a dense version for comparison by omitting `optimize`.

Use single-scene static GLBs with embedded assets. Motiva handles rigid parts, with no skinning, mesh splitting or editing of existing animation tracks. [The reference](REFERENCE.md) covers the grammar and sampling limits. [The examples](EXAMPLES.md) include three robots, a press and a cargo drop.

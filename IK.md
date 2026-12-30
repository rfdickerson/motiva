# Two-link inverse kinematics

Use `ik` on the tool or wrist at the end of a two-link arm. Motiva rotates its parent and grandparent to place the tool's **pivot** on the target. The exported GLB contains ordinary joint animation. No solver runs in the game.

[Rook’s constrained inspection](examples/constrained.motiva) drives two pins about X and tracks an animated guide. The guide starts at the top of a seam and drops 20 cm from 1.7 to 2.8 seconds. The lamp holds the lower contact through 3.35 seconds while its aim changes.

```sh
python3 -m motiva sample assets/rook.glb --motion examples/constrained.motiva \
    --joint lamp --times 1.7 2.25 2.8 3.35
python3 -m motiva eval assets/rook.glb --motion examples/constrained.motiva \
    --optimize --out out/constrained.glb --out out/constrained.json
```

Use fresh output paths. At the four sample times the lamp's world Z should be 1.34, 1.24, 1.14 and 1.14 m. World X and Y stay at −0.823 and 0.52 m. The [staging instructions](README.md) explain where to get the robot. Any named static GLB with separate moving parts can use the same solver.

## Set up the arm

This compact example runs against [the independent Blender fixture](tests/fixtures/blender.glb) and its [Assimp counterpart](tests/fixtures/assimp.glb). The virtual tip adds a contact point at the end of the second link. The slide on the guide moves the target without moving the base.

```text
units("mm")
shoulder = joint("Rotor/East", pivot=(0,0,0))
elbow = joint("Rotor/West", parent=shoulder, pivot=(100,0,0))
tip = joint(parent=elbow, pivot=(200,0,0))
guide = joint(pivot=(100,0,0))

clip("follow", duration=1, fps=60)
guide | slide(y, distance=60, ease="sine")
tip | ik(axes=(z,z), limits=((-45,120),(-135,20)),
    target_joint=guide, target=(0,0,0), pole=(0,100,0))
```

- Declare the three joints in parent order with nonzero pivot-to-pivot distances. Position them in Sculta's right-handed Z-up coordinates. The shoulder can translate and any ancestors can move. IK owns both link rotations. Leave elbow and tip translations fixed. Animate the tip's own rotation to aim a tool.
- `axes=(shoulder_axis, elbow_axis)` fixes each rotation to one hinge. Give a nonzero direction such as `x`, `y`, `z` or a vector. Directions use each joint's parent rest frame. The axes can be skew. Without `axes`, Motiva uses the original spatial solver with a freely rotating shoulder.
- `limits=((min,max),(min,max))` sets shoulder then elbow travel in degrees from rest, following the right-hand rule. Each interval spans 0–360°. Equal endpoints lock the hinge. Limits require axes. Omit limits to allow a full revolution on each axis.
- `target` accepts one point or at least two timed points. For example, `[(0,(0,0,0),"ease_out"), (1,(0,0,20))]` offsets a tip by 20 units in Z over a second. A key's ease controls the segment leaving it. The default is `"smooth"`.
- Without `target_joint`, targets are world points. With it, they are offsets from that joint's pivot, in its moving local frame. The target joint and its ancestors must be independent of IK-driven rotations. A virtual joint makes a useful guide. The optional per-key offsets still apply as the guide turns.
- `pole` is always a world point. Place it toward the desired elbow bend, off the line from the shoulder to the target. For fixed hinges, the solver first minimizes the miss and uses the pole to choose between equally accurate poses. Crossing a singular configuration can flip the bend.

## Use the MCP tool

Load [the Rook inspection](examples/reach.motiva) with `eval` and the staged `assets/rook.glb`. These `solve_ik` arguments add a second clip that follows the seam. The tool accepts `target_joint` as a joint name when a guide is available.

```json
{
  "name": "seam",
  "duration": 1.1,
  "fps": 60,
  "effector": "lamp",
  "axes": [[1,0,0], [1,0,0]],
  "limits": [[-110,10], [-15,85]],
  "target": [
    {"time": 0, "point": [-0.823,0.52,1.34]},
    {"time": 1.1, "point": [-0.823,0.52,1.14]}
  ],
  "pole": [-0.823,-0.7,1.4],
  "ease": "sine"
}
```

Use `sample` with `clip="seam"`, `joint="lamp"` and `times=[0,0.55,1.1]` to compare the world pivot with the requested target. For a moving guide, use `create_motion` with the combined clip body or `eval` with the full motion source.

## Diagnose an unreachable target

The default `unreachable="error"` checks all bake samples and reports the largest miss for the chain. For a reproducible failure, use the first example's three arm joints and replace its clip with the following.

```text
clip("stopped", duration=1, fps=10)
tip | ik(axes=(z,z), limits=((-90,90),(-30,30)), pole=(0,100,0),
    target=[(0,(200,0,0)), (.625,(100,0,0)), (1,(180,0,0))])
```

The elbow hits its −30° stop. At 0.625 s the target is 100 mm away, but the shortest permitted reach is about 193.185 mm. The diagnostic identifies `elbow`, the 93.185 mm remaining distance and frame 6.25. Frames start at zero. Authored times and spring extrema can lie between frames.

Set `unreachable="clamp"` only when the nearest attainable pose is acceptable. A clamp preserves both lengths and respects the hinge stops. In `clips[].ik[]`, inspect `limiting_joint`, `reason`, `worst_time`, `worst_frame`, `max_error` and the hinge `angles_deg` at that sample. Distances use the motion's length unit. If a jump between sampled angles would interpolate through a stop on the shortest arc, baking fails even with clamping. Increase fps or adjust the path or pole.

## Check the exported path

With `--optimize` or `optimize=true`, inspect `ik_playback[]` in the report. Motiva reads the GLB's encoded channels, interpolates translations and shortest-arc quaternions, composes the joint hierarchy and compares the world tip to the authored target at 120 Hz, including the final time. A moving target is evaluated independently from its source curves. The result includes both clamping and playback error. It measures samples, with no guarantee between them.

The [key reducer](REFERENCE.md#game-export-and-key-reduction) bounds local channel error. Small angular differences can move a distant tool farther than the local tolerance. Check the exported path before shipping precise contacts. Increase the clip fps or compare with a dense export if needed.

Run `python3 -m unittest tests.test_ik tests.test_ik_constraints` for both solvers. With Rook staged, the tests check its full inspection and a separately specified 20 cm contact path through the hold at 120 Hz. Run `python3 -X utf8 scripts/check_stack.py` for the required Sculta and Patina integration check across all three robots and both Rook detail levels.

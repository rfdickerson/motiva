# Motion examples

The three robot examples use the [recommended stack](../README.md#recommended-stack). Each motion file works with both the named [Sculta](https://github.com/wrong-nebula/sculta) scene and its textured [Patina](https://github.com/rfdickerson/patina) GLB. With the GLB in hand, you can run Motiva alone. The stamping press and cargo drops include standalone Sculta scenes. See the [project guide](../README.md) for setup. Times are in seconds. The antenna and landing clips play once. The inspection, greeting, survey and press clips loop.

[Replay the eight-call MCP workflow](workflow.json) to build a Rook skeleton, pose, loop and inspection, then move both clips to a lower-detail game mesh. Use the demo's `rook.sculta` and `revised.sculta` in a fresh project. The server receives each `method` and its `args` in one session. The preview step requires NumPy and Pillow.

| Motion file | Clip | Length | Preview view | Poses to inspect |
| --- | --- | ---: | --- | --- |
| [Harbor Keeper](keeper.motiva) | `greet` | 5 | `iso` | 0, 1.12, 1.67, 2.23 |
| [Rook-12](rook.motiva) | `signal` | 5 | `iso` | 0, 1.39, 2.31, 3.41 |
| [Rook-12](rook.motiva) | `service` | 4 | `front` | 0, 0.45, 1.51, 3.65 |
| [Rook-12 IK](reach.motiva) | `reach` | 5 | `side` | 0, 1, 1.7, 2.8, 3.35 |
| [Rook-12 hinge limits](constrained.motiva) | `constrained` | 5 | `side` | 0, 1.7, 2.25, 2.8, 3.35 |
| [Rook-12 antenna](antenna.motiva) | `antenna` | 3 | `iso` | 0, 0.82, 0.95, 1.25, 3 |
| [Seabed Crawler](crawler.motiva) | `survey` | 5 | `rear-iso` | 0, 1.7, 2.37, 4.27 |
| [Pip](bench.motiva) | `stamp` | 4 | `iso` | 0, 1, 2.6, 3.35 |
| [Pip sequence](sequence.motiva) | `stamp` | 4 | `iso` | 0, 1, 2.6, 3, 4 |
| [Dock 07](drop.motiva) | `drop` | 3.2 | `iso` | 0.15, 0.729, 1, 1.763 |
| [Dock 07 tilted pad](slope.motiva) | `slope` | 2.6 | `front` | 0, 0.7812, 1.6931, 2.6 |

## Reuse a rig

Each robot has a one-file example above and a separate [rig and clip library](../RIGS.md). Use `preflight` to check the staged model and its pivots. After a model revision try a dry-run `retarget` in MCP and review `binding_diff` before committing.

| Robot | Joint declarations | Clips |
| --- | --- | --- |
| Harbor Keeper | [keeper.rig.motiva](keeper.rig.motiva) | [keeper.clips.motiva](keeper.clips.motiva) |
| Rook-12 | [rook.rig.motiva](rook.rig.motiva) | [rook.clips.motiva](rook.clips.motiva) |
| Seabed Crawler | [crawler.rig.motiva](crawler.rig.motiva) | [crawler.clips.motiva](crawler.clips.motiva) |

Run these commands from the Motiva checkout with fresh output names.

```sh
python3 -m motiva preflight assets/rook.glb
python3 -m motiva eval assets/rook.glb --rig examples/rook.rig.motiva \
    --motion examples/rook.clips.motiva --optimize --budget signal=14000 --budget service=4000 \
    --out out/rook-game.glb --out out/rook-game.json --out out/rook-game.events.json
```

The [example budgets](budgets.json) give limits in bytes per clip, grouped by example. Pass the inner map to MCP as `budgets` or specify one CLI flag per clip. The separate event file carries loop flags and markers for engines that drop animation extras.

## Harbor Keeper

The keeper rises on its ankle rods, waves and nods twice. The Sculta model uses millimetres. The shoulder axis passes through the original `Keeper/Lift` group pivot. Both arms share a set of paired meshes, so they turn together. The helmet nods around the line through the hose fittings, keeping the hoses seated.

Watch the eye during the nod. The iris spins about the helmet's tilted sight line while two piston strokes advance and retract the objective. To lengthen the pause at full extension, increase the second `dwell` value while keeping it below the two-second stroke cycle.

## Rook-12

The scanner lifts first. The head follows, then turns toward the other arm as the claw rolls. The probe, elbow and lamp each use an `anchor` from the model. The independently keyed lamp can keep its aim as the arm unfolds.

In `service`, both catches release before the battery door opens. Try changing the two hatch angles from −76° and +76° to −45° and +45°. The hinges add their rotations, so the opposite angles close the door. Preview `service` at 1.51 seconds to check the opening.

### Follow a seam with IK

In [reach.motiva](reach.motiva), Rook's lamp follows a world-space target. Scrub from 1.7 to 2.8 seconds in the side view. The wrist descends from 1.34 m to 1.14 m while its Y coordinate stays at .52 m. The shoulder and elbow each rotate to keep the path straight. The wrist then holds position while the lamp pivots until 3.35 seconds.

The [constrained version](constrained.motiva) uses X hinges with shoulder and elbow stops. A moving `guide` joint carries the target along the same seam. While the local target stays at `(0,0,0)`, the desired world height changes. See [the IK guide](../IK.md) to reproduce a failed reach or opt into clamping.

```sh
python3 -m motiva sample assets/rook.glb --motion examples/constrained.motiva \
    --joint lamp --times 1.7 2.25 2.8 3.35
python3 -m motiva eval assets/rook.glb --motion examples/constrained.motiva \
    --optimize --budget constrained=11000 --out out/inspection.glb --out out/inspection.json
```

The [export tolerances](../REFERENCE.md#game-export-and-key-reduction) apply locally to each joint. Read `ik_playback[]` in the report for a world-space check of the exported tip at 120 Hz. Compare this with `clips[].ik[]` for any miss during the solve.

### Settle after a stop

In [antenna.motiva](antenna.motiva), `stop` controls both the last head key and the brake marker. The child antenna reads the parent’s angular motion through `secondary`. Increase `damping` from .21 to .5 to reduce the number of visible swings. Keep a long enough tail for the antenna to settle.

## Seabed Crawler

The camera faces −Y and the sampler starts eight degrees off the centreline. The wrist axis follows that angle. The forceps roll about a second axis computed from the wrist tilt. One mesh contains all three hinge axles, so the boom slews as a rigid assembly.

The focus screw has a pitch of 0.036 m per turn. At 1.97 seconds a quarter turn toward −Y advances the lens 9 mm. Change the pitch to 0.018 to halve that travel and retain the same rotation.

Use the full named `Crawler.glb` or the original `crawler.sculta`. The merged `Crawler-Game.glb` has a single mesh node, so the sampler and camera are no longer independently addressable.

## Pip

The [stamping press](bench.sculta) couples a screw, a turning flywheel and a reciprocating ram. The die reaches the blank at 47 mm on both strikes. Compare [the full mechanism](bench.motiva) with the [named pose example](../REFERENCE.md#named-poses) to see how to reuse the same handle and ram positions in different clips.

In [sequence.motiva](sequence.motiva), a single `stroke` supplies both flywheel turns and strike events. The `at=.4` offset leaves a short lead-in. Change `cycle` from 1.6 to 2.1 seconds to retime both copies. The first strike moves to 1.1875 s and the second to 3.2875 s. The handle uses `event("strike", 2)` to time its return. See [sequence placement](../REFERENCE.md#reusable-sequences-and-events) to mirror a motion or remap it to another joint.

## Dock 07

The [cargo pod](drop.sculta) starts 1.5 m above the landing deck. [The drop](drop.motiva) releases it at .15 seconds and bakes gravity, spin, impacts and friction into one clip. Its first impact occurs near .729 seconds. Try decreasing `restitution` to .25 and compare the impact markers and time to rest.

```sh
python3 -m motiva eval examples/drop.sculta --motion examples/drop.motiva \
    --optimize --out out/landing.glb --out out/landing.json
```

In [slope.sculta](slope.sculta), the pad tilts by 13°. The [motion](slope.motiva) defines a four-point hull at the feet and an upward plane normal. Sample the first impact near .7812 seconds and check the final landing near 1.6931 seconds. Disable live physics on the same transform during playback. The [physics guide](../PHYSICS.md) explains the contact assumptions and the antenna model.

```sh
python3 -m motiva eval examples/slope.sculta --motion examples/slope.motiva \
    --optimize --budget slope=1400 --out out/tilt.glb --out out/tilt.events.json
```

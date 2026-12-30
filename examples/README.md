# Motion examples

The three robot examples use the [recommended stack](../README.md#recommended-stack). Each motion file works with both the named [Sculta](https://github.com/wrong-nebula/sculta) scene and its textured [Patina](https://github.com/rfdickerson/patina) GLB. With the GLB in hand, you can run Motiva alone. The stamping press and cargo drop each include a standalone Sculta scene. See the [project guide](../README.md) for setup. All clips except the cargo drop loop back to their original pose. Times are in seconds.

| Motion file | Clip | Length | Preview view | Poses to inspect |
| --- | --- | ---: | --- | --- |
| [Harbor Keeper](keeper.motiva) | `greet` | 5 | `iso` | 0, 1.12, 1.67, 2.23 |
| [Rook-12](rook.motiva) | `signal` | 5 | `iso` | 0, 1.39, 2.31, 3.41 |
| [Rook-12](rook.motiva) | `service` | 4 | `front` | 0, 0.45, 1.51, 3.65 |
| [Rook-12 IK](reach.motiva) | `reach` | 5 | `side` | 0, 1, 1.7, 2.8, 3.35 |
| [Seabed Crawler](crawler.motiva) | `survey` | 5 | `rear-iso` | 0, 1.7, 2.37, 4.27 |
| [Pip](bench.motiva) | `stamp` | 4 | `iso` | 0, 1, 2.6, 3.35 |
| [Dock 07](drop.motiva) | `drop` | 3.2 | `iso` | 0.15, 0.729, 1, 1.763 |

## Harbor Keeper

The keeper rises on its ankle rods, waves and nods twice. The Sculta model uses millimetres. The shoulder axis passes through the original `Keeper/Lift` group pivot. Both arms share a set of paired meshes, so they turn together. The helmet nods around the line through the hose fittings, keeping the hoses seated.

Watch the eye during the nod. The iris spins about the helmet's tilted sight line while two piston strokes advance and retract the objective. To lengthen the pause at full extension, increase the second `dwell` value while keeping it below the two-second stroke cycle.

## Rook-12

The scanner lifts first. The head follows, then turns toward the other arm as the claw rolls. The probe, elbow and lamp each use an `anchor` from the model. The independently keyed lamp can keep its aim as the arm unfolds.

In `service`, both catches release before the battery door opens. Try changing the two hatch angles from −76° and +76° to −45° and +45°. The hinges add their rotations, so the opposite angles close the door. Preview `service` at 1.51 seconds to check the opening.

### Follow a seam with IK

In [reach.motiva](reach.motiva), Rook's lamp follows a world-space target. Scrub from 1.7 to 2.8 seconds in the side view. The wrist descends from 1.34 m to 1.14 m while its Y coordinate stays at .52 m. The shoulder and elbow each rotate to keep the path straight. The wrist then holds position while the lamp pivots until 3.35 seconds.

From the Motiva directory, compare the requested target with the solved wrist pivot and export a game asset. Use a fresh output name.

```sh
python3 -m motiva sample assets/rook.glb --motion examples/reach.motiva \
    --joint lamp --times 1.7 2.25 2.8 3.35
python3 -m motiva eval assets/rook.glb --motion examples/reach.motiva \
    --optimize --out out/inspection.glb --out out/inspection.json
```

The [export tolerances](../REFERENCE.md#game-export-and-key-reduction) apply locally to each joint. Check the wrist in the exported clip as well when its world position matters.

## Seabed Crawler

The camera faces −Y and the sampler starts eight degrees off the centreline. The wrist axis follows that angle. The forceps roll about a second axis computed from the wrist tilt. One mesh contains all three hinge axles, so the boom slews as a rigid assembly.

The focus screw has a pitch of 0.036 m per turn. At 1.97 seconds a quarter turn toward −Y advances the lens 9 mm. Change the pitch to 0.018 to halve that travel and retain the same rotation.

Use the full named `Crawler.glb` or the original `crawler.sculta`. The merged `Crawler-Game.glb` has a single mesh node, so the sampler and camera are no longer independently addressable.

## Pip

The [stamping press](bench.sculta) couples a screw, a turning flywheel and a reciprocating ram. The die reaches the blank at 47 mm on both strikes. Compare [the full mechanism](bench.motiva) with the [named pose example](../REFERENCE.md#named-poses) to see how to reuse the same handle and ram positions in different clips.

## Dock 07

The [cargo pod](drop.sculta) starts 1.5 m above the landing deck. [The drop](drop.motiva) releases it at .15 seconds and bakes gravity, spin, impacts and friction into one clip. Its first impact occurs near .729 seconds. Try decreasing `restitution` to .25 and compare the impact markers and time to rest.

```sh
python3 -m motiva eval examples/drop.sculta --motion examples/drop.motiva \
    --optimize --out out/landing.glb --out out/landing.json
```

# Motiva motion language

A `.motiva` file describes a rig and one or more clips. Give the model separately so the motion can be applied to another detail level or finish. Start from a static model with its parts and group names intact.

## Model inputs

Motiva accepts a static, single-scene GLB with an embedded buffer, embedded images and separate nodes for moving parts. It needs no vendor metadata. Distances default to metres unless the model supplies a recognized unit or the program calls `units(...)`.

The recommended stack uses [Sculta](https://github.com/wrong-nebula/sculta) to author named groups and pivots and [Patina](https://github.com/rfdickerson/patina) to bake textures onto the static model. Both are optional for GLB input. Preserve node paths and origins through the bake to [reuse a rig across finishes](AGENT_GUIDE.md#recommended-stack). Reading a `.sculta` file directly invokes the Sculta CLI.

Run `python3 -m motiva preflight model.glb` before binding. Check `ok` and `diagnostics`, then copy selectors from `bindings`. The [rig guide](RIGS.md) covers duplicate names, pivots and unsupported data. For a reusable rig, pass `--rig robot.rig.motiva --motion robot.clips.motiva`. Declarations load first. Keep clips in the second file. Exporting a `.motiva` file saves the combined program.

## Grammar

The lexer accepts UTF-8 identifiers, decimal numbers including `.25` and `1e-3`, and single or double quoted strings. End a statement with a newline. Parentheses and brackets allow line breaks. Space, indentation and `#` comments are for readability. The parser reads a fixed set of expressions and operations. It never executes motion text as a script.

The [version 1 grammar](contracts/grammar.ebnf) defines the accepted forms. The sections below describe their arguments and effects.

```ebnf
(* Motiva 1. Whitespace and # comments outside strings are insignificant.
   Logical lines may span bracketed expressions and calls. *)
program     = { statement, newline } ;
statement   = name, "=", ( "joint", arguments | expression )
            | ( "units" | "pose" | "sequence" | "clip" | "play" | "use" | "mark" ), arguments
            | name, "|", motion, { "|", motion } ;
motion      = ( "spin" | "screw" | "piston" | "hinge" | "slide"
              | "rot" | "move" | "ik" | "ballistic" | "secondary" ), arguments ;
arguments   = "(", [ argument, { ",", argument }, [ "," ] ], ")" ;
argument    = [ name, "=" ], expression ;
expression  = term, { ( "+" | "-" ), term } ;
term        = factor, { ( "*" | "/" ), factor } ;
factor      = ( "+" | "-" ), factor | number | string | name
            | "(", [ expressions ], ")" | "[", [ expressions ], "]"
            | function, arguments ;
expressions = expression, { ",", expression }, [ "," ] ;
function    = "anchor" | "event" | "spring" | "sin" | "cos" | "radians" | "sqrt" ;
name        = ? UTF-8 identifier ? ;
number      = ? finite decimal number with optional exponent ? ;
string      = ? single- or double-quoted string literal ? ;
newline     = ? logical newline or end of final statement ? ;
```

Names are single assignment. Define them before use. Positional arguments come before named ones. Constants include `x`, `y`, `z`, `pi`, `True` and `False`. Lowercase booleans work too. Arithmetic is scalar. Sine and cosine take radians. Tuples represent vectors, keys and limits. Lists represent selectors and key sequences.

## Rigging in Sculta coordinates

```text
units("mm")
shoulder = joint("Keeper/Lift", exclude="lift_cuff")
cuff = joint("lift_cuff", parent=shoulder, pivot=anchor("lift_piston"))
```

- `units("m")` sets distances for the whole file. Choose `m`, `cm`, `mm`, `in` or `ft`. Declare it once before any anchor or joint. The default is the GLB's `asset.extras.sculta_unit` when recognized, otherwise metres.
- `joint(parts, parent=..., pivot=..., exclude=...)` binds a name to one or more mesh nodes. Specify a name, a path or a list. A slash selects full paths. Otherwise the pattern matches individual node names. Matching is case sensitive and accepts shell globs such as `*` and `?`. A group selects all its meshes. A literal name matching several nodes requires a more specific path or explicit glob.
- `exclude` removes members, for instance to give a wrist to a child joint. Every selector must resolve. Every mesh has at most one direct owner. Unbound meshes stay fixed. `axis_frame = joint(pivot=(0,0,500))` creates a parent with no meshes. Declare parents first.
- Use `pivot=(x,y,z)` for a point in world rest coordinates. `"origin"` reads a single node's original transform including its Sculta pivot. `"center"` and `"base"` use the center or bottom center of the selected bounds after exclusions. Bounds are conservative for rotated meshes. The default for one matched node is `"origin"`, even when that origin is zero. The default for multiple matches is `"center"`. Empty parents default to world zero.
- `anchor(selector, at="center")` returns a point in the current unit. It accepts the same three pivot modes. This lets a moving part turn about a pin that remains fixed.

Use Sculta's right-handed Z-up coordinates throughout. A unit direction can be `x`, `y`, `z` or a vector such as `(cos(yaw), sin(yaw), 0)`. Motiva normalizes directions. Positive rotation obeys the right-hand rule. Translations add along the parent's rest axes. Rotations apply in written order about those axes. Parent motion then transports the entire child frame. A joint's own rotation leaves its pivot fixed.

Internally, Motiva writes metres in glTF's Y-up frame, mapping `(x,y,z)` to `(x,z,-y)`. For joint pivot `P` and parent rest pivot `A`, the animated node carries translation `P - A + displacement` and the composed rotation. A separate child offsets the original assembly by `-P`. This keeps the mesh and atlas data intact. Shared group paths may split into separate transform branches. The rest nodes record the original paths in `extras.motiva_paths`.

## Clips and time

```text
clip("service", duration=4, fps=30, loop=True)
door | hinge(x, angle=-76, start=.51, end=1.51, ease="smoother")
mark("open", at=1.51)
door | hinge(x, angle=76, start=2.35, end=3.26, ease="smoother")
```

`clip(name, duration, fps=30, loop=False)` begins a new named timeline. Durations, key times, dwells and event times are seconds. Each clip starts from the rig's rest frame. Ordinary rotation and translation channels within the clip accumulate. IK and ballistic motion reserve the channels they control. A completed hinge holds its angle until another operation changes the total. The second hinge above closes the door. The next `clip` begins a separate glTF animation.

`mark(name, at=time)` records a timed event in the clip's `extras.markers`. The exporter also stores `extras.fps` and `extras.loop`. Looping is a playback setting in the target engine. When `loop=True` the compiler checks that the translation and orientation of every animated joint close. Whole turns are valid. Match the endpoint speeds too if you need a seamless velocity transition.

## Reusable sequences and events

A `sequence` stores named motion for reuse. Only `clip` emits a glTF animation. Declare the rig and poses first, then sequences, then clips. Each sequence needs at least one motion. It runs on its own clock and ends at the next sequence or clip.

This [Pip program](examples/sequence.motiva) contains one stroke. Both copies follow the same `cycle` value.

```text
units("mm")
wheel = joint("Pip/Flywheel")
lever = joint("Pip/Handle")
ram = joint("Pip/Ram", pivot=anchor("die", at="base"))

cycle = 1.6
sequence("stroke", duration=1)
wheel | spin(y, turns=1, ease="sine")
ram | piston(z, stroke=-44, dwell=.25, ease="ease_in", return_ease="ease_out")
mark("strike", at=.375)

clip("stamp", duration=.8+cycle*2, loop=True)
use("stroke", at=.4, repeat=2, period=cycle)
lever | hinge(y, angle=64, end=event("strike"))
lever | hinge(y, angle=-64, start=event("strike", 2)+.25*cycle, ease=spring())
```

`mark(name, at=time)` names a point in the current sequence or clip. `event(name, occurrence=1)` returns a time in seconds from markers already declared or inserted into that timeline. Occurrences are numbered from 1 in chronological order. An absent or future declaration is an error. In the example, the two strikes occur at 1 and 2.6 seconds. The handle starts to return at 3 seconds.

| Argument of `use(name, ...)` | Default | Effect |
| --- | --- | --- |
| `at` | `0` | Nonnegative start offset in the destination timeline, in seconds |
| `repeat` | `1` | Integer from 1 through 1,000. Copies follow one another |
| `period` | Source duration | Positive length of each copy in seconds. Retimes every key and marker, including holds |
| `remap` | No substitutions | Pairs of source and destination joint names. Each source must occur in the sequence and can be remapped once |
| `mirror` | No reflection | Nonzero normal of the reflection plane. Mirrors movement and rotation axes in the rest frame |
| `blend` | `"error"` | Reject overlapping channels by default. Use `"add"` for deliberate addition |

A source time `t` maps to `at + period * (i + t / duration)` in copy `i`, starting with zero. The entire placement must fit. A sequence may use a previously declared sequence. Each copied channel must begin at zero offset. After its last key its final value holds, so a turn in each copy adds a turn to the total. Return to zero inside each copy for a reciprocating motion. Apply `ik`, `ballistic` and `secondary` in the destination clip.

For a second arm, try `use("reach", at=.5, remap=[(left,right)], mirror=x)`. Reflection across the YZ plane negates X travel and reverses rotations around Y and Z. It leaves a rotation about X unchanged. Bind the other arm separately. Mirroring changes the axes of the motion and leaves meshes, parents and pivots in place.

Conflict checks compare the first-to-last key spans on the same joint, channel kind and parallel or opposite axes. Spans can touch at their endpoints. Overlapping direct pipes retain additive behavior and can issue warnings. A placement with `blend="add"` permits addition on an overlapping channel. For rotations the written order still matters. The check does not detect mesh collisions or a sum exceeding individual keyed limits.

## Named poses

A pose records local offsets from the rig's rest frame. Define it after its joints and before the first sequence or clip. This example uses the [Pip model](examples/bench.sculta). The die drops as the handle returns to rest.

```text
units("mm")
handle = joint("Pip/Handle")
ram = joint("Pip/Ram", pivot=anchor("die", at="base"))
pose("ready", [(handle,(0,64,0))])
pose("down", [(ram,(0,0,0),(0,0,-44))])

clip("press", duration=2, loop=True)
play([(0,"rest"), (.4,"ready","ease_in"), (1,"down"), (2,"rest")], ease="sine")
```

Each entry in `pose(name, joints)` gives a joint, its X, Y and Z rotation in degrees, and an optional displacement in scene units. Rotations apply in X, Y, Z order. Omitted joints and displacements use zero offsets. The built-in `"rest"` pose is all zero. List at least one joint per pose and use each joint at most once.

Use one `play(keys, ease="smooth")` sequence per clip, with at least two strictly increasing keys. An optional third element sets the easing toward the following pose. Reuse pose names across clips. At least one pose in the sequence must contain a nonzero offset. The compiler emits a scalar channel only for components that have a nonzero value somewhere in the sequence. This leaves other components available for independent animation.

## Mechanisms

Choose the motion first and the timing law independently. The axis always comes first. All five mechanisms accept `start`, `end` and `ease`. A scalar motion runs from zero at `start` to its target at `end`, and holds outside the span. The default span covers the entire clip. A piston performs a complete out-and-back cycle in its span.

| Operation | Meaning | Default timing |
| --- | --- | --- |
| `spin(y, turns=1)` | Signed revolutions about the pivot | Linear |
| `screw(z, turns=-2, pitch=8)` | Rotate −720° while travelling −16 units along Z | Smooth |
| `piston(z, stroke=-44, cycles=2)` | Two extension and retraction cycles | Sine |
| `hinge(x, angle=65)` | Rotate through a signed angle in degrees | Smooth |
| `slide(y, distance=20)` | Translate along an axis by a signed distance | Smooth |

### Screw and spin

A signed pitch gives travel per positive revolution. Rotation and travel share one progress curve, even when it changes direction. Supply `turns` as a number, or use explicit time and revolution pairs in place of `start` and `end`. This [Crawler](examples/crawler.motiva) focus move travels 9 mm along −Y in a quarter turn, then reverses.

```text
units("m")
focus = joint(["focus_ring", "focus_groove", "iris", "aperture"], pivot=(0,-1.176,.783))
clip("focus", duration=2, loop=True)
focus | screw(y, pitch=.036, turns=[(0,0), (.7,-.25), (1.1,-.25), (2,0)])
```

### Piston

`cycles` defaults to 1. Each cycle has the same length. `dwell` is the number of seconds held at full extension **per cycle**. `extend`, default .5, is the fraction of the remaining time spent extending. `return_ease` defaults to `ease`. Both stroke direction and axis are signed. For a 2 s cycle with `dwell=.4` and `extend=.25`, the piston extends for .4 s, holds for .4 s and returns over 1.2 s.

```text
ram | piston(z, stroke=-44, cycles=2, start=0, end=4, dwell=.4,
    extend=.25, ease="ease_in", return_ease="ease_out")
```

## Two-link inverse kinematics

Give the end joint a world-space target. Its parent and grandparent form the two rigid links. Motiva solves their rotations and keeps both link lengths fixed. In [Rook's inspection pass](examples/reach.motiva), the grandparent is the shoulder joint `probe`, the parent is `elbow` and the end joint is `lamp`. With those three joints declared, this clip scans a 20 cm seam at constant Y.

```text
clip("seam", duration=2)
lamp | ik(axes=(x,x), limits=((-110,10),(-15,85)),
    target=[(0,(-.823,.52,1.34)), (1,(-.823,.52,1.14))],
    pole=(-.823,-.70,1.4), ease="sine")
lamp | hinge(x, angle=12, start=1, end=2)
```

- `target` accepts a fixed point such as `anchor("socket")` or a list of at least two `(seconds, point)` keys with optional outgoing easing. The default easing is `"smooth"`. Outside the keyed span the target holds its nearest value.
- `target_joint=guide` interprets the target points as offsets in the guide's moving frame. Use a virtual or mesh-bound joint whose ancestry is independent of IK. Without this argument, targets are world points.
- `pole` is a fixed world **point** toward which the elbow bends. Place it off the shoulder-to-target line. Crossing that line can flip the bend.
- `axes=(shoulder_axis, elbow_axis)` constrains each rotation to a local hinge. Use two nonzero directions in the respective parent rest frames. Without axes the shoulder can rotate freely.
- `limits=((min,max),(min,max))` requires axes and sets the shoulder and elbow stops in degrees from rest. Each range spans at most 360°. Equal endpoints lock a hinge. Without limits the hinges can turn a full revolution.
- Moving ancestors and shoulder translation are allowed. Rotating the tip changes the tool's aim while its pivot stays on target. IK controls the shoulder and elbow rotations. Leave the elbow and tip translations unkeyed. Two chains cannot drive the same rotation. Each link must have positive length.
- With free shoulder rotation the reachable distance for lengths `a` and `b` runs from `abs(a-b)` to `a+b`. Hinge axes and stops can further restrict reach. The default `unreachable="error"` rejects an unreachable sampled target. Set `unreachable="clamp"` for the nearest attainable pose. Inspect `clips[].ik[]` for `limiting_joint`, `reason`, `worst_time`, `worst_frame`, `max_error` in scene units and hinge `angles_deg`. Frame numbers start at zero and can be fractional.

See the [IK guide](IK.md) and [Rook's moving guide](examples/constrained.motiva) for constrained reach, a reproducible stop and a 120 Hz world-space check. IK produces ordinary joint rotation keys. Targets and poles are authoring inputs. The exported clip follows the baked path even if the game moves the object that supplied an anchor.

## Baked physics

`ballistic` computes a root joint's trajectory under gravity, including rebounds and sliding on a stationary plane. For a point contact use a pivot at the foot, such as `pivot="base"`. The [Dock 07 model](examples/drop.sculta) places the group origin beneath the pod at the center of its four feet.

```text
units("m")
pod = joint("Dock/Pod")
clip("drop", duration=3.2, fps=30)
pod | ballistic(velocity=(-1,0,.25), floor=.18, start=.15,
    spin=140, restitution=.49, friction=.24)
```

| Argument | Default | Meaning |
| --- | --- | --- |
| `velocity` | `(0,0,0)` | Initial world velocity in scene units per second |
| `floor` | `0` | The contact plane passes through `(0,0,floor)` in scene units |
| `normal` | `z` | Upward plane normal. Motiva normalizes it. Its Z component must be positive |
| `collider` | Pivot point | Sphere, box or convex hull relative to the pivot |
| `start` | `0` | Release time in seconds. The object holds its original pose until then |
| `gravity` | `9.81` | Positive downward acceleration in m/s², even for millimetre models |
| `restitution` | `.45` | Fraction of incoming speed normal to the plane retained on rebound, from 0 to 1 |
| `friction` | `.3` | Nonnegative coefficient for tangential impact loss and sliding |
| `spin` | `0` | Airborne rotation about the plane normal in degrees per second, reduced with each bounce |
| `settle` | `.15` | Positive rebound speed threshold in m/s. Below it bouncing and spin stop |

A ballistic joint must be a root with no other direct motion. Its children can move relative to it. Use `collider=("sphere", radius)`, `("box", (width,depth,height))` for full rest dimensions or `("hull", points)` with 1–256 pivot-relative XYZ points. Use scene units. The entire shape must start on or above the plane. The plane extends infinitely. The model excludes tipping, rolling, mesh collisions and interactions with other bodies.

The dense bake includes flight peaks, impacts and slide stops between frames. Up to 256 impacts per clip per ballistic joint become markers such as `pod-impact-1`. Each carries the incoming normal speed in `speed_m_s`. A true `settled` flag means both rebound and sliding stop at that impact. A later slide stop leaves the flag false.

### Secondary motion

Write parent rotations first. The [Rook antenna](examples/antenna.motiva) reacts to the head braking.

```text
head | rot(x, [(0,0),(.56,10,"ease_in"),(.82,-18)])
mark("brake", at=.82)
whip | secondary(x, frequency=2.9, damping=.21, gain=1.9)
```

`secondary(axis, source_axis=axis, frequency=3, damping=.27, gain=1)` bends the child about `axis` in response to direct parent rotations already authored along `source_axis`. Use a natural frequency from .01 to 30 Hz, a damping ratio greater than zero and at most one, and signed coupling `gain`. This reads scalar parent rotations, including placed sequences. It excludes translation, ancestor rotations and IK results. Allow time at the end of the clip for settling.

The [physics guide](PHYSICS.md) covers the [tilted landing](examples/slope.motiva), friction, secondary response and playback tests. The runtime plays ordinary transform keys. Disable live physics on the same animated transform.

## Keyed motion and timing

`rot(axis, keys)` uses degrees. `move(axis, keys)` uses current length units. Keys are `(seconds, value)` or `(seconds, value, ease)`. Provide at least two, strictly increasing within the clip. Values hold before the first key and after the last. Keyed motion adds to other compatible motion on the same joint.

```text
sweep = [(0,0,"ease_in"), (.4,18,"ease_out"), (1,30), (2,0)]
left | rot(z, sweep, limits=(0,30))
right | rot(z, sweep, gain=-1, limits=(-30,0))
```

`gain` multiplies keyed values before interpolation. `limits=(min,max)` checks the individual keyed channel after gain, including spring overshoot. This check does not constrain the sum of separate operations or detect collisions.

A key's optional easing controls the segment **leaving** that key. Otherwise the operation's `ease` applies. Use a quoted name or a `spring(...)` expression.

| Timing | Behavior over a transition |
| --- | --- |
| `"linear"` | Constant speed |
| `"ease_in"` or `"in"` | Quadratic acceleration from rest |
| `"ease_out"` or `"out"` | Quadratic deceleration to rest |
| `"ease_in_out"` or `"smooth"` | Cubic with zero endpoint speeds |
| `"smoother"` | Quintic with zero endpoint speed and acceleration |
| `"sine"` | Half a cosine cycle, gentle reversals |
| `spring(cycles=2, damping=7)` | Underdamped step response with overshoot and exact endpoints |

Spring cycles count oscillations **within each transition**, independent of a piston's repetition count. The damping value controls the exponential decay over normalized time. Larger values settle faster. The spring ends at rest. Use `limits` with keyed motion to catch accidental overtravel.

## Game export and key reduction

Use `--optimize` on the CLI or `optimize=true` on MCP `eval` or `export` to reduce redundant keys after baking. Write the model, report and portable event list to fresh paths.

```sh
python3 -m motiva eval assets/rook.glb --motion examples/constrained.motiva --optimize \
    --budget constrained=11000 --out out/seam.glb --out out/seam.json --out out/seam.events.json
```

Reduction keeps both endpoints and marker times present on the bake grid. Motiva checks interpolation against the original float32 samples, allowing at most 0.1 mm of local translation error and 0.05° of local rotation error per channel. For rotations, it checks both glTF’s spherical interpolation (SLERP) and the normalized linear interpolation (NLERP) used by Blender’s imported quaternion curves. It keeps the dense animation if the reduced version would not save space. Meshes and textures are unchanged.

Those tolerances apply to **local transforms at sampled times**. A small angle error farther up the chain can produce a larger world-space miss at the tip. The `clips[].ik` report measures reach during the solve. With optimization or budgets enabled, `ik_playback[]` compares world tip positions from the exported GLB against authored targets at 120 Hz, including the final time. For precise contacts, inspect the exported animation in the target engine, increase fps if needed, and compare with a dense export.

With optimization or budgets enabled, the report's `game` object counts mesh instances, triangles, joints, exported channels, keys and bytes. `keys` sums the output samples across channels. `animation_bytes` counts animation data including shared time arrays once, excluding geometry, images and JSON. `file_bytes` covers the whole GLB.

### Budgets and event files

Use one `--budget CLIP=BYTES` per limited clip, or supply `budgets` on MCP `eval` or `export` as a map such as `{"signal":14000,"service":4000}`. Use positive integer limits in bytes. Each limit applies to the clip’s encoded animation buffers. A budget alone checks dense output. Add optimization to check reduced output. Unknown names fail. `BUDGET_EXCEEDED` stops the export before writing files.

A `.json` report uses `motiva.report/1`. A separate `.events.json` file follows [motiva.events/1](contracts/events.schema.json). It sets `time_unit` to `"s"` and lists all clips with their names, durations, loop flags and ordered markers. Use it when an importer drops glTF `extras`. A player can dispatch each crossed marker even when a frame spans several events. Split the interval at each loop boundary and reset the event clock when switching clips.

## Sampling and limits

The evaluator is continuous. Export samples that motion at the requested fps and keeps authored keys and spring extrema between frames. It subdivides fast scalar rotations to limit the sum of their angular travel per joint to 120° per interval. This preserves long and negative turns during quaternion interpolation. GLB playback uses linear translations and shortest-arc quaternion interpolation, so there can be small differences between frames. Raise fps for fast mechanical action. Authored times and spring peaks on a channel must remain distinct at glTF float32 precision.

Motion files allow 128,000 characters, 256 joints and 16,000 keys. Sequence definitions and expanded copies count toward the key budget, including copied markers. Durations range from .001 to 600 seconds, with integer fps from 1 to 240. The bake budget is 120,000 channel samples per clip and 120,000 joint samples across clips. A piston supports 1–1,000 cycles. A spring supports 1–12 cycles with damping from 1 to 40.

Use static, single-scene GLB 2.0 with embedded geometry and images. A standalone Sculta file is compiled locally with `sculta eval --scene --no-fs`. For a design requiring file imports, first export a full named scene from Sculta. For textured models, finish the static scene in Patina before the final motion export.

# Motiva motion language

A `.motiva` file describes a rig and one or more clips. Give the model separately so the motion can be applied to another detail level or finish. Start from a static model with its parts and group names intact.

## Model inputs

Motiva accepts a static, single-scene GLB with an embedded buffer, embedded images and separate nodes for moving parts. It needs no vendor metadata. Distances default to metres unless the model supplies a recognized unit or the program calls `units(...)`.

The recommended stack uses [Sculta](https://github.com/wrong-nebula/sculta) to author named groups and pivots and [Patina](https://github.com/rfdickerson/patina) to bake textures onto the static model. Both are optional for GLB input. Preserve node paths and origins through the bake to [reuse a rig across finishes](AGENT_GUIDE.md#recommended-stack). Reading a `.sculta` file directly invokes the Sculta CLI.

## Grammar

The lexer accepts UTF-8 identifiers, decimal numbers including `.25` and `1e-3`, and single or double quoted strings. End a statement with a newline. Parentheses and brackets allow line breaks. Space, indentation and `#` comments are for readability. The parser reads a fixed set of expressions and operations. It never executes motion text as a script.

```ebnf
program    = { statement, newline } ;
statement  = name, "=", ( "joint", arguments | expression )
           | ( "units" | "pose" | "clip" | "play" | "mark" ), arguments
           | name, "|", motion, { "|", motion } ;
motion     = ( "spin" | "screw" | "piston" | "hinge" | "slide"
             | "rot" | "move" | "ik" | "ballistic" ), arguments ;
arguments  = "(", [ argument, { ",", argument }, [ "," ] ], ")" ;
argument   = [ name, "=" ], expression ;
expression = term, { ( "+" | "-" ), term } ;
term       = factor, { ( "*" | "/" ), factor } ;
factor     = ( "+" | "-" ), factor | number | string | name
           | "(", expressions, ")" | "[", [ expressions ], "]"
           | function, arguments ;
expressions = expression, { ",", expression }, [ "," ] ;
function   = "anchor" | "spring" | "sin" | "cos" | "radians" | "sqrt" ;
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

## Named poses

A pose records local offsets from the rig's rest frame. Define it after its joints and before the first clip. This example uses the [Pip model](examples/bench.sculta). The die drops as the handle returns to rest.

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
lamp | ik(target=[(0,(-.823,.52,1.34)), (1,(-.823,.52,1.14))],
    pole=(-.823,-.70,1.4), ease="sine")
lamp | hinge(x, angle=12, start=1, end=2)
```

- `target` accepts a fixed point such as `anchor("socket")` or a list of at least two `(seconds, point)` keys with optional outgoing easing. The default easing is `"smooth"`. Outside the keyed span the target holds its nearest value.
- `pole` is a fixed **point** toward which the elbow bends. Both points use world rest coordinates and the current length unit. Place the pole off the shoulder-to-target line. When the points line up, the solver falls back to the rest plane or a deterministic perpendicular. Crossing that line can flip the bend.
- Moving ancestors and shoulder translation are allowed. Rotating the tip changes the tool's aim while its pivot stays on target. IK owns the shoulder and elbow rotations. Keep the upper and lower links rigid by leaving elbow and tip translation unkeyed. Two chains cannot drive the same rotation. Each link must have positive length.
- For link lengths `a` and `b`, the reachable distance from the shoulder runs from `abs(a-b)` to `a+b`. By default, an unreachable sample raises an error with the time and range. Set `unreachable="clamp"` to use the nearest reachable distance instead. The clip report records the largest sampled miss as `ik[].max_error` in scene units. The `sample` result includes the requested target and error at each queried time.

IK produces ordinary joint rotation keys. The exported asset needs no IK solver. Targets and poles are authoring inputs, so the clip follows the baked path even if a game moves the object that supplied an anchor.

## Baked physics

`ballistic` computes a root joint's trajectory under gravity, including rebounds and sliding on a horizontal plane. Use a pivot at the object's contact point, such as `pivot="base"`. The [Dock 07 model](examples/drop.sculta) places the group origin beneath the pod at the center of its four feet.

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
| `floor` | `0` | World Z of the contact plane in scene units |
| `start` | `0` | Release time in seconds. The object holds its original pose until then |
| `gravity` | `9.81` | Positive downward acceleration in m/s², even for millimetre models |
| `restitution` | `.45` | Fraction of incoming vertical speed retained on rebound, from 0 to 1 |
| `friction` | `.3` | Nonnegative coefficient for horizontal impact loss and sliding |
| `spin` | `0` | Airborne rotation about Z in degrees per second, reduced with each bounce |
| `settle` | `.15` | Positive rebound speed threshold in m/s. Below it bouncing and spin stop |

A ballistic joint must be a root with no other direct motion. Its children can move relative to it. The pivot must begin on or above the plane. The solver treats the object as upright and uses the pivot for contacts. It has no mesh collisions, tipping or interactions with other bodies.

The dense bake includes flight peaks, impacts and slide stops between frames. Up to 256 impacts per clip per ballistic joint become markers such as `pod-impact-1`. Each marker carries the incoming vertical speed in `speed_m_s` and a `settled` flag for an impact that stops both bouncing and sliding. The runtime plays ordinary transform keys. Disable live physics on that same transform during playback.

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

Pass `--optimize` to the CLI or `optimize=true` to MCP `eval` or `export` to reduce redundant keys after baking. This example writes the animated model and a report to fresh paths.

```sh
python3 -m motiva eval assets/rook.glb --motion examples/reach.motiva --optimize \
    --out out/seam.glb --out out/seam.json
```

Reduction keeps both endpoints and marker times present on the bake grid. Motiva checks interpolation against the original float32 samples, allowing at most 0.1 mm of local translation error and 0.05° of local rotation error per channel. For rotations, it checks both glTF’s spherical interpolation (SLERP) and the normalized linear interpolation (NLERP) used by Blender’s imported quaternion curves. It keeps the dense animation if the reduced version would not save space. Meshes and textures are unchanged.

Those tolerances apply to **local transforms at sampled times**. A small angle error farther up the chain can produce a larger world-space miss at the tip. The IK error report measures reach during the solve, before key reduction. For precise contacts, inspect the exported animation in the target engine, increase fps if needed, and compare with a dense export.

With optimization enabled, the report's `game` object counts mesh instances, triangles, joints, exported channels, keys and bytes. `keys` sums the output samples across channels. `animation_bytes` counts animation data including shared time arrays once, excluding geometry, images and JSON. `file_bytes` covers the whole GLB.

## Sampling and limits

The evaluator is continuous. Export samples that motion at the requested fps and keeps authored keys and spring extrema between frames. It subdivides fast scalar rotations to limit the sum of their angular travel per joint to 120° per interval. This preserves long and negative turns during quaternion interpolation. GLB playback uses linear translations and shortest-arc quaternion interpolation, so there can be small differences between frames. Raise fps for fast mechanical action. Authored times and spring peaks on a channel must remain distinct at glTF float32 precision.

Motion files allow 128,000 characters, 256 joints and 16,000 scalar keys after expansion. Durations range from .001 to 600 seconds, with integer fps from 1 to 240. The bake budget is 120,000 channel samples per clip and 120,000 joint samples across clips. A piston supports 1–1,000 cycles. A spring supports 1–12 cycles with damping from 1 to 40.

Use static, single-scene GLB 2.0 with embedded geometry and images. A standalone Sculta file is compiled locally with `sculta eval --scene --no-fs`. For a design requiring file imports, first export a full named scene from Sculta. For textured models, finish the static scene in Patina before the final motion export.

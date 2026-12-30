# Baked contact and secondary motion

Motiva computes motion while building the asset. A player needs only the GLB’s standard translation and rotation tracks. Disable live rigid body and spring controls on the animated joints. Use the clip’s markers for effects such as a landing sound.

## Land Dock 07 on a tilted pad

The [model](examples/slope.sculta) puts the deck 0.53 m above the origin and tilts it 13° about Y. The pod starts at the same tilt. Its pivot sits 0.5 m above the soles, measured along the pad normal. The [motion](examples/slope.motiva) defines a hull using the four boot centres relative to that pivot.

```text
units("m")
pod = joint("Dock/Pod")
tilt = radians(13)
s = sin(tilt)
c = cos(tilt)
left = -.4*c - .5*s
right = .4*c - .5*s
high = .4*s - .5*c
low = -.4*s - .5*c
feet = ("hull", [(left,-.4,high), (left,.4,high), (right,-.4,low), (right,.4,low)])

clip("slope", duration=2.6, fps=30)
pod | ballistic(velocity=(.78,0,.6), floor=.53, normal=(s,0,c), collider=feet,
    start=.18, spin=172, restitution=.48, friction=.49)
```

Build from the Motiva directory with Sculta on PATH. Use a fresh output name. A static GLB with the same part hierarchy and pivot also works.

```sh
python3 -m motiva eval examples/slope.sculta --motion examples/slope.motiva \
    --optimize --out out/slope.glb --out out/slope.json
```

The first impact occurs at 0.7812 s. The fifth, at 1.6931 s, leaves all four feet planted. Try reducing `friction` below `tan(13°) ≈ 0.231` to see the pod slide downhill. Keep the clip short enough that it stays on the visible pad.

### Describe the surface and body

`ballistic` owns an unanimated root joint. Its plane passes through `(0,0,floor)`. The `normal` defaults to `z` and must have positive Z. Motiva normalizes it. For example, `normal=(1,0,4)` gives a plane that drops one unit for each four units along +X. Gravity always points down the world Z axis. See the [argument table](REFERENCE.md#baked-physics) for launch, impact and slide settings.

| Collider | Contact shape |
| --- | --- |
| Omitted | A point at the pivot, useful with `pivot="base"` |
| `("sphere", .2)` | A sphere of radius 0.2 centred at the pivot |
| `("box", (.6,.7,.8))` | A box centred at the pivot with full rest dimensions along X, Y and Z |
| `("hull", points)` | A convex hull of 1–256 pivot-relative XYZ points in the rest frame |

Dimensions and offsets use the current length unit. The whole collider must start on or above the plane. The solver projects the collider onto the plane normal to find the first contact. Airborne spin turns about that normal, so the support distance stays constant through a turn. Model the initial tilt in the rest asset if all four feet should land together. A tilted box can also be described by giving its rotated corners to `"hull"`.

Each impact emits a marker such as `pod-impact-1`. Its `time` is in seconds and `speed_m_s` is the incoming speed perpendicular to the plane. The `settled` flag means the body comes to rest at this impact. If the body slides to a stop later, its last impact still has `settled=false`.

Motiva solves the flight and rebound times analytically. Friction reduces tangential speed at impact and opposes sliding after the last bounce. A slide directly uphill or downhill has constant acceleration until it stops or reverses. Cross-slope sliding uses a fixed 240 Hz friction update as the velocity turns. Motion along the plane continues past the edge of a finite mesh. There is one infinite, stationary plane per body. Tipping, rolling, mesh collisions and body-to-body contact are outside this model.

## Settle Rook’s antenna after a stop

In [antenna.motiva](examples/antenna.motiva) the head accelerates into a stop at 0.82 s. Its child joint, `whip`, continues forward and rebounds. Change `stop` to retime the reaction and the brake marker together.

```text
stop = .82
head | rot(x, [(0,0),(.56,10,"ease_in"),(stop,-18)])
mark("brake", at=stop)
whip | secondary(x, frequency=2.9, damping=.21, gain=1.9)
```

```sh
python3 -m motiva eval assets/rook.glb --motion examples/antenna.motiva \
    --optimize --out out/antenna.glb
```

Write the parent rotations first, including any reused sequences. Apply `secondary` to a child in the destination clip. It projects the parent’s rotation channels authored so far onto `source_axis` and produces a local rotation about `axis`. This input is the direct parent’s authored scalar motion. It excludes translations, ancestor transforms and IK results.

| Argument | Default | What to change |
| --- | --- | --- |
| `axis` | Required | The child’s bend axis |
| `source_axis` | `axis` | The parent axis to follow. Use `secondary(y, source_axis=z)` to bend sideways after a swivel |
| `frequency` | `3` | Natural frequency in Hz from 0.01 to 30. Higher values return the tip faster |
| `damping` | `.27` | Damping ratio greater than zero and at most 1. Use 1 for critical damping |
| `gain` | `1` | Inertial coupling. Double it for twice the angular response, or negate it to reverse the response |

An abrupt change in parent speed produces an opposite change in the spring’s relative velocity. During eased motion the solver fits the parent’s acceleration over intervals of at most 1/240 s and solves the damped oscillator about the corresponding equilibrium. Linear input spans and their endpoint impulses are solved directly. The dense bake includes extrema between nominal frames. Allow enough tail time for the oscillation to decay before the clip ends.

## Check playback

```sh
python3 -m unittest tests.test_physics tests.test_physics_bake -v
```

With Sculta available, the release check builds the sloped pad and the painted Rook at 30 and 60 fps, each with dense and reduced keys. It then reads the emitted GLB samplers without a physics runtime. The contact check samples at 240 Hz and at every key and impact. It compares every boot vertex to the modeled deck, checks clearance from the raised trim, and requires impact times to agree within 1 ms and sole penetration to stay under 1 mm. The antenna check verifies the stop, overshoot, reversal and decay to within 0.02° of rest. The Rook and synthetic GLB checks also run without Sculta.

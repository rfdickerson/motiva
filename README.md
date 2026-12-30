# Motiva 1.0

Motiva is an animation language, CLI and MCP server for rigid 3D assemblies. Give it a static GLB with separate, named parts and a `.motiva` motion file. The result is a GLB with named clips and standard glTF translation and rotation channels. Playback needs no Motiva runtime.

**[Interactive demo](https://rfdickerson.github.io/motiva/) · [Download v1.0.0](https://github.com/rfdickerson/motiva/releases/tag/v1.0.0) · [Motion language](REFERENCE.md) · [MCP workflow](AGENT_GUIDE.md) · [Robot examples](examples/README.md) · [Release checks](RELEASE.md)**

[![Rook-12, a painted inspection robot](docs/demos/rook.webp)](https://rfdickerson.github.io/motiva/)

## Try it with Python 3.11+

Download the [portable CLI and MCP server](https://github.com/rfdickerson/motiva/releases/download/v1.0.0/motiva-1.0.0.pyz) and run `python3 motiva-1.0.0.pyz --help`. On Windows use `python` in place of `python3`. No installation is needed for static GLB input. For the examples below, use the [source archive](https://github.com/rfdickerson/motiva/archive/refs/tags/v1.0.0.zip) or a checkout. From its root, build four clips with only the Python standard library.

```sh
python3 -m motiva preflight tests/fixtures/blender.glb
python3 -m motiva eval tests/fixtures/blender.glb --motion contracts/rotor.motiva --optimize --out out/rotor.glb --out out/rotor.events.json
```

To animate a robot, use the included [painted models](assets/) and [motion examples](examples/README.md). For your own model, start with [preflight and reusable rigs](RIGS.md). The [agent guide](AGENT_GUIDE.md) covers Codex, Claude Code and stdio clients.

## Recommended stack

Use any of the three tools independently. They exchange GLB files, so you can replace a stage with your own tools or skip it when you already have the asset.

| Stage | Tool | What to pass on |
| --- | --- | --- |
| Model | [Sculta](https://github.com/wrong-nebula/sculta) | Name moving parts, place group pivots on their axes and export the full scene with `--scene` or MCP `scene=true`. |
| Texture | [Patina](https://github.com/rfdickerson/patina) | Apply a finish to the static model and bake a GLB with embedded textures. Keep the part names, hierarchy and origins intact. |
| Animate | [Motiva](REFERENCE.md) | Bind joints to the named parts, preview the motion and export an animated GLB. Save the `.motiva` file for revisions. |

For example, put a mesh named `disc` in the `Stand/Wheel` group in Sculta and place its pivot on the axle. Paint `disc` in Patina. In Motiva, spin the entire group about that pivot.

```text
wheel = joint("Stand/Wheel")
clip("drive", duration=1, loop=True)
wheel | spin(z, turns=2)
```

Change the finish and [rebind the same motion](AGENT_GUIDE.md#recommended-stack) to the new static GLB. The [three-server test](tests/test_mcp.py) checks that the axle stays 25 mm above the origin and the baked images survive export.

### Start with an existing GLB

With Python 3.11+ and a Motiva checkout, run these commands against your own static `robot.glb` and matching `robot.motiva`. Neither Sculta nor Patina needs to be installed.

```sh
python3 -m motiva inspect robot.glb --part '*'
python3 -m motiva eval robot.glb --motion robot.motiva --optimize --out out/robot.glb
```

For direct `.sculta` input, put `sculta` on PATH. To start with a complete example, try the [stamping press](#one-model-four-mechanisms).

## Try the demo

Visit the [live demo](https://rfdickerson.github.io/motiva/) or extract the [offline demo](https://github.com/rfdickerson/motiva/releases/download/v1.0.0/motiva-1.0.0-demo.zip) and open `motiva-demo/index.html`. The player prefers VP9 WebM and falls back to H.264 MP4. Switch between the three Patina robots, scrub Rook’s lamp along a 20 cm seam, compare three landings on Dock 07 and follow the four mechanisms on Pip. The videos show the optimized GLB exports. Each model has downloadable animation and a matching motion program. The robot models retain [Patina’s asset terms](ASSETS.md).

[Follow eight MCP calls](examples/workflow.json) from the initial Sculta model to a lower-detail animated game mesh. Use `auto_rig` for a first pass or `create_skeleton` to specify the exact hierarchy. The agent can save a pose with `define_pose`, assemble a loop with `create_motion`, drive an effector with `solve_ik`, then `retarget`, `preview` and `export`. Each authoring call returns editable Motiva code. Use the other five tools to check a model (`preflight`), explore it (`inspect`), run a program (`eval`), measure a pose (`sample`) and manage edits (`tx`).

## One model, four mechanisms

The [stamping press](examples/bench.sculta) models its pivots in Sculta. This complete motion program uses those pivots. The spindle advances 8 mm per turn, the ram pauses at full extension, and the handle settles after the second strike.

```text
units("mm")
wheel = joint("Pip/Flywheel")
spindle = joint("Pip/Spindle")
ram = joint("Pip/Ram", pivot=anchor("die", at="base"))
handle = joint("Pip/Handle")

clip("stamp", duration=4, fps=30, loop=True)
wheel | spin(y, turns=2, start=.2, end=3.8, ease="ease_in_out")
spindle | screw(z, pitch=8, turns=[(0,0), (1,-2), (3,-2), (4,0)])
ram | piston(z, stroke=-44, cycles=2, start=.4, end=3.6,
    dwell=.4, ease="ease_in", return_ease="ease_out")
handle | hinge(y, angle=64, start=.05, end=.5, ease="sine")
handle | hinge(y, angle=-64, start=3.05, end=4, ease=spring(cycles=2, damping=7))
```

Use [a reusable stroke](examples/sequence.motiva) to make the two strikes follow a single timing control. Each `use` scales the stroke to the period you give it. The expression `event("strike", 2)` follows the second strike when you retime the clip.

### Run from this directory

Python 3.11+ is enough for GLB inspection, motion, export and the MCP server. Direct `.sculta` input also needs `sculta` on PATH. For PNG and animated WebP previews, install NumPy and Pillow in the Python environment running Motiva. Optional installation with `python3 -m pip install '.[preview]'` adds the `motiva` command.

```sh
python3 -m motiva inspect examples/bench.sculta --part 'Pip/Flywheel'
python3 -m motiva eval examples/bench.sculta --motion examples/bench.motiva --out out/press.glb
python3 -m motiva sample examples/bench.sculta --motion examples/bench.motiva --joint ram --times 0 1 2.6 4
python3 -m motiva preview examples/bench.sculta --motion examples/bench.motiva --times 0 .5 1 3.5 --out out/press.png
```

The ram's working face should move from 91 mm to 47 mm on both strikes, then return to 91 mm. Pass `--out out/press.webp` for a moving preview. Choose fresh paths for every CLI or MCP export.

For a portable copy, run `python3 scripts/package.py`. The resulting `dist/motiva.pyz` contains the CLI and MCP server. Use `python3 /path/to/motiva.pyz mcp --root "$PWD"` in any project. Sculta and image dependencies remain optional.

### Connect an agent

Start the server with `python3 -m motiva mcp --root "$PWD"`. To register this checkout in Codex from the Motiva directory, use the launcher below. Choose the project containing your input models as the server root.

```sh
codex mcp add motiva -- "$PWD/motiva-mcp" --root "$PWD"
```

Once connected, try this prompt.

> Use Motiva to load examples/bench.sculta and examples/bench.motiva. Show me the two strikes and the spring return. Slow the piston extension by setting extend=.7, check the ram height at each new contact, and preview the result before exporting it.

### Bake a game asset

Use [reach.motiva](examples/reach.motiva) with the named Rook parts. The lamp target and pole control the shoulder and elbow. [drop.motiva](examples/drop.motiva) uses a root pivot at the pod’s base and a fixed floor at 0.18 m. The exporter includes contacts at their actual timestamps and writes impact speeds into animation `extras`.

```sh
python3 -m motiva eval assets/rook.glb --motion examples/constrained.motiva --optimize --budget constrained=11000 --out out/scan-game.glb --out out/scan-game.events.json --out out/scan-game.json
python3 -m motiva eval examples/drop.sculta --motion examples/drop.motiva --optimize --out out/cargo-game.glb --out out/cargo-game.json
```

The optional `--optimize` flag reduces keys and reports the triangle count, animation bytes, channels and keys per asset. It bounds local channel error at the original sample times to 0.1 mm and 0.05° for both spherical and normalized linear rotation interpolation. World-space error can grow along a joint chain. Use dense export for tighter contact matching. The JSON report measures the exported IK target error at 120 Hz. The separate event file lets engines handle loops and contact markers even if they discard glTF `extras`. Try the [Godot example](examples/godot/README.md) to see how to preserve contact times and switch clips.

### Run the Patina robots

The models below include Patina textures. The [asset terms](ASSETS.md) also apply to downloads from the demo.

| Model | Motion | Preview | Animated asset |
| --- | --- | --- | --- |
| Harbor Keeper HK-08 | [greet](examples/keeper.motiva) | [Wave and nod](https://rfdickerson.github.io/motiva/demos/keeper.webm) | [keeper.glb](docs/demos/keeper.glb) |
| Rook-12 | [signal and service](examples/rook.motiva) | [Tools](https://rfdickerson.github.io/motiva/demos/rook.webm) | [rook.glb](docs/demos/rook.glb) |
| Seabed Crawler | [survey](examples/crawler.motiva) | [Sampler and focus](https://rfdickerson.github.io/motiva/demos/crawler.webm) | [crawler.glb](docs/demos/crawler.glb) |

To rebuild a robot, keep the rig separate from the clip library. Both files use Motiva syntax.

```sh
python3 -m motiva eval assets/rook.glb --rig examples/rook.rig.motiva --motion examples/rook.clips.motiva --optimize --out out/rook-game.glb
```

To refresh models from a local Patina checkout, run `python3 scripts/build_robots.py --patina ../patina`. Add `--replace` only to replace changed copies. This staging helper can fall back to unpainted geometry. The [release checks](scripts/check_stack.py) require the painted references and run fresh Sculta and Patina builds.

### Build the offline demo

The checkout includes the rendered demo. To rerender, install the preview dependencies, Sculta and FFmpeg with libvpx-vp9 and libopenh264. Set `MOTIVA_H264=libx264` if using that encoder. Run these commands from the source directory.

```sh
python3 scripts/package.py
python3 scripts/build_demo.py
```

The generator writes twelve movies in both VP9 WebM and H.264 MP4, poster frames, optimized GLBs, source downloads, measured motion data and runtime to `docs/demos/`. It also writes dense exports for the IK and physics checks under `out/`. Pass one or more shot names such as `reach drop` to rebuild selected clips or `--index-only` to refresh the data and guides on an existing build. The entire `docs/` folder can be opened locally without a web server.

### Update the roadmap

Edit [ROADMAP.md](ROADMAP.md) and run `python3 scripts/build_roadmap.py` to refresh the [web version](docs/roadmap.html) and the downloadable Markdown. Only the page generator uses `markdown-it-py`. The generated page works offline.

## Scope and checks

Motiva animates rigid parts and nested joints in a single static scene. Each independently moving part needs its own mesh node. Auto-rigging uses named groups and origins. Fused meshes, skinned deformation and editing existing animations are outside v1. The [IK solver](IK.md) handles two-link chains and moving guides. [Baked physics](PHYSICS.md) handles a root body against one plane, including slopes, rebounds, friction and authored contact shapes. It does not solve tipping or collisions between bodies. Secondary motion is baked into rotation keys. The built-in software preview handles opaque triangle meshes with embedded textures.

Read the [1.x compatibility policy and migration examples](COMPATIBILITY.md), [roadmap](ROADMAP.md) and [v1.0 verification report](RELEASE.md). For the full release procedure, see [RELEASING.md](RELEASING.md).

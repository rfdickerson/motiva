# Motiva

Motiva is an animation language, CLI and MCP server for rigid 3D assemblies. Give it a static GLB with separate, named parts and a `.motiva` motion file. The result is a GLB with named clips and standard glTF translation and rotation channels. Playback needs no Motiva runtime.

**[Interactive demo](docs/index.html) · [Motion language](REFERENCE.md) · [MCP workflow](AGENT_GUIDE.md) · [Robot examples](examples/README.md) · [Roadmap to v1.0](ROADMAP.md)**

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

Open [docs/index.html](docs/index.html) in a browser with WebM or MP4 support. It works offline. Switch between the three Patina robots, scrub Rook’s lamp along a 20 cm seam, compare three landings on Dock 07 and follow the four mechanisms on Pip. The videos show the optimized GLB exports. Each model has downloadable animation and a matching motion program. The robot models retain [Patina’s asset terms](ASSETS.md).

[Follow eight MCP calls](examples/workflow.json) from the initial Sculta model to a lower-detail animated game mesh. Use `auto_rig` for a first pass or `create_skeleton` to specify the exact hierarchy. The agent can save a pose with `define_pose`, assemble a loop with `create_motion`, drive an effector with `solve_ik`, then `retarget`, `preview` and `export`. Each authoring call returns editable Motiva code. The other four tools are `inspect`, `eval`, `sample` and `tx`.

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
python3 -m motiva eval assets/rook.glb --motion examples/reach.motiva --optimize --out out/scan-game.glb
python3 -m motiva eval examples/drop.sculta --motion examples/drop.motiva --optimize --out out/cargo-game.glb --out out/cargo-game.json
```

The optional `--optimize` flag reduces keys and reports the triangle count, animation bytes, channels and keys per asset. It bounds local channel error at the original sample times to 0.1 mm and 0.05° for both spherical and normalized linear rotation interpolation. World-space error can grow along a joint chain. Use dense export for tighter contact matching. Playback needs a standard glTF animation player. Use the clip loop flag and event list in your engine if it does not read `extras` automatically.

### Run the Patina robots

This workspace has the [offline motion inspector](out/index.html), [robot reel](out/motiva.mp4) and the following local outputs. Open the inspector in a browser with WebM or MP4 support. Drag a curve or use the marker buttons to scrub, choose a channel and compare its value with the source. The viewer uses pre-rendered video, so it needs no server.

| Model | Motion | Preview | Animated asset |
| --- | --- | --- | --- |
| Harbor Keeper HK-08 | [greet](examples/keeper.motiva) | [Wave and nod](out/greet.mp4) | [keeper.glb](out/keeper.glb) |
| Rook-12 | [signal and service](examples/rook.motiva) | [Tools](out/signal.mp4) · [Hatch](out/service.mp4) | [rook.glb](out/rook.glb) |
| Seabed Crawler | [survey](examples/crawler.motiva) | [Sampler and focus](out/survey.mp4) | [crawler.glb](out/crawler.glb) |
| Pip | [stamp](examples/bench.motiva) | [Two strikes](out/stamp.mp4) | [bench.glb](out/bench.glb) |

To rebuild from a source checkout, stage local models from `../patina` or give `--patina /path/to/patina`. The script compares the mesh paths and joint assignments of Sculta and Patina when both are available. It will use the unpainted model if the named Patina bake is missing. Patina's example assets remain subject to its [asset terms](ASSETS.md). Local copies and renders under `assets/`, `docs/demos/` and `out/` are ignored by version control.

```sh
python3 scripts/build_robots.py
python3 -m motiva eval examples/bench.sculta --motion examples/bench.motiva --out out/bench.glb
python3 scripts/render_reel.py
python3 scripts/review.py
```

The bench command is for a fresh output directory. The reel script regenerates the demo videos using the preview dependencies and ffmpeg with `libvpx-vp9` and `libopenh264`. Set `MOTIVA_H264=libx264` for a build with that encoder. The inspector generator needs Sculta for Pip. To refresh changed robot copies or exports, use `python3 scripts/build_robots.py --replace`.

### Build the offline demo

After staging the robots, install the preview dependencies and provide Sculta and ffmpeg as above. Run these commands from the source directory.

```sh
python3 scripts/package.py
python3 scripts/build_demo.py
```

The generator writes the eight movies in both VP9 WebM and H.264 MP4, poster frames, optimized GLBs, source downloads, measured motion data and runtime to `docs/demos/`. It also writes dense exports for the IK and physics checks under `out/`. Pass one or more shot names such as `reach drop` to rebuild selected clips or `--index-only` to refresh the data and guides on an existing build. The entire `docs/` folder can be opened locally without a web server.

### Update the roadmap

Edit [ROADMAP.md](ROADMAP.md) and run `python3 scripts/build_roadmap.py` to refresh the [web version](docs/roadmap.html) and the downloadable Markdown. Only the page generator uses `markdown-it-py`. The generated page works offline.

## Scope and checks

This release handles rigid parts and nested joints. It expects a single static scene, with each independently moving component addressable as a mesh node. Auto-rigging uses named groups and origins. Fused meshes, skinned deformation and editing existing animations are outside this release. IK solves a two-link chain. The physics model supports gravity, spin, rebounds and friction for a root pivot against one horizontal plane. It has no mesh-to-mesh collision or tipping. Springs are analytic timing functions. The preview is a local software renderer for opaque triangle meshes with embedded textures.

Run the unit and stdio tests with `python3 -m unittest discover -v`. Preview tests use the optional dependencies. The three-server test runs when `sculta`, `sculta-mcp` and `patina` are on PATH. With the robot outputs present, the following independent check imports the GLBs into a fresh background Blender process and compares the joint poses at every exported time.

```sh
blender -b --factory-startup --python-exit-code 1 -P scripts/check_blender.py
blender -b --factory-startup --python-exit-code 1 -P scripts/check_blender.py -- --game
```

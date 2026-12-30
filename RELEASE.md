# Motiva 1.0.0

[Try the demo](https://rfdickerson.github.io/motiva/) · [Download the release](https://github.com/rfdickerson/motiva/releases/tag/v1.0.0) · [Read the language reference](https://github.com/rfdickerson/motiva/blob/v1.0.0/REFERENCE.md) · [Connect an agent](https://github.com/rfdickerson/motiva/blob/v1.0.0/AGENT_GUIDE.md)

Motiva turns a static, named GLB and a motion program into an animated game asset. The CLI and 13 MCP tools share the same authoring language. The release adds model diagnostics, reusable rigs, sequence timing, constrained two-link IK, baked contact and secondary motion, per-clip byte budgets and portable event manifests.

## Choose a download

- **motiva-1.0.0.pyz** contains the CLI and stdio MCP server. Run `python3 motiva-1.0.0.pyz --help` or `py -3 motiva-1.0.0.pyz --help` on Windows. Python 3.11+ is required. Install NumPy and Pillow in the same environment for image previews.
- **motiva-1.0.0-py3-none-any.whl** installs the `motiva` and `motiva-mcp` commands with pip. Choose the wheel or the portable file.
- **motiva-1.0.0-demo.zip** opens offline. Extract it and open `motiva-demo/index.html`. The player prefers VP9 WebM and includes MP4 as a fallback.
- **motiva-1.0.0-godot.zip** contains a working Godot project with Rook. Extract the whole folder, open `examples/godot/project.godot`, run the scene and press Space to switch clips.
- **Source code** includes the static models, example motion programs, contracts and tests. The [Patina robot terms](https://github.com/rfdickerson/motiva/blob/v1.0.0/ASSETS.md) apply to the models and related example assets.

Verify the five uploaded files with `sha256sum -c SHA256SUMS` in the download folder. On Windows compare `Get-FileHash -Algorithm SHA256 .\motiva-1.0.0.pyz` with the corresponding line. GitHub packages the source archives separately.

## Verification report

The [clean builds](https://github.com/rfdickerson/motiva/actions/runs/52831333858) tested the 1.0.0 runtime on Ubuntu and Windows. Both passed the authoring, integration and delivery suites. See the [tagged builds](https://github.com/rfdickerson/motiva/actions/workflows/check.yml?query=branch%3Av1.0.0) for the final test counts, including the additional offline link check. Each job built the portable file from source and compared it byte for byte with the downloadable runtime. [Release instructions](https://github.com/rfdickerson/motiva/blob/v1.0.0/RELEASING.md) cover the player checks, packaging and the per-platform JSON reports.

| Environment | Versions tested |
| --- | --- |
| Ubuntu 24.04 x86-64 | Python 3.12.16, Node 22.23.5, FFmpeg 6.1.1 (7:6.1.1-3ubuntu5) |
| Windows Server 2022 x64 (10.0.20348) | Python 3.12.10, Node 22.24.0, FFmpeg 9.1.0 |
| Both clean builds | Sculta 0.6.0, Patina 1.1.0, NumPy 2.6.0, Pillow 13.0.0, jsonschema 4.26.0, Khronos glTF Validator 2.0.0-dev.3.10 |
| Local engine and media checks, Fedora 45 x86-64 | Blender 5.3.1, Godot 4.8.stable.official.6b1d9928d, Python 3.15.3, NumPy 2.5.5, Pillow 12.3.0, FFmpeg 9.0.3, Sculta 0.6.0, Patina 1.1.0 |

### Authoring and model revisions

- Before installing either companion tool, the packaged CLI and MCP server exported identical animations from a static Assimp fixture with Python site packages disabled and an empty PATH. Blender and Assimp fixtures checked shared mesh instances, origins, hierarchy, image preservation and duplicate names.
- Fresh Sculta scenes and Patina bakes were compared with the painted Rook, Harbor Keeper and Seabed Crawler assets. Ten variants, including lightweight Rook, passed the binding, axis, world pivot and marked pose checks. The integration test requires the textured references. Rejected remaps preserve the active rig.
- The eight calls shown on the demo page produced a Rook with 28,072 triangles, two clips, five channels and 333 optimized keys. Replaying the saved motion through the CLI yielded identical GLB bytes on each system. The marker manifest matched the clip report. All six original v0.2 motion examples ran unchanged.
- The [compatibility checks](https://github.com/rfdickerson/motiva/tree/v1.0.0/contracts) exercised the grammar, compared all 13 MCP input schemas and validated version 1 reports, export replies and events. See the [1.x policy and migration guide](https://github.com/rfdickerson/motiva/blob/v1.0.0/COMPATIBILITY.md).

### Motion and playback

| Check | Measured result |
| --- | --- |
| Pip press | With 1.6 s and 2.1 s periods, the die reached 47 mm at both strike markers. The flywheel made two turns and the handle returned to zero. |
| Rook constrained lamp | Across the entire optimized clip, 601 world-space samples at 120 Hz gave a maximum target error of 0.637 mm or less. In Godot, maximum error on the 20 cm seam was 0.453 mm or less. Budget was 1 mm. |
| Dock 07 on a 13° pad | All five impact timestamps agreed at 30 and 60 fps, dense and optimized. Checking the four boots at 240 Hz plus every key and impact gave at most 0.000178 mm penetration. Budgets were 1 ms and 1 mm. |
| Antenna | After the 0.82 s stop, the tip swung past −16° and back past +8°. It finished within 0.005° of rest at both rates without live physics. |
| Khronos validator | Twelve dense and twelve optimized GLBs passed with zero errors and zero warnings on both runners. |
| Blender | 3,676 sampled poses across 26 clip imports passed. Dense world error was at most 0.00035 mm and 0.000051°. Optimized local error stayed below 0.1 mm and 0.05° at the sampled times. |
| Godot | All 13 clips passed in both modes. Rook switched between signal and service, reset unused channels and delivered every marker once per crossing over two loops, including skipped frames. |
| Browser media | All 12 WebM and 12 MP4 previews decoded at 960 × 720 with the expected frame counts. |

**Import caveat.** A fixed-rate importer can move an off-frame contact. Godot’s default resampling moved a test landing by about 18 mm even at 120 Hz. The included player restores the exact baked keys once at import. The figures above use that player. Check your own engine’s resampling and compression settings.

### Encoded animation bytes

The optimized exports use **71,240 bytes** of animation data across the test set, down from 137,204 dense bytes. Geometry, images and container overhead are excluded. All 13 clips met the [published budgets](https://github.com/rfdickerson/motiva/blob/v1.0.0/examples/budgets.json) on both systems.

| Asset and clip | Optimized bytes | Limit |
| --- | ---: | ---: |
| Keeper · greet | 10,032 | 11,000 |
| Rook · signal | 13,160 | 14,000 |
| Rook · service | 3,220 | 4,000 |
| Crawler · survey | 8,312 | 9,000 |
| Rook · reach | 9,180 | 10,000 |
| Dock 07 · drop | 1,256 | 1,400 |
| Dock 07 · soft | 628 | 750 |
| Dock 07 · hard | 1,980 | 2,200 |
| Pip · stamp | 5,772 | 6,000 |
| Dock 07 · slope | 1,208 | 1,400 |
| Rook · antenna | 2,260 | 2,500 |
| Rook · constrained | 10,060 | 11,000 |
| Pip · sequence | 4,172 | 4,600 |

Motiva 1.0 targets rigid assemblies. The contact model handles one stationary plane per body. Skin deformation, ragdolls, tipping and body-to-body collisions are outside this release.

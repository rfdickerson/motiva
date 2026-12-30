# Reproduce the Motiva 1.0 checks

Use a fresh checkout of the tag, with the included static GLBs under `assets/`. The [version matrix and measured results](RELEASE.md) identify the tools used for this release. The [GitHub Actions workflow](.github/workflows/check.yml) repeats the authoring and validation steps on Windows and Linux. Player tests run separately on Linux. The commands below use a POSIX shell in the repository root.

## Check the authoring tools

Use an isolated Python environment with pip and setuptools 68 or newer. Install FFmpeg including ffprobe for the gallery tests and Node.js for Khronos validation.

```sh
export PYTHONUTF8=1
python3 -m pip install numpy Pillow jsonschema markdown-it-py
python3 scripts/package.py
python3 scripts/check_runtime.py --standalone
python3 scripts/check_contract.py
python3 -m unittest tests.test_preflight -v
```

The standalone test runs the copied portable package in a new project without site packages or binaries on PATH. It checks that the runtime bundled in the demo is current. To test the full stack, install the pinned x86-64 binaries with the following script. It downloads releases into `build/deps`, verifies the embedded SHA-256 values and writes only the required executables to `build/tools`. Alternatively, use your own installations on PATH.

```sh
python3 scripts/ci_companions.py
export PATH="$PWD/build/tools:$PATH"
python3 scripts/check_runtime.py
python3 scripts/check_stack.py
python3 scripts/check_contract.py --robots
python3 -m unittest discover -v
```

Review the output for skipped tests. The stack test requires the painted GLBs and the detailed Sculta source files for all three robots. The workflow test replays [eight calls](examples/workflow.json) from a new session and compares the result with a CLI rebuild from the saved source.

## Verify delivery and playback

```sh
python3 scripts/check_game.py
npm install --prefix build/validate --ignore-scripts --no-fund --no-audit gltf-validator@2.0.0-dev.3.10
node scripts/validate.cjs
blender -b --factory-startup --python-exit-code 1 -P scripts/check_blender.py -- --suite build/check
godot --headless --path examples/godot -- --check "$PWD/build/check/dense"
godot --headless --path examples/godot -- --check "$PWD/build/check/game"
```

The first command writes dense and reduced exports, event manifests and `metrics.json` to `build/check`. A budget violation fails the build. The validator writes `validator.json`. The CI artifacts include both reports plus `standalone.json`, `workflow.json` and `stack.json` per platform. Inspect the two Godot runs for `Godot playback failures: 0` and Blender for 26 passing clip checks. See the [import notes](examples/godot/README.md) before using an engine’s automatic resampling.

## Assemble the release

When preparing a new release, set the version in `motiva/__init__.py` and `pyproject.toml`, review [contract changes](contracts/README.md), refresh the report and update versioned links. Regenerate the website runtime and guides before the checks above. Use `python3 scripts/build_demo.py` without `--index-only` when motion, models or rendering have changed. Full rendering needs the [video encoders](README.md#build-the-offline-demo).

```sh
python3 scripts/package.py
python3 scripts/build_roadmap.py
python3 scripts/build_demo.py --index-only
node --check docs/site.js
SOURCE_DATE_EPOCH=1577836800 python3 -m pip wheel --no-build-isolation --no-deps --no-index --wheel-dir dist .
python3 scripts/package_release.py
(cd dist/release && sha256sum -c SHA256SUMS)
```

The Godot archive includes the tracked example project, its matching GLB, event manifest and asset credits. The offline archive mirrors the public `docs/` tree. Open its extracted `index.html` and run the extracted Godot example before publishing. When main passes, tag the verified commit, attach the six files in `dist/release/` to the corresponding GitHub release and compare the published digests. GitHub Pages serves `/docs` from main.

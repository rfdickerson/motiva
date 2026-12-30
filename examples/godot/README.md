# Switch Rook’s clips in Godot

Open `examples/godot/project.godot` in Godot 4.8 and run the main scene (F5). The project works in the Motiva source tree or the extracted [Godot download](https://github.com/rfdickerson/motiva/releases/download/v1.0.0/motiva-1.0.0-godot.zip). Keep the extracted folders together. The player reads `../../docs/demos/rook.glb` and `rook.events.json` at startup. No Python installation, physics simulation or Motiva plug-in is needed.

Press **Space** to switch between `signal` and `service`. Watch the latest marker beside the clip name. The signal clip scans and presents the claw. Service returns the claw to rest before opening the hatch.

## Using the example in a game

- [player.gd](player.gd) loads the GLB through `GLTFDocument` and plays standard translation and quaternion tracks. Restoring each joint’s rest transform on a switch clears channels omitted by the next clip.
- [events.gd](events.gd) reads elapsed seconds before and after an update. It delivers every marker in the interval `(before, after]` once, even if a slow frame crosses a loop boundary. Initialize from just before zero to include a marker at zero. Handle deliberate seeks separately if you want to skip events.
- [samplers.gd](samplers.gd) copies the baked times and values into `AnimationPlayer` once at load. Godot’s regular import grid can move a contact between frames. In testing, even a 120 Hz grid displaced a pod landing by about 18 mm. The helper is specific to Motiva’s tightly packed, single-buffer GLBs with linear float position and rotation channels.

For an exported game, place the model and manifest inside the project or in your own asset store, update the path in `_ready` and include the original files in the export. If you use an engine import pipeline, verify it preserves the off-frame keys before removing the sampler helper. The [robot asset terms](https://github.com/rfdickerson/motiva/blob/v1.0.0/ASSETS.md) apply.

## Check all clips

From the full source tree, put Sculta and Godot on PATH. Substitute the path of your Godot executable for `godot` if needed.

```sh
python3 scripts/check_game.py
godot --headless --path examples/godot -- --check "$PWD/build/check/dense"
godot --headless --path examples/godot -- --check "$PWD/build/check/game"
```

A passing run ends with `Godot playback failures: 0` for each set. The checks cover clip switching, two cycles of each loop, jumping across markers, repeated timestamps, loop closure, the lamp’s world position during contact and the pod and press at impact.

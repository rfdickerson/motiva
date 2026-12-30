# Motiva 1.x compatibility

A v1 motion file and a v1 agent workflow should continue to work on later 1.x releases. Keep the static GLB, rig, clips and any texture or modeling sources you need in version control. Pin the exact Motiva and companion versions for repeatable builds.

## What is stable

| Interface | 1.x promise |
| --- | --- |
| [Grammar](contracts/grammar.ebnf) and [reference](REFERENCE.md) | Accepted v1 forms, meaning of arguments, selector and path rules, units, axis conventions, clip times and event ordering remain supported. |
| CLI and [MCP tools](contracts/mcp-tools.json) | Existing command flags and all 13 tool names, accepted arguments, defaults and required result fields keep their meaning. Calls must use the published types. Discovery descriptions and human-readable diagnostics may change. Branch on diagnostic codes. |
| [Export contracts](contracts/README.md) | Read the top-level `schema` field. Version 1 covers `motiva.report/1`, `motiva.export/1` and `motiva.events/1`. Existing required fields and units retain their meaning. Times in the manifest are seconds. Keep repeated names in time order. |
| GLB | Rigid glTF 2.0 assets with named clips and ordinary translation and rotation channels remain playable independently. Node and accessor indices, key counts, sampling density, encoded byte counts and preview pixels can change. |

Patch releases may correct defects or reject invalid input. Minor releases may add optional fields, verbs, commands and tools. Readers should ignore unfamiliar optional response fields, send only supported arguments and reject unknown schema majors explicitly. Removing a supported form, adding a required input or changing a default incompatibly requires a major release and a migration guide. A breaking report change requires a new schema identifier. Python implementation modules and helper scripts are internal. Floating-point roundoff and key reduction can vary between versions. Recheck your contact and byte budgets after upgrades.

## Migration from v0.2

The original [press](examples/bench.motiva), [Rook](examples/rook.motiva), [Keeper](examples/keeper.motiva), [Crawler](examples/crawler.motiva), [reach](examples/reach.motiva) and [drop](examples/drop.motiva) programs still run unchanged. Keep your existing `--motion` invocation or split the declarations at the first clip. The two forms below build the same Rook animation.

```sh
python3 -m motiva eval assets/rook.glb --motion examples/rook.motiva --out out/full.glb
python3 -m motiva eval assets/rook.glb --rig examples/rook.rig.motiva --motion examples/rook.clips.motiva --out out/split.glb --out out/split.events.json
```

On MCP, the second form uses `rig_file` and `motion_file` on `eval`. Existing single-file calls still work. When a model changes, start with `preflight`, then run `retarget` with `dry_run=true` and check `binding_diff` before committing a remap. The [rig guide](RIGS.md) shows how to resolve ambiguous selectors.

For engines that discard animation extras, add an output ending in `.events.json` as above. The existing `.json` suffix still requests the full report. For example, a Rook signal listener reads `clips[0].markers` from the [manifest](docs/demos/rook.events.json) and receives `scan` at 1.39 s and `present` at 3.41 s on each loop. A clip can also have several markers with the same name, as in the [press sequence](examples/sequence.motiva).

## Supported matrix

| Path | Requirements | Verification |
| --- | --- | --- |
| Standalone CLI and stdio MCP | Linux x86-64 or Windows x64, Python 3.11+ | Isolated portable package on both systems, no companion tools, Blender and Assimp static fixtures |
| Preview and eight-call workflow | NumPy ≥1.24, Pillow ≥10, Sculta for direct `.sculta` input | CLI and MCP replay from a fresh directory on both systems |
| Three-tool stack | [Sculta](https://github.com/wrong-nebula/sculta) and [Patina](https://github.com/rfdickerson/patina) on PATH | Fresh modeling and texture builds plus the painted references on both systems |
| Engine checks | Standard glTF 2.0 player | Blender and Godot on Linux, dense and optimized exports |

See the [release report](RELEASE.md) for the exact tested versions. The OS matrix describes the authoring tools. A game playing the exported GLB does not need Python or these tools.

# Motiva 1 compatibility checks

| File | Covered interface |
| --- | --- |
| [grammar.ebnf](grammar.ebnf) | Statements, expressions, function calls and motion verbs in a UTF-8 `.motiva` file. The [language reference](../REFERENCE.md) gives argument semantics and limits. |
| [mcp-tools.json](mcp-tools.json) | All MCP tool names mapped to their exact `inputSchema` from `tools/list`. |
| [events.schema.json](events.schema.json) | `motiva.events/1` for the portable `.events.json` manifest. Marker times are seconds. Impact speed is metres per second. |
| [report.schema.json](report.schema.json) | `motiva.report/1` for the `.json` export and the `eval` report. Joint pivots and IK distances use the report's `units`. |
| [export.schema.json](export.schema.json) | `motiva.export/1` for the MCP `export` result. Paths are relative to the server root. |

Each delivery schema is self-contained JSON Schema Draft 2020-12. Select the schema by the exact `schema` field before reading a file. Read `game` when optimization or a byte budget was requested. The per-clip `animation_bytes` counts the bytes of the encoded animation buffers, including shared clocks once. `ik_playback` appears for clips with IK when these metrics are requested. It gives the worst sampled residual after GLB export. Inspect the authored `clips[].ik` diagnostics separately to distinguish an intentionally clamped reach from interpolation error.

Use these checks from the repository root. Only the checker depends on `jsonschema`. It writes its test exports to temporary directories.

```sh
python3 -m pip install "jsonschema>=4.18"
python3 scripts/check_contract.py
```

The [rotor](rotor.motiva) and [reach](reach.motiva) examples exercise every grammar call on the checked-in Blender and Assimp models. The check compares live MCP input schemas with the snapshot and validates both the actual files and serialized MCP replies. It runs dense, byte-budgeted dense and optimized builds. The event list must agree with the source report and GLB markers in each build.

Use `python3 scripts/check_contract.py --robots` to also require `assets/rook.glb` and replay Rook's signal, service and constrained inspection clips. For an intentional MCP change, review compatibility and run `python3 scripts/check_contract.py --update-tools`. This rewrites only the input schema snapshot. Review the file diff and run the normal check again before releasing.

# Motiva roadmap to v1.0

**Delivered in [Motiva 1.0.0](https://github.com/rfdickerson/motiva/releases/tag/v1.0.0).** The milestones below were implemented together for the first stable release. Read the [verification report](RELEASE.md) for the measured results and the [compatibility policy](COMPATIBILITY.md) for the 1.x guarantees.

**The v1.0 goal** is to let an agent animate a rigid game asset, revise its model or finish, and rebuild the same clips from files in version control. A player should be able to run those clips in a game without installing any authoring tools.

## Three independent tools

The recommended stack is [Sculta](https://github.com/wrong-nebula/sculta) for modeling, [Patina](https://github.com/rfdickerson/patina) for texturing and Motiva for animation. The shared input is a static GLB with separate moving parts, predictable names and useful pivots. Each tool owns its own source files and release schedule.

Every milestone needs two paths through the tests. The standalone path starts with a GLB from another modeler and runs with both companion tools absent. The integration path builds a Sculta assembly, textures it in Patina and reuses the original motion on the textured model. Optional metadata can improve matching. A supported GLB must still work without it.

## Shipped in v0.2

The [motion language](REFERENCE.md) supports hierarchical rigid joints, reusable poses, mechanical motions, easing, springs, two-link IK and baked flight and contact with a horizontal plane. At v0.2 the CLI and 12 MCP tools supported inspection, editing, previews and export. Key reduction checked **local** transforms at the original sample times. Version 1.0 adds world-space checks, game playback tests and a thirteenth [MCP tool](AGENT_GUIDE.md) for model preflight.

## Completed milestones

The original milestone numbers identify groups of work. Each release check below passed for v1.0.0.

### v0.3 · Reliable model imports

Add a preflight report for names, units, pivots, unsupported data and ambiguous bindings. Return the same diagnostic codes through the CLI and MCP so an agent can fix a model before writing files.

**Release check.** Import static fixtures from Blender and a second independent exporter with no Sculta metadata. Verify rest transforms, shared mesh instances and embedded image bytes. A duplicate name must yield usable paths or a precise instruction to rename the parts.

### v0.4 · Reusable rigs across revisions

Separate reusable joint bindings from clip definitions. Let agents preview a binding change, see missing or moved pivots, and supply explicit replacements. Keep name and path matching available even if a tool provides stable part IDs.

**Release check.** Replay one motion library on the detailed, lightweight and textured versions of Rook. For Rook, Harbor Keeper and Seabed Crawler, run the full three-tool workflow and compare joint axes, world pivots and marked poses. A missing painted asset must fail the integration check. A rejected remap must leave the active rig intact.

### v0.5 · Motion composition

Add reusable sequences, time offsets, repeats and mirrored motion. Give agents a way to synchronize mechanisms to a named event and to detect two motions trying to control the same channel.

**Release check.** Author one press stroke on Pip, reuse it twice, then change the cycle length once. Both strike events must follow the die, the flywheel must keep its turn count, and the handle must return to rest at the loop boundary.

### v0.6 · Constrained inverse kinematics

Add hinge axes, angle limits and moving targets. Report the joint that prevented a reach, the worst frame and the remaining distance. Measure end-effector error after key reduction.

**Release check.** Sample Rook’s exported inspection clip at 120 Hz, including times between keys. Keep the lamp within 1 mm of its 20 cm seam in world space throughout contact. A target beyond a joint limit must produce a reproducible diagnostic or an explicitly requested clamped pose.

### v0.7 · Baked contact and secondary motion

Extend the existing floor model with authored collision shapes, tilted surfaces and damped secondary motion. Bake the resulting transforms and contact events into the asset build.

**Release check.** Land the Dock 07 pod on a sloped pad and settle Rook’s antenna after a sudden stop. Rebuild at 30 and 60 fps. Impact times must agree within 1 ms and the pod’s feet must penetrate the pad by less than 1 mm. Verify playback with live physics disabled.

### v0.8 · Game engine delivery

Add per-clip size budgets, a portable event manifest for importers that discard animation `extras`, and a small game project that demonstrates clip switching, loops and event handling.

**Release check.** Run dense and optimized assets through the Khronos glTF Validator with zero errors. Test playback in Blender and a headless Godot project. Switch between Rook’s signal and service clips, play two loops and fire each crossed marker exactly once, including when a frame skips over a marker.

### v0.9 · Compatibility candidate

Freeze the proposed v1 grammar, MCP schemas and export report. Publish migration examples, a compatibility matrix and setup instructions for the CLI and agent clients.

**Release check.** On clean Linux and Windows installations, replay the documented eight-call MCP workflow from a fresh session. Rebuild its exported motion through the CLI and compare clips, tracks and events. Run the v0.2 examples unchanged or provide a tested migration for each breaking change.

## v1.0 release criteria

- Both the standalone and three-tool test suites pass on every supported platform. Integration runs use real textured assets.
- The reference assets meet their published contact, loop, event and animation-size budgets in the target players.
- The grammar, MCP tools and export reports have a published 1.x compatibility policy. Every documented example can be reproduced from the release package or its linked example files.
- The release includes a versioned runtime, checksums, an offline demo and a report of the exact tool and engine versions tested.

**Scope after v1.0.** Deforming character skins, facial animation, ragdolls and a general-purpose physics engine are separate areas to explore. The v1.0 scope is rigid assemblies such as robots, vehicles, props and machinery.

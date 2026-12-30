"""Short topics for agents. Also exposed as MCP resources."""
TOPICS = {
    "quickstart": {
        "recommended_stack": {
            "model": "Sculta — https://github.com/wrong-nebula/sculta",
            "texture": "Patina — https://github.com/rfdickerson/patina",
            "animate": "Motiva can run alone on a named static GLB. Keep part paths and pivots intact across tools.",
        },
        "workflow": [
            'inspect(source="model.glb", part="*") opens a rest scene. Direct .sculta input requires the Sculta CLI.',
            'auto_rig() or create_skeleton(joints=...) replaces the rig and clears motion. Review the returned code.',
            'define_pose stores offsets. create_motion appends a clip. solve_ik appends a two-link reach.',
            'Or use eval(code=..., preview=true) to append Motiva directly. Omit source to keep edits.',
            'sample(times=[0,1]) checks world pivots. preview renders baked poses. tx(action="undo") rolls back an edit.',
            'retarget(source="painted.glb", mapping=...) transfers the active motion to a revised model.',
            'export(paths=["out/animated.glb","out/clip.motiva"], optimize=true) writes new files. Use root-relative paths.',
        ],
        "example": 'wheel = joint("Pip/Flywheel")\nclip("run", duration=2, loop=True)\nwheel | spin(y, turns=2, ease="ease_in_out")',
        "editing": 'inspect(code=true) returns editable source. eval(motion_file="run.motiva") loads motion. eval(find=..., code=...) replaces one exact match. Use dry_run=true to test an edit without committing.',
    },
    "composition": {
        "example": 'sequence("press", 1)\nram | piston(z, stroke=-44)\nmark("hit", .5)\nclip("pair", 4)\nuse("press", at=.4, repeat=2, period=1.6)\nmark("release", event("hit",2)+.1)',
        "reuse": 'Declare sequences after joints and before clips. Each scalar starts at zero. Set period in seconds, remap=[(left,right)] and mirror=x to reflect offsets across the YZ plane.',
        "conflicts": 'Overlapping sequence channels fail unless blend="add". Direct pipes stay additive and flag overlapping intervals. event("name", occurrence=1) returns a previous mark in this clip.',
    },
    "rigging": {
        "inspect": "preflight(source=...) reports import codes, selectors and pivots without changing the session. Use eval(rig_file=..., motion_file=...) to reuse declarations. retarget(dry_run=true) reports binding_diff before commit.",
        "input": "Use a named static scene with separate mesh nodes. Both tools accept source or use the active model. They replace the whole rig, poses and clips. Try dry_run=true to inspect the proposed code first.",
        "auto_rig": "Derive joints from the scene hierarchy, group pivots and loose mesh centers. Check generated names and pivots. A group of leaf meshes moves together. Use explicit joints to separate it.",
        "create_skeleton": {
            "source": "examples/bench.sculta", "units": "mm",
            "joints": [
                {"name": "base", "pivot": [0, 0, 0]},
                {"name": "wheel", "parent": "base", "parts": "Pip/Flywheel"},
                {"name": "ram", "parent": "base", "parts": "Pip/Ram", "pivot": "base"},
            ],
        },
        "bindings": "Give each joint a unique identifier. Optional parent names link joints. Omit parts for a virtual joint. parts and exclude accept a selector or list. pivot accepts a world rest point, origin, center or base. See grammar for anchor expressions.",
        "retarget": 'retarget(source="variant.glb", mapping={"wheel":{"parts":"Machine/Wheel","pivot":"origin"}}) replaces the entire wheel binding. A selector alone sets parts with default pivot. Repeat any required exclusions or explicit pivot.',
        "transfer": "Keep labels, parents, authoring units and clips. Unmapped selectors and anchors must still resolve. IK solves again. World targets and explicit coordinates keep their values. Check reach and pivots. For unchanged names and units use eval(source=..., rebind=true).",
    },
    "poses": {
        "example": [
            {"name": "auto_rig", "arguments": {"source": "examples/bench.sculta"}},
            {"name": "define_pose", "arguments": {
                "name": "press", "transforms": [
                    {"joint": "ram", "translation": [0, 0, -44]},
                    {"joint": "handle", "rotation": [0, 64, 0]},
                ],
            }},
            {"name": "create_motion", "arguments": {
                "name": "strike", "duration": 2, "loop": True,
                "keyframes": [{"time": 0, "pose": "rest", "ease": "ease_in"},
                              {"time": 1, "pose": "press"}, {"time": 2, "pose": "rest"}],
                "code": "flywheel | spin(y, turns=1)",
            }},
        ],
        "source": 'pose("press", [(ram,(0,0,0),(0,0,-44)), (handle,(0,64,0))])\nclip("strike",2,loop=True)\nplay([(0,"rest","ease_in"), (1,"press"), (2,"rest")])\nflywheel | spin(y, turns=1)',
        "define_pose": "Use local XYZ degrees and/or displacement in scene units. Omitted joints return to rest. Each joint occurs once. The tool inserts definitions before clips. The built-in rest pose is all zero.",
        "create_motion": "Supply keyframes, code or both. Code is a clip body without a clip header. Use one play sequence with at least two increasing times and one nonzero offset. ease controls play. Per-key ease applies to the following segment. Defaults are smooth, 30 fps and loop=false.",
        "edits": "Structured tools return the full editable code. dry_run=true validates without committing. Preview a specific clip by name after committing.",
    },
    "grammar": {
        "frame": "Sculta right-handed Z-up. Axes x, y, z or a nonzero vector. Angles in degrees, time in seconds. Units default to source metadata or m. Choose m, cm, mm, in or ft before the first joint or anchor.",
        "rig": [
            'units("mm")',
            'arm = joint("Robot/Arm", exclude="claw*")',
            'grip = joint("claw*", parent=arm, pivot=anchor("wrist_pin"))',
            'pivot is a world rest point, "origin" (single selection default), "center" (multiple default) or "base". anchor("pin", at="origin") reads a modeled pivot. Omit parts for a virtual parent.',
            'Quote names or paths, case sensitive. * and ? globs or lists select groups and mesh nodes. Each mesh may have one owner. Declare parents before children.',
        ],
        "motion": [
            'clip("wave", duration=2, fps=30, loop=True)',
            'arc = [(0,0), (.6,35), (1.1,20), (2,0)]',
            'arm | rot(x, arc, ease="sine", limits=(-5,40))',
            'grip | move(z, arc, gain=.25) | rot(y, arc, gain=-1)',
            'mark("peak", at=.6)',
            'A new clip starts at rest. Ordinary channels add in the parent rest frame. Declare constants with =. Arithmetic + - * /, pi, sin, cos, radians, sqrt. # comments.',
        ],
        "more": 'Declare pose(...) before clips and play(...) inside one. Use tip | ik(...) for a world target or root | ballistic(...) for baked gravity. See poses, ik and physics.',
    },
    "mechanisms": {
        "examples": [
            'wheel | spin(y, turns=-2, ease="ease_in_out")',
            'nut | screw(z, turns=[(0,0),(1,3),(2,0)], pitch=4)',
            'rod | piston(z, stroke=35, cycles=2, extend=.3, dwell=.1, ease="ease_in", return_ease="ease_out")',
            'gate | hinge(x, angle=85, start=0, end=1, ease=spring(cycles=2, damping=7))',
            'rail | slide(y, distance=-100, start=.5, end=2)',
        ],
        "span": "start and end default to the whole clip. A finished action holds. Add a reverse action to close a loop. Spin and screw accept signed revolutions or time/turns keys instead of a span.",
        "screw": "Linear travel is turns times signed pitch in scene units. Rotation and travel use the same ease.",
        "piston": "Full out-and-back strokes. dwell seconds at full travel per cycle. extend is the fraction of moving time spent extending (default .5).",
    },
    "dynamics": {
        "ease": ["linear", "ease_in", "ease_out", "ease_in_out", "smoother", "sine", "spring(cycles=2, damping=7)"],
        "segments": 'Use ease="sine" for the channel, or specify each departing key as (time, value, "ease_out"). smooth = ease_in_out. in and out are short aliases. Spin defaults to linear, piston to sine, other eased actions to smooth.',
        "spring": "Use a spring expression in Motiva code. Structured ease fields accept names. 1–12 oscillations per transition. Damping 1–40, higher settles faster. Overshoot extrema are baked and tested against individual channel limits.",
        "loops": "Loop endpoints must match in displacement and orientation. A full turn closes. Keep endpoint velocities consistent when authoring cycles.",
    },
    "ik": {
        "hinges": "Set axes=(x,x), limits=((-110,10),(-15,85)) for hinge axes and angle intervals in degrees. With target_joint=guide, target keys are offsets in its moving frame. In solve_ik, give arrays and the guide name. Check ik_playback at 120 Hz after optimized export.",
        "setup": 'With Patina assets staged, eval(source="assets/rook.glb", motion_file="examples/reach.motiva") loads probe > elbow > lamp.',
        "solve_ik": {
            "name": "seam", "duration": 1, "effector": "lamp", "pole": [-.823, -.70, 1.4],
            "target": [{"time": 0, "point": [-.823, .52, 1.34]}, {"time": 1, "point": [-.823, .52, 1.14]}],
            "ease": "sine",
        },
        "source": 'clip("seam", 1)\nlamp | ik(target=[(0,(-.823,.52,1.34)), (1,(-.823,.52,1.14))], pole=(-.823,-.70,1.4), ease="sine")',
        "inputs": "solve_ik appends one clip. Use a fixed target or two or more increasing keys with optional outgoing ease. Target and pole are world points in scene units. Place the pole toward the desired elbow bend, off the shoulder-to-target line.",
        "constraints": "Use two nonzero links. IK controls the rotations of the effector's parent and grandparent. Keep elbow and tip translations fixed. The tip can rotate and the shoulder can move. Use eval or create_motion code to combine actions.",
        "check": 'sample(clip="seam", joint="lamp", times=[0,.5,1]) returns world pivots and IK target errors. Unreachable samples fail by default. Set unreachable="clamp" for nearest reach and check clips[].ik[].max_error in scene units. Export bakes joint keys.',
    },
    "physics": {
        "example": [
            {"name": "create_skeleton", "arguments": {"source": "examples/drop.sculta", "units": "m",
                                                       "joints": [{"name": "pod", "parts": "Dock/Pod"}]}},
            {"name": "create_motion", "arguments": {"name": "drop", "duration": 3.2,
                "code": "pod | ballistic(velocity=(-1,0,.25), floor=.18, start=.15, spin=140, restitution=.49, friction=.24)"}},
        ],
        "secondary": "whip | secondary(x, frequency=2.9, damping=.21, gain=1.9) responds to a previously authored parent rotation.",
        "plane": 'Use normal=(.2,0,1) for a slope. floor is Z at X=Y=0. collider can be ("box",(w,d,h)), ("sphere",radius) or ("hull",[points]). Spin follows the plane normal.',
        "contact": "Choose a root joint with a pivot at the foot, initially on or above the floor. This operation owns all motion on that joint. The body stays upright. No mesh collision or interaction with other bodies.",
        "defaults": "velocity=(0,0,0) in scene units/s, floor=0 in world Z, start=0 seconds, gravity=9.81 m/s², restitution=.45, friction=.3, spin=0 degrees/s about Z, settle=.15 m/s.",
        "events": "Up to 256 impacts per body per clip. Inspect markers for time, speed_m_s and settled. Flight, rebounds and sliding bake to ordinary transform channels. Disable live physics on the same transform during playback.",
    },
    "output": {
        "files": "Fresh .glb (all clips), .motiva (source), .json (report), .events.json (event manifest), .png (pose strip), .webp (animated preview, up to 240 frames at <=24 fps and size <=640). One per extension. clip chooses the preview.",
        "budgets": 'Set budgets={"clip_name": 8000} to fail before writing when animation buffers exceed a per-clip byte limit.',
        "optimize": 'Set optimize=true on export or eval for key reduction and game metrics. game includes file_bytes, animation_bytes, triangles, channels and keys. Check the optimized result with eval(optimize=true, preview=true, dry_run=true).',
        "error": "Reduction tolerates 0.1 mm translation and 0.05 degrees rotation per local channel at baked samples. Tip errors can be larger in world space. sample and IK reports describe the source motion before reduction.",
        "preview": "NumPy and Pillow required for images. Default iso looks from -X,+Y,+Z. Use rear-iso for a robot facing -Y. Times are seconds, up to 8. clip defaults to the first.",
        "input": "Single-scene static GLB with embedded data or a standalone .sculta compiled by sculta on PATH. Rigid assemblies only. No skinning or existing animations.",
        "limits": "128k motion characters, 256 joints, 16k scalar keys, 120k joint samples, 1–240 fps, .001–600 seconds. Undo up to 16 edits.",
    },
}
TOPICS["quickstart"]["topics"] = [name for name in TOPICS if name != "quickstart"]

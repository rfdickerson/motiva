extends Node3D

const Events = preload("res://events.gd")
var actor: Node3D
var player: AnimationPlayer
var clips: Array
var joints := {}
var rest := {}
var active: Dictionary
var elapsed := 0.0
var latest := "—"
var failures := 0

func _ready() -> void:
	$Camera.look_at(Vector3(0, 1.08, 0))
	var world := Environment.new()
	world.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	world.ambient_light_color = Color(0.68, 0.72, 0.82)
	world.ambient_light_energy = 0.54
	$Camera.environment = world
	var args := OS.get_cmdline_user_args()
	if args.size() == 2 and args[0] == "--check":
		set_process(false)
		await get_tree().process_frame
		for key in ["rook", "reach", "constrained", "drop", "hard", "soft", "slope", "keeper", "crawler", "bench", "sequence", "antenna"]:
			if load_actor(args[1].path_join(key)):
				check_asset(key)
		print("Godot playback failures: ", failures)
		get_tree().quit(1 if failures else 0)
		return
	var path := ProjectSettings.globalize_path("res://").path_join("../../docs/demos/rook").simplify_path()
	if load_actor(path):
		select_clip(clips[0])
	else:
		$HUD.text = "Missing Rook GLB or event manifest. See examples/godot/README.md."
		set_process(false)

func verify(ok: bool, message: String) -> bool:
	if not ok:
		failures += 1
		push_error(message)
	return ok

func load_actor(path: String) -> bool:
	if actor:
		actor.free()
	rest.clear()
	joints.clear()
	var manifest = JSON.parse_string(FileAccess.get_file_as_string(path + ".events.json"))
	if not verify(manifest is Dictionary and manifest.get("schema") == "motiva.events/1", "Invalid manifest " + path):
		return false
	clips = manifest.clips
	var document := GLTFDocument.new()
	var state := GLTFState.new()
	if not verify(document.append_from_file(path + ".glb", state) == OK, "Cannot import " + path):
		return false
	actor = document.generate_scene(state, 120, false, false)
	add_child(actor)
	var players := actor.find_children("*", "AnimationPlayer", true, false)
	if not verify(players.size() == 1, "Expected one animation player for " + path):
		return false
	player = players[0]
	preload("res://samplers.gd").restore(state, player)
	player.callback_mode_process = AnimationMixer.ANIMATION_CALLBACK_MODE_PROCESS_MANUAL
	var nodes: Array = state.json.nodes
	for i in nodes.size():
		var key: String = nodes[i].get("extras", {}).get("motiva_joint", "")
		if key != "":
			var joint := state.get_scene_node(i) as Node3D
			joints[key] = joint
			rest[key] = joint.transform
	return true

func select_clip(clip: Dictionary) -> void:
	player.stop()
	# A clip can omit channels that a previous clip animated.
	for key in joints:
		joints[key].transform = rest[key]
	active = clip
	elapsed = -0.0000001
	latest = "—"
	player.play(clip.name)
	advance_to(0)

func advance_to(time: float) -> Array:
	var fired := []
	for marker in Events.crossed(active, elapsed, time):
		latest = marker.name
		fired.append(latest)
	elapsed = time
	var duration := float(active.duration)
	player.seek(fposmod(time, duration) if active.loop else minf(time, duration), true)
	$HUD.text = "ROOK-12    /    %s    ·    %s\n[Space]  Switch clip" % [active.name, latest]
	return fired

func _process(delta: float) -> void:
	if not active.is_empty():
		advance_to(elapsed + delta)

func _unhandled_key_input(event: InputEvent) -> void:
	if event.is_action_pressed("ui_accept") and clips.size() > 1:
		select_clip(clips[(clips.find(active) + 1) % clips.size()])

func check_asset(key: String) -> void:
	var worst := 0.0
	for clip in clips:
		if not verify(player.has_animation(clip.name), "Missing " + str(clip.name)):
			continue
		select_clip(clip)
		var duration := float(clip.duration)
		verify(absf(player.get_animation(clip.name).length - duration) < 0.0001, "Duration mismatch")
		var expected := []
		for cycle in (2 if clip.loop else 1):
			for m in clip.markers:
				expected.append(m.name)
		# Advance across boundaries, including a skipped cycle and exact markers.
		var fired := []
		for time in [duration * 0.33, duration * 0.61, duration * 1.83, duration * 2]:
			fired.append_array(advance_to(time))
			verify(advance_to(time).is_empty(), key + " repeated a marker")
		verify(fired == expected, key + " event order " + str(fired))
		verify(player.assigned_animation == clip.name, key + " clip switch failed")
		player.seek(0, true)
		var initial := {}
		for id in joints:
			initial[id] = joints[id].transform
		if clip.loop:
			player.seek(duration - 0.000001, true)
			for id in joints:
				var delta: Transform3D = initial[id].affine_inverse() * joints[id].transform
				verify(delta.origin.length() < 0.0001 and delta.basis.get_rotation_quaternion().get_angle() < 0.002, key + " loop mismatch " + id)
		if key == "rook":
			if clip.name == "signal":
				player.seek(3.41, true)
				verify(joints.claw.transform != rest.claw, "Signal failed to move claw")
			else:
				player.seek(1.51, true)
				verify(joints.claw.transform == rest.claw and joints.hatch.transform != rest.hatch, "Service pose incorrect")
		if key in ["reach", "constrained"]:
			for frame in range(204, 403):
				var t := frame / 120.0
				player.seek(t, true)
				var z := 1.34 - 0.1 * (1 - cos(PI * minf(1, (t - 1.7) / 1.1)))
				worst = maxf(worst, joints.lamp.global_position.distance_to(Vector3(-0.823, z, -0.52)))
		if key in ["drop", "soft", "hard", "slope", "sequence", "bench"]:
			for marker in clip.markers:
				player.seek(marker.time, true)
				var gap: float
				if key in ["sequence", "bench"]:
					gap = joints.ram.global_position.y - 0.047
				elif key == "slope":
					var normal := Vector3(sin(deg_to_rad(13)), cos(deg_to_rad(13)), 0)
					gap = normal.dot(joints.pod.global_position - Vector3(0, 0.53, 0)) - 0.5
				else:
					gap = joints.pod.global_position.y - 0.18
				worst = maxf(worst, absf(gap))
		print(key, "/", clip.name, " events ", fired, " max contact error ", worst * 1000, " mm")
	verify(worst < 0.001, key + " exceeds 1 mm")

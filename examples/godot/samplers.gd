extends RefCounted

# Godot normally resamples imported animation onto a regular grid. A collision
# can fall between two samples. Keep the exact keys of Motiva's LINEAR tracks,
# including those contacts. This runs once, at import, on a self-contained GLB.
static func floats(doc: Dictionary, data: PackedByteArray, index: int, width: int) -> PackedFloat32Array:
	var accessor: Dictionary = doc.accessors[index]
	var view: Dictionary = doc.bufferViews[accessor.bufferView]
	var start := int(view.get("byteOffset", 0)) + int(accessor.get("byteOffset", 0))
	return data.slice(start, start + 4 * width * int(accessor.count)).to_float32_array()

static func restore(state: GLTFState, player: AnimationPlayer) -> void:
	var doc := state.json
	var data: PackedByteArray = state.get_buffers()[0]
	var root := player.get_node(player.root_node)
	for source in doc.animations:
		var anim := player.get_animation(source.name)
		if not anim:
			continue
		for channel in source.channels:
			var target: Dictionary = channel.target
			var sampler: Dictionary = source.samplers[channel.sampler]
			var node := state.get_scene_node(target.node)
			var path := root.get_path_to(node)
			var rotation: bool = target.path == "rotation"
			var kind := Animation.TYPE_ROTATION_3D if rotation else Animation.TYPE_POSITION_3D
			var track := anim.find_track(path, kind)
			if track != -1:
				anim.remove_track(track)
			track = anim.add_track(kind)
			anim.track_set_path(track, path)
			var times := floats(doc, data, sampler.input, 1)
			var width := 4 if rotation else 3
			var values := floats(doc, data, sampler.output, width)
			for i in times.size():
				var j := i * width
				if rotation:
					var q := Quaternion(values[j], values[j+1], values[j+2], values[j+3])
					anim.rotation_track_insert_key(track, times[i], q.normalized())
				else:
					var p := Vector3(values[j], values[j+1], values[j+2])
					anim.position_track_insert_key(track, times[i], p)

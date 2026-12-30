extends RefCounted

# Both times are absolute seconds since the clip started. The open left end
# avoids duplicate delivery when a frame falls exactly on a marker.
static func crossed(clip: Dictionary, before: float, after: float) -> Array:
	var result := []
	var length := float(clip.duration)
	if after <= before or length <= 0:
		return result
	var last := floori(after / length) if clip.loop else 0
	for cycle in range(maxi(0, floori(before / length)), last + 1):
		for marker in clip.markers:
			var time := cycle * length + float(marker.time)
			if before < time and time <= after:
				result.append(marker)
	return result

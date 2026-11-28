extends RefCounted
## Courier route arithmetic: static functions with no node and no scene, so a unit test can call
## them directly. The example code under test for test_route_math.gd.


static func eta_seconds(distance_m: float, speed_mps: float) -> float:
	if speed_mps <= 0.0:
		return INF
	return distance_m / speed_mps


## How many parcels, taken in order, fit in a bag of capacity_kg.
static func parcels_that_fit(weights_kg: PackedFloat32Array, capacity_kg: float) -> int:
	var total: float = 0.0
	var count: int = 0
	for weight: float in weights_kg:
		if total + weight > capacity_kg:
			break
		total += weight
		count += 1
	return count

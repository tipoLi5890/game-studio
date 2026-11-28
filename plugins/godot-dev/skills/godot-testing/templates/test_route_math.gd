extends RefCounted
## Unit tests for route_math.gd. Copy into res://tests/ beside run_tests.gd and test_case.gd,
## and point the preload at the script under test (a path relative to this file, or res://).
## Each test_ method gets t, the checker: t.check, t.check_eq, t.check_near, t.fail.

const RouteMath = preload("route_math.gd")


func test_eta_divides_distance_by_speed(t: RefCounted) -> void:
	t.check_eq(RouteMath.eta_seconds(100.0, 4.0), 25.0, "100 m at 4 m/s")


func test_zero_speed_never_arrives(t: RefCounted) -> void:
	t.check(is_inf(RouteMath.eta_seconds(10.0, 0.0)), "zero speed gives INF")


func test_parcels_fit_in_order(t: RefCounted) -> void:
	var weights: PackedFloat32Array = [2.0, 3.0, 4.0]
	t.check_eq(RouteMath.parcels_that_fit(weights, 6.0), 2, "2 kg and 3 kg fit, then 4 kg does not")
	t.check_eq(RouteMath.parcels_that_fit(weights, 1.0), 0, "nothing fits a 1 kg bag")


func test_eta_is_near_for_fractions(t: RefCounted) -> void:
	t.check_near(RouteMath.eta_seconds(10.0, 3.0), 3.3333, 0.001, "10 m at 3 m/s")

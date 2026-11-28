extends Resource
## ParcelData: one kind of parcel as data. Edit it in the inspector, save it as a .tres, and let
## scenes point at the file instead of hard-coding numbers. A .tres made from this script names it
## by path (see parcel_express.tres beside it):
##   [ext_resource type="Script" path="parcel_data.gd" id="1"] ... script = ExtResource("1")
## To list it in the editor's New Resource dialog, add `class_name ParcelData` in your own project;
## the template leaves it out so that it cannot collide with a global name you already have.

enum Size { SMALL, MEDIUM, LARGE }

const LATE_PENALTY_PER_SECOND: float = 0.5

@export var id: StringName = &""
@export var display_name: String = ""
@export var size: Size = Size.SMALL
@export var fragile: bool = false
@export_range(0, 500, 1) var reward: int = 10
## Clamped on every write, from the inspector, a .tres or code, and announced with `changed`.
@export_range(0.1, 50.0, 0.1, "suffix:kg") var weight_kg: float = 1.0:
	set(value):
		weight_kg = clampf(value, 0.1, 50.0)
		emit_changed()


func is_valid() -> bool:
	return id != &"" and reward >= 0


## Reward for a delivery that arrived late_seconds after its deadline (0 or less: on time).
func delivery_reward(late_seconds: float) -> int:
	if late_seconds <= 0.0:
		return reward
	var penalty: int = ceili(late_seconds * LATE_PENALTY_PER_SECOND)
	return maxi(reward - penalty, 0)


## Carrying slows the courier: heavier and larger parcels more.
func speed_factor() -> float:
	var by_size: float = [1.0, 0.9, 0.75][size]
	return by_size * clampf(1.0 - weight_kg / 100.0, 0.5, 1.0)

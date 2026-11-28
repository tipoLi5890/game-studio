# C# node scripts and calls between C# and GDScript

Guidance for the .NET build; this plugin compiles and runs no C#. The Godot class names
(`CharacterBody2D`, `Node`, `Callable`) are the engine's; the C# member spellings (PascalCase)
follow its C# bindings, and the compiler of a .NET build is the check for them.

## A node script

`templates/Courier.cs` is the full example. The parts that differ from GDScript:

```csharp
public partial class Courier : CharacterBody2D          // partial, and the file is Courier.cs
{
    [Signal]
    public delegate void ParcelDeliveredEventHandler(StringName parcelId, int reward);

    [Export] public float RunSpeed { get; set; } = 220.0f;

    public override void _Ready() { }
    public override void _PhysicsProcess(double delta) { }   // double, not float

    public void Deliver(StringName parcelId, int reward)
    {
        EmitSignal(SignalName.ParcelDelivered, parcelId, reward);
    }
}
```

| GDScript | C# |
|---|---|
| `signal parcel_delivered(id: StringName, reward: int)` | a `[Signal]` delegate named `...EventHandler`; the signal is the name without the suffix |
| `parcel_delivered.emit(id, reward)` | `EmitSignal(SignalName.ParcelDelivered, id, reward)` |
| `courier.parcel_delivered.connect(_on_delivered)` | `courier.ParcelDelivered += OnDelivered;` |
| `@export var run_speed: float = 220.0` | `[Export] public float RunSpeed { get; set; } = 220.0f;` |
| `$Spawn`, `%Spawn` | `GetNode<Marker2D>("Spawn")`, `GetNode<Marker2D>("%Spawn")` |
| `is_instance_valid(n)` | `GodotObject.IsInstanceValid(n)` |
| `await get_tree().process_frame` | `await ToSignal(GetTree(), SceneTree.SignalName.ProcessFrame);` |

Object lifetimes: a node is freed by the engine (`node.QueueFree()`), not by the garbage collector; a
C# reference to a freed node is still a non-null C# object. Test with `GodotObject.IsInstanceValid(node)` before
use, and unsubscribe C# events (`-=`) in `_ExitTree` for anything that outlives the node.

## GDScript calling C#

A GDScript script cannot name a C# class as a type, so it reaches a C# node by name:

```gdscript
@onready var courier: Node = $Courier        # a C# node: typed as its engine class only

func _ready() -> void:
	courier.connect("ParcelDelivered", _on_parcel_delivered)
	courier.call("Deliver", &"express", 40)
	var speed: float = courier.get("RunSpeed")
	print("courier run speed ", speed)

func _on_parcel_delivered(parcel_id: StringName, reward: int) -> void:
	print(parcel_id, " ", reward)
```

Members keep their C# names (RunSpeed, Deliver, ParcelDelivered). `call`, `get` and
`connect` by string are not checked when the script loads, so a misspelt member fails only when
it runs: test the path that crosses languages, not only each side. These calls go through
`Object` and do not trip the strict GDScript profile's unsafe-access warnings; writing
`courier.Deliver(...)` on a `Node` variable would.

## C# calling GDScript

```csharp
Node hud = GetNode("../Hud");                     // a GDScript node
hud.Call("show_parcels", Delivered);              // GDScript names stay snake_case
int shown = (int)hud.Get("shown_count");
hud.Connect("parcels_changed", Callable.From<int>(OnParcelsChanged));
```

A GDScript `class_name` is not a C# type; values cross as `Variant` and are converted with
explicit casts. Keep the crossing points few (one bridge node per system) so the strings live in
one place.

## Mixing in one project

- An autoload may be either language; GDScript reaches a C# autoload through its node, C#
  reaches a GDScript one with `GetNode("/root/GameState")` and `Call(...)`.
- A resource script (ParcelData) shared by both sides is simplest in one language, with the
  other side reading it through `Get(...)` and `Call(...)`.
- Tests: the GDScript runner of `godot-testing` does not run C# tests; C# unit tests need a .NET
  test project of their own.

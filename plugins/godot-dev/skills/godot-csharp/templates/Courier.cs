using Godot;

// Courier: a side-view courier in C#, the counterpart of a CharacterBody2D GDScript controller.
// It needs the .NET build of the editor and the .NET SDK: the standard build cannot load this file
// (a scene using it loads with no script attached). Nothing in this plugin compiles it; build it
// in your project (`dotnet build`, or the editor's Build button) before trusting a line of it.
//
// The file name must match the class name (Courier.cs, class Courier), and the class must be
// partial: the engine's source generators add the other half.
public partial class Courier : CharacterBody2D
{
    // A signal: the delegate name minus "EventHandler" is the signal's name (ParcelDelivered),
    // which is also what GDScript connects to.
    [Signal]
    public delegate void ParcelDeliveredEventHandler(StringName parcelId, int reward);

    [Export] public float RunSpeed { get; set; } = 220.0f;
    [Export] public float JumpVelocity { get; set; } = -420.0f;

    public int Delivered { get; private set; }

    private float _gravity;

    public override void _Ready()
    {
        _gravity = (float)ProjectSettings.GetSetting("physics/2d/default_gravity");
    }

    // delta is a double in C#, a float in GDScript.
    public override void _PhysicsProcess(double delta)
    {
        Vector2 velocity = Velocity;
        if (!IsOnFloor())
        {
            velocity.Y += _gravity * (float)delta;
        }
        if (Input.IsActionJustPressed("ui_accept") && IsOnFloor())
        {
            velocity.Y = JumpVelocity;
        }
        velocity.X = Input.GetAxis("ui_left", "ui_right") * RunSpeed;
        Velocity = velocity;
        MoveAndSlide();
    }

    // Called by the depot when the courier hands a parcel over; GDScript can call it too:
    // courier.call("Deliver", &"express", 40)
    public void Deliver(StringName parcelId, int reward)
    {
        Delivered += 1;
        EmitSignal(SignalName.ParcelDelivered, parcelId, reward);
    }
}

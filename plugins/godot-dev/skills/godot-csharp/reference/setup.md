# Setting up a C# project

Guidance for a project on the .NET build of the editor. This plugin's checks run the standard
build, with no .NET SDK, so the checks named here are ones to run on your own .NET setup.

## Which build

| Build | C# |
|---|---|
| standard | none. A scene whose node uses `Courier.cs` prints `ERROR: No loader found for resource: res://Courier.cs (expected type: Script)` and a `Parse Error: [ext_resource] referenced non-existent resource` line, then loads **with no script on the node**, exit 0. `OS.has_feature("dotnet")` is false |
| .NET | GDScript and C# side by side; needs the .NET SDK the engine version names (`VERSIONS.md` is where a version belongs, not here) |

The two builds are separate downloads of the same engine version. A team where one person opens
the project in the standard build loses every C# script on their machine without a failed exit
code, so the build is part of the project's setup notes, and a gate must look for the
`No loader found for resource: ... .cs` line.

## Files a C# project adds

| File | What it is |
|---|---|
| `<AssemblyName>.csproj` | the C# project; its SDK line names the engine's .NET SDK package and version, and must move with an engine upgrade |
| `<AssemblyName>.sln` | the solution IDEs open |
| `*.cs` beside the scenes | one class per file, the file named after the class |
| `.godot/mono/` | build output; generated, ignored like the rest of `.godot/` |

Project settings that steer it:
`dotnet/project/assembly_name` (the assembly and `.csproj` name),
`dotnet/project/solution_directory` (where the `.sln` lives, default the project root) and
`dotnet/project/assembly_reload_attempts`.

## Building from the command line

- `dotnet build` in the project folder builds the solution with the SDK.
- `godot --headless --path PROJECT --build-solutions --quit` asks the editor to build it. On
  the **standard** build it runs the editor's project scan, exits 0 and builds
  nothing, with no message: an exit 0 from `--build-solutions` proves nothing, so check that the
  assembly exists afterwards (under `.godot/mono/`) and that the output holds no `error CS` line.
- Compile errors are C# compiler lines (`error CS0103: ...`), not the engine's `SCRIPT ERROR:`;
  a headless gate for a C# project reads both.

## Checking a C# project headless

The checks of this plugin (`godot-verify`, `godot-testing`) load GDScript and scenes. For a C#
project, run them with the .NET build after a successful build, and add to the marker list:

- `No loader found for resource: res://... .cs`: the wrong build, or a build that failed;
- `error CS` lines from `dotnet build`;
- a node that should have a script and has none (load the scene and check `get_script()`).

Run the gate once on a copy with a deliberate C# error and a `.cs` file removed, and see each
marker fire, before trusting its pass.

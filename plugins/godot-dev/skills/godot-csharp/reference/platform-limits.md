# Exporting a C# project

Guidance only: this plugin runs no export (no export templates, no .NET build), so each point
is a check to make on the target platform itself.

- **Export templates match the build.** A C# project is exported with the .NET build's
  templates, not the standard ones; the versions must match the editor exactly
  (`godot-export` → `reference/templates.md`).
- **Check each target platform before choosing C#.** Support for C# has differed between
  desktop, mobile and web targets, and has changed between engine versions. Read the engine's
  documentation for the version in use, for every platform the game must ship on, before
  writing the first C# script: a game that has to run in a browser is the case to settle first.
- **Mobile targets bring requirements of their own**: a .NET workload for the platform, and
  ahead-of-time compilation where the platform forbids code generated at run time. Plan a device
  test early; an editor build proves nothing about it.
- **Builds get bigger.** A C# export carries the .NET runtime and assemblies; compare its size
  with a GDScript build of the same game before committing to it.
- **CI needs the SDK.** A CI job for a C# project installs the .NET SDK the `.csproj` names,
  builds with `dotnet build` (or `--build-solutions`), and fails on any `error CS` line, since
  the editor's own exit code is 0 in more cases than it fails (`godot-export` → `reference/ci.md`).

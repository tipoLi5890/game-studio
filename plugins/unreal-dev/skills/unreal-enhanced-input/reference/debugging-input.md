# Debugging input: from the symptom to the cause

Work down the table from the top: the first rows are the commonest causes, and each one can
be ruled out with a console command or a log line before reading more code.

## 1. Look at the live state first

| Tool | What it shows |
|---|---|
| `showdebug enhancedinput` (console) | the local player's Enhanced Input state: its mapping contexts and its actions |
| `showdebug devices` (console) | the input devices the engine sees |
| `Input.+key <Key>` / `Input.-key <Key>` (console) | presses and releases a key without hardware, so the rest of the chain can be checked headless or on a build machine |
| `InjectInputForAction(Action, Value, Modifiers, Triggers)` (on the local player subsystem) | feeds a value straight into an action, skipping keys and contexts: an automation test of a handler |

In a game window, open the console and type the command. In a scripted run, pass it with
`-ExecCmds=` (the command-line forms are `unreal-editor-python` → `reference/headless-runs.md`).
If `showdebug enhancedinput` lists no context, stop reading handler code: rows 1 to 3 below.

## 2. Symptom, cause, fix

| # | Symptom | Cause | Fix |
|---|---|---|---|
| 1 | No action fires on any key; the debug view lists no mapping context | the context was never added on this machine: the add sits in a constructor, in `PossessedBy` (server only), behind a `HasAuthority()` branch, or before the controller had a local player | add it in `NotifyControllerChanged` or the local controller's `BeginPlay` (`reference/binding.md` §1) |
| 2 | Works for the listen-server host, never for a client | the same as 1, seen from the other side: the add runs only on the server | move it out of server-only code; check `HasMappingContext` on the client |
| 3 | The context is listed, the handler never runs, and the log has the "input not bound" line of the binding example | `Cast<UEnhancedInputComponent>` returned null: the default input component class is not an enhanced one | set `DefaultInputComponentClass` to `UEnhancedInputComponent` (`reference/binding.md` §4); `scripts/input_lint.py` flags it |
| 4 | The context is listed, the handler never runs, no log line | `SetupPlayerInputComponent` never ran: the pawn is not possessed by a PlayerController (placed in the level without `AutoPossessPlayer`, or not the GameMode's default pawn) | possess it (`unreal-gameplay-framework` → `reference/spawn-flow.md`) |
| 5 | The action shows in the debug view and changes value, the handler is silent | bound to a different trigger event than the triggers produce (a Hold action bound to `Started`), or bound to a different action asset than the context maps | bind the event the trigger produces (`reference/actions-and-contexts.md` §3); compare the asset in the config with the one in the context |
| 6 | One key works, another key for the same action does not | a higher-priority context maps that key to something else | lower that context's priority or remove it when its state ends |
| 7 | The handler runs twice per press | the same handler on `Started` and `Triggered`, or two bindings of one event | bind each event once |
| 8 | The handler runs once per press but should run while held | a Pressed trigger on the action or mapping | remove it (or use Down) and bind `Triggered` |
| 9 | Movement value is always zero, or W strafes | the handler reads the wrong value type (`Get<FVector2D>()` on a Digital action), or the WASD mappings lack Swizzle and Negate | match `ValueType` to the handler; the modifier table in `reference/actions-and-contexts.md` §4 |
| 10 | Nothing fires while the game is paused | `bTriggerWhenPaused` is off on the action | turn it on for pause-menu actions only |
| 11 | Input stops after a respawn | the context was added once in the first pawn's `BeginPlay`, or removed in `UnPossessed` and never added back | add it in `NotifyControllerChanged`, which runs on every controller change |
| 12 | Old `BindAxis("MoveForward", ...)` handlers never run | they bind legacy project-settings mappings, not Input Action assets | rebind with `UEnhancedInputComponent::BindAction` and an action asset |
| 13 | The build fails on Enhanced Input symbols (an undefined or unresolved symbol such as `UEnhancedInputComponent`, or a missing header) | the module does not list `EnhancedInput` in its Build.cs, or the plugin is disabled in the `.uproject` | add the dependency (`reference/binding.md` §3); `scripts/input_lint.py` flags both |

## 3. A headless check of one handler

An automation test can inject a value and assert on the result without a keyboard (the test
macros and runner are `unreal-automation-tests` → `reference/writing-tests.md`):

```cpp
// inside a test, with Subsystem the local player's UEnhancedInputLocalPlayerSubsystem
// and Config the courier's UCourierInputConfig
Subsystem->InjectInputForAction(Config->MoveAction, FInputActionValue(FVector2D(0.0, 1.0)), {}, {});
```

The two empty arrays are extra modifiers and triggers for this injection only. Check the
courier's movement input in a later latent step, not on the line after the call.

## 4. Static checks before a run

`scripts/input_lint.py` reads the project's C++, Build.cs files, `.uproject` and
`Config/DefaultInput.ini` and reports what can be decided without the engine: a module that
includes Enhanced Input headers without the dependency, bound actions with no context added
anywhere in C++, a context added in a constructor or in `PossessedBy`, the default input component
class, legacy name-based bindings and a disabled plugin. It cannot see Blueprint graphs or the
contents of the assets, so a context added in Blueprint needs `--context-in-blueprint`.

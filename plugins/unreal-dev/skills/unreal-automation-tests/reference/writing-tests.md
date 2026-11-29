# Writing automation tests

> Part of the `unreal-automation-tests` skill. The kinds of test, the macros and where the files
> go; running them is `reference/running-tests.md`, reading the result `reference/reading-results.md`.

## 1. Where a test lives

| File | Where | Holds |
|---|---|---|
| `RouteMath.h` / `RouteMath.cpp` | the module's `Public/` and `Private/` | the rule under test, as plain C++ (`templates/`) |
| `RouteMathTest.cpp` | the module's `Private/Tests/`, named `<ClassFile>Test.cpp` | simple and complex tests |
| `RouteMath.spec.cpp` | the same folder, named `<Name>.spec.cpp`, no "Test" in it | an Automation Spec |

The tests compile into the module that holds them, so they exist in every target that builds that
module: the editor target runs them headless. Every test file includes `Misc/AutomationTest.h`
(module Core, already a dependency of every game module).

Test names are dot paths, `CourierRun.RouteMath.Length`: the first part is the project, the next
the system, the last the rule. The path is what a filter matches and what the report lists, so a
rename changes the report too (`test_report.py --require` catches a test that vanished).

**Keep the rule out of the world.** `FRouteMath` is a struct with static functions on plain data; a
test of it builds three `FVector`s and needs no map, no actor and no frame. A rule that only exists
inside an actor's tick can only be tested by loading a map and waiting: move it out first.

## 2. Simple tests

```cpp
IMPLEMENT_SIMPLE_AUTOMATION_TEST(FRouteMathTest, "CourierRun.RouteMath.Length",
	EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)

bool FRouteMathTest::RunTest(const FString& Parameters)
{
	const bool bTwoLegs = TestNearlyEqual(TEXT("two legs"), FRouteMath::RouteLength(Rooftops), 700.0, 0.001);
	return bTwoLegs;
}
```

- The macro declares the class (`FRouteMathTest`, deriving from `FAutomationTestBase`); the `.cpp`
  defines `RunTest`. `true` passes, `false` fails.
- Every `Test*` call logs an error when its check fails and returns whether it held:
  `TestEqual`, `TestTrue`, `TestFalse`, `TestNull`, `TestNotNull`, `TestValid`, and
  `TestNearlyEqual` for `float`, `double`, `FVector`, `FRotator`, `FTransform` (the tolerance has
  no default: pass one). `AddError`, `AddWarning` and `AddInfo` write a line of their own.
- **Return what the checks said.** Collect each check's result and return their conjunction, as
  the template does, so a failed check fails the test whatever else the framework does with the
  logged error.
- A test that provokes an engine error on purpose declares it first with `AddExpectedError`
  (or `AddExpectedMessage`), so the expected line is not read as a failure of the test; the test
  then fails if the expected line never appears.

**The flags.** One or more context flags say where the test is suitable to run (`EditorContext`,
`ClientContext`, `ServerContext`, `CommandletContext`, `ProgramContext`); one filter flag says what
kind of test it is (`SmokeFilter` very fast, `EngineFilter` engine level, `ProductFilter` product
level, `PerfFilter` performance, `StressFilter` stress, `NegativeFilter` a test whose correct outcome
is a failure). A headless editor run needs `EditorContext`. A test that needs a rendering device
carries `NonNullRHI` and cannot run under `-nullrhi`. Smoke tests run at every start and are each
meant to finish within a second: keep anything slower out of `SmokeFilter`.

## 3. Complex tests: one class, many cases

`IMPLEMENT_COMPLEX_AUTOMATION_TEST(TClass, PrettyName, TFlags)` adds
`GetTests(TArray<FString>& OutBeautifiedNames, TArray<FString>& OutTestCommands) const`: each pair
is one listed test, and `RunTest(Parameters)` receives that test's command. Use it when the cases
are data (one per map, one per parcel kind). The same test written as a complex one:

```cpp
IMPLEMENT_COMPLEX_AUTOMATION_TEST(FRouteMathTest, "CourierRun.RouteMath.Legs",
	EAutomationTestFlags::EditorContext | EAutomationTestFlags::EngineFilter)

void FRouteMathTest::GetTests(TArray<FString>& OutBeautifiedNames, TArray<FString>& OutTestCommands) const
{
	OutBeautifiedNames.Add(TEXT("Short"));  OutTestCommands.Add(TEXT("300"));
	OutBeautifiedNames.Add(TEXT("Long"));   OutTestCommands.Add(TEXT("1200"));
}
```

`RunTest` then parses `Parameters` (here a leg length) and checks one case. Every case is its own
row in the report, so one bad case does not hide the others.

## 4. Automation Spec: describe, it, before each

```cpp
BEGIN_DEFINE_SPEC(FRouteMathSpec, "CourierRun.RouteMath.Spec",
	EAutomationTestFlags::EditorContext | EAutomationTestFlags::ProductFilter)
	TArray<FVector> Route;                       // members shared by the cases
END_DEFINE_SPEC(FRouteMathSpec)

void FRouteMathSpec::Define()
{
	BeforeEach([this]() { Route = { FVector(0.0, 0.0, 0.0), FVector(0.0, 500.0, 0.0) }; });
	Describe("RouteLength", [this]()
	{
		It("adds a single leg once", [this]() { TestNearlyEqual(TEXT("one leg"), FRouteMath::RouteLength(Route), 500.0, 0.001); });
	});
}
```

- `Define()` only registers: `Describe` groups, `It` is one case, `BeforeEach` and `AfterEach` run
  around every `It` of their scope. Each `It` is a separate test in the report.
- `xDescribe`, `xIt`, `xBeforeEach`, `xAfterEach` disable one block without deleting it.
- **Latent cases** take a `const FDoneDelegate& Done` and end when they call `Done.Execute()`:
  `LatentIt`, `LatentBeforeEach`, `LatentAfterEach`. A latent case that never calls it holds the
  run until the outside timeout kills it, which the report shows as a test still in progress.
  `EAsyncExecution::TaskGraph`, `ThreadPool` or `Thread` runs a latent block off the game thread.
- The members declared between the two macros are the only state the cases share: set them in
  `BeforeEach`, never in `Define()`, which runs once to register the cases.

## 5. Latent commands: work across frames in a simple test

A latent command is a small class whose `bool Update()` runs once per frame until it returns true.
`DEFINE_LATENT_AUTOMATION_COMMAND(Name)` and `DEFINE_LATENT_AUTOMATION_COMMAND_ONE_PARAMETER(Name,
Type, Param)` declare one; `ADD_LATENT_AUTOMATION_COMMAND(...)` queues it from `RunTest`. Helpers for map tests ship with the
engine: `FEngineAutomationTestUtilities::LoadMap`, and the commands `FEngineWaitLatentCommand` and
`FExecStringLatentCommand`.

**`RunTest` returns before any queued command runs.** A check written after the
`ADD_LATENT_AUTOMATION_COMMAND` line runs first, against the state before the map loaded. Put
every check that needs the later frames inside a latent command's `Update()`, or write the test as
a spec with `LatentIt`.

## 6. From the symptom

| You see | Cause | Fix |
|---|---|---|
| `test_report.py`: zero tests ran | the filter names no test; the module holding the tests is not in the target that ran; the test's context flags exclude the editor | run the parent path (`CourierRun`); build the editor target again (`unreal-compile-loop`); add `EditorContext` |
| A check failed in the log, the test still passed | `RunTest` returned `true` regardless | return the checks' results (§2) |
| A check fails although the map logic is right | the check runs before the queued latent commands | move it into a latent command or a `LatentIt` (§5) |
| The run never ends; the report has a test in progress | a latent case that never calls `Done.Execute()`, or an `Update()` that never returns true | call `Done` on every path; give `Update()` an end condition |
| A test fails only under `-nullrhi` | it renders (a screenshot, a material) | flag it `NonNullRHI` and run it without `-nullrhi` |
| A test that passed yesterday is missing today | its name changed | `--require` the full path in CI, so a rename fails loudly |

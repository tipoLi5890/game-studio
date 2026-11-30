# Planted errors among known-good lines

Prose that must not fire: unity projects are folders, and unity list views are fine in prose.
The `unity-cli` skill and `unity_run.py test` are not the CLI; `unity <verb> --help` is a placeholder.

```bash
unity projects create CourierRun --output-dir ~/Unity --editor-version 6000.4.4f1 --template 2d --no-cloud --non-interactive --format json
unity test . --mode EditMode --results-file ./results/nunit.xml --timeout 900 --format json
unity run . --log-file ./run.log --timeout 300 -- -executeMethod Courier.Tools.Bake -batchmode -nographics
unity run . --command "courier.probe dispatch" --format json -- --route market
unity command --project-path . --timeout 30 script eval 'return 1;' --code --anything-goes
unity cmd editor status --result-only
unity open . --batchmode --until-ready --timeout 300 --format json && unity close . --format json
ED=$(unity editors path 6000.4.4f1 --format json)
until unity status --format json >/dev/null 2>&1; do sleep 3; done
for i in 1 2; do /usr/bin/time -p unity command editor status; done
timeout 600 unity build . --target StandaloneOSX --output ./Builds/Courier.app
unity --version
unity -V
unity p create Courier2 --output-dir /tmp/x
unity e running --format json
unity uvcs status
unity help test
"$UNITY" -batchmode -quit -projectPath . -executeMethod Courier.Tools.Bake
/Applications/Unity/Hub/Editor/6000.4.4f1/Unity.app/Contents/MacOS/Unity -batchmode -quit
which unity && unity version --format json
echo "run: unity auth login first"
die "no artifact (unity exit $rc)"
unity projects exec --filter courier -p 2 -- unity --definitely-not-checked
unity <verb> --<flag>
unity install lts --module android --module ios --yes --accept-eula
```

Inline: `unity vcs diff Assets/Scenes/Depot.unity --from main --to HEAD` and `unity editors prune [--remove --yes]`.

```csharp
// unity command script eval 'return CourierDepot.Audit();'
/// <summary>unity command courier_probe — one line.</summary>
var s = "unity list is not a command, but this is a C# string";
```

```csharp
// unity command --fake-cs-flag script eval x
```

`unity pipeline list`

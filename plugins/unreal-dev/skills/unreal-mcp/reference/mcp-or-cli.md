# Through the editor's MCP, or from the command line

The MCP reaches the editor the user has open: what it shows, what is selected, the level that is
loaded. The command line reaches the project's files and a fresh editor process with no window,
and leaves a log, an exit code and a file behind. Pick by what the task needs to touch, and never
let both write one project at the same time.

## 1. The decision

| The task | Use | Why |
|---|---|---|
| Look at what the open editor shows: the loaded level, its actors, a selection | MCP | only the live session holds that state |
| Change the open level while the user watches, one step at a time | MCP | the edit lands where the user is looking |
| A small C++ body change while the editor stays open | MCP (`LiveCodingToolset.CompileLiveCoding`), then a closed-editor build later | Live Coding handles small body edits; new members and layout changes need a rebuild (`unreal-compile-loop`) |
| List, create, import or rename many assets | command line (`unreal-editor-python`) | bounded, logged, repeatable, with a JSON result |
| A check that must give the same answer tomorrow, or in CI | command line | no editor state leaks in; a sentinel and a log decide |
| Build C++ after a header changed | command line, editor closed (`unreal-compile-loop`) | the running editor cannot take a changed class layout safely |
| Run the automation tests | command line (`unreal-automation-tests`) | the JSON report is the verdict |
| Read what happened | files (`unreal-config-logs`) | the log and crash folders are on disk |
| Cook or package | command line (`unreal-packaging`) | a separate, long, logged run |
| No MCP configured, or the server does not answer | command line | everything in this plugin works without it |

## 2. The rules that hold either way

- **One writer per project.** An MCP edit in the open editor and a headless run on the same
  project are two processes saving the same files. Finish and save in the editor, close it, then
  run the command-line checks; or run them on a copy.
- **What is not saved is not on disk.** Command-line checks read files: save the edited assets and
  levels in the editor before checking them.
- **Check the editor before editing it.** One read-only call first (`list_toolsets`), and the
  instance metadata's `projectFile` is the project you mean (`reference/server-setup.md` §6).
- **An MCP result is not a verdict.** It says the call ran; the command-line gates say the project
  is right (`reference/verify-after-mcp.md`).

## 3. With Epic's plugin present

Epic publishes a Claude Code plugin, `unreal-engine-skills-for-claude-code`, whose one skill is
also named `unreal-mcp`: it operates the editor through this server (discovery, calls, saving,
Live Coding). When it is present, the official plugin's MCP skill does the editor work, and this
skill keeps to choosing between the MCP and the command line, the read-only first call, and the
checks after each edit. The two names do not collide in a listing (each is under its plugin), but
say which one you mean: "the official plugin's MCP skill" for Epic's, `unreal-mcp` for this one,
"the `unreal-mcp` server entry in `.mcp.json`" for the client entry.

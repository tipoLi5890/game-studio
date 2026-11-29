---
name: unreal-mcp
description: >-
  Unreal editor MCP configured (unreal-mcp in .mcp.json): choose MCP or command line, check the
  server read-only, verify each MCP edit with a build, tests and the log.
---

# unreal-mcp — when the editor MCP is there, and how to trust what it did

Epic's editor MCP server and Epic's own Claude Code plugin operate the editor. This skill does not
re-implement them: it decides when to use them, checks the configuration from files, makes the
first call a read-only one, and checks every result with the command-line gates the other
unreal-dev skills provide.

Names that look alike: this skill is `unreal-mcp`; the client entry the editor generates is the
`unreal-mcp` server entry in `.mcp.json`; Epic's plugin, `unreal-engine-skills-for-claude-code`,
has one skill, also named `unreal-mcp`, called here the official plugin's MCP skill. When that
plugin is present it does the editor work, and this skill keeps to the choice and the checks.

## Load what the situation needs

| The situation | Read |
|---|---|
| Is an editor MCP configured, and do the files agree | *Check the configuration*, `scripts/mcp_config_check.py` |
| Plugins, settings, console commands, the client entry, the proxy, ports | `reference/server-setup.md` |
| This task: through the MCP or from the command line | `reference/mcp-or-cli.md` |
| An MCP edit is done: is the project right | `reference/verify-after-mcp.md` |
| What the project is, whether an MCP is configured at all | `unreal-project` |
| A headless editor run instead of the MCP | `unreal-editor-python` |
| Building C++ after an edit | `unreal-compile-loop` |
| Running the tests after an edit | `unreal-automation-tests` |
| The editor's log after a session | `unreal-config-logs` |

## Check the configuration

```bash
python3 scripts/mcp_config_check.py CourierRun
python3 scripts/mcp_config_check.py CourierRun --port 8011          # started with -ModelContextProtocolPort=8011
python3 scripts/mcp_config_check.py CourierRun --other ../ParcelLab # another editor open at the same time
```

```
client: http://127.0.0.1:8000/mcp
editor: port 8011 path /mcp auto_start=True tool_search=True (from Saved/Config/WindowsEditor/EditorPerProjectUserSettings.ini)
plugins: ModelContextProtocol=True AllToolsets=True
FAIL <project>/.mcp.json: unreal-mcp talks to port 8000, the editor listens on 8011 (Saved/Config/WindowsEditor/EditorPerProjectUserSettings.ini)
mcp_config_check: FAIL client=http://127.0.0.1:8000/mcp editor=8011/mcp fails=1 warns=0
```

It reads `.mcp.json` (beside the `.uproject`, or at a workspace root above it, or `--workspace`),
the editor's per-project settings, and the descriptor's plugins, and opens no connection.

| Exit | Verdict | Meaning |
|---|---|---|
| 0 | `PASS` | the client entry reaches the port and path the editor serves (warnings may remain) |
| 2 | `FAIL` | port or path mismatch, an entry that is not `http`, a missing proxy binary, two projects on one port, a `.mcp.json` that is not JSON |
| 3 | `UNVERIFIED` | no MCP configuration in the project at all |
| 1 | usage | a bad flag |

A PASS says the files agree; it does not say a server is running.

## Before the first edit: one read-only call

1. **Ask the server what it has:** `list_toolsets` through the agent's MCP client. An answer
   proves a running server; no answer or a missing tool does not prove the editor is down (it may
   be busy compiling, loading a level or in Play In Editor).
2. **Check which editor answered:** the instance metadata's `projectFile` is the `.uproject` you
   mean to change (`reference/server-setup.md` §6). With several editors open, the port decides.
3. **Decide MCP or command line** for the task (`reference/mcp-or-cli.md` §1).

## After each edit: the command-line gates

1. Read the change back through a read-only call, save it in the editor, close the editor before
   any check that starts another editor or rebuilds C++.
2. Run the gate the edit calls for (`reference/verify-after-mcp.md` §2): a closed-editor build for
   C++, a headless read-back for assets, the automation tests, an ini lint for settings, and a log
   scan of the session for every edit.
3. The edit is done when the gates print `PASS`. An MCP success alone is not a verdict.

## Symptom → cause → fix

| Symptom | Cause | Fix |
|---|---|---|
| The client lists no Unreal tools | `AllToolsets` not enabled, or the server not started | enable it; `ModelContextProtocol.StartServer` or `-ModelContextProtocolStartServer` |
| "Failed to listen on port" in the editor | another process, such as a second editor, holds the port | a port per editor: `ServerPortNumber` or `-ModelContextProtocolPort=<port>`, and the matching entry |
| The client reaches the wrong project | two editors, one entry, one port | `mcp_config_check.py --other`; compare `projectFile` |
| Calls hang | the editor is busy: compiling, loading a level, Play In Editor | wait for it; do not send dependent calls meanwhile |
| A tool or toolset is missing | its plugin is off, or the tool list is stale | enable it; `ModelContextProtocol.RefreshTools` |
| "Transport closed" from the proxy | the proxy lost the editor behind it (closed, restarted, server stopped) | start the server again; ask the proxy's `unreal_mcp_status` tool |
| `list_toolsets` is unknown | Enable Tool Search is off: tools are listed without the meta-tools | turn it on, or call the listed tools directly |
| The command-line check does not see the edit | it is not saved | save in the editor, rerun the check |

## Discipline

- **The command line is enough.** Every unreal-dev skill works without the MCP; use it for what
  only a live editor holds.
- **Read-only first,** then edit, then verify from the command line.
- **One writer per project:** never an MCP session and a headless run on the same project at once.
- **Facts about the MCP are the released line's.** It is Experimental and its tool names move
  between lines: start from `list_toolsets` and `call_tool`, and find any other tool, including a
  toolset the documentation names, in what the server lists before calling it.

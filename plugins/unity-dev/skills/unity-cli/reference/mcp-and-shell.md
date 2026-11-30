# MCP, agent setup, and the warm shell

> Part of the `unity-cli` skill. Exit codes and the envelope are in `SKILL.md`; which Editor a
> command lands on is `reference/live-editor.md` §4.

## 1. Shell first, MCP when there is no shell

An agent that can run shell commands drives the Editor with `unity command` (`reference/live-editor.md`
§3): cheaper in tokens and in round trips than MCP, and every call is a command line a person can
read and repeat. MCP is for clients that cannot run a shell.

**The MCP server inside the AI Assistant package (`com.unity.ai.assistant`) is deprecated.**
`unity mcp` replaces it: a stdio MCP server in the CLI that turns a connected Editor's command
catalogue, the project's own registered commands included, into MCP tools through the Pipeline
package. Keep `com.unity.ai.assistant` at 2.13 or later if a project carries it, or it conflicts
with the CLI.

```bash
unity mcp --project-path .                                   # the stdio server, pinned to one project
unity mcp --project-path . --tool-groups                     # one tool per command group
unity mcp --project-path . --exclude-annotations destructive # hide and refuse destructive commands
unity mcp --project-path . --exclude-tool-groups "scene,editor.*"
unity mcp --project-path . --cli-tools                       # add read-only CLI tools that need no Editor
unity mcp configure --list                                   # each client, its config path, its status
unity mcp configure claude-code --project-path . --dry-run
unity mcp configure cursor --local --dry-run
unity mcp configure vscode --replace-legacy --yes
```

Filters: `--tools` and `--exclude-tools` take name globs; `--exclude-annotations` takes
`read-only`, `destructive`, `idempotent`, `open-world`; `--tool-groups` keeps a full catalogue under
the tool limits of clients such as VS Code and Cursor, and still lists commands that run C# as
tools of their own, so approving a group never approves running code. Targeting is the same as
`unity command` (`--project-path`, `--port`, `--pid`, `--instance`, `--runtime`,
`--runtime-path`); `UNITY_PROJECT_PATH` sets the project for `unity mcp` but not for
`unity mcp configure`.

**`configure`.** `--list` prints the seventeen client keys (`claude`, `claude-code`, `cursor`,
`vscode`, `vscode-insiders`, `copilot-cli`, `windsurf`, `cline`, `codex`, `kiro`, `kimi`, `trae`,
`openclaw`, `antigravity`, `zed`, `continue`, `inspect`) with the resolved config path and whether
it already has an entry. An unknown client, or `--local` for a client with no project-local
config, is exit `2`. `--replace-legacy` removes entries the deprecated AI Assistant server left;
`--yes` skips the "already exists, update?" question; `--dry-run` prints the write.

| Destination | Behaviour | Examples |
|---|---|---|
| A file under your home directory | The entry is written into it | `claude`, `cursor`, `windsurf`, `codex`, `zed` |
| Project-relative | Resolved against the **working directory**: run it from the wrong folder and you configure the wrong repo | `vscode`, `vscode-insiders`, `cursor --local` |
| The client's own command, or printed instructions | Nothing is written by the CLI | `claude-code`, `inspect` (opens MCP Inspector) |

Run `--dry-run` first on a project-relative client: the path it prints is the only chance to
notice it is not the one you meant.

## 2. An Editor can be open and still unreachable from inside a sandbox

Inside a restrictive sandbox, `unity status` and `unity command` may answer that no Editor is
reachable **while one is open on this project**. The CLI words the two cases the same. Two known
mechanisms, each tied to one platform:

- **Windows**: the sandbox runs commands as a different, restricted account, and the Editor's
  discovery file has an owner-only ACL, so reading it fails and surfaces as "no Editor found".
- **macOS**: the discovery file is readable, but the sandbox refuses the loopback connection to
  the Editor's local server, which looks exactly like a server that never listened.

So **ask whether an Editor is open** before you conclude none is. Told it is, name your sandbox as
the suspect. **Never propose switching the sandbox off**; propose running that one command outside
it, or widening its file or network allowance. Do not reroute in silence either: a separate
headless Editor standing in for the live one gives a different, sometimes partial answer while
nobody is told the task changed. Away from a sandbox, "no Editor" means what it says.

## 3. Agent setup, and the skill that shadows this one

| Command | What it writes |
|---|---|
| `unity setup claude` (and `codex`, `copilot`, `grok`, `antigravity`, `qwen`, `opencode`, `vscode`, `all`) | Unity's own agent plugin and its skills into that agent; `--dry-run` prints the commands |
| `unity skill install <client>` | Unity's skills, user-wide by default (`--local` for the project), **one of them named `unity-cli`**; `--list` shows the clients and skills |
| `unity pipeline install` · `unity pipeline upgrade` | also the `unity-pipeline` skill, in the calling agent and in any client where a Unity skill is already installed, unless `--no-skill` |
| `unity skill refresh` | re-renders earlier installs, and adds `unity-pipeline` where a user-wide `unity-cli` exists |

`unity-dev` does not need any of them: this skill documents the CLI itself. **The trap is the
name.** `unity skill install claude-code` writes `~/.claude/skills/unity-cli`, a user skill with
the same name as this one, and two skills of one name is silent shadowing, not an error: an
agent may load either. Notice it:

```bash
unity skill install --list --format json      # data.items[].skills[]: each skill's path and status
unity skill sync claude-code --dry-run         # what an install would change; warns when a user-wide skill hides a project one
```

Avoid it by reading before installing and installing only what you need, then remove a copy you
did not want:

```bash
unity skill show --skill unity-pipeline
unity skill install claude-code --skill unity-pipeline --dry-run
unity skill uninstall unity-cli --client claude-code --dry-run
unity skill disable unity-cli --client claude-code
unity pipeline install --project-path . --no-skill
```

`uninstall` deletes only files the CLI wrote and keeps a copy you edited unless `--force`.
A non-interactive install skips an outdated copy and exits `0` unless `--yes`; `--force` takes over
a copy the CLI did not write. A `--local` install also mirrors the skill that the project's
`com.unity.pipeline` package carries, since `Library/PackageCache` is a place no client scans.

## 4. `unity shell`: one warm process instead of many

```bash
unity shell
# unity> use project /path/to/CourierRun     # seeds the project for later commands
# unity> set format json                     # session default; a per-command flag still wins
# unity> context                             # what is currently set
# unity> editors --installed
```

No `unity` prefix inside, history persists, password-shaped values are masked as `***` before they
are written to history, and a setting changed by one command is seen by the next.

Machine mode speaks NDJSON both ways:

```bash
unity shell --protocol ndjson
{"id":"1","argv":["editors","--installed"]}
{"id":"1","exitCode":0,"envelope":{"success":true,"…":"…"}}
{"type":"shutdown"}
```

A request carries an optional `id` (echoed back) and either `argv` (pre-tokenized, preferred) or
`command` (a raw string). The reply carries the `id`, an in-band `exitCode`, and the envelope
`--format json` would print. A malformed line gets an error frame; `{"type":"shutdown"}` or EOF
ends the session. Piped (`… | unity shell`) it exits with the first failing command's code.

> **Only feed it commands you composed yourself.** A REPL that executes lines executes lines from
> wherever they came: never build one from a log, an issue body, a package's error text or model
> output nobody reviewed (`unity-debug` → `reference/cli-harness.md`).

## 5. `unity collaboration`

`unity collaboration` (alias `collab`) manages Unity Cloud annotations, attachments, thumbnails,
Jira links, reactions and read state. It talks to a Unity Cloud organisation and touches no
working tree; it is not version control (`reference/version-control.md`).

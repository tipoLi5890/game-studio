# The editor's MCP server: plugins, settings, client entry, proxy, ports

The Unreal MCP feature is an MCP server inside the editor process, marked Experimental. Its
behaviour changes between engine lines; this file describes the released line's documented
behaviour, and the settings page of the editor in use is the final word.

## 1. In the editor

| What | Where |
|---|---|
| Plugins | Edit > Plugins: "Unreal MCP" (`ModelContextProtocol`), "All Toolsets" (`AllToolsets`), "Toolset Registry", "Terminal". Enable them; without `AllToolsets` the server exposes no tools |
| Settings | Edit > Editor Preferences > General > Model Context Protocol: Auto Start Server (off by default), Server Port Number (8000), Server URL Path (`/mcp`), Enable Tool Search (on) |
| Where the settings land | `Saved/Config/<Platform>Editor/EditorPerProjectUserSettings.ini`, `[/Script/ModelContextProtocolEngine.ModelContextProtocolSettings]`: `bAutoStartServer`, `ServerPortNumber`, `ServerUrlPath`, `bEnableToolSearch` |
| The log | category `LogModelContextProtocol` |

## 2. Starting and stopping

| Console command | Effect |
|---|---|
| `ModelContextProtocol.StartServer [port]` | starts the server (on a port of your choice) |
| `ModelContextProtocol.StopServer` | stops it |
| `ModelContextProtocol.RefreshTools` | rebuilds the tool list |
| `ModelContextProtocol.GenerateClientConfig ClaudeCode` | writes the client entry (also `Cursor`, `VSCode`, `Gemini`, `Codex`, `All`; the Codex file is written once and never overwritten) |

On the command line: `-ModelContextProtocolStartServer` starts it with the editor,
`-ModelContextProtocolPort=<port>` picks the port.

## 3. The endpoint and the client entry

- The endpoint is `http://127.0.0.1:8000/mcp` by default (port and path from §1). The listener's
  bind address comes from `[HTTPServer.Listeners]` `DefaultBindAddress`.
- The transport is HTTP and SSE only: no stdio, no WebSocket.
- The client entry in `.mcp.json`, at the workspace root for a source build or beside the
  `.uproject` for an installed build:

  ```json
  {
    "mcpServers": {
      "unreal-mcp": { "type": "http", "url": "http://127.0.0.1:8000/mcp" }
    }
  }
  ```

  The server names itself `unreal-mcp` (`serverInfo.name`).

## 4. The stdio proxy

For a client that speaks only stdio, the engine ships a proxy, `unreal_mcp_proxy`, under
`Engine/Plugins/Experimental/ModelContextProtocol/Extras/Proxy/`: `Bin/Win64/unreal_mcp_proxy.exe`,
`Bin/Mac/unreal_mcp_proxy`, `Bin/Linux/unreal_mcp_proxy`, `Bin/LinuxArm64/unreal_mcp_proxy`.
Its `install` command (with `--mcp-json <path>`) rewrites the client file: the entry becomes
`unreal-mcp-proxy` (stdio), the original kept under `_upstreamEntry`; `uninstall` removes it.
The proxy adds a status tool, `unreal_mcp_status`.

## 5. Ports and several editors

One port serves one editor. Two editors open at once (two projects, or two workspaces of one)
need a fixed port each: `ServerPortNumber` in each project's settings, or
`-ModelContextProtocolPort=<port>` on each command line, and a client entry per port.

```bash
python3 scripts/mcp_config_check.py CourierRun --other ../ParcelLab
```

fails when both projects resolve to one port.

## 6. Which editor answered

The server reports instance metadata, `_meta["com.epicgames.unrealengine/instance"]`, with `processId`,
`engineVersion`, `engineBranch`, `engineChangelist`, `projectName`, `engineDirectory`,
`projectDirectory` and `projectFile`. Compare `projectFile` with the project you mean to change
before the first edit: with several editors open, the port decides which one you reach.

## 7. Tools, as the server lists them

With Enable Tool Search on, the server lists a few meta-tools instead of every tool: discovery
starts with `list_toolsets`, and `call_tool` runs a tool of a toolset; the other discovery tools
are the ones the server lists, and their names differ between engine lines. Toolsets the documentation names include `SceneTools`,
`ActorTools`, `MaterialInstanceTools` and `ObjectTools`; `LiveCodingToolset.CompileLiveCoding`
rebuilds C++ through Live Coding. With Enable Tool Search off, the tools are listed without the
meta-tools.

---
max_turns: 3
timeout_seconds: 180
runs: 1
tags: [routing]
allowed_tools: [Skill, Read, Glob, Grep]
---

I want CI to run a Python script in the Unreal editor with no window and tell me whether it really succeeded, not just that the process exited 0.

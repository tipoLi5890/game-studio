---
max_turns: 3
timeout_seconds: 180
runs: 1
tags: [routing]
allowed_tools: [Skill, Read, Glob, Grep]
---

Our CI runs `unity test` on the Unity project and it exits 8 on some runs, 6 on others and once 14. Which of those should the pipeline retry, and which mean the code is broken?

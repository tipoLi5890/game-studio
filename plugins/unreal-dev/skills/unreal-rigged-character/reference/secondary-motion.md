# Secondary motion: the asset side's spring chains

> Part of the `unreal-rigged-character` skill. `character-autorig` (`game-assets` plugin) writes
> `<stem>.secondary.json` (`secondary/2`) beside the exported model: the loose parts that swing (a
> hood, a bag, a hem, straps), each a chain of `cc_` bones hanging from a body bone, and the body
> colliders they must stay out of. The engine has two Animation Blueprint nodes for physics-based
> secondary motion; the chain plan picks one per chain, and a person sets the nodes up.

## 1. Check the file against the skeleton first

```bash
python3 scripts/role_map_chains.py --role-map courier.role-map.json \
    --skeleton Courier.unreal.skeleton.json --secondary Courier.secondary.json \
    --out ImportPlans/courier.chains.json
```

```
spring hood: RigidBody, bound bone cc_hood_01.x, chain end cc_hood_end.x
role_map_chains: PASS 21 chains, root root.x, 1 spring chains, 3 colliders, ...
```

With no engine, per chain: every bone and the parent are bones of the skeleton; the bones run
parent to child from the parent down; the `parent_role` names the same bone the role map gives
that role (a renamed parent is found through its role, with a warning); and each collider's bones
exist. A spring bone missing from the skeleton means the export left the chain out: export the rig
with its spring chains before building anything on it. A file stamped `secondary/1` is read with
one warning and its roles are not used.

## 2. Two nodes, one per chain

| | AnimDynamics | RigidBody |
|---|---|---|
| Simulates | bodies of its own; it does not use the Physics Asset | the character's Physics Asset |
| A chain | Chain on; Bound Bone the first bone, Chain End the last | a body per chain bone with Physics Mode Simulated; the body bones Kinematic |
| The body colliders | not read; the node has only its own limits (Use Planer Limits, Use Spherical Limits) | bodies of the Physics Asset on the colliders' bones (`a`, and `b` for a capsule), Kinematic |
| Space | — | component space: the AnimGraph converts to it and back |
| Plan's `route` | a chain when the file has no colliders, or when the chain's `colliders` is `[]` | every other chain |

AnimDynamics is the light one: nothing to set up outside the Animation Blueprint. RigidBody needs
the Physics Asset, made at import (`create_physics_asset`, `unreal-asset-import`) or from the
skeletal mesh in the Content Browser (Create > Physics Asset > Create); a chain that must not pass
through the courier's head or back needs it. Its node also has Override Physics Asset, Simulation
Space, Overlap Channel and Reset Dynamics, which the EventGraph calls (a respawn at the depot, for
example).

Both nodes go in the AnimGraph of the courier's Animation Blueprint
(`unreal-animation` → `reference/anim-instance.md`).

## 3. The asset side's numbers

`secondary/2` gives `stiffness` and `drag` per 1/60 s, `gravity` as a multiple of world gravity,
`max_angle_deg`, `radius` in metres, and optionally `wind` and `inertia`. The plan carries them as
`hints`; no formula turns them into the nodes' settings. Start from the settings nearest in meaning,
then tune on the running character:

| `secondary/2` | AnimDynamics setting |
|---|---|
| `gravity` | Gravity Scale (Use Gravity Override, Gravity Override for a fixed vector) |
| `drag` | Linear Damping Override, Angular Damping Override |
| `stiffness` | Angular Spring, Linear Spring Constraint (the node has no "stiffness" label) |
| `max_angle_deg` | Angular Limits Min, Angular Limits Max |
| `wind` | Enable Wind, Wind Scale |
| `radius`, the colliders | the RigidBody route: body sizes in the Physics Asset |

Keep the `secondary/2` file as the record of intent: when the asset side changes a chain, the plan
says which node to revisit.

## 4. From the symptom

| You see | Cause | Fix |
|---|---|---|
| `FAIL secondary: chain hood: cc_hood_01.x, ... not in the skeleton` | the export left the spring bones out | export the rig with its spring chains |
| `FAIL secondary: chain hood: cc_hood_02.x is not a child of cc_hood_01.x` | the file and the export disagree on the chain | rebuild the file from the rig that was exported |
| The hood swings through the head | an AnimDynamics chain: the body colliders are not read | the RigidBody route with a head body |
| A chain hangs still | the node is not in the AnimGraph's path to the output, or the chain's bodies are not Simulated | check the graph and the Physics Mode of each chain body |

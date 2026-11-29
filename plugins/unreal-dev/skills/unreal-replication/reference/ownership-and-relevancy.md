# Authority, ownership and relevancy

Three questions decide what a machine may do with an actor and what it receives: who has
authority over it (§1), which connection owns it (§2), and whether it is relevant to a client
right now (§3). §5 lists what never replicates, §6 how to run several players.

## 1. Authority, roles and net modes

Every actor has a local role on each machine and a remote role, the role it has on the other
end (`GetLocalRole()`, `GetRemoteRole()`, of type `ENetRole`):

| Machine | A client's courier pawn: local role | Remote role |
|---|---|---|
| The server | `ROLE_Authority` | `ROLE_AutonomousProxy` |
| That courier's client | `ROLE_AutonomousProxy` | `ROLE_Authority` |
| Any other client | `ROLE_SimulatedProxy` | `ROLE_Authority` |

`ROLE_None` is the fourth value. **An actor that a client spawns itself, and that does not
replicate, reads `ROLE_Authority` on that client** (remote role `ROLE_None`): there, authority
means "this copy is the only one", not "this is the server".

The net mode says what kind of process this is (`GetNetMode()` on actors, components and the
world, `IsNetMode(...)` on actors and the world, of type `ENetMode`): `NM_Standalone`,
`NM_DedicatedServer`, `NM_ListenServer` (a server with a local player, the host) and `NM_Client`.

| The question | Ask |
|---|---|
| May this machine change the actor's state? | `HasAuthority()`; on a component `GetOwnerRole() == ROLE_Authority` |
| Is this pawn driven by a player on this machine? | `IsLocallyControlled()` on the pawn; `IsLocalController()` on the controller |
| Is this the owning client's copy? | `GetLocalRole() == ROLE_AutonomousProxy` |
| Is this a dedicated server, a host, a client? | `GetNetMode()`, `IsNetMode(NM_DedicatedServer)` |

On a listen server the host's own pawn answers yes to both the authority and the local-control
questions: test it as a separate case.

## 2. Owner and owning connection

- An actor's **owning connection** is the connection of the player controller at the top of its
  owner chain. A client that connects gets a player controller on the server; the controller
  that possesses a pawn becomes the pawn's owner; actors owned by the pawn share its connection;
  after unpossession the connection no longer owns the pawn.
- `GetOwner()` returns the owner (an actor may have none); `SetOwner(NewOwner)`, called on the
  server, makes an actor part of a player's chain (a courier's spawned parcel bag, for one).
  `GetNetConnection()` returns the owning connection.
- A component's `GetOwner()` walks its outer chain to its actor; its RPCs and conditions use that
  actor's ownership. That is why `UParcelComponent` sits on the courier's pawn.
- Ownership decides who may call a Server RPC (`reference/rpcs.md` §2) and who receives
  `COND_OwnerOnly` and `COND_SkipOwner` properties (`reference/properties.md` §2).

## 3. Relevancy

The server replicates an actor to a client only while the actor is relevant to that client; a
client that loses relevancy for a pickup stops receiving it, and a far-off parcel disappears and
comes back as the courier nears it. The rules, in substance:

| Setting or case | Relevant to |
|---|---|
| `bAlwaysRelevant` | every client |
| owned by the client's player controller or pawn | that client |
| `bOnlyRelevantToOwner` | only the owning connection |
| `bNetUseOwnerRelevancy` | whatever its owner is relevant to |
| hidden, with a root component that does not collide | nobody |
| otherwise | clients whose viewpoint is within `NetCullDistanceSquared` (a squared distance) |

Overrides and helpers on `AActor`: `IsNetRelevantFor` (a custom rule), `ForceNetRelevant`,
`IsWithinNetRelevancyDistance`, and `GetNetPriority` (the order among relevant actors when
bandwidth is short). Courier choices: pickups keep the distance rule; a route marker that only its
courier sees is `bOnlyRelevantToOwner`; the depot that every courier must see from anywhere is
`bAlwaysRelevant`.

## 4. Update rate and movement

- `NetUpdateFrequency` (set with `SetNetUpdateFrequency`) is how often a second the server
  considers the actor for an update. A still pickup needs little; a courier's pawn needs more.
- `bReplicateMovement` sends the actor's movement. A pickup that never moves leaves it off.

## 5. What never replicates

| Thing | Why | Put the data in |
|---|---|---|
| The game mode | it exists only on the server | the game state, the player states |
| The game instance and every subsystem | they are not replicated | a replicated actor, such as the game state |
| A plain `UObject` | only a replicated subobject of an actor replicates | a component, or a replicated subobject (`reference/properties.md` §4) |
| An actor without `bReplicates = true`, a component not set to replicate | replication is opt-in | §1 of `reference/properties.md` |
| A property without `Replicated` or `ReplicatedUsing` | the same | the same |
| A change written on a client | the server sends, clients receive | a Server RPC |
| The player controller, as seen by other clients | it exists on the server and its own client only | the player state |
| An actor spawned by a client | it exists on that client only | spawn it on the server |
| An RPC sent before a client joined or became relevant | an RPC is an event | a replicated property |

## 6. Running several players

**In the editor:** Editor Preferences > Level Editor > Play > Multiplayer Options sets the
Number Of Players and the net mode: offline (standalone), as a listen server (the first window
hosts), or as a client (with a separate server); and whether the players share one process. The
labels vary; look for them by meaning. Logging `GetLocalRole()` and
`GetNetMode()` with each line tells the windows apart.

**As separate processes**, which also exercises travel and a real connection (finding the
binary: `unreal-editor-python` → `reference/headless-runs.md`):

```bash
# a dedicated server
"$editor" "$project/CourierRun.uproject" -server -log
# each client, in its own window
"$editor" "$project/CourierRun.uproject" -game -log -windowed -ResX=1280 -ResY=720
```

Then connect each client with the console command `open 127.0.0.1:<PORT>`, typed into its
console or passed as `-ExecCmds="open 127.0.0.1:<PORT>"`. The editor's own multiplayer play
connects with `open 127.0.0.1:17777`.

What a two-courier run checks:

1. Each client sees the other courier's parcel count change (a replicated property).
2. Handing parcels in on a client changes the score on every machine (a Server RPC, then a
   replicated player state).
3. The listen-server host's own display changes too (the server-side reaction, not only the
   repnotify).
4. A client that connects after a parcel was collected sees it gone (state, not a multicast).
5. A client that calls a Server RPC on an actor it does not own changes nothing (§2).

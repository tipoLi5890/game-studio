# Sockets and held props

> Part of the `unreal-rigged-character` skill. The parcel the courier carries is an asset of its own
> (`SM_Parcel`, imported as a static prop by `unreal-asset-import`); the courier's skeletal mesh
> holds a socket on the hand, and game code attaches the parcel to it at runtime.

## 1. The prop stays separate

The asset side hands a held prop over as its own mesh, with either a socket bone or the grip offset
it read in Blender (`blender-retarget` (`game-assets` plugin) → `reference/engine-handoff.md`, a
held prop). A prop exported under the hand bone comes into the engine welded to the body
(`unreal-asset-import` → `reference/fbx-options.md`, bones in the mesh's hierarchy): send it back to
be exported on its own. Swapping, dropping and delivering the parcel are game code
(`UParcelComponent`, `unreal-replication`), not part of the mesh.

## 2. A socket on the mesh, from Python

The hand bone is the end of the plan's `RightArm` chain, so the socket follows the role map rather
than a typed bone name:

```python
import json
import unreal

with open('C:/Work/CourierRun/ImportPlans/courier.chains.json', encoding='utf-8') as f:
    plan = json.load(f)
hand = next(c['end'] for c in plan['chains'] if c['name'] == 'RightArm')

mesh = unreal.load_asset('/Game/CourierRun/Characters/SKM_Courier')
socket, index = mesh.find_socket_and_index('ParcelSocket')
if socket is None:
    socket = unreal.new_object(unreal.SkeletalMeshSocket, outer=mesh)
    socket.set_editor_property('socket_name', 'ParcelSocket')
    mesh.add_socket(socket, add_to_skeleton=False)        # the socket belongs to this mesh
socket.set_editor_property('bone_name', hand)
unreal.EditorAssetLibrary.save_loaded_asset(mesh, False)
```

| `SkeletalMeshSocket` | Holds |
|---|---|
| `socket_name` | the name game code attaches to |
| `bone_name` | the bone it follows |
| `relative_location`, `relative_rotation`, `relative_scale` | the grip offset from that bone (`get_socket_local_transform()` and `set_socket_local_transform(transform)` read and write them as one transform) |

The offset is the grip: set it by eye in the mesh's socket preview, or from the asset side's grip
offset converted to centimetres. A socket bone the asset side exported is the same case with no
offset: a socket on that bone. `num_sockets()` and `get_socket_by_index(i)` list what the mesh
already holds.

## 3. Attaching at runtime

```cpp
#include "Components/SkeletalMeshComponent.h"
#include "Engine/EngineTypes.h"
#include "GameFramework/Actor.h"

// The parcel's actor goes into the courier's hand; the socket comes from section 2.
bool AttachParcelToHand(AActor* Parcel, USkeletalMeshComponent* CourierMesh)
{
    return Parcel->AttachToComponent(
        CourierMesh, FAttachmentTransformRules::SnapToTargetNotIncludingScale, TEXT("ParcelSocket"));
}
```

`AActor::AttachToComponent(USceneComponent* Parent, const FAttachmentTransformRules& AttachmentRules,
FName SocketName)` attaches the actor's root component at the socket. The rules are constants of
`FAttachmentTransformRules` (`Engine/EngineTypes.h`): `SnapToTargetNotIncludingScale`, the one the
example uses for a held prop, `SnapToTargetIncludingScale`, `KeepWorldTransform` and
`KeepRelativeTransform`; each sets a `LocationRule`, a `RotationRule` and a `ScaleRule`
(`EAttachmentRule`) and `bWeldSimulatedBodies`.

The courier's mesh is `ACharacter::GetMesh()` on `ACourierCharacter`
(`unreal-gameplay-framework`). In Blueprint the node is Attach Actor To Component, with one rule
each for location, rotation and scale. Who may attach in a networked game, and how the carried
parcels replicate: `unreal-replication`.

## 4. From the symptom

| You see | Cause | Fix |
|---|---|---|
| The parcel sits at the wrist, not in the palm | the socket has no grip offset | set `relative_location` and `relative_rotation` (§2) |
| The parcel is part of the body mesh | it was exported under the hand bone | export it on its own; attach it at runtime |

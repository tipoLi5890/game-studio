<div align="center">

<h1>game-studio</h1>

<p><b>Game-development skills that make Claude Code and Codex work like a careful developer — and prove each step.</b></p>

<p><i>Split into plugins you install by need: game-assets (10 skills), unity-dev (51), godot-dev (28) and unreal-dev (17).</i></p>

<p>
<a href="plugins/unity-dev/.claude-plugin/plugin.json"><img alt="version" src="https://img.shields.io/badge/dynamic/json?url=https%3A%2F%2Fraw.githubusercontent.com%2FtipoLi5890%2Fgame-studio%2Fmain%2Fplugins%2Funity-dev%2F.claude-plugin%2Fplugin.json&query=%24.version&label=version&color=blue"></a>
<a href="https://github.com/tipoLi5890/game-studio/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/tipoLi5890/game-studio/actions/workflows/ci.yml/badge.svg"></a>
<a href="LICENSE"><img alt="licence: MIT" src="https://img.shields.io/badge/licence-MIT-green"></a>
<img alt="Unity 6" src="https://img.shields.io/badge/Unity-6-black?logo=unity">
<img alt="Godot 4" src="https://img.shields.io/badge/Godot-4-478cbf?logo=godotengine">
<img alt="Unreal Engine 5" src="https://img.shields.io/badge/Unreal%20Engine-5-313131?logo=unrealengine">
<img alt="works with Claude Code · Codex" src="https://img.shields.io/badge/works%20with-Claude%20Code%20%C2%B7%20Codex-d97757">
</p>

<p><b>English</b> · <a href=".github/README.zh-TW.md">繁體中文</a> · <a href=".github/README.zh-CN.md">简体中文</a> · <a href=".github/README.ja.md">日本語</a></p>

<img src=".github/media/hero.jpg" alt="Two rows, each one character through four skills. Top, 2D: a character still, the same character keyed onto transparency, a strip of its run loop, and the sprite running in a Unity scene. Bottom, 3D: a concept drawing of another courier, its generated 3D mesh repainted from that drawing, the rig's joint markers, and the rigged character in two extreme poses" width="100%">

</div>

## Try asking

| You say | What happens |
|---|---|
| "The runner's jump doesn't always register." | `unity-input` latches each press in `Update`, spends it once in `FixedUpdate`, and a journey test proves one press gives one jump |
| "The sentry sees the runner through walls." | `unity-game-ai` builds the vision cone from distance, angle and one line-of-sight cast; a journey proves the chase starts only after sight |
| "It hitches when the third pickup spawns." | `unity-profiling` samples that moment in 90-frame windows (median, p95, worst), reads the work and GC counters, and compares before and after |
| "Turn this drawing of the runner into a character that runs in Unity." | `game-character-pipeline` sets the quality target and route first, then hands stages S0–S13 — views, 3D, rig, motion, engine import — to the skill that owns each, gated |
| "Rig the sentry. He wears a long coat." | `character-autorig` takes the skirt route: it follows each leg inside the coat to the crotch, weights the coat over the hips and both thighs, and fails the rig if a squat tears it open between them |
| "Show me the courier run before we write code." | `unity-game-brief` builds a timed simulated-gameplay preview from the game's own rule constants, with every sound logged |
| "Make a walk loop from this still of the runner." | `sprite-from-video` has a video model walk the still in place, keys every frame against the key the model actually painted, finds the loop by measurement, and writes equal-canvas frames plus `frames.json` |
| "Cut this drawing of the guard into layers and rig it in Unity." | `comfyui-asset-generation` cuts it into one layer per moving part and fills what the arms hide; `unity-2d-animation` gives the PSB bones, meshes and weights with no Skinning Editor step, the pole and shield riding his hands |
| "Put it on my iPhone — without opening Xcode." | `unity-ios-build` runs a headless build, a compile gate, signing with what your Mac holds, a `devicectl` install, and reads the app's console |
| "My Godot run exits 0 — did the change actually work?" | `godot-verify` imports the project headless, loads every script, scene and shader, runs the scenes for N frames, and reads PASS or FAIL from Godot's error lines and its own sentinel, never from the exit code |
| "Bring the rigged courier into Godot on the humanoid skeleton." | `godot-rigged-character` turns the asset side's bone names into a BoneMap, writes it into the model's import settings and re-imports headless: the skeleton comes out with Godot's humanoid bone names, checked on every import |
| "The client never sees the parcel count change in my Unreal game." | `unreal-replication` reads the headers and sources with no engine and names what fails silently: a replicated property never registered, a notify that is not a `UFUNCTION`, a Server RPC on the game state, which no client owns |
| "Run this Unreal editor script headless and tell me whether it worked." | `unreal-editor-python` runs the editor with no window under a wall-clock timeout and reads the verdict from the script's own sentinel line and the log's `Error` lines, never from the exit code alone |

## Plugins

Install what you need; each plugin works on its own.

| Plugin | What it covers | Start here | Install |
|---|---|---|---|
| **game-assets** (10 skills) | Engine-neutral art and character work: concept art and sprites, 3D from an image, textures, a rigged and animated humanoid, motion from video, an asset ledger. It hands plain files (FBX, `frames.json`, rig data) to an engine plugin. | `game-character-pipeline` | `game-assets@game-studio` |
| **unity-dev** (51 skills) | Unity 6, from an empty project to a verified build on a real phone: gameplay, UI, 2D and 3D worlds, production, polish, shipping, backend. | `unity-gameplay`, `unity-game-ui`, `unity-live-services` | `unity-dev@game-studio` |
| **godot-dev** (28 skills) | Godot 4, from an empty project to an exported build: gameplay, UI, 2D and 3D worlds, the assets `game-assets` makes, tests, profiling and export, each checked headless where Godot allows it. | `godot-gameplay`, `godot-ui`, `godot-verify` | `godot-dev@game-studio` |
| **unreal-dev** (17 skills) | Unreal Engine 5 from the command line: C++ reflection, modules and builds, headless editor Python, logs and config, automation tests, packaging, scripted asset import and the gameplay framework, input, abilities and replication. It uses the editor's MCP server only when a project has one set up. | `unreal-project` | `unreal-dev@game-studio` |

`unreal-dev` complements Epic's official Unreal Engine plugin for Claude Code, which operates a
live editor through the editor's MCP server; `unreal-dev` covers what lives in files and runs from
a terminal, and repeats none of that editor operation. Nothing in `unreal-dev` has been compiled or
run in Unreal Engine: it is written against Epic's documentation for the line in
[`VERSIONS.md`](VERSIONS.md), and its scripts are checked by their own selftests.

A plugin for web games (three.js, Phaser) is planned.

## Install

```bash
claude plugin marketplace add tipoLi5890/game-studio
claude plugin install game-assets@game-studio
claude plugin install unity-dev@game-studio
claude plugin install godot-dev@game-studio
claude plugin install unreal-dev@game-studio
```

Install any of them, on its own or beside the others.

**Codex** reads the same tree: point it at `.agents/plugins/marketplace.json`, or at
`plugins/<name>/.codex-plugin/plugin.json` for one plugin on its own. Both are generated from the
Claude-format manifests, so they cannot come to say anything different.

**Or copy** the skills straight into a project: `plugins/<name>/skills/*` into `<project>/.claude/skills/`.

### Moving from unity-dev-skills

The repository was renamed from `unity-dev-skills` to `game-studio`, and the old URL redirects. The
marketplace is now `game-studio` (it was `unity-dev`), and the one plugin became two, so switch by hand:

```bash
claude plugin marketplace remove unity-dev
claude plugin marketplace add tipoLi5890/game-studio
claude plugin install game-assets@game-studio   # the asset and character skills
claude plugin install unity-dev@game-studio     # the Unity skills
```

Removing the old `unity-dev` marketplace also uninstalls the old `unity-dev@unity-dev` plugin, and the installs above replace it; skip the removal and you keep two copies of the same skills.

### Requirements

- **Required:** Claude Code or Codex; a Unity 6 project for `unity-dev`; for `godot-dev`, a Godot 4 project and the Godot
  binary its scripts run headless (the standard build, found through `GODOT_BIN` or `--godot`); for `unreal-dev`, an Unreal
  Engine 5 C++ project, and the engine (found through `UE_ROOT` or `--engine`) for the scripts that start it, while its
  static checks need neither; Python 3.10 or newer for the scripts, with
  NumPy and Pillow for the ones that read images or audio.
- **Optional, for `game-assets` only:** Blender, in a version your Auto-Rig Pro
  release supports (`character-autorig` explains); Auto-Rig Pro, a paid add-on by Artell: please
  buy a genuine licence from [Gumroad](https://artell.gumroad.com/l/auto-rig-pro) or
  [Superhive](https://superhivemarket.com/products/auto-rig-pro), which funds its development and
  brings its updates (the optional AI files come with it, one device per licence); a self-hosted
  ComfyUI on a GPU machine, or stage by stage a cloud API instead (fal, Tripo, Meshy or OpenAI,
  chosen in `.game-assets/config.toml`: `comfyui-asset-generation` → `reference/backends.md`); the
  `codex` CLI for 2D art; SciPy for `mesh-texture-paint` and for the part, layer and scene scripts in
  `comfyui-asset-generation`.
- **Optional, for video:** ffmpeg, for anything that writes one (previews, reels, sprites from video).
- **Optional, for devices:** a Mac with Xcode 15 or newer for iOS; the Android SDK for Android.

`unity-dev`, `godot-dev` and `unreal-dev` need none of the asset-pipeline or video tools; a phone build needs only what
that platform already asks for.

## See it work

*Some of these span two plugins: each arrow names a skill, and the Skills section below says which plugin carries it.*

### See the game before code

<div align="center">
<img src=".github/media/preview.gif" alt="A top-down courier run: the runner runs up a three-lane road, picks up parcels, passes a sentry, goes through one gate while it is open and hits the next once it has closed" width="400">
<p><sub>A simulated-gameplay preview of the courier run, drawn with the game's own art.</sub></p>
</div>

[`unity-game-brief`](plugins/unity-dev/skills/unity-game-brief/SKILL.md) →
[`codex-visual`](plugins/game-assets/skills/codex-visual/SKILL.md)

Every pickup and gate is timed from the game's own rule constants and logged as an event, before
any code is written.

### From one still to a sprite that runs in Unity

<div align="center">
<img src=".github/media/sprites.gif" alt="Left: the runner's still on a green key. Right: four transparent animations of the same runner playing side by side on a checkerboard: idle, walk, run and jump" width="800">
<p><sub>One still on a green key: a breathing idle made from the still alone, then walk, run and jump cut from generated video.</sub></p>
</div>

<div align="center">
<img src=".github/media/keying.jpg" alt="The same close-up of the runner's hair and face keyed two ways: a plain green key leaves a bright green rim; sprite-from-video leaves a clean edge" width="640">
<p><sub>A plain green key leaves a green rim; <code>sprite-from-video</code> keys against the green the model actually painted and removes the spill.</sub></p>
</div>

<div align="center">
<img src=".github/media/unity.gif" alt="A Unity 6 2D scene: the runner sprite runs along a street, jumps three traffic cones, collects parcels, then runs through a gate and stops" width="720">
<p><sub>The same sprites in Unity 6: the runner jumps every cone, collects every parcel and runs through the gate.</sub></p>
</div>

[`codex-visual`](plugins/game-assets/skills/codex-visual/SKILL.md) →
[`comfyui-asset-generation`](plugins/game-assets/skills/comfyui-asset-generation/SKILL.md) →
[`sprite-from-video`](plugins/game-assets/skills/sprite-from-video/SKILL.md) →
[`unity-2d-sprites`](plugins/unity-dev/skills/unity-2d-sprites/SKILL.md) →
[`unity-2d-controller`](plugins/unity-dev/skills/unity-2d-controller/SKILL.md)

### From a dull generated texture to one that matches the concept

<div align="center">
<img src=".github/media/texture.gif" alt="A turntable in four columns: the runner with the texture image-to-3D baked, the same runner repainted, then the courier backpack baked and repainted. The repainted versions have brighter, cleaner colours and sharper details: the face, the gloves, the straps and their stitching" width="800">
<p><sub>Same meshes, same UVs. In each pair, left is the texture image-to-3D baked; right is the texture repainted from the concept art.</sub></p>
</div>

<div align="center">
<img src=".github/media/texture-steps.jpg" alt="Five panels of one camera: the concept art from behind, the untextured mesh, the render handed to the model (painted views in colour, the rest shown with the baked texture as a prior), the model's repaint, and the mesh after the repaint is projected into its texture" width="800">
<p><sub>One step of the loop: render what is painted so far, have a local edit model repaint that view against the concept art, gate it, project it into the UV texture, then pick the next camera.</sub></p>
</div>

[`codex-visual`](plugins/game-assets/skills/codex-visual/SKILL.md) →
[`comfyui-asset-generation`](plugins/game-assets/skills/comfyui-asset-generation/SKILL.md) →
[`mesh-texture-paint`](plugins/game-assets/skills/mesh-texture-paint/SKILL.md)

Image-to-3D gets the shape right and the colours muddy. This keeps the mesh, its UVs and its baked
normal and occlusion maps, and repaints only the base colour, one camera at a time, on your own
ComfyUI. Every view is checked against the render before it touches the texture (outline, collage,
colour drift, a washed-out background), and a close-up pass on the head sharpens the face.
The default edit model is P-H3-Image, on MiniMax H3: its licence excludes the US, the EU, the UK and
Korea, outputs included. For a game sold there or worldwide, `--backend qwen` repaints with
Qwen-Image-Edit (Apache-2.0).

### From one drawing to a moving, rigged character

<div align="center">
<img src=".github/media/motion.gif" alt="Top: a machine-generated two-camera video of the character, front and side. Bottom: the character's rig driven by the motion solved from that video" width="640">
<p><sub>Top: a generated two-camera video. Bottom: the character's rig, driven by the motion solved from it.</sub></p>
</div>

[`codex-visual`](plugins/game-assets/skills/codex-visual/SKILL.md) →
[`comfyui-asset-generation`](plugins/game-assets/skills/comfyui-asset-generation/SKILL.md) →
[`mesh-texture-paint`](plugins/game-assets/skills/mesh-texture-paint/SKILL.md) →
[`character-autorig`](plugins/game-assets/skills/character-autorig/SKILL.md) →
[`humanoid-motion`](plugins/game-assets/skills/humanoid-motion/SKILL.md) →
[`unity-rigged-character`](plugins/unity-dev/skills/unity-rigged-character/SKILL.md)

The 3D model, the rig and the motion are made on your own machines; only the 2D art goes through
the `codex` CLI. The two-camera solve is ported from [anymove](https://github.com/patch-gg/anymove) (Apache-2.0;
see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)).
The sprite clips and the motion video are machine-generated with MiniMax H3, run locally on its open
weights under the MiniMax H3 Community License Agreement.

### A bag and hood that follow the run

<div align="center">
<img src=".github/media/secondary.gif" alt="The courier runner seen from behind, twice side by side, through a run, a lane change, a jump, a stop and a turn. Left, chains off: the bag, hood and hair move rigidly with the body. Right, chains on: the bag and hood swing and lag behind each change of direction, then settle after the stop" width="640">
<p><sub>Same rig, same motion, in Unity. Left: chains off. Right: the spring chains on.</sub></p>
</div>

<div align="center">
<img src=".github/media/secondary.jpg" alt="One frame as the runner starts to turn, side by side. Left, chains off: the bag hangs where it was skinned. Right, chains on: the bag has swung toward the spine, lagging behind the turn" width="640">
<p><sub>The first frames of the turn: with the chains on, the bag lags behind the body.</sub></p>
</div>

[`character-autorig`](plugins/game-assets/skills/character-autorig/SKILL.md) →
[`unity-rigged-character`](plugins/unity-dev/skills/unity-rigged-character/SKILL.md)

The rig step adds bone chains for the bag, hood, hair, jacket hem and shorts (on other characters a
hip bag, a long coat's hem or a cape), and writes how stiff
each is and where the body is to `<name>.secondary.json`. In Unity one command turns them into
spring bones that keep their length and stay out of the body at any frame rate.

### A face and hands that hold up close

<div align="center">
<img src=".github/media/parts.jpg" alt="The same courier runner three times, side by side, each as a full-body front view, a face close-up and a close-up of the right hand. Left, the whole body from one image-to-3D job: the face is soft and smeared, the hair is one heavy lump and the gloved fingers are fused into one block. Middle, the same body with the head generated on its own and the hair split off: sharper eyes, nose, mouth and ears and finer hair spikes, but the same fused hand. Right, the hands generated on their own too and set into the sleeves, and eyeballs behind the painted eyes: four separate fingers in a fingerless orange glove" width="800">
<p><sub>Left: the whole body from one job. Middle: its head made on its own. Right: its hands too, and eyeballs that turn.</sub></p>
</div>

[`comfyui-asset-generation`](plugins/game-assets/skills/comfyui-asset-generation/SKILL.md) →
[`blender-character-rig`](plugins/game-assets/skills/blender-character-rig/SKILL.md) →
[`character-autorig`](plugins/game-assets/skills/character-autorig/SKILL.md)

When the face matters, the head is redrawn from the concept at its own scale, generated as a part of its
own and put back on the whole-body mesh, which keeps the proportions. The hair becomes a third mesh, the
neck seam is hidden in the collar and matched in colour, and the rig step binds the hair to the head.
For hand close-ups each hand is generated on its own with gaps between the fingers and set into the
sleeve, so the rig finds every finger; eyeballs go behind the painted eyes and turn on the eye bones.
For a game build the parts merge into one mesh with one texture atlas, one draw call.

### A long coat and a chibi body through the same rig

<div align="center">
<img src=".github/media/coat.jpg" alt="A sentry in a long coat, untextured, in a deep squat and a high kick, each from the front and the side, in two rows. Top row: each half of the coat follows its own thigh, so the coat gapes open between the legs in the squat and is pulled apart in the kick. Bottom row: the same poses, the coat whole over both thighs and its hem following the raised leg" width="800">
<p><sub>Top: the coat weighted like trousers tears between the thighs. Bottom: on the skirt route it stays whole and its hem follows each leg.</sub></p>
</div>

<div align="center">
<img src=".github/media/chibi.jpg" alt="A chibi courier mascot with a big head, a cap, mitten gloves and a hip satchel: first painted, then untextured in four poses from its rig check: both arms raised, a deep squat seen from the side, one knee raised high, and both mittens closed" width="800">
<p><sub>A chibi mascot whose head is a third of its height: arms up, a deep squat, a knee raised, and the mittens closed, each bending as one piece.</sub></p>
</div>

[`game-character-pipeline`](plugins/game-assets/skills/game-character-pipeline/SKILL.md) →
[`character-autorig`](plugins/game-assets/skills/character-autorig/SKILL.md) →
[`unity-rigged-character`](plugins/unity-dev/skills/unity-rigged-character/SKILL.md)

A person picks the body type at the start. A long coat or a skirt takes the skirt route
(`--body skirt`): the rig follows each leg inside the coat to the crotch, weights the coat over the
hips and both thighs, gives its hem spring chains of its own, and fails if the coat tears between
the legs. A chibi takes its own route (`--body chibi`), with bands and windows for a big head, a
short neck and thick limbs under the same limits, and a mitten is read and bent as one piece. Every
change to the rig is scored on a rig exam: seeded bodies with known joints, and planted faults that
each gate has to catch.

### A layered 2D runner that rigs itself

<div align="center">
<img src=".github/media/layered2d.gif" alt="Two scenes in Unity. First, the 2D courier runner from the front, full body on the left and a close-up of the face on the right: he breathes, blinks and talks. Then the same runner drawn from the side runs along a street whose sky and skyline scroll slower than the shopfronts and road, while a mailbox, a trash bin, a fire hydrant and a traffic cone pass in front, never the same one twice in a row" width="640">
<p><sub>One front and one side drawing, cut into layers and rigged in Unity: blink and talk from the front, a run over the parallax street from the side.</sub></p>
</div>

<div align="center">
<img src=".github/media/layered2d.jpg" alt="Six panels of the 2D courier runner. The front drawing; the same drawing cut into layers, with the bones and joint lines drawn over it; then four poses of the rigged character in Unity: an arm raised, the head turned, a crouch with the arms up and the head turned, and a side view mid-stride" width="800">
<p><sub>The drawing, its layers and bones, and the rig in Unity bent into poses the drawing never showed.</sub></p>
</div>

[`codex-visual`](plugins/game-assets/skills/codex-visual/SKILL.md) →
[`comfyui-asset-generation`](plugins/game-assets/skills/comfyui-asset-generation/SKILL.md) →
[`unity-2d-animation`](plugins/unity-dev/skills/unity-2d-animation/SKILL.md) →
[`unity-2d-rendering`](plugins/unity-dev/skills/unity-2d-rendering/SKILL.md)

The drawing is cut into one layer per moving part on your own ComfyUI, with what the arms and hair hide filled in by Qwen-Image-Edit, and Unity gives the PSB its bones, meshes and weights without a Skinning Editor step; the street is split by depth with Qwen-Image-Layered (both Apache-2.0) and scrolls as parallax with no prop beside its own copy. The same layers also come as a PSD ready for Live2D Cubism, which a person rigs in Cubism Editor under Live2D's own licence. The face is driven by parameters in Cubism's ranges (head angle, eye open, gaze, mouth open) with blink, look-at and lip sync, the head turn shifted by Marigold v2 depth (Apache-2.0); the upper lids come down on a mesh before the drawn closed eye shows; a picture kept in its own pose becomes a standing portrait that breathes, blinks and talks, with a held prop cut out to sway on its own.

### A face on parameters and a portrait that idles

<div align="center">
<img src=".github/media/face2d.gif" alt="Four characters in Unity, side by side. Three stand front-on with arms out, cut into layers: a courier runner in a hoodie, a tennis player in a visor, and a girl in a frilled dress with twin curls; each breathes, blinks, looks around, turns the head a little and talks. The fourth is a painted tennis player kept in her own pose, one hand on her visor and a racket in the other: she breathes, blinks and talks while the racket and her ponytail sway" width="774">
<p><sub>Three layered characters and one standing portrait, each from a single picture, driven by the same face parameters in Unity.</sub></p>
</div>

<div align="center">
<img src=".github/media/face2d.jpg" alt="Top: five close-ups of one face as the eyes close; in the first four the same open eye is covered further by its upper lid and lashes, the fifth is a drawn closed eye. Bottom: the portrait's racket as a layer of its own with its strings see-through, the body with the racket removed and the shoulder painted in under it, and the two put back together" width="800">
<p><sub>Top: `eyeOpen` from 1 to 0, the lid mesh coming down over one open eye before the drawn closed eye takes over. Bottom: the racket cut out, what it covered painted in, and the two together.</sub></p>
</div>

[`codex-visual`](plugins/game-assets/skills/codex-visual/SKILL.md) →
[`comfyui-asset-generation`](plugins/game-assets/skills/comfyui-asset-generation/SKILL.md) →
[`unity-2d-animation`](plugins/unity-dev/skills/unity-2d-animation/SKILL.md)

`FaceDriver2D` takes head angle, eye open, gaze and mouth open in Cubism's ranges, with blink, look-at, idle motion and lip sync on top. The upper lid is a layer of its own, a strip of skin and lashes that a bone pulls down over the open eye, so a blink closes smoothly and only its last step is a swapped drawing; a character whose lashes cannot be cut keeps the three-state swap. Eye and mouth layers hold only what they draw, with no ring of skin round them. A picture kept in its own pose becomes a standing portrait: one mesh that breathes and sways, eye and mouth patches, and named parts on top. A held prop is cut out on its own bone with the picture painted in under it, an arm or a ponytail leans on a bone of its own, and a part that cannot be cut cleanly sways inside the picture instead. Every cut is gated: the layers put back must match the picture, and a part turned to the end of its swing must not uncover itself.

### Props and a skateboard on the 2D rig

<div align="center">
<img src=".github/media/guard.gif" alt="A 2D street guard seen from the side in Unity, a long pole in his front hand and a round shield on his back arm: he breathes, swings the pole in an attack, then runs with the pole upright, the shield whole behind his arm" width="339"> <img src=".github/media/skate.gif" alt="A 2D courier in a cap and hoodie riding a skateboard, seen from the side in Unity: he pushes off the ground with his back foot and sets it back on the board, then crouches and pops an ollie, the board rising with both feet on it" width="281">
<p><sub>Left: a guard whose pole and shield are layers of their own, riding his hands. Right: a courier whose board has a bone of its own, with leg IK keeping both feet on it through a push and an ollie.</sub></p>
</div>

[`codex-visual`](plugins/game-assets/skills/codex-visual/SKILL.md) →
[`comfyui-asset-generation`](plugins/game-assets/skills/comfyui-asset-generation/SKILL.md) →
[`unity-2d-animation`](plugins/unity-dev/skills/unity-2d-animation/SKILL.md)

Props are named when the drawing is cut. A prop in a hand becomes its own layer on that hand, with
what the arm hides completed from its own shape (a round shield from its fitted ellipse); a board
under both feet gets a bone of its own, and two-bone leg IK keeps the feet on it. The cut is gated
(no prop left with a gap, a board under both soles), and so are the poses in Unity: no foot misses
the board or sinks into the ground.

## How it works

```mermaid
flowchart LR
    A["Your request"] --> B["SKILL.md<br/>symptom table"]
    B --> C["reference/<br/>only the part needed"]
    C --> D["scripts/ · resources/ · templates/"]
    D --> E{"Gate<br/>exit code + evidence"}
    E -->|fails| C
    E -->|passes| F["Done, with proof"]
```

- **Lands on the right method from your words.** Each skill opens with a table of symptoms in
  plain language, and six start-here skills route any gameplay request (in Unity or Godot), any Unreal request and any
  UI, character or backend request.
- **Runs code, not advice.** 200+ Python scripts, 200+ C# files, 40+ GDScript files, 40+ C++ files and 130+ templates you copy into
  your project instead of retyping notes.
- **Proves it.** Methods end in a check you can read: a probe snapshot, a journey test, a re-imported FBX,
  a device log, a headless Godot run judged by its error lines.
- **Light on context, and each plugin stands alone.** A `SKILL.md` only routes; depth loads when the
  situation needs it. Skills hand off to each other through their Scope sections, and each `game-assets`
  skill hands its engine-neutral files to an engine plugin through its `reference/engine-handoff.md`,
  one table of what goes where. No
  plugin needs another, and no code crosses from one to another: the gates forbid it. A few
  rigging and motion scripts call scripts in a sibling skill of the same plugin;
  [`tools/cross-skill-deps.txt`](tools/cross-skill-deps.txt) lists them, so install that plugin whole.

## Skills

> [!TIP]
> Not sure where to start? Use `unity-gameplay` for any gameplay request in Unity and
> `godot-gameplay` for any in Godot, `unreal-project` for any Unreal request, `unity-game-ui` for any Unity UI request,
> `game-character-pipeline` for a rigged character made from an image, and `unity-live-services`
> for any backend, online or monetisation request.

### game-assets

Engine-neutral: the files these skills write (FBX, `frames.json`, rig and motion data) go to an engine plugin.

<details>
<summary><b>Production — AI asset generation</b> — the character stage order, 2D art, audio, video and 3D, rigging and motion, the asset ledger</summary>

| Skill | Use it when |
|---|---|
| [`game-character-pipeline`](plugins/game-assets/skills/game-character-pipeline/SKILL.md) | **Start here** for a rigged character from an image: stages S0–S13, each gated |
| [`codex-visual`](plugins/game-assets/skills/codex-visual/SKILL.md) | 2D art through the `codex` image model, kept on-style by one art bible; a frame set's identity and motion numbers and a pre-review of each review sheet |
| [`comfyui-asset-generation`](plugins/game-assets/skills/comfyui-asset-generation/SKILL.md) | Music, SFX, video, 3D models and layered 2D art from your own ComfyUI, one job each |
| [`mesh-texture-paint`](plugins/game-assets/skills/mesh-texture-paint/SKILL.md) | A generated 3D model's dull texture repainted from the concept art, view by view, mesh and UVs kept; how close a mesh is to its concept views |
| [`sprite-from-video`](plugins/game-assets/skills/sprite-from-video/SKILL.md) | One character still turned into transparent sprite loops through a generated video |
| [`blender-character-rig`](plugins/game-assets/skills/blender-character-rig/SKILL.md) | A rig built by hand in Blender when `character-autorig` does not fit, its FBX proven by re-import; a generated mesh's hidden inner shell cut off, and a gated low-poly game mesh rebaked from the showcase |
| [`blender-retarget`](plugins/game-assets/skills/blender-retarget/SKILL.md) | Stock clips onto your Blender rig, gated on slide, jitter and pops |
| [`character-autorig`](plugins/game-assets/skills/character-autorig/SKILL.md) | A humanoid, long coat or chibi included, rigged locally with your own Auto-Rig Pro in one command, repeatable to show how steady the rig is; its optional AI step opens a Blender window |
| [`humanoid-motion`](plugins/game-assets/skills/humanoid-motion/SKILL.md) | A move as a clip, solved from a two-camera video straight onto the skeleton |
| [`art-asset-registry`](plugins/game-assets/skills/art-asset-registry/SKILL.md) | Which generated asset came from where, and what went stale: one append-only ledger |

</details>

### unity-dev

Unity 6 development, from the first brief to a build on a phone.

<details>
<summary><b>Every stage — terminal & search</b> — the Unity CLI, and finding anything in a project</summary>

| Skill | Use it when |
|---|---|
| [`unity-cli`](plugins/unity-dev/skills/unity-cli/SKILL.md) | Unity from a terminal, with exit codes that say whether a retry is honest |
| [`unity-search`](plugins/unity-dev/skills/unity-search/SKILL.md) | "Where is it, what references it?" answered as one Unity Search query |

</details>

<details>
<summary><b>Concept</b> — the brief, day-one project setup, gameplay routing</summary>

| Skill | Use it when |
|---|---|
| [`unity-game-brief`](plugins/unity-dev/skills/unity-game-brief/SKILL.md) | An idea becomes a brief, a locked look, a gameplay preview, one playable interaction |
| [`unity-new-project`](plugins/unity-dev/skills/unity-new-project/SKILL.md) | Day-one decisions that are costly to retrofit, plus tests that run without the Editor |
| [`unity-gameplay`](plugins/unity-dev/skills/unity-gameplay/SKILL.md) | **Start here** for any gameplay request: it fingerprints the project and routes the work |

</details>

<details>
<summary><b>3C prototype</b> — input, camera, 2D and 3D controllers, animation, physics, play harness</summary>

| Skill | Use it when |
|---|---|
| [`unity-input`](plugins/unity-dev/skills/unity-input/SKILL.md) | A jump that goes missing or fires twice; gameplay reads one input struct |
| [`unity-camera`](plugins/unity-dev/skills/unity-camera/SKILL.md) | A camera that jitters, shows outside the level or clips through walls |
| [`unity-2d-controller`](plugins/unity-dev/skills/unity-2d-controller/SKILL.md) | A 2D character that slides down slopes or sticks to walls: one kinematic motor |
| [`unity-3d-controller`](plugins/unity-dev/skills/unity-3d-controller/SKILL.md) | `isGrounded` flickers or jump height changes with frame rate: one 3D motor |
| [`unity-animation`](plugins/unity-dev/skills/unity-animation/SKILL.md) | An Animator stuck in a state or an attack that plays by itself |
| [`unity-physics-2d`](plugins/unity-dev/skills/unity-physics-2d/SKILL.md) | A 2D collision or trigger that never fires, triaged in Box2D's own vocabulary |
| [`unity-physics-3d`](plugins/unity-dev/skills/unity-physics-3d/SKILL.md) | A collision or trigger that never fires, or a ball your game integrates itself |
| [`unity-play-harness`](plugins/unity-dev/skills/unity-play-harness/SKILL.md) | Make the game drivable: a one-line probe snapshot and journey tests that assert invariants |

</details>

<details>
<summary><b>Vertical slice — 2D world</b> — levels as data, grid boards, tile palettes, draw order and 2D lights</summary>

| Skill | Use it when |
|---|---|
| [`unity-2d-level`](plugins/unity-dev/skills/unity-2d-level/SKILL.md) | A 2D level as data, with seeded generation that checks every pickup is reachable |
| [`unity-2d-grid`](plugins/unity-dev/skills/unity-2d-grid/SKILL.md) | Board logic for tactics and tile puzzles on square, isometric or hex grids |
| [`unity-tilemap`](plugins/unity-dev/skills/unity-tilemap/SKILL.md) | Tiles that won't connect as you paint: RuleTiles from your sheet, palettes per grid |
| [`unity-2d-rendering`](plugins/unity-dev/skills/unity-2d-rendering/SKILL.md) | A sprite drawn behind the wrong one, a `Light2D` that turns everything black, or a parallax background |

</details>

<details>
<summary><b>Vertical slice — 3D world</b> — greybox to metrics, URP lighting, NavMesh agents</summary>

| Skill | Use it when |
|---|---|
| [`unity-3d-level`](plugins/unity-dev/skills/unity-3d-level/SKILL.md) | A 3D greybox built from a metrics sheet and proven by a walk journey |
| [`unity-lighting`](plugins/unity-dev/skills/unity-lighting/SKILL.md) | A bake that did nothing, or a character black beside baked walls, on URP |
| [`unity-navigation`](plugins/unity-dev/skills/unity-navigation/SKILL.md) | An agent that won't move or walks through walls: NavMesh, links, transform ownership |

</details>

<details>
<summary><b>Vertical slice — systems</b> — doors and pickups, damage, enemy AI, scenes and saves</summary>

| Skill | Use it when |
|---|---|
| [`unity-interaction`](plugins/unity-dev/skills/unity-interaction/SKILL.md) | "Press E to open" that flickers or opens twice: one target, one prompt |
| [`unity-combat`](plugins/unity-dev/skills/unity-combat/SKILL.md) | A swing that hits twice or a shot through the sentry: one hit each |
| [`unity-game-ai`](plugins/unity-dev/skills/unity-game-ai/SKILL.md) | An enemy that sees through walls or never gives up: perception on a budget |
| [`unity-scene-flow`](plugins/unity-dev/skills/unity-scene-flow/SKILL.md) | Duplicated managers or a corrupted save: a Boot scene and versioned atomic saves |

</details>

<details>
<summary><b>Vertical slice — UI</b> — UI routing and HUDs, uGUI, UI Toolkit</summary>

| Skill | Use it when |
|---|---|
| [`unity-game-ui`](plugins/unity-dev/skills/unity-game-ui/SKILL.md) | **Start here** for any UI request: it detects the UI system and routes |
| [`unity-ui-ugui`](plugins/unity-dev/skills/unity-ui-ugui/SKILL.md) | A Canvas UI that renders nothing: six checks, then anchors and Layout Groups |
| [`unity-ui-toolkit`](plugins/unity-dev/skills/unity-ui-toolkit/SKILL.md) | A USS property that silently does nothing, plus UXML, flex layout and binding |

</details>

<details>
<summary><b>Production — assets</b> — 3D models, rigged characters, sprites, audio, languages</summary>

| Skill | Use it when |
|---|---|
| [`unity-3d-models`](plugins/unity-dev/skills/unity-3d-models/SKILL.md) | A 3D model into the game, at a budget picked under the game camera |
| [`unity-rigged-character`](plugins/unity-dev/skills/unity-rigged-character/SKILL.md) | A rigged FBX that T-poses in Unity: import, Avatar, Animator and gameplay rig |
| [`unity-2d-sprites`](plugins/unity-dev/skills/unity-2d-sprites/SKILL.md) | Sprite sheets sliced from script, and frames turned into a playable clip |
| [`unity-2d-animation`](plugins/unity-dev/skills/unity-2d-animation/SKILL.md) | Skeletal 2D characters from a PSB, rigged by script with props and leg IK; skins and equipment swapped at runtime |
| [`unity-2d-pixel-perfect`](plugins/unity-dev/skills/unity-2d-pixel-perfect/SKILL.md) | Pixel art that renders soft, shimmers as the camera moves or shows seams |
| [`unity-sprite-atlas`](plugins/unity-dev/skills/unity-sprite-atlas/SKILL.md) | Sprites that should share a draw call, packed into V2 atlases from script |
| [`unity-audio`](plugins/unity-dev/skills/unity-audio/SKILL.md) | Audio memory and CPU cut without the game sounding worse; it reports before reimporting |
| [`unity-localization`](plugins/unity-dev/skills/unity-localization/SKILL.md) | Shipping in more than one language, including the CJK font pipeline where it breaks |

</details>

<details>
<summary><b>Polish & optimisation</b> — game feel, URP, migration, profiling, scene cost, verification</summary>

| Skill | Use it when |
|---|---|
| [`unity-game-feel`](plugins/unity-dev/skills/unity-game-feel/SKILL.md) | A hit with no impact: one feedback row per gameplay event, with a budget |
| [`unity-render-urp`](plugins/unity-dev/skills/unity-render-urp/SKILL.md) | Post-processing that will not appear, and Render Graph features reviewed before shipping |
| [`unity-urp-migration`](plugins/unity-dev/skills/unity-urp-migration/SKILL.md) | Built-in to URP in five gated phases, or a half-moved project diagnosed |
| [`unity-profiling`](plugins/unity-dev/skills/unity-profiling/SKILL.md) | What a slow or uneven frame is doing, as 90-frame windows you compare |
| [`unity-scene-optimisation`](plugins/unity-dev/skills/unity-scene-optimisation/SKILL.md) | The fix once a counter names the cost, read back on the same counter |
| [`unity-debug`](plugins/unity-dev/skills/unity-debug/SKILL.md) | Verifying a change you cannot see — after proving the harness tells the truth |

</details>

<details>
<summary><b>Shipping</b> — real-phone tests, Android, iOS, web</summary>

| Skill | Use it when |
|---|---|
| [`unity-device-testing`](plugins/unity-dev/skills/unity-device-testing/SKILL.md) | Acceptance on a real phone: an agent drives, a person does the physical step |
| [`unity-android-release`](plugins/unity-dev/skills/unity-android-release/SKILL.md) | A signed APK or AAB, proven by reading the artifact back |
| [`unity-ios-build`](plugins/unity-dev/skills/unity-ios-build/SKILL.md) | A Unity project to a running iPhone app, without opening Xcode |
| [`unity-web-release`](plugins/unity-dev/skills/unity-web-release/SKILL.md) | A WebGL or WebGPU build small and fast enough that people wait for it |

</details>

<details>
<summary><b>Backend & commerce</b> — backend discipline, Gaming Services, purchases, ads, multiplayer, voice</summary>

| Skill | Use it when |
|---|---|
| [`unity-live-services`](plugins/unity-dev/skills/unity-live-services/SKILL.md) | Start here for backend, online and monetisation: the offline path, multiplayer topology, the SDK-to-store seam |
| [`unity-ugs`](plugins/unity-dev/skills/unity-ugs/SKILL.md) | A service that throws because nothing initialised: Gaming Services in the right order |
| [`unity-iap`](plugins/unity-dev/skills/unity-iap/SKILL.md) | Content granted twice or not at all: In-App Purchasing v5, call by call |
| [`unity-ads-levelplay`](plugins/unity-dev/skills/unity-ads-levelplay/SKILL.md) | No ads, or a build broken by ad dependencies: LevelPlay, consent before init |
| [`unity-multiplayer-services`](plugins/unity-dev/skills/unity-multiplayer-services/SKILL.md) | How players get into a game together, from join codes to host migration |
| [`unity-vivox`](plugins/unity-dev/skills/unity-vivox/SKILL.md) | A voice join that succeeds while nobody hears: Vivox chat, sign-in to push-to-talk |

</details>

### godot-dev

Godot 4 development, from an empty project to an exported build, each step checked headless where Godot allows it.

<details>
<summary><b>Every stage — terminal, verification & versions</b> — Godot from a terminal, the headless gate, old code in a new engine</summary>

| Skill | Use it when |
|---|---|
| [`godot-cli`](plugins/godot-dev/skills/godot-cli/SKILL.md) | Godot from a terminal: headless runs, `-s` scripts and a verdict that never trusts the exit code |
| [`godot-verify`](plugins/godot-dev/skills/godot-verify/SKILL.md) | Proving a change works headless: every script, scene and shader loaded, scenes run for N frames, PASS or FAIL read from the output |
| [`godot-version-guard`](plugins/godot-dev/skills/godot-version-guard/SKILL.md) | Godot 3 code in a Godot 4 project: `yield`, `onready` and `KinematicBody2D` found, converted and checked against the API |

</details>

<details>
<summary><b>Concept</b> — day-one project setup, the language, scene files, gameplay routing</summary>

| Skill | Use it when |
|---|---|
| [`godot-new-project`](plugins/godot-dev/skills/godot-new-project/SKILL.md) | Day-one settings, the input map, and which `.uid` and `.import` files to commit, checked by a headless import |
| [`godot-gdscript`](plugins/godot-dev/skills/godot-gdscript/SKILL.md) | GDScript that fails loudly: static types, warnings as errors, signals and `await` that do not hang |
| [`godot-csharp`](plugins/godot-dev/skills/godot-csharp/SKILL.md) | C# with Godot's .NET build: solution layout, signals, exported properties, calls to and from GDScript, written as guidance (the checks run the standard build) |
| [`godot-scene-files`](plugins/godot-dev/skills/godot-scene-files/SKILL.md) | `.tscn` and `.tres` edited as text without breaking ids, uids or instanced scenes; scenes built from a script |
| [`godot-gameplay`](plugins/godot-dev/skills/godot-gameplay/SKILL.md) | **Start here** for any Godot gameplay request: it fingerprints the project and routes the work |

</details>

<details>
<summary><b>3C prototype</b> — input, camera, 2D and 3D controllers, animation, physics, play harness</summary>

| Skill | Use it when |
|---|---|
| [`godot-input`](plugins/godot-dev/skills/godot-input/SKILL.md) | A jump that is missed or fires twice: actions read once per physics tick, rebinding saved |
| [`godot-camera`](plugins/godot-dev/skills/godot-camera/SKILL.md) | A Camera2D or Camera3D that jitters, shows outside the level or clips through walls |
| [`godot-2d-controller`](plugins/godot-dev/skills/godot-2d-controller/SKILL.md) | A CharacterBody2D platformer or top-down motor: coyote time, jump buffer, slopes, one-way platforms |
| [`godot-3d-controller`](plugins/godot-dev/skills/godot-3d-controller/SKILL.md) | A CharacterBody3D on slopes and steps: third person, first person, a lane runner, click-to-move |
| [`godot-animation`](plugins/godot-dev/skills/godot-animation/SKILL.md) | An AnimationTree stuck in a state, or feet that slide: state machines, blend spaces, root motion |
| [`godot-physics`](plugins/godot-dev/skills/godot-physics/SKILL.md) | `body_entered` never fires, a fast body tunnels or a raycast misses, in 2D or 3D |
| [`godot-play-harness`](plugins/godot-dev/skills/godot-play-harness/SKILL.md) | Make the game drivable: boot into a situation, drive input from a script, one timeline per run |

</details>

<details>
<summary><b>Vertical slice — worlds and flow</b> — tile levels, the 2D and 3D look, scenes and saves</summary>

| Skill | Use it when |
|---|---|
| [`godot-tilemap`](plugins/godot-dev/skills/godot-tilemap/SKILL.md) | A TileMapLayer level from a sheet or from data: atlases, terrains, physics and navigation layers |
| [`godot-2d-rendering`](plugins/godot-dev/skills/godot-2d-rendering/SKILL.md) | A sprite drawn behind the wrong one, a 2D light or a canvas shader, pixel art that must stay crisp |
| [`godot-rendering-3d`](plugins/godot-dev/skills/godot-rendering-3d/SKILL.md) | A dark or flat 3D scene: renderer, Environment, lights, shadows, GI and materials |
| [`godot-scene-flow`](plugins/godot-dev/skills/godot-scene-flow/SKILL.md) | Scene changes, loading screens, pause and versioned saves to `user://` behind one autoload |

</details>

<details>
<summary><b>Vertical slice — UI</b> — layout, themes, focus and languages</summary>

| Skill | Use it when |
|---|---|
| [`godot-ui`](plugins/godot-dev/skills/godot-ui/SKILL.md) | A HUD or menu that breaks at another window size, in another language or on a gamepad |

</details>

<details>
<summary><b>Production — assets</b> — 3D models, rigged characters, sprites, 2D rigs, audio</summary>

| Skill | Use it when |
|---|---|
| [`godot-3d-models`](plugins/godot-dev/skills/godot-3d-models/SKILL.md) | A glTF into the game: import settings, collision and LODs, audited against a budget row |
| [`godot-rigged-character`](plugins/godot-dev/skills/godot-rigged-character/SKILL.md) | A rigged GLB from `game-assets` retargeted on import to Godot's humanoid profile, with clips, props and spring bones |
| [`godot-2d-sprites`](plugins/godot-dev/skills/godot-2d-sprites/SKILL.md) | `frames.json` or a sheet turned into SpriteFrames and an AnimatedSprite2D, crisp for pixel art |
| [`godot-2d-rig`](plugins/godot-dev/skills/godot-2d-rig/SKILL.md) | A layered `rig2d.json` character as a Skeleton2D scene with weighted parts and 2D IK |
| [`godot-audio`](plugins/godot-dev/skills/godot-audio/SKILL.md) | Sound that is silent, late or clipping: buses, 2D and 3D players, music loops, import settings |

</details>

<details>
<summary><b>Polish & shipping</b> — tests, profiling, export</summary>

| Skill | Use it when |
|---|---|
| [`godot-testing`](plugins/godot-dev/skills/godot-testing/SKILL.md) | GDScript unit tests headless with no add-on, each error pinned to its test, exit codes for CI |
| [`godot-profiling`](plugins/godot-dev/skills/godot-profiling/SKILL.md) | What a slow frame is doing, as monitor windows compared before and after a change |
| [`godot-export`](plugins/godot-dev/skills/godot-export/SKILL.md) | Export presets checked and a `.pck` packed and run headless; desktop, web and mobile builds with templates |

</details>

### unreal-dev

Unreal Engine 5 development from the command line: C++, modules and builds, headless editor runs, tests, packaging, asset import and the gameplay systems.

<details>
<summary><b>Every change — project, build & logs</b> — read the project first, compile from a terminal, run the editor headless, read what it wrote</summary>

| Skill | Use it when |
|---|---|
| [`unreal-project`](plugins/unreal-dev/skills/unreal-project/SKILL.md) | **Start here** for any Unreal request: it reads the `.uproject`, engine, modules, plugins and targets, detects an editor MCP from files and routes the work |
| [`unreal-mcp`](plugins/unreal-dev/skills/unreal-mcp/SKILL.md) | An editor MCP set up beside the project: MCP or command line, a read-only first call, every MCP edit checked with a build, tests and the log |
| [`unreal-compile-loop`](plugins/unreal-dev/skills/unreal-compile-loop/SKILL.md) | C++ built from a terminal under a timeout, the first real error read from the build tool's output; Live Coding or a closed-editor rebuild |
| [`unreal-editor-python`](plugins/unreal-dev/skills/unreal-editor-python/SKILL.md) | The editor as a command-line tool: Python scripts and commandlets run headless under a timeout, judged by a sentinel line and the log |
| [`unreal-config-logs`](plugins/unreal-dev/skills/unreal-config-logs/SKILL.md) | The ini stack and console variables linted and traced before a run; the log and the crash folders scanned after it |

</details>

<details>
<summary><b>Concept — C++ and the code model</b> — reflection, modules and targets, the line between C++ and Blueprint</summary>

| Skill | Use it when |
|---|---|
| [`unreal-cpp-reflection`](plugins/unreal-dev/skills/unreal-cpp-reflection/SKILL.md) | `UCLASS`, `UPROPERTY`, `UFUNCTION` and their specifiers, object creation and garbage collection, with a header lint |
| [`unreal-modules-build`](plugins/unreal-dev/skills/unreal-modules-build/SKILL.md) | Build.cs, Target.cs and `.uplugin` files checked as text before a build; an unresolved external traced to its missing module |
| [`unreal-blueprint-boundary`](plugins/unreal-dev/skills/unreal-blueprint-boundary/SKILL.md) | What C++ owns and what a Blueprint child tunes: native and implementable events, data assets, soft references |

</details>

<details>
<summary><b>Gameplay</b> — the framework classes, input, abilities, replication</summary>

| Skill | Use it when |
|---|---|
| [`unreal-gameplay-framework`](plugins/unreal-dev/skills/unreal-gameplay-framework/SKILL.md) | GameMode, GameState, PlayerController, PlayerState, Character and subsystems: where each piece of state lives, the spawn flow |
| [`unreal-enhanced-input`](plugins/unreal-dev/skills/unreal-enhanced-input/SKILL.md) | Input actions, mapping contexts and C++ bindings, and a key that does nothing |
| [`unreal-gas`](plugins/unreal-dev/skills/unreal-gas/SKILL.md) | The Gameplay Ability System: the component's owner and avatar, attribute sets, abilities, effects and tags |
| [`unreal-replication`](plugins/unreal-dev/skills/unreal-replication/SKILL.md) | Replicated properties, RPCs and ownership, relevancy and Iris, with a lint for what fails silently |

</details>

<details>
<summary><b>Production — assets & animation</b> — scripted import, the rigged character, anim instances</summary>

| Skill | Use it when |
|---|---|
| [`unreal-asset-import`](plugins/unreal-dev/skills/unreal-asset-import/SKILL.md) | Meshes, textures and animation imported by an editor script, from a plan checked against a budget row first |
| [`unreal-rigged-character`](plugins/unreal-dev/skills/unreal-rigged-character/SKILL.md) | A rigged humanoid from `game-assets` on one skeleton: IK Rig chains from the role map, an IK Retargeter, batch retargets, sockets for props |
| [`unreal-animation`](plugins/unreal-dev/skills/unreal-animation/SKILL.md) | An anim instance in C++ under the Animation Blueprint: montages, notifies and notify states, root motion |

</details>

<details>
<summary><b>Polish & shipping</b> — automation tests, packaging</summary>

| Skill | Use it when |
|---|---|
| [`unreal-automation-tests`](plugins/unreal-dev/skills/unreal-automation-tests/SKILL.md) | Automation tests and specs run from the command line, the JSON report read as the verdict |
| [`unreal-packaging`](plugins/unreal-dev/skills/unreal-packaging/SKILL.md) | `RunUAT BuildCookRun` under a timeout: build, cook, stage and package, judged by its log and the output it wrote |

</details>

## Contributing

Tooling, checks and repo rules: [.github/CONTRIBUTING.md](.github/CONTRIBUTING.md). What each release contains: [CHANGELOG.md](CHANGELOG.md).

## Licence

MIT — see [LICENSE](LICENSE). Code ported from other projects keeps its own licence: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

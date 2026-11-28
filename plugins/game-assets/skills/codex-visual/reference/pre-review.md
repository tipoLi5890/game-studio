# pre-review — the agent reads the sheet first, a person reads what it flagged

Several stages of a character end with a person looking at pictures: the views, the 8-view mesh
sheet, the painted turntable, the assembly compare, the game-mesh side-by-side, the markers and
pose renders, the retarget stills, the engine screenshot. Before the person looks, the agent
running these skills reads the same sheet and answers a fixed list of yes/no defect questions.
`scripts/prereview.py` composes the sheets, records the answers as `review/1`
(`schemas/review-1.json` in the plugin repo) and names the items a person must look at. The
agent reads the images in its own session: no API call, no model download.

A pre-review never approves anything. The person still approves with
`registry.py status ID approved` (`art-asset-registry`).

## 1. Why it is built this way

- **A fixed checklist of binary defect questions.** Each question asks whether something is
  wrong, so `defect` always means a fault and `clear` means it is not there. Open questions
  ("does it look good?") drift from one run to the next.
- **A few views are enough.** Six views of an object find most visible defects; the stage sheets
  already have that many.
- **A picture-reading model is a weaker judge than a trained person.** So the result is a
  pre-review that narrows what the person reads, never a gate.
- **Position bias is real.** A judge reads some cells of a grid more carefully than others. Each
  checklist is answered twice: on sheet a (the spec's cell order) and on sheet b (the same cells
  shuffled, labels moving with their images). Two passes that disagree are flagged. A sequence
  (S8's stills, A2's frames, A3's face motion) is reversed on sheet b instead, so each frame keeps its neighbours and
  a one-frame pop or a loop seam can still be read.

## 2. The flow

```bash
python3 <skill>/scripts/prereview.py list --stage S3              # the checklist, before looking
python3 <skill>/scripts/prereview.py list --json                  # every stage, as JSON
python3 <skill>/scripts/prereview.py new --stage S3 --spec ArtDirection/qa/runner_qa.json \
    --subject out/runner_r03/runner.glb --out ArtDirection/review/runner_r03_s3 \
    --require out/runner_r03/inspect.json \
    --reviewer claude --model NAME
python3 <skill>/scripts/prereview.py new --stage S3 --spec ArtDirection/qa/runner_qa.json \
    --subject out/runner_r03/runner.glb --out ArtDirection/review/runner_r03_s3 --force  # over an old draft
# look at ArtDirection/review/runner_r03_s3.a.png only; answer every item (pass a)
python3 <skill>/scripts/prereview.py answer ArtDirection/review/runner_r03_s3.review.json --pass a \
    --from pass_a.json                                            # {id: {answer, view, note}}
# then look at ArtDirection/review/runner_r03_s3.b.png only; answer every item again (pass b)
python3 <skill>/scripts/prereview.py answer ArtDirection/review/runner_r03_s3.review.json --pass b \
    --id s3.hole --answer defect --view left --note "a gap under the left arm"
python3 <skill>/scripts/prereview.py check ArtDirection/review/runner_r03_s3.review.json
python3 <skill>/scripts/prereview.py --selftest
```

**One command from a producer's folder.** `autorig.py` (S6, `OUT/`), `concept_match.py` (S3b,
`DIR/`) and `game_mesh.py` (S5, `DIR/`) write `prereview.spec.json` beside their pictures whenever
they rendered any: a `contact_sheet.py` spec (`items`, or `sheets` for several) plus `stage`,
`subject` and `require`, every path relative to the spec's folder. `new` reads those three keys when the flags are left out; a
flag given wins, and a given `--require` replaces the spec's list:

```bash
python3 <skill>/scripts/prereview.py new --spec out/runner/prereview.spec.json \
    --out ArtDirection/review/runner_s6
```

1. **`new`** reads a `contact_sheet.py` spec with `items` (one sheet) or `sheets` (several, below).
   It writes `NAME.a.png` in the spec's order, `NAME.b.png` with `contact_sheet.py --order` (the
   seed is taken from the subject's sha256, so the same subject always gives the same b; S8, A2 and
   A3 reverse the spec instead, `seed` null), and `NAME.review.json`, a draft: the stage's checklist
   copied in, no answers. `--subject` is the file the sheet shows (the GLB, the painted
   GLB, the rig's `.blend`); its sha256 pins the review to those bytes. `--require` refuses as on
   `contact_sheet.py`: nothing is written while a numeric check fails. An existing review is kept
   unless `--force` is given. `--reviewer` (default `claude`) and `--model` name who answered;
   `--model` defaults to `$UNITY_DEV_REVIEW_MODEL`, and `answer --model` sets it later. It prints
   `hints_missing` (information only): items none of whose suggested views is a cell label.
2. **`answer`**, pass a: look at the a sheets, and only those. Answer every item.
3. **`answer`**, pass b: a fresh look at the b sheets. Do not reread pass a's answers first.
4. **`check`** validates the review, needs every item answered in both passes, refuses a sheet or
   a subject whose bytes changed since the draft, writes `flagged` and `verdict` back and prints
   the flagged items with each pass's view and note. It warns when the review's model is null.
5. **The person** reads the flagged items on the sheets, decides, and approves or rejects in the
   registry. Record the review first, so the approval can name it:

```bash
python3 registry.py ingest --json ArtDirection/review/runner_r03_s3.review.json --write
python3 registry.py status artdirection/models/runner/runner approved --approver lead \
    --evidence artdirection/review/runner-r03-s3-review
```

**Several sheets, one review.** A stage with several kinds of picture (S5: views and detail; S6:
markers, poses and hands) is one spec with `sheets`:

```json
{"stage": "S6", "subject": "rig.blend", "require": ["autorig.gate.json"], "title": "runner S6",
 "sheets": [{"name": "markers", "cols": 2, "cell": [640, 768],
             "items": [{"image": "markers_front.png", "label": "markers_front"},
                       {"image": "markers_side.png", "label": "markers_side"}]},
            {"name": "poses", "cols": 4, "cell": [384, 448],
             "items": [{"image": "deform/deep_squat.png", "label": "deep_squat"},
                       {"image": "deform/deep_squat_side.png", "label": "deep_squat_side"}]},
            {"name": "hands", "cols": 1, "cell": [960, 512],
             "items": [{"image": "deform/fist_hand.png", "label": "fist_hand", "note": "right hand"}]}]}
```

Each sheet takes `cols`, `cell` and `bg` from the top level unless it sets its own, and gives
`NAME-SHEET.a.png` and `NAME-SHEET.b.png` (each b shuffled on its own, the same seed). Labels are
unique across all the sheets, so an answer's `view` names one cell. Pass a reads every `.a` sheet,
pass b every `.b`. An item's `note` prints as a grey second caption line (`showcase | game`). A
one-sheet `items` spec keeps `NAME.a.png` / `NAME.b.png`.

`ingest` refuses a draft and never changes a status. `registry.py check` warns `review-flagged`
when an asset is approved while its latest pre-review of the same bytes flagged items.

## 3. Answering

One answer per item and pass: `{"answer": "defect" | "clear" | "unsure", "view": label or null,
"note": "short text"}`.

- **`defect`**: the sheet shows the fault. `view` is the label of the cell it is in.
- **`clear`**: the sheet shows the place the question is about, and the fault is not there.
- **`unsure`**: the sheet cannot settle it (too small, hidden, cropped). Never guess `clear`.
- **`note`**: what and where, in a few words, for the person ("left elbow pinched"). Empty when
  clear.
- Judge from the pixels on that sheet alone: not from the gate numbers, not from an earlier
  review, not from what the stage is supposed to produce.

Two ways to record, both validated by `check`:

| Way | When |
|---|---|
| `answer --pass a --from FILE` (or `-` for stdin): `{id: {answer, view, note}}` | a whole pass at once: the least typing, every id and label checked on entry |
| `answer --pass b --id ID --answer A [--view L] [--note N]` | one item, or a correction |
| edit `answers.a` / `answers.b` in `NAME.review.json` by hand | accepted; `check` refuses anything malformed (exit 3) |

An id not on the checklist, an answer outside the three, or a view that is not a cell label exits
1. Any answer puts the review back to `draft` until `check` runs again.

## 4. What `check` decides

An item is flagged when either pass says `defect` or `unsure`, or the two passes disagree.

| Exit | Verdict | Means |
|---|---|---|
| 0 | `clear` | no item flagged; the person still approves |
| 2 | `flagged` | a person looks at the printed items first |
| 3 | — | malformed, an item unanswered, or a sheet or the subject changed since the draft (make a new draft) |
| 1 | — | usage |

## 5. The stages

`prereview.py list` prints every checklist; `--stage` picks one, `--json` prints JSON. The
checklists live only in the script.

| Stage | The sheet | Labels its questions name |
|---|---|---|
| S1 | the three-quarter image and FRONT, LEFT, BACK, RIGHT | `front`, `left`, `back`, `right` |
| S3 | the 8-view mesh QA sheet (`reference/review-sheets.md`) | `front`, `left`, `back`, `right`, `top`, `clay`, `occlusion`, `uv_atlas` |
| S3b | `turntable.png` from `mesh-texture-paint`, or `concept_match.py`'s concept\|render pairs; both unlit base colour, so any light or shade seen is painted in | the yaws; `front`, `left`, `back`, `right`, and `three_quarter` when given |
| S3c | `compare.png` from `blender-character-rig` part assembly | the four columns |
| S5 | `game_mesh.py`'s sheets: `views` (showcase\|game at azimuth 0, 45, 90, 180; textured, clay and wire rows) and `detail` | `front`, `three_quarter`, `side`, `back`; `head`, `hands`, `wire_joints`, `bake_miss` |
| S6 | `autorig.py`'s sheets: `markers`, `poses` (the `deform_gate.py --render` pictures) and `hands` (the close-up) | `markers_front`, `markers_side`; each pose's name (front) and `<pose>_side`, `fist_hand` or `mitten_hand` |
| S8 | one clip's rest and wrist stills, beside the source | `rest`, the frames |
| S12 | the engine screenshot under the game camera | — |
| A2 | a 2D clip's frames in order, after the approved still (`codex-visual` PHASE 3A; run `audit_identity.py` first) | `still`, `first`, `last`, the frame labels |
| A3 | a layered 2D character's face motion, one sheet a motion, each in time order (below) | `source`, `rest`; `blink_open`, `blink_half`, `blink_closed`; `gaze_left`, `gaze_right`, `gaze_up`, `gaze_down`; `turn_left`, `turn_right`, `turn_up`, `turn_down`; `talk_closed`, `talk_half`, `talk_open`; `hair_start`, `hair_lag`, `hair_over`, `hair_settle` |

Label the cells with those names where they apply: a `view` must be one of the sheets' labels.
A stage with two kinds of picture (S5, S6) is one review of several sheets.

**A3 face motion.** The subject is the character's layered PSB; the sheets are captures of the
rigged character with one parameter at a time driven to the end of its range:

| Sheet | Cells, in time order | Shows |
|---|---|---|
| `rest` | `source`, `rest` | the source picture's head beside the rig at rest |
| `blink` | `blink_open`, `blink_half`, `blink_closed` | the eye states; with lid layers `blink_half` is the lid part of the way down (capture it at `eyeOpen` 0.6); a two-state rig with no lids leaves it out |
| `gaze` | `gaze_left`, `gaze_right`, `gaze_up`, `gaze_down` | the eyes at the end of the iris travel |
| `turn` | `turn_left`, `turn_right`, `turn_up`, `turn_down` | the head at the end of each turn |
| `talk` | `talk_closed`, `talk_half`, `talk_open` | the mouth states |
| `hair` | `hair_start`, `hair_lag`, `hair_over`, `hair_settle` | a head turn that stops: the stop, the hair behind, the hair past, the hair at rest |

Crop every cell to the head, so an iris is more than a few pixels. `a3.source_eyes` and
`a3.source_face` read the source picture against the drawing rules for face motion
(`reference/layered-2d-source.md`); a defect there sends the picture back to be redrawn, since
no rig setting repairs it. The other items read the motion: no second eye or mouth under a
moved feature, the iris inside the eye opening, closed lids over the iris, features on the face
at the turn's end, one mouth across its states, hair that lags and settles. A cell the rig does
not have (no half state, no gaze) is left out, and its item is answered `unsure`, which `check` flags for the person (exit 2).

**S6 markers.** The chin marker sits on the face's surface by design: a dot in front of the face
at the chin is not a stray marker. `s6.spine_head` asks whether the head-top marker is on the top
of the skull, not up a hair spike or on a hat's crown; `s6.stray_marker` asks about any other
marker away from its part.

**Held props stop at S1 and S3.** `s1.hands`, `s1.prop_sheet` and `s3.held_prop` flag anything
held in a hand, worn on a forearm or touching a hand (a shield, a weapon, a board, a bag), and a
prop drawn on the character instead of on its own sheet. Such a source goes back to S1: the prop
is its own image, sheet and mesh, attached at S9 (`reference/image-to-3d-input.md` §9). These
items are the stop. `character-autorig`'s `arp_markers` refusal `held_prop` at S6 is a backstop
for one shape only, a prop standing beside an arm from above the armpit; nothing rescues a fused
prop.

## 6. What pre-review cannot do

- **Approve.** Only a person does, in the registry.
- **Measure.** A sheet shows; the numbers live in the gates, and `--require` keeps a failing gate
  from reaching a sheet at all.
- **See what the sheet does not show.** Motion, a pose that was not rendered, the far side of a
  view, a defect smaller than a cell's pixels: `unsure` at best, usually nothing.
- **Replace the stage's own reading.** The stage's reference file says what a person checks; the
  checklist is a short list of the common faults, not the whole of it.
- **Stay valid after a change.** A new render, a remeshed GLB or a repainted texture needs a new
  draft; `check` refuses the old one.

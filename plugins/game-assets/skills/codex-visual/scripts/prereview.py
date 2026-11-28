#!/usr/bin/env python3
"""prereview.py — a pre-review of one review sheet against a fixed defect checklist, recorded as review/1.

Before a person approves a sheet (the stages of game-character-pipeline whose
gate says **person**), the agent running these skills reads the sheet itself
and answers a fixed list of yes/no defect questions. Each question is answered
twice, on two cell orders of the same views (sheet a: the spec's order, sheet
b: shuffled), because a judge that looks at pictures favours some positions.
`check` then names the items a person must look at: a defect or an unsure
answer in either pass, or two passes that disagree. Nothing here approves
anything: a person still runs `registry.py status ID approved`.

usage:
    prereview.py list [--stage S3] [--json]
    prereview.py new --stage S3 --spec sheet.json --subject FILE --out review/NAME
                     [--require FILE ...] [--reviewer claude] [--model NAME] [--force]
    prereview.py new --spec OUT/prereview.spec.json --out review/NAME   # stage, subject, require from the spec
    prereview.py answer review/NAME.review.json --pass a --id s3.hole --answer defect
                     --view left --note "a gap under the left arm"
    prereview.py answer review/NAME.review.json --pass b --from answers_b.json [--model NAME]
    prereview.py check review/NAME.review.json
    prereview.py --selftest

list    prints each stage's checklist: id, question, the views to look at first.
new     composes NAME.a.png (the spec's order) and NAME.b.png (contact_sheet.py
        --order with a seed taken from the subject's sha256) and writes
        NAME.review.json, a review/1 draft: the checklist copied in, no answers.
        The spec is contact_sheet.py's, with `items` (one sheet) or `sheets`
        (several, each {name, items, cols?, cell?, bg?, title?}): every sheet gives
        NAME-SHEET.a.png and NAME-SHEET.b.png (each shuffled on its own, same seed);
        pass a reads every .a sheet, pass b every .b. Across sheets every label is
        unique. An item's `note` is a grey second caption line. --require is
        contact_sheet's: every file must pass, or nothing is written. It prints
        hints_missing (info): items none of whose suggested views is a cell.
        --model defaults to $UNITY_DEV_REVIEW_MODEL.
        A spec may also carry `stage`, `subject` and `require` (paths relative to
        the spec's folder), as the sidecar prereview.spec.json the producers write
        (autorig.py S6, concept_match.py S3b, game_mesh.py S5): --stage, --subject
        and --require, when given, win (a given --require replaces the spec's list).
answer  records answers into the draft, one item (--id --answer [--view] [--note])
        or a whole pass (--from FILE, or - for stdin: {id: {answer, view, note}}).
        An answer is defect, clear or unsure; a view is a cell label or omitted.
        Editing NAME.review.json by hand is accepted too: check validates it.
        Any answer puts the review back to draft until check runs again. --model
        records the reviewer's model; without it $UNITY_DEV_REVIEW_MODEL fills a null one.
check   validates the review, needs every item answered in both passes, refuses a
        sheet or subject whose bytes changed since the draft, writes `flagged`
        and `verdict` (clear | flagged) back and prints the flagged items with
        their views and notes, for the person; it warns when the model is null.

Paths in the review (the sheets, the subject) are relative to its folder.

Exit codes: list 0. new 0 written; 2 refused by --require; 3 the spec, an image
or the subject cannot be read, or a review is already there (--force replaces it).
answer 0 recorded; 3 the review is malformed. check 0 clear; 2 flagged (a person
looks at those items); 3 malformed, incomplete, or a sheet or the subject changed.
1 usage (an unknown flag, an id not on the checklist, an answer not in the list, no stage or
subject in the flags or the spec, a stage not on the list).
--selftest 0 pass, 2 fail. Pillow only (through contact_sheet.py).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from contact_sheet import run as compose_sheet  # noqa: E402

SCHEMA = "review/1"
ANSWERS = ("defect", "clear", "unsure")
PASSES = ("a", "b")
SUFFIX = ".review.json"
MODEL_ENV = "UNITY_DEV_REVIEW_MODEL"       # the reviewer's model when --model is not given
SHEET_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")

# What each stage's sheet is, for `list`.
SHEETS = {
    "S1": "the approved three-quarter image and FRONT, LEFT, BACK, RIGHT from the turnaround sheet",
    "S3": "the 8-view mesh QA sheet: front, left, back, right, top, clay, occlusion, uv_atlas",
    "S3b": "paint_loop.py's turntable.png: eight yaws of the painted GLB (a before row with --compare); or "
           "concept_match.py's concept|render pairs: front, left, back, right, and three_quarter when given. "
           "Both render the texture unlit (base colour only), so any light or shade seen on the model is "
           "painted into the texture",
    "S3c": "assemble_parts.py's compare.png: anchor and assembly, clay and textured, four columns",
    "S5": "game_mesh.py's sheets: views (front, three_quarter, side, back; each cell textured, clay and "
          "wire rows, showcase | game) and detail (head, hands, wire_joints, and the bake_miss map in UV space: "
          "blue where only the second pass reached, red where neither did)",
    "S6": "autorig.py's sheets: markers (markers_front, markers_side), poses (deform_gate.py --render's "
          "pose pictures, each pose and its _side) and hands (the fist_hand or mitten_hand close-up)",
    "S8": "one clip's rest and wrist stills, beside the source",
    "S12": "the engine screenshot under the game camera",
    "A2": "a 2D clip's frames in order, one cell each, after the approved still (codex-visual PHASE 3A)",
    "A3": "a layered 2D character's face motion, one sheet a motion, each in time order: source and rest; "
          "blink (blink_open, blink_half, blink_closed); gaze and turn (left, right, up, down at the end of "
          "travel); talk (talk_closed, talk_half, talk_open); hair (hair_start, hair_lag, hair_over, "
          "hair_settle after a head turn stops)",
}

# The checklists: stage -> [{id, question, views?}]. Every question asks about a defect, so "defect"
# always means something is wrong and "clear" that it is not there.
CHECKLISTS: dict[str, list[dict[str, Any]]] = {
    "S1": [
        {"id": "s1.same_character", "question": "Does any view show a different character from the others "
         "(shape, colours, proportions or a detail added or lost)?"},
        {"id": "s1.sides_mirror", "question": "Do the LEFT and RIGHT views fail to mirror each other, or does "
         "the LEFT view face anywhere but the left edge?", "views": ["left", "right"]},
        {"id": "s1.ears_edge_on", "question": "Does an ear show its inner side to the viewer in one side view "
         "and not in the other?", "views": ["left", "right"]},
        {"id": "s1.thin_parts", "question": "Does a thin part (an ear, a tail, a strap) change length, "
         "thickness or angle between views, or cross the body or a limb?"},
        {"id": "s1.arm_gap", "question": "Is the open space under either arm missing in the FRONT or BACK "
         "view?", "views": ["front", "back"]},
        {"id": "s1.leg_gap", "question": "Do the legs touch, with no gap between them in the FRONT or BACK "
         "view?", "views": ["front", "back"]},
        {"id": "s1.pose", "question": "Is the pose anything but a symmetric A-pose (arms not about 45 degrees "
         "down, an elbow bent, one side different)?", "views": ["front", "back"]},
        {"id": "s1.hands", "question": "In any view, is anything held in a hand, worn on a forearm or touching "
         "a hand (a shield, a weapon, a board, a bag)?"},
        {"id": "s1.prop_sheet", "question": "Is a prop the design has (a shield, a weapon, a board) drawn in "
         "these views, on the character or beside it, instead of on a sheet of its own?"},
        {"id": "s1.shadow", "question": "Is there a cast or contact shadow, a ground, a glow or a rim light?"},
        {"id": "s1.scale", "question": "Do the views differ in scale or baseline (one taller, one standing "
         "higher)?"},
        {"id": "s1.cropped", "question": "Is any part of the character cut off by the frame or overlapping "
         "another view?"},
    ],
    "S3": [
        {"id": "s3.fused_limb", "question": "Is any limb fused to the body or to another limb?",
         "views": ["front", "back", "clay"]},
        {"id": "s3.held_prop", "question": "Does the mesh carry anything held in a hand, worn on a forearm or "
         "touching a hand (a shield, a weapon, a board, a bag)?", "views": ["front", "left", "right", "clay"]},
        {"id": "s3.hole", "question": "Is there a hole, a missing part or a torn edge in the silhouette?"},
        {"id": "s3.inner_shell", "question": "Does any view show a second inner shell, a sheet or slab standing "
         "off the surface, or z-fighting?", "views": ["clay", "occlusion"]},
        {"id": "s3.thin_parts", "question": "Is a thin part (an ear, a tail, a finger, a strap) missing, broken "
         "off or melted into a blob?"},
        {"id": "s3.texture_colours", "question": "Do the texture colours depart from the concept views (a wrong "
         "colour, a part painted in another part's colour)?", "views": ["front", "back"]},
        {"id": "s3.texture_blotch", "question": "Is the texture blotchy or smeared, or does it carry a seam, a "
         "baked shadow or a baked highlight?"},
        {"id": "s3.proportions", "question": "Do the proportions differ from the concept views (head size, "
         "limb length, a shape added or lost)?", "views": ["front", "left"]},
        {"id": "s3.symmetry", "question": "Is one side of a symmetric body visibly different from the other "
         "(an arm thicker, a leg shorter)?", "views": ["front", "back"]},
        {"id": "s3.face", "question": "Is the face smeared, doubled, or off the front of the head?",
         "views": ["front"]},
        {"id": "s3.clay_surface", "question": "Does the clay or occlusion render show lumps, spikes, ridges or "
         "stair-step noise that the textured views hide?", "views": ["clay", "occlusion"]},
        {"id": "s3.uv_atlas", "question": "Does the UV atlas show large empty areas, overlapping islands, or "
         "one part stretched over most of it?", "views": ["uv_atlas"]},
    ],
    "S3b": [
        {"id": "s3b.seam", "question": "Is there a visible seam or colour step where two painted views meet?"},
        {"id": "s3b.collage", "question": "Does any yaw show a collage: a second copy of the character, or a "
         "face or pattern painted where it does not belong?"},
        {"id": "s3b.colours", "question": "Do the painted colours depart from the concept views?"},
        {"id": "s3b.unpainted", "question": "Is a large patch the camera sees left unpainted (the old texture, "
         "a different shade)?"},
        {"id": "s3b.baked_light", "question": "The render is unlit base colour, so any light or shade on the "
         "model is painted in: is a shadow, a highlight, a rim light or a background colour painted into the "
         "texture?"},
        {"id": "s3b.outline", "question": "Is there a dark or light outline along the silhouette or a part's "
         "edge?"},
        {"id": "s3b.washed_out", "question": "Is any area washed out, ghostly or blurred next to the rest?"},
        {"id": "s3b.lost_detail", "question": "Has a detail the concept views show (eyes, a logo, a stripe, a "
         "buckle) gone missing or moved?"},
    ],
    "S3c": [
        {"id": "s3c.head_shape", "question": "Does the assembled head differ in size, position or shape from "
         "the anchor's in any column?"},
        {"id": "s3c.face", "question": "Does the assembly's textured face read as another character (other "
         "eyes, mouth or expression)?"},
        {"id": "s3c.neck_seam", "question": "Is there a visible seam, gap, step or colour band at the neck?"},
        {"id": "s3c.hair", "question": "Is hair missing, floating off the head, or cutting into the face?"},
        {"id": "s3c.collar", "question": "Is a hood, collar or ponytail cut away, or left floating?"},
        {"id": "s3c.hole", "question": "Does the assembly have a hole or a missing part the anchor does not?"},
        {"id": "s3c.colours", "question": "Do the assembly's textured colours differ from the anchor's on any "
         "part?"},
        {"id": "s3c.double", "question": "Do two surfaces show through each other (the old head under the new "
         "one, z-fighting)?"},
    ],
    "S5": [
        {"id": "s5.silhouette", "question": "Does the game mesh's silhouette differ from the showcase's (a part "
         "lost, a shape flattened)?"},
        {"id": "s5.texture_blur", "question": "Is the game mesh's texture blurred, smeared or shifted against "
         "the showcase's?"},
        {"id": "s5.bake_artefact", "question": "Does the rebake show black spots, streaks, projection errors, "
         "or a part painted in another part's colour?"},
        {"id": "s5.shading", "question": "Does the shading show inverted, faceted or seamed normals the "
         "showcase does not?"},
        {"id": "s5.uv_seam", "question": "Is there a visible UV seam or colour step on the game mesh?"},
        {"id": "s5.joints", "question": "Are the elbows, knees, shoulders or hips too coarse to bend (a few "
         "edges, a sharp corner)?", "views": ["wire_joints"]},
        {"id": "s5.face", "question": "Has the face lost its features, or does it read as another character "
         "in the head close-up or the front pair?", "views": ["head", "front"]},
        {"id": "s5.hole", "question": "Is there a hole, a gap or a missing part on the game mesh?"},
        {"id": "s5.bake_miss", "question": "Does the bake_miss map show a red patch (texels neither pass "
         "reached) on a part the camera sees, or a blue patch large enough to carry the wrong colour?",
         "views": ["bake_miss"]},
    ],
    "S6": [
        {"id": "s6.hips", "question": "In the front picture, is a hip marker outside the thigh or off the "
         "crotch line?", "views": ["markers_front"]},
        {"id": "s6.knees_ankles", "question": "Is a knee marker off the knee (on a hem, a boot top or a pad), or "
         "an ankle marker off the ankle?", "views": ["markers_front"]},
        {"id": "s6.arms", "question": "Is a shoulder marker on the torso's surface, or an elbow or wrist "
         "marker off the arm?", "views": ["markers_front"]},
        {"id": "s6.spine_head", "question": "The chin marker sits on the face's surface by design (a dot in "
         "front of the face at the chin is not a defect). In the side picture, is the spine outside the body "
         "or the neck outside the neck, or is the head-top marker away from the top of the skull (up a hair "
         "spike, on a hat's crown, or sunk below the skull)?", "views": ["markers_side"]},
        {"id": "s6.feet", "question": "Is a toe tip away from the front of the shoe, or a heel away from its "
         "back?", "views": ["markers_side"]},
        {"id": "s6.tear", "question": "In any pose picture or its side view, is the skin torn, pulled into "
         "strands, or parted between the legs (a coat, a skirt)?"},
        {"id": "s6.joint_collapse", "question": "Does an elbow or knee collapse, pinch or lose volume at the "
         "bend?", "views": ["elbow_120", "deep_squat"]},
        {"id": "s6.intersection", "question": "Does a part pass through another (an arm through the torso, a "
         "leg through a leg) in a pose picture?"},
        {"id": "s6.wrong_bone", "question": "Does skin follow the wrong bone (a sleeve with the torso, hair with "
         "a hand)?"},
        {"id": "s6.hand", "question": "Does a hand fold into itself, or do fingers cross or splay, in the fist "
         "or mitten close-up?", "views": ["fist_hand", "mitten_hand"]},
        {"id": "s6.spike", "question": "Does any vertex shoot out as a spike or a stretched sheet?"},
        {"id": "s6.stray_marker", "question": "Does a marker float away from the body part it names (in the "
         "air, outside the silhouette, or on another part), other than the chin marker on the face's "
         "surface?", "views": ["markers_front", "markers_side"]},
    ],
    "S8": [
        {"id": "s8.rest", "question": "In the rest still, does the target's pose differ from the source's (an "
         "arm angle, a bent spine, a turned foot)?", "views": ["rest"]},
        {"id": "s8.sides", "question": "Is left swapped with right (the target's left arm moving like the "
         "source's right)?"},
        {"id": "s8.limb_twist", "question": "Is a limb twisted, flipped, or bent the wrong way at a joint?"},
        {"id": "s8.wrist", "question": "Is a wrist bent at an angle the source's is not, or frozen while the "
         "forearm moves?"},
        {"id": "s8.hand_flip", "question": "Is a hand turned palm up, inside out, or flipped against the "
         "source's?"},
        {"id": "s8.feet", "question": "Does a foot sink into or float above the ground, or point another way "
         "than the source's?"},
        {"id": "s8.root", "question": "Is the whole character offset, leaning or turned against the source?"},
        {"id": "s8.mesh", "question": "Does the mesh tear, pinch, or pass through itself in any still?"},
    ],
    "S12": [
        {"id": "s12.texture_missing", "question": "Is the character pink, magenta, plain white or untextured "
         "anywhere?"},
        {"id": "s12.scale", "question": "Is the character the wrong size against the scene?"},
        {"id": "s12.placement", "question": "Is the character facing the wrong way, lying down, sunk into the "
         "ground or floating above it?"},
        {"id": "s12.inside_out", "question": "Do parts look inside out, see-through or black (flipped normals, "
         "wrong culling)?"},
        {"id": "s12.colours", "question": "Do the colours or brightness depart from the Blender renders (washed "
         "out, too dark, a wrong colour space)?"},
        {"id": "s12.pose", "question": "Is the pose broken: a limb at an impossible angle, a stretched bone, or "
         "the bind pose where a clip should play?"},
        {"id": "s12.chains", "question": "Does hair, a tail or a coat hang wrong, stick straight out, or pass "
         "through the body?"},
        {"id": "s12.prop", "question": "Is the prop missing, off the hand, or the wrong size?"},
        {"id": "s12.readability", "question": "Does the character read poorly at the game camera (features "
         "lost, the silhouette merging into the background)?"},
    ],
    "A2": [
        {"id": "a2.identity", "question": "Does any frame show a different character from the approved still "
         "(face, colours, proportions, a detail added or lost)?", "views": ["still"]},
        {"id": "a2.outfit", "question": "Does a colour, pattern or accessory change, appear or vanish between "
         "frames?"},
        {"id": "a2.pop", "question": "Does one frame jump out of the motion (a head, a limb or the whole body in "
         "a pose its neighbours do not lead into or out of)?"},
        {"id": "a2.size", "question": "Does the character grow, shrink or change its line weight from frame to "
         "frame?"},
        {"id": "a2.sides", "question": "Do the left and right arms or legs swap (the near limb drawn as the far "
         "one, a prop changing hands)?"},
        {"id": "a2.anatomy", "question": "Does any frame show an extra or missing limb, finger or ear, or a limb "
         "bent the wrong way?"},
        {"id": "a2.cut", "question": "Is any part cut off by its cell, or does a neighbouring cell's drawing show "
         "in it?"},
        {"id": "a2.edge", "question": "Is there a fringe, a halo, a key-coloured speck or a hole in a cut-out?"},
        {"id": "a2.loop", "question": "For a loop: does the last frame fail to lead back into the first?",
         "views": ["first", "last"]},
    ],
    "A3": [
        {"id": "a3.source_eyes", "question": "In the source picture, is an eye less than fully open, does the "
         "fringe cover part of an eye or a brow, or is the head so small that an iris is only a few pixels "
         "wide?", "views": ["source"]},
        {"id": "a3.source_face", "question": "In the source picture, is the mouth open, a front face tilted or "
         "lopsided, a cast shadow lying across the face, or the hair hanging below the shoulders?",
         "views": ["source"]},
        {"id": "a3.rest", "question": "Does the rest frame differ from the source picture on the head (a "
         "feature moved, a skin-coloured patch, a seam or a hole)?", "views": ["rest", "source"]},
        {"id": "a3.double_feature", "question": "Does a second eye, brow or mouth show under or beside a "
         "feature that has moved or changed state?"},
        {"id": "a3.iris_outside", "question": "Does an iris cross the lid line or lie on the skin outside the "
         "eye opening at any gaze?", "views": ["gaze_left", "gaze_right", "gaze_up", "gaze_down"]},
        {"id": "a3.closed_iris", "question": "Does any iris or eye white show through or beside the closed "
         "lids?", "views": ["blink_closed"]},
        {"id": "a3.blink_half", "question": "Does the half-closed eye read as fully open or fully closed, do "
         "the lids change place, size or colour between the three states, or does a lowered lid smear a brow, "
         "leave a gap over the iris or jump where the closed state takes over?",
         "views": ["blink_open", "blink_half", "blink_closed"]},
        {"id": "a3.feature_off_face", "question": "At the end of a head turn, does an eye, a brow or the mouth "
         "cross the face's outline or sit on the hair or the background?",
         "views": ["turn_left", "turn_right", "turn_up", "turn_down"]},
        {"id": "a3.turn_gap", "question": "At the end of a head turn, does a gap, a hole or a flat patch open "
         "between the hair and the head or between the head and the neck?",
         "views": ["turn_left", "turn_right", "turn_up", "turn_down"]},
        {"id": "a3.mouth_states", "question": "Do the mouth states read as different mouths (a jump in place, "
         "width or colour), or does the half-open mouth fail to sit between closed and open?",
         "views": ["talk_closed", "talk_half", "talk_open"]},
        {"id": "a3.hair", "question": "Does the hair move with the head as one rigid piece, snap from one "
         "frame to the next, stand off the head, or fail to settle back to rest?",
         "views": ["hair_start", "hair_lag", "hair_over", "hair_settle"]},
    ],
}
STAGES = tuple(CHECKLISTS)
# Stages whose cells are a sequence in time: sheet b reverses them instead of shuffling.
SEQUENCE_STAGES = ("S8", "A2", "A3")


class UsageParser(argparse.ArgumentParser):
    """Usage errors exit 1, never 2: here 2 means a refusal or a flagged review."""

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


class Malformed(Exception):
    """The review file is not a review/1 draft or review this script can read: exit 3."""


class Usage(Exception):
    """An argument names something the review does not hold: exit 1."""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def rel_to(path: Path, base: Path) -> str:
    """`path` relative to `base`, with forward slashes; absolute when there is no relative path."""
    try:
        return Path(os.path.relpath(path.resolve(), base.resolve())).as_posix()
    except ValueError:                     # another drive on Windows
        return path.resolve().as_posix()


def review_paths(out: Path, sheet: str | None = None) -> tuple[Path, Path, Path]:
    """NAME.a.png, NAME.b.png and NAME.review.json from --out NAME (a trailing .review.json is dropped);
    for one sheet of a `sheets` spec, NAME-SHEET.a.png and NAME-SHEET.b.png."""
    name = out.name[:-len(SUFFIX)] if out.name.endswith(SUFFIX) else out.name
    stem = name if sheet is None else f"{name}-{sheet}"
    return (out.with_name(stem + ".a.png"), out.with_name(stem + ".b.png"), out.with_name(name + SUFFIX))


def write_json(path: Path, doc: dict[str, Any]) -> None:
    """Write through a temporary name, so a crash never leaves half a review."""
    temp = path.with_name(f".{path.name}.part")
    temp.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(path)


# ------------------------------------------------------------------------------------- list


def cmd_list(stage: str | None, as_json: bool) -> int:
    stages = [stage] if stage else list(STAGES)
    if as_json:
        print(json.dumps({s: {"sheet": SHEETS[s], "checklist": CHECKLISTS[s]} for s in stages},
                         indent=2, ensure_ascii=False))
        return 0
    for s in stages:
        print(f"{s}  {SHEETS[s]}")
        for item in CHECKLISTS[s]:
            views = f"  [{', '.join(item['views'])}]" if item.get("views") else ""
            print(f"  {item['id']:<20} {item['question']}{views}")
        print()
    return 0


# -------------------------------------------------------------------------------------- new


def from_spec(doc: dict[str, Any], base: Path, stage: str | None, subject: Path | None,
              require: list[Path] | None) -> tuple[str, Path, list[Path]]:
    """stage, subject and require: each flag given wins, else the spec's key (paths relative to the spec's
    folder). Raises Usage when a stage or a subject is in neither, or the stage is not on the list; ValueError
    when the spec's key is not text (a list of text for require)."""
    if stage is None:
        stage = doc.get("stage")
        if stage is None:
            raise Usage("no stage: give --stage, or a spec with \"stage\"")
        if not isinstance(stage, str):
            raise ValueError("the spec's stage must be text")
    if stage not in STAGES:
        raise Usage(f"stage {stage!r} is not one of {', '.join(STAGES)}")
    if subject is None:
        given = doc.get("subject")
        if given is None:
            raise Usage("no subject: give --subject, or a spec with \"subject\"")
        if not isinstance(given, str) or not given:
            raise ValueError("the spec's subject must be a path")
        subject = base / given
    if require is None:
        given = doc.get("require", [])
        if not isinstance(given, list) or not all(isinstance(r, str) and r for r in given):
            raise ValueError("the spec's require must be a list of paths")
        require = [base / r for r in given]
    return stage, subject, require


def spec_sheets(doc: dict[str, Any]) -> list[dict[str, Any]] | None:
    """The spec's sheets as single-sheet specs ({name, spec}), or None for an `items` spec. Each sheet
    takes cols, cell and bg from the top level unless it sets its own; its title is its own, else the
    spec's title and its name. Raises ValueError on a malformed `sheets` list."""
    if "items" in doc:
        return None
    sheets = doc.get("sheets")
    if not isinstance(sheets, list) or not sheets:
        raise ValueError("`sheets` must be a non-empty list")
    out, names = [], set()
    for k, sub in enumerate(sheets):
        if not isinstance(sub, dict) or not isinstance(sub.get("name"), str) or not SHEET_NAME.match(sub["name"]):
            raise ValueError(f"sheet {k}: needs a name of letters, digits, '.', '_' or '-'")
        if sub["name"].casefold() in names:   # a case-blind file system writes Poses and poses to one file
            raise ValueError(f"sheet {k}: the name {sub['name']} is used twice (case ignored)")
        if not isinstance(sub.get("items"), list) or not sub["items"]:
            raise ValueError(f"sheet {sub['name']}: needs a non-empty `items` list")
        names.add(sub["name"].casefold())
        one = {key: doc[key] for key in ("cols", "cell", "bg") if key in doc}
        one.update({key: sub[key] for key in ("cols", "cell", "bg") if key in sub})
        title = sub.get("title") or (f"{doc['title']} · {sub['name']}" if isinstance(doc.get("title"), str)
                                     and doc["title"] else sub["name"])
        one.update(title=title, items=sub["items"])
        out.append({"name": sub["name"], "spec": one})
    return out


def hints_missing(stage: str, labels: list[str]) -> list[dict[str, Any]]:
    """Checklist items none of whose suggested views is a cell label (info for `new`). An item whose
    views are alternatives (fist_hand or mitten_hand) or a first look (head, then front) is fine with one."""
    have = set(labels)
    return [{"id": i["id"], "views": list(i["views"])}
            for i in CHECKLISTS[stage] if i.get("views") and not any(v in have for v in i["views"])]


def cmd_new(stage: str | None, spec: Path, subject: Path | None, out: Path, require: list[Path] | None,
            reviewer: str, model: str | None, force: bool) -> tuple[int, dict[str, Any]]:
    try:
        doc = json.loads(spec.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return 3, {"error": f"cannot read the spec {spec}: {exc}"}
    if not isinstance(doc, dict) or ("items" in doc) == ("sheets" in doc) or (
            "items" in doc and not isinstance(doc["items"], list)):
        return 3, {"error": "the spec needs `items` (one sheet) or `sheets` (several), one of the two"}
    base = spec.resolve().parent
    try:
        stage, subject, require = from_spec(doc, base, stage, subject, require)
        parts = spec_sheets(doc)
    except ValueError as exc:
        return 3, {"error": f"the spec {spec}: {exc}"}
    if parts is None:
        parts = [{"name": None, "spec": doc}]
    path_review = review_paths(out)[2]
    if path_review.exists() and not force:
        return 3, {"error": f"{path_review} is already there; --force replaces it and its answers"}
    labels = [item.get("label", "") if isinstance(item, dict) else "" for part in parts
              for item in part["spec"]["items"]]
    if len(parts) > 1 or parts[0]["name"] is not None:
        repeated = sorted({x for x in labels if labels.count(x) > 1})
        if repeated or "" in labels:
            return 3, {"error": f"the spec {spec}: across its sheets every item needs a label of its own"
                                + (f" (repeated: {', '.join(repeated)})" if repeated else " (one has none)")}
    if not subject.is_file():
        return 3, {"error": f"the subject {subject} is not a file"}
    digest = sha256_file(subject)
    seed = None if stage in SEQUENCE_STAGES else int(digest[:8], 16)
    entries_a, entries_b, written, required = [], [], [], []
    folder = path_review.parent
    for part in parts:
        path_a, path_b, _ = review_paths(out, part["name"])
        one = part["spec"]
        code, res_a = compose_sheet(one, path_a, require, base=base)
        if code == 0:
            written.append(path_a)
            required = res_a.get("required", [])
            if stage in SEQUENCE_STAGES:
                # a sequence keeps its neighbours: sheet b is the spec reversed, not shuffled, so a pop
                # or a loop seam can still be read on it
                code, res_b = compose_sheet(dict(one, items=list(reversed(one["items"]))), path_b, require, base=base)
                if code == 0:
                    res_b["order"] = [list(range(len(one["items"]) - 1, -1, -1))]
            else:
                code, res_b = compose_sheet(one, path_b, require, seed, base=base)
            if code == 0:
                written.append(path_b)
            else:
                res_a = res_b
        if code != 0:
            for path in written:
                path.unlink(missing_ok=True)
            return code, {"error": res_a.get("error"), "required": res_a.get("required", [])}
        tag = {} if part["name"] is None else {"sheet": part["name"]}
        entries_a.append({"name": "a", **tag, "path": rel_to(path_a, folder), "sha256": sha256_file(path_a),
                          "order": None})
        entries_b.append({"name": "b", **tag, "path": rel_to(path_b, folder), "sha256": sha256_file(path_b),
                          "order": res_b["order"][0], "seed": seed})
    review = {
        "schema": SCHEMA, "tool": "prereview.py", "stage": stage,
        "subject": {"path": rel_to(subject, folder), "sha256": digest},
        "sheets": entries_a + entries_b,
        "labels": labels,
        "checklist": [dict(item) for item in CHECKLISTS[stage]],
        "answers": {"a": {}, "b": {}},
        "flagged": [], "verdict": "draft", "reviewer": reviewer, "model": model, "ts": now(),
    }
    write_json(path_review, review)
    result = {"review": str(path_review), "sheets": [str(p) for p in written], "stage": stage,
              "items": len(review["checklist"]), "required": required,
              "next": "answer every item looking at the a sheets only, then again looking at the b sheets only; "
                      "then check"}
    missing = hints_missing(stage, labels)
    if missing:
        result["hints_missing"] = missing
        result["info"] = ("some items suggest views these sheets do not have (hints_missing): answer them "
                          "from the cells there are")
    if model is None:
        result["warning"] = f"no --model (and no ${MODEL_ENV}): the review records model null"
    return 0, result


# ---------------------------------------------------------------------------------- reading


def load_review(path: Path) -> dict[str, Any]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise Malformed(f"cannot read {path}: {exc.strerror or exc}") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise Malformed(f"{path} is not JSON: {exc}") from exc
    problems = shape_errors(doc)
    if problems:
        raise Malformed(f"{path}: " + "; ".join(problems))
    return doc


def sheet_label(s: dict[str, Any]) -> str:
    """How a sheet entry is named in messages: `a`, or `a/markers` for one sheet of several."""
    return s["name"] + (f"/{s['sheet']}" if isinstance(s.get("sheet"), str) else "")


def sheet_errors(sheets: Any) -> list[str]:
    """What keeps `sheets` from being [a, b] (one sheet) or every named sheet once as a and once as b."""
    if not (isinstance(sheets, list) and sheets and all(isinstance(s, dict) for s in sheets)):
        return ["sheets must be a list of {name, path, sha256, order}"]
    errs = []
    named = [isinstance(s.get("sheet"), str) and s["sheet"] for s in sheets]
    if not any(named):
        if [s.get("name") for s in sheets] != list(PASSES):
            return ["sheets must be [a, b]"]
    elif not all(named):
        return ["sheets: every entry names its sheet, or none does"]
    else:
        per = {p: [s["sheet"] for s in sheets if s.get("name") == p] for p in PASSES}
        if any(s.get("name") not in PASSES for s in sheets):
            errs.append("sheets: each entry's name is a or b")
        if any(len(set(v)) != len(v) for v in per.values()) or set(per["a"]) != set(per["b"]):
            errs.append("sheets: every sheet once as a and once as b")
    for s in sheets:
        if not (isinstance(s.get("path"), str) and isinstance(s.get("sha256"), str)):
            errs.append(f"sheet {s.get('name')} needs path and sha256")
        if "order" not in s or not (s["order"] is None or (isinstance(s["order"], list) and all(
                isinstance(k, int) and not isinstance(k, bool) and k >= 0 for k in s["order"]))):
            errs.append(f"sheet {s.get('name')}: order must be a list of indices or null")
    return errs


def shape_errors(doc: Any) -> list[str]:
    """What keeps `doc` from being a review/1 file (answers may still be missing)."""
    if not isinstance(doc, dict):
        return ["not a JSON object"]
    errs = []
    if doc.get("schema") != SCHEMA:
        errs.append(f"schema is {doc.get('schema')!r}, not {SCHEMA!r}")
    for key in ("tool", "reviewer", "ts"):
        if not isinstance(doc.get(key), str) or not doc[key]:
            errs.append(f"{key} must be text")
    if doc.get("stage") not in STAGES:
        errs.append(f"stage {doc.get('stage')!r} is not one of {', '.join(STAGES)}")
    if "model" not in doc or not (doc["model"] is None or isinstance(doc["model"], str)):
        errs.append("model must be text or null")
    subject = doc.get("subject")
    if not (isinstance(subject, dict) and isinstance(subject.get("path"), str)
            and isinstance(subject.get("sha256"), str) and len(subject["sha256"]) == 64):
        errs.append("subject must be {path, sha256}")
    errs += sheet_errors(doc.get("sheets"))
    checklist = doc.get("checklist")
    if not (isinstance(checklist, list) and checklist and all(
            isinstance(i, dict) and isinstance(i.get("id"), str) and isinstance(i.get("question"), str)
            for i in checklist)):
        errs.append("checklist must be a non-empty list of {id, question}")
    elif len({i["id"] for i in checklist}) != len(checklist):
        errs.append("checklist ids repeat")
    answers = doc.get("answers")
    if not (isinstance(answers, dict) and set(answers) == set(PASSES)
            and all(isinstance(answers[p], dict) for p in PASSES)):
        errs.append("answers must be {a: {...}, b: {...}}")
    if not isinstance(doc.get("flagged"), list) or not all(isinstance(i, str) for i in doc["flagged"]):
        errs.append("flagged must be a list of ids")
    if doc.get("verdict") not in ("draft", "clear", "flagged"):
        errs.append(f"verdict {doc.get('verdict')!r} is not draft, clear or flagged")
    if errs:
        return errs
    ids = {i["id"] for i in checklist}
    labels = doc.get("labels") if isinstance(doc.get("labels"), list) else None
    for p in PASSES:
        for ident, ans in answers[p].items():
            where = f"answers.{p}.{ident}"
            if ident not in ids:
                errs.append(f"{where}: not on the checklist")
            elif not isinstance(ans, dict):
                errs.append(f"{where}: must be {{answer, view, note}}")
            else:
                if ans.get("answer") not in ANSWERS:
                    errs.append(f"{where}: answer {ans.get('answer')!r} is not defect, clear or unsure")
                if "view" not in ans or not (ans["view"] is None or isinstance(ans["view"], str)):
                    errs.append(f"{where}: view must be a cell label or null")
                elif labels is not None and ans["view"] is not None and ans["view"] not in labels:
                    errs.append(f"{where}: view {ans['view']!r} is not a cell label ({', '.join(labels)})")
                if not isinstance(ans.get("note"), str):
                    errs.append(f"{where}: note must be text")
    return errs


# ----------------------------------------------------------------------------------- answer


def one_answer(doc: dict[str, Any], answer: Any, view: Any, note: Any) -> dict[str, Any]:
    if answer not in ANSWERS:
        raise Usage(f"--answer {answer!r}: one of {', '.join(ANSWERS)}")
    labels = doc.get("labels") if isinstance(doc.get("labels"), list) else None
    if view is not None and (not isinstance(view, str) or (labels is not None and view not in labels)):
        raise Usage(f"view {view!r} is not a cell label" + (f" ({', '.join(labels)})" if labels else ""))
    if note is not None and not isinstance(note, str):
        raise Usage("note must be text")
    return {"answer": answer, "view": view, "note": note or ""}


def cmd_answer(review: Path, pass_: str, ident: str | None, answer: str | None, view: str | None,
               note: str | None, source: str | None, model: str | None = None) -> tuple[int, dict[str, Any]]:
    doc = load_review(review)
    ids = [i["id"] for i in doc["checklist"]]
    if (ident is None) == (source is None):
        raise Usage("give --id with --answer, or --from FILE for a whole pass")
    if source is not None:
        try:
            text = sys.stdin.read() if source == "-" else Path(source).read_text(encoding="utf-8")
            given = json.loads(text)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise Usage(f"--from {source}: {exc}") from exc
        if not isinstance(given, dict):
            raise Usage("--from: a JSON object {id: {answer, view, note}}")
        new = {}
        for k, v in given.items():
            if k not in ids:
                raise Usage(f"--from: {k!r} is not on the {doc['stage']} checklist")
            if not isinstance(v, dict):
                raise Usage(f"--from: {k}: {{answer, view, note}}")
            new[k] = one_answer(doc, v.get("answer"), v.get("view"), v.get("note"))
    else:
        if ident not in ids:
            raise Usage(f"--id {ident!r} is not on the {doc['stage']} checklist ({', '.join(ids)})")
        if answer is None:
            raise Usage("--id needs --answer")
        new = {ident: one_answer(doc, answer, view, note)}
    doc["answers"][pass_].update(new)
    if model:                                  # a model named here wins; the environment fills only a null
        doc["model"] = model
    elif doc.get("model") is None and os.environ.get(MODEL_ENV):
        doc["model"] = os.environ[MODEL_ENV]
    doc["flagged"], doc["verdict"], doc["ts"] = [], "draft", now()
    write_json(review, doc)
    missing = {p: [i for i in ids if i not in doc["answers"][p]] for p in PASSES}
    return 0, {"review": str(review), "pass": pass_, "recorded": sorted(new), "unanswered": missing}


# ------------------------------------------------------------------------------------ check


def cmd_check(review: Path) -> tuple[int, dict[str, Any]]:
    doc = load_review(review)
    folder = review.parent
    ids = [i["id"] for i in doc["checklist"]]
    missing = {p: [i for i in ids if i not in doc["answers"][p]] for p in PASSES}
    if missing["a"] or missing["b"]:
        return 3, {"review": str(review), "error": "every item is answered in both passes before check",
                   "unanswered": missing}
    changed = []
    for what, entry in [("sheet " + sheet_label(s), s) for s in doc["sheets"]] + [("subject", doc["subject"])]:
        path = Path(entry["path"])
        path = path if path.is_absolute() else folder / path
        if not path.is_file():
            changed.append(f"{what} {entry['path']} is missing")
        elif sha256_file(path) != entry["sha256"]:
            changed.append(f"{what} {entry['path']} changed since the draft")
    if changed:
        return 3, {"review": str(review), "error": "the review no longer belongs to these files: "
                   + "; ".join(changed) + " (make a new draft)"}
    a, b = doc["answers"]["a"], doc["answers"]["b"]
    flagged = [i for i in ids if a[i]["answer"] != "clear" or b[i]["answer"] != "clear"
               or a[i]["answer"] != b[i]["answer"]]
    doc["flagged"], doc["verdict"], doc["ts"] = flagged, "flagged" if flagged else "clear", now()
    write_json(review, doc)
    questions = {i["id"]: i["question"] for i in doc["checklist"]}
    items = []
    for i in flagged:
        why = "the passes disagree" if a[i]["answer"] != b[i]["answer"] else f"both say {a[i]['answer']}"
        items.append({"id": i, "question": questions[i], "why": why, "a": a[i], "b": b[i]})
    out = {"review": str(review), "stage": doc["stage"], "verdict": doc["verdict"], "flagged": items,
           "sheets": [s["path"] if Path(s["path"]).is_absolute() else str(folder / s["path"]) for s in doc["sheets"]]}
    if doc.get("model") is None:
        out["warning"] = (f"model is null: say which model answered (answer --model NAME, or ${MODEL_ENV}) "
                          "so the person knows whose reading this is")
    if flagged:
        out["next"] = ("a person looks at these items on the sheets; approving stays theirs "
                       "(registry.py status ID approved)")
    else:
        out["next"] = "nothing flagged; a person still approves (registry.py status ID approved)"
    return (2 if flagged else 0), out


# --------------------------------------------------------------------------------- selftest


def contract_out(path: Path, case: str) -> None:
    """Copy a review to where tools/check-contracts.py validates it against schemas/review-1.json:
    $UNITY_DEV_CONTRACT_OUT, else a fixed folder in the temp dir. Prints `selftest-output: PATH`."""
    import shutil
    out = os.environ.get("UNITY_DEV_CONTRACT_OUT") or os.path.join(tempfile.gettempdir(), "unity-dev-contract-out")
    os.makedirs(out, exist_ok=True)
    dest = os.path.join(out, f"prereview__{case}.review.json")
    shutil.copyfile(path, dest)
    print(f"selftest-output: {dest}")


def selftest() -> int:
    import contextlib
    import io

    from PIL import Image

    checks: list[tuple[str, bool]] = []

    def quiet(fn, *a, **k):
        with contextlib.redirect_stdout(io.StringIO()):
            return fn(*a, **k)

    checks.append(("ten stages", list(STAGES) == ["S1", "S3", "S3b", "S3c", "S5", "S6", "S8", "S12", "A2", "A3"]
                   and set(SHEETS) == set(STAGES) and SEQUENCE_STAGES == ("S8", "A2", "A3")))
    a3 = {i["id"]: i for i in CHECKLISTS["A3"]}
    checks.append(("A3: source and motion items", {"a3.source_eyes", "a3.source_face", "a3.double_feature",
                                                   "a3.iris_outside", "a3.closed_iris", "a3.feature_off_face",
                                                   "a3.mouth_states", "a3.hair"} <= set(a3)
                   and a3["a3.source_eyes"]["views"] == ["source"]
                   and a3["a3.closed_iris"]["views"] == ["blink_closed"]))
    checks.append(("6-12 items a stage", all(6 <= len(c) <= 12 for c in CHECKLISTS.values())))
    all_ids = [i["id"] for c in CHECKLISTS.values() for i in c]
    checks.append(("ids unique, prefixed", len(all_ids) == len(set(all_ids)) and all(
        i["id"].startswith(s.lower() + ".") for s, c in CHECKLISTS.items() for i in c)))
    checks.append(("questions ask", all(i["question"].endswith("?") for c in CHECKLISTS.values() for i in c)))
    held = {s: {i["id"] for i in CHECKLISTS[s]} for s in ("S1", "S3")}
    checks.append(("held props stop at S1 and S3", {"s1.hands", "s1.prop_sheet"} <= held["S1"]
                   and "s3.held_prop" in held["S3"]))
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = cmd_list("S3", True)
    listed = json.loads(buf.getvalue())
    checks.append(("list --stage", code == 0 and list(listed) == ["S3"] and listed["S3"]["checklist"] == CHECKLISTS["S3"]))

    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        views = ["front", "left", "back", "right", "top", "clay"]
        for k, name in enumerate(views):
            Image.new("RGB", (48, 48), (30 * k + 20, 120, 60)).save(t / f"{name}.png")
        spec = {"title": "Runner QA", "cols": 3, "cell": 64,
                "items": [{"image": f"{name}.png", "label": name} for name in views]}
        (t / "sheet.json").write_text(json.dumps(spec))
        (t / "runner.glb").write_bytes(b"glTF a courier runner")
        (t / "green.gate.json").write_text(json.dumps({"schema": "gate/1", "pass": True, "gates": [
            {"name": "glb.tris", "value": 1000, "limit": 50000, "pass": True}]}))
        (t / "red.gate.json").write_text(json.dumps({"schema": "gate/1", "pass": False, "gates": [
            {"name": "glb.tris", "value": 90000, "limit": 50000, "pass": False}]}))
        out = t / "review" / "runner_s3"
        code, res = cmd_new("S3", t / "sheet.json", t / "runner.glb", out, [t / "red.gate.json"], "claude", None, False)
        checks.append(("new refused by --require", code == 2 and not (t / "review" / "runner_s3.a.png").exists()))
        code, res = cmd_new("S3", t / "sheet.json", t / "runner.glb", out, [t / "green.gate.json"], "claude", None, False)
        review = t / "review" / "runner_s3.review.json"
        checks.append(("new writes a, b, draft", code == 0 and review.is_file()
                       and (t / "review" / "runner_s3.a.png").is_file() and (t / "review" / "runner_s3.b.png").is_file()))
        doc = json.loads(review.read_text())
        checks.append(("draft shape", shape_errors(doc) == [] and doc["verdict"] == "draft"
                       and doc["checklist"] == CHECKLISTS["S3"] and doc["answers"] == {"a": {}, "b": {}}
                       and doc["subject"]["path"] == "../runner.glb"
                       and doc["sheets"][0]["path"] == "runner_s3.a.png"))
        order = doc["sheets"][1]["order"]
        checks.append(("b is permuted", doc["sheets"][0]["order"] is None and sorted(order) == list(range(6))
                       and order != list(range(6))
                       and doc["sheets"][1]["seed"] == int(doc["subject"]["sha256"][:8], 16)))
        sheet_a = Image.open(t / "review" / "runner_s3.a.png").convert("RGB")
        sheet_b = Image.open(t / "review" / "runner_s3.b.png").convert("RGB")
        label_px = 14
        title_h, strip = label_px + 18, label_px + 10

        def cell(img, k):
            return img.getpixel(((k % 3) * 64 + 32, title_h + (k // 3) * (64 + strip) + strip + 32))
        checks.append(("a in spec order", all(cell(sheet_a, k) == (30 * k + 20, 120, 60) for k in range(6))))
        checks.append(("b cells follow order", all(cell(sheet_b, k) == (30 * order[k] + 20, 120, 60) for k in range(6))))
        # the label moves with its image: b's cell 0 caption is the label of item order[0]; compare the
        # caption strip of b's cell 0 with a's cell order[0]
        def strip_box(k):
            x, y = (k % 3) * 64, title_h + (k // 3) * (64 + strip)
            return (x, y, x + 64, y + strip)
        checks.append(("labels move", sheet_b.crop(strip_box(0)).tobytes() == sheet_a.crop(strip_box(order[0])).tobytes()))
        code, _ = cmd_new("S3", t / "sheet.json", t / "runner.glb", out, [], "claude", None, False)
        checks.append(("new keeps an existing review", code == 3))
        # a sequence stage reverses sheet b, so every frame keeps its neighbours
        code, _ = cmd_new("A2", t / "sheet.json", t / "runner.glb", t / "review" / "clip_a2", [], "claude",
                          None, False)
        seq = json.loads((t / "review" / "clip_a2.review.json").read_text())
        seq_b = Image.open(t / "review" / "clip_a2.b.png").convert("RGB")
        checks.append(("A2: b is the spec reversed, no seed", code == 0 and shape_errors(seq) == []
                       and seq["sheets"][1]["order"] == [5, 4, 3, 2, 1, 0] and seq["sheets"][1]["seed"] is None
                       and all(cell(seq_b, k) == (30 * (5 - k) + 20, 120, 60) for k in range(6))
                       and not list(t.glob(".*reversed*"))))

        code, res = cmd_check(review)
        checks.append(("unanswered -> 3", code == 3 and len(res["unanswered"]["a"]) == len(CHECKLISTS["S3"])))
        clear = {i["id"]: {"answer": "clear", "view": None, "note": ""} for i in CHECKLISTS["S3"]}
        (t / "clear.json").write_text(json.dumps(clear))
        code, res = cmd_answer(review, "a", None, None, None, None, str(t / "clear.json"))
        checks.append(("answer --from", code == 0 and res["unanswered"]["a"] == []
                       and len(res["unanswered"]["b"]) == len(CHECKLISTS["S3"])))
        partial = dict(clear)
        partial.pop("s3.uv_atlas")
        (t / "partial.json").write_text(json.dumps(partial))
        quiet(cmd_answer, review, "b", None, None, None, None, str(t / "partial.json"))
        code, res = cmd_check(review)
        checks.append(("one unanswered -> 3", code == 3 and res["unanswered"] == {"a": [], "b": ["s3.uv_atlas"]}))
        cmd_answer(review, "b", "s3.uv_atlas", "clear", None, None, None)
        code, res = cmd_check(review)
        doc = json.loads(review.read_text())
        checks.append(("all clear -> 0", code == 0 and res["verdict"] == "clear" and doc["verdict"] == "clear"
                       and doc["flagged"] == []))
        checks.append(("check warns on a null model", "model is null" in res.get("warning", "")))
        contract_out(review, "clear")

        code, res = cmd_answer(review, "b", "s3.hole", "defect", "left", "a gap under the left arm", None)
        checks.append(("answer resets the verdict", code == 0 and json.loads(review.read_text())["verdict"] == "draft"))
        code, res = cmd_check(review)
        doc = json.loads(review.read_text())
        checks.append(("disagreement -> 2", code == 2 and doc["verdict"] == "flagged" and doc["flagged"] == ["s3.hole"]
                       and res["flagged"][0]["b"]["view"] == "left" and res["flagged"][0]["why"] == "the passes disagree"))
        contract_out(review, "flagged")
        cmd_answer(review, "a", "s3.hole", "unsure", "left", "", None)
        cmd_answer(review, "b", "s3.hole", "unsure", "left", "", None)
        code, res = cmd_check(review)
        checks.append(("both unsure -> 2", code == 2 and res["flagged"][0]["why"] == "both say unsure"))

        for bad in (("b", "s3.nope", "defect", None), ("b", "s3.hole", "maybe", None), ("b", "s3.hole", "defect", "elbow")):
            try:
                cmd_answer(review, bad[0], bad[1], bad[2], bad[3], None, None)
                checks.append((f"usage {bad}", False))
            except Usage:
                checks.append((f"usage {bad}", True))
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                main(["answer", str(review), "--pass", "c", "--id", "s3.hole", "--answer", "clear"])
            checks.append(("bad pass exits 1", False))
        except SystemExit as exc:
            checks.append(("bad pass exits 1", exc.code == 1))
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                main(["check", str(review), "--bogus"])
            checks.append(("unknown flag exits 1", False))
        except SystemExit as exc:
            checks.append(("unknown flag exits 1", exc.code == 1))

        hand = json.loads(review.read_text())
        hand["answers"]["a"]["s3.hole"] = {"answer": "yes", "view": None, "note": ""}
        review.write_text(json.dumps(hand))
        checks.append(("hand edit validated -> 3", quiet(main, ["check", str(review)]) == 3))
        hand["answers"]["a"]["s3.hole"] = {"answer": "clear", "view": None, "note": ""}
        hand["answers"]["b"]["s3.hole"] = {"answer": "clear", "view": None, "note": ""}
        review.write_text(json.dumps(hand))
        checks.append(("hand edit accepted -> 0", quiet(main, ["check", str(review)]) == 0))

        with open(t / "review" / "runner_s3.b.png", "ab") as fh:
            fh.write(b"\0")
        code, res = cmd_check(review)
        checks.append(("changed sheet -> 3", code == 3 and "sheet b" in res["error"]))
        quiet(main, ["new", "--stage", "S3", "--spec", str(t / "sheet.json"), "--subject", str(t / "runner.glb"),
                     "--out", str(out), "--force"])
        cmd_answer(review, "a", None, None, None, None, str(t / "clear.json"))
        cmd_answer(review, "b", None, None, None, None, str(t / "clear.json"))
        (t / "runner.glb").write_bytes(b"glTF the runner, remeshed")
        code, res = cmd_check(review)
        checks.append(("changed subject -> 3", code == 3 and "subject" in res["error"]))

        # several sheets in one review: NAME-SHEET.a/.b.png, pass a = every .a sheet, pass b = every .b
        rig = {"title": "Runner rig", "cols": 2, "cell": 64, "stage": "S6", "subject": "runner.glb",
               "sheets": [{"name": "markers", "cell": [64, 80], "items": [
                   {"image": "front.png", "label": "markers_front", "note": "front, x-ray"},
                   {"image": "left.png", "label": "markers_side"}]},
                   {"name": "poses", "cols": 4, "items": [
                       {"image": f"{v}.png", "label": lab} for v, lab in
                       (("back", "deep_squat"), ("right", "deep_squat_side"), ("top", "fist"),
                        ("clay", "fist_hand"))]}]}
        (t / "rig.json").write_text(json.dumps(rig))
        old_env = os.environ.get(MODEL_ENV)
        os.environ[MODEL_ENV] = "a-model"
        try:
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                code = main(["new", "--spec", str(t / "rig.json"), "--out", str(t / "review" / "rig")])
        finally:
            if old_env is None:
                os.environ.pop(MODEL_ENV, None)
            else:
                os.environ[MODEL_ENV] = old_env
        printed = json.loads(buf.getvalue()) if code == 0 else {}
        multi = t / "review" / "rig.review.json"
        md = json.loads(multi.read_text()) if multi.is_file() else {}
        names = sorted(p.name for p in (t / "review").glob("rig*.png"))
        checks.append(("sheets spec: NAME-SHEET.a/.b per sheet", code == 0 and names == [
            "rig-markers.a.png", "rig-markers.b.png", "rig-poses.a.png", "rig-poses.b.png"]))
        checks.append(("sheets spec: a entries then b, each sheet named", shape_errors(md) == [] and [
            (x["name"], x.get("sheet")) for x in md["sheets"]] == [("a", "markers"), ("a", "poses"),
                                                                   ("b", "markers"), ("b", "poses")]
            and md["labels"] == ["markers_front", "markers_side", "deep_squat", "deep_squat_side", "fist",
                                 "fist_hand"]))
        b_orders = [x["order"] for x in md.get("sheets", []) if x["name"] == "b"]
        checks.append(("sheets spec: each b sheet shuffled on its own, the subject's seed",
                       len(b_orders) == 2 and b_orders[0] == [1, 0] and sorted(b_orders[1]) == [0, 1, 2, 3]
                       and b_orders[1] != [0, 1, 2, 3]
                       and all(x["seed"] == int(md["subject"]["sha256"][:8], 16) for x in md["sheets"] if x["name"] == "b")))
        mk = Image.open(t / "review" / "rig-markers.a.png")
        checks.append(("sheets spec: a sheet's own cell size, the note's second line",
                       mk.width == 128 and mk.height > 80 + 2 * 14 + 16))
        checks.append(("--model from the environment", md.get("model") == "a-model" and "warning" not in printed))
        checks.append(("hints_missing: none when every hinted item has one of its views", "hints_missing" not in printed))
        missing = {h["id"]: h["views"] for h in hints_missing("S5", ["front", "three_quarter", "side", "back"])}
        checks.append(("hints_missing: items none of whose views is a cell", missing == {
            "s5.joints": ["wire_joints"], "s5.bake_miss": ["bake_miss"]}))
        ids6 = [i["id"] for i in CHECKLISTS["S6"]]
        clear6 = {i: {"answer": "clear", "view": None, "note": ""} for i in ids6}
        clear6["s6.hand"] = {"answer": "clear", "view": "fist_hand", "note": ""}
        (t / "clear6.json").write_text(json.dumps(clear6))
        for pass_ in PASSES:
            cmd_answer(multi, pass_, None, None, None, None, str(t / "clear6.json"), "another-model")
        code, res = cmd_check(multi)
        checks.append(("sheets spec: check reads every sheet", code == 0 and len(res["sheets"]) == 4
                       and json.loads(multi.read_text())["model"] == "another-model" and "warning" not in res))
        contract_out(multi, "sheets")
        os.environ[MODEL_ENV] = "env-model"
        try:
            cmd_answer(multi, "a", "s6.hips", "clear", None, None, None)
            kept = json.loads(multi.read_text())["model"]
            single = json.loads(review.read_text())
            single["model"] = None
            review.write_text(json.dumps(single))
            cmd_answer(review, "a", "s3.hole", "clear", None, None, None)
            filled = json.loads(review.read_text())["model"]
        finally:
            if old_env is None:
                os.environ.pop(MODEL_ENV, None)
            else:
                os.environ[MODEL_ENV] = old_env
        checks.append(("the environment fills a null model, never replaces one", kept == "another-model"
                       and filled == "env-model"))
        cmd_check(multi)
        try:
            cmd_answer(multi, "a", "s6.hand", "clear", "mitten", None, None)
            checks.append(("a view on no sheet is refused", False))
        except Usage:
            checks.append(("a view on no sheet is refused", True))
        with open(t / "review" / "rig-poses.b.png", "ab") as fh:
            fh.write(b"\0")
        code, res = cmd_check(multi)
        checks.append(("one changed sheet of several -> 3", code == 3 and "sheet b/poses" in res["error"]))
        dup = json.loads(json.dumps(rig))
        dup["sheets"][1]["items"][0]["label"] = "markers_front"
        (t / "dup.json").write_text(json.dumps(dup))
        code, res = cmd_new("S6", t / "dup.json", t / "runner.glb", t / "review" / "dup", [], "claude", None, False)
        checks.append(("a label on two sheets -> 3, nothing written", code == 3 and "markers_front" in res["error"]
                       and not list((t / "review").glob("dup*"))))
        cased = dict(rig, sheets=[rig["sheets"][0], dict(rig["sheets"][1], name="Markers")])
        (t / "cased.json").write_text(json.dumps(cased))
        code, res = cmd_new("S6", t / "cased.json", t / "runner.glb", t / "review" / "cs", [], "claude", None, False)
        checks.append(("sheet names equal but for case -> 3, nothing written", code == 3 and "twice" in res["error"]
                       and not list((t / "review").glob("cs*"))))
        bad = dict(rig, sheets=[rig["sheets"][0], dict(rig["sheets"][1], items=[{"image": "nope.png", "label": "x"}])])
        (t / "badsheet.json").write_text(json.dumps(bad))
        code, _ = cmd_new("S6", t / "badsheet.json", t / "runner.glb", t / "review" / "bs", [], "claude", None, False)
        checks.append(("a later sheet that cannot be read -> 3, no sheet left", code == 3
                       and not list((t / "review").glob("bs*"))))
        code, _ = cmd_new("S6", t / "rig.json", t / "runner.glb", t / "review" / "rr", [t / "red.gate.json"], "claude",
                          None, False)
        checks.append(("sheets spec refused by --require -> 2", code == 2 and not list((t / "review").glob("rr*"))))
        code, _ = cmd_new("A2", t / "rig.json", t / "runner.glb", t / "review" / "seq", [], "claude", None, False)
        sq = json.loads((t / "review" / "seq.review.json").read_text()) if code == 0 else {"sheets": []}
        checks.append(("A2 sheets: each b sheet reversed", [x["order"] for x in sq["sheets"] if x["name"] == "b"]
                       == [[1, 0], [3, 2, 1, 0]] and all(x["seed"] is None for x in sq["sheets"] if x["name"] == "b")))
        code, _ = cmd_new("A3", t / "rig.json", t / "runner.glb", t / "review" / "face", [], "claude", None, False)
        fq = json.loads((t / "review" / "face.review.json").read_text()) if code == 0 else {"sheets": [], "checklist": []}
        checks.append(("A3 sheets: a sequence, each b sheet reversed", code == 0 and shape_errors(fq) == []
                       and fq["stage"] == "A3"
                       and [x["order"] for x in fq["sheets"] if x["name"] == "b"] == [[1, 0], [3, 2, 1, 0]]
                       and all(x["seed"] is None for x in fq["sheets"] if x["name"] == "b")
                       and [i["id"] for i in fq["checklist"]] == list(a3)))
        for name, mangle in (("a sheet named in a only", lambda d: d["sheets"].pop()),
                             ("named and unnamed sheets mixed", lambda d: d["sheets"][0].pop("sheet")),
                             ("a sheet twice in one pass", lambda d: d["sheets"][1].update(sheet="markers"))):
            d = json.loads(json.dumps(md))
            mangle(d)
            checks.append((f"shape: {name}", shape_errors(d) != []))

        # the sidecar a producer writes: stage, subject and require in the spec, relative to its folder
        side = t / "rig"
        side.mkdir()
        (side / "gate.json").write_text(json.dumps({"schema": "gate/1", "pass": True, "gates": []}))
        (side / "red.json").write_text(json.dumps({"schema": "gate/1", "pass": False, "gates": []}))
        sidecar = dict(spec, items=[dict(i, image=f"../{i['image']}") for i in spec["items"]],
                       stage="S3", subject="../runner.glb", require=["gate.json"])
        (side / "prereview.spec.json").write_text(json.dumps(sidecar))
        code = quiet(main, ["new", "--spec", str(side / "prereview.spec.json"), "--out", str(t / "review" / "side")])
        sd = json.loads((t / "review" / "side.review.json").read_text()) if code == 0 else {}
        checks.append(("spec alone: stage, subject, require from the spec", code == 0 and sd.get("stage") == "S3"
                       and sd["subject"]["path"] == "../runner.glb" and sd["labels"] == views
                       and (t / "review" / "side.a.png").is_file() and (t / "review" / "side.b.png").is_file()))
        code = quiet(main, ["new", "--spec", str(side / "prereview.spec.json"), "--out", str(t / "review" / "side2"),
                            "--stage", "S3b", "--subject", str(t / "sheet.json"), "--require", str(t / "green.gate.json")])
        sd = json.loads((t / "review" / "side2.review.json").read_text()) if code == 0 else {}
        checks.append(("flags win over the spec", code == 0 and sd.get("stage") == "S3b"
                       and sd["subject"]["path"] == "../sheet.json" and sd["checklist"] == CHECKLISTS["S3b"]))
        (side / "prereview.spec.json").write_text(json.dumps(dict(sidecar, require=["red.json"])))
        code = quiet(main, ["new", "--spec", str(side / "prereview.spec.json"), "--out", str(t / "review" / "side3")])
        checks.append(("the spec's failing require -> 2", code == 2 and not (t / "review" / "side3.a.png").exists()))
        code = quiet(main, ["new", "--spec", str(side / "prereview.spec.json"), "--out", str(t / "review" / "side3"),
                            "--require", str(t / "green.gate.json")])
        checks.append(("--require replaces the spec's", code == 0))
        bare = {k: v for k, v in sidecar.items() if k != "stage"}
        (side / "bare.json").write_text(json.dumps(bare))
        for name, doc_, extra in (("no stage anywhere -> 1", bare, []),
                                  ("a stage not on the list -> 1", dict(sidecar, stage="S4"), []),
                                  ("no subject anywhere -> 1", {k: v for k, v in sidecar.items() if k != "subject"},
                                   ["--stage", "S3"])):
            (side / "bad.json").write_text(json.dumps(doc_))
            with contextlib.redirect_stderr(io.StringIO()):
                code = quiet(main, ["new", "--spec", str(side / "bad.json"), "--out", str(t / "review" / "bad"), *extra])
            checks.append((name, code == 1 and not (t / "review" / "bad.review.json").exists()))
        (side / "bad.json").write_text(json.dumps(dict(sidecar, require="gate.json")))
        code = quiet(main, ["new", "--spec", str(side / "bad.json"), "--out", str(t / "review" / "bad")])
        checks.append(("a require that is not a list -> 3", code == 3))

    failed = [name for name, ok in checks if not ok]
    print(json.dumps({"selftest": "pass" if not failed else "fail", "checks": len(checks), "failed": failed}))
    return 0 if not failed else 2


# ------------------------------------------------------------------------------------- main


def main(argv: list[str] | None = None) -> int:
    parser = UsageParser(description=__doc__.split("\n")[0])
    parser.add_argument("--selftest", action="store_true")
    sub = parser.add_subparsers(dest="cmd", parser_class=UsageParser)
    p = sub.add_parser("list", help="print the checklists")
    p.add_argument("--stage", choices=STAGES)
    p.add_argument("--json", action="store_true", help="as JSON")
    p = sub.add_parser("new", help="compose sheets a and b and write the review/1 draft")
    p.add_argument("--stage", choices=STAGES, help="the checklist (default: the spec's stage)")
    p.add_argument("--spec", type=Path, required=True, help="contact_sheet.py's spec, with items")
    p.add_argument("--subject", type=Path, help="the file the sheet shows, pinned by sha256 (default: the spec's)")
    p.add_argument("--out", type=Path, required=True, help="review/NAME: writes NAME.a.png, NAME.b.png, NAME.review.json")
    p.add_argument("--require", nargs="+", action="extend", type=Path, default=None, metavar="FILE",
                   help="as on contact_sheet.py: every file must pass, or nothing is written (default: the spec's)")
    p.add_argument("--reviewer", default="claude", help="who answers (default claude)")
    p.add_argument("--model", default=os.environ.get(MODEL_ENV) or None,
                   help=f"the reviewer's model (default ${MODEL_ENV}; null when neither is set)")
    p.add_argument("--force", action="store_true", help="replace an existing review and its answers")
    p = sub.add_parser("answer", help="record answers into a draft")
    p.add_argument("review", type=Path)
    p.add_argument("--pass", dest="pass_", choices=PASSES, required=True, help="a or b: the sheet looked at")
    p.add_argument("--id", dest="ident", help="a checklist id")
    p.add_argument("--answer", help="defect, clear or unsure")
    p.add_argument("--view", help="the cell label the answer rests on")
    p.add_argument("--note", help="a short note for the person")
    p.add_argument("--from", dest="source", metavar="FILE", help="a whole pass: {id: {answer, view, note}}; - is stdin")
    p.add_argument("--model", help=f"record the reviewer's model in the review (else ${MODEL_ENV} fills a null model)")
    p = sub.add_parser("check", help="validate, flag, and write the verdict")
    p.add_argument("review", type=Path)
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    if args.cmd is None:
        parser.error("a command: list, new, answer or check (or --selftest)")
    if args.cmd == "list":
        return cmd_list(args.stage, args.json)
    try:
        if args.cmd == "new":
            code, out = cmd_new(args.stage, args.spec, args.subject, args.out, args.require, args.reviewer,
                                args.model, args.force)
        elif args.cmd == "answer":
            code, out = cmd_answer(args.review, args.pass_, args.ident, args.answer, args.view, args.note, args.source,
                                   args.model)
        else:
            code, out = cmd_check(args.review)
    except Malformed as exc:
        code, out = 3, {"error": str(exc)}
    except Usage as exc:
        print(f"prereview.py {args.cmd}: error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return code


if __name__ == "__main__":
    sys.exit(main(["--selftest"] if sys.argv[1:] == ["selftest"] else None))

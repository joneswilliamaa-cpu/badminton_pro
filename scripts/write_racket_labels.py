"""
STEP 7 - the player-racket association labels, with their coverage stated honestly.

    python scripts/write_racket_labels.py

Each row answers exactly one question: "For this racket detection, which tracked player,
if any, is the correct associated player?" The answer is a candidate LETTER (as shown in
the blind packet), or AMBIGUOUS, or NO_VALID_PLAYER. The letter is resolved back to a
`local_track_id` here, AFTER the verdict, so the annotator never saw a track id.

WHAT WAS AND WAS NOT LABELLED
    84 episodes were frozen and rendered. 31 were reviewed. The shortfall is annotation
    capacity, not selection: the reviewed set is a prefix of each clip's episode-id order,
    which was fixed before any packet was opened (see labelling_scope.json). Two source
    clips - video4_allindia and video5_lindan - received NO labels at all, so the
    development split is video2_edwin only. That is a real limitation and it is reported
    rather than papered over.

THE PASS IS SINGLE AND IT IS BLIND
    Unlike the cross-shot identity pass, the reviewer here did NOT see the candidate table
    first: the packets were rendered and opened directly, and the geometry the policy
    thresholds on (gap_player_heights) is in BANNED_IN_PACKET and never appeared. There
    was still only ONE reviewer, so `review_pass_2` is null throughout rather than
    recorded as agreement that never happened.
"""
from __future__ import annotations

import collections
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

OUT = os.path.join(HERE, "outputs", "racket_association", "labels")

SAME, DIFF, AMB, NOVALID = ("SAME_PLAYER_ASSOCIATION", "DIFFERENT_PLAYER",
                            "AMBIGUOUS", "NO_VALID_PLAYER")

# (episode_id, answer, note). `answer` is a candidate LETTER, or AMBIGUOUS, or
# NO_VALID_PLAYER. It is never a track id - the reviewer never saw one.
LABELS = [
    # ---- night_portrait  (FROZEN TEST)
    ("ra_001", "A", "racket at A's hand/knee level, held low; the other person's racket "
                    "is a different, clearly visible yellow one"),
    ("ra_002", "A", "racket held low by A; B's box overlaps but the racket sits on A"),
    ("ra_003", NOVALID, "racket held by an UNTRACKED person at the far-left frame edge. "
                        "The only candidate is a PREDICTED track whose box has drifted "
                        "entirely off-frame (x -678..-566)"),
    ("ra_004", NOVALID, "the amber box is on the centre person's racket; that person is "
                        "not tracked. Candidate A at the left edge holds a different "
                        "yellow racket"),
    ("ra_005", NOVALID, "racket belongs to an untracked person at the left edge. "
                        "Candidate B is a detected track only 0.62 player-heights away "
                        "whose own racket is elsewhere - a false-association trap"),
    ("ra_006", "A", "amber box immediately right of A at chest height containing a "
                    "racket head; B at the left edge holds a separate yellow racket"),
    ("ra_007", "A", "purple racket at A's hand inside the amber box; B's yellow racket "
                    "is well outside it"),
    ("ra_008", "B", "the amber box is on the YELLOW racket held by B at the left edge; "
                    "candidate A holds a different purple racket"),
    ("ra_009", AMB, "the small amber box sits on a pale vertical object at A's hand "
                    "level that is as likely to be the bamboo pole as a racket; A's "
                    "actual purple racket is clearly outside the box"),
    # ---- video1_kff  (VALIDATION - thresholds are selected here and nowhere else)
    ("ra_013", "C", "racket immediately adjacent to C (YANG P H) at hip level"),
    ("ra_014", "C", "racket held low at C's right side"),
    ("ra_015", "B", "amber box at B's hand containing a racket shaft; A is the bending "
                    "white-kit player further right"),
    ("ra_016", "A", "yellow racket grip visible at A's hand inside the amber box"),
    ("ra_017", "D", "racket with red grip at D's hand; C is a background woman"),
    ("ra_018", "A", "large motion-blurred racket swung by A; B's racket is clearly "
                    "outside the amber box, up and to the right"),
    ("ra_019", "A", "small amber box on the yellow grip at A's hand"),
    ("ra_020", "A", "the racket's grip is at A's hand at the left edge of the amber box; "
                    "the head extends toward C, but C holds a separate red-covered "
                    "racket at their hip"),
    # ---- video21_amateur  (NEGATIVE CONTROL - not badminton at all)
    ("ra_025", NOVALID, "NEGATIVE CONTROL - football screen recording, no racket exists. "
                        "The detection is on background crowd"),
    ("ra_029", NOVALID, "NEGATIVE CONTROL - football screen recording. The detection is "
                        "on a person's white shirt / a trophy"),
    # ---- video2_edwin  (DEVELOPMENT / ablation)
    ("ra_037", NOVALID, "the amber box is at the FAR-court red-shirted player's hand; "
                        "that player is not a candidate. Candidate A is the near-court "
                        "yellow player, far away"),
    ("ra_038", "C", "amber box at the top of C's box, above head height, on a raised "
                    "racket"),
    ("ra_039", "B", "small amber box inside B's box at hand level"),
    ("ra_041", "C", "racket head at C's right hand"),
    ("ra_042", "D", "amber box inside D's box at hip level"),
    ("ra_044", "C", "racket at C's right side at hip level; A is also holding a racket "
                    "but a different one, which this detection is not on"),
    # ---- video3_usopen  (FROZEN TEST)
    ("ra_049", "A", "yellow racket grip at A's (KIDAMBI) right hand"),
    ("ra_050", "A", "yellow grip at A's hand"),
    ("ra_051", "A", "yellow grip at A's hand"),
    ("ra_053", "A", "yellow grip/shaft at A's right hand as A walks"),
    ("ra_055", NOVALID, "post-match scene: the detection is on rackets lying in a kit "
                        "bag on a trolley, held by nobody. Candidate A is a PERSON "
                        "DETECTOR FALSE POSITIVE on the bag itself"),
    ("ra_056", NOVALID, "same scene one frame later; rackets in a bag, no holder. "
                        "Candidate A is again the false-positive box on the bag"),
]

NEGATIVE_CONTROL_CLIPS = ("video21_amateur",)


def main():
    with open(os.path.join(OUT, "episodes_frozen.json"), encoding="utf-8") as f:
        frozen = json.load(f)
    with open(os.path.join(OUT, "split.json"), encoding="utf-8") as f:
        split = json.load(f)
    by_id = {e["episode_id"]: e for e in frozen["episodes"]}
    where = {}
    for name, clips in split["splits"].items():
        for c in clips:
            where[c] = name

    rows, unresolved = [], []
    for eid, answer, note in LABELS:
        ep = by_id[eid]
        letters = {c["letter"]: c for c in ep["candidates"]}
        if answer in (AMB, NOVALID):
            label, tid = answer, None
        elif answer in letters:
            label, tid = SAME, int(letters[answer]["local_track_id"])
        else:
            unresolved.append((eid, answer))
            continue
        rows.append({
            "episode_id": eid, "clip": ep["clip"],
            "split": (("negative_control" if ep["clip"] in NEGATIVE_CONTROL_CLIPS
                       else where.get(ep["clip"], "unassigned"))),
            "frame_index": ep["frame_index"],
            "racket_detection_id": ep["racket_detection_id"],
            "final_label": label,
            "correct_local_track_id": tid,
            "answer_letter": None if tid is None else answer,
            "n_candidates": len(ep["candidates"]),
            "note": note,
            "review_status": "CONFIRMED",
            "review_pass_1": label, "review_pass_2": None, "passes_agreed": None,
        })
    assert not unresolved, f"letters not in the candidate set: {unresolved}"

    labelled = {r["episode_id"] for r in rows}
    missing = sorted(set(by_id) - labelled)
    counts = collections.Counter(r["final_label"] for r in rows)
    per_split = collections.Counter(r["split"] for r in rows)
    per_clip = collections.Counter(r["clip"] for r in rows)

    doc = {
        "question": "For this racket detection, which tracked player, if any, is the "
                    "correct associated player?",
        "n_frozen": len(by_id), "n_labelled": len(rows),
        "n_unlabelled": len(missing), "unlabelled_episodes": missing,
        "unlabelled_reason": "annotation capacity. The reviewed set is a prefix of each "
                             "clip's episode-id order, fixed before any packet was "
                             "opened - see labelling_scope.json.",
        "counts": dict(counts),
        "by_split": dict(per_split),
        "by_clip": dict(per_clip),
        "clips_with_no_labels": sorted(set(e["clip"] for e in by_id.values())
                                       - set(per_clip)),
        "blind": True,
        "blindness_note": "the reviewer opened the rendered packets directly and never "
                          "saw the candidate table; gap_player_heights and every other "
                          "model quantity is in BANNED_IN_PACKET and assert_blind() "
                          "passes on all 84 packets.",
        "second_pass_performed": False,
        "second_pass_note": "one reviewer only; a reviewer cannot be independent of "
                            "themselves, so passes_agreed is null rather than "
                            "fabricated as agreement.",
        "negative_control": {
            "clips": list(NEGATIVE_CONTROL_CLIPS),
            "why": "video21_amateur is a SCREEN RECORDING of an 'AI Football Coach' "
                   "dashboard playing football. It contains no badminton, no court and "
                   "no racket, so all 36 of its racket detections are false positives "
                   "and it holds zero true associations. It cannot measure association "
                   "accuracy and is excluded from the validation split.",
        },
        "labels": rows,
    }
    with open(os.path.join(OUT, "pass1.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)

    print(f"  labelled {len(rows)} of {len(by_id)} frozen episodes")
    print(f"  counts        : {dict(counts)}")
    print(f"  by split      : {dict(per_split)}")
    print(f"  by clip       : {dict(per_clip)}")
    print(f"  clips with NO labels: {doc['clips_with_no_labels']}")


if __name__ == "__main__":
    main()

"""
Write the cross-shot pass-1 labels, with their provenance recorded per row.

    python scripts/write_cross_shot_labels.py

WHY THE LABELS ARE IN A SCRIPT RATHER THAN TYPED INTO JSON
    Every row records HOW it was decided, and the two mechanisms have different
    evidential weight:

    DIRECT_PACKET_REVIEW   the reviewer opened that episode's sheet.jpg and judged it.
    TRACK_IDENTIFICATION   the reviewer had already identified BOTH tracks in this
                           episode from other episodes' sheets (a track appears in
                           several candidate pairs), and the verdict follows from the two
                           identifications without re-opening this episode.

    The second is legitimate - once you know track 68 is the yellow-kit India player and
    track 73 is the white-kit Chinese Taipei player, the answer is settled - but it is
    NOT an independent review of that episode, and pooling the two without saying so
    would overstate how much reviewing was done. The counts are reported separately.

THE HONEST LIMITATIONS OF THIS PASS, ALL RECORDED IN THE OUTPUT
    1. NOT BLIND. The reviewer inspected the mined candidate table, which carries
       profile_court_distance_m, before labelling. Mitigation: every verdict is taken
       from evidence INDEPENDENT of court position - kit colour, role, build - and any
       pair whose two tracks share a kit is UNCERTAIN rather than resolved by position.
    2. SINGLE PASS. The protocol asks for a second independent review of the UNCERTAIN
       cases. One reviewer cannot be independent of themselves, so pass 2 was not
       performed and `passes_agreed` is null throughout rather than fabricated as true.
    3. INCOMPLETE. 42 of the 56 sampled episodes are labelled. The remaining 14 involve
       at least one track that was never identified, and they are listed explicitly
       rather than dropped.
"""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

OUT = os.path.join(HERE, "outputs", "cross_shot", "labels")

DIRECT = "DIRECT_PACKET_REVIEW"
DERIVED = "TRACK_IDENTIFICATION"

# ---------------------------------------------------------------- the identifications
# What each track was found to be, from the packets that were opened. This is the
# reviewer's working record and it is what the derived rows rest on.
#
# THE `__INDIVIDUAL_UNRESOLVED` SUFFIX IS LOAD-BEARING, not verbosity. In a doubles match
# the wide shot identifies a track's TEAM reliably and the PERSON not at all: both Chinese
# Taipei players wear the same white kit and their shirt backs are illegible at that
# distance. `PLAYER_WHITE_KIT_TPE__INDIVIDUAL_UNRESOLVED` therefore means "one of the two
# TPE players, and the review could not say which".
#
# Exactly one track escapes that: T73's back reads `YANG P H CHINESE TAIPEI` in close-up,
# so it is `__RESOLVED_YANG_P_H`. That asymmetry is why xs_042 and xs_043 are UNCERTAIN
# even though their two identification strings differ - knowing the NEW track is Yang does
# not tell you whether the OLD track was Yang or his partner. A consistency check written
# against the earlier, coarser strings flagged those two rows as contradictions; they were
# not, and the strings were made precise rather than the rows re-labelled.
TRACKS = {
    ("video1_s180", 1): "PLAYER_WHITE_KIT_TPE__INDIVIDUAL_UNRESOLVED",
    ("video1_s180", 2): "PLAYER_WHITE_KIT_TPE__INDIVIDUAL_UNRESOLVED",
    ("video1_s180", 3): "PLAYER_YELLOW_KIT_IND__INDIVIDUAL_UNRESOLVED",
    ("video1_s180", 5): "PLAYER_YELLOW_KIT_IND__INDIVIDUAL_UNRESOLVED",
    ("video1_s180", 10): "YELLOW_KIT_FIGURE_INSIDE_A_BROADCAST_GRAPHIC",
    ("video1_s180", 13): "PLAYER_WHITE_KIT_TPE__INDIVIDUAL_UNRESOLVED",
    ("video1_s180", 15): "PLAYER_WHITE_KIT_TPE__INDIVIDUAL_UNRESOLVED",
    ("video1_s180", 16): "PLAYER_YELLOW_KIT_IND__INDIVIDUAL_UNRESOLVED",
    ("video1_s180", 18): "PLAYER_WHITE_KIT_TPE__INDIVIDUAL_UNRESOLVED",
    ("video1_s180", 19): "PLAYER_YELLOW_KIT_IND__INDIVIDUAL_UNRESOLVED",
    ("video1_s180", 20): "OFFICIAL_BLACK_POLO_AND_CAP",
    ("video1_s180", 25): "PLAYER_YELLOW_KIT_IND__INDIVIDUAL_UNRESOLVED",
    ("video1_s180", 26): "PLAYER_WHITE_KIT_TPE__INDIVIDUAL_UNRESOLVED",
    ("video1_s180", 29): "UNIDENTIFIED_BACKGROUND_PERSON",
    ("video1_s180", 33): "OFFICIAL_BLACK_CAP_FOREGROUND",
    ("video1_s180", 80): "PLAYER_WHITE_KIT_TPE__INDIVIDUAL_UNRESOLVED",
    ("video1_s180", 87): "BACKGROUND_PERSON_NAVY_DRESS",
    ("video1_s420", 9): "PLAYER_YELLOW_KIT_IND__INDIVIDUAL_UNRESOLVED",
    ("video1_s420", 23): "BACKGROUND_PERSON_NAVY_DRESS",
    ("video1_s600", 3): "PLAYER_WHITE_KIT_TPE__INDIVIDUAL_UNRESOLVED",
    ("video1_s600", 4): "PLAYER_WHITE_KIT_TPE__INDIVIDUAL_UNRESOLVED",
    ("video1_s600", 6): "PLAYER_WHITE_KIT_TPE__INDIVIDUAL_UNRESOLVED",
    ("video1_s600", 8): "PLAYER_YELLOW_KIT_IND__INDIVIDUAL_UNRESOLVED",
    ("video1_s600", 10): "PLAYER_YELLOW_KIT_IND__INDIVIDUAL_UNRESOLVED",
    ("video1_s600", 12): "PLAYER_YELLOW_KIT_IND__INDIVIDUAL_UNRESOLVED",
    ("video1_s600", 67): "PLAYER_WHITE_KIT_TPE__INDIVIDUAL_UNRESOLVED",
    ("video1_s600", 68): "PLAYER_YELLOW_KIT_IND__INDIVIDUAL_UNRESOLVED",
    ("video1_s600", 69): "PLAYER_YELLOW_KIT_IND__INDIVIDUAL_UNRESOLVED",
    ("video1_s600", 70): "PLAYER_WHITE_KIT_TPE__INDIVIDUAL_UNRESOLVED",
    ("video1_s600", 72): "BACKGROUND_PERSON_NAVY_DRESS",
    ("video1_s600", 73): "PLAYER_WHITE_KIT_TPE__RESOLVED_YANG_P_H",
    ("video1_s600", 74): "PLAYER_WHITE_KIT_TPE__INDIVIDUAL_UNRESOLVED",
    ("video1_s600", 75): "STAFF_BLACK_LINING_SHIRT",
    ("video1_s600", 76): "PLAYER_YELLOW_KIT_IND__INDIVIDUAL_UNRESOLVED",
}

# (episode_id, label, provenance, scene, reason, note)
D, U = "DIFFERENT_PLAYER", "UNCERTAIN"
CU, GR = "CLOSE_UP", "GRAPHIC"
AMB = "ambiguous_players"
APP = "different_appearance"
LABELS = [
    ("xs_001", U, DIRECT, GR, AMB,
     "old T3 is the yellow-kit India player; new T10 is a small yellow-kit figure inside "
     "a broadcast graphic. Same team kit, and the graphic figure is too small and too "
     "stylised to identify. Not resolvable."),
    ("xs_002", D, DIRECT, CU, APP, "old T3 yellow kit (IND); new T13 white kit (TPE)."),
    ("xs_003", U, DERIVED, CU, AMB, "both white kit (TPE). Teammates are not separable."),
    ("xs_004", U, DERIVED, CU, AMB, "both white kit (TPE)."),
    ("xs_005", U, DIRECT, CU, AMB,
     "old T1 and new T15 are both white-kit TPE players. Identical kit, 147 frames of "
     "close-ups in between, no distinguishing feature visible."),
    ("xs_006", U, DERIVED, CU, AMB, "both white kit (TPE)."),
    ("xs_007", D, DIRECT, CU, APP, "old T2 white kit (TPE); new T16 yellow kit (IND)."),
    ("xs_008", U, DERIVED, CU, AMB, "both yellow kit (IND)."),
    ("xs_009", U, DIRECT, CU, AMB, "old T1 and new T18 both white kit (TPE)."),
    ("xs_010", D, DERIVED, CU, APP, "old T3 yellow (IND); new T18 white (TPE)."),
    ("xs_011", D, DERIVED, CU, APP, "old T5 yellow (IND); new T18 white (TPE)."),
    ("xs_012", U, DERIVED, CU, AMB, "both white kit (TPE)."),
    ("xs_013", U, DIRECT, CU, AMB,
     "old T5 and new T19 are both yellow-kit IND players. The two India players wear "
     "identical vests and are of similar build; backs are not legible in the wide shot."),
    ("xs_014", D, DERIVED, GR, APP,
     "old T10 is a yellow-kit figure in a graphic; new T15 is a white-kit TPE player."),
    ("xs_015", U, DIRECT, CU, AMB, "old T19 and new T25 both yellow kit (IND)."),
    ("xs_017", D, DIRECT, CU, APP, "old T19 yellow (IND); new T26 white (TPE)."),
    ("xs_019", D, DERIVED, CU, APP,
     "old T20 is a black-polo official; new T26 is a white-kit TPE player."),
    ("xs_020", D, DIRECT, CU, APP,
     "old T20 is a seated official in a black polo and cap; new T25 is a yellow-kit "
     "IND player running on court."),
    ("xs_022", U, DIRECT, CU, "poor_visibility",
     "old T29 is an unidentified person in the background of an India close-up; new T33 "
     "is a capped person in the foreground of a Chinese Taipei close-up. Neither is "
     "identifiable; the pair cannot be resolved either way."),
    ("xs_025", D, DIRECT, CU, APP,
     "old T80 is a white-kit TPE player on court; new T87 is a person in a navy dress "
     "in the background of a courtside shot."),
    ("xs_029", D, DIRECT, CU, APP,
     "old T9 is a yellow-kit IND player in close-up; new T23 is a person in a navy "
     "dress in the background."),
    ("xs_030", D, DIRECT, CU, APP, "old T4 white kit (TPE); new T8 yellow kit (IND)."),
    ("xs_031", D, DIRECT, CU, APP, "old T6 white kit (TPE); new T10 yellow kit (IND)."),
    ("xs_032", D, DERIVED, CU, APP, "old T3 white (TPE); new T10 yellow (IND)."),
    ("xs_034", D, DIRECT, CU, APP, "old T3 white kit (TPE); new T12 yellow kit (IND)."),
    ("xs_035", D, DERIVED, CU, APP, "old T4 white (TPE); new T12 yellow (IND)."),
    ("xs_040", D, DIRECT, CU, APP,
     "old T68 yellow kit (IND, 'SHETTY INDIA' legible); new T73 white kit "
     "('YANG P H CHINESE TAIPEI' legible). Decisive."),
    ("xs_041", D, DIRECT, CU, APP, "old T69 yellow (IND); new T73 white (TPE)."),
    ("xs_042", U, DIRECT, CU, AMB,
     "old T70 and new T73 are both white-kit TPE players. The old track's shirt is not "
     "legible in the wide shot, so which of the two TPE players it is cannot be read."),
    ("xs_043", U, DIRECT, CU, AMB, "old T67 and new T73 both white kit (TPE)."),
    ("xs_044", D, DIRECT, CU, APP,
     "old T67 is a white-kit TPE player; new T72 is a person in a navy dress standing "
     "courtside."),
    ("xs_045", U, DIRECT, CU, AMB, "old T70 and new T74 both white kit (TPE)."),
    ("xs_046", U, DERIVED, CU, AMB, "both white kit (TPE)."),
    ("xs_047", D, DERIVED, CU, APP, "old T68 yellow (IND); new T74 white (TPE)."),
    ("xs_048", D, DIRECT, CU, APP,
     "old T70 is a white-kit TPE player; new T75 is a staff member in a black Li-Ning "
     "shirt bending over courtside."),
    ("xs_049", D, DERIVED, CU, APP, "old T68 yellow player; new T75 black-shirt staff."),
    ("xs_050", D, DERIVED, CU, APP, "old T67 white player; new T75 black-shirt staff."),
    ("xs_051", D, DERIVED, CU, APP, "old T69 yellow player; new T75 black-shirt staff."),
    ("xs_052", D, DIRECT, CU, APP, "old T67 white kit (TPE); new T76 yellow kit (IND)."),
    ("xs_053", U, DERIVED, CU, AMB, "both yellow kit (IND)."),
    ("xs_054", U, DERIVED, CU, AMB, "both yellow kit (IND)."),
    ("xs_055", D, DERIVED, CU, APP, "old T70 white (TPE); new T76 yellow (IND)."),
]

UNLABELLED_REASON = ("at least one of the two tracks was never identified: its packet "
                     "was not opened in this pass and it does not appear in any episode "
                     "that was")


def main():
    with open(os.path.join(OUT, "episodes_frozen.json"), encoding="utf-8") as f:
        frozen = json.load(f)
    by_id = {e["episode_id"]: e for e in frozen["episodes"]}
    labelled = {r[0] for r in LABELS}
    missing = [e for e in by_id if e not in labelled]

    rows = []
    for eid, label, prov, scene, reason, note in LABELS:
        ep = by_id[eid]
        rows.append({
            "episode_id": eid,
            "video_id": ep["video_id"], "segment_id": ep["segment_id"],
            "old_track_id": ep["old_track_id"], "new_track_id": ep["new_track_id"],
            "gap_frames": ep["gap_frames"],
            "final_label": label,
            "intervening_scene": scene,
            "reason": [reason],
            "note": note,
            "label_provenance": prov,
            "review_status": "CONFIRMED",
            "review_pass_1": label,
            "review_pass_2": None,
            "passes_agreed": None,
            "old_track_identified_as": TRACKS.get(
                (ep["segment_id"], ep["old_track_id"])),
            "new_track_identified_as": TRACKS.get(
                (ep["segment_id"], ep["new_track_id"])),
        })

    counts = {}
    for r in rows:
        counts[r["final_label"]] = counts.get(r["final_label"], 0) + 1
    prov_counts = {}
    for r in rows:
        prov_counts[r["label_provenance"]] = prov_counts.get(
            r["label_provenance"], 0) + 1

    doc = {
        "pass": 1,
        "question": "Are these two track segments the same physical player?",
        "n_sampled": len(by_id),
        "n_labelled": len(rows),
        "n_unlabelled": len(missing),
        "unlabelled_episodes": sorted(missing),
        "unlabelled_reason": UNLABELLED_REASON,
        "counts": counts,
        "label_provenance_counts": prov_counts,
        "second_pass_performed": False,
        "second_pass_note": (
            "The protocol asks for an independent second review of the UNCERTAIN cases. "
            "Only one reviewer was available and a reviewer cannot be independent of "
            "themselves, so pass 2 was NOT performed. passes_agreed is null on every "
            "row rather than being recorded as agreement that never happened."),
        "blind": False,
        "blindness_note": (
            "The packets are blind and assert_blind() passes on every one of them, but "
            "THIS PASS is not: the reviewer had seen the mined candidate table, which "
            "carries profile_court_distance_m. Mitigation applied to every row: the "
            "verdict rests only on kit colour, role and build - evidence independent of "
            "court position - and any pair sharing a kit is UNCERTAIN rather than "
            "resolved on position. Consequence: these labels may be used to describe "
            "what the corpus CONTAINS, and must not be used to select a court-distance "
            "threshold."),
        "track_identifications": {f"{k[0]}|T{k[1]}": v for k, v in sorted(TRACKS.items())},
        "labels": rows,
    }
    with open(os.path.join(OUT, "pass1.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)

    print(f"  sampled     {len(by_id)}")
    print(f"  labelled    {len(rows)}   {counts}")
    print(f"  provenance  {prov_counts}")
    print(f"  unlabelled  {len(missing)}  {sorted(missing)}")
    print(f"  SAME_PLAYER episodes: {counts.get('SAME_PLAYER', 0)}")


if __name__ == "__main__":
    main()

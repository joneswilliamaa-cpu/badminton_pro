"""
Labelling packets for the NEW V4 footage (brief sections 23-24). Writes NO label.

    python scripts/player_identity_v4_label_packets.py

For every new clip whose perception exists:
  outputs/player_identity_benchmark/gt_sheets/<clip>/      tracker-only contact sheets and
                                                           encounter sheets (blind: nothing
                                                           from any identity layer)
  outputs/player_identity_benchmark/ground_truth/v4_new/<clip>.annotator_{A,B}.TEMPLATE.json
                                                           one EMPTY row per raw track
and records the request in ground_truth/HUMAN_VERIFICATION_REQUEST.json under
`v4_new_footage`, with the protocol, the adjudication record, and the exact
FROZEN_V4_HUMAN.json the final benchmark stage requires.

Labels come only from two distinct ACTIVE reviewers in config/reviewer_registry.json, working
independently; the model is never an annotator, an adjudicator or an approver.
"""
from __future__ import annotations

import datetime
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import player_identity as PI                    # noqa: E402
from src.identity import player_identity_io as IO                 # noqa: E402

B = os.path.join(ROOT, "outputs", "player_identity_benchmark")
PERC = os.path.join(B, "perception")
GT = os.path.join(B, "ground_truth")
NEW = os.path.join(GT, "v4_new")
REQUEST = os.path.join(GT, "HUMAN_VERIFICATION_REQUEST.json")
CLIPS = {"v4_dev_compilation_120": "NEW_DEVELOPMENT",
         "v4_val_ashith_140": "NEW_VALIDATION",
         "v4_test_compilation_900": "NEW_FINAL_TEST"}
MIN_REAL_OBS = 5

PROTOCOL = (
    "Two annotators (A and B) label each clip INDEPENDENTLY from the tracker-only sheets in "
    "gt_sheets/<clip>/ and the video itself, without opening any identity-layer output "
    "(no resolution, dashboard or overlay of this clip). For every raw track row: split it "
    "into segments wherever the person under the box changes; give each segment a person "
    "(a name or a stable descriptor such as 'NEAR_LEFT_YELLOW_KNEE_SUPPORT') and a level - "
    "PERSON when the person is certain, TEAM when only the team/kit is certain; leave out "
    "frames where the box covers two people, predicted boxes, and anything uncertain "
    "(list them in not_evaluated). Every encounter sheet must be looked at: swaps of "
    "same-kit teammates happen there and the previous model-made labels missed them. "
    "Officials, line judges and spectators are persons with role NON_PLAYER. Record the "
    "teams and which kit each wears.")

FROZEN_FORMAT = {
    "file": "outputs/player_identity_benchmark/ground_truth/FROZEN_V4_HUMAN.json",
    "fields": {
        "annotator_a": "reviewer_id of annotator A (config/reviewer_registry.json, ACTIVE)",
        "annotator_b": "reviewer_id of annotator B (a different ACTIVE reviewer)",
        "adjudicator": "reviewer_id of whoever resolved the disagreements (not the model)",
        "date": "ISO-8601 date of the freeze",
        "footage": "the clips and frame ranges reviewed",
        "version": "final ground-truth version, e.g. v4_human/1",
        "disagreements": "every segment where A and B differ (clip, track, frames, A, B)",
        "resolutions": "the decision for each disagreement and who made it",
        "files": "{path relative to ground_truth/: sha256} of every final label file",
        "files_by_clip": "{clip: path relative to ground_truth/} - the final label per clip",
    },
    "rule": "scripts/player_identity_v4_benchmark.py --stage final refuses without this file, "
            "with fewer than two distinct ACTIVE registered annotators, or if a listed file's "
            "hash changed",
}


def tracks(name):
    pm = json.load(open(os.path.join(PERC, f"{name}.meta.json"), encoding="utf-8"))
    video = pm["video"] if os.path.isabs(pm["video"]) else os.path.join(ROOT, pm["video"])
    m = PI.PlayerIdentityManager({"appearance": False}, video_id=name, fps=IO.cap_fps(video))
    for rec in IO.iter_jsonl(os.path.join(PERC, f"{name}.jsonl")):
        m.update(rec)
    rows = []
    for tid, obs in sorted(m.tracks.items()):
        real = [o for o in obs if o.real]
        if len(real) >= MIN_REAL_OBS:
            rows.append({"track_id": tid, "first_real_frame": real[0].frame,
                         "last_real_frame": real[-1].frame, "real_observations": len(real)})
    return pm, video, rows


def template(name, role, pm, video, rows, annotator):
    return {"schema": "player_identity_ground_truth/1", "version": None,
            "perception": f"outputs/player_identity_benchmark/perception/{name}.jsonl",
            "video": video, "start_sec": pm.get("start_sec"), "role": role,
            "annotator": None, "annotator_slot": annotator, "reviewer_registry_id": None,
            "blind": "labelled from the tracker-only sheets and the video; no identity-layer "
                     "output of this clip was opened",
            "date": None, "protocol": PROTOCOL,
            "persons": {}, "teams": {}, "unresolved_same_person": [],
            "segments": [], "not_evaluated": None,
            "tracks_to_label": rows,
            "segment_format": {"track_id": "int", "start": "first frame", "end": "last frame",
                               "person": "a key of `persons`", "level": "PERSON | TEAM"},
            "persons_format": {"<person>": {"role": "PLAYER | NON_PLAYER",
                                            "team": "a key of `teams` or null",
                                            "evidence": "what identifies them"}}}


def reviewers():
    reg = json.load(open(os.path.join(ROOT, "config", "reviewer_registry.json"),
                         encoding="utf-8"))
    return [r for r in reg.get("reviewers") or [] if r.get("status") == "ACTIVE"]


def main():
    os.makedirs(NEW, exist_ok=True)
    clips = {}
    for name, role in CLIPS.items():
        if not os.path.exists(os.path.join(PERC, f"{name}.meta.json")):
            clips[name] = {"role": role, "status": "PERCEPTION_NOT_AVAILABLE"}
            print(name, "perception not available")
            continue
        pm, video, rows = tracks(name)
        sheets = os.path.join(B, "gt_sheets", name)
        if not os.path.isdir(sheets):
            subprocess.run([sys.executable, "-W", "ignore",
                            os.path.join(ROOT, "scripts", "player_identity_gt_sheets.py"),
                            "--perception", name, "--encounters"], cwd=ROOT, check=True,
                           env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        files = {}
        for slot in ("A", "B"):
            p = os.path.join(NEW, f"{name}.annotator_{slot}.TEMPLATE.json")
            if not os.path.exists(p):          # never overwrite a template being filled in
                json.dump(template(name, role, pm, video, rows, slot), open(p, "w"),
                          indent=1)
            files[slot] = os.path.relpath(p, ROOT).replace("\\", "/")
        clips[name] = {"role": role, "status": "AWAITING_ANNOTATORS",
                       "frames": pm.get("frames"), "start_sec": pm.get("start_sec"),
                       "seconds": pm.get("seconds"), "raw_tracks_to_label": len(rows),
                       "sheets": os.path.relpath(sheets, ROOT).replace("\\", "/"),
                       "templates": files,
                       "note": ("FINAL HELD-OUT TEST: no identity layer may run on it before "
                                "FROZEN_V4_HUMAN.json exists" if role == "NEW_FINAL_TEST"
                                else "labels for this clip may be used for development / "
                                     "validation only")}
        print(name, role, len(rows), "tracks to label")
    active = reviewers()
    scoped = [r for r in active if "player_identity_annotation" in (r.get("scope") or [])]
    req = json.load(open(REQUEST, encoding="utf-8"))
    req["v4_new_footage"] = {
        "updated": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "why": "brief sections 23-24: the next benchmark needs independently double-annotated "
               "labels on footage the identity system never processed; model-made labels "
               "are not frozen",
        "clips": clips, "protocol": PROTOCOL,
        "required": {"annotator_a": None, "annotator_b": None, "adjudicator": None,
                     "disagreements": [], "resolutions": [], "final_version": None},
        "frozen_ground_truth_format": FROZEN_FORMAT,
        "blockers": [b for b in (
            None if len(active) >= 2 else
            f"config/reviewer_registry.json has {len(active)} ACTIVE reviewer(s); annotator "
            f"A and annotator B must be two distinct registered people",
            None if len(scoped) >= 2 else
            f"{len(scoped)} ACTIVE reviewer(s) carry the scope player_identity_annotation; "
            f"adding it is the project owner's explicit decision") if b],
        "status": "PENDING",
    }
    json.dump(req, open(REQUEST, "w", encoding="utf-8"), indent=1)
    print("blockers:", req["v4_new_footage"]["blockers"])
    print("written", REQUEST)


if __name__ == "__main__":
    main()

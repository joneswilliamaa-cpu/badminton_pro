"""
The identity ground-truth annotation queue for the trial clips (blind: tracker output only).

    python scripts/hybrid_trial_gt_manifest.py stage      # build once and pin it (sha256)
    python scripts/hybrid_trial_gt_manifest.py validate   # run the pinned queue in a SANDBOX
    python scripts/hybrid_trial_gt_manifest.py freeze     # ADMIN step: the pinned queue -> real GT store
    python scripts/hybrid_trial_gt_manifest.py dry-run    # build and summarise only

`stage` writes outputs/hybrid_identity_trial/gt_queue/:
    identity-gt-trial-1.manifest.json (+ .sha256)   the frozen-to-be task list, exactly as built
    queue.csv                                        one row per tracker segment to label
It refuses to overwrite a staged queue: the queue is pinned once built, so what was validated is
what gets frozen.

`validate` freezes the PINNED queue into a temporary store with a temporary registry of TEST
principals, registers it, opens a session per video (the video file must exist and match its
sha256), assigns a test annotator, and checks that every segment is listed and that every
segment's first representative frame decodes. It submits no label. The sandbox is deleted.

`freeze` is an administrative step (HYBRID_IDENTITY_HUMAN_GROUND_TRUTH.md section 6): it commits
benchmark version identity-gt-trial-1 to the real store, after which two blind annotators and an
adjudicator label it and this footage is shown to them - so the owner's footage-use confirmation
must cover it. It verifies the pinned sha256 first.

Not covered: video5_s0 (a segment clip without frame records in the manifest format); its one
trial item (i18) stays without truth unless that clip is re-analysed into frame records.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "src", "tests"))

from src.identity_gt import manifest as MF                              # noqa: E402
from src.identity_gt import schema as S                                 # noqa: E402

VERSION = "identity-gt-trial-1"
DATASET = "identity-gt-dataset-1"
PERC = os.path.join(ROOT, "outputs", "player_identity_benchmark", "perception")
QDIR = os.path.join(ROOT, "outputs", "hybrid_identity_trial", "gt_queue")
STAGED = os.path.join(QDIR, f"{VERSION}.manifest.json")
REAL_GT_ROOT = os.path.join(ROOT, "artifacts", "identity_ground_truth")
COMP = ("highlights compilation: rallies from several matches, so more than four people can "
        "appear; 8 PLAYER labels offered")
DOUBLES = "one doubles match: 4 players"
SINGLES = "one singles match: 2 players"
CLIPS = {"upload_85833c4c32": ("analysis", 8, COMP),
         "heldout_compilation_560": ("perception:heldout_compilation_560_full", 8, COMP),
         "heldout_ashith_1000": ("perception:heldout_ashith_1000", 4, DOUBLES),
         "upload_acde4ff912": ("analysis", 4, DOUBLES),
         "upload_0e46ae10d1": ("analysis", 2, SINGLES)}


def spec(clip, kind, count, basis):
    if kind == "analysis":
        a = json.load(open(os.path.join(ROOT, "outputs", "analysis", f"{clip}.json"),
                           encoding="utf-8"))
        jsonl, video = a["jsonl"], a["video"]
    else:
        name = kind.split(":", 1)[1]
        pm = json.load(open(os.path.join(PERC, f"{name}.meta.json"), encoding="utf-8"))
        jsonl = os.path.join(PERC, f"{name}.jsonl")
        video = pm["video"] if os.path.isabs(pm["video"]) else os.path.join(ROOT, pm["video"])
    return {"video_id": clip, "perception_jsonl": jsonl, "video_path": video,
            "player_label_count": count, "player_label_basis": basis, "max_items": None}


def build():
    return MF.build_manifest(VERSION, DATASET, [spec(c, *v) for c, v in CLIPS.items()],
                             decode=True,
                             purpose="trial-item truth: the clips of the hybrid identity "
                                     "real-user trial (DEVELOPMENT footage; never a final test)")


def summary(m):
    return {v["video_id"]: {"items": len(v["items"]), "eligible": v["eligible_segments"],
                            "excluded_short": v["excluded_short_segments"]}
            for v in m["videos"]}


def load_staged():
    pinned = open(STAGED + ".sha256", encoding="utf-8").read().strip()
    m = MF.load_manifest(STAGED, expected_sha256=pinned)
    return m, pinned


def cmd_stage():
    if os.path.exists(STAGED):
        print(f"refused: {STAGED} exists - the queue is pinned once built")
        return 2
    m = build()
    MF.assert_blind(m)
    sha = MF.manifest_sha256(m)
    os.makedirs(QDIR, exist_ok=True)
    with open(STAGED, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(m, fh, indent=1, sort_keys=True)
    with open(STAGED + ".sha256", "w", encoding="utf-8") as fh:
        fh.write(sha + "\n")
    assert MF.manifest_sha256(MF.load_manifest(STAGED)) == sha     # the file round-trips
    with open(os.path.join(QDIR, "queue.csv"), "w", encoding="utf-8", newline="") as fh:
        wr = csv.writer(fh)
        wr.writerow(["video_id", "item_id", "track_segment_id", "track_id", "frame_start",
                     "frame_end", "frames", "representative_frames", "player_labels_offered"])
        for v in m["videos"]:
            for it in v["items"]:
                wr.writerow([v["video_id"], it["item_id"], it.get("track_segment_id"),
                             it.get("track_id"), it["frame_start"], it["frame_end"],
                             it["frame_end"] - it["frame_start"] + 1,
                             len(it.get("representative_frames") or []),
                             v["player_label_count"]])
    out = {"benchmark_version": VERSION, "manifest_sha256": sha, "staged": STAGED,
           "videos": summary(m),
           "segments_to_label": sum(len(v["items"]) for v in m["videos"])}
    print(json.dumps(out, indent=1))
    return 0


def trial_join(m):
    """Does every trial picture (trial_item_provenance.json) fall inside a queued segment of
    the same video and track? An item can get truth only if all its person pictures do."""
    import re
    prov_path = os.path.join(ROOT, "outputs", "hybrid_identity_trial",
                             "trial_item_provenance.json")
    if not os.path.exists(prov_path):
        return {"status": "no provenance file"}
    segs = {}
    for v in m["videos"]:
        for it in v["items"]:
            segs.setdefault((v["video_id"], int(it["track_id"])), []).append(
                (it["frame_start"], it["frame_end"]))
    prov = json.load(open(prov_path, encoding="utf-8"))
    covered, missing = [], {}
    for iid, it in sorted(prov["items"].items()):
        miss = []
        for path, pic in it["pictures"].items():
            if os.path.basename(path).startswith("seq_"):
                continue
            seg = pic["boxes"][0]["track_segment_id"]
            mt = re.match(r"T(\d+)\.", str(seg))
            f = pic["frame"]
            if not mt or not any(a <= f <= z for a, z in
                                 segs.get((it["clip"], int(mt.group(1))), [])):
                miss.append([seg, f])
        (missing.__setitem__(iid, {"clip": it["clip"], "pictures": miss}) if miss
         else covered.append(iid))
    return {"items_fully_covered": covered, "items_not_covered": missing}


def cmd_validate():
    import identity_gt_fixtures as F
    from src.identity_gt.service import IdentityGTService
    m, pinned = load_staged()
    tmp = tempfile.mkdtemp(prefix="gt_queue_validate_", dir=QDIR)
    res = {"measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "manifest_sha256": pinned,
           "what": "the PINNED queue run in a temporary store with TEST principals; no label "
                   "was submitted; the sandbox was deleted", "videos": {}}
    try:
        root = os.path.join(tmp, "store_root")
        reg = F.registry(os.path.join(tmp, "registry.json"))
        assert os.path.normcase(root) != os.path.normcase(REAL_GT_ROOT)
        svc = IdentityGTService(root=root, registry_path=reg)
        fr = MF.freeze_manifest(m, root)
        admin = svc.issue_admin_token(F.ADMIN_ID, operator="queue validation")["token"]
        mid = svc.register_manifest(admin, fr["path"])["manifest_id"]
        for v in m["videos"]:
            row = {"items_in_manifest": len(v["items"])}
            try:
                s = svc.create_session(admin, mid, v["video_id"])
                a = svc.assign(admin, s["session_id"], F.A_ID, S.PRIMARY_A)
                wi = svc.work_items(a["token"])
                row["items_listed"] = wi["total"]
                ok = bad = 0
                for it in v["items"]:
                    rf = (it.get("representative_frames") or [{}])[0].get("frame")
                    try:
                        img = svc.frame_image(a["token"], it["item_id"], rf)
                        ok += bool(img.get("png"))
                    except S.IdentityGTError:
                        bad += 1
                row.update(frames_decoded=ok, frames_failed=bad,
                           vocabulary=wi["vocabulary"], session_opened=True)
            except S.IdentityGTError as exc:
                row.update(session_opened=False, error=f"{type(exc).__name__}: {exc}")
            res["videos"][v["video_id"]] = row
        from src.identity_gt import frames as FRM
        FRM.release(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    res["trial_item_join"] = trial_join(m)
    vs = res["videos"].values()
    res["segments"] = sum(r["items_in_manifest"] for r in vs)
    res["verdict"] = "PASS" if all(r.get("session_opened") and r["items_listed"] ==
                                   r["items_in_manifest"] and r["frames_failed"] == 0
                                   for r in vs) else "FAIL"
    with open(os.path.join(QDIR, "validation.json"), "w", encoding="utf-8",
              newline="\n") as fh:
        json.dump(res, fh, indent=1)
    print(json.dumps(res, indent=1)[:3000])
    return 0 if res["verdict"] == "PASS" else 1


def cmd_freeze():
    from src.identity_gt.service import IdentityGTService
    m, pinned = load_staged()
    root = os.environ.get("IDENTITY_GT_ROOT") or REAL_GT_ROOT
    print(json.dumps(MF.freeze_manifest(m, IdentityGTService(root=root).root), indent=1,
                     default=str))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("stage", "validate", "freeze", "dry-run"))
    args = ap.parse_args(argv)
    if args.cmd == "dry-run":
        m = build()
        print(json.dumps({"benchmark_version": VERSION, "dry_run": True,
                          "videos": summary(m),
                          "segments_to_label": sum(len(v["items"]) for v in m["videos"])},
                         indent=1))
        return 0
    return {"stage": cmd_stage, "validate": cmd_validate, "freeze": cmd_freeze}[args.cmd]()


if __name__ == "__main__":
    raise SystemExit(main())

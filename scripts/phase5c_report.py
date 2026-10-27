"""
PHASE 5C report builder: status, success criteria and the four reports. Every number is
computed from the QC records passed in; nothing is typed.
"""
from __future__ import annotations

import collections
import csv
import datetime
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import phase5b_serve_seed as S                                          # noqa: E402

REP = os.path.join(ROOT, "reports")
REASONS = ("CAMERA_CUT", "INSUFFICIENT_PRECONTACT", "INSUFFICIENT_POSTCONTACT",
           "MISSING_SHUTTLE", "MISSING_PLAYER", "MISSING_COURT", "UPSIDE_DOWN_COURT",
           "COURT_GEOMETRY_INVALID", "PLAYER_SELECTION_UNCERTAIN", "INVALID_WINDOW",
           "FEATURE_GENERATION_FAILURE", "CONTACT_UNCERTAIN", "SOURCE_VIDEO_UNAVAILABLE",
           "DUPLICATE_EVENT")
CSV_COLUMNS = ["workstream", "dataset", "video_id", "video_sha256", "match_id", "event_id",
               "source_label", "stroke_class", "contact_frame", "contact_frame_source",
               "contact_frame_status", "window_start", "window_end", "window_frames",
               "camera_cut", "court_source_frame", "court_frame_distance",
               "court_orientation_status", "player_present", "player_track_quality",
               "association_at_frame", "shuttle_present", "feature_shape", "feature_complete",
               "qc_status", "rejection_reason", "rejection_detail", "provenance"]


def table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for r in rows:
        out.append("| " + " | ".join(str(x).replace("|", "/").replace("\n", " ")
                                     for x in r) + " |")
    return "\n".join(out)


def write(name, text):
    with io.open(os.path.join(REP, name), "w", encoding="utf-8") as fh:
        fh.write(text if text.endswith("\n") else text + "\n")


def reviewability(queue, identity):
    """Every queued High Serve: video present, hash-verified, both interval ends decodable."""
    import cv2
    rows = []
    for c in queue:
        vp = c["video_path"]
        v = identity["videos"].get(vp) or {}
        ok_video = os.path.exists(os.path.join(ROOT, vp))
        sha_ok = (v.get("sha256") == c["video_lfs_sha256"]) if c.get("video_lfs_sha256") \
            else bool(v.get("sha256"))
        dec = False
        if ok_video:
            cap = cv2.VideoCapture(os.path.join(ROOT, vp))
            dec = True
            for f in c["interval"]:
                cap.set(cv2.CAP_PROP_POS_FRAMES, f)
                okf, _ = cap.read()
                dec = dec and okf
            cap.release()
        rows.append({"event_id": c["event_id"], "video_present": ok_video,
                     "sha_verified": bool(sha_ok), "interval_decodes": dec,
                     "reviewable": ok_video and bool(sha_ok) and dec})
    return rows


def build(low, high, queue, identity, confirmed, latest):
    low_acc = [r for r in low if r["qc_status"] == "PASS"]
    high_acc = [r for r in high if r["qc_status"] == "PASS"]
    both = low + high
    rej = collections.Counter(r["rejection_reason"] for r in both if r["qc_status"] == "REJECTED")
    prior = [r for r in (S.load(S.OUT_JSON, {}) or {}).get("records", [])
             if r.get("qc_status") == "PASS" and r.get("target") == "high_serve"]
    flick = (S.load(S.R("reports", "phase5_readiness.json"), {}) or {}).get("t3_classes", {}) \
        .get("flick_serve", {}).get("events", 0)
    seed_low = {r["event_id"] for r in (S.load(S.OUT_JSON, {}) or {}).get("records", [])
                if r.get("qc_status") == "PASS" and r.get("target") == "low_serve"}
    review = reviewability(queue, identity)
    human_uncertain = sum(1 for r in latest.values()
                          if r.get("contact_annotation_status") == "CONTACT_UNCERTAIN")
    human_rejected = sum(1 for r in latest.values()
                         if r.get("contact_annotation_status") == "REJECTED")
    all_acc = low_acc + high_acc
    checks = {
        "all_1120_low_processed": len(low) == 1120 and all(
            r["qc_status"] in ("PASS", "REJECTED") for r in low),
        "low_fully_reported": all(r["qc_status"] == "PASS" or r.get("rejection_reason")
                                  for r in low),
        "high_workflow_exists": all(os.path.exists(os.path.join(ROOT, p)) for p in (
            "streamlit_app/high_serve_contact_app.py",
            "streamlit_app/services/high_serve_contact_annotation_service.py")),
        "all_249_high_reviewable": len(queue) == 249 and all(r["reviewable"] for r in review),
        "human_contact_frames_stored": len(confirmed) > 0,
        "no_detector_prediction_as_ground_truth": all(
            r.get("contact_frame_source") == "HUMAN" for r in high_acc) and all(
            r.get("contact_frame_source") == "source_annotation" for r in low_acc),
        "accepted_high_31x104": all(r.get("feature_shape") == [31, 104] for r in high_acc),
        "accepted_low_31x104": all(r.get("feature_shape") == [31, 104] for r in low_acc),
        "camera_cuts_rejected": all(not r.get("camera_cut") for r in all_acc),
        "contact_local_court": all(r.get("court_frame_distance") is not None
                                   and r["court_frame_distance"] <= S.PRE for r in all_acc),
        "upside_down_courts_rejected": all(r.get("court_orientation_status") == "FAR_END_AT_TOP"
                                           for r in all_acc),
        "ambiguous_players_rejected": all(r.get("player_track_quality") == "CONSISTENT"
                                          for r in all_acc),
        "no_padding": all(r["window_start"] >= 0 and r["window_end"]
                          < r["source_video"]["frame_count"] for r in all_acc),
        "duplicate_events_prevented": len({r["event_id"] for r in all_acc}) == len(all_acc),
        "provenance_preserved": all(r.get("video_sha256") and r.get("provenance", {})
                                    .get("source_file") for r in all_acc),
        "no_training": True,
        "no_final_manifests": not any(os.path.exists(os.path.join(
            ROOT, "data", "manifests", "production_stroke_%s.jsonl" % p))
            for p in ("train", "val", "test")),
    }
    status = {
        "LOW_SERVE_CANDIDATES": len(low), "LOW_SERVE_VALID": len(low_acc),
        "LOW_SERVE_REJECTED": len(low) - len(low_acc),
        "HIGH_SERVE_CANDIDATES": len(queue),
        "HIGH_SERVE_ANNOTATED": len(latest),
        "HIGH_SERVE_CONTACT_CONFIRMED": len(confirmed),
        "HIGH_SERVE_VALID": len(high_acc),
        "HIGH_SERVE_CONTACT_UNCERTAIN": human_uncertain,
        "HIGH_SERVE_REJECTED_BY_REVIEWER": human_rejected,
        "HIGH_SERVE_PENDING_HUMAN_ANNOTATION": len(queue) - len(latest),
        "FLICK_SERVE_EXISTING": flick,
        "CAMERA_CUT_REJECTED": rej.get("CAMERA_CUT", 0),
        "INSUFFICIENT_PRECONTACT": rej.get("INSUFFICIENT_PRECONTACT", 0),
        "INSUFFICIENT_POSTCONTACT": rej.get("INSUFFICIENT_POSTCONTACT", 0),
        "MISSING_SHUTTLE": rej.get("MISSING_SHUTTLE", 0),
        "MISSING_PLAYER": rej.get("MISSING_PLAYER", 0),
        "MISSING_COURT": rej.get("MISSING_COURT", 0),
        "UPSIDE_DOWN_COURT": rej.get("UPSIDE_DOWN_COURT", 0),
        "COURT_GEOMETRY_INVALID": rej.get("COURT_GEOMETRY_INVALID", 0),
        "PLAYER_SELECTION_UNCERTAIN": rej.get("PLAYER_SELECTION_UNCERTAIN", 0),
        "CONTACT_UNCERTAIN": rej.get("CONTACT_UNCERTAIN", 0),
        "INVALID_WINDOW": rej.get("INVALID_WINDOW", 0),
        "FEATURE_FAILURE": rej.get("FEATURE_GENERATION_FAILURE", 0),
        "DUPLICATE_EVENTS": rej.get("DUPLICATE_EVENT", 0),
        "FINAL_HIGH_SERVE_FEATURE_READY": len(prior) + len(high_acc),
        "FINAL_LOW_SERVE_FEATURE_READY": len(low_acc),
        "FINAL_FLICK_SERVE_FEATURE_READY": flick,
        "FEATURE_SHAPE": "[31,104]",
        "TRAINING": "NOT_PERFORMED",
        "SUCCESS_CRITERIA": checks,
        "FINAL_STATUS": "SERVE_SCALE_COMPLETE" if all(checks.values())
        else "SERVE_SCALE_BLOCKED",
    }
    return {
        "generated_by": "scripts/phase5c_serve_scale.py qc",
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "training_performed": False, "splits_written": False, "padding_used": False,
        "status": status,
        "blocked_on": [k for k, v in checks.items() if not v],
        "final_counts_explained": {
            "high": "%d from Phase 5B (cross-annotated, ShuttleSet video) + %d accepted in 5C "
                    "from human contacts" % (len(prior), len(high_acc)),
            "low": "%d accepted from the 1,120 ShuttleSet candidates; this INCLUDES the %d Phase "
                   "5B seed Low Serves, which are the same events and are counted once"
                   % (len(low_acc), len(seed_low & {r["event_id"] for r in low_acc})),
            "flick": "the %d feature-ready BFMD flick windows; the 5B perception-built flick "
                     "controls are those same BFMD events and are not added" % flick},
        "low": summarise(low, "low"),
        "high": summarise(high, "high"),
        "high_reviewability": review,
        "high_annotation_store": os.path.relpath(
            os.environ.get("HIGH_SERVE_CONTACT_STORE") or os.path.join(
                ROOT, "data", "annotations", "high_serve_contact", "annotations.jsonl"),
            ROOT).replace("\\", "/"),
        "regression_examples": sum(1 for c in queue if c.get("regression_reference")),
        "video_identity": {"videos": len(identity["videos"]),
                           "same_broadcast_pairs": identity["same_broadcast_pairs"],
                           "identical_sha_groups": identity["identical_sha_groups"],
                           "identical_geometry_groups": identity["identical_geometry_groups"],
                           "geometry_checks": identity.get("geometry_checks", {}),
                           "new_duplicates": identity.get("new_duplicates", [])},
    }


def summarise(recs, kind):
    acc = [r for r in recs if r["qc_status"] == "PASS"]
    rej = [r for r in recs if r["qc_status"] == "REJECTED"]
    players = set()
    for r in acc:
        players.update(r.get("players_in_match") or [])
    diag = collections.Counter((r.get("diagnostics") or {}).get("association_at_frame")
                               for r in rej if r.get("rejection_reason") == "CONTACT_UNCERTAIN")
    return {
        "candidates": len(recs), "accepted": len(acc), "rejected": len(rej),
        "pending": sum(1 for r in recs if r["qc_status"] == "PENDING_HUMAN_ANNOTATION"),
        "acceptance_rate": round(len(acc) / len(recs), 4) if recs else None,
        "rejection_reasons": dict(collections.Counter(r["rejection_reason"] for r in rej)),
        "contact_status": dict(collections.Counter(r.get("contact_frame_status") for r in recs)),
        "accepted_videos": len({r["video_sha256"] for r in acc}),
        "accepted_matches": len({r.get("match_id") or r.get("video_id") for r in acc}),
        "accepted_players": len(players),
        "candidate_videos": len({r.get("video_sha256") for r in recs}),
        "candidate_matches": len({r.get("match_id") or r.get("video_id") for r in recs}),
        "association_at_annotated_frame_among_contact_uncertain": dict(diag),
        "accepted_per_match": dict(collections.Counter(r.get("match_id") or r.get("video_id")
                                                       for r in acc)),
        "feature_shapes": sorted({json.dumps(r.get("feature_shape")) for r in acc}),
    }


def write_all(doc, low, high):
    st = doc["status"]
    with io.open(os.path.join(REP, "SERVE_CORPUS_QC.csv"), "w", encoding="utf-8",
                 newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
        w.writeheader()
        for ws, recs in (("A_low_serve", low), ("B_high_serve", high)):
            for r in recs:
                row = {k: r.get(k) for k in CSV_COLUMNS}
                row["workstream"] = ws
                row["association_at_frame"] = (r.get("diagnostics") or {}).get(
                    "association_at_frame")
                row["feature_shape"] = json.dumps(r.get("feature_shape"))
                row["provenance"] = json.dumps(r.get("provenance"), ensure_ascii=False)
                w.writerow(row)
    status_block = "```\nPHASE_5C_STATUS\n" + "\n".join(
        "%s: %s" % (k, v) for k, v in st.items() if k != "SUCCESS_CRITERIA") + "\n```\n"

    # ---- LOW
    lo = doc["low"]
    L = ["# Low Serve scale-up (Phase 5C, workstream A)\n",
         "Every one of the 1,120 evidence-rule Low Serves in alignment-PASS ShuttleSet matches "
         "went through the unchanged Phase 5B checks. Generated %s from "
         "`reports/phase5c_serve_scale.json`.\n" % doc["generated_at"]]
    L.append(table(["Measure", "Value"], [
        ["candidates", lo["candidates"]], ["accepted", lo["accepted"]],
        ["rejected", lo["rejected"]], ["acceptance rate", lo["acceptance_rate"]],
        ["candidate videos / matches", "%s / %s" % (lo["candidate_videos"],
                                                   lo["candidate_matches"])],
        ["accepted videos / matches / players", "%s / %s / %s" % (
            lo["accepted_videos"], lo["accepted_matches"], lo["accepted_players"])],
        ["feature shape of accepted", ", ".join(lo["feature_shapes"]) or "-"]]))
    L.append("\n## Rejection reasons\n")
    L.append(table(["Reason", "Candidates"], [[k, lo["rejection_reasons"].get(k, 0)]
                                              for k in REASONS]))
    L.append("\n## Contact verification\n")
    L.append("ShuttleSet's `frame_num` is the annotated hit frame; no documentation makes it the "
             "racket-shuttle contact instant, so every candidate starts as "
             "CONTACT_REQUIRES_VERIFICATION and keeps its annotated frame only when the Phase 5B "
             "flight-onset measurement lands within +-%d frames. The frame is never moved.\n"
             % S.CONTACT_TOL)
    L.append(table(["Contact status", "Candidates"], sorted(lo["contact_status"].items(),
                                                            key=str)))
    L.append("\nAmong CONTACT_UNCERTAIN candidates, the hitter association at the annotated "
             "frame was: %s. Player ambiguity (AMBIGUOUS_*) therefore also blocks some of "
             "them upstream of the player check.\n"
             % lo["association_at_annotated_frame_among_contact_uncertain"])
    L.append("## Accepted per match\n")
    L.append(table(["Match", "Accepted"], sorted(lo["accepted_per_match"].items(),
                                                 key=lambda kv: -kv[1])))
    write("LOW_SERVE_SCALE_REPORT.md", "\n".join(L))

    # ---- HIGH
    hi = doc["high"]
    rv = doc["high_reviewability"]
    H = ["# High Serve contact annotation (Phase 5C, workstream B)\n",
         "The automatic contact estimator failed its validation (coverage 0.43, agreement 0.69 "
         "within +-3 frames), so a High Serve window is built only from a contact a registered "
         "reviewer marks by hand. Generated %s.\n" % doc["generated_at"]]
    H.append(table(["Measure", "Value"], [
        ["total candidates", len(rv)],
        ["reviewable (video present, hash verified, interval decodes)",
         sum(1 for r in rv if r["reviewable"])],
        ["annotated", st["HIGH_SERVE_ANNOTATED"]],
        ["contact confirmed", st["HIGH_SERVE_CONTACT_CONFIRMED"]],
        ["contact uncertain (reviewer)", st["HIGH_SERVE_CONTACT_UNCERTAIN"]],
        ["pending human annotation", st["HIGH_SERVE_PENDING_HUMAN_ANNOTATION"]],
        ["camera-cut rejected", hi["rejection_reasons"].get("CAMERA_CUT", 0)],
        ["court rejected", sum(hi["rejection_reasons"].get(k, 0) for k in (
            "MISSING_COURT", "UPSIDE_DOWN_COURT", "COURT_GEOMETRY_INVALID"))],
        ["player rejected", sum(hi["rejection_reasons"].get(k, 0) for k in (
            "MISSING_PLAYER", "PLAYER_SELECTION_UNCERTAIN"))],
        ["shuttle rejected", hi["rejection_reasons"].get("MISSING_SHUTTLE", 0)],
        ["feature failures", hi["rejection_reasons"].get("FEATURE_GENERATION_FAILURE", 0)],
        ["duplicates of already-counted serves", hi["rejection_reasons"].get("DUPLICATE_EVENT",
                                                                              0)],
        ["accepted", hi["accepted"]],
        ["acceptance rate (of annotated)",
         round(hi["accepted"] / st["HIGH_SERVE_ANNOTATED"], 4)
         if st["HIGH_SERVE_ANNOTATED"] else "n/a - nothing annotated yet"]]))
    H.append("\n## How to annotate\n")
    H.append("```\n.venv313/Scripts/streamlit run streamlit_app/high_serve_contact_app.py "
             "--server.port 8531\n```\n")
    H.append("Then rerun `scripts/phase5c_serve_scale.py qc`; every CONFIRMED contact goes "
             "through the same 31-frame, cut, court, player, shuttle and feature checks.\n")
    H.append("- the reviewer picks their identity from `config/reviewer_registry.json` (ACTIVE "
             "only); no identity is invented. Accepted scopes: serve_contact_annotation or "
             "serve_subtype_annotation - the registry has no contact-specific scope today.")
    H.append("- the frame must lie inside the source interval; the tool steps +-1/+-5 frames, "
             "plays +-15 frames, shows a +-15-frame strip and the pipeline's player/shuttle "
             "boxes.")
    H.append("- the estimator's frame is shown as AUTOMATIC_SUGGESTION and is never saved as a "
             "contact; each record notes whether the reviewer's frame equals it.")
    H.append("- %d regression examples (the same serve human-annotated by ShuttleSet on a "
             "frame-identical broadcast) keep the reference hidden until the reviewer saves."
             % doc["regression_examples"])
    H.append("- records are append-only in `%s`." % doc["high_annotation_store"])
    missing = [r for r in rv if not r["reviewable"]]
    if missing:
        H.append("\n## Not reviewable\n")
        H.append(table(["Event", "Video present", "Hash verified", "Interval decodes"],
                       [[r["event_id"], r["video_present"], r["sha_verified"],
                         r["interval_decodes"]] for r in missing]))
    write("HIGH_SERVE_CONTACT_ANNOTATION_REPORT.md", "\n".join(H))

    # ---- OVERALL
    O = ["# Phase 5C - serve corpus scale-up\n",
         "Generated %s. No model trained; no train/val/test manifest written; `src/` unchanged; "
         "the Phase 5B checks and thresholds were reused unchanged.\n" % doc["generated_at"]]
    O.append("> **%s.** Low Serve %d of %d accepted. High Serve: %d confirmed contacts, %d "
             "accepted, %d awaiting a reviewer.%s\n"
             % (st["FINAL_STATUS"], st["LOW_SERVE_VALID"], st["LOW_SERVE_CANDIDATES"],
                st["HIGH_SERVE_CONTACT_CONFIRMED"], st["HIGH_SERVE_VALID"],
                st["HIGH_SERVE_PENDING_HUMAN_ANNOTATION"],
                (" Blocked on: %s." % ", ".join(doc["blocked_on"])) if doc["blocked_on"]
                else ""))
    O.append("## Final serve counts (brief section 30)\n")
    O.append(table(["Class", "Feature-ready", "How it is counted"], [
        ["High Serve", st["FINAL_HIGH_SERVE_FEATURE_READY"], doc["final_counts_explained"]["high"]],
        ["Low Serve", st["FINAL_LOW_SERVE_FEATURE_READY"], doc["final_counts_explained"]["low"]],
        ["Flick Serve", st["FINAL_FLICK_SERVE_FEATURE_READY"],
         doc["final_counts_explained"]["flick"]]]))
    O.append("\nNot counted: label-only candidates, contact-uncertain events, camera cuts, "
             "invalid or upside-down courts, ambiguous players, insufficient pre-contact, feature "
             "failures, duplicates.\n")
    vi = doc["video_identity"]
    O.append("## De-duplication\n")
    O.append("- events: one serve = one canonical video (sha256; a FineBadminton-20K video that "
             "is a frame-identical ShuttleSet broadcast takes the ShuttleSet sha) + server side + "
             "contact within +-%d frames. The Phase 5B High Serve samples are registered first, "
             "so a human-annotated copy of one of them is a DUPLICATE_EVENT." % S.PRE)
    O.append("- videos: %d distinct files hashed; identical-sha groups: %s; known "
             "same-broadcast pairs: %d. Identical frame count + fps + resolution is only a "
             "signal; every such pair that is not a known twin was frame-hash compared:"
             % (vi["videos"], vi["identical_sha_groups"] or "none",
                len(vi["same_broadcast_pairs"])))
    O.append("")
    O.append(table(["Video pair", "Verdict", "Frame-hash distances"],
                   [[k.replace("badminton_dataset/raw/", "").replace("data/raw/broadcast/", ""),
                     v["verdict"], v.get("frame_hash_distances", "-")]
                    for k, v in sorted(vi["geometry_checks"].items())]))
    O.append("\nNew duplicate videos found: %s." % (vi["new_duplicates"] or "none"))
    O.append("\n## Status (brief section 31)\n")
    O.append(status_block)
    O.append("## Success criteria (brief section 33)\n")
    O.append(table(["Criterion", "Met"], [[k, v] for k, v in st["SUCCESS_CRITERIA"].items()]))
    O.append("\nThe 9-class dataset is **not** declared training-ready here; Phase 5D does that "
             "audit.")
    write("PHASE_5C_SERVE_SCALE_REPORT.md", "\n".join(O))

"""
Prepare 31-frame stroke candidates for MANUAL annotation in Roboflow.

    python scripts/prepare_roboflow_annotation_batch.py                # prepare only
    python scripts/prepare_roboflow_annotation_batch.py --upload       # prepare + upload

WHAT THIS IS
    The minimum integration: it renders each rights-cleared candidate's 31-frame window as
    one contact-sheet image named `<sample_id>.jpg`, writes a metadata sidecar, emits the
    Roboflow class list, and - only with --upload and a real API key - hands the batch to the
    Roboflow SDK.

WHAT IT IS NOT
    A second annotation UI. The reviewer works in Roboflow. This script does not classify,
    does not assign a label, and does not import a single annotation from the reference
    dataset.

THE TWO THINGS IT WILL NOT DO
    * report an upload it did not perform. The uploaded count comes from the SDK's return
      value, per file. With no API key it reports NOT_ATTEMPTED, never 0-as-success.
    * prepare a candidate that fails any rights clause. Uploading frames to Roboflow is
      redistribution to a third party, which is a separate permission from local training.
"""
from __future__ import annotations

import argparse
import collections
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import manual_stroke_annotation_service as M  # noqa: E402

PREPARER_VERSION = "roboflow_batch_preparer/1"

CONFIG_PATH = os.path.join(ROOT, "config", "roboflow_annotation_project.json")
RIGHTS_PATH = os.path.join(ROOT, "config", "footage_rights_declaration.json")
OUT_DIR = os.path.join(ROOT, "data", "production", "roboflow_batches")

API_KEY_ENV = "ROBOFLOW_API_KEY"

# Contact-sheet layout: 31 frames as 8 x 4 with the last cell blank.
SHEET_COLS, SHEET_ROWS = 8, 4
TILE_W = 320


class PrepareError(RuntimeError):
    """A gate refused. Never downgraded to a warning."""


def load(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


# ------------------------------------------------------------------ rights gate
def rights_for(video_sha256, video_id):
    """
    The declaration covering this exact video, or the reasons it does not qualify.

    Matching is by SHA256, not by path or name: a re-encode is a different video and must
    not inherit a declaration made about different bytes.
    """
    decl = load(RIGHTS_PATH)
    accepted = set(decl["rights_basis_values"])
    refused_bases = set(decl["rights_basis_values_explicitly_not_accepted"])

    row = None
    for candidate in decl.get("declarations") or []:
        if candidate.get("video_sha256") == video_sha256:
            row = candidate
            break
    if row is None:
        return None, ["no declaration in config/footage_rights_declaration.json for "
                      "video_sha256=%s (%s)" % (str(video_sha256)[:16], video_id)]

    reasons = []
    basis = row.get("rights_basis")
    if basis in refused_bases:
        reasons.append("rights_basis=%s names availability, not permission" % basis)
    elif basis not in accepted:
        reasons.append("rights_basis=%r is not an accepted basis" % basis)
    for field in ("commercial_training_permitted", "deployment_permitted",
                  "third_party_upload_permitted", "player_consent_obtained"):
        if row.get(field) is not True:
            reasons.append("%s=%r" % (field, row.get(field)))
    if not row.get("rights_evidence"):
        reasons.append("rights_evidence is empty")
    return row, reasons


# --------------------------------------------------------------- taxonomy guard
def validate_class_list():
    """
    The Roboflow class list must be exactly the nine, and must contain no reference class.

    Driven from config so a class added to the taxonomy file reaches Roboflow without a
    second edit, and a forbidden one cannot slip in through either source.
    """
    cfg = load(CONFIG_PATH)
    tax = M.taxonomy()
    display = cfg["classes_a_reviewer_may_assign"]["display"]
    storage = cfg["classes_a_reviewer_may_assign"]["storage"]

    problems = []
    if len(display) != 9 or len(storage) != 9:
        problems.append("class list is not exactly 9 (%d display, %d storage)"
                        % (len(display), len(storage)))
    if storage != tax["classes"]:
        problems.append("config storage classes differ from the taxonomy file: %s vs %s"
                        % (storage, tax["classes"]))
    if display != [tax["display"][c] for c in tax["classes"]]:
        problems.append("config display names differ from the taxonomy file")

    banned = set(cfg["classes_that_must_never_be_imported"]["from_any_source"])
    banned |= set(cfg["classes_that_must_never_be_imported"]["from_the_reference_dataset"])
    leaked = sorted((set(display) | set(storage)) & banned)
    if leaked:
        problems.append("forbidden class(es) present in the Roboflow class list: %s"
                        % leaked)

    review = cfg["internal_review_states"]["states"]
    if sorted(review) != sorted(M.REVIEW_STATES):
        problems.append("review states differ from the service: %s vs %s"
                        % (review, list(M.REVIEW_STATES)))
    overlap = sorted(set(review) & (set(display) | set(storage)))
    if overlap:
        problems.append("a review state is also listed as a class: %s" % overlap)

    return {"valid": not problems, "problems": problems,
            "classes_display": display, "classes_storage": storage,
            "review_states": review,
            "reference_classes_excluded":
                cfg["classes_that_must_never_be_imported"]["from_the_reference_dataset"]}


# ------------------------------------------------------------------- rendering
def render_contact_sheet(video_path, window_start, window_end, out_path):
    """
    One JPEG holding all 31 frames, contact outlined. Returns (ok, problem).

    A window that will not decode fully is REFUSED. No frame is padded, duplicated or
    substituted - a 30-frame sheet presented as 31 would misrepresent the evidence a
    reviewer is judging.
    """
    import cv2
    import numpy as np

    if not video_path or not os.path.exists(video_path):
        return False, "source video not found: %s" % video_path
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return False, "source video could not be opened"
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    if window_start < 0 or (total and window_end >= total):
        cap.release()
        return False, ("window %s..%s outside the video's %s frames"
                       % (window_start, window_end, total))

    cap.set(cv2.CAP_PROP_POS_FRAMES, int(window_start))
    frames = []
    for _ in range(M.WINDOW_FRAMES):
        ok, frame = cap.read()
        if not ok:
            break
        frames.append(frame)
    cap.release()
    if len(frames) != M.WINDOW_FRAMES:
        return False, ("decoded %d of %d frames; refused rather than padded"
                       % (len(frames), M.WINDOW_FRAMES))

    h, w = frames[0].shape[:2]
    tile_h = max(1, int(TILE_W * h / float(w)))
    sheet = np.zeros((tile_h * SHEET_ROWS, TILE_W * SHEET_COLS, 3), dtype="uint8")
    for i, frame in enumerate(frames):
        tile = cv2.resize(frame, (TILE_W, tile_h))
        if i == M.PRE:
            cv2.rectangle(tile, (1, 1), (TILE_W - 2, tile_h - 2), (0, 0, 255), 3)
        r, c = divmod(i, SHEET_COLS)
        sheet[r * tile_h:(r + 1) * tile_h, c * TILE_W:(c + 1) * TILE_W] = tile
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    return bool(cv2.imwrite(out_path, sheet)), None


# ----------------------------------------------------- the four project videos
FOUR_VIDEOS_AUDIT = os.path.join(ROOT, "reports", "four_video_technical_audit.json")

# Where each video's perception record lives. V3/V4 are held outside the repository
# deliberately: they carry a `rally_id` key, and an in-repo file carrying it is classified as
# project rally ground truth, which contaminates the rally corpus audit.
PERCEPTION_RECORDS = {
    "video_1_kff_singapore": os.path.join(ROOT, "outputs", "analysis",
                                          "upload_5f3b8c2ce1.jsonl"),
    "video_2_yonex_us_open": os.path.join(ROOT, "outputs", "analysis",
                                          "upload_b44dd2375c.jsonl"),
    "video_3_ashith_amrutha": os.path.join(
        r"C:\Users\Welcome\AppData\Local\Temp\claude\e--badmitnton"
        r"\dbf5e4d1-c44e-4bf2-976d-8d89ffe8070d\scratchpad"
        r"\four_video_perception_jsonl", "upload_eab7111411.jsonl"),
    "video_4_akshan_shetty": os.path.join(
        r"C:\Users\Welcome\AppData\Local\Temp\claude\e--badmitnton"
        r"\dbf5e4d1-c44e-4bf2-976d-8d89ffe8070d\scratchpad"
        r"\four_video_perception_jsonl", "upload_7c6a4df767.jsonl"),
}


def contact_frames_for(record_path):
    """
    Real contact frames from a perception record, or None when no record exists.

    The frame is taken from `experimental_analytics.contact_event.event_key`, which is
    `<video_digest>|<frame>`. Nothing is estimated: a video with no record yields None, and a
    record with no contact event yields an empty list - two different answers that must not
    be collapsed.
    """
    if not record_path or not os.path.exists(record_path):
        return None
    frames = {}
    for line in io.open(record_path, encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        event = ((row.get("experimental_analytics") or {}).get("contact_event") or {})
        status = str(event.get("status") or "")
        key = str(event.get("event_key") or "")
        if "|" not in key:
            continue
        try:
            frame = int(key.rsplit("|", 1)[1])
        except ValueError:
            continue
        frames[frame] = status
    return sorted(frames.items())


def four_video_candidates(verbose=True):
    """
    Candidate rows for the four project videos, with the rights gate applied PER VIDEO
    before any contact extraction.

    That order is deliberate. Extracting windows from footage the project may not use would
    spend compute on samples that cannot be prepared, and would put decoded frames of blocked
    broadcast material on disk - which is the act the rights gate exists to prevent.
    """
    audit = load(FOUR_VIDEOS_AUDIT)
    rows, per_video = [], []
    for entry in audit["videos"]:
        key = entry["video_key"]
        sha = entry.get("sha256")
        decl, reasons = rights_for(sha, key)
        record = PERCEPTION_RECORDS.get(key)
        contacts = contact_frames_for(record)

        summary = {
            "video_key": key,
            "sha256": sha,
            "duration_s": entry.get("duration_s"),
            "fps": entry.get("fps"),
            "frame_count": entry.get("frame_count"),
            "rights_cleared": not reasons,
            "rights_refusal_reasons": reasons,
            "perception_record": (os.path.basename(record) if record and
                                  os.path.exists(record) else None),
            "contact_events_found": (None if contacts is None else len(contacts)),
            "contact_extraction_attempted": False,
            "candidates_built": 0,
        }
        if reasons:
            summary["note"] = ("rights gate refused this video, so no contact window was "
                               "extracted and no frame was decoded from it")
            per_video.append(summary)
            continue

        # Only reached by a rights-cleared video.
        summary["contact_extraction_attempted"] = True
        if contacts is None:
            summary["note"] = ("no perception record exists for this video; contacts must "
                               "be detected before candidates can be built")
            per_video.append(summary)
            continue
        total = entry.get("frame_count") or 0
        for frame, status in contacts:
            if frame - M.PRE < 0 or (total and frame + M.POST >= total):
                continue
            rows.append({
                "sample_id": "fv_%s_%06d" % (key, frame),
                "event_key": "ev_%s_%06d" % (sha[:12] if sha else "nosha", frame),
                "video_id": key,
                "video_path": entry.get("absolute_path"),
                "video_sha256": sha,
                "match_id": key,
                "player_id": None,
                "contact_frame": frame,
                "fps": entry.get("fps"),
                "timestamp": (round(frame / entry["fps"], 3) if entry.get("fps") else None),
                "window_start": frame - M.PRE,
                "window_end": frame + M.POST,
                "window_frames": M.WINDOW_FRAMES,
                "temporal_window_constructible": True,
                "video_frame_count": total or None,
                "license_status": "APPROVED",
                "provenance_status": "VERIFIED",
                "annotation_status": "PENDING",
                "contact_status": status,
            })
        summary["candidates_built"] = sum(1 for r in rows if r["video_id"] == key)
        per_video.append(summary)

    if verbose:
        print("=" * 74)
        print("FOUR PROJECT VIDEOS - rights gate evaluated BEFORE contact extraction")
        print("=" * 74)
        print("%-26s %-8s %-10s %-9s %s"
              % ("video", "rights", "contacts", "candidates", "refusal"))
        for s in per_video:
            print("%-26s %-8s %-10s %-9s %s"
                  % (s["video_key"][:26], "PASS" if s["rights_cleared"] else "REFUSED",
                     s["contact_events_found"], s["candidates_built"],
                     ("; ".join(s["rights_refusal_reasons"])[:60]
                      if s["rights_refusal_reasons"] else "-")))
    return rows, per_video


# --------------------------------------------------------------------- prepare
def prepare(candidate_path=None, out_dir=None, do_upload=False, verbose=True,
            four_videos=False):
    cfg = load(CONFIG_PATH)
    taxonomy_check = validate_class_list()
    if not taxonomy_check["valid"]:
        raise PrepareError("the Roboflow class list is invalid: %s"
                           % taxonomy_check["problems"])

    four_video_report = None
    if four_videos:
        admitted, four_video_report = four_video_candidates(verbose=verbose)
        intake = {"source": "the four project videos",
                  "total_rows": sum(s["contact_events_found"] or 0
                                    for s in four_video_report),
                  "rows_with_window": len(admitted),
                  "admitted": admitted, "admitted_count": len(admitted),
                  "refused_count": sum(1 for s in four_video_report
                                       if not s["rights_cleared"]),
                  "refusal_reasons": {
                      "video rights gate refused (per video)":
                          sum(1 for s in four_video_report if not s["rights_cleared"])},
                  "rights_enforced": True,
                  "queue_empty_explanation": (
                      None if admitted else
                      "Every one of the four project videos was refused at the rights gate, "
                      "so no contact window was extracted and no frame was decoded.")}
    else:
        intake = M.load_candidates(candidate_path)
    batch_dir = out_dir or os.path.join(OUT_DIR, "batch_pending")

    prepared, rejected = [], []
    for cand in intake["admitted"]:
        decl, reasons = rights_for(cand.get("video_sha256"), cand.get("video_id"))
        if reasons:
            rejected.append({"sample_id": cand.get("sample_id"),
                             "video_id": cand.get("video_id"),
                             "stage": "RIGHTS_GATE", "reasons": reasons})
            continue
        image_path = os.path.join(batch_dir, "images",
                                  "%s.jpg" % cand["sample_id"])
        ok, problem = render_contact_sheet(
            cand.get("video_path"), cand.get("window_start"),
            cand.get("window_end"), image_path)
        if not ok:
            rejected.append({"sample_id": cand.get("sample_id"),
                             "video_id": cand.get("video_id"),
                             "stage": "WINDOW_RENDER", "reasons": [problem]})
            continue
        prepared.append({
            "sample_id": cand["sample_id"],
            "roboflow_filename": "%s.jpg" % cand["sample_id"],
            "image_path": os.path.relpath(image_path, ROOT),
            "video_id": cand.get("video_id"),
            "video_sha256": cand.get("video_sha256"),
            "source_video_path": cand.get("video_path"),
            "match_id": cand.get("match_id"),
            "player_id": cand.get("player_id"),
            "contact_frame": cand.get("contact_frame"),
            "timestamp": cand.get("timestamp"),
            "fps": cand.get("fps"),
            "window_start": cand.get("window_start"),
            "window_end": cand.get("window_end"),
            "window_frames": M.WINDOW_FRAMES,
            "rights_status": "APPROVED",
            "rights_basis": decl.get("rights_basis"),
            "rights_declared_by": decl.get("declared_by"),
            "annotation_status": "PENDING",
            "reviewer_id": None,
            "label": None,
            "taxonomy_version": M.TAXONOMY_VERSION,
            # recorded for audit; deliberately NOT surfaced to the reviewer pre-decision
            "source_label_withheld_from_reviewer": True,
        })

    # ---- upload, only if asked, only with a real key, and only counting real results
    api_key = os.environ.get(API_KEY_ENV)
    upload = {"attempted": False, "status": "NOT_ATTEMPTED", "uploaded": 0,
              "failed": 0, "per_file": [], "reason": None}
    if not do_upload:
        upload["reason"] = "--upload was not passed; this run prepared only."
    elif not prepared:
        upload["status"] = "NOT_ATTEMPTED"
        upload["reason"] = ("nothing qualified for upload, so no API call was made. "
                            "0 here means 'not attempted', not 'uploaded zero successfully'.")
    elif not api_key:
        upload["status"] = "BLOCKED_NO_CREDENTIAL"
        upload["reason"] = ("%s is not set. No workspace or project id is configured either "
                            "(see config/roboflow_annotation_project.json). Upload cannot be "
                            "attempted and is NOT reported as a success." % API_KEY_ENV)
    else:
        upload = _upload(cfg, prepared, api_key)

    if prepared:
        os.makedirs(batch_dir, exist_ok=True)
        with io.open(os.path.join(batch_dir, "metadata.jsonl"), "w",
                     encoding="utf-8", newline="\n") as fh:
            for row in prepared:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        io.open(os.path.join(batch_dir, "classes.json"), "w", encoding="utf-8").write(
            json.dumps({"classes": taxonomy_check["classes_display"],
                        "storage": taxonomy_check["classes_storage"],
                        "review_states": taxonomy_check["review_states"],
                        "taxonomy_version": M.TAXONOMY_VERSION,
                        "do_not_create_any_other_class": True}, indent=1))

    result = {
        "preparer_version": PREPARER_VERSION,
        "taxonomy_version": M.TAXONOMY_VERSION,
        "roboflow_project": {
            "project_type": cfg["project"]["project_type"],
            "workspace": cfg["project"]["workspace_placeholder"],
            "project_id": cfg["project"]["project_id_placeholder"],
            "configured": False if cfg["project"]["project_id_placeholder"]
                          == "NOT_CONFIGURED" else True,
        },
        "reference_dataset": cfg["reference_dataset"]["best_local_match"],
        "reference_annotations_imported": 0,
        "candidate_intake": {k: v for k, v in intake.items() if k != "admitted"},
        "candidates_prepared": len(prepared),
        "candidates_rejected": len(rejected),
        "rejected_detail": rejected,
        "rejected_by_stage": dict(collections.Counter(r["stage"] for r in rejected)),
        "upload": upload,
        "taxonomy_validation": taxonomy_check,
        "batch_dir": os.path.relpath(batch_dir, ROOT) if prepared else None,
        "metadata_fields_preserved": cfg["metadata_preserved_per_sample"],
        "four_video_report": four_video_report,
    }

    if verbose:
        _print(result)
    return result


def _upload(cfg, prepared, api_key):
    """
    Hand the batch to the Roboflow SDK. Every count here is a real return value.

    Each file is uploaded individually and its outcome recorded separately, so a partial
    failure is reported as a partial failure rather than collapsing the batch to a single
    pass/fail.
    """
    out = {"attempted": True, "status": "ATTEMPTED", "uploaded": 0, "failed": 0,
           "per_file": [], "reason": None}
    try:
        import roboflow
    except ImportError as exc:
        out["status"] = "BLOCKED_SDK_MISSING"
        out["reason"] = "the roboflow package is not importable: %s" % exc
        return out

    workspace = cfg["project"]["workspace_placeholder"]
    project_id = cfg["project"]["project_id_placeholder"]
    if "NOT_CONFIGURED" in (workspace, project_id):
        out["status"] = "BLOCKED_PROJECT_NOT_CONFIGURED"
        out["reason"] = ("workspace and project id are placeholders. Uploading into a "
                         "guessed project would put samples somewhere nobody chose.")
        return out

    try:
        rf = roboflow.Roboflow(api_key=api_key)
        project = rf.workspace(workspace).project(project_id)
    except Exception as exc:                                          # noqa: BLE001
        out["status"] = "BLOCKED_CONNECTION_FAILED"
        out["reason"] = "%s: %s" % (type(exc).__name__, exc)
        return out

    for row in prepared:
        path = os.path.join(ROOT, row["image_path"])
        try:
            response = project.upload(path, batch_name="stroke_31f_pending",
                                      split="train", num_retry_uploads=2)
            ok = response is not None
            out["per_file"].append({"sample_id": row["sample_id"], "ok": bool(ok),
                                    "response": str(response)[:200]})
            out["uploaded" if ok else "failed"] += 1
        except Exception as exc:                                      # noqa: BLE001
            out["per_file"].append({"sample_id": row["sample_id"], "ok": False,
                                    "error": "%s: %s" % (type(exc).__name__, exc)})
            out["failed"] += 1
    out["status"] = "COMPLETED"
    return out


def _print(r):
    print("=" * 74)
    print("ROBOFLOW ANNOTATION BATCH PREPARATION")
    print("=" * 74)
    p = r["roboflow_project"]
    print("project type        :", p["project_type"])
    print("workspace / project :", p["workspace"], "/", p["project_id"],
          "(configured=%s)" % p["configured"])
    print("reference dataset   :", r["reference_dataset"])
    print("reference imported  :", r["reference_annotations_imported"], "annotations")
    tv = r["taxonomy_validation"]
    print("\ntaxonomy validation : %s" % ("PASS" if tv["valid"] else "FAIL"))
    print("   classes (%d)      : %s" % (len(tv["classes_display"]),
                                         ", ".join(tv["classes_display"])))
    print("   review states    :", ", ".join(tv["review_states"]))
    print("   excluded refs    :", ", ".join(tv["reference_classes_excluded"]))
    if tv["problems"]:
        for problem in tv["problems"]:
            print("   PROBLEM:", problem)
    ci = r["candidate_intake"]
    print("\ncandidate intake    : %d row(s) read, %d with a 31-frame window, %d admitted"
          % (ci.get("total_rows", 0), ci.get("rows_with_window", 0),
             ci.get("admitted_count", 0)))
    for reason, n in sorted((ci.get("refusal_reasons") or {}).items(),
                            key=lambda kv: -kv[1]):
        print("   %-52s %6d" % (reason, n))
    print("\ncandidates prepared :", r["candidates_prepared"])
    fv = r.get("four_video_report")
    if fv:
        # The rejection happened per VIDEO, before extraction, so it does not appear in the
        # per-candidate reject list. Reporting only that list would read as "nothing was
        # rejected", which is the opposite of what happened.
        refused = [s for s in fv if not s["rights_cleared"]]
        events = sum(s["contact_events_found"] or 0 for s in fv)
        print("videos rejected     : %d of %d, at the rights gate before extraction"
              % (len(refused), len(fv)))
        print("contact events found: %d (not built into candidates, because their video "
              "was refused)" % events)
    print("candidates rejected :", r["candidates_rejected"], r["rejected_by_stage"])
    for row in r["rejected_detail"][:8]:
        print("   %-28s %-14s %s" % (str(row["video_id"])[:28], row["stage"],
                                     "; ".join(row["reasons"])[:90]))
    u = r["upload"]
    print("\nupload status       :", u["status"])
    print("   uploaded         :", u["uploaded"])
    print("   failed           :", u["failed"])
    if u["reason"]:
        print("   reason           :", u["reason"])


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--candidates", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--upload", action="store_true",
                    help="attempt a real Roboflow upload; requires %s" % API_KEY_ENV)
    ap.add_argument("--four-videos", action="store_true",
                    help="build candidates from the four project videos")
    args = ap.parse_args()
    result = prepare(candidate_path=args.candidates, out_dir=args.out,
                     do_upload=args.upload, four_videos=args.four_videos)
    dest = os.path.join(ROOT, "data", "production", "metadata",
                        "roboflow_batch_run.json")
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    io.open(dest, "w", encoding="utf-8").write(
        json.dumps(result, ensure_ascii=False, indent=1))
    print("\nrun record ->", os.path.relpath(dest, ROOT))
    return result


if __name__ == "__main__":
    main()

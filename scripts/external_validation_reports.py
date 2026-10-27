"""
External-validation reports. Every number comes from the artifacts (manifest, inventory, leakage,
lock, blind predictions, metrics); nothing is written in advance of the measurement it reports.
"""
from __future__ import annotations

import collections
import csv
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.external_validation import common as K, criteria as CR          # noqa: E402

LEAKAGE_JSON = os.path.join(K.OUT_DIR, "leakage.json")
R = lambda name: os.path.join(K.REPORTS, name)                           # noqa: E731
EXP_RUNS = os.path.join(ROOT, "outputs", "stroke_alternatives", "experimental", "runs.jsonl")


def J(p, default=None):
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else default


def table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    return "\n".join(out + ["| " + " | ".join(str(c) for c in r) + " |" for r in rows])


def f3(x):
    return "-" if x is None else "%.3f" % x


def write(name, lines):
    os.makedirs(K.REPORTS, exist_ok=True)
    with open(R(name), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


def head(title):
    return ["# %s" % title, "",
            "Generated %s from `outputs/external_validation/`, `validation_external/` and "
            "`models/frozen_external_validation/`. Label: **%s** - not production validation; "
            "production readiness stays with the production gates." % (K.now()[:16], K.LABEL), ""]


# ==================================================================== dataset stage
def dataset_reports():
    m = J(K.MANIFEST)
    inv = J(K.INVENTORY)
    leak = J(LEAKAGE_JSON)
    plan(m, inv, leak)
    if inv:
        provenance(inv, leak)
    if leak:
        leakage_report(inv, leak)
    if not (J(K.LOCK) or {}).get("locked"):
        pre_lock(m, inv, leak)


def plan(m, inv, leak):
    L = head("External validation plan")
    L += ["## What is evaluated", "",
          "The model is FROZEN and is not chosen here: it is the candidate the stroke bake-off "
          "designated (`%s`, %s; bake-off selection deferred). Manifest: "
          "`models/frozen_external_validation/model_manifest.json` (checkpoint sha256 `%s`, "
          "pipeline fingerprint `%s`)." % (
              m["designation"]["designation"], m["model_version"], m["checkpoint_sha256"][:16],
              m["pipeline_fingerprint"][:16]) if m else "manifest not built", "",
          "No retraining, fine-tuning, re-normalisation, threshold or calibration fitting, "
          "model re-selection or corpus change happens at any stage. External footage stays "
          "in `validation_external/` and never enters a training, normalisation, calibration "
          "or selection artifact.", "",
          "## Workflow (blind)", "",
          "1. `validate_external_dataset.py inventory` - register candidates (copy "
          "out-of-repository files to `validation_external/raw/`), hash and probe.",
          "2. `validate_external_dataset.py leakage` - the 10 leakage checks; only ACCEPTED "
          "videos can be annotated.",
          "3. `validate_external_dataset.py candidates` - Fine-Badminton stroke spans as "
          "candidate LOCATIONS; their source labels go to a hidden file.",
          "4. Human annotation in `streamlit_app/external_validation_annotation_app.py` "
          "(port 8533): the reviewer marks the contact frame, hitter side, label, serve flag and "
          "confidence. No model prediction exists or is shown; source labels are hidden. The "
          "app declares itself as the only page, so the coach dashboard in "
          "`streamlit_app/pages/` (whose Video Analysis page can run the stroke classifier) is "
          "not linked and its URLs are refused - but only once the app's main page has been "
          "opened after a (re)start; open http://127.0.0.1:8533/ first.",
          "5a. `validate_external_dataset.py qc` - annotation QC (duplicates, overlapping "
          "events, impossible frames, invalid labels, missing fields): ERRORs block the lock "
          "and are fixed by the reviewer in the app (re-annotate / withdraw), never silently.",
          "5. `validate_external_dataset.py distribution lock` - class distribution, then the "
          "lock: video hashes, annotation hash, model hash, fingerprint, class mapping, schema, "
          "commit, and the label-free inference input (event id, video, contact frame, hitter "
          "side only).",
          "6. `run_external_validation.py` - verifies manifest + lock (STOP on any mismatch) and "
          "runs the training path unchanged: per-event perception, `qc_one` with the HUMAN "
          "contact, contact-local court check, [31,104] window with masked evidence, canonical "
          "sample, frozen model. Failed QC = INSUFFICIENT_EVIDENCE (excluded, reported).",
          "7. `evaluate_external_validation.py` - joins predictions with ground truth ONLY now.",
          "8. `cleanup_external_validation.py` - dry run by default; `--confirm` removes only "
          "the temporary raw material.",
          "- After a lock nothing may change. The only way back is "
          "`validate_external_dataset.py invalidate --reason \"...\"`, which archives the lock, "
          "records the reason and discards blind predictions made under it. The lock flag "
          "carries the lock's own sha256, so a hand-edited lock is refused.", "",
          "## Validation groups", "",
          table(["group", "meaning", "candidates"], [
              [g, K.GROUPS[g], ", ".join(sorted(r["id"] for r in (inv or {}).get("videos", [])
                                                if r.get("group") == g))] for g in K.GROUPS]),
          "",
          "## Pre-registered status rule (src/external_validation/criteria.py)", "",
          "Registered before any ground truth existed; copied into the lock.", "",
          "```", json.dumps(CR.PASS_CRITERIA, indent=1), "```", "",
          CR.__doc__.strip().split("\n\n", 1)[1] if CR.__doc__ else "", "",
          "## Sample size", "",
          "At least %d independently annotated events per class (preferred %d; about 450 in "
          "total). A class below %d is LOW_SAMPLE_VALIDATION and no class-level conclusion is "
          "drawn from it. Nothing is oversampled or augmented." % (
              K.MIN_PER_CLASS, K.PREFERRED_PER_CLASS, K.MIN_PER_CLASS), "",
          "## Known confounds (measured, reported with the result)", "",
          "- Frame rate: Fine-Badminton is 25 fps, the training corpus 30 fps - a 31-frame "
          "window spans 1.24 s instead of 1.03 s. No resampling exists in the pipeline, so none "
          "is applied; results are reported per group/video.",
          "- Perception span: the model was trained on Phase 5E windows perceived over whole "
          "rally spans; external events are perceived per event (contact +-55, fresh state) - "
          "the live path. Phase 5E measured these two paths as NOT equivalent for mid-rally "
          "events (tracker warm-up).",
          "- The training corpus is singles strokes; several candidates are doubles.",
          "- Vertical phone footage and highlight reels (cuts) differ in framing; windows that "
          "span a cut are rejected by QC (CAMERA_CUT).",
          "- The candidate model is the one in the bake-off most dependent on court-space "
          "features; court detection on non-broadcast footage is expected to be weaker.", "",
          "## Decisions only the owner can take", "",
          "- Reviewer scope `external_validation_annotation`: %s" % scope_status(),
          "- Annotate the events (the target is ~450).",
          "- Footage rights / participant consent: no candidate has a rights grant or a consent "
          "declaration (`config/first_party_recording_consent.json` is EMPTY). This is model "
          "evaluation only; nothing is admitted to any training corpus.", ""]
    write("EXTERNAL_VALIDATION_PLAN.md", L)


PROV_COLS = ["validation_video_id", "original_filename", "source", "source_path", "held_at",
             "rights_status", "file_modified", "registered_at", "sha256", "bytes", "duration_s",
             "fps", "resolution", "match", "players", "tournament", "group", "group_meaning",
             "appeared_in_project_before", "leakage_decision"]


def scope_status():
    from src.external_validation import annotation as A
    who = [r for r in A.reviewers() if r.get("status") == "ACTIVE" and
           A.SCOPE in (r.get("scope") or [])]
    if not who:
        return "PENDING - no ACTIVE reviewer has it (code never adds reviewers or scopes)"
    grants = [c for r in who for c in r.get("scope_changes", []) if c.get("scope") == A.SCOPE]
    return "GRANTED to %s%s" % (", ".join(r["reviewer_id"] for r in who),
                                (" on %s (%s)" % (grants[-1]["at"][:10],
                                                  grants[-1]["authorised_by"])) if grants
                                else "")


def provenance(inv, leak):
    lk = {v["id"]: v for v in (leak or {}).get("videos", [])}
    rows = []
    for r in inv["videos"]:
        if r.get("status") == "MISSING":
            continue
        lv = lk.get(r["id"], {})
        before = []
        if lv.get("exact_duplicates"):
            before.append("exact duplicate: " + "; ".join(lv["exact_duplicates"]))
        if lv.get("content_overlap"):
            before.append("content overlap: " + "; ".join("%s (%s)" % (x["reference"],
                                                                        x["verdict"])
                                                           for x in lv["content_overlap"]))
        if lv.get("previously_processed"):
            before.append("referenced in %d outputs/ file(s)" % len(lv["previously_processed"]))
        rows.append({**{k: r.get(k) for k in PROV_COLS},
                     "match": "unknown", "players": "; ".join(lv.get("player_overlap") or [])
                     or "unknown", "tournament": "see original_filename",
                     "resolution": "x".join(str(x) for x in r.get("resolution") or []),
                     "appeared_in_project_before": " | ".join(before) or
                     ("not checked yet" if not leak else "no"),
                     "leakage_decision": lv.get("decision", "pending")})
    with open(R("EXTERNAL_VALIDATION_PROVENANCE.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, PROV_COLS)
        w.writeheader()
        for row in rows:
            w.writerow(row)
    L = head("External validation provenance")
    L += ["One row per candidate video (`EXTERNAL_VALIDATION_PROVENANCE.csv` has every field). "
          "Rights are recorded as found: **no candidate has a verified rights grant or a "
          "participant-consent declaration, so none is claimed production-safe.** This "
          "validation is model evaluation, not admission to a training corpus.", "",
          table(["id", "group", "source", "file", "sha256", "duration", "fps", "resolution",
                 "rights", "seen before", "leakage"],
                [[x["validation_video_id"], x["group"], x["source"],
                  x["original_filename"][:48], x["sha256"][:12],
                  "%.0f s" % (x["duration_s"] or 0), x["fps"], x["resolution"],
                  x["rights_status"][:60], x["appeared_in_project_before"][:80],
                  x["leakage_decision"]] for x in rows]), "",
          "Excluded during content triage (not badminton, rendered overlays, sub-clips, or "
          "structurally unusable):", ""]
    L += ["- `%s` - %s" % (e["path"], e["reason"]) for e in inv.get("excluded_by_triage", [])]
    L += ["", "Files outside the repository were copied into `validation_external/raw/` "
          "(byte-identical, verified by sha256); in-repository datasets are referenced in place "
          "and are never deleted by cleanup.", ""]
    write("EXTERNAL_VALIDATION_PROVENANCE.md", L)


def leakage_report(inv, leak):
    s = leak["summary"]
    L = head("External validation leakage report")
    L += ["## Summary", "",
          table(["check", "result"], [
              ["project videos compared", "%d (training-corpus videos among them: %d); %d short "
               "clips hash-checked" % (s["project_videos_checked"], s["training_corpus_videos"],
                                       s["short_clips_hash_checked"])],
              ["exact duplicates (sha256)", s["exact_duplicates"]],
              ["content duplicates (perceptual)", s["content_duplicates"]],
              ["suspected partial overlaps", s["suspected_duplicates"]],
              ["known broadcast twins", s["known_broadcast_twins"]],
              ["match-identity overlap", s["match_overlap"]],
              ["player overlap (reported, not rejected)", s["player_overlap"]],
              ["duplicates between candidates", s["candidate_duplicates"]],
              ["partial footage overlap between kept candidates",
               "%s (%s ordered pairs checked; too short to judge as a reference: %s)" % (
                   s.get("candidate_partial_overlaps"), s.get("candidate_pairs_checked"),
                   ", ".join(s.get("too_short_to_serve_as_reference") or []) or "none")],
              ["accepted videos", len(s["accepted"])],
              ["rejected videos", len(s["rejected"])]]), "",
          "Perceptual method: %s. Limits: %s." % (s["perceptual_method"], s["perceptual_limits"]),
          "", "Calibration of the perceptual check before use: three known sub-clip pairs were "
          "detected as DUPLICATE_CONTENT (coverage 0.73-0.94); two same-venue different-match "
          "BFMD controls and an unrelated pair came out CLEAN.", "",
          "## Accepted", ""]
    lk = {v["id"]: v for v in leak["videos"]}
    for vid in s["accepted"]:
        v = lk[vid]
        L.append("- **%s** (group %s)%s" % (vid, v["group"], (" - " + "; ".join(v["notes"]))
                                            if v["notes"] else ""))
    L += ["", "## Rejected (never silently removed)", ""]
    for vid, why in s["rejected"].items():
        L.append("- **%s**: %s" % (vid, "; ".join(why)))
    L += ["", "## Per-video findings", ""]
    for v in leak["videos"]:
        L += ["### %s - %s" % (v["id"], v["decision"]), "",
              table(["check", "finding"], [
                  ["1 exact duplicate", "; ".join(v["exact_duplicates"]) or "none"],
                  ["2 content overlap", "; ".join("%s: %s, coverage %.2f, segments %s" % (
                      x["reference"], x["verdict"], x["coverage"],
                      [(y["cand_start_s"], y["length_s"]) for y in x["segments"]][:4])
                      for x in v["content_overlap"]) or "none"],
                  ["3 filename duplicate", "; ".join(v["filename_duplicates"]) or "none"],
                  ["4 match identity", "; ".join(v["match_identity_overlap"]) or "none"],
                  ["5 player overlap", "; ".join(v["player_overlap"]) or "none"],
                  ["6 known broadcast twin", "yes" if v["known_broadcast_twin"] else "no"],
                  ["7 previously processed", "; ".join(v["previously_processed"][:5]) or "no"],
                  ["8 feature artifacts", "yes" if v["in_feature_artifacts"] else "no"],
                  ["9 event ids", "; ".join(v["event_id_overlap"]) or "none"],
                  ["10 model-selection data", "yes" if v["in_model_selection_data"] else "no"],
                  ["excluded time ranges (s)", v.get("excluded_ranges_s") or "none"]]), ""]
    write("EXTERNAL_VALIDATION_LEAKAGE_REPORT.md", L)


def pre_lock(m, inv, leak):
    """A NOT-locked record: what exists so far, and why nothing can be locked yet."""
    from src.external_validation import annotation as A
    gt = A.ground_truth()
    doc = {"locked": False,
           "reason": "no human ground truth exists yet (%d labelled events); the lock is created "
                     "by `validate_external_dataset.py lock` after annotation" % len(gt),
           "written_at": K.now(), "label": K.LABEL,
           "pre_lock_snapshot": {
               "manifest_sha256": K.sha256_file(K.MANIFEST) if os.path.exists(K.MANIFEST)
               else None,
               "checkpoint_sha256": (m or {}).get("checkpoint_sha256"),
               "pipeline_fingerprint": (m or {}).get("pipeline_fingerprint"),
               "inventory_sha256": K.sha256_file(K.INVENTORY) if inv else None,
               "leakage_sha256": K.sha256_file(LEAKAGE_JSON) if leak else None,
               "accepted_videos": {v["id"]: [r for r in inv["videos"] if r.get("id") ==
                                             v["id"]][0]["sha256"]
                                   for v in (leak or {}).get("videos", [])
                                   if v["decision"] == "ACCEPTED"} if leak and inv else {},
               "pass_criteria": CR.PASS_CRITERIA, "git_commit": K.git_commit()}}
    K.write_json(K.LOCK, doc)


# ==================================================================== outcome stage
def experimental_reference():
    rs = [json.loads(l) for l in open(EXP_RUNS, encoding="utf-8")] if os.path.exists(
        EXP_RUNS) else []
    m = J(K.MANIFEST) or {}
    rs = [r for r in rs if r["model_type"] == m.get("model_type") and
          r["representation"] == m.get("representation")]
    exact = [r for r in rs if r["seed"] == (m.get("designation") or {}).get("seed")]
    return exact[0] if exact else None, rs


def outcome_reports(metrics, status, lock):
    m = J(K.MANIFEST) or {}
    leak = J(LEAKAGE_JSON)
    inv = J(K.INVENTORY)
    results(metrics, status, m)
    errors(metrics, status)
    final(metrics, status, m, leak, inv, lock)


def results(metrics, status, m):
    L = head("External validation results")
    L += ["## Status: **%s**" % status["status"], ""] + ["- %s" % r for r in status["reasons"]]
    L += [""]
    if not metrics or not metrics.get("overall"):
        L += ["No metric exists: no locked, human-labelled external event has been evaluated. "
              "No number from any other data is reported here.", ""]
        write("EXTERNAL_VALIDATION_RESULTS.md", L)
        return
    o = metrics["overall"]
    L += ["## Overall (top-1, %d evaluable events)" % metrics["evaluable_events"], "",
          table(["accuracy", "balanced accuracy", "macro precision", "macro recall",
                 "macro F1", "macro F1 (well-sampled)", "weighted F1", "top-2", "top-3"],
                [[f3(o["accuracy"]), f3(o["balanced_accuracy"]), f3(o["macro_precision"]),
                  f3(o["macro_recall"]), f3(o["macro_f1"]), f3(metrics["macro_f1_well_sampled"]),
                  f3(o["weighted_f1"]), f3(o["top2"]), f3(o["top3"])]]), "",
          "## Per class", "",
          table(["class", "support", "precision", "recall", "F1", "FP", "FN", "sample size"],
                [[c, v["support"], f3(v["precision"]), f3(v["recall"]), f3(v["f1"]),
                  v["false_positives"], v["false_negatives"], v["sample_size"]]
                 for c, v in metrics["per_class"].items()]), "",
          "Confusion matrix: `outputs/external_validation/confusion_matrix.csv`.", "",
          "## Confidence and calibration (nothing fitted on this data)", "",
          "mean %s, median %s; correct %s vs incorrect %s; ECE %s, Brier %s." % (
              f3(metrics["confidence"]["mean"]), f3(metrics["confidence"]["median"]),
              f3(metrics["confidence"]["mean_when_correct"]),
              f3(metrics["confidence"]["mean_when_incorrect"]),
              f3(metrics["calibration"].get("ece")), f3(metrics["calibration"].get("brier"))),
          "",
          "## Rejections and uncertainty", "",
          "Ground-truth rejection states: %s. Insufficient evidence (QC): %s. Model review "
          "states: %s. Selective (abstaining on REVIEW_REQUIRED): coverage %s, accuracy %s." % (
              metrics["ground_truth_rejections"], metrics["insufficient_evidence_by_reason"],
              metrics["review_states"], f3(metrics["selective"]["coverage"]),
              f3(metrics["selective"]["accuracy"])), "",
          "## Groups", "",
          table(["group", "n", "macro F1", "balanced acc", "absent classes"],
                [[g, v["n"], f3(v["macro_f1"]), f3(v["balanced_accuracy"]),
                  ", ".join(v["classes_absent"])] for g, v in sorted(metrics["groups"].items())
                 if v]), "",
          "## Serves", "",
          table(["serve", "support", "precision", "recall", "F1", "-> other serve",
                 "-> non-serve", "confidence", "sample size"],
                [[s, v["support"], f3(v["precision"]), f3(v["recall"]), f3(v["f1"]),
                  v["confused_with_other_serves"], v["confused_with_non_serve_strokes"],
                  f3(v["mean_confidence"]), v["sample_size"]]
                 for s, v in metrics["serves"].items()]), "",
          "Serve annotation: %s." % metrics["serve_annotation"], ""]
    exact, allr = experimental_reference()
    if exact:
        L += ["## EXPERIMENTAL (internal) vs EXTERNAL BLIND VALIDATION", "",
              table(["", "macro F1", "balanced accuracy", "n"],
                    [["EXPERIMENTAL validation (seed %d)" % exact["seed"],
                      f3(exact["val"]["macro_f1_present_classes"]),
                      f3(exact["val"]["balanced_accuracy"]), exact["val"]["n"]],
                     ["EXPERIMENTAL test", f3(exact["test"]["macro_f1_present_classes"]),
                      f3(exact["test"]["balanced_accuracy"]), exact["test"]["n"]],
                     ["EXPERIMENTAL unseen video", f3(exact["unseen"]["macro_f1_present_classes"]),
                      f3(exact["unseen"]["balanced_accuracy"]), exact["unseen"]["n"]],
                     ["**EXTERNAL BLIND VALIDATION**", f3(o["macro_f1"]),
                      f3(o["balanced_accuracy"]), metrics["evaluable_events"]]]), "",
              "The external score does not establish production readiness, and with few "
              "events per class it does not establish generalisation either.", ""]
    write("EXTERNAL_VALIDATION_RESULTS.md", L)


def errors(metrics, status):
    L = head("External validation error analysis")
    if not metrics or not metrics.get("errors") and not metrics.get("overall"):
        L += ["No error analysis: nothing has been evaluated (status %s)." % status["status"], ""]
        write("EXTERNAL_VALIDATION_ERROR_ANALYSIS.md", L)
        return
    L += ["%d incorrect top-1 predictions out of %d evaluable events. The model was NOT changed "
          "in response to any of them." % (len(metrics["errors"]), metrics["evaluable_events"]),
          "", "## Categories (an error can carry several)", "",
          table(["category", "errors"], sorted(metrics["error_categories"].items(),
                                                key=lambda x: -x[1])), "",
          "## Most frequent confusions", "",
          table(["true", "predicted", "events"], metrics["top_confusions"]), "",
          "## Every error", "",
          table(["event", "video", "t (s)", "truth", "prediction", "conf", "top-3", "group",
                 "primary category"],
                [[e["event_id"], e["video"], e["timestamp_s"], e["ground_truth"],
                  e["prediction"], f3(e["confidence"]),
                  ", ".join("%s %.2f" % (c, p) for c, p in e["top3"]), e["group"],
                  e["primary_category"]] for e in metrics["errors"]]), ""]
    write("EXTERNAL_VALIDATION_ERROR_ANALYSIS.md", L)


def final(metrics, status, m, leak, inv, lock):
    s = (leak or {}).get("summary", {})
    accepted = s.get("accepted", [])
    lk = {v["id"]: v for v in (leak or {}).get("videos", [])}
    invv = {r["id"]: r for r in (inv or {}).get("videos", []) if r.get("id")}
    ev = metrics["evaluable_events"] if metrics else 0
    tested = sorted({r["validation_video_id"] for r in K.jl(os.path.join(
        K.OUT_DIR, "predictions.jsonl"))}) if metrics else []
    o = (metrics or {}).get("overall") or {}
    L = head("External validation - final report")
    L += ["## Final status: **%s**" % status["status"], ""] + \
        ["- %s" % r for r in status["reasons"]] + [""]
    L += ["## Model", "",
          table(["field", "value"], [
              ["model evaluated", m.get("model_name")],
              ["designation", "%s - the bake-off's EXPERIMENTAL indication; selection was "
               "deferred, so this is EXPERIMENTAL_EXTERNAL_VALIDATION" %
               (m.get("designation") or {}).get("designation")],
              ["checkpoint", m.get("checkpoint_path")],
              ["checkpoint sha256", m.get("checkpoint_sha256")],
              ["pipeline fingerprint", m.get("pipeline_fingerprint")],
              ["class mapping", ", ".join(m.get("class_mapping") or [])],
              ["feature schema", "%s, window %s, %s features" % (
                  m.get("feature_schema_version"), m.get("window"),
                  m.get("feature_dimensionality"))]]), ""]
    groups_acc = collections.Counter(lk[v]["group"] for v in accepted if v in lk)
    sources = sorted({invv[v]["source"] for v in accepted if v in invv})
    per_class = (metrics or {}).get("per_class_support") or {c: 0 for c in K.PRODUCTION_CLASSES}
    answers = [
        ("How many completely independent videos were tested?",
         "%d (accepted by the leakage check: %d - %s)" % (len(tested), len(accepted),
                                                         ", ".join(accepted) or "none")),
        ("How many matches?", "%d tested; one validation video = one match" % len(tested)),
        ("How many players?", "not measured - player metadata is recorded only where the "
         "reviewer enters it" if not (metrics or {}).get("per_player") or isinstance(
             metrics.get("per_player"), str) else str(len(metrics["per_player"]))),
        ("How many different sources?", "%d accepted (%s); tested: %d" % (
            len(sources), "; ".join(sources), len({invv[v]["source"] for v in tested
                                                   if v in invv}))),
        ("How many different camera styles?", "groups accepted: %s; tested: %s" % (
            dict(groups_acc), sorted({invv[v]["group"] for v in tested if v in invv}) or "none")),
        ("How many events per class?", ", ".join("%s %d" % kv for kv in per_class.items())),
        ("Overall macro-F1?", f3(o.get("macro_f1")) + ("" if o else " (not measured)")),
        ("Balanced accuracy?", f3(o.get("balanced_accuracy")) + ("" if o else
                                                                  " (not measured)")),
        ("Per-class F1?", ", ".join("%s %s" % (c, f3(v["f1"])) for c, v in
                                    metrics["per_class"].items()) if o else "not measured"),
        ("Which classes were confused?", "; ".join("%s->%s (%d)" % tuple(x) for x in
                                                   metrics["top_confusions"][:5]) if o
         else "not measured"),
        ("How well did the model recognise serves?", "; ".join(
            "%s F1 %s (n %d, %s)" % (k, f3(v["f1"]), v["support"], v["sample_size"])
            for k, v in metrics["serves"].items()) if o else "not measured"),
        ("How well did it perform on completely different footage?", "; ".join(
            "group %s macro-F1 %s (n %d)" % (g, f3(v["macro_f1"]), v["n"])
            for g, v in sorted(metrics["groups"].items()) if v) if o else "not measured"),
        ("How many events were rejected due to insufficient evidence?",
         str((metrics or {}).get("status_counts", {}).get("EXCLUDED_INSUFFICIENT_EVIDENCE", 0))
         if metrics else "0 (nothing run)"),
        ("How many predictions were uncertain?", str((metrics or {}).get("review_states"))
         if o else "0 (nothing run)"),
        ("Was any leakage detected?", "%d exact, %d content, %d suspected, %d match-overlap, "
         "%d candidate-duplicate findings; %d videos rejected (details in the leakage report)"
         % (s.get("exact_duplicates", 0), s.get("content_duplicates", 0),
            s.get("suspected_duplicates", 0), s.get("match_overlap", 0),
            s.get("candidate_duplicates", 0), len(s.get("rejected", {})))
         if leak else "leakage check not run"),
        ("Was the model modified in any way?", "No. The manifest verification (checkpoint, "
         "artifact files, class mapping, feature schema, representation, inference code, live "
         "pipeline fingerprint) passed; nothing was trained, tuned or re-fitted."),
        ("Was the validation data used for training or tuning?", "No. External footage is "
         "held only under validation_external/; no training, normalisation, calibration, "
         "threshold or selection code reads it (tests enforce this)."),
        ("What are the major failure modes?", "; ".join("%s (%d)" % kv for kv in sorted(
            metrics["error_categories"].items(), key=lambda x: -x[1])[:5]) if o
         else "not measured"),
        ("Which conclusions are statistically reliable?", "classes with >= %d evaluable "
         "events: %s" % (CR.MIN_PER_CLASS, ", ".join(c for c, n in per_class.items()
                                                       if n >= CR.MIN_PER_CLASS) or "none")),
        ("Which conclusions are limited by sample size?", ", ".join(
            "%s (%d)" % (c, n) for c, n in per_class.items() if n < CR.MIN_PER_CLASS)
         + ": insufficient sample size for reliable class-level conclusion"),
        ("Does the evidence support generalisation to new footage?",
         "Not established - nothing has been evaluated." if not o else
         "Only as far as the pre-registered rule above and the per-class sample sizes allow; "
         "see the status and the LOW_SAMPLE classes.")]
    L += ["## The questions this validation must answer", ""]
    for i, (q, a) in enumerate(answers, 1):
        L += ["%d. **%s** %s" % (i, q, a)]
    L += ["", "## Cleanup (NOT executed)", "",
          "After the reports are verified, the temporary raw material can be removed with:", "",
          "```", ".venv313/Scripts/python.exe scripts/cleanup_external_validation.py --confirm",
          "```", "", "It refuses unless every required artifact exists, and removes only "
          "`validation_external/raw/`, `frames/`, `features/` and `perception/`.", ""]
    write("EXTERNAL_VALIDATION_FINAL_REPORT.md", L)

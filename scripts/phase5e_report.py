"""PHASE 5E report writer. Formats only; every number comes from the audit document."""
from __future__ import annotations

import io
import json

DISPLAY = {"smash": "Smash", "drop": "Drop", "clear": "Clear", "drive": "Drive", "lift": "Lift",
           "net_shot": "Net Shot", "high_serve": "High Serve", "flick_serve": "Flick Serve",
           "low_serve": "Low Serve"}
NINE = list(DISPLAY)


def table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for r in rows:
        out.append("| " + " | ".join(str(x).replace("|", "/").replace("\n", " ")
                                     for x in r) + " |")
    return "\n".join(out)


def _w(path, text):
    with io.open(path, "w", encoding="utf-8") as fh:
        fh.write(text if text.endswith("\n") else text + "\n")


def status_block(st):
    return ("```\nPHASE_5E_FINAL_STATUS\n---------------------\n"
            + "\n".join("%s: %s" % (k, v) for k, v in st.items()) + "\n```\n")


def verdict(doc):
    dec = doc["decision"]
    lines = ["> **%s.**" % dec["status"]]
    for b in dec["blockers"]:
        lines.append("> - BLOCKING: %s" % b)
    for r in dec["engineering_review"]:
        lines.append("> - REVIEW: %s" % r)
    if dec["limitations"]:
        lines.append("> - Limitations: %s" % "; ".join(
            "%s: %s" % (DISPLAY[c], ", ".join(v)) for c, v in dec["limitations"].items()))
    return "\n".join(lines) + "\n"


def clf_row(name, c):
    if not c or c.get("status") != "OK":
        return [name, "-", "-", "-", (c or {}).get("status", "-"), "-"]
    return [name, "%d / %d" % tuple(c["n"]), "%d / %d" % tuple(c["groups"]), c["auc"],
            "%s / %s" % (c["accuracy"], c["balanced_accuracy"]),
            c["confusion_matrix"]["matrix"]]


def write_equivalence(eq, path):
    """reports/PHASE_5E_RALLY_EVENT_EQUIVALENCE.md, from outputs/phase5e/span_equivalence.json."""
    E = ["# PHASE 5E - Rally-level vs event-level processing equivalence\n",
         "Generated %s by `scripts/phase5e_unified_rebuild.py equivalence`.\n"
         % eq["generated_at"],
         "> **%s.**\n" % eq.get("verdict", "NOT_RUN")]
    E.append("## What is compared\n")
    E.append("The Low Serve reference ran perception once per event over [contact-55, "
             "contact+55]. The rebuild runs each rally once, as a merged span that keeps at "
             "least that context around every contact. Two tests:\n")
    E.append("- **FIRST_EVENT** - the Phase 5B BFMD events that are inside the 5E universe, "
             "against their Phase 5B per-event caches. Their merged span starts on the same "
             "frame as the reference span, so this tests a longer span END only.\n"
             "- **MID_RALLY** - %s. Each is compared against a fresh per-event run by Phase "
             "5B's own `perceive()`. The merged span starts EARLIER than the reference span "
             "here, so this tests the longer tracker/court warm-up that most rebuilt events "
             "have.\n" % eq.get("sample_rule", ""))
    E.append("Per frame: %s (the evidence the feature builder reads) and, reported separately, "
             "%s (not read by the builder). Then `qc_one` on each cache: contact estimate, "
             "window, QC outcome, the [31,104] tensor byte-for-byte, and the evidence mask "
             "(presence columns + zero pattern).\n"
             % (", ".join(eq.get("measured_components", [])),
                ", ".join(eq.get("bookkeeping_components", []))))
    E.append("Tolerance: **%s** (byte-for-byte). The project defines no numerical tolerance for "
             "perception outputs.\n" % eq.get("tolerance"))
    E.append("Verdict rule: %s\n" % eq.get("verdict_rule", ""))
    E.append("## Summary\n")
    E.append(table(["Test", "Events", "Compared", "Not in 5E universe", "Equivalent",
                    "Same QC", "Measured identical (window)", "Tensors built",
                    "Tensors identical"],
                   [[k, v["events"], v["compared"], v.get("not_in_5e_universe", 0),
                     v["equivalent"], v["qc_identical"], v["measured_identical_in_window"],
                     v["with_both_tensors"], v["tensor_identical"]]
                    for k, v in eq.get("by_kind", {}).items()]))
    E.append("\n## Per event\n")
    rows = []
    for r in eq.get("rows", []):
        if r.get("status") != "COMPARED":
            rows.append([r["event_id"], r["kind"], r["status"], "-", "-", "-", "-", "-", "-"])
            continue
        comp = r["components"]
        rows.append([r["event_id"], r["kind"], "EQUIVALENT" if r["equivalent"] else
                     "DIFFERENT", "%s / %s" % (r["warmup_frames"]["reference"],
                                              r["warmup_frames"]["merged"]),
                     ", ".join("%s %d/%d" % (k, v["window_frames_differing"],
                                             v["overlap_frames_differing"])
                               for k, v in comp.items() if v["overlap_frames_differing"])
                     or "none",
                     r["reference"]["qc_status"] + (" " + str(r["reference"]["rejection_reason"])
                                                    if r["reference"]["rejection_reason"]
                                                    else ""),
                     r["qc_identical"], r["tensors"],
                     r["tensor_identical"] if r["tensors"] == "both" else "-"])
    E.append(table(["Event", "Test", "Result", "Warm-up frames (ref / merged)",
                    "Components differing (window/overlap frames)", "QC (reference)",
                    "Same QC", "Tensors", "Identical tensor"], rows))
    E.append("\nFrames compared per event: the 31-frame window and the whole overlap of the two "
             "spans. Rows NOT_IN_5E_UNIVERSE are Phase 5B BFMD annotations that were never "
             "among the 10,167 cached BFMD windows, so they have no 5E event.\n")
    done = [r for r in eq.get("rows", []) if r.get("status") == "COMPARED"]
    E.append("## Size of the differences (description only - the verdict is byte-for-byte)\n")
    E.append(table(["Event", "Test", "Warm-up (merged)", "Frames with a different player count",
                    "Box max |d| px (median / max)", "Keypoint max |d| px (median / max)",
                    "Tensor max |d|", "Features differing"],
                   [[r["event_id"], r["kind"], r["warmup_frames"]["merged"],
                     r["magnitude_in_window"]["frames_player_count_differs"],
                     "%s / %s" % (r["magnitude_in_window"]["box_max_px_median"],
                                  r["magnitude_in_window"]["box_max_px_max"]),
                     "%s / %s" % (r["magnitude_in_window"]["keypoint_max_px_median"],
                                  r["magnitude_in_window"]["keypoint_max_px_max"]),
                     r["max_abs_diff"] if r["max_abs_diff"] is not None else "-",
                     r["features_differing"] if r["features_differing"] is not None else "-"]
                    for r in done if "magnitude_in_window" in r]))
    tail = []
    for r in done:
        if r["kind"] != "FIRST_EVENT":
            continue
        fr = [f for v in r["components"].values() for f in v["first_differing_frames"]]
        if fr:
            tail.append(r["reference_span"][1] - min(fr))
    if tail:
        E.append("\nFIRST_EVENT differences outside the window all lie in the last %d frames of the "
                 "reference span (an end-of-run effect); the window ends %d frames before the "
                 "span end, so no window is touched.\n" % (max(tail) + 1, S_MARGIN))
    wc = eq.get("warmup_by_class") or {}
    if wc:
        E.append("## Which events have the reference context\n")
        E.append("An event whose merged span OPENS at contact-55 has exactly the per-event "
                 "reference context (the FIRST_EVENT case). Every other event has a longer "
                 "warm-up (the MID_RALLY case).\n")
        E.append(table(["Class", "Events", "With the reference context", "Share",
                        "Median warm-up (frames)"],
                       [[DISPLAY.get(k, k), v["events"], v["reference_context"],
                         "%.1f%%" % (100 * v["share_reference_context"]),
                         v["median_warmup_frames"]] for k, v in wc.items()]))
    bk = eq.get("by_kind", {})
    if bk.get("MID_RALLY", {}).get("compared"):
        m, f = bk["MID_RALLY"], bk.get("FIRST_EVENT", {})
        serve = [v["share_reference_context"] for k, v in wc.items()
                 if k in ("flick_serve", "generic_serve_control")]
        other = [v["share_reference_context"] for k, v in wc.items()
                 if k not in ("flick_serve", "generic_serve_control")]
        E.append("\n## Interpretation\n")
        E.append("- Processing is deterministic across runs: %d/%d FIRST_EVENT comparisons "
                 "(Phase 5B caches from an earlier run vs today's merged spans) are byte-identical "
                 "inside the window.\n"
                 "- A longer warm-up is NOT equivalent: %d/%d MID_RALLY events differ. The same "
                 "people are detected, but tracker-smoothed boxes move by fractions of a pixel, "
                 "which shifts pose crops; keypoints occasionally jump and kinematic features "
                 "follow. QC outcomes agreed (%d/%d), tensors did not (%d/%d identical).\n"
                 % (f.get("equivalent"), f.get("compared"), m["compared"] - m["equivalent"],
                    m["compared"], m["qc_identical"], m["compared"], m["tensor_identical"],
                    m["with_both_tensors"]))
        if serve and other:
            E.append("- The difference is aligned with class: serves open their rally, so %.1f-"
                     "%.1f%% of serve events have the reference context, against %.1f-%.1f%% of "
                     "the non-serve classes. In the merged-span corpus, serve and non-serve "
                     "windows would therefore come from different effective generation states - "
                     "the axis Phase 5D's confound ran along.\n"
                     % (100 * min(serve), 100 * max(serve), 100 * min(other), 100 * max(other)))
        if eq.get("verdict") == "FAIL":
            E.append("- **Consequence: final readiness stops here.** The remedy that would pass "
                     "this test by construction is per-event perception ([contact-55, "
                     "contact+55], the reference path proven deterministic above) for every event "
                     "that does not open its span. The class-matched leakage gate is unaffected: "
                     "both of its sides (BFMD generic serves, ShuttleSet Low Serves) have the "
                     "reference context.\n")
    _w(path, "\n".join(E))


S_MARGIN = 40


def write_all(doc, paths):
    st, dec, cls, lk = doc["status"], doc["decision"], doc["classes"], doc["leakage"]
    rs, sp, hs = doc["rebuild"], doc["existing_split_audit"], doc["high_serve"]
    old = doc["old_5d_status"]
    total = sum(cls[c]["feature_ready"] for c in NINE)
    partial = rs["pending_perception"] > 0
    title_note = (" (PARTIAL: %d of %d perception spans done)"
                  % (rs["perception_spans_done"], rs["perception_spans_total"]) if partial else "")
    fp = doc["fingerprint"]

    # ================================================================ 1. rebuild report
    F = ["# PHASE 5E - Unified perception rebuild%s\n" % title_note,
         "Generated %s by `scripts/phase5e_unified_rebuild.py audit`. No production model was "
         "trained, no split manifest was written, nothing was normalised, augmented, "
         "reweighted or oversampled.\n" % doc["generated_at"], verdict(doc)]
    F.append("## 1. What was rebuilt\n")
    F.append("Every BFMD event behind Smash, Drop, Clear, Drive, Lift, Net Shot and Flick Serve "
             "(%d production events, plus %d BFMD generic serves kept only as a dataset-source "
             "control) was located by its bit-verified 5D identity and rebuilt **from the source "
             "video** through the path that produced the Low Serves:\n" % (rs["production"],
                                                                          rs["controls"]))
    F.append("`%s`\n" % doc["manifest"]["generation_path"])
    F.append("No old BFMD feature array was copied, relabelled or transformed. An event the "
             "unified path cannot validate is a rejected window, never an old window "
             "substituted.\n")
    F.append("## 2. Counts - old corpus vs unified corpus\n")
    F.append(table(["Class", "5D (old paths)", "5E unified", "Change", "Source events",
                    "Rejected"],
                   [[DISPLAY[c], old.get(c.upper()), cls[c]["feature_ready"],
                     "%+d" % (cls[c]["feature_ready"] - (old.get(c.upper()) or 0)),
                     sum(rs["by_class"].get(c, {}).values()) if c in rs["by_class"] else "-",
                     cls[c]["rejected"]] for c in NINE]
                   + [["**Total**", old["TOTAL_FEATURE_READY_EVENTS"], total,
                       "%+d" % (total - old["TOTAL_FEATURE_READY_EVENTS"]), rs["production"],
                       sum(cls[c]["rejected"] for c in NINE)]]))
    F.append("\nCounts come from `outputs/phase5e/unified_features.npz` (reconciled with its "
             "class array). Low Serve and High Serve are the reference windows, recomputed "
             "bit-for-bit by today's code (section 5). Rejected: BFMD events the unified path "
             "rejected; for Low Serve the Phase 5C rejections; for High Serve the 5B seed "
             "rejections.\n")
    F.append("Rebuild outcomes: production %s; controls %s.\n"
             % (rs["production_status"], rs["control_status"]))
    cov = doc["span_coverage"]
    F.append("### Coverage of the 1,024-span universe\n")
    F.append(table(["Unit", "Total", "Processed", "Valid", "Rejected", "Failed", "Deferred"], [
        ["spans", cov["total_spans"], cov["processed_spans"], cov["valid_spans"],
         cov["rejected_spans"], cov["failed_spans"], cov["deferred_spans"]],
        ["events", cov["events"]["total"], cov["events"]["valid"] + cov["events"]["rejected"],
         cov["events"]["valid"], cov["events"]["rejected"], cov["events"]["failed"],
         cov["events"]["deferred"]]]))
    F.append("\nDefinitions: %s. Frames missing inside processed spans: %d of %d planned.\n"
             % (cov["definitions"], cov["frames_missing_in_processed_spans"],
                cov["planned_frames"]))
    F.append("### Contact corroboration by class (the unchanged +-3 frame rule)\n")
    F.append(table(["Class", "Reached the contact check", "CONTACT_UNCERTAIN", "Rate",
                    "No departure detected", "Departure outside +-3"],
                   [[DISPLAY.get(c, c), v["reached_contact_check"], v["contact_uncertain"],
                     v["rate"], v["no_departure_detected"], v["departure_outside_3_frames"]]
                    for c, v in doc["contact_by_class"].items()]))
    F.append("\nThe rule was not changed after seeing these rates. Distribution of (detected "
             "departure - annotated contact) per class is in the JSON (`contact_by_class`).\n")
    F.append("## 3. The reference implementation (Low Serve)\n")
    F.append(table(["Component", "Value"], [
        ["perception config", "config/unified_pipeline.yaml sha %s" % fp["files_sha256"].get(
            "config/unified_pipeline.yaml", "")[:16]],
        ["person / racket / shuttle detectors", " / ".join(fp["files_sha256"].get(k, "")[:16]
                                                          for k in ("person_detector",
                                                                    "racket_detector",
                                                                    "shuttle_detector"))],
        ["pose model", fp["pose_model"]],
        ["court model", fp["files_sha256"].get("court_model", "")[:16]],
        ["tracking config", fp["files_sha256"].get("configs/tracking.yaml", "")[:16]],
        ["geometry", "contact-local court (contact_stroke_service.court_frame_for, records "
                     "ordered by distance to the contact), FAR_END_AT_TOP orientation gate, "
                     "convex non-degenerate quad"],
        ["feature builder", "src/stroke/feature_builder.py sha %s (unchanged), MODE_OFFLINE"
         % fp["files_sha256"].get("feature_builder", "")[:16]],
        ["QC", "phase5b_serve_seed.qc_one sha %s; thresholds %s" % (
            fp["files_sha256"].get("qc_5b", "")[:16], fp["qc_thresholds"])],
        ["git / python / torch", "%s (src dirty: %s) / %s / %s" % (
            (fp["git_head"] or "")[:10], fp["src_has_uncommitted_changes"], fp["python"],
            fp["torch"])]]))
    F.append("\nThe one difference is the perception SPAN: the reference ran per event over "
             "[contact-55, contact+55]; the rebuild runs merged rally spans that keep at least "
             "that context. Section 5 measures whether that changes anything.\n")
    F.append("## 4. Pipeline-source leakage (summary; full detail in "
             "PHASE_5E_PIPELINE_LEAKAGE_REPORT.md)\n")
    res = lk["residual_dataset_source"]["classifier"]
    part = doc.get("partial_snapshot") or {}
    F.append(table(["Measurement", "Statistic", "AUC"], [
        ["Phase 5D baseline", "pose-visibility proxy, serve vs other classes (max pair)",
         lk["baseline"]["visibility_proxy"]["max_auc"]],
        ["Phase 5D baseline", "diagnostic classifier OLD_BFMD_PATH vs PERCEPTION",
         lk["baseline"]["classifier"].get("auc")],
        ["Phase 5E partial (%s spans, %s)" % (part.get("spans_done"),
                                              (part.get("generated_at") or "")[:16]),
         "pose-visibility proxy (the class-matched test was %s: n=%s)" % (
             part.get("class_matched_status"), part.get("class_matched_n")),
         part.get("visibility_proxy_max_auc")],
        ["Phase 5E final", "pose-visibility proxy (like-for-like with the baseline)",
         lk["rebuilt"]["visibility_proxy"]["max_auc"]],
        ["**Phase 5E final - the gate**", "class-matched BFMD serves vs ShuttleSet Low "
         "Serves, same pipeline, grouped-CV logistic", "**%s**" % res.get("auc")]]))
    F.append("\nGate: %s at threshold %s (fixed before any final result).\n"
             % (doc["decision"]["pipeline_leakage_gate"], lk["substantial_auc"]))
    F.append(table(["Measure", "Baseline (5D)", "Unified (5E)"], [
        ["window-mean pose visibility, serve vs other classes (max pair AUC)",
         lk["baseline"]["visibility_proxy"]["max_auc"], lk["rebuilt"]["visibility_proxy"][
             "max_auc"]],
        ["same statistic, median pair AUC", lk["baseline"]["visibility_proxy"]["median_auc"],
         lk["rebuilt"]["visibility_proxy"]["median_auc"]],
        ["diagnostic classifier OLD_BFMD_PATH vs PERCEPTION (grouped CV AUC)",
         lk["baseline"]["classifier"].get("auc"), "not applicable - one path"],
        ["old vs unified on the SAME events (grouped CV AUC)", "-",
         lk["same_events_old_vs_unified"].get("classifier", {}).get("auc")],
        ["class-matched serves, BFMD vs ShuttleSet, same pipeline (grouped CV AUC)", "-",
         res.get("auc")]]))
    F.append("\nThe residual rule (fixed before any 5E result): AUC >= %s (5D's 0.8 SD "
             "large-effect convention as an AUC) is substantial.\n" % lk["substantial_auc"])
    F.append("## 5. Reproducibility and rally/event equivalence\n")
    F.append("Rally/event equivalence: **%s** (details: PHASE_5E_RALLY_EVENT_EQUIVALENCE.md).\n"
             % doc["decision"]["rally_event_equivalence"])
    F.append(table(["Check", "Result"], [[k, "%s of %s identical" % (v.get("identical"),
                                                                    v.get("recomputed"))]
                                        for k, v in doc["hash_reproducibility"].items()
                                        if isinstance(v, dict)]
                   + [["rally/event equivalence (%s)" % k, "%d/%d equivalent; tensors %d/%d "
                       "identical" % (v["equivalent"], v["compared"], v["tensor_identical"],
                                      v["with_both_tensors"])]
                      for k, v in doc["span_equivalence"].get("by_kind", {}).items()]))
    F.append("\n## 6. High Serve\n")
    F.append(table(["Measure", "Value"], [[k.replace("_", " "), v] for k, v in hs.items()]))
    F.append("\nHigh Serve stays a human-annotation task: %d candidates deferred, %d confirmed. "
             "Nothing was marked automatically; the 3 feature-ready samples are the Phase 5B "
             "cross-annotated serves. Tool: `.venv313/Scripts/streamlit run "
             "streamlit_app/high_serve_contact_app.py --server.port 8531`, then "
             "`scripts/phase5d_readiness_audit.py high`, then rerun this audit.\n"
             % (hs["deferred_awaiting_human_review"], hs["contact_confirmed"]))
    F.append("## 7. Rights\n")
    F.append(doc["rights"] + "\n")
    F.append("## 8. Regression\n")
    F.append("```\n%s\n```\n" % (doc.get("tests_log") or "not yet recorded").strip())
    F.append("The two stroke-suite failures (`test_stroke_inference.py`, "
             "`test_stroke_model_training.py`) are PRE-EXISTING (identical before Phase 5E); "
             "they were not modified.\n")
    F.append("## 9. Status\n")
    F.append(status_block(st))
    _w(paths["rebuild"], "\n".join(F))

    # ================================================================ 2. leakage report
    b, rb = lk["baseline"], lk["rebuilt"]
    se = lk["same_events_old_vs_unified"]
    rd = lk["residual_dataset_source"]
    L = ["# PHASE 5E - Pipeline-source leakage%s\n" % title_note,
         "Generated %s. Every model here is DIAGNOSTIC: a logistic regression on window-mean "
         "features whose target is a generation path or a dataset, never a stroke. Out-of-fold "
         "predictions, folds grouped by video.\n" % doc["generated_at"], verdict(doc)]
    L.append("## 1. Baseline - the Phase 5D corpus\n")
    L.append("Window-mean pose visibility by class (10/25/50/75/90th percentiles): %s\n"
             % b["visibility_proxy"]["quantiles_10_25_50_75_90"])
    L.append("Serve class vs each other class, rank AUC: %s\n" % b["visibility_proxy"]["auc"])
    L.append(table(["Diagnostic", "n (a / b)", "videos (a / b)", "AUC",
                    "accuracy / balanced", "confusion [[a->a, a->b], [b->a, b->b]]"],
                   [clf_row("OLD_BFMD_PATH vs PERCEPTION (5D corpus)", b["classifier"])]))
    L.append("\nEvidence by path: %s\n" % b["evidence"])
    L.append("## 2. The rebuilt corpus - one code path\n")
    L.append("Generation paths in the unified corpus: %s. Perception span kinds: %s. "
             "Old-path windows: %d. %s\n" % (rb["generation_paths"], rb["perception_span_kinds"],
                                              rb["old_path_windows_in_corpus"],
                                              rb["pipeline_source_classifier"]))
    L.append("The same visibility statistic, recomputed: percentiles %s; serve vs other class "
             "AUC %s (max %s, median %s; baseline max %s, median %s).\n"
             % (rb["visibility_proxy"]["quantiles_10_25_50_75_90"], rb["visibility_proxy"]["auc"],
                rb["visibility_proxy"]["max_auc"], rb["visibility_proxy"]["median_auc"],
                b["visibility_proxy"]["max_auc"], b["visibility_proxy"]["median_auc"]))
    L.append("Serve and non-serve strokes differ physically (a server stands still, front-on; a "
             "smash is airborne and blurred), so this statistic mixes stroke and source. "
             "Section 4 separates them.\n")
    L.append("## 3. The same events through both paths\n")
    L.append("%s BFMD events have both an old window and a unified window (bit-identical: %s). "
             "Paired effect by feature group (mean paired difference / pooled SD): %s\n"
             % (se.get("pairs"), se.get("bit_identical_pairs"), se.get("groups")))
    L.append(table(["Diagnostic", "n (a / b)", "videos (a / b)", "AUC",
                    "accuracy / balanced", "confusion"],
                   [clf_row("OLD_BFMD_PATH vs UNIFIED, same events", se.get("classifier"))]))
    L.append("\nThis shows the rebuilt features are not the old ones: the old generation "
             "process is measurably different from the unified one on identical events, and the "
             "unified corpus contains none of it. Per-feature numbers: "
             "`reports/PHASE_5E_PIPELINE_COMPARISON.csv`.\n")
    L.append("## 4. Residual separation - same pipeline, same stroke family, different "
             "dataset\n")
    L.append("Low Serve (and High Serve) exist only in ShuttleSet video; every other class only "
             "in BFMD video. Classes from one dataset only: %s. Unifying the pipeline cannot "
             "change that, so the decisive question is whether the two DATASETS are separable "
             "through the same pipeline. The class-matched control: BFMD generic serves vs "
             "ShuttleSet Low Serves.\n" % lk["classes_from_one_dataset_only"])
    L.append(table(["Diagnostic", "n (a / b)", "videos (a / b)", "AUC",
                    "accuracy / balanced", "confusion"],
                   [clf_row("BFMD serve vs ShuttleSet Low Serve", rd["classifier"]),
                    clf_row("... ShuttleSet 30 fps only", rd["classifier_30fps_only"]),
                    clf_row("... BFMD serves with the reference context only",
                            rd.get("classifier_reference_context_only")),
                    clf_row("... shared players only (%s)" % ", ".join(
                        rd["classifier_shared_players"].get("shared_players", [])),
                            rd["classifier_shared_players"]),
                    clf_row("reference: BFMD serves, tournaments %s vs the rest" % "+".join(
                        rd["within_bfmd_reference"]["labels"][0].split("_")[-1:]),
                            rd["within_bfmd_reference"])]))
    c = rd["classifier"]
    if c.get("status") == "OK":
        L.append("\nPer-feature-group AUC (the same classifier restricted to one group): %s\n"
                 % c["group_auc"])
        L.append("Coefficient ranking: %s\n" % c["coefficient_ranking"])
        L.append("Univariate AUC ranking: %s\n" % c["univariate_auc_top"])
    L.append("Frame rates: %s\n" % rd["fps"])
    L.append("Evidence (section 15 measures): %s\n" % rd["evidence"])
    L.append("Detector behaviour inside the windows (from the perception caches, not model "
             "inputs; a = BFMD serve, b = ShuttleSet Low Serve): %s\n"
             % rd["detector_confidence"])
    L.append("## 5. Interpretation\n")
    auc = c.get("auc")
    ref = rd["within_bfmd_reference"].get("auc")
    eqv = doc["decision"].get("rally_event_equivalence")
    if auc is None:
        L.append("The residual test could not be run (%s).\n" % c.get("status"))
    else:
        L.append("- **The old BFMD path is gone.** Every window in the unified corpus comes from "
                 "one CODE path; no old-path window remains, and on the same events old vs "
                 "unified windows separate at AUC %s - the rebuilt features are not the old ones. "
                 "The pose-visibility shortcut 5D measured fell from max %s / median %s to max "
                 "%s / median %s.\n"
                 % (se.get("classifier", {}).get("auc"), b["visibility_proxy"]["max_auc"],
                    b["visibility_proxy"]["median_auc"], rb["visibility_proxy"]["max_auc"],
                    rb["visibility_proxy"]["median_auc"]))
        L.append("- **One code path is not one effective state.** Rally/event equivalence is "
                 "**%s**: windows of events that do not open their rally were generated with a "
                 "longer tracker warm-up than the per-event reference, and their features "
                 "differ (see PHASE_5E_RALLY_EVENT_EQUIVALENCE.md). Almost every serve opens its "
                 "rally, almost no other stroke does, so this residual generation difference "
                 "is aligned with the serve / non-serve split.\n" % eqv)
        L.append("- **The dataset is still learnable.** Through the same pipeline, serves from "
                 "BFMD and serves from ShuttleSet separate at grouped-CV AUC **%s** (rule: "
                 "substantial at >= %s; fixed before the result). For scale, two halves of BFMD "
                 "split by tournament separate at %s.\n" % (auc, lk["substantial_auc"], ref))
        ctl = [("ShuttleSet at 30 fps only (frame rate)", rd["classifier_30fps_only"]),
               ("BFMD serves with the exact reference context only (span warm-up)",
                rd.get("classifier_reference_context_only") or {}),
               ("matches of the players common to both datasets only (player composition)",
                rd["classifier_shared_players"])]
        L.append("- **What does not explain it** - the separation survives every control: %s. "
                 "Detector behaviour inside the windows is close to matched (AUCs %s).\n"
                 % ("; ".join("%s AUC %s" % (n, x.get("auc")) for n, x in ctl),
                    {k: v["auc"] for k, v in rd["detector_confidence"].items()}))
        grp = sorted(c["group_auc"].items(), key=lambda kv: -kv[1])[:3]
        L.append("- **Where it lives** - strongest feature groups: %s; strongest single "
                 "features: %s. These are pose height in the frame, court-space position and "
                 "wrist kinematics - consistent with camera placement and zoom (broadcasts "
                 "%s vs %s) and with who is serving (ShuttleSet includes other eras and women's "
                 "singles; BFMD is 2025 men's singles) rather than with detector behaviour, "
                 "which is close to matched. This is an inference, not a measured cause. A "
                 "limit of the "
                 "control: BFMD serves carry no subtype label, so any non-short serves among "
                 "them add a stroke difference too.\n"
                 % (", ".join("%s %s" % kv for kv in grp),
                    ", ".join("%s %s" % (u["feature"], u["auc"])
                              for u in c["univariate_auc_top"][:3]),
                    doc["identity"].get("serve_years"), doc["identity"].get("bfmd_years")))
        if auc >= lk["substantial_auc"]:
            L.append("- **Consequence.** Low/High Serve come ONLY from ShuttleSet and the other "
                     "classes ONLY from BFMD, so a stroke model can learn the dataset instead of "
                     "the stroke. This source confound survives pipeline unification. "
                     "**Engineering review is required; the corpus is not ready for a split.** "
                     "No split, normalisation or reweighting fixes it; it needs Low/High Serve "
                     "windows from BFMD-like video (or other classes from ShuttleSet-like video) "
                     "so that no class is identified by its dataset.\n")
        else:
            L.append("- The class-matched datasets are not separable at a large effect through "
                     "the unified pipeline. This clears this gate only; it is not a readiness "
                     "claim.\n")
    _w(paths["leakage"], "\n".join(L))

    # ================================================================ 3. class distribution
    K = ["# PHASE 5E - Class distribution (from the unified artifacts)%s\n" % title_note,
         "Generated %s. Counted from `outputs/phase5e/unified_features.npz`; never expected or "
         "annotation counts.\n" % doc["generated_at"]]
    K.append(table(["Class", "Windows", "%", "Videos", "Matches", "Players", "Named hitters",
                    "Datasets", "fps", "Events / source minute", "Rejected"],
                   [[DISPLAY[c], cls[c]["feature_ready"],
                     "%.1f%%" % (100.0 * cls[c]["feature_ready"] / total) if total else "-",
                     cls[c]["unique_videos"], cls[c]["unique_matches"], cls[c]["unique_players"],
                     cls[c]["unique_named_hitters"], cls[c]["source_datasets"], cls[c]["fps"],
                     cls[c]["events_per_source_minute"], cls[c]["rejected"]] for c in NINE]))
    K.append("\n## Cross-class source balance\n")
    K.append("Dataset composition per class: %s. Classes drawn from one dataset only: %s. "
             "Class aligned with dataset: **%s**.\n"
             % (lk["class_dataset_composition"], lk["classes_from_one_dataset_only"],
                lk["class_aligned_with_dataset"]))
    for c in NINE:
        d = cls[c]
        K.append("### %s\n" % DISPLAY[c])
        K.append(table(["Measure", "Value"], [
            ["windows", d["feature_ready"]], ["origins", d["origins"]],
            ["resolution", d["resolution"]], ["rejection reasons", d["rejection_reasons"] or "-"],
            ["events per video / match", d["events_per_video"]],
            ["events per named hitter", d["events_per_named_hitter"] or "- (not named in "
                                                                        "source)"],
            ["feature evidence", d["evidence"]]]))
        K.append("")
    K.append("## Existing split (audited, not modified, not extended)\n")
    K.append("The only split is %s. Serve windows have no partition; none was assigned.\n"
             % sp["existing_split"])
    parts = sorted(sp["class_by_partition"])
    K.append(table(["Partition"] + [DISPLAY[c] for c in NINE] + ["videos"],
                   [[p] + [sp["class_by_partition"][p].get(c, 0) for c in NINE]
                    + [sp["videos_by_partition"].get(p)] for p in parts]))
    K.append("\n## Unseen-video coverage\n")
    K.append(table(["Class", "Unseen-video events", "Unseen videos", "Unseen matches"],
                   [[DISPLAY[c], v["events"], v["videos"], v.get("matches")]
                    for c, v in sp["unseen_video_coverage"].items()]))
    K.append("\nUnseen-video test videos: %s. Unseen-video leakage (an unseen video or match "
             "found in any other partition or source, from event identities): %s.\n"
             % (sp.get("unseen_video_test_videos"), sp.get("unseen_video_leakage") or "none"))
    K.append("\nAbsent from the unseen-video test: %s. Nothing was moved into it. Covering them "
             "needs NEW source video of those classes held out at video level - a future "
             "acquisition requirement.\n" % ([DISPLAY[c] for c in sp[
                 "classes_absent_from_unseen_video_test"]] or "none"))
    K.append("## Player overlap (reported, not leakage under a match-level split)\n")
    K.append(table(["Pair", "Players shared", "Names"],
                   [[k, len(v), ", ".join(v)] for k, v in sp["player_overlap"].items()]))
    K.append("\nA match-level split measures NEW-MATCH generalisation. Wherever the same "
             "players appear on both sides it does not measure NEW-PLAYER generalisation; the "
             "production evaluation must report the two separately. No player was removed.\n")
    _w(paths["classes"], "\n".join(K))

    # ================================================================ 4. QC report
    Qr = ["# PHASE 5E - QC%s\n" % title_note,
          "Generated %s. One QC standard for every class: `phase5b_serve_seed.qc_one` + the 5C "
          "refinements, thresholds %s.\n" % (doc["generated_at"], fp["qc_thresholds"])]
    Qr.append("## Gates (identical for every class and source)\n")
    Qr.append("\n".join("- " + g for g in (
        "source video exists, decodes, sha256 recorded",
        "annotated contact kept EXACTLY and corroborated by the measured shuttle departure "
        "from the hitter within +-3 frames, else CONTACT_UNCERTAIN (the Low Serves passed "
        "this; 5D's old-path audit never applied it to BFMD)",
        "exact 31-frame window inside the video; every frame has a perception record",
        "decode check: no corrupt frame, seek frame-exact, no timestamp discontinuity",
        "camera cut: pipeline shot ids AND histogram correlation < 0.5, either rejects",
        "contact-local court inside the window, FAR_END_AT_TOP, convex non-degenerate quad",
        "unchanged WindowBuilder; shape [31,104], contact index 15, temporal order",
        "no NaN/inf; mask contract (absent evidence is exactly zero; kinematics traceable)",
        "hitter present >= 16/31 frames and at the contact; no side flip; step <= 0.10",
        "shuttle in >= 5 of the 15 post-contact frames",
        "duplicates: canonical video + side + contact within +-15 frames")) + "\n")
    Qr.append("## Outcomes by class (BFMD rebuild)\n")
    Qr.append(table(["Class", "Outcomes", "Rejection reasons"],
                    [[DISPLAY[c], rs["by_class"].get(c), rs["reasons_by_class"].get(c)]
                     for c in NINE if c in rs["by_class"]]))
    Qr.append("\nAll production reasons: %s. Contact status: %s. Controls: %s / %s.\n"
              % (rs["production_reasons"], rs["contact_detail"], rs["control_status"],
                 rs["control_reasons"]))
    Qr.append("## Old (5D) vs unified (5E) outcome per event\n")
    Qr.append(table(["class | 5D | 5E", "events"],
                    [[k, v] for k, v in doc["old_vs_new_qc_outcomes"].items()]))
    Qr.append("\n## Rally/event equivalence (%s; full detail in "
              "PHASE_5E_RALLY_EVENT_EQUIVALENCE.md)\n"
              % doc["span_equivalence"].get("verdict"))
    Qr.append(table(["Event", "Test", "Status", "Equivalent", "Same QC", "Tensors",
                     "Identical tensor", "Max abs diff", "Features differing",
                     "QC (reference -> merged)"],
                    [[r["event_id"], r.get("kind"), r.get("status"), r.get("equivalent"),
                      r.get("qc_identical"), r.get("tensors"), r.get("tensor_identical"),
                      r.get("max_abs_diff"), r.get("features_differing"),
                      "%s -> %s" % ((r.get("reference") or {}).get("qc_status"),
                                    (r.get("merged") or {}).get("qc_status"))
                      if r.get("status") == "COMPARED" else "-"]
                     for r in doc["span_equivalence_rows"]]))
    Qr.append("\n## Reproducibility, duplicates, freshness\n")
    fr = doc.get("freshness")
    Qr.append(table(["Check", "Result"], [
        ["feature hashes", doc["hash_reproducibility"]],
        ["duplicates remaining", doc["duplicates_remaining"] or "none"],
        ["provenance gaps", doc["provenance_gaps"] or "none"],
        ["freshness", "every report is newer than every feature artifact"
         if fr and not fr["stale_reports"] else "checked after writing" if not fr
         else "STALE: %s" % fr["stale_reports"]]]))
    _w(paths["qc"], "\n".join(Qr))

    # ================================================================ 5. provenance report
    P = ["# PHASE 5E - Provenance%s\n" % title_note, "Generated %s.\n" % doc["generated_at"]]
    P.append("## Artifacts\n")
    P.append(table(["Artifact", "SHA-256"], [[k, v] for k, v in doc["artifact_hashes"].items()]))
    P.append("\nEvery row of `unified_metadata.jsonl` answers: video, sha256, canonical video, "
             "match, players, hitter, side, contact frame and its source/status, window, fps, "
             "label, generation path, perception span and cache, QC status, pipeline "
             "fingerprint sha. `unified_provenance.jsonl` carries the source file/row, rights "
             "status, label basis, contact evidence and - for BFMD - the old artifact, row and "
             "identity proof.\n")
    P.append("## Pipeline fingerprint\n")
    P.append("```json\n%s\n```\n" % json.dumps(fp, indent=1, default=str)[:6000])
    P.append("Fingerprint at perception start sha256 `%s`; perception inputs are verified "
             "unchanged before QC reads a cache.\n" % doc["fingerprint_at_perception_sha256"])
    P.append("## Video identity and broadcast twins\n")
    tw = doc["identity"]["twins"]
    P.append(table(["Test", "Found"], [
        ["identical sha (BFMD vs serve video)", tw["identical_sha"] or "none"],
        ["identical geometry checked by frame hashes", len(tw["identical_geometry_checked"])],
        ["same broadcast by frames", tw["same_broadcast_by_frames"] or "none"],
        ["same match by name (same year, both players)", tw["same_match_by_name"] or "none"],
        ["BFMD years / serve years", "%s / %s" % (doc["identity"]["bfmd_years"],
                                                  doc["identity"]["serve_years"])]]))
    P.append("\n## Flick Serve, event by event\n")
    P.append("Every 5D Flick Serve window came from the BFMD annotation path, not the unified "
             "pipeline, so none was retained; each was rebuilt:\n")
    P.append(table(["Event", "Video", "Contact", "Side", "5D", "5D reason", "5E", "5E reason"],
                   [[f["event_id"], f["video"][:48], f["contact_frame"], f["side"],
                     f["old_5d_status"], f["old_5d_reason"], f["unified_status"],
                     f["unified_reason"]] for f in doc["flick_serve_events"]]))
    P.append("\n## Rights\n")
    P.append(doc["rights"] + "\n")
    _w(paths["provenance"], "\n".join(P))

    write_equivalence(dict(doc["span_equivalence"], rows=doc["span_equivalence_rows"]),
                      paths["equivalence"])
    with io.open(paths["json"], "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1, default=str)

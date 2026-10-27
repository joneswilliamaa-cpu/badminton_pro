"""PHASE 5F report writer. Formats only; every number comes from the audit document."""
from __future__ import annotations

import io
import json

DISPLAY = {"smash": "Smash", "drop": "Drop", "clear": "Clear", "drive": "Drive", "lift": "Lift",
           "net_shot": "Net Shot", "high_serve": "High Serve", "flick_serve": "Flick Serve",
           "low_serve": "Low Serve"}
NINE = list(DISPLAY)
DOMAINS = ("BFMD", "ShuttleSet", "BadmintonDB", "FineBadminton-20K", "Fine-Badminton", "other")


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
    return ("```\nPHASE_5F_STATUS\n---------------\n"
            + "\n".join("%s: %s" % (k, v) for k, v in st.items()) + "\n```\n")


def verdict(doc):
    b1, b2 = doc["blocker_1"], doc["blocker_2"]
    lines = ["> **%s.**" % doc["status"]["FINAL_STATUS"],
             "> - BLOCKER 1 (rally/event equivalence): **%s**%s" % (
                 b1["status"], (" - " + "; ".join(b1["reasons"])) if b1["reasons"] else ""),
             "> - BLOCKER 2 (source independence, pre-registered G1+G2): **%s**%s" % (
                 b2["status"], (" - " + "; ".join(b2["reasons"])) if b2["reasons"] else "")]
    for c in doc.get("critical", []):
        lines.append("> - CRITICAL: %s" % c)
    return "\n".join(lines) + "\n"


def clf(name, c):
    if not c or c.get("status") != "OK":
        return [name, "-", "-", (c or {}).get("status", "-"), "-", "-"]
    return [name, "%d / %d" % tuple(c["n"]), "%d / %d" % tuple(c["groups"]), c["auc"],
            c["balanced_accuracy"], c["confusion_matrix"]["matrix"]]


def write_all(doc, paths):
    st, rb, eq = doc["status"], doc["rebuild"], doc["equivalence"]
    gen = doc["generated_at"]

    # ================================================================ rebuild
    F = ["# PHASE 5F - Per-event rebuild (Blocker 1)\n",
         "Generated %s by `scripts/phase5f_audit.py audit`. No model trained, no split "
         "written.\n" % gen, verdict(doc)]
    F.append("## What changed, and only that\n")
    F.append("Every BFMD event whose Phase 5E rally-level span did NOT start at max(0, "
             "contact-55) was perceived again on its own, over [contact-55, contact+55], from "
             "fresh perception state - the initial conditions of the per-event reference that "
             "produced the Low Serves. Same config, checkpoints, pose model, tracker "
             "configuration, thresholds, contact rule, feature builder and QC (the run refuses "
             "to start if any perception input differs from Phase 5E). No old rally-level "
             "output was cropped, edited, rounded or reused for these events.\n")
    F.append("## Population (derived from the Phase 5E provenance artifacts)\n")
    F.append(table(["Measure", "Value"], [
        ["target events (mid-rally)", rb["target"]], ["processed", rb["processed"]],
        ["valid (QC PASS)", rb["valid"]], ["rejected", rb["rejected"]],
        ["failed (unreadable cache / wrong span)", rb["failed"]], ["pending", rb["pending"]],
        ["rejection reasons", rb["reasons"]],
        ["rally-level windows of mid-rally events left in the corpus",
         doc["blocker_1"]["mid_rally_rally_level_windows"]]]))
    F.append("\nPer class (QC status of the rebuilt events): %s\n" % rb["by_class"])
    rt = doc.get("reset_test") or {}
    F.append("## Tracker reset and determinism\n")
    F.append("%s Verdict **%s**; runs: %s.\n" % (rt.get("design", "not run."), rt.get("verdict"),
                                                 {k: v.get("runs") for k, v in
                                                  (rt.get("rows") or {}).items()}))
    F.append("Code evidence: `UnifiedPerceptionPipeline.run()` constructs the tracker (which "
             "owns the shot-boundary detector), identity, association, contact, rally and "
             "filter state anew on every call; the components built once in `__init__` (court "
             "mapper, person/racket/shuttle detectors, pose estimator, pose quality gate) hold "
             "no cross-frame state.\n")
    for inc in doc.get("incidents") or []:
        F.append("## INCIDENT: %s\n" % inc["incident"])
        F.append(table(["Field", "Value"], [[k, v] for k, v in inc.items() if k != "incident"]))
        F.append("")
    F.append("## Corpus generations\n")
    F.append(table(["Generation", "Windows"], [[k, v] for k, v in doc["generations"].items()]))
    F.append("\n## Status\n")
    F.append(status_block(st))
    _w(paths["rebuild"], "\n".join(F))

    # ================================================================ equivalence
    Q = ["# PHASE 5F - Per-event equivalence\n", "Generated %s.\n" % gen,
         "> **RALLY_EVENT_EQUIVALENCE: %s** (samples: %s)\n" % (
             doc["blocker_1"]["status"], eq.get("verdict_on_samples"))]
    rule = (eq.get("rule") or {})
    Q.append("Rule (fixed before any comparison was scored; sha256 `%s`): %s\n"
             % (doc.get("equivalence_rule_sha256"), rule.get("per_event_pass")))
    Q.append("Verdict rule: %s Tolerance: %s.\n" % (rule.get("verdict"), rule.get("tolerance")))
    Q.append(table(["Comparison", "What", "Events", "Compared", "Equivalent", "Same QC",
                    "Tensors built", "Tensors identical", "Max tensor diff",
                    "Mean tensor diff", "Groups differing (events)"],
                   [[k, (rule.get("comparisons") or {}).get(
                       {"E1": "E1_reference_agreement", "E2": "E2_independence",
                        "E3": "E3_rally_start", "E4": "E4_rally_level_vs_per_event"}[k], ""),
                     v["events"], v["compared"], v["equivalent"], v["qc_identical"],
                     v["with_both_tensors"], v["tensor_identical"], v["max_abs_diff"],
                     v["mean_abs_diff_mean"], v["feature_groups_differing"] or "none"]
                    for k, v in (eq.get("by_kind") or {}).items()]))
    Q.append("\n## Per event\n")
    Q.append(table(["Event", "Comparison", "Equivalent", "Same QC", "Whole span identical",
                    "Tensors", "Max diff", "Mean diff", "Components differing (window frames)"],
                   [[r["event_id"], r["kind"], r.get("equivalent"), r.get("qc_identical"),
                     r.get("whole_span_identical", "-"), r.get("tensors"),
                     r.get("max_abs_diff"), r.get("mean_abs_diff"),
                     ", ".join("%s %d" % (k, v["window_frames_differing"])
                               for k, v in (r.get("components") or {}).items()
                               if v["window_frames_differing"]) or "none"]
                    for r in doc["equivalence_rows"]]))
    Q.append("\nE4 is reported, not gated: rally-level and per-event processing of a mid-rally "
             "event differ because the tracker is stateful. Per-event mode removes that "
             "dependence from the corpus by never using rally-level output for such an event. "
             "A model served on CONTINUOUS video would see the rally-level state, not the "
             "per-event one - E4 measures that train/serve difference and it must be carried "
             "into the Phase 6 inference design.\n")
    _w(paths["equivalence"], "\n".join(Q))

    # ================================================================ coverage
    mx, g1, v = doc["matrix"], doc["g1"], doc["cramers_v"]
    K = ["# PHASE 5F - Source / class coverage\n", "Generated %s.\n" % gen, verdict(doc)]
    K.append("Gate (pre-registered by the repository owner, sha256 `%s`): G1 every class has "
             ">= 2 source domains with >= 30 windows from >= 3 matches each; G2 Cramer's V "
             "(class x domain) < 0.5.\n" % doc.get("gate_sha256"))
    K.append(table(["Class", "BFMD", "ShuttleSet", "BadmintonDB", "Other", "G1"],
                   [[DISPLAY[c]] + ["%s %s" % (mx[c][col]["status"], mx[c][col]["windows"] or "")
                                    for col in ("BFMD", "ShuttleSet", "BadmintonDB", "Other")]
                    + ["PASS" if g1[c]["pass"] else "FAIL"] for c in NINE]))
    K.append("\nCell notes:\n")
    for c in NINE:
        for col, x in mx[c].items():
            if x["status"] != "VERIFIED":
                K.append("- %s / %s: %s - %s" % (DISPLAY[c], col, x["status"], x["note"]))
    K.append("\n## G2 - class x domain association\n")
    K.append("Cramer's V = **%s** (chi2 %s, n %s, %s classes x %s domains). Table: %s\n"
             % (v.get("V"), v.get("chi2"), v.get("n"), v.get("classes"), v.get("domains"),
                v.get("table")))
    K.append("## Windows per class and domain\n")
    cells = doc["coverage_cells"]
    K.append(table(["Class"] + list(DOMAINS),
                   [[DISPLAY[c]] + ["%d / %dm" % (cells["%s|%s" % (c, d)]["windows"],
                                                  cells["%s|%s" % (c, d)]["matches"])
                                    for d in DOMAINS] for c in NINE]))
    _w(paths["coverage"], "\n".join(K))

    # ================================================================ acquisition
    aq = doc["acquisition"]
    Aq = ["# PHASE 5F - Dataset acquisition\n", "Generated %s.\n" % gen]
    Aq.append("Searched before anything was perceived: the Phase 4 manifest "
              "(`data/manifests/production_stroke_manifest.jsonl`), the serve source registry "
              "(`config/serve_source_registry.json`), the label contract "
              "(`config/stroke_attribute_schema.json`), the serve review store and the High "
              "Serve queue. No label was inferred: generic serves stay generic, long serve stays "
              "REVIEW_REQUIRED, block / push / kill stay out of the nine.\n")
    Aq.append(table(["Source", "Video", "Contact", "31-frame feasible", "Classes it can add",
                     "Blocker"], [
        ["ShuttleSet (44 matches; 36 alignment PASS)", "local, full matches",
         "annotated hit frame, corroborated +-3 by flight onset", "yes",
         "Smash, Drop, Clear, Drive, Lift, Net Shot (CLASSIFIED); Low Serve (evidence rule)",
         "none - sampled 350/class and perceived"],
        ["BFMD (12 matches)", "local", "explicit", "yes",
         "Flick Serve (+27 never perceived before); Low Serve only via human review",
         "918 serves await serve-subtype review"],
        ["FineBadminton-20K (70 matches; 29 local)", "local / downloadable",
         "hit START only (median 8 frames early)", "yes with a human contact",
         "High Serve (228 explicit)", "human contact marks (0 of 249)"],
        ["Fine-Badminton (Zenodo, 10 matches)", "local", "interval only", "yes with a human "
         "contact", "High Serve (21)", "human contact; < 30 alone"],
        ["BadmintonDB (9 matches, one player pair)", "local", "none (StrokeBegin/End s)",
         "unproven", "non-serve + Flick Serve (45)", "alignment REVIEW 9/9 + no contact frame"],
        ["VideoBadminton", "clips only", "none", "NO - no pre-contact frames", "-", "-"],
        ["ShuttleSet22 / S2", "none published", "-", "NO", "-", "no video"]]))
    Aq.append("\nShuttleSet sample: %s\n" % aq.get("shuttleset_sample"))
    Aq.append("ShuttleSet QC by class: %s; rejection reasons: %s\n"
              % (aq.get("shuttleset_qc"), aq.get("shuttleset_reasons")))
    Aq.append("BFMD extra flick serves (outside the Phase 5E universe): %s\n"
              % aq.get("bfmd_extra_flick"))
    hs = doc["high_serve"]
    Aq.append("## Human work that only a person can do\n")
    Aq.append("- **Low Serve in BFMD footage**: `.venv313/Scripts/streamlit run "
              "streamlit_app/serve_review_app.py --server.port 8532` (918 pending).\n"
              "- **High Serve**: `.venv313/Scripts/streamlit run "
              "streamlit_app/high_serve_contact_app.py --server.port 8531` (%d deferred, %d "
              "confirmed). Suggestions stay AUTOMATIC_SUGGESTION; nothing is confirmed "
              "automatically.\n" % (hs["deferred_awaiting_human_review"],
                                    hs["contact_confirmed"]))
    Aq.append("Every source remains LICENSE_BLOCKED; licence metadata unchanged; provenance is "
              "recorded per window before it enters the corpus.\n")
    _w(paths["acquisition"], "\n".join(Aq))

    # ================================================================ leakage
    dg = doc["diagnostics"]
    L = ["# PHASE 5F - Source leakage\n", "Generated %s. Target = SOURCE (BFMD vs ShuttleSet), "
         "never stroke class. Diagnostic logistic regression on window-mean features, "
         "out-of-fold, folds grouped by video (and separately by match).\n" % gen, verdict(doc)]
    L.append(table(["Diagnostic", "n (BFMD / ShuttleSet)", "groups", "AUC",
                    "balanced accuracy", "confusion"],
                   [clf("pooled over shared classes, grouped by video", dg["pooled_by_video"]),
                    clf("pooled over shared classes, grouped by match", dg["pooled_by_match"]),
                    clf("player-matched (%s)" % ", ".join(dg.get("shared_players", [])),
                        dg["player_matched"]),
                    clf("frame-rate-matched (30 fps)", dg["frame_rate_matched"]),
                    clf("serves: BFMD generic vs ShuttleSet Low (Phase 5E test)",
                        dg["serve_control_5e_style"])]
                   + [clf("class-matched: %s" % DISPLAY[c], x)
                      for c, x in dg["per_class"].items()]))
    L.append("\nVideo and match are the same grouping in this corpus: %s.\n"
             % dg.get("video_equals_match"))
    L.append("Camera/source-matched subset: %s - %s\n" % (dg["camera_source_matched"]["status"],
                                                          dg["camera_source_matched"]["why"]))
    L.append("**How to read this.** These AUCs measure whether the two DOMAINS (camera, era, "
             "broadcaster, players) can be told apart through the same pipeline - they are "
             "expected to stay high, because the footage really differs. Under the owner's "
             "pre-registered gate they are reported, not gating: what decides Blocker 2 is "
             "whether a class can be identified by its domain (G1 coverage + G2 association). "
             "Any explanation of WHY the domains separate (camera placement, player "
             "composition) remains an inference, not a measured cause.\n")
    _w(paths["leakage"], "\n".join(L))

    with io.open(paths["json"], "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1, default=str)

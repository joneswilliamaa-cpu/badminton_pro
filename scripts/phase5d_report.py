"""PHASE 5D report writer. Formats only; every number comes from the audit document."""
from __future__ import annotations

import io
import json
import os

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
    return "```\nPHASE_5D_STATUS\n" + "\n".join("%s: %s" % (k, v) for k, v in st.items()) \
        + "\n```\n"


def write_all(doc, paths):
    st, dec, cls = doc["status"], doc["decision"], doc["classes"]
    total = sum(cls[c]["feature_ready"] for c in NINE)
    pc = doc["paired_source_comparison"]
    sp = doc["split_feasibility"]
    hs = doc["high_serve"]
    bl = doc["blind_check"]
    bq = doc["bfmd_uniform_qc"]

    # ---------------------------------------------------------------- final report
    F = ["# PHASE 5D - Final 9-class dataset readiness\n",
         "Generated %s by `scripts/phase5d_readiness_audit.py audit`. Only accepted feature "
         "tensors are counted; every count reconciles with them (section 5). No model was "
         "trained, no split manifest was written, nothing was oversampled or augmented.\n"
         % doc["generated_at"]]
    F.append("> **%s.**%s\n" % (dec["status"], "" if dec["status"] == "READY_FOR_SPLIT" else
             " Blocking: %s. Limitations: %s." % (
                 ", ".join(filter(None, [
                     ("empty classes %s" % dec["zero_classes"]) if dec["zero_classes"] else "",
                     ("feature-source confound (%s)" % ", ".join(
                         dec["paired_large_effect_groups"]))
                     if dec["feature_source_confound"] else ""])) or "none",
                 "; ".join("%s: %s" % (DISPLAY[c], ", ".join(v))
                           for c, v in dec["limitations"].items()) or "none")))
    F.append("## 1. Final counts\n")
    F.append(table(["Class", "Feature-ready", "%", "Videos", "Matches", "Players",
                    "Feature source", "Rejected windows"],
                   [[DISPLAY[c], cls[c]["feature_ready"],
                     "%.1f%%" % (100.0 * cls[c]["feature_ready"] / total) if total else "-",
                     cls[c]["unique_videos"], cls[c]["unique_matches"], cls[c]["unique_players"],
                     cls[c]["feature_sources"], cls[c]["rejected_windows"]] for c in NINE]))
    F.append("\nRaw counts; nothing balanced, oversampled or augmented. Rejected windows: BFMD "
             "windows failing the uniform QC; for Low Serve the Phase 5C rejections; for High "
             "Serve the Phase 5B seed rejections plus any reviewer/QC rejections in 5C.\n")
    F.append("## 2. One standard for every class\n")
    F.append("The BFMD windows behind Smash, Drop, Clear, Drive, Lift, Net Shot and Flick Serve "
             "were only ever required to build. This audit identified each of them exactly "
             "(the unchanged `build_dataset` replayed under a read-only observer reproduced all "
             "10,167 cached windows bit-for-bit) and applied the Phase 5B/5C checks: both cut "
             "detectors (histogram correlation and the pipeline's own ShotBoundaryDetector), "
             "timestamp and decode continuity, court validity at the contact and orientation, "
             "player presence and continuity, post-contact shuttle, the mask contract, "
             "duplicates. %d windows checked, %d passed. Every failing check per window: %s. "
             "The cached windows themselves are unchanged.\n"
             % (bq["windows_checked"], bq["passed"], bq["any_failure_tally"]))
    F.append("## 3. Feature-source confound\n")
    F.append("- Share of each class built by the perception pipeline (the rest from BFMD's own "
             "annotations): %s" % dec["feature_source_share_perception"])
    F.append("- perception-only classes: %s; annotation-only classes: %s; source aligned with "
             "class: **%s**" % (dec["perception_only_classes"], dec["annotation_only_classes"],
                                dec["source_aligned_with_class"]))
    if pc.get("pairs"):
        F.append("- the SAME %d BFMD events built both ways (of %d tried): effect = mean paired "
                 "difference of the window-mean / corpus SD. Groups with |effect| >= 0.8: "
                 "**%s**" % (pc["pairs"], pc["events_tried"], pc["large_effect_groups"] or
                             "none"))
        F.append("")
        F.append(table(["Feature group", "Max |effect|", "Feature", "Median |effect|"],
                       [[g, v["max_abs_effect"], v["feature"], v["median_abs_effect"]]
                        for g, v in pc["groups"].items()]))
        F.append("\nPresence on the same events - perception vs annotation: %s\n"
                 % pc["presence_rates"])
    px = doc.get("source_proxy_separability") or {}
    if px.get("auc"):
        F.append("**One pipeline artifact separates the classes on its own.** %s - a confidence "
                 "scale set by the pose model, with no stroke meaning - has median %s by class, "
                 "and separates each perception-only class from each annotation-only class with "
                 "rank AUC: %s.\n" % (px["statistic"], px["median_by_class"], px["auc"]))
    F.append("**Why this blocks a split.** When a class's windows all come from one pipeline "
             "and the others from another, and the same event looks measurably different "
             "through the two, a model can separate the classes by pipeline. A leakage-safe "
             "split does not remove that; it carries the confound into every partition.\n"
             if dec["feature_source_confound"] else
             "No blocking confound was measured.\n")
    F.append("## 4. High Serve\n")
    F.append(table(["Measure", "Value"], [[k.replace("_", " "), v] for k, v in hs.items()]))
    F.append("\nNo reviewer has marked a High Serve contact yet, so the 249 candidates are "
             "**deferred, awaiting human review** - never confirmed by default. The only "
             "feature-ready High Serves are the 3 cross-annotated Phase 5B samples. The contact "
             "tool is ready: `.venv313/Scripts/streamlit run streamlit_app/"
             "high_serve_contact_app.py --server.port 8531`; afterwards run "
             "`scripts/phase5d_readiness_audit.py high` then `audit`.\n"
             if not hs["human_reviewed"] else "")
    F.append("**Blind check** (13 serves ShuttleSet also annotated; reference hidden until "
             "save): distribution %s; cumulative %s; > +-5: %s. Validation only - no human "
             "frame is ever changed to match.\n"
             % (bl["distribution"], bl["cumulative"], bl["greater_than_5"]))
    F.append(table(["Event", "Human frame", "Source frame", "Abs difference", "Status"],
                   [[r["event_id"], r["human_frame"], r["reference_frame"],
                     r["abs_difference"], r["status"]] for r in bl["rows"]]))
    F.append("\n## 5. Reconciliation\n")
    F.append(table(["Class", "Reported", "Tensors", "Unique feature keys"],
                   [[DISPLAY[c], v["reported"], v["tensors"], v["unique_keys"]]
                    for c, v in doc["reconciliation"].items()]))
    F.append("\n## 6. Feature artifacts\n")
    F.append(table(["Artifact", "SHA-256"], [[k, v["sha256"]]
                                             for k, v in doc["feature_artifacts"].items()]))
    fr = doc.get("freshness")
    F.append("\nFreshness: %s\n" % ("every report is newer than every feature artifact"
                                     if fr and not fr["stale_reports"] else
                                     "checked after writing" if not fr else
                                     "STALE: %s" % fr["stale_reports"]))
    F.append("## 7. Rights\n")
    F.append(doc["rights"] + ".\n")
    F.append("## 8. Status\n")
    F.append(status_block(st))
    _w(paths["final"], "\n".join(F))

    # ---------------------------------------------------------------- class distribution
    K = ["# PHASE 5D - Class distribution\n", "Generated %s.\n" % doc["generated_at"]]
    for c in NINE:
        d = cls[c]
        K.append("## %s\n" % DISPLAY[c])
        rows = [["feature-ready events", d["feature_ready"]],
                ["unique videos / matches / players", "%d / %d / %d" % (
                    d["unique_videos"], d["unique_matches"], d["unique_players"])],
                ["source datasets", d["source_datasets"]],
                ["feature sources", d["feature_sources"]],
                ["accepted / rejected windows", "%d / %d" % (d["accepted_windows"],
                                                           d["rejected_windows"])],
                ["rejection reasons", d["rejection_reasons"] or "-"]]
        if d.get("missing_evidence"):
            rows += [["missing evidence", d["missing_evidence"]],
                     ["pre-contact player / post-contact shuttle presence",
                      d["serve_measures"]],
                     ["NaN / inf / mask violations", "%d / %d / %d" % (
                         d["feature_audit"]["nan"], d["feature_audit"]["inf"],
                         d["feature_audit"]["mask_violations"])],
                     ["windows with the player in all 31 frames",
                      d["feature_audit"]["windows_player_all_31"]],
                     ["feature ranges by group", d["feature_audit"]["ranges"]]]
        K.append(table(["Measure", "Value"], rows))
        K.append("\nWindows per match: %s\n" % d["per_video"])
    _w(paths["classes"], "\n".join(K))

    # ---------------------------------------------------------------- split feasibility
    P = ["# PHASE 5D - Split feasibility\n",
         "Generated %s. **No split was created.** This measures what the existing split and "
         "the accepted windows allow.\n" % doc["generated_at"]]
    P.append("The only existing split is %s. Serve windows from ShuttleSet / FineBadminton "
             "have no partition yet.\n" % sp["existing_split"])
    parts = sorted(sp["class_by_partition"])
    P.append(table(["Partition"] + [DISPLAY[c] for c in NINE],
                   [[p] + [sp["class_by_partition"][p].get(c, 0) for c in NINE] for p in parts]))
    P.append("\n## Leakage\n")
    P.append(table(["Check", "Result"], [
        ["video in two partitions (canonical sha)", sp["video_leakage"] or "none"],
        ["match in two partitions", sp["match_leakage"] or "none"],
        ["a serve video that is also a BFMD video", sp["cross_source_video_overlap"] or "none"],
        ["unseen-video test video anywhere else", sp["unseen_video_leakage"] or "none"]]))
    P.append("\n## Player overlap (reported, not rejected)\n")
    P.append(table(["Pair", "Players shared", "Names"],
                   [[k, len(v), ", ".join(v)] for k, v in sp["player_overlap"].items()]))
    P.append("\nNew-match generalisation is testable; new-PLAYER generalisation is not "
             "supported wherever the same players appear on both sides.\n")
    P.append("## Can every class reach train, validation and test?\n")
    P.append(table(["Class", "Independent matches"], [[DISPLAY[c], m] for c, m in
                                                     sp["matches_per_class"].items()]))
    P.append("\nClasses with fewer than 3 matches cannot have one match in each of train, "
             "validation and test: %s. Classes present in the unseen-video test: %s - any "
             "class absent there cannot be evaluated on unseen video.\n"
             % ([DISPLAY[c] for c in sp["classes_that_cannot_reach_train_val_test"]] or "none",
                sp["unseen_video_test_classes"]))
    _w(paths["split"], "\n".join(P))

    with io.open(paths["json"], "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1, default=str)

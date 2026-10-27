"""PHASE 5H report writer. Formats only; every number comes from the audit document."""
from __future__ import annotations

import csv
import io
import json
import os

DISPLAY = {"smash": "Smash", "drop": "Drop", "clear": "Clear", "drive": "Drive", "lift": "Lift",
           "net_shot": "Net Shot", "high_serve": "High Serve", "flick_serve": "Flick Serve",
           "low_serve": "Low Serve"}
NINE = list(DISPLAY)


def table(h, rows):
    out = ["| " + " | ".join(h) + " |", "|" + "---|" * len(h)]
    for r in rows:
        out.append("| " + " | ".join(str(x).replace("|", "/").replace("\n", " ") for x in r)
                   + " |")
    return "\n".join(out)


def _w(path, text):
    with io.open(path, "w", encoding="utf-8") as fh:
        fh.write(text if text.endswith("\n") else text + "\n")


def _auc(x):
    if not x or x.get("status") != "OK":
        return (x or {}).get("status", "-")
    return ("%s (95%% CI %s-%s, %d groups)" % (x["auc"], x["ci95"][0], x["ci95"][1], x["groups"])
            if x.get("ci95") else str(x["auc"]))


def next_action(doc):
    f = doc["technical_failures"]
    steps = []
    if "phase5f_complete" in f:
        steps.append("let the Phase 5F GPU work finish (rebuild %d/%d, then the ShuttleSet "
                     "acquisition) and re-run this audit" % (doc["rebuild"]["processed"],
                                                             doc["rebuild"]["target"]))
    if "no_unresolved_integrity_incident" in f:
        steps.append("owner decision on the open incident(s): %s" % ", ".join(
            i["file"] for i in doc["incidents"] if not i["resolved"]))
    if "all_9_classes_meaningful_coverage" in f or "cramers_v_below_0_5_frozen_gate" in f:
        steps.append("human annotation for the serve classes: High Serve contacts "
                     "(high_serve_contact_app.py, 249 queued) and BFMD serve-subtype review for "
                     "Low Serve (serve_review_app.py, 918 queued); Flick Serve has no admissible "
                     "second source")
    if "unseen_video_strategy_exists" in f:
        steps.append("held-out video for the classes with NO_UNSEEN_VIDEO_EVALUATION (needs "
                     "new source video; nothing may be moved into the unseen set)")
    steps.append("a project rights decision - every source is LICENSE_BLOCKED")
    return "STOP. " + "; ".join("(%d) %s" % (i + 1, s) for i, s in enumerate(steps))


def summary(doc):
    s, d = doc["summaries"], doc["distribution"]
    sp = doc["existing_split"]
    cov = ", ".join("%s: %s" % (DISPLAY[c], "+".join(k[-1].upper() for k in ("source_a",
                                                                           "source_b",
                                                                           "source_c")
                                                     if d[c][k]) or "none") for c in NINE)
    lines = ["PHASE 5H — MULTI-SOURCE PRODUCTION CORPUS",
             "===========================================", "",
             "SOURCE A FEATURE-READY: %d" % s["source_a"]["feature_ready"],
             "SOURCE B FEATURE-READY: %d%s" % (s["source_b"]["feature_ready"],
                                              " (partial: %d pending perception)"
                                              % s["source_b"]["pending_perception"]
                                              if s["source_b"].get("pending_perception") else ""),
             "SOURCE C FEATURE-READY: 0 (no source admitted)",
             "FINEBADMINTON FEATURE-READY: 0 (REFERENCE_ONLY)", "",
             "TOTAL FEATURE-READY: %d" % sum(d[c]["total"] for c in NINE), "", "CLASS COUNTS:"]
    lines += ["%s: %d" % (DISPLAY[c], d[c]["total"]) for c in NINE]
    lines += ["", "SOURCE COVERAGE: %s" % cov, "",
              "Cramér's V: %s (frozen gate: class x source domain < 0.5 -> %s); class x "
              "Source A/B: %s" % (doc["cramers_v"]["frozen_gate_class_x_domain"]["V"],
                                  doc["source_gate"]["status"],
                                  doc["cramers_v"]["class_x_source_AB"]["V"]),
              "Source leakage AUC: %s (diagnostic only)" % _auc(
                  doc["auc_diagnostic"]["pooled_by_video"]), "",
              "VIDEO LEAKAGE: %d" % (len(sp["video_leakage"])
                                     + len(sp["cross_source_video_overlap"])),
              "MATCH LEAKAGE: %d" % len(sp["match_leakage"]),
              "PLAYER OVERLAP: %s" % {k: len(v) for k, v in sp["player_overlap"].items()}, "",
              "UNIQUE VIDEOS: %d" % doc["unique"]["videos"],
              "UNIQUE MATCHES: %d" % doc["unique"]["matches"],
              "UNIQUE PLAYERS: %d" % doc["unique"]["players"], "",
              "DUPLICATES: %d in the unified corpus" % doc["dedup_count"],
              "BROADCAST TWINS: 9 FineBadminton videos = ShuttleSet (%d FineBadminton events "
              "marked, none counted)" % doc["dedup_types"].get("BROADCAST_TWIN", 0), "",
              "CONTACT VALIDATION: every counted window evidence-validated: %s; automatic "
              "FineBadminton rule %s (%s%% within +-3, gate >= 90%%)" % (
                  doc["gates"]["contact_validated"], doc["contact"]["verdict"],
                  doc["contact"]["overall"]["within_3_pct"]),
              "FEATURE QC: %s" % ("PASS" if doc["gates"]["qc_passed"]
                                  and doc["gates"]["every_event_31x104"] else "FAIL"), "",
              "TECHNICAL STATUS: %s" % doc["technical_status"],
              "RIGHTS STATUS: %s" % doc["rights_status"], "",
              "SPLITS CREATED: NO", "TRAINING PERFORMED: NO", "",
              "FINAL STATUS: %s" % doc["final_status"], "",
              "NEXT ACTION: %s" % doc["next_action"]]
    return "\n".join(lines)


def write_all(doc, dedup, P):
    d = doc["distribution"]
    doc["next_action"] = next_action(doc)
    with io.open(P["classes"], "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["class", "source_a", "source_b", "source_c", "finebadminton20k", "total",
                    "videos", "matches", "players", "flag", "unseen_video"])
        for c in NINE:
            w.writerow([c, d[c]["source_a"], d[c]["source_b"], d[c]["source_c"],
                        d[c]["finebadminton20k"], d[c]["total"], d[c]["videos"],
                        d[c]["matches"], d[c]["players"], d[c]["flag"],
                        json.dumps(doc["unseen"][c])])
    with io.open(P["matrix"], "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["class", "source_a", "source_b", "source_c", "missing_cells",
                    "domains", "domains_meeting_30_3_floor"])
        for c in NINE:
            w.writerow([c, d[c]["source_a"], d[c]["source_b"], d[c]["source_c"],
                        "+".join(d[c]["missing_source_cells"]) or "none",
                        json.dumps(d[c]["domains"]),
                        "+".join(doc["g1"][c]["domains_meeting_floor"]) or "none"])
    with io.open(P["dedup"], "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["event_id", "source", "duplicate_of", "duplicate_type", "confidence",
                    "evidence"])
        for r in dedup:
            w.writerow([r["event_id"], r["source"], r["duplicate_of"], r["duplicate_type"],
                        r["duplicate_confidence"], r["evidence"]])
    cv = doc["cramers_v"]
    au = doc["auc_diagnostic"]
    _w(P["leakage"], "\n".join([
        "# PHASE 5H - Source leakage\n",
        "> Frozen gate (%s, sha256 `%s`): **%s** - %s\n" % (
            cv["gate_file"], cv["gate_sha256"], doc["source_gate"]["status"],
            "; ".join(doc["source_gate"]["reasons"]) or "-"),
        "Cramér's V is the pass/fail statistic; AUC is diagnostic only (an orientation-free "
        "AUC cannot be below 0.5).\n",
        "Method: %s.\n" % cv["method"],
        table(["Measure", "Value"], [
            ["Cramér's V, class x source domain (FROZEN GATE)",
             cv["frozen_gate_class_x_domain"]["V"]],
            ["sample count", cv["frozen_gate_class_x_domain"].get("n")],
            ["Cramér's V, class x Source A/B (reported)", cv["class_x_source_AB"]["V"]],
            ["source AUC, grouped by video", _auc(au["pooled_by_video"])],
            ["source AUC, grouped by match", _auc(au["pooled_by_match"])],
            ["player-matched (%s)" % ", ".join(au["shared_players"]), _auc(au["player_matched"])],
            ["frame-rate-matched (30 fps)", _auc(au["frame_rate_matched"])]]
            + [["class-conditioned: %s" % DISPLAY[c], _auc(x)] for c, x in
               au["per_class"].items()]),
        "\nContingency table (class x domain): %s\n"
        % cv["frozen_gate_class_x_domain"].get("table"),
        "G1 coverage: %s\n" % {c: v["domains_meeting_floor"] for c, v in doc["g1"].items()}]))
    fp = doc["fingerprint"]
    _w(P["provenance"], "\n".join([
        "# PHASE 5H - Provenance\n",
        table(["Source", "Description", "Feature-ready"],
              [[k, v, doc["summaries"][k]["feature_ready"]]
               for k, v in doc["descriptions"].items()]),
        "\nEvery unified row keeps source_dataset, source_video, source_match, source_player, "
        "source_annotation and production_class (outputs/phase5h/unified/). Provenance gaps: "
        "%s.\n" % (doc["provenance_gaps"] or "none"),
        "## Pipeline fingerprint\n", fp["note"] + "\n",
        table(["Field", "Value"], [["Phase 5E content fingerprint", fp["phase5e_content"]],
                                   ["Phase 5F content fingerprint", fp["phase5f_content"]],
                                   ["identical", fp["identical"]],
                                   ["reference serves", fp["reference_serves"]],
                                   ["torch / cuda / python", "%s / %s / %s" % (
                                       fp["torch"], fp["cuda"], fp["python"])],
                                   ["git head", fp["git_head"]], ["pose model", fp["pose_model"]]]
              + [[k, v] for k, v in fp["files_sha256"].items()]),
        "\n## Source C audit\n",
        table(["Candidate", "Verdict", "Why"],
              [[c["dataset"], c["verdict"], "; ".join(c["why"])]
               for c in doc["source_c_audit"]["candidates"]]),
        "\n## Integrity incidents\n",
        table(["File", "Incident", "Resolved"], [[i["file"], i["incident"], i["resolved"]]
                                                 for i in doc["incidents"]]) or "none"]))
    _w(P["rights"], "\n".join([
        "# PHASE 5H - Rights status\n",
        "TECHNICAL_STATUS: **%s**  \nRIGHTS_STATUS: **%s**\n" % (doc["technical_status"],
                                                                doc["rights_status"]),
        table(["Source", "Rights"], [[k, v] for k, v in doc["rights"].items()]),
        "\nNo licence metadata was changed. LICENSE_BLOCKED material cannot enter a production "
        "training corpus without documentary evidence and an explicit project rights decision; "
        "none exists, so READY_FOR_SPLIT is unreachable on rights alone.\n"]))
    _w(P["split"], "\n".join([
        "# PHASE 5H - Split readiness\n",
        "> **%s** - no split was created and nothing was trained.\n" % doc["final_status"],
        table(["Gate (section 25)", "Passes"], [[k, v] for k, v in doc["gates"].items()]),
        "\n## Class coverage (CRITICALLY_LOW = below the project's 30-window / 3-match floor; "
        "LOW = above it but < 9 matches, too few for 3 matches per partition)\n",
        table(["Class", "Total", "Matches", "Flag", "Missing source cells", "Unseen video"],
              [[DISPLAY[c], d[c]["total"], d[c]["matches"], d[c]["flag"],
                ", ".join(d[c]["missing_source_cells"]) or "none", doc["unseen"][c]]
               for c in NINE]),
        "\nNext action: %s\n" % doc["next_action"]]))
    M = ["# PHASE 5H - Multi-source production corpus\n",
         "Generated %s. NO SPLITS, NO TRAINING.\n" % doc["generated_at"],
         "> **FINAL STATUS: %s** (technical: %s; rights: %s)\n" % (
             doc["final_status"], doc["technical_status"], doc["rights_status"]),
         "## Class distribution\n",
         table(["CLASS", "SOURCE A", "SOURCE B", "SOURCE C", "FINEBADMINTON", "TOTAL",
                "VIDEOS", "MATCHES", "PLAYERS"],
               [[DISPLAY[c], d[c]["source_a"], d[c]["source_b"], d[c]["source_c"],
                 d[c]["finebadminton20k"], d[c]["total"], d[c]["videos"], d[c]["matches"],
                 d[c]["players"]] for c in NINE]),
         "\n## Baseline (Phase 5E/5F as last audited) vs now\n",
         "Baseline quoted by the brief: Smash 426, Drop 213, Clear 249, Drive 256, Lift 756, "
         "Net Shot 942, High 3, Flick 28, Low 313. The numbers above come from the CURRENT "
         "Phase 5F artifacts; while Phase 5F is incomplete they are partial.\n",
         "## Output\n", "```\n%s\n```\n" % summary(doc)]
    _w(P["main"], "\n".join(M))
    u = os.path.join(os.path.dirname(P["status"]), "unified", "unified_summary.json")
    with io.open(u, "w", encoding="utf-8") as fh:
        json.dump({"generated_at": doc["generated_at"], "distribution": d,
                   "unique": doc["unique"], "final_status": doc["final_status"],
                   "is_split_manifest": False}, fh, ensure_ascii=False, indent=1, default=str)
    with io.open(P["status"], "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1, default=str)

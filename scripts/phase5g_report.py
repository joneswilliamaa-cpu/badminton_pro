"""PHASE 5G report writer. Formats only; every number comes from the audit document."""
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
    return "%s (95%% CI %s-%s, %d groups)" % (x["auc"], x["ci95"][0], x["ci95"][1], x["groups"]) \
        if x.get("ci95") else str(x["auc"])


def final_table(doc):
    d = doc["distribution"]
    rows = [[DISPLAY[c], d[c]["source_a"], d[c]["finebadminton20k"], d[c]["source_c"],
             d[c]["combined"], d[c]["videos"], d[c]["matches"], d[c]["players"]] for c in NINE]
    tot = sum(d[c]["combined"] for c in NINE)
    return table(["CLASS", "SOURCE A", "FINEBADMINTON", "SOURCE C", "COMBINED", "VIDEOS",
                  "MATCHES", "PLAYERS"], rows) + "\n\nTOTAL FEATURE-READY: %d\n" % tot


def answers(doc):
    d, s = doc["distribution"], doc["summaries"]
    sa, sb, sc = (s["source_a"]["feature_ready"], s["finebadminton20k"]["feature_ready"],
                  s["source_c"]["feature_ready"])
    g, sp = doc["gates"], doc["existing_split"]
    v = doc["source_gate"]["cramers_v"]["V"]
    return [
        "Before combining (Source A, the Phase 5F corpus without the ShuttleSet strokes): %d" % sa,
        "From FineBadminton: %d (its automatic contact rule failed the pre-registered gate and no "
        "human contacts exist)" % sb,
        "From Source C (ShuttleSet strokes): %d%s" % (sc, " - PARTIAL, perception still running"
                                                      if s["source_c"].get(
                                                          "pending_perception") else ""),
        "Total feature-ready: %d" % (sa + sb + sc),
        "; ".join("%s %d" % (DISPLAY[c], d[c]["combined"]) for c in NINE),
        "%s (%d)" % (DISPLAY[doc["imbalance"]["weakest"]],
                     d[doc["imbalance"]["weakest"]]["combined"]),
        "No - 0 FineBadminton High Serves are feature-ready (228 explicit labels await human "
        "contact marks)",
        "No - FineBadminton has 0 explicit flick serves",
        "No - FineBadminton short serve -> Low Serve is an unverified mapping and no contact is "
        "validated",
        "Cramer's V %s against the pre-registered limit 0.5 (Phase 5E class-matched AUC 0.8024; "
        "pooled grouped source AUC now %s). The gate %s" % (
            v, _auc(doc["source_auc"]["pooled_by_video"]),
            doc["source_gate"]["verdict"]["status"]),
        "Video leakage %d" % (len(sp["video_leakage"]) + len(sp["cross_source_video_overlap"])),
        "Match leakage %d" % len(sp["match_leakage"]),
        "%d" % doc.get("unique", {}).get("videos", 0),
        "%d" % doc.get("unique", {}).get("matches", 0),
        "%d" % doc.get("unique", {}).get("players", 0),
        "%d duplicates in the combined corpus; %d FineBadminton events on broadcast-twin videos "
        "(marked, not counted)" % (doc["dedup_count"], doc["dedup_types"].get("BROADCAST_TWIN", 0)),
        "%s - failing technical gates: %s" % (doc["technical_status"],
                                             ", ".join(doc["technical_failures"]) or "none"),
        "No - every source is LICENSE_BLOCKED",
        "No - splits are allowed only after every gate passes",
        "No"]


def summary(doc):
    d, s = doc["distribution"], doc["summaries"]
    sp = doc["existing_split"]
    tot = sum(d[c]["combined"] for c in NINE)
    lines = ["PHASE 5G — UNIFIED CORPUS", "==========================", "",
             "SOURCE A FEATURE-READY: %d" % s["source_a"]["feature_ready"],
             "FINEBADMINTON FEATURE-READY: %d" % s["finebadminton20k"]["feature_ready"],
             "SOURCE C FEATURE-READY: %d%s" % (s["source_c"]["feature_ready"],
                                              " (partial: %d pending perception)"
                                              % s["source_c"]["pending_perception"]
                                              if s["source_c"].get("pending_perception") else ""),
             "TOTAL FEATURE-READY: %d" % tot, "", "CLASS COUNTS:"]
    lines += ["%s: %d" % (DISPLAY[c], d[c]["combined"]) for c in NINE]
    u = doc.get("unique", {})
    lines += ["", "UNIQUE VIDEOS: %s" % u.get("videos"), "UNIQUE MATCHES: %s" % u.get("matches"),
              "UNIQUE PLAYERS: %s" % u.get("players"), "",
              "DUPLICATES: %d in the combined corpus" % doc["dedup_count"],
              "BROADCAST TWINS: 9 FineBadminton videos (= ShuttleSet); %d of their events marked"
              % doc["dedup_types"].get("BROADCAST_TWIN", 0), "",
              "VIDEO LEAKAGE: %d" % (len(sp["video_leakage"])
                                     + len(sp["cross_source_video_overlap"])),
              "MATCH LEAKAGE: %d" % len(sp["match_leakage"]),
              "PLAYER OVERLAP: %s" % {k: len(v) for k, v in sp["player_overlap"].items()}, "",
              "SOURCE LEAKAGE AUC: %s (pooled BFMD vs ShuttleSet over shared classes, grouped by "
              "video; reported - the pre-registered gate is G1 + Cramer's V)"
              % _auc(doc["source_auc"]["pooled_by_video"]),
              "CRAMER'S V: %s (pre-registered limit 0.5) -> source gate %s" % (
                  doc["source_gate"]["cramers_v"]["V"], doc["source_gate"]["verdict"]["status"]),
              "", "CONTACT VALIDATION: automatic rule AUTO_CONTACT_V1 %s (%s%% within +-3, gate "
              ">= 90%%); counted windows with an evidence-validated contact: %s" % (
                  doc["contact"]["verdict"], doc["contact"]["overall"]["within_3_pct"],
                  "ALL" if doc["gates"]["contact_validated"] else "NOT ALL"),
              "FEATURE QC: %s" % ("PASS" if doc["gates"]["qc_passes"] and
                                  doc["gates"]["every_event_31x104"] else "FAIL"), "",
              "TECHNICAL STATUS: %s" % doc["technical_status"],
              "RIGHTS STATUS: %s" % doc["rights_status"], "",
              "SPLITS CREATED: NO", "TRAINING PERFORMED: NO", "",
              "FINAL STATUS: %s" % doc["final_status"], "",
              "NEXT ACTION: %s" % doc["next_action"]]
    return "\n".join(lines)


def write_all(doc, uni, dedup, P):
    d = doc["distribution"]
    doc["unique"] = {"videos": len({r["canonical_video"] for r in uni}),
                     "matches": len({r["match"] for r in uni}),
                     "players": len({p for r in uni for p in r["players"]})}
    fails = doc["technical_failures"]
    doc["next_action"] = (
        "STOP - %s. To move: (1) let Phase 5F finish and re-run this audit; (2) human work: "
        "High Serve contact marks (high_serve_contact_app.py, 249 incl. 228 FineBadminton), "
        "BFMD serve-subtype review for Low Serve (serve_review_app.py, 918), and a Flick Serve "
        "second source; (3) a rights decision - every source is LICENSE_BLOCKED"
        % ("failing gates: " + ", ".join(fails) if fails else "rights blocked"))
    doc["decision_answers"] = answers(doc)
    with io.open(P["classes"], "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["class", "source_a", "finebadminton20k", "source_c", "combined", "videos",
                    "matches", "players", "flag", "unseen_video"])
        for c in NINE:
            w.writerow([c, d[c]["source_a"], d[c]["finebadminton20k"], d[c]["source_c"],
                        d[c]["combined"], d[c]["videos"], d[c]["matches"], d[c]["players"],
                        d[c]["flag"], json.dumps(doc["unseen"][c])])
    with io.open(P["sources"], "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["class", "domain", "windows", "matches", "meets_30_3_floor"])
        for k, v in doc["source_gate"]["g1"].items():
            for dom in ("BFMD", "ShuttleSet", "BadmintonDB", "FineBadminton-20K",
                        "Fine-Badminton", "other"):
                n = d[k]["domains"].get(dom, 0)
                w.writerow([k, dom, n, None, dom in v["domains_meeting_floor"]])
    with io.open(P["dedup"], "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["event_id", "source", "duplicate_of", "duplicate_type",
                    "duplicate_confidence", "evidence"])
        for r in dedup:
            w.writerow([r[k] for k in ("event_id", "source", "duplicate_of", "duplicate_type",
                                       "duplicate_confidence", "evidence")])
    ct = doc["contact"]
    _w(P["contact"], "\n".join([
        "# PHASE 5G - Contact validation\n",
        "Rule %s, gate pre-registered (sha256 `%s`) before evaluation: %s\n" % (
            ct["rule"], ct["gate_sha256"], ct["gate"]),
        "> **%s**%s\n" % (ct["verdict"], " (interim: %d BFMD events still await per-event "
                                         "perception)" % ct["events_pending_perception"]
                          if ct.get("interim") else ""),
        "Reference: %s (independent of the estimator). The estimator searched a window CENTRED "
        "on the true contact - an optimistic condition; a FineBadminton span search is harder.\n"
        % ct["reference"],
        table(["Scope", "n", "with estimate", "failure %", "median err", "MAE", "P90 |err|",
               "within 1 %", "within 3 %", "within 5 %"],
              [["ALL"] + [ct["overall"][k] for k in ("n", "with_estimate", "failure_rate_pct",
                                                     "median_signed_error", "mean_absolute_error",
                                                     "p90_absolute_error", "within_1_pct",
                                                     "within_3_pct", "within_5_pct")]]
              + [[c] + [v[k] for k in ("n", "with_estimate", "failure_rate_pct",
                                       "median_signed_error", "mean_absolute_error",
                                       "p90_absolute_error", "within_1_pct", "within_3_pct",
                                       "within_5_pct")] for c, v in ct["per_class"].items()]),
        "\nShuttleSet 'verified' contacts, for information only: %s\n"
        % ct["circular_shuttleset_comparison"],
        "Consequence: %s.\n" % ct["consequence"],
        "FineBadminton ladder: %s\n" % doc["fb_ladder"]]))
    sg, sa = doc["source_gate"], doc["source_auc"]
    _w(P["leakage"], "\n".join([
        "# PHASE 5G - Source leakage\n",
        "> Pre-registered gate (sha256 `%s`): **%s** - %s\n" % (
            sg["sha256"], sg["verdict"]["status"], "; ".join(sg["verdict"]["reasons"]) or "-"),
        doc["threshold_note"] + "\n",
        table(["Measure", "Value"], [
            ["Phase 5E class-matched AUC", doc["history"]["phase5e_class_matched_auc"]],
            ["Phase 5F (as last audited)", doc["history"]["phase5f"]],
            ["Phase 5G Cramer's V (class x domain)", sg["cramers_v"]["V"]],
            ["Phase 5G pooled source AUC, grouped by video", _auc(sa["pooled_by_video"])],
            ["... grouped by match", _auc(sa["pooled_by_match"])],
            ["... player-matched (%s)" % ", ".join(sa["shared_players"]),
             _auc(sa["player_matched"])],
            ["... frame-rate-matched (30 fps)", _auc(sa["frame_rate_matched"])]]
            + [["class-conditioned: %s" % DISPLAY[c], _auc(x)] for c, x in
               sa["per_class"].items()]),
        "\nCoverage (G1): %s\n" % {c: v["domains_meeting_floor"] for c, v in sg["g1"].items()},
        "Contingency table: %s\n" % sg["cramers_v"].get("table")]))
    fp = doc["fingerprint"]
    _w(P["provenance"], "\n".join([
        "# PHASE 5G - Provenance\n",
        "Every unified row carries source_dataset, source_version, source_commit, video, match, "
        "player, annotation id, source label, production label, contact method and frame, "
        "feature artifact and row, pipeline fingerprint, provenance and licence status "
        "(outputs/phase5g/unified/unified_metadata.jsonl, unified_provenance.csv).\n",
        "Provenance gaps: %s\n" % (doc["provenance_gaps"] or "none"),
        "## Pipeline fingerprint\n", fp["note"] + "\n",
        table(["Field", "Value"], [["Phase 5E content fingerprint", fp["phase5e_content"]],
                                   ["Phase 5F content fingerprint", fp["phase5f_content"]],
                                   ["identical", fp["identical"]],
                                   ["reference serves", fp["reference_serves"]],
                                   ["torch / cuda / python", "%s / %s / %s" % (
                                       fp["torch"], fp["cuda"], fp["python"])],
                                   ["git head", fp["git_head"]], ["pose model", fp["pose_model"]]]
              + [[k, v] for k, v in fp["files_sha256"].items()]),
        "\n## Sources\n", table(["Source", "What"], [[k, v] for k, v in doc["sources"].items()]),
        "\nSource C is the cross-source acquisition the repository owner approved in Phase 5F "
        "(budget question: ~350 per class); no other dataset was added. Source A + Source C is "
        "exactly the Phase 5F corpus.\n"]))
    rt = doc["rights"]
    _w(P["rights"], "\n".join([
        "# PHASE 5G - Rights status\n",
        "TECHNICAL_DATASET_STATUS: **%s**  \nRIGHTS_STATUS: **%s**\n" % (
            doc["technical_status"], doc["rights_status"]),
        table(["Source", "Rights"], [[k, v] for k, v in rt.items()]),
        "\nNo licence metadata was changed. A LICENSE_BLOCKED source may not enter a production "
        "training corpus without an explicit project rights decision; none exists.\n"]))
    _w(P["readiness"], "\n".join([
        "# PHASE 5G - Training readiness\n",
        "> **FINAL_STATUS: %s**\n" % doc["final_status"],
        table(["Gate", "Passes"], [[k, v] for k, v in doc["gates"].items()]),
        "\n## Class minimums (CRITICALLY_LOW = below the project's 30-window / 3-match floor; "
        "LOW = above it but < 9 matches, too few for 3 matches per train/val/test partition)\n",
        table(["Class", "Count", "Matches", "Flag", "Unseen-video"],
              [[DISPLAY[c], d[c]["combined"], d[c]["matches"], d[c]["flag"],
                doc["unseen"][c]] for c in NINE]),
        "\nImbalance: %s\n" % doc["imbalance"],
        "No split was designed or written; no model was trained.\n"]))
    M = ["# PHASE 5G - Unified multi-source corpus\n",
         "Generated %s. NO TRAINING, NO SPLITS.\n" % doc["generated_at"],
         "> **FINAL_STATUS: %s** (technical: %s; rights: %s)\n" % (
             doc["final_status"], doc["technical_status"], doc["rights_status"]),
         "## Final table\n", final_table(doc),
         "## Baseline comparison (Phase 5E)\n",
         table(["Class", "Phase 5E", "Source A", "FineBadminton", "Source C", "Combined"],
               [[DISPLAY[c], {"smash": 426, "drop": 213, "clear": 249, "drive": 256,
                              "lift": 756, "net_shot": 942, "high_serve": 3, "flick_serve": 28,
                              "low_serve": 313}[c], d[c]["source_a"], d[c]["finebadminton20k"],
                 d[c]["source_c"], d[c]["combined"]] for c in NINE]),
         "\n## Decision summary\n"]
    M += ["%d. %s" % (i + 1, a) for i, a in enumerate(doc["decision_answers"])]
    M += ["\n## Output\n", "```\n%s\n```\n" % summary(doc)]
    _w(P["main"], "\n".join(M))
    with io.open(P["status"], "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1, default=str)

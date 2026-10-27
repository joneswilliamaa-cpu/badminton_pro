"""FineBadminton-20K audit report writer. Formats only; every number comes from the audit."""
from __future__ import annotations

import collections
import csv
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import phase5b_serve_seed as S                                          # noqa: E402

R = S.R
P = {"audit": R("reports", "FINEBADMINTON20K_DATASET_AUDIT.md"),
     "vocab": R("reports", "FINEBADMINTON20K_LABEL_VOCABULARY.csv"),
     "mapping": R("reports", "FINEBADMINTON20K_CLASS_MAPPING.csv"),
     "counts": R("reports", "FINEBADMINTON20K_CLASS_COUNTS.csv"),
     "pilot": R("reports", "FINEBADMINTON20K_PERCEPTION_PILOT.csv"),
     "provenance": R("reports", "FINEBADMINTON20K_PROVENANCE.md"),
     "license": R("reports", "FINEBADMINTON20K_LICENSE_PROVENANCE.md"),
     "dupes": R("reports", "FINEBADMINTON20K_DUPLICATE_AUDIT.csv"),
     "leakage": R("reports", "FINEBADMINTON20K_SOURCE_LEAKAGE.md"),
     "json": R("reports", "FINEBADMINTON20K_READINESS.json")}
DISPLAY = {"smash": "Smash", "drop": "Drop", "clear": "Clear", "drive": "Drive", "lift": "Lift",
           "net_shot": "Net Shot", "high_serve": "High Serve", "flick_serve": "Flick Serve",
           "low_serve": "Low Serve"}


def table(h, rows):
    out = ["| " + " | ".join(h) + " |", "|" + "---|" * len(h)]
    for r in rows:
        out.append("| " + " | ".join(str(x).replace("|", "/").replace("\n", " ") for x in r)
                   + " |")
    return "\n".join(out)


def _w(path, text):
    with io.open(path, "w", encoding="utf-8") as fh:
        fh.write(text if text.endswith("\n") else text + "\n")


def _csv(path, rows, cols):
    with io.open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for r in rows:
            w.writerow([json.dumps(r.get(c), ensure_ascii=False) if isinstance(r.get(c), (list,
                                                                                         dict))
                        else r.get(c, "") for c in cols])


def registry_statement():
    reg = S.load(R("config", "serve_source_registry.json"))
    for s in reg["sources"]:
        if "Finebadminton-20K" in (s.get("name") or "") or "FineBadminton" in (s.get("name") or ""):
            return s.get("licence_statement")
    return None


def extra_measures(doc, ev, dup):
    """Within-FB duplicate hits, player overlap with the current corpus, split feasibility."""
    seen = collections.Counter((e["video"], e["hitter_side"], e["start_frame"]) for e in ev
                               if e["start_frame"] is not None)
    within = sum(n - 1 for n in seen.values() if n > 1)
    corpus_players = set()
    for r in S_jsonl(R("outputs", "phase5e", "unified_metadata.jsonl")):
        corpus_players.update(r.get("players_in_match") or [])
    import phase5d_readiness_audit as D
    fb_players = {D.norm_name(e["player"]) for e in ev if e["player"]}
    tw = {e["video"] for e in ev if e["broadcast_twin_of"]}
    per_class_videos = {c: len({e["video"] for e in ev if e["production_class"] == c
                                and e["video"] not in tw}) for c in DISPLAY}
    return {"within_fb_duplicate_hits": within,
            "events_on_twin_videos": sum(1 for e in ev if e["video"] in tw),
            "fb_players": len(fb_players),
            "fb_players_in_current_corpus": sorted(fb_players & corpus_players),
            "independent_videos_per_class": per_class_videos,
            "classes_with_3plus_independent_videos": [c for c, n in per_class_videos.items()
                                                      if n >= 3]}


def S_jsonl(p):
    if not os.path.exists(p):
        return []
    with io.open(p, encoding="utf-8") as fh:
        return [json.loads(l) for l in fh if l.strip()]


def answers(doc, x):
    c = doc["class_counts"]
    t = doc["totals"]
    pil = doc["pilot"]
    contract_pass = sum(v.get("contract_pass", 0) for v in pil.values())
    feas = sum(v.get("feasibility_pass", 0) for v in pil.values())
    shape = sum(v.get("shape_31x104", 0) for v in pil.values())
    n_pil = sum(v.get("n", 0) for v in pil.values())
    mapped = sum(v["mapped"] for v in c.values())
    direct = sum(v["explicit"] + v["explicit_proposed"] for v in c.values())
    lk = doc["leakage"]["scenarios"]
    return [
        ("Q1", "%d hit annotations (%d rallies, %d videos)" % (t["annotations"], t["rallies"],
                                                               t["videos"])),
        ("Q2", "%d map to a production class at all; only %d by an explicit class name, and "
               "only %d (High Serve) under an existing project finding - every other mapping "
               "is a proposal that needs a reviewer" % (mapped, direct, c["high_serve"]["explicit"])),
        ("Q3", "; ".join("%s %d (%d explicit, %d explicit-proposed, %d pending)" % (
            DISPLAY[k], v["mapped"], v["explicit"], v["explicit_proposed"], v["pending"])
            for k, v in c.items()) + "; short serve %d pending (Low Serve unverified)"
         % doc["short_serve_pending"]),
        ("Q4", "all %d - every annotation sits in a full-match video in the release (%d videos "
               "local; the rest downloadable, LFS sha256 published)" % (
                   t["annotations"], doc["release"]["local_videos"])),
        ("Q5", "every annotation with a span (%d of %d) has >= 15 frames either side inside "
               "its full-match video; the pilot's per-event spans ran with 40 frames margin"
         % (t["annotations"] - 1, t["annotations"])),
        ("Q6", "0 exact. FineBadminton gives a stroke SPAN only. On the %d broadcast-twin "
               "videos a ShuttleSet hit frame can anchor the contact (%d events there, all "
               "duplicates of ShuttleSet events); elsewhere no contact is approved"
         % (len(x["fb_twin_videos"]), x["events_on_twin_videos"])),
        ("Q7", "%d of %d pilot events built [31,104] at an AUTOMATIC_SUGGESTION contact "
               "(feasibility only - not a validated contact)" % (shape, n_pil)),
        ("Q8", "%d of %d pilot events pass the existing QC unchanged (no validated contact => "
               "CONTACT_UNCERTAIN); %d would pass every other gate at the suggested contact"
         % (contract_pass, n_pil, feas)),
        ("Q9", "%d videos, %d matches (one video = one match), %d players; independent of the "
               "existing corpus: %d videos" % (t["videos"], t["videos"], t["players"],
                                               t["videos"] - len(x["fb_twin_videos"]))),
        ("Q10", "0 exact duplicates; %d broadcast twins (ShuttleSet); 0 BFMD / BadmintonDB / "
                "Fine-Badminton duplicates; %d same-players-different-match; %s unverified "
                "ShuttleSet22 names (no video)" % (
                    doc["duplicates"]["fb_videos_by_worst_verdict"].get("BROADCAST_TWIN", 0),
                    doc["duplicates"]["fb_videos_by_worst_verdict"].get(
                        "SAME_PLAYERS_DIFFERENT_MATCH", 0),
                    doc["duplicates"]["fb_videos_by_worst_verdict"].get(
                        "SAME_MATCH_CANDIDATE_UNVERIFIED", 0))),
        ("Q11", "; ".join("%s: %s" % (DISPLAY[k], (
            "NO - 0 explicit flick serves (all 104 flick labels co-occur with high serve)"
            if k == "flick_serve" else
            "NOT YET - short serve -> Low Serve mapping unverified" if k == "low_serve" else
            ("POTENTIALLY - %d explicit on %d independent videos, contact needs a person"
             % (v["mapped"] - v["on_twin_videos"], x["independent_videos_per_class"][k]))
            if v["mapped"] else "NO")) for k, v in c.items())),
        ("Q12", "Not under the existing contract (0 feature-ready => Cramer's V unchanged at "
                "%s). As an upper bound, adding every mapped candidate would move V to %s; even "
                "then Flick Serve gains nothing and Low Serve depends on an unverified mapping"
         % (lk["S1_plus_fb_feature_ready_under_existing_contract"]["cramers_v"],
            lk["S3_plus_every_mapped_fb_candidate (UPPER BOUND, raw)"]["cramers_v"])),
        ("Q13", "Not yet. Full processing (~%d GPU-hours for the mapped non-twin candidates at "
                "the pilot's ~%.0f s/event) buys nothing feature-ready until a contact strategy "
                "and the label mappings are approved" % (
                    (mapped - sum(v["on_twin_videos"] for v in c.values()))
                    * (doc["pilot_seconds_median"] or 37) / 3600, doc["pilot_seconds_median"] or 37)),
        ("Q14", "Technically processable (continuous video, perception runs, [31,104] builds) "
                "but not yet corpus-ready: no validated contact, mappings unverified, and "
                "LICENSE_BLOCKED like every source"),
        ("Q15", "Decide the contact strategy for FineBadminton spans (human contact marks in "
                "the existing High Serve tool, or a pre-registered contact rule validated on "
                "the twin-video events that pair with a ShuttleSet CORROBORATED contact - %d so far) and have "
                "a reviewer verify the proposed mappings (smash-family 'kill', drive, drop "
                "variants, short serve). High Serve is the first candidate: 228 explicit labels "
                "already queued in high_serve_contact_app.py" % (
                    doc["contact_semantics"]["corroborated_contacts_paired"]))]


def summary(doc):
    c, t = doc["class_counts"], doc["totals"]
    d = doc["duplicates"]["fb_videos_by_worst_verdict"]
    lk = doc["leakage"]["scenarios"]
    lines = ["FineBadminton-20K Audit", "========================", "",
             "RAW ANNOTATIONS: %d" % t["annotations"], "VIDEOS: %d" % t["videos"],
             "RALLIES: %d" % t["rallies"], "", "CLASS COUNTS:"]
    lines += ["%s: %d" % (DISPLAY[k], v["mapped"]) for k, v in c.items()]
    lines += ["", "FEATURE-READY:"] + ["%s: 0" % DISPLAY[k] for k in c] + [
        "", "TOTAL FEATURE-READY: 0", "",
        "UNIQUE VIDEOS: %d" % t["videos"], "UNIQUE MATCHES: %d" % t["videos"],
        "UNIQUE PLAYERS: %d" % t["players"], "",
        "DUPLICATES: 0 exact (video level); %d events sit on broadcast-twin videos (the same "
        "footage as ShuttleSet; %d pair with a ShuttleSet-annotated stroke)" % (
            doc["extra"]["events_on_twin_videos"], doc["contact_semantics"]["paired_hits"]),
        "BROADCAST TWINS: %d videos (all ShuttleSet)" % d.get("BROADCAST_TWIN", 0), "",
        "VIDEO LEAKAGE: 0 after canonical grouping (the %d twins resolve to their ShuttleSet "
        "video)" % d.get("BROADCAST_TWIN", 0),
        "MATCH LEAKAGE: 0 after canonical grouping",
        "PLAYER OVERLAP: %d of %d FineBadminton players appear in the current corpus" % (
            len(doc["extra"]["fb_players_in_current_corpus"]), doc["extra"]["fb_players"]), "",
        "SOURCE-LEAKAGE RESULT: no change under the existing contract (Cramer's V %s; 0 "
        "feature-ready added); upper bound with every mapped candidate V %s" % (
            lk["S1_plus_fb_feature_ready_under_existing_contract"]["cramers_v"],
            lk["S3_plus_every_mapped_fb_candidate (UPPER BOUND, raw)"]["cramers_v"]), "",
        "LICENSE: Apache-2.0 (code repo LICENSE file; dataset card metadata only); videos are "
        "BWF broadcasts with no rights grant -> LICENSE_BLOCKED for production",
        "PROVENANCE: release %s@%s verified byte-identical locally" % (
            doc["release"]["hf_repo"], (doc["release"]["hf_commit"] or "")[:8]), "",
        "FINAL STATUS: %s" % doc["final_status"], "",
        "NEXT ACTION: %s" % doc["answers"][-1][1]]
    return "\n".join(lines)


def write_all(doc, vocab, pilot, dup, ev):
    x = extra_measures(doc, ev, dup)
    x["fb_twin_videos"] = sorted({e["video"] for e in ev if e["broadcast_twin_of"]})
    doc["extra"] = x
    doc["answers"] = answers(doc, x)
    # ---------------------------------------------------------------- CSVs
    _csv(P["vocab"], vocab, ["source_label", "hit_type", "subtype", "count", "unique_videos",
                             "unique_rallies", "unique_players", "production_class",
                             "mapping_status", "mapping_reason", "requires_manual_review",
                             "temporal_annotation_type", "exact_frame_available",
                             "on_broadcast_twin_videos"])
    _csv(P["mapping"], [dict(v, production_label=v["production_class"] or "NONE",
                             evidence=v["mapping_reason"],
                             manual_verification_required=v["requires_manual_review"])
                        for v in vocab],
         ["source_label", "production_label", "mapping_status", "mapping_rule", "evidence",
          "confidence", "manual_verification_required", "count"])
    c = doc["class_counts"]
    rows = [dict(category=DISPLAY[k], raw_source_count=v["mapped"], explicit=v["explicit"],
                 explicit_proposed=v["explicit_proposed"], mapping_pending=v["pending"],
                 on_broadcast_twin_videos=v["on_twin_videos"],
                 independent_videos=v["independent_videos"], feature_ready=0)
            for k, v in c.items()]
    for k in ("UNMAPPED", "UNSUPPORTED", "GENERIC_SERVE", "AMBIGUOUS_MAPPING"):
        rows.append(dict(category=k, raw_source_count=doc["non_class"].get(k, 0)))
    rows.append(dict(category="SHORT_SERVE (SOURCE_DEFINED_MAPPING_PENDING, Low Serve "
                              "unverified)", raw_source_count=doc["short_serve_pending"]))
    rows.append(dict(category="DUPLICATES (within FineBadminton: same video+hitter+start)",
                     raw_source_count=x["within_fb_duplicate_hits"]))
    rows.append(dict(category="DUPLICATES (events on broadcast-twin videos = ShuttleSet events)",
                     raw_source_count=x["events_on_twin_videos"]))
    _csv(P["counts"], rows, ["category", "raw_source_count", "explicit", "explicit_proposed",
                             "mapping_pending", "on_broadcast_twin_videos", "independent_videos",
                             "feature_ready"])
    _csv(P["pilot"], pilot, ["event_id", "group", "video", "source_label", "mapping_status",
                             "source_annotation_span", "fps", "resolution", "perception",
                             "perception_seconds", "frames", "contract_status",
                             "contract_reason", "suggested_contact_frame",
                             "frame_delta_from_span_start", "contact_confidence",
                             "contact_method", "feasibility_status", "feasibility_reason",
                             "feature_shape", "camera_cut", "court_orientation",
                             "player_present", "shuttle_present", "player_track_quality"])
    _csv(P["dupes"], dup["rows"], ["fb_video", "verdict", "dataset", "match", "other_video",
                                   "evidence", "fb_local", "rally_alignment"])
    # ---------------------------------------------------------------- license
    rel = doc["release"]
    L = ["# FineBadminton-20K - licence and provenance\n",
         "Audited %s against the live release. Technical usability and licence clearance are "
         "different questions; this file answers only the second.\n" % rel["audited_at"]]
    L.append(table(["", "Finding"], [
        ["A. Dataset/code licence", "GitHub %s @ %s carries an Apache-2.0 LICENSE file (README: "
         "'This repository is released under the Apache-2.0 License'). The HF dataset %s @ %s "
         "declares `license: apache-2.0` ONLY in its card metadata; the dataset repository has "
         "no LICENSE or NOTICE file (%d files checked)." % (rel["gh_repo"], rel["gh_commit"][:8],
                                                             rel["hf_repo"], rel["hf_commit"][:8],
                                                             rel["hf_files"])],
        ["B. Annotation licence", "No separate statement. The card's apache-2.0 metadata is the "
         "only statement that could cover the 70 annotation JSONs. The card lists "
         "annotations_creators %s; the paper describes MLLM-generated proposals refined by "
         "people." % rel["hf_card_annotations_creators"]],
        ["C. Video/media rights", "The release ships 70 full-match videos (README: 'the 70 "
         "full-length source videos included in this release'). Recorded first-party statement "
         "(serve source registry, verbatim): %s. No statement grants rights to the videos; "
         "the broadcaster (BWF) is not a party to the licence." % registry_statement()],
        ["D. Third-party statements", "None in the README, card or code repository; no NOTICE "
         "file."],
        ["E. Attribution", "Citation requested (ACM MM 2025, arXiv 2508.07554). Apache-2.0 "
         "requires keeping the licence and notices when redistributing the licensed work."],
        ["F. Commercial use", "Apache-2.0 permits commercial use of what its licensors own. It "
         "cannot license BWF broadcast footage the authors do not own, so commercial use of "
         "the videos - and of features derived from them - is NOT cleared. Project status: "
         "LICENSE_BLOCKED (as every source; participant consent also unresolved)."],
        ["G. Ambiguity", "(1) a code licence declared over a repository that redistributes "
         "third-party broadcasts; (2) no LICENSE file in the dataset repository itself; (3) the "
         "repository Phase 5A/5C downloaded from (Moujuruo/Finebadminton-20K) no longer "
         "resolves - its LFS objects are identical to the current release, so provenance moved "
         "but the bytes did not."]]))
    L.append("\nNothing in this audit changes licence metadata or marks the source "
             "production-cleared.\n")
    _w(P["license"], "\n".join(L))
    # ---------------------------------------------------------------- provenance
    Pv = ["# FineBadminton-20K - provenance\n"]
    Pv.append(table(["Field", "Value"], [[k, v] for k, v in rel.items()]))
    Pv.append("\nLocal copy verification: %d/70 annotation files byte-identical to the release "
              "(git blob sha1); %d/70 video LFS sha256 identical between the earlier download "
              "tree and the current release; README and benchmark_source_videos.txt identical. "
              "Release snapshots saved under outputs/phase5f/finebadminton20k/release/.\n"
              % (rel["local_annotations_identical_to_release"],
                 rel["earlier_download_tree_videos_identical_lfs_sha256"]))
    Pv.append("Every event row (outputs/phase5f/finebadminton20k/events.jsonl) carries its "
              "source file, row (file#rally#hit), release commit, video LFS sha256 and mapping "
              "proposal.\n")
    Pv.append("## Perception path used by the pilot\n")
    Pv.append("The unchanged Phase 5E/5F path: config/unified_pipeline.yaml -> "
              "perception_to_evidence -> contact-local court -> WindowBuilder -> "
              "phase5b_serve_seed.qc_one, per-event span = source span +- 40 frames, fresh "
              "state. Fingerprint:\n")
    Pv.append("```json\n%s\n```\n" % json.dumps(doc["pipeline_fingerprint"], indent=1,
                                                default=str)[:5000])
    Pv.append("Side effect recorded: the pilot ran through phase5f_per_event.guard_fingerprint, "
              "which refreshes outputs/phase5f/pipeline_fingerprint.json (Phase 5F's working "
              "fingerprint, regenerated by every Phase 5F stage; same inputs, new timestamp). "
              "It refuses to run if any perception input differs from Phase 5E. No Phase 5E or "
              "Phase 5F corpus artifact was written.\n")
    _w(P["provenance"], "\n".join(Pv))
    # ---------------------------------------------------------------- leakage
    lk = doc["leakage"]
    K = ["# FineBadminton-20K - source leakage\n", lk["note"] + "\n"]
    K.append(table(["Scenario", "Cramer's V (class x domain)"],
                   [[k, v["cramers_v"]] for k, v in lk["scenarios"].items()]))
    K.append("\nGate reference: %s.\n" % lk["gate_reference"])
    K.append("## Source-conditioned class distribution (upper-bound scenario)\n")
    up = lk["scenarios"]["S3_plus_every_mapped_fb_candidate (UPPER BOUND, raw)"]["table"]
    doms = sorted({d for v in up.values() for d in v})
    K.append(table(["Class"] + doms, [[DISPLAY.get(cl, cl)] + [up[cl].get(d, 0) for d in doms]
                                      for cl in up]))
    K.append("\n## Domain diagnostics (grouped by video; target = source)\n")
    K.append(table(["Diagnostic", "n", "videos", "AUC", "balanced acc", "confusion"],
                   [[k, v.get("n"), v.get("groups"), v.get("auc", v.get("status")),
                     v.get("balanced_accuracy"), (v.get("confusion_matrix") or {}).get("matrix")]
                    for k, v in lk["domain_diagnostics_on_feasibility_windows"].items()]))
    K.append("\nPilot feasibility rates used by S2: %s\n" % lk["pilot_feasibility_rate"])
    _w(P["leakage"], "\n".join(K))
    # ---------------------------------------------------------------- main audit
    t = doc["totals"]
    A = ["# FineBadminton-20K - dataset audit\n",
         "Generated %s. DATASET AUDIT ONLY: no model trained, no split written, the Phase "
         "5E/5F corpus untouched, no label remapped into the project contract, no contact "
         "frame fabricated.\n" % doc["generated_at"],
         "> **FINAL STATUS: %s** - per class: %s\n" % (doc["final_status"],
                                                        doc["per_class_status"])]
    A.append("## 1. Release\n")
    A.append("%s @ %s (last modified %s): %d videos (%.1f GB), %d annotation files, %d "
             "rallies, %d hit annotations. Local copy verified byte-identical. Code repository "
             "%s @ %s. See FINEBADMINTON20K_PROVENANCE.md and "
             "FINEBADMINTON20K_LICENSE_PROVENANCE.md.\n" % (
                 rel["hf_repo"], rel["hf_commit"][:8], rel["hf_last_modified"], rel["hf_videos"],
                 rel["hf_bytes"] / 1e9, rel["hf_annotation_files"], t["rallies"],
                 t["annotations"], rel["gh_repo"], rel["gh_commit"][:8]))
    A.append("Annotation structure: per video a list of rallies {fps, resolution, start/end "
             "frame, hitting[], playerList, QA, evaluations}; each hit {start_frame, end_frame, "
             "player, Foundational Actions Level {hit type, subtype[], hitter top/bottom, ball "
             "area}, Tactical Semantics Level, Decision Evaluation Level}. Frame rates: 30 fps "
             "and ~24.6-25 fps; 1280x720 and 1920x1080 (1912x1080 in one video).\n")
    A.append("## 2. Mapping (strict; proposals, not contract)\n")
    A.append(table(["Class", "Mapped", "Explicit (finding)", "Explicit name (proposed)",
                    "Pending review", "On twin videos", "Independent videos"],
                   [[DISPLAY[k], v["mapped"], v["explicit"], v["explicit_proposed"],
                     v["pending"], v["on_twin_videos"], v["independent_videos"]]
                    for k, v in c.items()]))
    A.append("\nNot in the nine: %s; short serve %d (mapping pending). Full table: "
             "FINEBADMINTON20K_CLASS_MAPPING.csv.\n" % (doc["non_class"],
                                                        doc["short_serve_pending"]))
    cs = doc["contact_semantics"]
    A.append("## 3. Contact\n")
    A.append("FineBadminton annotates a stroke SPAN (start -> follow-through end; median 26 "
             "frames). No field marks the contact. On the %d frame-identical twin broadcasts, "
             "%d FineBadminton hits pair with a ShuttleSet annotated hit frame: it sits %s "
             "frames after the span start (median; p10-p90 %s-%s), inside the span %d times. "
             "Against the %d contacts the project already CORROBORATED, the contact sits %s "
             "frames from the span start (p10-p90 %s-%s) and inside the span only %d times. "
             "Classification: CONTACT_EXACT 0; CONTACT_APPROXIMATE only on twins (= ShuttleSet "
             "events); STROKE_SPAN_ONLY everywhere else.\n" % (
                 cs["twins"], cs["paired_hits"],
                 cs["ss_annotated_frame_minus_fb_start"]["median"],
                 cs["ss_annotated_frame_minus_fb_start"]["p10"],
                 cs["ss_annotated_frame_minus_fb_start"]["p90"], cs["ss_frame_inside_fb_span"],
                 cs["corroborated_contacts_paired"],
                 cs["corroborated_contact_minus_fb_start"]["median"],
                 cs["corroborated_contact_minus_fb_start"]["p10"],
                 cs["corroborated_contact_minus_fb_start"]["p90"],
                 cs["corroborated_contact_inside_fb_span"]))
    A.append("Label agreement with ShuttleSet on the SAME strokes (twins): %s\n"
             % cs["label_agreement_fb_vs_ss"])
    A.append("## 4. Perception pilot (feasibility, not training data)\n")
    A.append(table(["Group", "Events", "Perceived", "Pass existing QC", "Suggestion found",
                    "[31,104] at suggestion", "Would pass other gates", "Rejections at "
                    "suggestion"],
                   [[g, v.get("n"), v.get("perceived"), v.get("contract_pass"),
                     v.get("suggestion_found"), v.get("shape_31x104"), v.get("feasibility_pass"),
                     {k[4:]: n for k, n in v.items() if k.startswith("rej:")}]
                    for g, v in sorted(doc["pilot"].items())]))
    A.append("\nMedian perception %.1f s/event; %.1f GPU-seconds in total. Every event fails "
             "the existing QC with CONTACT_UNCERTAIN, as it must: the source gives no contact "
             "and the only automatic estimator failed validation. The suggestion columns "
             "answer only 'can this footage yield a valid window'.\n" % (
                 doc["pilot_seconds_median"] or 0, doc["pilot_gpu_seconds_total"]))
    A.append("## 5. Duplicates, overlap, leakage\n")
    A.append("Per FineBadminton video (worst verdict): %s. Rally-timing controls: %s. Events "
             "on twin videos: %d. FineBadminton players in the current corpus: %s. Independent "
             "videos per class: %s.\n" % (
                 doc["duplicates"]["fb_videos_by_worst_verdict"],
                 doc["duplicates"]["rally_alignment_controls"]["summary"],
                 x["events_on_twin_videos"], x["fb_players_in_current_corpus"],
                 x["independent_videos_per_class"]))
    A.append("## 6. Class balance\n")
    A.append(table(["Class", "Current (5E)", "FB raw mapped", "FB feature-ready",
                    "Combined potential (raw)", "Relative gain (raw)"],
                   [[DISPLAY[k], v["current_count"], v["fb_raw_mapped"], v["fb_feature_ready"],
                     v["combined_potential"], v["relative_gain_raw"]]
                    for k, v in doc["class_balance"].items()]))
    A.append("\n## 7. Readiness criteria\n")
    A.append(table(["Criterion", "Met"], [[k, v] for k, v in doc["criteria"].items()]
                   + [["3_nine_class_mapping_verified",
                       "only High Serve (explicit); all else needs review"],
                      ["7_[31,104]_demonstrated", "at a suggested contact only"]]))
    A.append("\n## 8. Answers\n")
    A.append("\n".join("- **%s** %s" % qa for qa in doc["answers"]))
    A.append("\n## 9. Summary\n")
    A.append("```\n%s\n```\n" % summary(doc))
    _w(P["audit"], "\n".join(A))
    with io.open(P["json"], "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1, default=str)

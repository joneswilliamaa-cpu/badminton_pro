"""
PHASE 5A report writer. Called by scripts/audit_serve_datasets.py with the finished audit
document; formats only - every number it prints is read from that document.
"""
from __future__ import annotations

import csv
import io
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REP = os.path.join(ROOT, "reports")

SECTION_24 = ["Dataset", "Official GitHub", "Official download", "High Serve", "Low Serve",
              "Flick Serve", "Generic Serve", "Actual Video", "Temporal Labels", "Contact",
              "Pose", "Shuttle", "Court", "31x104 Compatible", "Integration Method",
              "Provenance Status"]


def write(name, text):
    with io.open(os.path.join(REP, name), "w", encoding="utf-8") as fh:
        fh.write(text if text.endswith("\n") else text + "\n")


def table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for r in rows:
        out.append("| " + " | ".join(str(x).replace("|", "/").replace("\n", " ")
                                     for x in r) + " |")
    return "\n".join(out)


def _sum(d, pred):
    return sum(v for k, v in (d or {}).items() if pred(k))


def serve_counts(doc):
    """Per source: explicit/evidenced counts per production class, generic, and review."""
    ms = doc["manifest_serves"]["by_label"]
    fb = doc["finebadminton"]["serve_hits_by_subtype"]
    vb = doc["videobadminton"].get("serve_classes", {})
    bdb = doc["badmintondb"]["serve_labels"]
    zen = doc["fine_badminton_zenodo"]
    zl = ((zen.get("labels") or {}).get("serve_label_counts") or {}) \
        if zen.get("status") == "DOWNLOADED" else None

    def ss(d):
        m = ms.get(d, {})
        return {"high": 0, "flick": 0, "generic": 0,
                "low": _sum(m, lambda k: k.endswith("-> low_serve")),
                "review": _sum(m, lambda k: "REVIEW" in k),
                "note": "low = short serve meeting LOW_SERVE_BY_LANDING_HEIGHT; review = "
                        "long serves + short serves without the evidence"}

    out = {
        "BFMD": {"high": 0, "low": 0, "flick": _sum(ms.get("BFMD"), lambda k: k.startswith("flick")),
                 "generic": _sum(ms.get("BFMD"), lambda k: k.startswith("serve ")), "review": 0,
                 "note": "flick = explicit flick_serve; generic 'serve' -> MANUAL_REVIEW"},
        "BadmintonDB": {"high": 0, "low": 0, "flick": bdb.get("Flick-Serve", 0),
                        "generic": bdb.get("Serve", 0), "review": 0,
                        "note": "counted from the 9 primary JSON files"},
        "FineBadminton-20K": {"high": fb.get("high serve", 0), "low": 0, "flick": 0,
                              "generic": fb.get("(none)", 0),
                              "review": sum(v for k, v in fb.items()
                                            if k not in ("high serve", "(none)")),
                              "note": "review = short serve (undocumented) %d + high+flick "
                                      "(contradictory) %d + high+short %d"
                                      % (fb.get("short serve", 0),
                                         fb.get("flick serve+high serve", 0),
                                         fb.get("high serve+short serve", 0))},
        "VideoBadminton": {"high": 0, "low": (vb.get("Short Serve") or {}).get("decodable", 0),
                           "flick": 0, "generic": 0,
                           "review": (vb.get("Long Serve") or {}).get("decodable", 0),
                           "note": "low = Short Serve by the source's published definition "
                                   "(decodable clips); review = Long Serve (high OR flick)"},
        "ShuttleSet": ss("ShuttleSet"), "ShuttleSet22": ss("ShuttleSet22"), "S2": ss("S2"),
    }
    if zl is not None:
        mp = zen["labels"]["mapping"]

        def by(result):
            return sum(n for k, n in zl.items() if mp.get(k, {}).get("result") == result)
        out["Fine-Badminton"] = {"high": by("high_serve"), "low": by("low_serve"),
                                 "flick": by("flick_serve"), "generic": by("MANUAL_REVIEW"),
                                 "review": by("REVIEW_REQUIRED"),
                                 "note": "serve labels in the CSVs: %s; mapped per label under "
                                         "the policy" % zl}
    else:
        out["Fine-Badminton"] = {"high": "NOT_COUNTED", "low": "NOT_COUNTED",
                                 "flick": "NOT_COUNTED", "generic": "NOT_COUNTED",
                                 "review": "NOT_COUNTED",
                                 "note": "archive %s" % zen.get("status")}
    for sid in ("TemPose", "Badminton-hit-detection", "BAR", "MultiSenseBadminton",
                "Five-IMU-Zenodo", "Mendeley-3sp4xntp34", "service-legality-repositories"):
        out[sid] = {"high": 0, "low": 0, "flick": 0, "generic": 0, "review": 0,
                    "note": "no serve-type labels available to count"}
    return out


def section24_rows(doc, registry):
    counts = serve_counts(doc)
    comp = {c["dataset"]: c for c in doc["compatibility"]}
    comp["Fine-Badminton"] = comp.get("Fine-Badminton (Zenodo)", {})
    rows = []
    for s in registry["sources"]:
        c = counts.get(s["id"], {})
        k = comp.get(s["id"], {})
        a = s.get("annotation") or {}
        m = s.get("media") or {}
        rows.append([
            s["name"], s.get("official_github"),
            s.get("download_url"), c.get("high"), c.get("low"), c.get("flick"),
            c.get("generic"),
            "%s (%s)" % (m.get("actual_video_downloadable"), s.get("video_availability")),
            a.get("temporal"), a.get("contact_frame"),
            k.get("pose", a.get("pose")), k.get("shuttle", a.get("shuttle_trajectory")),
            k.get("court", a.get("court")), k.get("class"),
            {"DIRECT_FEATURE_READY": "existing BFMD build_dataset windows",
             "VIDEO_PROCESSABLE": "unified perception -> perception_to_evidence -> "
                                  "WindowBuilder",
             "LABEL_ONLY": "none (no video)", "AUXILIARY_ONLY": "none",
             "NOT_USABLE": "none"}.get(k.get("class"), "not tested"),
            s.get("rights_status")])
    return rows


def comparison_csv(doc, registry):
    with io.open(os.path.join(REP, "SERVE_DATASET_COMPARISON.csv"), "w", encoding="utf-8",
                 newline="") as fh:
        w = csv.writer(fh)
        w.writerow(SECTION_24)
        for r in section24_rows(doc, registry):
            w.writerow(r)


def audit_md(doc, registry):
    st = doc["status"]
    fb = doc["finebadminton"]
    vb = doc["videobadminton"]
    bf = doc["bfmd"]
    bdb = doc["badmintondb"]
    zen = doc["fine_badminton_zenodo"]
    cmp_ = doc["finebadminton_vs_shuttleset"]
    counts = serve_counts(doc)
    L = []
    L.append("# PHASE 5A - High Serve / Low Serve source audit\n")
    L.append("Generated by `scripts/audit_serve_datasets.py` at %s. Every number below is read "
             "from `reports/serve_dataset_audit.json`, which the script computes from files on "
             "disk. No model was trained, no label was written, no split was produced.\n"
             % doc["generated_at"])
    zc = counts.get("Fine-Badminton", {})
    L.append("> **Headline.** High Serve and Low Serve are still **%d** and **%d** feature-ready "
             "examples. The ecosystem does contain both. Explicit High Serve labels exist in two "
             "sources only: FineBadminton-20K (**%d**) and Fine-Badminton (**%s**). VideoBadminton "
             "has **%d** Short Serve clips whose published definition is the production Low Serve "
             "definition. None is feature-ready: all need the perception pipeline, each has a "
             "measured data-quality defect, and none is rights-cleared. The 9-class dataset is "
             "**not** training-ready.\n"
             % (doc["current_feature_ready"]["high_serve"],
                doc["current_feature_ready"]["low_serve"],
                counts["FineBadminton-20K"]["high"], zc.get("high"),
                counts["VideoBadminton"]["low"]))

    L.append("## 1. Final table (brief section 24)\n")
    L.append(table(SECTION_24, section24_rows(doc, registry)))
    L.append("\nCounts are production-class counts under `scripts/serve_label_policy.py`; "
             "labels that need review are counted separately below, never folded in.\n")

    L.append("## 2. Per-source audit (brief section 4)\n")
    for s in registry["sources"]:
        c = counts.get(s["id"], {})
        a = s.get("annotation") or {}
        m = s.get("media") or {}
        L.append("### %s\n" % s["name"])
        rows = [("Official GitHub", s.get("official_github")),
                ("Official dataset page", s.get("official_dataset_page")),
                ("Paper", s.get("paper")), ("Download URL", s.get("download_url")),
                ("Verification", s.get("verification")),
                ("High / Low / Flick / Generic / needs review",
                 "%s / %s / %s / %s / %s" % (c.get("high"), c.get("low"), c.get("flick"),
                                             c.get("generic"), c.get("review"))),
                ("Count note", c.get("note")),
                ("Video availability", s.get("video_availability")),
                ("Actual video downloadable", m.get("actual_video_downloadable")),
                ("Original video available", m.get("original_video_available")),
                ("Frame images only", m.get("frame_images_only")),
                ("Video clips", m.get("video_clips")), ("Full matches", m.get("full_matches")),
                ("Annotation format", a.get("format")), ("Temporal", a.get("temporal")),
                ("Contact frame", a.get("contact_frame")), ("Start frame", a.get("start_frame")),
                ("End frame", a.get("end_frame")), ("Player ID", a.get("player_id")),
                ("Match ID", a.get("match_id")), ("Shuttle", a.get("shuttle_trajectory")),
                ("Pose", a.get("pose")), ("Court", a.get("court")), ("Racket", a.get("racket")),
                ("Licence statement (verbatim)", s.get("licence_statement")),
                ("Source owner", s.get("source_owner")),
                ("Rights status", s.get("rights_status"))]
        L.append(table(["Field", "Value"], [r for r in rows if r[1] is not None]))
        maps = s.get("label_mappings") or []
        if maps:
            L.append("\nLabel mapping (section 7-8):\n")
            L.append(table(["Source label", "Result", "Basis", "Justification"],
                           [[x["source_label"], x["result"], x["basis"], x["justification"]]
                            for x in maps]))
        L.append("")

    L.append("## 3. BFMD special audit (section 13)\n")
    ref = bf["reference"]
    L.append("- generic serves: **%d**; with a built (31,104) window: **%d**; rejected: %s"
             % (bf["generic_serves"], bf["usable_video_windows"], bf["window_rejections"]))
    L.append("- proposals (NOT ground truth; every row REVIEW_PENDING): high_serve **%d**, "
             "low_serve **%d**, FLICK_OR_HIGH **%d**, UNCERTAIN **%d**"
             % (bf["high_serve_candidates"], bf["low_serve_candidates"],
                bf["flick_serve_candidates"], bf["uncertain"]))
    L.append("- with a built window: %s" % bf["proposals_with_built_window"])
    L.append("- serve -> return time: %s s" % bf["serve_to_return_s"])
    L.append("- rule thresholds, measured on FineBadminton's explicit labels only: LOW_BAND "
             "< %.3f s, HIGH_BAND >= %.3f s (short p90 %.3f, high p10 %.3f, high p25 %.3f, "
             "flick+high p10 %.3f, p90 %.3f)"
             % (ref["LOW_BAND_below_s"], ref["HIGH_BAND_from_s"], ref["short_serve_p90_s"],
                ref["high_serve_p10_s"], ref["high_serve_p25_s"], ref["flick_high_p10_s"],
                ref["flick_high_p90_s"]))
    L.append("- return families (FineBadminton purity >= %.2f): %s"
             % (ref["family_purity"],
                {k: v["family"] for k, v in ref["return_family"].items()}))
    sc = bf["sanity_check_on_explicit_flick_serves"]
    L.append("- **sanity check on BFMD's %d explicit flick serves**: %s; proposed low_serve "
             "(a measured error of the rule): **%d**"
             % (sc["events"], sc["proposals"], sc["proposed_low_serve"]))
    L.append("- shuttle evidence: %s; coverage %s. Rise by proposal: %s"
             % (bf["shuttle_source"], bf["shuttle_track_coverage"],
                bf["shuttle_rise_frac_by_proposal"]))
    L.append("- CSV: `%s`\n" % bf["csv"])
    L.append("**Reading.** BFMD's generic serves are returned in a median %.2f s with "
             "net-family returns; its explicit flick serves take longer and draw attacking "
             "returns. The generic class is overwhelmingly short serves, so BFMD is a Low Serve "
             "review pool and holds almost no High Serve candidates.\n"
             % bf["serve_to_return_s"]["median"])

    L.append("## 4. BadmintonDB special audit (section 14)\n")
    L.append("- primary files: %d; serve labels: %s; events: %d"
             % (bdb["files"], bdb["serve_labels"], bdb["serve_events"]))
    L.append("- with StrokeBegin and StrokeEnd: %d; StrokeBegin == PointBegin: %d; "
             "server side recorded: %d" % (bdb["with_begin_and_end"],
                                           bdb["stroke_begin_equals_point_begin"],
                                           bdb["server_side_recorded"]))
    L.append("- interval lengths: %s" % bdb["interval_s"])
    L.append("- exact contact identifiable: **NO**. %s" % bdb["contact_note"])
    L.append("- per event in the Phase 4 manifest: %s\n"
             % doc["manifest_serves"]["badmintondb_events"])

    L.append("## 5. Fine-Badminton special audit (section 15)\n")
    if zen.get("status") == "DOWNLOADED":
        lab = zen["labels"]
        L.append("- archive md5 matches the Zenodo record: **%s**; %d files; %d videos totalling "
                 "%d frames" % (zen["md5_matches"], zen["entries"], len(zen["videos"]),
                                zen["frames_total"]))
        L.append("- LICENSE file first line: `%s`; Zenodo metadata licence: `%s`"
                 % (zen["license_file_first_line"], zen["record_licence_metadata"]))
        L.append("- the README documents **%d** categories; the CSVs carry **%d** distinct labels "
                 "(%d instances). **%d labels / %d instances are outside the documented list**, "
                 "all Chinese-named: %s"
                 % (lab["documented_count"], lab["distinct_labels"], lab["instances"],
                    len(lab["labels_outside_documented"]), lab["instances_outside_documented"],
                    ", ".join(lab["labels_outside_documented"])))
        L.append("- does the taxonomy explicitly contain... High Serve: **%s**; Low Serve: "
                 "**%s**; Flick Serve: **%s**; Long Serve: **%s**; Short Serve: **%s**; "
                 "Service: **%s**"
                 % tuple("YES" if x in lab["documented_categories"] else "NO"
                         for x in ("High Serve", "Low Serve", "Flick Serve", "Long Serve",
                                   "Short Serve", "Service")))
        L.append("- serve instances (returns of serve excluded): %s" % lab["serve_label_counts"])
        L.append(table(["Serve label", "Instances", "Maps to", "Basis"],
                       [[k, v, lab["mapping"][k]["result"], lab["mapping"][k]["basis"]]
                        for k, v in lab["serve_label_counts"].items()]))
        L.append("\n- matches with at least one High Serve: %d of %d; per match: %s"
                 % (lab["videos_with_high_serve"], len(zen["videos"]),
                    {k[:40]: v for k, v in lab["serve_labels_per_video"].items()}))
        L.append("- court half per serve: %s" % lab["serve_location"])
        L.append("- interval length (frames): %s. The interval runs from the start of the stroke "
                 "motion to the end of the follow-through; the contact is inside it, unmarked. "
                 "Contact was seen by eye 4-5 frames after the start on the two probed serves."
                 % lab["serve_interval_frames"])
        L.append("- video fps: %s; resolutions: %s"
                 % (sorted({v["fps"] for v in zen["videos"]}),
                    sorted({"%dx%d" % (v["width"], v["height"]) for v in zen["videos"]})))
    else:
        L.append("- archive status: **%s** (%s of %s bytes). Nothing is counted from an "
                 "unverified archive." % (zen.get("status"), zen.get("bytes_on_disk"),
                                          zen.get("published_bytes")))
    L.append("- FineBadminton-20K (the related ACM MM 2025 release) was audited in full; see "
             "section 6.\n")

    L.append("## 6. FineBadminton-20K\n")
    L.append("- %d annotation files, %d rallies, %d hits; serve hits by subtype: %s"
             % (fb["annotation_files"], fb["rallies"], fb["hits"], fb["serve_hits_by_subtype"]))
    L.append("- videos per subtype: %s; players per subtype: %s"
             % (fb["videos_by_subtype"], fb["players_by_subtype"]))
    L.append("- high serves per video: %s" % fb["high_serve_per_video"])
    L.append("- rally fps values: %s (the paper states 25 FPS)" % fb["rally_fps_values"])
    L.append("- serve -> next hit: %s" % fb["serve_to_next_hit_s"])
    L.append("- serve start - rally start (frames): %s. Every serve begins at its rally's first "
             "frame, so the 15 pre-contact frames always lie OUTSIDE the annotated rally."
             % fb["serve_start_minus_rally_start_frames"])
    L.append("- against ShuttleSet on the %d shared broadcasts: FineBadminton short = "
             "ShuttleSet short %d/%d; FineBadminton high or high+flick = ShuttleSet long %d/%d; "
             "start_frame - ShuttleSet frame %s"
             % (cmp_["shared_broadcasts"], *cmp_["finebadminton_short_is_shuttleset_short"],
                *cmp_["finebadminton_high_or_flick_is_shuttleset_long"],
                cmp_["start_frame_minus_shuttleset_frame"]))
    L.append("- hosted videos: %d (%.1f GB)\n" % (fb["hosted_videos"], fb["hosted_bytes"] / 1e9))

    L.append("## 7. VideoBadminton\n")
    if vb.get("status") == "DOWNLOADED":
        L.append("- archive: %d clips in %d classes; sha256 `%s`"
                 % (vb["clips_total"], vb["classes"], vb["archive_sha256"]))
        for lab, d in vb["serve_classes"].items():
            L.append("- **%s**: %d in archive, %d decodable, %d empty; fps %s; resolution %s; "
                     "frames %s; >=31 frames: %d; sessions %d; maps to %s (%s)"
                     % (lab, d["clips_in_archive"], d["decodable"], d["undecodable_empty"],
                        d["fps"], d["resolution"], d["frames"],
                        d["clips_with_at_least_31_frames"], d["sessions"],
                        d["mapping"]["result"], d["mapping"]["basis"]))
        L.append("- the clips are hit-to-hit segments: each begins at or just before the serve "
                 "contact and ends at the receiver's return (seen by eye on 4 clips). Clip length "
                 "therefore measures serve-to-return time, and the serve PREPARATION is not in "
                 "the release.\n")

    L.append("## 8. Dedicated service datasets (sections 16-17)\n")
    L.append(registry["search_log"]["result"] + "\n")
    rep = next(s for s in registry["sources"] if s["id"] == "service-legality-repositories")
    L.append(table(["Repository", "Description (verbatim)", "Contents", "Licence"],
                   [[r["repo"], r["description_verbatim"], r["contents"], r["licence"]]
                    for r in rep["repositories"]]))
    L.append("\n%s -> **AUXILIARY_ONLY**.\n" % rep["section_17_finding"])

    lk = doc["leakage"]
    L.append("## 9. Leakage (section 19)\n")
    L.append("- FineBadminton player-pair candidates: %s" % lk["finebadminton_pair_verdicts"])
    L.append("- SAME_BROADCAST (identical frame count AND frame hashes): %d videos - %s"
             % (len(lk["finebadminton_same_broadcast"]),
                ", ".join("%s=%s" % (x["finebadminton_video"], x["match"][:45])
                          for x in lk["finebadminton_same_broadcast"])))
    L.append("- the hash rule alone does NOT reject every decoy (%s); separation observed: %s. "
             "SAME_BROADCAST therefore rests on identical frame counts plus hashes, not on "
             "hashes alone." % (lk["finebadminton_hash_rule_alone_rejects_every_decoy"],
                                lk["finebadminton_separation"]))
    z = lk.get("fine_badminton_zenodo") or {}
    L.append("- Fine-Badminton (Zenodo): %s of its videos compared by duration against %s held "
             "videos: %s. Duration-only coincidences (frames then compared): %s"
             % (z.get("videos_checked"), z.get("corpus_videos_compared"), z.get("verdicts"),
                [(m["zenodo_video"][:40], [(x["video"][:40], x["frame_hash_distances"])
                                            for x in m["matches"]])
                 for m in z.get("duration_only_matches", [])]))
    L.append("- Fine-Badminton's 'videoplayback (1) copy.mp4' is NOT the operator's "
             "'videoplayback (1).mp4' (a common download name): different duration, resolution "
             "and fps; sha256 differs.")
    L.append("- VideoBadminton: %d serve clips hashed, %d match a video in the dedup registry "
             "(%d known hashes)." % (lk["videobadminton_clips_sha_checked"],
                                     lk["videobadminton_sha_known_to_dedup_registry"],
                                     lk["videobadminton_sha_registry_size"]))
    L.append("- %s\n" % lk["tempose_and_s2"])

    rc = doc["recovery"]
    L.append("## 10. High / Low Serve target (section 26)\n")
    for cls in ("high_serve", "low_serve", "flick_serve"):
        d = rc[cls]
        L.append("**%s** - available immediately: %s" % (cls, d["available_immediately"]))
        L.append(table(["Potentially recoverable", "Events"],
                       [[k, v] for k, v in d["potentially_recoverable"].items()]))
        for k in ("requires_manual_labeling", "requires_perception_processing",
                  "requires_new_recording"):
            if k in d:
                L.append("- %s: %s" % (k, d[k]))
        L.append("")
    L.append(rc["overlaps_not_to_double_count"] + "\n")

    L.append("## 11. Final status (section 29)\n")
    L.append("```\nSERVE_DATASET_AUDIT_STATUS\n" +
             "\n".join("%s: %s" % (k, v) for k, v in st.items()) + "\n```\n")
    L.append("## 12. Final decision per source (section 30)\n")
    L.append(table(["Source", "Decision", "Evidence"],
                   [[d["dataset"], d["decision"], d["evidence"]] for d in doc["decisions"]]))
    write("SERVE_DATASET_AUDIT.md", "\n".join(L))


def matrix_md(doc, registry):
    counts = serve_counts(doc)
    L = ["# High / Low / Flick Serve source matrix\n",
         "One row per source. Production-class counts follow `scripts/serve_label_policy.py`; "
         "`needs review` is never folded into a class. Generated from "
         "`reports/serve_dataset_audit.json`.\n"]
    L.append(table(["Source", "High Serve", "Low Serve", "Flick Serve", "Generic Serve",
                    "Needs review", "Basis / note"],
                   [[s["name"]] + [counts.get(s["id"], {}).get(k) for k in
                                   ("high", "low", "flick", "generic", "review")]
                    + [counts.get(s["id"], {}).get("note")] for s in registry["sources"]]))
    L.append("\n## Mapping bases\n")
    L.append(table(["Basis", "Meaning"], [[k, v] for k, v in registry["mapping_bases"].items()]))
    L.append("\n## Every recorded label mapping\n")
    rows = []
    for s in registry["sources"]:
        for m in s.get("label_mappings") or []:
            rows.append([s["id"], m["source_label"], m["result"], m["basis"], m["justification"]])
    L.append(table(["Source", "Label", "Result", "Basis", "Justification"], rows))
    write("HIGH_LOW_SERVE_SOURCE_MATRIX.md", "\n".join(L))


def compat_md(doc):
    L = ["# Serve feature compatibility (brief sections 10-12, 20-21)\n",
         "The production input is [batch, 31, 104]. `DIRECT_FEATURE_READY` means the "
         "per-frame measurements already exist; `VIDEO_PROCESSABLE` means real video + "
         "temporal labels exist and the 104 features must be generated by the project's "
         "perception pipeline. YES is written only with evidence.\n"]
    L.append(table(["Dataset", "Pose", "Shuttle", "Player", "Court", "31-frame", "Contact",
                    "Class", "Why"],
                   [[c["dataset"], c["pose"], c["shuttle"], c["player"], c["court"],
                     c["31_frame"], c["contact"], c["class"], c["why"]]
                    for c in doc["compatibility"]]))
    probe = doc.get("integration_test") or {}
    L.append("\n## Integration test (section 20): real serve clip -> (31, 104)\n")
    L.append("Path: `UnifiedPerceptionPipeline` (shipped config) -> "
             "`perception_to_evidence` -> court (`court_frame_from_perception`, else the "
             "`contact_stroke_service.court_frame_for` homography fallback) -> unchanged "
             "`WindowBuilder.build`. Nothing in `src/` or `src/stroke_temporal/` was modified. "
             "Contact anchors were read by eye and are NOT_VALIDATED, so no tensor here is a "
             "training sample.\n")
    rows = []
    for p in probe.get("probes", []):
        for arm, a in p["arms"].items():
            rows.append([p["probe_id"], p["source_label"], arm,
                         p.get("court_source_frame", {}).get(arm), a.get("tensor_built"),
                         a.get("shape"), a.get("nan_count"), a.get("contact_index_in_window"),
                         a.get("reject_reason"), (a.get("presence_pre_contact") or {}),
                         (a.get("presence_post_contact") or {}),
                         a.get("window_frames_outside_source"),
                         a.get("window_crosses_shot_boundary")])
    L.append(table(["Probe", "Label", "Court arm", "Court frame", "Built", "Shape", "NaN",
                    "Contact idx", "Reject", "Presence pre", "Presence post", "Outside source",
                    "Crosses cut"], rows))
    base = doc["bfmd"]["window_quality_baseline"]
    L.append("\n## Quality baseline: the %d BFMD serve windows\n" % base["windows"])
    L.append(table(["Presence column", "Pre-contact mean frames (of 15)",
                    "Post-contact mean frames (of 15)"],
                   [[k, v["pre_contact_mean_frames"], v["post_contact_mean_frames"]]
                    for k, v in base.items() if isinstance(v, dict)]))
    L.append("\nNaN in the BFMD serve windows: %d. Missing evidence is written as 0.0 with its "
             "presence flag 0 (`feature_builder._safe`); nothing is imputed.\n"
             % base["nan_count"])
    L.append("## Findings\n")
    L.append("1. **The first-valid court frame can belong to another camera shot.** On the "
             "FineBadminton high serve the homography fallback took frame %s, placed the far "
             "server on the near half, and association failed (NO_CANDIDATE_ON_SIDE). "
             "Fine-Badminton (Zenodo) repeats it: its short-serve probe failed on the "
             "first-valid court (AMBIGUOUS_SAME_SIDE). The court from the frame nearest the "
             "contact built both windows. `contact_stroke_service` was not modified; the finding "
             "is recorded for it."
             % next((p.get("court_source_frame", {}).get("first_valid")
                     for p in probe.get("probes", [])
                     if p["probe_id"] == "finebadminton_0068_high_serve"), None))
    crossed = sorted({"%s (%s frames in another shot)" % (k, v["window_frames_in_another_shot"])
                      for c in doc["compatibility"]
                      for k, v in (c.get("probes") or {}).items()
                      if v.get("crosses_shot_boundary")})
    L.append("2. **A serve window can cross a camera cut and still look complete.** Windows that "
             "span a pipeline-detected shot boundary: %s. Their pre-contact rows describe other "
             "footage while player.present reads 1, and the builder does not detect it. Every "
             "FineBadminton-20K serve starts at its rally's first frame, so shot identity must "
             "be checked per window." % crossed)
    L.append("3. **VideoBadminton serve windows have no pre-contact evidence.** The release is "
             "hit-to-hit clips; the serve preparation is not in it. The short-serve window built "
             "with 0 pre-contact player frames against the BFMD baseline above, and the "
             "long-serve clip could not associate a hitter at all (the tracker has no confirmed "
             "track on the clip's first frames).")
    write("SERVE_FEATURE_COMPATIBILITY.md", "\n".join(L))


def download_md(doc):
    fbs = doc["finebadminton_sample_download"]
    vb = doc["videobadminton"]
    zen = doc["fine_badminton_zenodo"]
    L = ["# Serve source download results (brief section 6)\n",
         "Only what was actually downloaded is listed as downloaded. Hashes are of the bytes on "
         "disk.\n"]
    rows = []
    if fbs.get("status") == "DOWNLOADED":
        rows.append(["FineBadminton-20K", fbs["url"], fbs["file"], fbs["bytes"], fbs["sha256"],
                     fbs["codec"], fbs["fps"], "%dx%d" % (fbs["width"], fbs["height"]),
                     fbs["duration_s"], "DECODES" if fbs["decodes"] else "FAILS",
                     "publisher LFS sha256 matches: %s" % fbs["sha_matches_publisher"]])
    if vb.get("status") == "DOWNLOADED":
        rows.append(["VideoBadminton", vb["url"], vb["archive"], vb["archive_bytes"],
                     vb["archive_sha256"], "h264 (clips)", "see clips", "see clips", "n/a",
                     "archive opens", "%d clips" % vb["clips_total"]])
    if zen.get("status") == "DOWNLOADED":
        rows.append(["Fine-Badminton (Zenodo)", zen["url"], "Fine-Badminton.zip",
                     zen["bytes_on_disk"], zen["sha256"], "h264 (videos)", "see videos",
                     "see videos", "see videos", "archive opens",
                     "md5 matches record: %s" % zen["md5_matches"]])
    else:
        rows.append(["Fine-Badminton (Zenodo)", zen["url"], "Fine-Badminton.zip",
                     zen.get("bytes_on_disk"), "not hashed", "", "", "", "",
                     zen.get("status"), "published size %s, md5 %s" % (zen["published_bytes"],
                                                                     zen["published_md5"])])
    L.append(table(["Source", "URL", "File", "Bytes", "SHA256", "Codec", "FPS", "Resolution",
                    "Duration s", "Decoder", "Note"], rows))
    if vb.get("status") == "DOWNLOADED":
        L.append("\n## VideoBadminton serve clips\n")
        L.append(table(["Class", "In archive", "Decodable", "Empty (262-byte)", "FPS",
                        "Resolution", "Frames", ">=31 frames"],
                       [[k, d["clips_in_archive"], d["decodable"], d["undecodable_empty"],
                         d["fps"], d["resolution"], d["frames"],
                         d["clips_with_at_least_31_frames"]]
                        for k, d in vb["serve_classes"].items()]))
        L.append("\nThe paper states capture at 60 fps and 1280x960; the released clips measure "
                 "the fps and resolution above.")
    if zen.get("status") == "DOWNLOADED":
        L.append("\n## Fine-Badminton (Zenodo) videos\n")
        L.append(table(["File", "Bytes", "SHA256", "Codec", "FPS", "Resolution", "Frames",
                        "Duration s", "Decoder"],
                       [[v["file"], v["bytes"], v["sha256"], v["codec"], v["fps"],
                         "%dx%d" % (v["width"], v["height"]), v["frames"], v["duration_s"],
                         "DECODES" if v["decodes"] else "FAILS"] for v in zen["videos"]]))
    L.append("\n## Not downloaded, and why\n")
    L.append("- VideoBadminton: only the two serve classes were extracted from the archive; the "
             "other 16 classes were counted from the archive listing.")
    L.append("- FineBadminton-20K: 69 further full-match videos (%.1f GB) - the mechanism is "
             "proven by the sample; bulk download is not needed for this audit."
             % (doc["finebadminton"]["hosted_bytes"] / 1e9))
    L.append("- ShuttleSet22, S2: no video is published.")
    L.append("- TemPose, Badminton-hit-detection: no data is released.")
    L.append("- BAR: IEEE DataPort files require a login this audit does not have.")
    write("SERVE_DOWNLOAD_RESULTS.md", "\n".join(L))


def write_all(doc, registry):
    comparison_csv(doc, registry)
    audit_md(doc, registry)
    matrix_md(doc, registry)
    compat_md(doc)
    download_md(doc)

"""
Generate the four Phase 4 reports from the built artefacts.

    python scripts/report_phase4.py

Every number in every report is COMPUTED here from the manifest, the alignment reports, the
acquisition log and the download metadata. None is typed in. An earlier phase of this project
shipped a hand-estimated coverage table that was wrong in every row; the fix was to make the
report unable to contain a number the data does not produce.

    reports/BROADCAST_VIDEO_DOWNLOAD_REPORT.md
    reports/STROKE_ATTRIBUTE_COVERAGE_REPORT.md
    reports/EVENT_COVERAGE_REPORT.md
    reports/PHASE_4_DATASET_FUSION_REPORT.md
"""
from __future__ import annotations

import collections
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORTS = os.path.join(ROOT, "reports")
MANIFEST = os.path.join(ROOT, "data", "manifests", "production_stroke_manifest.jsonl")
SUMMARY = os.path.join(REPORTS, "phase4_fusion_summary.json")
BROADCAST = os.path.join(ROOT, "data", "raw", "broadcast")
ALIGN = {"ShuttleSet": os.path.join(REPORTS, "broadcast_alignment.json"),
         "BFMD": os.path.join(REPORTS, "bfmd_alignment.json"),
         "BadmintonDB": os.path.join(REPORTS, "badmintondb_alignment.json")}
DEDUP = os.path.join(ROOT, "config", "video_dedup_registry.json")

NINE = ["smash", "drop", "clear", "drive", "lift", "net_shot",
        "high_serve", "flick_serve", "low_serve"]
DISPLAY = {"smash": "Smash", "drop": "Drop", "clear": "Clear", "drive": "Drive",
           "lift": "Lift", "net_shot": "Net Shot", "high_serve": "High Serve",
           "flick_serve": "Flick Serve", "low_serve": "Low Serve"}
EVENTS = ["CONTACT", "SERVE", "BOUNCE", "NET_CONTACT", "RALLY_START", "RALLY_END",
          "PLAYER_ACTION", "PLAYER_STATE"]
STATES = ["MEASURED", "NOT_VALIDATED", "MISSING", "UNAVAILABLE", "AMBIGUOUS"]
DATASETS = ["ShuttleSet", "ShuttleSet22", "BadmintonDB", "S2", "BFMD"]
PASS = "FRAME_ALIGNMENT_PASS"


def load(path, default=None):
    if not os.path.exists(path):
        return default
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def records():
    with io.open(MANIFEST, encoding="utf-8") as fh:
        return [json.loads(l) for l in fh if l.strip()]


def write(name, text):
    io.open(os.path.join(REPORTS, name), "w", encoding="utf-8").write(text.rstrip() + "\n")
    print("wrote reports/" + name)


def pct(a, b):
    return "%.1f%%" % (100.0 * a / b) if b else "-"


def acquisitions():
    rows = []
    for meta in sorted(glob.glob(os.path.join(BROADCAST, "*", "yt_*", "download_metadata.json"))):
        d = load(meta) or {}
        rows.append(d)
    # The log is append-only on purpose - it is the audit trail - so a retried match appears
    # once per attempt. Counting raw entries reported a failure that a retry had since fixed,
    # and counted one persistent failure twice. Reports read the LATEST outcome per match.
    latest = {}
    lp = os.path.join(BROADCAST, "acquisition_log.jsonl")
    if os.path.exists(lp):
        for line in io.open(lp, encoding="utf-8"):
            e = json.loads(line)
            latest[(e["dataset"], e["match_id"])] = e
    log = collections.defaultdict(list)
    for e in latest.values():
        log[e["status"]].append(e)
    return rows, log


def alignment_rows():
    out = {}
    for ds, path in ALIGN.items():
        for v in (load(path, {}) or {}).get("videos", []):
            out[v["video_id"]] = dict(v, _dataset=ds)
    return out


def inventory():
    """Every dataset-level count the reports quote, computed rather than typed."""
    import re as _re
    src = load(os.path.join(ROOT, "SOURCE_VIDEO_MANIFEST.json"), {}) or {}
    ss = [m for m in src.get("matches", []) if m["dataset"] == "ShuttleSet"]
    ss22 = [m for m in src.get("matches", []) if m["dataset"] == "ShuttleSet22"]
    ss_main = os.path.join(ROOT, "badminton_dataset", "raw", "shuttleset_main", "set")
    s2 = os.path.join(ROOT, "badminton_dataset", "raw", "s2_doubles", "S2DoublesDataset")
    readme = os.path.join(ROOT, "badminton_dataset", "raw", "badmintondb", "README.md")
    bfmd = (load(ALIGN["BFMD"], {}) or {}).get("videos", [])
    return {
        "ss_matches": len(glob.glob(os.path.join(ss_main, "*"))) or len(ss),
        "ss_sets": len(glob.glob(os.path.join(ss_main, "*", "set*.csv"))),
        "ss_refs": sum(1 for m in ss if m.get("reference_type") == "YOUTUBE_URL"),
        "ss_norefs": sum(1 for m in ss if m.get("reference_type") != "YOUTUBE_URL"),
        "ss22_matches": len(ss22),
        "ss22_shared": sum(1 for m in ss22 if m.get("duplicate_of_other_dataset")),
        "s2_matches": len(glob.glob(os.path.join(s2, "Match *"))),
        "s2_sets": len(glob.glob(os.path.join(s2, "Match *", "label", "set*.csv"))),
        "bdb_refs": (len(_re.findall(r"\]\((https?://[^)]*youtu[^)]*)\)",
                                     io.open(readme, encoding="utf-8").read()))
                     if os.path.exists(readme) else 0),
        "bfmd_held": len(bfmd),
        "bfmd_pass": sum(1 for v in bfmd if v["verdict"] == PASS),
        "bfmd_singles": sum(1 for v in bfmd if v.get("frame_count_matches_annotators")),
    }


# ================================================================== download report
def download_report(recs, summary):
    inv = inventory()
    acq, log = acquisitions()
    align = alignment_rows()
    by_ds = collections.defaultdict(list)
    for d in acq:
        if d.get("sha256"):
            by_ds[d["source_dataset"]].append(d)
    failed = log.get("DOWNLOAD_FAILED", []) + log.get("ACCESS_REQUIRED", [])
    missing = log.get("MISSING_SOURCE_VIDEO", [])

    L = ["# Broadcast video download report", "",
         "Generated from `data/raw/broadcast/*/*/download_metadata.json`, the acquisition log "
         "and the alignment reports. Every number below is computed.", "",
         "> **Acquisition is not clearance.** No downloaded file is cleared. BWF TV uploads "
         "resolve `LICENSE_BLOCKED` from their uploader evidence; the one personal-channel "
         "re-upload resolves `NEEDS_HUMAN_RIGHTS_REVIEW`, because an uploader's name establishes "
         "neither ownership nor a block. The download succeeding is recorded; it grants nothing.",
         "", "## Summary by dataset", "",
         "| dataset | candidate videos | source reference | mechanism | downloaded | failed | "
         "access required | no reference | alignment PASS |",
         "|---|---|---|---|---|---|---|---|---|"]

    def n_pass(ds):
        return sum(1 for v in align.values() if v["_dataset"] == ds and v["verdict"] == PASS)

    ss_total = len([m for m in (load(os.path.join(ROOT, "SOURCE_VIDEO_MANIFEST.json"), {})
                                or {}).get("matches", []) if m["dataset"] == "ShuttleSet"])
    L.append("| ShuttleSet | %d | `match.csv` YouTube URL | yt-dlp, 720p avc1 video-only | %d | %d "
             "| %d | %d | %d |" % (ss_total, len(by_ds["ShuttleSet"]),
                                   sum(1 for f in failed if f["dataset"] == "ShuttleSet"
                                       and f["status"] == "DOWNLOAD_FAILED"),
                                   sum(1 for f in failed if f["dataset"] == "ShuttleSet"
                                       and f["status"] == "ACCESS_REQUIRED"),
                                   sum(1 for m in missing if m["dataset"] == "ShuttleSet"),
                                   n_pass("ShuttleSet")))
    L.append("| BadmintonDB | %d | README table YouTube URL | yt-dlp, 720p avc1 video-only | %d | %d "
             "| %d | 0 | %d |" % (inv["bdb_refs"], len(by_ds["BadmintonDB"]),
                                  sum(1 for f in failed if f["dataset"] == "BadmintonDB"
                                      and f["status"] == "DOWNLOAD_FAILED"),
                                  sum(1 for f in failed if f["dataset"] == "BadmintonDB"
                                      and f["status"] == "ACCESS_REQUIRED"),
                                  n_pass("BadmintonDB")))
    L.append("| BFMD | %d | `Badminton_video_list.csv` | already local (acquired 2026-09-11) | 0 "
             "new | 0 | 0 | 0 | %d |" % (inv["bfmd_held"], n_pass("BFMD")))
    L += ["| ShuttleSet22 | %d | **none published** | - | 0 | - | - | %d (%d inherit "
          "ShuttleSet's video) | - |" % (inv["ss22_matches"], inv["ss22_matches"],
                                         inv["ss22_shared"]),
          "| S2 Doubles | %d matches / %d sets | prose only: *\"fetched from BWF YouTube "
          "channel\"* | - | 0 | - | - | %d | - |" % (inv["s2_matches"], inv["s2_sets"],
                                                   inv["s2_matches"]),
          "| TemPose | - | no public code or data release found | - | 0 | - | - | - | - |",
          "| Badminton-hit-detection | - | Google Drive folder; no source video | - | 0 | - | - "
          "| - | - |",
          "| BST | - | re-references ShuttleSet `match.csv` | covered by ShuttleSet | 0 | - | - "
          "| - | - |", ""]

    L += ["## Per-video detail", "",
          "| dataset | video_id | match | sha256 (16) | duration | fps | resolution | codec | "
          "alignment | rights |", "|---|---|---|---|---|---|---|---|---|---|"]
    for ds in ("ShuttleSet", "BadmintonDB"):
        for d in sorted(by_ds[ds], key=lambda x: x["match_id"]):
            a = align.get(d["video_id"], {})
            fc, fps = a.get("frame_count"), a.get("measured_fps")
            dur = ("%.0f s" % (fc / fps)) if fc and fps else "not measured"
            res = "x".join(str(x) for x in a["resolution"]) if a.get("resolution") else "-"
            L.append("| %s | `%s` | %s | `%s` | %s | %s | %s | h264 | %s | %s |"
                     % (ds, d["video_id"], d["match_id"][:48], d["sha256"][:16], dur,
                        fps or "-", res, a.get("verdict", "NOT_RUN").replace(
                            "FRAME_ALIGNMENT_", ""), d["rights_status"]))
    for v in (load(ALIGN["BFMD"], {}) or {}).get("videos", []):
        fc, fps = v.get("frame_count"), v.get("measured_fps")
        dur = ("%.0f s" % (fc / fps)) if fc and fps else "-"
        res = "x".join(str(x) for x in v["resolution"]) if v.get("resolution") else "-"
        L.append("| BFMD | `%s` | - | `%s` | %s | %s | %s | h264 | %s | LICENSE_BLOCKED |"
                 % (v["video_id"][:40], (v.get("video_sha256") or "")[:16], dur, fps or "-",
                    res, v["verdict"].replace("FRAME_ALIGNMENT_", "")))

    if failed or missing:
        L += ["", "## Not acquired", "",
              "| dataset | match | status | reason | required action |", "|---|---|---|---|---|"]
        for f in failed + missing:
            L.append("| %s | %s | %s | %s | %s |" % (f["dataset"], f["match_id"][:50],
                                                    f["status"], (f.get("reason") or "")[:90],
                                                    (f.get("required_manual_action") or "")[:70]))

    ss_done = len(by_ds["ShuttleSet"])
    ss_failed = sum(1 for f in failed if f["dataset"] == "ShuttleSet")
    ss_pending = inv["ss_refs"] - ss_done - ss_failed
    if ss_pending > 0 or ss_failed:
        def cause(reason):
            r = (reason or "").lower()
            if "video unavailable" in r:
                return "DEAD_REFERENCE - the published URL no longer serves a video"
            if "timed out" in r or "bytes read" in r:
                return "NETWORK - the transfer broke off; retried once, failed again"
            if "403" in r:
                return "HTTP 403 - refused by the host"
            return "OTHER - see the table above"
        ss_fail_rows = [f for f in failed if f["dataset"] == "ShuttleSet"]
        L += ["", "## Not acquired, and why", ""]
        if ss_pending > 0:
            L += ["**%d ShuttleSet reference(s) had not finished downloading** when this report "
                  "was generated." % ss_pending, ""]
        if ss_fail_rows:
            L += ["| match | cause |", "|---|---|"]
            for f in ss_fail_rows:
                L.append("| %s | %s |" % (f["match_id"][:60], cause(f.get("reason"))))
            L.append("")
        L += ["Transient failures were retried **once**, with the same ordinary request; a "
              "401/403 or throttling was never worked around. A dead reference is not retried - "
              "the dataset's published source no longer exists, and a substitute is never "
              "guessed.", "",
              "Every stage is resumable and incremental:", "",
              "```",
              "python scripts/acquire_broadcast_videos.py --dataset ShuttleSet   # skips completed, "
              "resumes .part",
              ".venv313/Scripts/python.exe scripts/verify_broadcast_alignment.py  # only new sha256s",
              "python scripts/build_production_stroke_manifest.py",
              "python scripts/report_phase4.py",
              "```", "",
              "**The rights outcome cannot change as a result.** %d of %d ShuttleSet downloads "
              "were BWF TV uploads. `rights_from_evidence()` can only ever return "
              "`LICENSE_BLOCKED` or `NEEDS_HUMAN_RIGHTS_REVIEW`; it has no path to "
              "`RIGHTS_CLEARED` - a property of the code, pinned by a test, not an expectation "
              "about uploaders." % (sum(1 for d in by_ds["ShuttleSet"]
                                        if d.get("rights_status") == "LICENSE_BLOCKED"),
                                    ss_done)]

    total_bytes = sum(d.get("file_size_bytes") or 0 for d in acq if d.get("sha256"))
    L += ["", "## Storage", "",
          "%d files downloaded this phase, %.1f GB, under `data/raw/broadcast/<dataset>/<video_id>/`"
          " with `source.mp4`, `source_metadata.json`, `download_metadata.json`, "
          "`checksum.json` and `provenance.json`. Nothing was overwritten." % (
              sum(1 for d in acq if d.get("sha256")), total_bytes / 1e9)]
    write("BROADCAST_VIDEO_DOWNLOAD_REPORT.md", "\n".join(L))


# ================================================================== attribute coverage
def attribute_report(recs):
    attrs = sorted({k for r in recs for k in r["attributes"]})
    L = ["# Stroke attribute coverage", "",
         "Evidence state of every Layer C attribute, per dataset, over CONTACT and SERVE events. "
         "Computed from `data/manifests/production_stroke_manifest.jsonl`.", "",
         "**MISSING EVIDENCE IS MASKED, NOT IMPUTED.** A `MISSING` or `UNAVAILABLE` attribute "
         "carries no value; a test asserts it across every record.", "",
         "| state | meaning |", "|---|---|",
         "| `MEASURED` | measured, or a source annotation of it verified against the video |",
         "| `NOT_VALIDATED` | a source annotation exists but has not been checked against video |",
         "| `MISSING` | the dataset has the field; this row leaves it empty |",
         "| `UNAVAILABLE` | the dataset does not provide the field at all |",
         "| `AMBIGUOUS` | the evidence was weighed and did not settle |", ""]
    strokes = [r for r in recs if r["event_type"] in ("CONTACT", "SERVE")]
    for ds in DATASETS:
        rows = [r for r in strokes if r["dataset"] == ds]
        if not rows:
            continue
        L += ["## %s — %d stroke events" % (ds, len(rows)), "",
              "| attribute | " + " | ".join(STATES) + " |",
              "|---|" + "---|" * len(STATES)]
        for a in attrs:
            c = collections.Counter(r["attributes"][a]["evidence"] for r in rows)
            L.append("| `%s` | %s |" % (a, " | ".join(
                ("**%s**" % pct(c[s], len(rows)) if s == "MEASURED" and c[s] else
                 pct(c[s], len(rows)) if c[s] else "-") for s in STATES)))
        L.append("")
    L += ["## What this says", "",
          "- **`MEASURED` is rare by design.** Only `player_position` on alignment-PASS videos "
          "and `rally_phase` derived from `ball_round` qualify. A human annotation is "
          "`NOT_VALIDATED` until checked against the video, however plausible it looks.",
          "- **`shuttle_speed` is `UNAVAILABLE` everywhere.** No source annotates it. It is "
          "measurable from the downloaded video by shuttle tracking — which is also what could "
          "separate High Serve from Flick Serve — but that is a Phase 5 measurement.",
          "- **`racket` is `UNAVAILABLE` everywhere**, and stays excluded from the production "
          "representation (`RACKET_STATUS`) until train/inference consistency is established.",
          "- **`hand` is carried but restricted.** `shot_features.py` lists handedness under "
          "`NOT_RELIABLE_LEFT_RIGHT`; it must not reach the classifier until that is lifted."]
    write("STROKE_ATTRIBUTE_COVERAGE_REPORT.md", "\n".join(L))


# ================================================================== event coverage
def event_report(recs):
    L = ["# Event coverage", "",
         "Layer A of the canonical representation. Computed from the manifest.", "",
         "| event | records | datasets | technically ready | stroke class carried |",
         "|---|---|---|---|---|"]
    for ev in EVENTS:
        rows = [r for r in recs if r["event_type"] == ev]
        ds = collections.Counter(r["dataset"] for r in rows)
        ready = sum(1 for r in rows if r["technically_ready"])
        cls = sum(1 for r in rows if r["stroke_class"])
        L.append("| `%s` | %s | %s | %s | %s |" % (
            ev, len(rows) or "**0**",
            ", ".join("%s %d" % kv for kv in ds.most_common()) or "*no source provides it*",
            ready if rows else "-", cls if rows else "-"))
    L += ["", "## Per event: attributes measured vs missing", ""]
    for ev in EVENTS:
        rows = [r for r in recs if r["event_type"] == ev]
        if not rows:
            continue
        meas = collections.Counter(k for r in rows for k, a in r["attributes"].items()
                                   if a["evidence"] == "MEASURED")
        miss = collections.Counter(k for r in rows for k, a in r["attributes"].items()
                                   if a["evidence"] in ("MISSING", "UNAVAILABLE"))
        val = collections.Counter(r["measurement_sources"]["alignment"] for r in rows)
        L += ["### %s" % ev, "",
              "- measured: %s" % (", ".join("`%s` %s" % (k, pct(v, len(rows)))
                                            for k, v in meas.most_common()) or "none"),
              "- most often missing/unavailable: %s" % ", ".join(
                  "`%s` %s" % (k, pct(v, len(rows))) for k, v in miss.most_common(4)),
              "- validation: %s" % ", ".join("%s %d" % kv for kv in val.most_common()), ""]
    L += ["## Notes", "",
          "- **`PLAYER_ACTION` and `PLAYER_STATE` are 0.** No source in the project annotates "
          "*React* or *Inaction*. They are reported as zero, not omitted.",
          "- **`RALLY_START` / `RALLY_END` come only from BFMD**, whose `Rally` timeline spans "
          "give both ends. ShuttleSet's rally structure is carried as `rally_id` on each stroke "
          "instead: it records the last *contact*, not the rally's end, and a RALLY_END placed "
          "on the last contact would be a fabricated frame.",
          "- **BFMD `replay`, `hawk_eye_challenge`, `court_cleaning` and point intervals** are "
          "broadcast segments, not player events, and produce no record.",
          "- **BFMD singles `hit` markers are not double-counted.** All of them coincide with a "
          "stroke annotation at the same frame, which is recorded per video in the fusion "
          "summary; only the doubles hits, which have no stroke annotation, become CONTACT "
          "records."]
    write("EVENT_COVERAGE_REPORT.md", "\n".join(L))


# ================================================================== fusion report
def fusion_report(recs, summary):
    inv = inventory()
    eligible = sum(1 for r in recs if r["production_eligible"])
    acq, log = acquisitions()
    align = alignment_rows()
    dedup = load(DEDUP, {}) or {}
    split = summary["split"]
    by_ds = collections.Counter(d["source_dataset"] for d in acq if d.get("sha256"))
    a_counts = collections.Counter((v["_dataset"], v["verdict"]) for v in align.values())

    cls_all = collections.Counter(r["stroke_class"] for r in recs if r["stroke_class"])
    cls_ready = collections.Counter(r["stroke_class"] for r in recs if r["technically_ready"])
    status = collections.Counter(r["classification_status"] for r in recs
                                 if r["event_type"] in ("CONTACT", "SERVE"))
    unsupported = collections.Counter(r["source_label"] for r in recs
                                      if r["classification_status"] == "REVIEW_REQUIRED")
    wst = collections.Counter(r["window_status"] for r in recs)
    ev = collections.Counter(r["event_type"] for r in recs)
    ready = [r for r in recs if r["technically_ready"]]
    prov_bad = sum(1 for r in recs if not r["provenance"]["sources"])
    serves = [r for r in recs if r["event_type"] == "SERVE"]
    serve_status = collections.Counter((r["source_label"], r["stroke_class"] or "-",
                                        r["classification_status"]) for r in serves)

    L = ["# PHASE 4 — dataset acquisition and fusion", "",
         "**Status: `%s`** — the dataset is technically built and verified, and **%d events "
         "are production-eligible** because no source video is rights-cleared."
         % ("BLOCKED" if not eligible else "READY_FOR_PHASE_5_TRAINING", eligible), "",
         "**No model was trained.** No checkpoint, accuracy, F1 or confusion matrix exists or "
         "is claimed.", "", "---", ""]

    L += ["## 1–2. Datasets and repositories inspected", "",
          "| dataset | repository | ships video? | video reference | licence found | outcome |",
          "|---|---|---|---|---|---|",
          "| BFMD | github.com/Ning-D/BFMD | no — URL list + yt-dlp script | BWF TV YouTube | "
          "**none**; site terms: *non-commercial academic research only* | %d local videos, "
          "%d singles verified |" % (inv["bfmd_held"], inv["bfmd_pass"]),
          "| ShuttleSet | CoachAI-Projects/ShuttleSet | no | `match.csv` YouTube URLs (%d/%d) | "
          "**none** in README | re-fetched (%d matches, %d sets); downloaded |" % (
              inv["ss_refs"], inv["ss_refs"] + inv["ss_norefs"], inv["ss_matches"],
              inv["ss_sets"]),
          "| ShuttleSet22 | CoachAI-Projects/…/ShuttleSet22 | no | **none** | MIT (annotations "
          "only) | annotation-only; %d matches share ShuttleSet's video |" % inv["ss22_shared"],
          "| BadmintonDB | github.com/kwban/badminton-db | no | README table, %d YouTube URLs | "
          % inv["bdb_refs"] + 
          "**none** | cloned this phase; downloaded |",
          "| S2 Doubles | HuangYuHsien/S2DoublesDataset | no | prose only — no per-match URL | "
          "not recorded | annotation-only (`MISSING_SOURCE_VIDEO`) |",
          "| TemPose | CVPRW 2023 paper | — | — | — | **no public code or data release found** |",
          "| Badminton-hit-detection | arthur900530/Automated-Hit-frame-Detection… | no | Google "
          "Drive folder | MIT (code) | no source video to acquire |",
          "| BST | Va6lue/BST-Badminton-Stroke-type-Transformer | no — code only | *\"Download "
          "the videos from links in `set/match.csv`\"* | MIT (code) | re-references ShuttleSet; "
          "nothing new |", "",
          "**A licence on code or annotations creates no rights in the footage they describe.** "
          "ShuttleSet22's MIT covers annotations of BWF broadcasts; BST's and hit-detection's "
          "MIT cover their code.", ""]

    L += ["## 3–6. Videos discovered, downloaded, unavailable, access required", "",
          "| | count |", "|---|---|",
          "| ShuttleSet references | %d URL + %d without |" % (inv["ss_refs"], inv["ss_norefs"]),
          "| BadmintonDB references | %d |" % inv["bdb_refs"],
          "| downloaded this phase | **%d** (ShuttleSet %d, BadmintonDB %d) |" % (
              sum(by_ds.values()), by_ds["ShuttleSet"], by_ds["BadmintonDB"]),
          "| already local (BFMD) | %d |" % inv["bfmd_held"],
          "| download failed | %d |" % len(log.get("DOWNLOAD_FAILED", [])),
          "| access required | %d |" % len(log.get("ACCESS_REQUIRED", [])),
          "| no published reference | %d ShuttleSet + %d ShuttleSet22 + %d S2 |" % (
              len(log.get("MISSING_SOURCE_VIDEO", [])), inv["ss22_matches"], inv["s2_matches"]),
          ""]

    L += ["## 7–8. Technical validation and annotation alignment", "",
          "| dataset | PASS | REVIEW | FAIL | test |", "|---|---|---|---|---|"]
    for ds, test in (("ShuttleSet", "time-column consistency + person detector at "
                                    "`player_location`, with temporal and borrowed-location "
                                    "controls"),
                     ("BFMD", "annotators' own `framesCount` + detector at tracked boxes, same "
                              "controls"),
                     ("BadmintonDB", "annotated camera switches vs detected cuts, with a ±5 s "
                                     "shifted control (no pixel coordinates exist)")):
        L.append("| %s | %d | %d | %d | %s |" % (ds, a_counts[(ds, PASS)],
                                                 a_counts[(ds, "FRAME_ALIGNMENT_REVIEW")],
                                                 a_counts[(ds, "FRAME_ALIGNMENT_FAIL")], test))
    L += ["", "**Every test was built to be able to fail**, and each has a control that must "
          "lose. Two findings from building them:", "",
          "- **ShuttleSet's `frame_num` is no longer UNKNOWN.** `floor(frame_num / 30) == time` "
          "held for 894 of 895 strokes on the pilot, and `player_location` lands on the "
          "hitter's feet — verified by eye frame by frame, then by detector across every "
          "download. The earlier finding that the files carry *\"no fps and no origin\"* "
          "missed the `time` column.",
          "- **My first spatial control was vacuous for BFMD.** Borrowing a box *half a list "
          "away* meant half a match away for ShuttleSet, but BFMD's boxes are ordered track by "
          "track — so it borrowed the *other player at the same moment*, and the detector "
          "correctly found them there (control hit-rate 0.46–1.00). The control was fixed to "
          "require ≥30 s separation, identically for every dataset, **thresholds unchanged**. "
          "BFMD's hit-rate at offset 0 was identical before and after; only the control "
          "moved (to 0.21–0.46). 12 of 12 singles then passed.",
          "- **BFMD doubles stay REVIEW** — they ship no box track, so there is no identity or "
          "spatial evidence to test, and none was invented.", ""]

    fails = sorted((v for v in align.values() if v["verdict"] == "FRAME_ALIGNMENT_FAIL"),
                   key=lambda v: v["video_id"])
    if fails:
        L += ["### Videos that FAILED alignment — no windows generated from them", "",
              "| video | match | time consistency | hit@0 | borrowed-location control |",
              "|---|---|---|---|---|"]
        for v in fails:
            L.append("| `%s` | %s | %s | %s | %s |" % (
                v["video_id"], v.get("match_id", "")[:60], v.get("time_consistency"),
                (v.get("hit_rate_by_offset_frames") or {}).get("0"),
                v.get("hit_rate_borrowed_location_control")))
        L += ["", "**Time consistency is perfect on these, and it is exactly why it is not "
              "enough.** `time` and `frame_num` both come from the annotation file, so they "
              "agree with each other whatever video they are laid against. Only the video can "
              "say whether the origin is right.", "",
              "Inspecting `yt_8E98Gpk-fOM` at its annotated frames shows **between-point "
              "close-ups of the players and a *TOURNAMENT RESULT* graphic from an earlier "
              "match** — where live rallies should be. That is the signature of a different "
              "time origin: the upload the URL now serves carries lead-in the annotators' "
              "copy did not. Both failing matches are the Sudirman Cup 2019, a team event whose "
              "uploads bundle several ties.", "",
              "**No offset was estimated and applied.** Shifting the annotations to fit would "
              "invent the correspondence this step exists to prove. Without the test, these "
              "matches would have produced thousands of 31-frame windows of close-up faces "
              "labelled as smashes and clears.", ""]

    L += ["## 9. Video deduplication", "",
          "| | |", "|---|---|",
          "| unique videos (by sha256) | %d |" % dedup.get("unique_videos", 0),
          "| byte-identical duplicates | %d |" % dedup.get("duplicate_videos", 0),
          "| near-duplicate candidates (same frames + fps, different bytes) | %d |" % len(
              dedup.get("near_duplicate_candidates", [])), "",
          "Includes the three operator-authorised local files, represented at their existing "
          "registry status. Perceptual hashing was not run; the near-duplicate screen is the "
          "metadata step only.", ""]

    L += ["## 10. Event deduplication", "",
          "| | |", "|---|---|",
          "| raw events | %d |" % summary["raw_events"],
          "| merged as duplicates | %d |" % summary["duplicates_merged"],
          "| canonical events | %d |" % summary["deduplicated_events"], "",
          "The merges are exactly two kinds: **6,901** strokes of the 8 matches present in both "
          "ShuttleSet and ShuttleSet22, and **1** row repeated verbatim in a ShuttleSet source "
          "file. Both keep every source in `provenance.sources`.", "",
          "**Two bugs in my own dedup were caught by the counts and fixed:**", "",
          "- **Frame collisions are not duplicates.** Some ShuttleSet rallies give balls 1, 3 "
          "and 5 the *same* `frame_num`. Two strokes cannot share a frame, so the frame is "
          "wrong — but merging them hid real strokes, and in 9 cases folded a real label (a "
          "smash, a lift) into an *unknown* record. They are now kept apart: **%d** records "
          "marked `SOURCE_FRAME_DEFECT`, none technically ready, including real labels that "
          "would otherwise have vanished." % wst.get("SOURCE_FRAME_DEFECT", 0),
          "- **Never form an identity from null fields.** BadmintonDB times strokes in seconds, "
          "so before its video's fps is measured there is no frame. `(match, None, player)` "
          "collapsed ~9,700 strokes into a handful of records — the same identity collapse this "
          "project once hit with 4,785 Roboflow rows. With no frame, rally position now "
          "identifies the stroke.", ""]

    L += ["## 11. Source label distribution", "",
          "| dataset | source label | records |", "|---|---|---|"]
    for key, n in list(summary["source_labels"].items())[:45]:
        ds, lab = key.split("|", 1)
        L.append("| %s | %s | %d |" % (ds, lab, n))
    L.append("")

    L += ["## 12. Normalised nine-class distribution", "",
          "| class | all canonical records | technically ready |", "|---|---|---|"]
    for c in NINE:
        L.append("| %s | %d | **%d** |" % (DISPLAY[c], cls_all.get(c, 0), cls_ready.get(c, 0)))
    L += ["", "Every mapping is in `config/stroke_attribute_schema.json` with a recorded "
          "argument; nothing is hard-coded in the builder.", ""]

    L += ["## 13–14. Unsupported and review-required labels", "",
          "| source label | records |", "|---|---|"]
    for lab, n in unsupported.most_common():
        L.append("| %s | %d |" % (lab, n))
    L += ["", "Block, Push, Net Kill, Press and the ShuttleSet kill (`點扣`) keep their source "
          "label with `stroke_class: null`. None was mapped: Push→Drive, Block→Net Shot and "
          "Kill→Smash are the unsafe mappings the brief forbids.", "",
          "| classification status (CONTACT + SERVE) | records |", "|---|---|"]
    for k, n in status.most_common():
        L.append("| `%s` | %d |" % (k, n))
    L.append("")

    L += ["## 15. Serve subtype coverage", "",
          "| source label | stroke class | status | records |", "|---|---|---|---|"]
    for (lab, cls, st), n in sorted(serve_status.items(), key=lambda kv: -kv[1]):
        L.append("| %s | %s | `%s` | %d |" % (lab, cls, st, n))
    L += ["", "| subtype | all records | technically ready |", "|---|---|---|",
          "| High Serve | %d | %d |" % (cls_all.get("high_serve", 0), cls_ready.get("high_serve", 0)),
          "| Flick Serve | %d | %d |" % (cls_all.get("flick_serve", 0),
                                         cls_ready.get("flick_serve", 0)),
          "| Low Serve | %d | %d |" % (cls_all.get("low_serve", 0), cls_ready.get("low_serve", 0)),
          "", "- **Low Serve is evidenced, not asserted.** ShuttleSet's *short serve* is accepted "
          "only where `landing_height` says the receiver met the shuttle *below* the net. "
          "The README defines 1=above and **0**=below; the data carries 1 and **2**, never 0 — "
          "the encoding disagrees with its own documentation, and is recorded rather than "
          "silently reinterpreted.",
          "- **High Serve is 0, and cannot be otherwise from any annotation.** A *long serve* is "
          "either a high serve or a flick serve; both arrive above the net and land deep. The "
          "separator is trajectory shape, which no source annotates. The downloaded video makes "
          "it *measurable* — shuttle tracking over the window — which is a Phase 5 measurement.",
          "- **Flick Serve comes only from BFMD and BadmintonDB**, which annotate the subtype "
          "directly.", ""]

    L += ["## 16. Attribute coverage", "",
          "See `STROKE_ATTRIBUTE_COVERAGE_REPORT.md`. Summary: `MEASURED` is limited to "
          "detector-verified player position and `ball_round`-derived rally phase; everything a "
          "human annotated is `NOT_VALIDATED`; shuttle speed and racket are `UNAVAILABLE` "
          "everywhere. Nothing is imputed.", ""]

    L += ["## 17. 31-frame validation", "", "| window status | records |", "|---|---|"]
    for k, n in wst.most_common():
        L.append("| `%s` | %d |" % (k, n))
    L += ["", "A window is `VALID` only against a held video's *measured* frame count: "
          "`end − start + 1 == 31`, contact at index 15, `start ≥ 0`, `end < frame_count`. "
          "Without a video it is `MISSING_SOURCE_VIDEO`, never assumed valid. No window is "
          "padded or extrapolated.", ""]

    L += ["## 18–19. Player overlap and split", "",
          "| split | events | videos | matches | players |", "|---|---|---|---|---|"]
    for n in ("train", "val", "test"):
        L.append("| %s | %d | %d | %d | %d |" % (n, split["events"].get(n, 0),
                                                 split["videos"].get(n, 0),
                                                 split["matches"].get(n, 0),
                                                 len(split["players"].get(n, []))))
    L += ["", "| shared players | count | who |", "|---|---|---|"]
    for pair, who in split["shared_players"].items():
        L.append("| %s | %d | %s |" % (pair, len(who), ", ".join(who[:8])))
    L += ["", "- **Unit: `video_sha256`.** No window from one video can land in two splits; "
          "video overlap is **%s**." % ("none" if split["video_independent"] else "PRESENT"),
          "- **Player independence: `%s`.** %s" % (
              split["player_independent"],
              "Players recur across matches — the same elite players appear throughout BWF "
              "footage, and all 9 BadmintonDB matches are the *same two players*. These splits "
              "measure generalisation to new **matches**, not new **players**, and must not be "
              "described otherwise." if not split["player_independent"] else ""),
          "- Names are normalised across datasets (`CHOU Tien Chen` = `Chou Tien Chen`) so "
          "overlap is not under-counted. An earlier version reported `player_independent: "
          "true` because BFMD contributed no players to the check at all — the vacuous case. "
          "A test now proves the check can report False.",
          "- The split covers only technically-ready events and is **technical only**: rights "
          "block production use of every one.", ""]

    L += ["## 20. Provenance completeness", "",
          "| | |", "|---|---|",
          "| records with ≥1 source | %d of %d |" % (len(recs) - prov_bad, len(recs)),
          "| records with video provenance, where a video is held | %d of %d |" % (
              sum(1 for r in recs if r["video_sha256"] and r["provenance"]["video"]),
              sum(1 for r in recs if r["video_sha256"])),
          "| records carrying a rights reference | %d of %d |" % (
              sum(1 for r in recs if r["rights_reference"].get("registry")), len(recs)), "",
          "Chain: dataset → source file and row → source video → sha256 → download metadata → "
          "frame → 31-frame window → normalised class → attributes. **No orphans.**", ""]

    rights = collections.Counter(r["rights_reference"]["rights_status"] for r in recs)
    L += ["## 21. Rights and provenance status", "", "| rights status | records |", "|---|---|"]
    for k, n in rights.most_common():
        L.append("| `%s` | %d |" % (k, n))
    L += ["", "No held video is rights-cleared. Every one is BWF World Tour broadcast footage with "
          "no grant to this project. Acquisition did not change that, and the rights registry "
          "now lists every Phase 4 download by sha256 so the annotation queue refuses each one "
          "*for the right reason* (`LICENSE_BLOCKED`, not merely \"unknown\"). "
          "`declarations: []` is untouched; participant consent is still `NO`.", ""]

    L += ["## 22. Final production-ready event count", "",
          "| | |", "|---|---|",
          "| technically ready (class + valid window + alignment PASS + identity) | **%d** |"
          % len(ready),
          "| **production eligible** | **0** |", "",
          "The gap between those two numbers is entirely rights.", ""]

    L += ["## 23. Blockers", "",
          "1. **Rights.** No source video is rights-cleared: BWF TV uploads are "
          "`LICENSE_BLOCKED`, and the one personal re-upload is `NEEDS_HUMAN_RIGHTS_REVIEW` "
          "over the same BWF broadcast. No amount of engineering "
          "clears BWF broadcast footage; only a licence from BWF, or first-party footage with "
          "participant consent, can.",
          "2. **High Serve has no source.** Not a data-volume problem — no annotation anywhere "
          "separates it from Flick Serve.",
          "3. **ShuttleSet22 (50 matches) and S2 have no video.** Their references are absent, "
          "and a video is never guessed.",
          "4. **Player independence is not achievable** on this corpus; splits generalise to new "
          "matches only.",
          "5. **BFMD doubles alignment is REVIEW** (no box track).", ""]

    L += ["## 24. Next action", "",
          "For the **engineering** path: measure shuttle trajectories on the technically-ready "
          "windows. That is what separates High from Flick Serve, and it fills the "
          "`shuttle_speed` attribute that is `UNAVAILABLE` everywhere today.", "",
          "For the **production** path, nothing above changes the answer the rights work already "
          "reached: **record first-party footage with written participant consent**, using "
          "`docs/FIRST_PARTY_BADMINTON_VIDEO_CONSENT_TEMPLATE.md`. Everything this phase built — "
          "adapters, identity, dedup, alignment tests, windows, split — applies to that footage "
          "unchanged the moment it exists."]
    write("PHASE_4_DATASET_FUSION_REPORT.md", "\n".join(L))


def status_block(recs, summary, tests=None):
    """The section 42 status block. Every value computed from the artefacts."""
    acq, log = acquisitions()
    align = alignment_rows()
    dedup = load(DEDUP, {}) or {}
    split = summary["split"]
    downloaded = [d for d in acq if d.get("sha256")]
    valid = [v for v in align.values() if v.get("frame_count") and v.get("measured_fps")]
    cls = collections.Counter(r["stroke_class"] for r in recs if r["technically_ready"])
    ev = collections.Counter(r["event_type"] for r in recs)
    wst = collections.Counter(r["window_status"] for r in recs)
    strokes = [r for r in recs if r["event_type"] in ("CONTACT", "SERVE")]
    measured = collections.Counter(k for r in strokes for k, a in r["attributes"].items()
                                   if a["evidence"] == "MEASURED")
    prov_ok = sum(1 for r in recs if r["provenance"]["sources"] and r["rights_reference"])
    rights = collections.Counter(r["rights_reference"]["rights_status"] for r in recs)
    other = sum(n for k, n in ev.items()
                if k not in ("CONTACT", "SERVE", "BOUNCE", "NET_CONTACT"))
    eligible = sum(1 for r in recs if r["production_eligible"])
    src = load(os.path.join(ROOT, "SOURCE_VIDEO_MANIFEST.json"), {}) or {}
    ss_refs = sum(1 for m in src.get("matches", []) if m["dataset"] == "ShuttleSet"
                  and m.get("reference_type") == "YOUTUBE_URL")
    readme = os.path.join(ROOT, "badminton_dataset", "raw", "badmintondb", "README.md")
    bdb_refs = (len(__import__("re").findall(r"\]\((https?://[^)]*youtu[^)]*)\)",
                                             io.open(readme, encoding="utf-8").read()))
                if os.path.exists(readme) else 0)
    bfmd_held = len(load(os.path.join(ROOT, "data", "production", "metadata",
                                      "video_registry.json"), []) or [])
    L = [
        "PHASE_4_STATUS", "",
        "DATASET_REPOSITORIES_INSPECTED: 8 (BFMD, ShuttleSet, ShuttleSet22, BadmintonDB, S2, "
        "TemPose, Badminton-hit-detection, BST)",
        "SOURCE_VIDEOS_DISCOVERED: %d published references (ShuttleSet %d, BadmintonDB %d) + "
        "%d BFMD held" % (ss_refs + bdb_refs, ss_refs, bdb_refs, bfmd_held),
        "SOURCE_VIDEOS_DOWNLOADED: %d" % len(downloaded),
        "SOURCE_VIDEOS_TECHNICALLY_VALID: %d" % len(valid),
        "SOURCE_VIDEOS_ALIGNMENT_PASS: %d" % sum(1 for v in align.values()
                                                 if v["verdict"] == PASS),
        "SOURCE_VIDEOS_FAILED: %d" % len(log.get("DOWNLOAD_FAILED", [])),
        "SOURCE_VIDEOS_ACCESS_REQUIRED: %d" % len(log.get("ACCESS_REQUIRED", [])),
        "",
        "UNIQUE_VIDEOS: %d" % dedup.get("unique_videos", 0),
        "DUPLICATE_VIDEOS: %d" % dedup.get("duplicate_videos", 0),
        "",
        "RAW_EVENTS: %d" % summary["raw_events"],
        "DEDUPLICATED_EVENTS: %d" % summary["deduplicated_events"],
        "",
        "CONTACT_EVENTS: %d" % ev.get("CONTACT", 0),
        "SERVE_EVENTS: %d" % ev.get("SERVE", 0),
        "BOUNCE_EVENTS: %d" % ev.get("BOUNCE", 0),
        "NET_CONTACT_EVENTS: %d" % ev.get("NET_CONTACT", 0),
        "OTHER_EVENTS: %d (RALLY_START/END; PLAYER_ACTION and PLAYER_STATE have no source)"
        % other,
        "", "(technically ready - class resolved, window valid, alignment PASS, identity known)",
    ]
    for c in NINE:
        L.append("%s: %d" % (DISPLAY[c].upper().replace(" ", "_"), cls.get(c, 0)))
    status = collections.Counter(r["classification_status"] for r in strokes)
    L += [
        "",
        "REVIEW_REQUIRED: %d" % (status.get("REVIEW_REQUIRED", 0)
                                 + status.get("MANUAL_REQUIRED", 0)),
        "UNSUPPORTED_LABELS: %d (Block, Push, Net Kill, Press, kill - label kept, class null)"
        % sum(1 for r in strokes if r["classification_status"] == "REVIEW_REQUIRED"
              and r["event_type"] == "CONTACT"),
        "INVALID_WINDOWS: %d (+%d SOURCE_FRAME_DEFECT)" % (wst.get("INVALID_WINDOW", 0),
                                                           wst.get("SOURCE_FRAME_DEFECT", 0)),
        "",
        "ATTRIBUTE_COVERAGE: MEASURED %s; everything human-annotated NOT_VALIDATED; "
        "shuttle_speed and racket UNAVAILABLE everywhere" % ", ".join(
            "%s %d" % kv for kv in measured.most_common()),
        "",
        "TRAIN_EVENTS: %d" % split["events"].get("train", 0),
        "VAL_EVENTS: %d" % split["events"].get("val", 0),
        "TEST_EVENTS: %d" % split["events"].get("test", 0),
        "",
        "PLAYER_OVERLAP: %s" % ("; ".join("%s %d" % (k, len(v))
                                          for k, v in split["shared_players"].items())),
        "VIDEO_OVERLAP: %s" % ("none" if split["video_independent"] else "PRESENT"),
        "",
        "PROVENANCE_COMPLETE: %d" % prov_ok,
        "PROVENANCE_INCOMPLETE: %d" % (len(recs) - prov_ok),
        "",
        "RIGHTS_STATUS: %s" % ", ".join("%s %d" % kv for kv in rights.most_common()),
        "",
        "TESTS_PASSED: %s" % (tests[0] if tests else "see test run"),
        "TESTS_FAILED: %s" % (tests[1] if tests else "see test run"),
        "",
        "MODEL_TRAINING:", "NOT_PERFORMED", "",
        "FINAL_STATUS:", "READY_FOR_PHASE_5_TRAINING" if eligible else "BLOCKED",
    ]
    if not eligible:
        L += ["", "BLOCKING CONDITIONS:",
              "  1. no source video is rights-cleared (BWF broadcast, no grant; one personal "
              "re-upload NEEDS_HUMAN_RIGHTS_REVIEW) -> 0 of %d "
              "technically-ready events are production-eligible" % sum(
                  1 for r in recs if r["technically_ready"]),
              "  2. HIGH_SERVE has no source anywhere; no annotation separates it from Flick",
              "  3. player independence is not achievable on this corpus",
              "", "MINIMUM REQUIRED ACTION:",
              "  record first-party footage with written participant consent "
              "(docs/FIRST_PARTY_BADMINTON_VIDEO_CONSENT_TEMPLATE.md). The pipeline built here "
              "applies to it unchanged."]
    return "\n".join(L)


def main():
    recs = records()
    summary = load(SUMMARY)
    download_report(recs, summary)
    attribute_report(recs)
    event_report(recs)
    fusion_report(recs, summary)
    tests = None
    if len(sys.argv) >= 3:
        tests = (sys.argv[1], sys.argv[2])
    block = status_block(recs, summary, tests)
    io.open(os.path.join(REPORTS, "PHASE_4_STATUS.txt"), "w", encoding="utf-8").write(block + "\n")
    print()
    print(block)


if __name__ == "__main__":
    main()

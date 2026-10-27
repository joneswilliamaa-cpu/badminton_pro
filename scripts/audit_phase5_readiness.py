"""
PHASE 5 - dataset readiness audit for 9-class temporal training. Trains nothing.

    python scripts/audit_phase5_readiness.py

WHAT "READY" MEANS HERE, IN FOUR TIERS
    T0 canonical     every record in data/manifests/production_stroke_manifest.jsonl
    T1 classified    a CONTACT/SERVE whose stroke_class is one of the nine
    T2 aligned       Phase 4's `technically_ready`: T1 + valid 31-frame window + alignment PASS
                     + known identity
    T3 feature-ready T2 AND a (31, 104) tensor can actually be built for it by the project's
                     own feature pipeline (src/stroke/feature_builder.py via
                     src/stroke/temporal_dataset.py)

    Only T3 is a training candidate. Phase 4 reported T2 as "technically ready", and this
    audit found T2 overstates readiness for two independent reasons, both measured below:

      1. FEATURE EVIDENCE. The builder needs per-frame pose, shuttle and a court frame. Those
         exist only as BFMD's own annotations. The 41 downloaded ShuttleSet videos have
         aligned windows and nothing to compute 104 features from, until perception is run.
      2. CONTACT INSTANT. src/stroke/labels.py declares ShuttleSet22
         BLOCKED_NO_CONTACT_FRAME: frame_num is "the stroke's frame, which the source does not
         label as a contact instant". Phase 4's alignment test separates offset 0 from +-30
         frames - it proves placement to about a second, not to the frame. A systematic few-
         frame offset would pass it and put contact at index 10 or 20 instead of 15.

WHAT IT WILL NOT DO
    - write train/val/test manifests while any class has no feature-ready example
    - oversample, relabel, or map a serve to a subtype
    - build a second split: the authoritative badminton_dataset/unified/splits is inherited
"""
from __future__ import annotations

import collections
import importlib.util
import io
import json
import math
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

MANIFEST = os.path.join(ROOT, "data", "manifests", "production_stroke_manifest.jsonl")
CACHE = os.path.join(ROOT, "outputs", "stroke_windows", "BFMD_offline.npz")
CACHE_MANIFEST = os.path.join(ROOT, "outputs", "stroke_windows", "BFMD_offline_manifest.json")
SCHEMA = os.path.join(ROOT, "config", "stroke_attribute_schema.json")
REPORTS = os.path.join(ROOT, "reports")
OUT_JSON = os.path.join(REPORTS, "phase5_readiness.json")
TRAIN_OUT = [os.path.join(ROOT, "data", "manifests", "production_stroke_%s.jsonl" % p)
             for p in ("train", "val", "test")]

NINE = ["smash", "drop", "clear", "drive", "lift", "net_shot",
        "high_serve", "flick_serve", "low_serve"]
DISPLAY = {"smash": "Smash", "drop": "Drop", "clear": "Clear", "drive": "Drive",
           "lift": "Lift", "net_shot": "Net Shot", "high_serve": "High Serve",
           "flick_serve": "Flick Serve", "low_serve": "Low Serve"}
SOURCES = ["BFMD", "ShuttleSet", "ShuttleSet22", "BadmintonDB", "TemPose", "S2",
           "Badminton-hit-detection"]
PARTS = ["train", "val", "test", "unseen_video_test"]
EVENT_ID = re.compile(r"^evt_[0-9a-f]{24}$")
PLAYER_PRESENT, SHUTTLE_PRESENT = 51, 79

# Where per-frame feature evidence exists, and where it does not. Read from
# src/stroke/labels.py TEMPORAL_TRAINABILITY and the unified corpus's conversion summary,
# not assumed: BFMD is the only source with per-frame pose, shuttle and court annotations.
FEATURE_EVIDENCE = {
    "BFMD": "AVAILABLE",
    "ShuttleSet": "MISSING_NO_PER_FRAME_POSE_SHUTTLE_COURT",
    "ShuttleSet22": "MISSING_NO_VIDEO",
    "BadmintonDB": "MISSING_NO_PER_FRAME_POSE_SHUTTLE_COURT",
    "S2": "MISSING_NO_VIDEO",
}
CONTACT_INSTANT = {
    "BFMD": "VERIFIED_BY_SOURCE",
    "ShuttleSet": "UNVERIFIED_TO_THE_FRAME",
    "ShuttleSet22": "UNVERIFIED_TO_THE_FRAME",
    "BadmintonDB": "UNVERIFIED_TO_THE_FRAME",
    "S2": "UNVERIFIED_TO_THE_FRAME",
}


def load(path, default=None):
    if not os.path.exists(path):
        return default
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def builder():
    spec = importlib.util.spec_from_file_location(
        "b", os.path.join(ROOT, "scripts", "build_production_stroke_manifest.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def pct(a, b):
    return "%.1f%%" % (100.0 * a / b) if b else "0.0%"


# ============================================================ step 1: verify every record
def verify_records(B):
    recs = []
    with io.open(MANIFEST, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                recs.append(json.loads(line))

    classes = set(NINE)
    forbidden = set(load(SCHEMA)["never_a_production_class"])
    identities = collections.Counter()
    for r in recs:
        if r.get("video_sha256") and r.get("contact_frame") is not None:
            identities[(r["video_sha256"], r["contact_frame"], r["player_id"],
                        r["event_type"])] += 1

    reasons_all = collections.Counter()
    per_record = []
    for r in recs:
        why = []
        if not EVENT_ID.match(str(r.get("event_id") or "")):
            why.append("INVALID_EVENT_ID")
        body = {k: v for k, v in r.items() if k != "record_digest"}
        if B.digest(body) != r.get("record_digest"):
            why.append("MALFORMED_RECORD_DIGEST")
        if not r.get("provenance", {}).get("sources"):
            why.append("MISSING_PROVENANCE")
        stroke_event = r["event_type"] in ("CONTACT", "SERVE")
        if not stroke_event:
            why.append("NOT_A_STROKE_EVENT")
        elif r.get("stroke_class") is None:
            why.append("NO_PRODUCTION_CLASS (%s)" % r["classification_status"])
        elif r["stroke_class"] not in classes or r["stroke_class"] in forbidden:
            why.append("UNSUPPORTED_PRODUCTION_LABEL")
        if stroke_event and r.get("stroke_class"):
            if not r.get("video_sha256"):
                why.append("MISSING_VIDEO_SHA256")
            if r.get("contact_frame") is None:
                why.append("MISSING_CONTACT_FRAME")
            ws, we = r.get("window_start"), r.get("window_end")
            if ws is None or we is None or we - ws + 1 != 31 or r["window_status"] != "VALID":
                why.append("INVALID_31_FRAME_WINDOW (%s)" % r["window_status"])
            if r["measurement_sources"]["alignment"] != "FRAME_ALIGNMENT_PASS":
                why.append("ALIGNMENT_NOT_PASS (%s)" % r["measurement_sources"]["alignment"])
            key = (r.get("video_sha256"), r.get("contact_frame"), r["player_id"],
                   r["event_type"])
            if r.get("video_sha256") and identities[key] > 1:
                why.append("DUPLICATE_EVENT")
            if FEATURE_EVIDENCE.get(r["dataset"]) != "AVAILABLE":
                why.append("MISSING_FEATURE_EVIDENCE (%s)" % FEATURE_EVIDENCE.get(r["dataset"]))
            if CONTACT_INSTANT.get(r["dataset"]) != "VERIFIED_BY_SOURCE":
                why.append("CONTACT_INSTANT_UNVERIFIED")
        for w in why:
            reasons_all[w.split(" (")[0]] += 1
        per_record.append((r, why))
    dup_keys = sum(1 for k, n in identities.items() if n > 1)
    dup_groups = collections.defaultdict(list)
    for r in recs:
        if r.get("video_sha256") and r.get("contact_frame") is not None:
            key = (r["video_sha256"], r["contact_frame"], r["player_id"], r["event_type"])
            if identities[key] > 1:
                dup_groups[key].append(r)
    dup_detail = {
        "groups": len(dup_groups),
        "records": sum(len(v) for v in dup_groups.values()),
        "all_source_frame_defect": all(r["window_status"] == "SOURCE_FRAME_DEFECT"
                                       for v in dup_groups.values() for r in v),
        "any_technically_ready": any(r["technically_ready"]
                                     for v in dup_groups.values() for r in v),
        "datasets": dict(collections.Counter(r["dataset"] for v in dup_groups.values()
                                             for r in v)),
    }
    return recs, per_record, reasons_all, dup_detail


# ============================================================ feature-ready pool (T3)
def feature_ready_pool():
    """
    The BFMD windows the project's own pipeline built, each mapped to its 9-class target.
    Window->video is reconstructed exactly: build_dataset iterates videos in sorted order and
    appends each video's windows contiguously, and its manifest records how many each gave.
    The reconstruction is asserted, not assumed.
    """
    import numpy as np
    m = load(CACHE_MANIFEST)
    z = np.load(CACHE)
    schema = load(SCHEMA)["label_normalisation"]["BFMD"]
    idx_to_label = {c["class_index"]: c["source_label"] for c in m["taxonomy"]["classes"]}
    pool = []
    for part in PARTS:
        vids = sorted(v for v, s in m["per_video"].items() if s["partition"] == part)
        order = []
        for v in vids:
            order += [v] * m["per_video"][v]["windows"]
        X, y = z["X_" + part], z["y_" + part]
        assert len(order) == len(y), "window->video reconstruction failed for %s" % part
        for i, lab_idx in enumerate(y):
            src = idx_to_label[int(lab_idx)]
            entry = schema.get(src, {})
            stroke = entry.get("stroke") if entry.get("status") == "CLASSIFIED" else None
            x = X[i]
            player_frames = int((x[:, PLAYER_PRESENT] > 0.5).sum())
            shuttle_frames = int((x[:, SHUTTLE_PRESENT] > 0.5).sum())
            pre_sh = float((x[:15, SHUTTLE_PRESENT] > 0.5).mean())
            post_sh = float((x[16:, SHUTTLE_PRESENT] > 0.5).mean())
            pool.append({"partition": part, "video_id": order[i], "source_label": src,
                         "shuttle_pre": pre_sh, "shuttle_post": post_sh,
                         "stroke_class": stroke, "status": entry.get("status"),
                         "shape": tuple(x.shape),
                         "player_frames": player_frames, "shuttle_frames": shuttle_frames,
                         "complete": player_frames == 31 and shuttle_frames == 31,
                         "nan_values": int(np.isnan(x).sum())})
    return pool, m


# ============================================================ model compatibility
def model_compatibility(pool_arrays):
    """Real BFMD tensors through the real 9-class consumer. Forward pass only; no training."""
    import numpy as np
    import torch
    from src.stroke_temporal import classifier as CL
    clf = CL.TemporalStrokeClassifier()
    net = clf.build()
    net.eval()
    batch = np.nan_to_num(pool_arrays[:16], nan=0.0, posinf=0.0, neginf=0.0)
    with torch.no_grad():
        out = net(torch.from_numpy(batch).float())
    params = sum(p.numel() for p in net.parameters())
    return {
        "consumer": "src/stroke_temporal/classifier.py TemporalStrokeClassifier",
        "network": "src/stroke/model.py build_model (unchanged)",
        "input_shape": list(batch.shape),
        "output_shape": list(out.shape),
        "classes": list(clf.classes),
        "n_classes": len(clf.classes),
        "parameters": int(params),
        "weights": "RANDOM - a shape check, not a model. Nothing was trained.",
        "compatible": list(out.shape) == [batch.shape[0], 9] and list(batch.shape[1:]) == [31, 104],
    }


# ============================================================ assembly
def main():
    import numpy as np
    B = builder()
    recs, per_record, reasons, dup_detail = verify_records(B)
    pool, cache_manifest = feature_ready_pool()
    summary = load(os.path.join(REPORTS, "phase4_fusion_summary.json"))

    z = np.load(CACHE)
    compat = model_compatibility(z["X_train"])
    from src.stroke import feature_builder as FB

    # players per BFMD video, normalised as the builder normalises them
    players_by_video = collections.defaultdict(set)
    matches_by_video = {}
    for r in recs:
        if r["dataset"] == "BFMD" and r.get("video_id"):
            players_by_video[r["match_id"]].update(r["players_in_match"])
            matches_by_video[r["match_id"]] = r["match_id"]

    t1 = [r for r in recs if r["event_type"] in ("CONTACT", "SERVE") and r.get("stroke_class")]
    t2 = [r for r in recs if r["technically_ready"]]
    t3 = [p for p in pool if p["stroke_class"]]

    # ---- per-class tables
    def class_rows(rows, key_video, key_source):
        out = {}
        for c in NINE:
            rs = [r for r in rows if r["stroke_class"] == c]
            out[c] = {
                "events": len(rs),
                "videos": len({key_video(r) for r in rs}),
                "sources": dict(collections.Counter(key_source(r) for r in rs)),
            }
        return out

    t2_classes = class_rows(t2, lambda r: r["video_sha256"], lambda r: r["dataset"])
    for c in NINE:
        rs = [r for r in t2 if r["stroke_class"] == c]
        t2_classes[c]["matches"] = len({r["match_id"] for r in rs})
        t2_classes[c]["players"] = len({p for r in rs for p in r["players_in_match"]})
    t3_classes = {}
    for c in NINE:
        rs = [p for p in t3 if p["stroke_class"] == c]
        vids = {p["video_id"] for p in rs}
        t3_classes[c] = {
            "events": len(rs), "videos": len(vids), "matches": len(vids),
            "players": len({pl for v in vids for pl in players_by_video.get(v, ())}),
            "sources": {"BFMD": len(rs)} if rs else {},
            "complete_windows": sum(1 for p in rs if p["complete"]),
            "with_missing_evidence": sum(1 for p in rs if not p["complete"]),
            "by_partition": dict(collections.Counter(p["partition"] for p in rs)),
            "shuttle_present_pre_contact": (round(sum(p["shuttle_pre"] for p in rs) / len(rs), 3)
                                            if rs else None),
            "shuttle_present_post_contact": (round(sum(p["shuttle_post"] for p in rs) / len(rs), 3)
                                             if rs else None),
        }
    t3_total = len(t3)

    # ---- split / leakage over the feature-ready pool
    split = {}
    for part in PARTS:
        rs = [p for p in t3 if p["partition"] == part]
        vids = sorted({p["video_id"] for p in rs})
        split[part] = {"events": len(rs), "videos": vids, "matches": len(vids),
                       "players": sorted({pl for v in vids for pl in players_by_video.get(v, ())})}
    video_to_parts = collections.defaultdict(set)
    for p in t3:
        video_to_parts[p["video_id"]].add(p["partition"])
    video_leak = sorted(v for v, s in video_to_parts.items() if len(s) > 1)
    shared = {}
    for i, a in enumerate(PARTS):
        for b in PARTS[i + 1:]:
            shared["%s&%s" % (a, b)] = sorted(set(split[a]["players"]) & set(split[b]["players"]))

    missing = [c for c in NINE if t3_classes[c]["events"] == 0]
    high = t3_classes["high_serve"]["events"]
    status = "BLOCKED_FOR_9_CLASS_TRAINING" if missing else "READY_FOR_9_CLASS_TRAINING"

    doc = {
        "audit_version": "phase5_readiness/1",
        "tiers": {"T0_canonical": len(recs), "T1_classified": len(t1),
                  "T2_aligned_technically_ready": len(t2), "T3_feature_ready": t3_total},
        "rejection_reasons_all_records": dict(reasons.most_common()),
        "duplicate_identity": dup_detail,
        "t2_classes": t2_classes, "t3_classes": t3_classes,
        "t3_non_nine": dict(collections.Counter(p["source_label"] for p in pool
                                                if not p["stroke_class"])),
        "cache": {"file": os.path.relpath(CACHE, ROOT).replace("\\", "/"),
                  "total_windows": cache_manifest["total_windows"],
                  "rejected_total": cache_manifest["rejected_total"],
                  "rejected": cache_manifest["rejected"],
                  "split_source": cache_manifest["split_source"]},
        "split": split, "video_leakage": video_leak, "shared_players": shared,
        "feature": {"feature_count": len(FB.FEATURE_NAMES), "window": 31,
                    "shapes_seen": sorted({str(p["shape"]) for p in pool}),
                    "nan_values_in_pool": sum(p["nan_values"] for p in pool),
                    "presence_columns": {"player.present": PLAYER_PRESENT,
                                         "shuttle.present": SHUTTLE_PRESENT}},
        "model": compat,
        "missing_classes": missing,
        "status": status,
        "training_ready": False,
        "manifests_written": False,
    }
    # Step 9: only when every class has feature-ready examples. It does not; nothing is written,
    # and any stale file from an earlier run is removed rather than left looking current.
    for pth in TRAIN_OUT:
        if os.path.exists(pth) and missing:
            os.remove(pth)
    os.makedirs(REPORTS, exist_ok=True)
    io.open(OUT_JSON, "w", encoding="utf-8").write(json.dumps(doc, ensure_ascii=False, indent=1))

    write_reports(doc, recs, t2, t3, summary)
    print(status_block(doc, recs))


# ============================================================ reports
def serve_pool_stats():
    """How many serves exist, and where, that a High Serve effort could draw on."""
    recs = []
    with io.open(MANIFEST, encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            if r["event_type"] == "SERVE":
                recs.append(r)
    c = collections.Counter((r["dataset"], r["source_label"], r["classification_status"])
                            for r in recs)
    per_match = collections.Counter(r["match_id"] for r in recs
                                     if r["dataset"] == "ShuttleSet" and r["source_label"] == "發長球")
    return c, per_match


def wilson_n(p, half_width, z=1.96):
    return int(math.ceil(p * (1 - p) * (z / half_width) ** 2))


def write_reports(doc, recs, t2, t3, summary):
    t2c, t3c = doc["t2_classes"], doc["t3_classes"]

    # ---------------- class distribution
    L = ["# Phase 5 — class distribution", "",
         "Two tiers, because they differ and the difference is the finding.", "",
         "- **aligned** (`T2`) — Phase 4's *technically ready*: a class, a valid 31-frame "
         "window, alignment PASS, a known identity. **%d events.**" % doc["tiers"][
             "T2_aligned_technically_ready"],
         "- **feature-ready** (`T3`) — a (31, 104) tensor can actually be built by the "
         "project's own feature pipeline. **%d events. Only these are training candidates.**"
         % doc["tiers"]["T3_feature_ready"], "",
         "## Feature-ready (T3) — the training-candidate pool", "",
         "| class | events | % of pool | videos | matches | players | sources | complete windows "
         "| with missing evidence |", "|---|---|---|---|---|---|---|---|---|"]
    for c in NINE:
        d = t3c[c]
        L.append("| %s | **%d** | %s | %d | %d | %d | %s | %d | %d |" % (
            DISPLAY[c], d["events"], pct(d["events"], doc["tiers"]["T3_feature_ready"]),
            d["videos"], d["matches"], d["players"],
            ", ".join("%s %d" % kv for kv in d["sources"].items()) or "—",
            d["complete_windows"], d["with_missing_evidence"]))
    L += ["", "**High Serve = %d. Low Serve = %d.** Neither is hidden: both rows are shown at "
          "zero." % (t3c["high_serve"]["events"], t3c["low_serve"]["events"]), "",
          "*Complete window* = the hitter's pose (`player.present`) **and** the shuttle "
          "(`shuttle.present`) are present on all 31 frames, measured from the tensor itself. "
          "Incomplete windows are not errors: missing evidence is masked by the presence flags, "
          "not imputed.", "",
          "## Aligned (T2) — for comparison", "",
          "| class | events | videos | matches | players | sources |",
          "|---|---|---|---|---|---|"]
    for c in NINE:
        d = t2c[c]
        L.append("| %s | %d | %d | %d | %d | %s |" % (
            DISPLAY[c], d["events"], d["videos"], d["matches"], d["players"],
            ", ".join("%s %d" % kv for kv in sorted(d["sources"].items())) or "—"))
    L += ["", "**Low Serve is %d aligned and 0 feature-ready.** Every one comes from ShuttleSet, "
          "whose videos carry no per-frame pose, shuttle or court evidence. The brief's figure "
          "of 1,120 is the aligned count, not a trainable one." % t2c["low_serve"]["events"]]
    io.open(os.path.join(REPORTS, "PHASE_5_CLASS_DISTRIBUTION.md"), "w",
            encoding="utf-8").write("\n".join(L) + "\n")

    # ---------------- high serve requirement
    c, per_match = serve_pool_stats()
    ls_matches = len(per_match)
    ls_mean = (sum(per_match.values()) / ls_matches) if ls_matches else 0
    n_test_80_10 = wilson_n(0.80, 0.10)
    n_test_80_075 = wilson_n(0.80, 0.075)
    test_share = 0.15
    total_needed = int(math.ceil(n_test_80_075 / test_share))
    matches_needed = int(math.ceil(total_needed / ls_mean)) if ls_mean else None
    bfmd_serves = c.get(("BFMD", "serve", "MANUAL_REQUIRED"), 0)
    t3_nonnine = doc["t3_non_nine"]
    H = ["# High Serve — data requirement", "",
         "**High Serve has 0 examples in every tier.** No source annotates it, and none was "
         "manufactured: no Low or Flick Serve was relabelled, nothing was oversampled.", "",
         "## Why it is zero", "",
         "- **No source labels it.** BFMD and BadmintonDB label Flick Serve directly; nobody "
         "labels High Serve.",
         "- **ShuttleSet's *long serve* cannot be split.** A long serve is a high serve *or* a "
         "flick serve. Both arrive above the net (`landing_height` = 1 on 97%) and both land "
         "deep. The separator is trajectory shape — a high serve climbs steeply, a flick is "
         "flatter and faster — which no annotation records.", "",
         "## A practical target, from the evaluation it must support", "",
         "The binding constraint is the **test** partition, not training volume: a class you "
         "cannot measure in test is a class you cannot claim.", "",
         "| quantity | value | basis |", "|---|---|---|",
         "| test examples for a ±10 pt recall interval at recall 0.80 | **%d** | normal "
         "approximation, 95%% |"
         % n_test_80_10,
         "| test examples for a ±7.5 pt recall interval at recall 0.80 | **%d** | normal "
         "approximation, 95%% |"
         % n_test_80_075,
         "| test share under the inherited split | ~15% | video-disjoint 70/15/15 target |",
         "| **total High Serve examples needed** | **≈ %d** | %d ÷ 0.15 |"
         % (total_needed, n_test_80_075),
         "| long serves per ShuttleSet match (observed) | %.1f | %d long serves over %d matches |"
         % (ls_mean, sum(per_match.values()), ls_matches),
         "| **matches of footage needed** | **≥ %s** | a LOWER bound: it assumes every long "
         "serve is a high serve. Some are flicks, so the real number is higher |" %
         matches_needed, "",
         "The test examples must also come from **matches that are not in training** — the "
         "split is video-disjoint — so the %d test examples need their own matches, not a "
         "share of the training ones." % n_test_80_075, "",
         "For comparison, Flick Serve has **%d** feature-ready examples — far below this "
         "target too." % doc["t3_classes"]["flick_serve"]["events"], "",
         "## Where High Serves could actually come from", "",
         "| route | pool | what it needs | feature-ready? |", "|---|---|---|---|",
         "| **BFMD generic serves** | **%d** (%d with a built window) | a person to subtype each "
         "serve from the video, aided by BFMD's own annotated shuttle trajectory | **yes** — "
         "BFMD carries per-frame pose, shuttle and court |" % (
             bfmd_serves, t3_nonnine.get("serve", 0)),
         "| ShuttleSet long serves | %d | trajectory measurement or human review; plus per-frame "
         "pose/shuttle/court from perception; plus a verified contact instant | no |" % c.get(
             ("ShuttleSet", "發長球", "REVIEW_REQUIRED"), 0),
         "| first-party recording | unlimited | the serve collection protocol; written "
         "participant consent | yes, once perception runs |", "",
         "**The BFMD generic serves are the fastest route by far.** They already have 31x104 "
         "windows, and BFMD's human-annotated shuttle positions make the subtype *measurable* "
         "— apex height and flight time over the window — rather than guessed. Subtyping them "
         "also yields feature-ready **Low Serves**, which the pool currently has none of.", "",
         "**Every route above except the last is `LICENSE_BLOCKED`.** BFMD's terms restrict it "
         "to non-commercial research and the footage belongs to BWF TV. Those routes can "
         "produce a research model. Only first-party footage with consent can produce a "
         "production one."]
    io.open(os.path.join(REPORTS, "HIGH_SERVE_DATA_REQUIREMENT.md"), "w",
            encoding="utf-8").write("\n".join(H) + "\n")

    # ---------------- readiness report
    rr = doc["rejection_reasons_all_records"]
    sp = doc["split"]
    R = ["# Phase 5 — dataset readiness", "",
         "**Status: `%s`**  ·  **TRAINING_READY: NO**" % doc["status"], "",
         "No model was trained. **No train/val/test manifest was written** — the brief allows "
         "them only when every class has valid examples, and %s do not." % ", ".join(
             DISPLAY[c] for c in doc["missing_classes"]), "", "---", "",
         "## 1–3. Event counts", "",
         "| tier | events |", "|---|---|",
         "| raw (before dedup) | %d |" % summary["raw_events"],
         "| T0 canonical records | %d |" % doc["tiers"]["T0_canonical"],
         "| T1 classified into the nine | %d |" % doc["tiers"]["T1_classified"],
         "| T2 aligned (Phase 4 *technically ready*) | %d |" % doc["tiers"][
             "T2_aligned_technically_ready"],
         "| **T3 feature-ready — VALID** | **%d** |" % doc["tiers"]["T3_feature_ready"],
         "| rejected (T0 − T3) | %d |" % (doc["tiers"]["T0_canonical"] - doc["tiers"][
             "T3_feature_ready"]), "",
         "### A correction to Phase 4", "",
         "Phase 4 reported %d events *technically ready*, and this brief took that as the "
         "trainable pool. It is not, for two reasons the Phase 4 check did not test:" %
         doc["tiers"]["T2_aligned_technically_ready"], "",
         "1. **No feature evidence.** `src/stroke/feature_builder.py` builds each window from "
         "per-frame pose, shuttle and a court frame. Those exist only as BFMD's own "
         "annotations. The ShuttleSet and BadmintonDB videos have aligned windows and nothing "
         "to compute features from until the perception stack runs on them.",
         "2. **Contact instant unverified to the frame.** `src/stroke/labels.py` declares "
         "ShuttleSet22 `BLOCKED_NO_CONTACT_FRAME`: *\"frame_num is the stroke's frame, which "
         "the source does not label as a contact instant.\"* Phase 4's alignment test "
         "separates offset 0 from ±30 frames — placement to about a second, not to the frame. "
         "Three strokes checked by eye showed contact within ±1 frame; that is not enough to "
         "overturn a declared project position for ~25,000 events.", "",
         "Phase 4 described T2 accurately as *aligned windows*; calling it *technically ready* "
         "for training overstated it.", "",
         "### Why records are rejected (a record can carry several reasons)", "",
         "| reason | records |", "|---|---|"]
    for k, n in rr.items():
        R.append("| `%s` | %d |" % (k, n))
    R += ["", "## 4. Class distribution (T3 feature-ready)", "",
          "| class | events | % |", "|---|---|---|"]
    for c in NINE:
        R.append("| %s | %d | %s |" % (DISPLAY[c], t3c[c]["events"],
                                       pct(t3c[c]["events"], doc["tiers"]["T3_feature_ready"])))
    R += ["", "Full per-class detail, including the T2 tier, in `PHASE_5_CLASS_DISTRIBUTION.md`.",
          "", "Also in the cached pool but **not** training candidates: %s. They keep their "
          "source label and no class." % ", ".join("%s %d" % kv for kv in sorted(
              doc["t3_non_nine"].items())), "",
          "## 5. Source contribution", "",
          "| class | BFMD | ShuttleSet | ShuttleSet22 | BadmintonDB | TemPose | S² | hit-detection |",
          "|---|---|---|---|---|---|---|---|"]
    for c in NINE:
        src = t3c[c]["sources"]
        R.append("| %s | %s |" % (DISPLAY[c], " | ".join(str(src.get(s, 0)) for s in (
            "BFMD", "ShuttleSet", "ShuttleSet22", "BadmintonDB", "TemPose", "S2",
            "Badminton-hit-detection"))))
    R += ["", "Feature-ready examples come **only from BFMD**. TemPose released no data; "
          "hit-detection shipped no source video; ShuttleSet22 and S² have no video; ShuttleSet "
          "and BadmintonDB have video but no per-frame evidence. Nothing is attributed to a "
          "source that did not produce it.", "",
          "## 6–8. Video, match and player distribution", "",
          "| partition | events | videos | matches | players |", "|---|---|---|---|---|"]
    for p in PARTS:
        R.append("| %s | %d | %d | %d | %d |" % (p, sp[p]["events"], len(sp[p]["videos"]),
                                                 sp[p]["matches"], len(sp[p]["players"])))
    R += ["", "Each BFMD video is one match, so videos = matches. **The test partition is ONE "
          "match**, and so is `unseen_video_test`. Every per-class test metric would rest on "
          "one match's players, lighting and camera.", "",
          "## 9. Duplicate audit", "",
          "Identity `video_sha256 + contact_frame + normalized_player_id` (+ event type): "
          "**%d** keys recur, covering %d records (%s). **Every one is a "
          "`SOURCE_FRAME_DEFECT` group: %s** — the ShuttleSet rallies where several distinct "
          "strokes carry one frame number, which Phase 4 deliberately kept apart rather than "
          "merging. **Any of them technically ready: %s.** The feature-ready pool contains no "
          "duplicate. Records without a verified player keep `IDENTITY_UNVERIFIED`; none was "
          "given an invented identity." % (
              doc["duplicate_identity"]["groups"], doc["duplicate_identity"]["records"],
              ", ".join("%s %d" % kv for kv in doc["duplicate_identity"]["datasets"].items()),
              "yes" if doc["duplicate_identity"]["all_source_frame_defect"] else "NO",
              "yes" if doc["duplicate_identity"]["any_technically_ready"] else "no"), "",
          "## 10. 31-frame audit", "",
          "Every feature-ready tensor has shape %s — 31 frames × %d features. No padding, "
          "synthetic frame or interpolation: the cache records *\"no window, sample or label was "
          "synthesised\"*, and its %d rejected windows are each counted under a named reason "
          "(%s)." % (", ".join(doc["feature"]["shapes_seen"]), doc["feature"]["feature_count"],
                     doc["cache"]["rejected_total"],
                     ", ".join("%s %d" % kv for kv in doc["cache"]["rejected"].items())), "",
          "## 11. Missing-evidence audit", "",
          "| class | complete windows | with missing evidence |", "|---|---|---|"]
    for c in NINE:
        R.append("| %s | %d | %d |" % (DISPLAY[c], t3c[c]["complete_windows"],
                                       t3c[c]["with_missing_evidence"]))
    R += ["", "| class | shuttle present before contact | after contact |", "|---|---|---|"]
    for c in NINE:
        if t3c[c]["events"]:
            R.append("| %s | %.0f%% | %.0f%% |" % (DISPLAY[c],
                                                  100 * t3c[c]["shuttle_present_pre_contact"],
                                                  100 * t3c[c]["shuttle_present_post_contact"]))
    R += ["", "**Serve windows are incomplete by construction, not by defect.** Before a serve the "
          "shuttle is in the server's hand, not in flight, so no serve can have the shuttle on "
          "all 31 frames — Flick Serve's 0 complete windows is physics. Rally strokes have the "
          "shuttle throughout. A model must therefore learn serves from a window whose first "
          "half has no shuttle channel, which the presence flag tells it explicitly."]
    R += ["", "**%d NaN values across the pool, by construction.** `feature_builder._safe` writes "
          "an absent measurement as `0.0` and sets that channel's presence flag "
          "(`player.present`, `shuttle.present`, `opponent.present`) to 0, so absence is carried "
          "by the flag, never by a plausible-looking value the model could mistake for a "
          "measurement. That is what *masked, not imputed* means for these tensors. (The NaN "
          "path in `src/stroke_temporal/modalities.py` is the separate modality-ablation mask.)"
          % doc["feature"]["nan_values_in_pool"], "",
          "## 12–13. Split and leakage", "",
          "The split is **inherited** from `badminton_dataset/unified/splits`, which "
          "`src/stroke/temporal_dataset.py` treats as authoritative. **Phase 4's split was "
          "found to contradict it on 5 of 12 BFMD videos, and put the designated "
          "`unseen_video_test` video into TRAIN.** That was fixed in this phase: the builder "
          "now inherits every existing assignment and only assigns videos the split has never "
          "seen. A test pins zero conflicts.", "",
          "| check | result |", "|---|---|",
          "| video in more than one partition | **%s** |" % (
              "none" if not doc["video_leakage"] else ", ".join(doc["video_leakage"])),
          "| player overlap | %s |" % "; ".join(
              "%s %d" % (k, len(v)) for k, v in doc["shared_players"].items() if v), "",
          "**Player independence is not achieved.** Shi Yu Qi appears in 7 of the 12 BFMD "
          "matches. Any metric measures generalisation to new *matches*, not new *players*.", "",
          "## 14. High Serve", "",
          "**0 in every tier. `HIGH_SERVE_DATA_REQUIRED`.** Target and routes in "
          "`HIGH_SERVE_DATA_REQUIREMENT.md`.", "",
          "## 15. Flick Serve", "",
          "**%d feature-ready**, all BFMD, from %d video(s); by partition %s. The raw count is "
          "reported before any balancing and none was applied. BadmintonDB's 45 Flick Serves "
          "are not feature-ready (no per-frame evidence; alignment REVIEW)." % (
              t3c["flick_serve"]["events"], t3c["flick_serve"]["videos"],
              t3c["flick_serve"]["by_partition"]), "",
          "## Feature and model compatibility", "",
          "| check | result |", "|---|---|",
          "| features per frame (`feature_builder.FEATURE_NAMES`) | %d |" % doc["feature"][
              "feature_count"],
          "| window length | 31 |",
          "| consumer | `%s` |" % doc["model"]["consumer"],
          "| network | `%s` |" % doc["model"]["network"],
          "| real BFMD batch in | %s |" % doc["model"]["input_shape"],
          "| logits out | %s |" % doc["model"]["output_shape"],
          "| classes | %s |" % ", ".join(doc["model"]["classes"]),
          "| **compatible** | **%s** |" % ("YES" if doc["model"]["compatible"] else "NO"), "",
          "Random weights: this is a shape check, not a model. The brief's `src/stroke/dataset.py` "
          "and `src/stroke/classifier.py` do not exist; the 9-class consumers are "
          "`src/stroke_temporal/dataset.py` and `classifier.py`, over the unchanged "
          "`src/stroke/model.py`. Nothing in `src/stroke/` was modified.", "",
          "## 16. Training readiness", "",
          "**NO**, for four independent reasons — any one is sufficient:", "",
          "1. **High Serve = 0** in every tier.",
          "2. **Low Serve = 0 feature-ready.** All 1,120 aligned Low Serves are ShuttleSet, with "
          "no per-frame evidence.",
          "3. **Evaluation is one match deep.** test = 1 video, unseen_video_test = 1 video.",
          "4. **Rights.** Every feature-ready example is BFMD: non-commercial research only, "
          "footage owned by BWF TV. A model trained on it can be a research model, not a "
          "production one.", "",
          "The fastest route to (1) and (2) together is subtyping BFMD's generic serves, which "
          "are already feature-ready. It does not touch (4). Only first-party footage with "
          "consent does."]
    io.open(os.path.join(REPORTS, "PHASE_5_DATASET_READINESS_REPORT.md"), "w",
            encoding="utf-8").write("\n".join(R) + "\n")


def status_block(doc, recs):
    t3c = doc["t3_classes"]
    sp = doc["split"]
    vids = {p for part in PARTS for p in sp[part]["videos"]}
    players = {pl for part in PARTS for pl in sp[part]["players"]}
    L = ["PHASE_5_DATASET_STATUS", "",
         "TOTAL_EVENTS: %d" % doc["tiers"]["T0_canonical"],
         "VALID_EVENTS: %d" % doc["tiers"]["T3_feature_ready"],
         "REJECTED_EVENTS: %d" % (doc["tiers"]["T0_canonical"] - doc["tiers"][
             "T3_feature_ready"]), ""]
    for c in NINE:
        L.append("%s: %d" % (DISPLAY[c].upper().replace(" ", "_"), t3c[c]["events"]))
    L += ["",
          "UNIQUE_VIDEOS: %d" % len(vids),
          "UNIQUE_MATCHES: %d" % len(vids),
          "UNIQUE_PLAYERS: %d" % len(players), "",
          "TRAIN_EVENTS: %d" % sp["train"]["events"],
          "VAL_EVENTS: %d" % sp["val"]["events"],
          "TEST_EVENTS: %d" % sp["test"]["events"],
          "(UNSEEN_VIDEO_TEST_EVENTS: %d, held out separately)" % sp["unseen_video_test"][
              "events"], "",
          "VIDEO_LEAKAGE: %s" % ("NONE" if not doc["video_leakage"] else "PRESENT"),
          "PLAYER_OVERLAP: %s" % "; ".join("%s %d" % (k, len(v))
                                          for k, v in doc["shared_players"].items() if v), "",
          "HIGH_SERVE_STATUS: HIGH_SERVE_DATA_REQUIRED (0 in every tier)", "",
          "FEATURE_COMPATIBILITY: %s (%s in -> %s out, %d features x 31 frames)" % (
              "COMPATIBLE" if doc["model"]["compatible"] else "INCOMPATIBLE",
              doc["model"]["input_shape"], doc["model"]["output_shape"],
              doc["feature"]["feature_count"]), "",
          "TRAINING_READY:", "NO"]
    return "\n".join(L)


if __name__ == "__main__":
    main()

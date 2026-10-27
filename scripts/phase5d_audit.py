"""
PHASE 5D final 9-class readiness audit. Called by `scripts/phase5d_readiness_audit.py audit`.

Loads ONLY accepted feature tensors, reconciles every count against them, measures the corpus,
and decides READY_FOR_SPLIT / READY_FOR_SPLIT_WITH_LIMITATIONS / NOT_READY_FOR_SPLIT by the
rules fixed in phase5d_readiness_audit's docstring. Writes no split and trains nothing.
"""
from __future__ import annotations

import collections
import gzip
import io
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import phase5b_serve_seed as S                                          # noqa: E402
import phase5c_serve_scale as C                                         # noqa: E402
import phase5d_readiness_audit as D                                     # noqa: E402

REPORTS = {"final": S.R("reports", "PHASE_5D_FINAL_DATASET_READINESS_REPORT.md"),
           "classes": S.R("reports", "PHASE_5D_CLASS_DISTRIBUTION.md"),
           "split": S.R("reports", "PHASE_5D_SPLIT_FEASIBILITY.md"),
           "json": D.OUT_JSON}
INDEX = os.path.join(D.OUT, "final_feature_index.jsonl")
GROUPS = ("pose.x_rel", "pose.y_rel", "pose.visibility", "player", "joint", "shuttle",
          "interaction", "opponent", "context")


def jsonl(path):
    if not os.path.exists(path):
        return []
    with io.open(path, encoding="utf-8") as fh:
        return [json.loads(l) for l in fh if l.strip()]


def group_of(name):
    head = name.split(".")[0]
    return head + "." + name.split(".")[-1] if head == "pose" else head


def table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    for r in rows:
        out.append("| " + " | ".join(str(x).replace("|", "/").replace("\n", " ")
                                     for x in r) + " |")
    return "\n".join(out)


# ==================================================================== loading
def ss_players():
    out = {}
    for line in io.open(S.MANIFEST, encoding="utf-8"):
        if '"ShuttleSet"' not in line:
            continue
        r = json.loads(line)
        if r["dataset"] == "ShuttleSet" and r.get("players_in_match"):
            out.setdefault(r["match_id"], r["players_in_match"])
            out.setdefault("evt:" + r["event_id"], r["match_id"])
    return out


def load_corpus():
    """Every accepted window with its tensor and identity. Nothing else counts."""
    import numpy as np
    ident = S.load(os.path.join(C.REP5C, "video_identity.json"))
    canon = ident["canonical_sha"]
    ssp = ss_players()
    meta = S.load(D.BFMD_WIN_JSON)
    pbv = meta["players_by_video"]
    zb = np.load(D.BFMD_WIN_NPZ)
    XB = zb["X"]
    bx = {k: XB[i] for i, k in enumerate(zb["keys"])}
    rows, rejected = [], collections.defaultdict(collections.Counter)

    for r in jsonl(D.BFMD_QC):
        if r["qc_status"] != "PASS":
            rejected[r["stroke_class"]][r["rejection_reason"]] += 1
            continue
        rows.append({"class": r["stroke_class"], "dataset": "BFMD",
                     "feature_source": "BFMD_ANNOTATION", "event_id": r["key"],
                     "video_sha256": r["video_sha256"], "canonical_video": r["video_sha256"],
                     "match": r["video_id"], "players": [D.norm_name(p) for p in
                                                         pbv.get(r["video_id"], [])],
                     "partition": r["partition"], "artifact": S.rel(D.BFMD_WIN_NPZ),
                     "artifact_key": r["key"], "X": bx[r["key"]], "record": r})

    def serve(recs, npz, cls, origin):
        z = np.load(npz)
        XT = z["X"]
        tx = {k: XT[i] for i, k in enumerate(z["keys"])}
        for r in recs:
            if r.get("qc_status") != "PASS" or r["event_id"] not in tx:
                continue
            vp = r["provenance"]["video_path"]
            ss_eid = r["event_id"].replace("xhigh_", "")
            match = r.get("match_id") or ssp.get("evt:" + ss_eid) or r.get("video_id")
            rows.append({"class": cls, "dataset": r["dataset"], "feature_source": "PERCEPTION",
                         "event_id": r["event_id"], "video_sha256": r["video_sha256"],
                         "canonical_video": canon.get(vp, r["video_sha256"]), "match": match,
                         "players": [D.norm_name(p) for p in (r.get("players_in_match")
                                                               or ssp.get(match) or [])],
                         "partition": None, "artifact": S.rel(npz),
                         "artifact_key": r["event_id"], "X": tx[r["event_id"]], "record": r,
                         "origin": origin})

    low = jsonl(os.path.join(C.OUT5C, "low_serve", "accepted.jsonl"))
    serve(low, D.LOW_NPZ, "low_serve", "phase5c")
    for r in jsonl(os.path.join(C.OUT5C, "low_serve", "rejected.jsonl")):
        rejected["low_serve"][r.get("rejection_reason")] += 1
    seed = [r for r in S.load(S.OUT_JSON)["records"] if r["target"] == "high_serve"]
    serve(seed, D.SEED_NPZ, "high_serve", "phase5b")
    for r in seed:
        if r["qc_status"] != "PASS":
            rejected["high_serve"][r.get("rejection_reason")] += 1
    hacc = jsonl(os.path.join(C.OUT5C, "high_serve", "accepted.jsonl"))
    serve(hacc, D.HIGH5C_NPZ, "high_serve", "phase5c_human")
    for r in jsonl(os.path.join(C.OUT5C, "high_serve", "rejected.jsonl")):
        if r.get("qc_status") == "REJECTED":
            rejected["high_serve"][r.get("rejection_reason")] += 1
    return rows, rejected, ident


# ==================================================================== measurements
def class_stats(rows, rejected, names):
    import numpy as np
    pi, si, oi = (names.index("player.present"), names.index("shuttle.present"),
                  names.index("opponent.present"))
    vis = [i for i, n in enumerate(names) if n.endswith(".visibility")]
    out = {}
    for c in D.NINE:
        rs = [r for r in rows if r["class"] == c]
        d = {"feature_ready": len(rs),
             "unique_videos": len({r["canonical_video"] for r in rs}),
             "unique_matches": len({r["match"] for r in rs}),
             "unique_players": len({p for r in rs for p in r["players"] if p}),
             "source_datasets": dict(collections.Counter(r["dataset"] for r in rs)),
             "feature_sources": dict(collections.Counter(r["feature_source"] for r in rs)),
             "accepted_windows": len(rs),
             "rejected_windows": sum(rejected.get(c, {}).values()),
             "rejection_reasons": dict(rejected.get(c, {})),
             "per_video": dict(collections.Counter(r["match"] for r in rs))}
        if rs:
            A = np.stack([r["X"] for r in rs])
            d["missing_evidence"] = {
                "player_absent_frame_rate": round(float((A[:, :, pi] < .5).mean()), 4),
                "shuttle_absent_frame_rate": round(float((A[:, :, si] < .5).mean()), 4),
                "opponent_absent_frame_rate": round(float((A[:, :, oi] < .5).mean()), 4),
                "pose_visibility_mean": round(float(A[:, :, vis].mean()), 4)}
            d["serve_measures"] = {
                "pre_contact_player_presence": round(float((A[:, :S.PRE, pi] > .5).mean()), 4),
                "post_contact_shuttle_presence": round(float(
                    (A[:, S.PRE + 1:, si] > .5).mean()), 4)}
            d["feature_audit"] = {
                "nan": int(np.isnan(A).sum()), "inf": int(np.isinf(A).sum()),
                "mask_violations": int(sum(1 for x in A if S.mask_violations(x, names))),
                "windows_player_all_31": int(((A[:, :, pi] > .5).sum(1) == 31).sum()),
                "ranges": {g: [round(float(A[:, :, [i for i, n in enumerate(names)
                                                    if group_of(n) == g]].min()), 3),
                               round(float(A[:, :, [i for i, n in enumerate(names)
                                                    if group_of(n) == g]].max()), 3)]
                           for g in GROUPS}}
        out[c] = d
    return out


def paired_source_comparison(rows, names):
    """
    The same BFMD events built BOTH ways: from BFMD's annotations (the cached windows) and from
    the project's perception run in Phase 5B. The difference is the pipeline, nothing else.
    Effect = mean paired difference of the window-mean / corpus SD of that window-mean.
    """
    import numpy as np
    from src.stroke import feature_builder as FB
    from src.stroke.stroke_inference import perception_to_evidence
    from streamlit_app.services.contact_stroke_service import court_frame_for
    zb = np.load(D.BFMD_WIN_NPZ)
    XA = zb["X"]
    ann = {k: XA[i] for i, k in enumerate(zb["keys"])}
    pairs = []
    for c in S.load(S.CAND)["candidates"]:
        if c["dataset"] != "BFMD" or not os.path.exists(S.perc_path(c)):
            continue
        key = "%s|%d" % (c["video_id"], c["contact_annotation"])
        if key not in ann:
            continue
        with gzip.open(S.perc_path(c), "rt", encoding="utf-8") as fh:
            recs = json.load(fh)["records"]
        cf = c["contact_annotation"]
        near = sorted(recs, key=lambda r: abs(int(r.get("frame_index", 1 << 30)) - cf))
        court = court_frame_for(c["event_id"], near)
        if court is None:
            continue
        poses, shuttle, valid = perception_to_evidence(recs)
        out = FB.WindowBuilder(court, fps=30.0, mode=FB.MODE_OFFLINE).build(
            cf, c["side"], poses, shuttle, valid)
        if out.get("features") is None:
            continue
        pairs.append((key, np.asarray(out["features"], np.float32), ann[key]))
    corpus = np.stack([r["X"] for r in rows]).mean(1)          # window-means, whole corpus
    sd = corpus.std(0)
    res = {"pairs": len(pairs), "events_tried": sum(1 for c in S.load(S.CAND)["candidates"]
                                                    if c["dataset"] == "BFMD")}
    if not pairs:
        return res
    P = np.stack([p[1] for p in pairs]).mean(1)
    A = np.stack([p[2] for p in pairs]).mean(1)
    diff = P - A
    eff = np.where(sd > 1e-9, diff.mean(0) / np.where(sd > 1e-9, sd, 1.0), 0.0)
    groups = {}
    for g in GROUPS:
        idx = [i for i, n in enumerate(names) if group_of(n) == g]
        j = max(idx, key=lambda i: abs(eff[i]))
        groups[g] = {"max_abs_effect": round(float(abs(eff[j])), 3), "feature": names[j],
                     "median_abs_effect": round(float(np.median(np.abs(eff[idx]))), 3)}
    pi, si = names.index("player.present"), names.index("shuttle.present")
    res.update({"groups": groups,
                "largest": sorted(({"feature": names[i], "effect": round(float(eff[i]), 3)}
                                   for i in range(len(names))),
                                  key=lambda d: -abs(d["effect"]))[:10],
                "presence_rates": {
                    "player_perception": round(float(P[:, pi].mean()), 3),
                    "player_annotation": round(float(A[:, pi].mean()), 3),
                    "shuttle_perception": round(float(P[:, si].mean()), 3),
                    "shuttle_annotation": round(float(A[:, si].mean()), 3)},
                "large_effect_groups": [g for g, v in groups.items()
                                        if v["max_abs_effect"] >= D.CONFOUND_EFFECT]})
    return res


def auc(a, b):
    """Rank AUC of a vs b, orientation-free (a separation measure, not a model)."""
    import numpy as np
    a, b = np.asarray(a, float), np.asarray(b, float)
    if not len(a) or not len(b):
        return None
    r = np.concatenate([a, b]).argsort().argsort() + 1
    u = (r[:len(a)].sum() - len(a) * (len(a) + 1) / 2) / (len(a) * len(b))
    return round(float(max(u, 1 - u)), 4)


def proxy_separability(rows, names, perception_only, annotation_only):
    """
    How well ONE pipeline-artifact statistic - the window-mean pose visibility, a confidence
    scale set by the pose model, with no stroke meaning - separates the perception-only classes
    from each annotation-only class. AUC near 1.0 = the class boundary is learnable from the
    pipeline alone.
    """
    vis = [i for i, n in enumerate(names) if n.endswith(".visibility")]
    m = {c: [float(r["X"][:, vis].mean()) for r in rows if r["class"] == c]
         for c in set(perception_only) | set(annotation_only)}
    return {"statistic": "window-mean pose visibility",
            "median_by_class": {c: round(float(sorted(v)[len(v) // 2]), 3) for c, v in m.items()
                                if v},
            "auc": {"%s vs %s" % (p, a): auc(m[p], m[a]) for p in perception_only
                    for a in annotation_only}}


def splits(rows, ident):
    from src.stroke import temporal_dataset as TD
    owner = TD.partition_of(TD.load_splits())
    part_videos = collections.defaultdict(set)
    for (ds, v), p in owner.items():
        part_videos[p].add(v)
    by_part = collections.defaultdict(collections.Counter)
    for r in rows:
        by_part[r["partition"] or "UNASSIGNED (serve sources)"][r["class"]] += 1
    # video / match leakage inside the one split that exists
    vparts = collections.defaultdict(set)
    mparts = collections.defaultdict(set)
    for r in rows:
        if r["partition"]:
            vparts[r["canonical_video"]].add(r["partition"])
            mparts[r["match"]].add(r["partition"])
    video_leak = sorted(v for v, ps in vparts.items() if len(ps) > 1)
    match_leak = sorted(m for m, ps in mparts.items() if len(ps) > 1)
    # cross-source: a serve video that is also a BFMD video would leak whatever the split
    bfmd_videos = {r["canonical_video"] for r in rows if r["dataset"] == "BFMD"}
    serve_videos = {r["canonical_video"] for r in rows if r["dataset"] != "BFMD"}
    cross = sorted(bfmd_videos & serve_videos)
    players = collections.defaultdict(set)
    for r in rows:
        players[r["partition"] or "SERVE_SOURCES"].update(p for p in r["players"] if p)
    pair = lambda a, b: sorted(players[a] & players[b])                   # noqa: E731
    unseen = {r["canonical_video"] for r in rows if r["partition"] == "unseen_video_test"}
    other = {r["canonical_video"] for r in rows if r["partition"]
             not in (None, "unseen_video_test")}
    unseen_leak = sorted(unseen & (other | serve_videos))
    matches_per_class = {c: len({r["match"] for r in rows if r["class"] == c}) for c in D.NINE}
    return {
        "existing_split": "badminton_dataset/unified/splits (video-level, BFMD only)",
        "class_by_partition": {p: dict(v) for p, v in by_part.items()},
        "video_leakage": video_leak, "match_leakage": match_leak,
        "cross_source_video_overlap": cross,
        "player_overlap": {
            "train_val": pair("train", "val"), "train_test": pair("train", "test"),
            "val_test": pair("val", "test"),
            "unseen_vs_train": pair("unseen_video_test", "train"),
            "serve_sources_vs_train": pair("SERVE_SOURCES", "train"),
            "serve_sources_vs_test": pair("SERVE_SOURCES", "test")},
        "unseen_video_leakage": unseen_leak,
        "unseen_video_test_classes": dict(by_part.get("unseen_video_test", {})),
        "matches_per_class": matches_per_class,
        "classes_that_cannot_reach_train_val_test": [c for c, m in matches_per_class.items()
                                                     if m < 3],
    }


def decide(cls, paired):
    present = [c for c in D.NINE if cls[c]["feature_ready"] > 0]
    zero = [c for c in D.NINE if cls[c]["feature_ready"] == 0]
    share = {c: (cls[c]["feature_sources"].get("PERCEPTION", 0) / cls[c]["feature_ready"])
             for c in present}
    perc = [c for c in present if share[c] >= D.CONFOUND_SHARE]
    annot = [c for c in present if 1 - share[c] >= D.CONFOUND_SHARE]
    aligned = bool(perc) and bool(annot) and len(perc) + len(annot) == len(present)
    large = paired.get("large_effect_groups", [])
    confound = aligned and bool(large)
    limits = {c: [w for w, bad in (
        ("events < %d" % D.LIMIT_EVENTS, cls[c]["feature_ready"] < D.LIMIT_EVENTS),
        ("matches < %d" % D.LIMIT_MATCHES, cls[c]["unique_matches"] < D.LIMIT_MATCHES),
        ("players < %d" % D.LIMIT_PLAYERS, cls[c]["unique_players"] < D.LIMIT_PLAYERS)) if bad]
        for c in present}
    limits = {c: v for c, v in limits.items() if v}
    status = ("NOT_READY_FOR_SPLIT" if zero or confound else
              "READY_FOR_SPLIT_WITH_LIMITATIONS" if limits else "READY_FOR_SPLIT")
    return {"status": status, "zero_classes": zero,
            "feature_source_share_perception": {c: round(v, 4) for c, v in share.items()},
            "perception_only_classes": perc, "annotation_only_classes": annot,
            "source_aligned_with_class": aligned, "paired_large_effect_groups": large,
            "feature_source_confound": confound, "limitations": limits,
            "high_serve_data_limitation": "high_serve" in limits}


# ==================================================================== the audit
def audit():
    import numpy as np
    from src.stroke import feature_builder as FB
    names = list(FB.FEATURE_NAMES)
    D.blind()
    rows, rejected, ident = load_corpus()
    counts = collections.Counter(r["class"] for r in rows)
    # ---- reconciliation: every counted window has exactly one tensor, of the right shape
    recon = {c: {"reported": counts.get(c, 0),
                 "tensors": sum(1 for r in rows if r["class"] == c and r["X"].shape == (31, 104)),
                 "unique_keys": len({(r["artifact"], r["artifact_key"]) for r in rows
                                     if r["class"] == c})} for c in D.NINE}
    for c, v in recon.items():
        if not v["reported"] == v["tensors"] == v["unique_keys"]:
            raise SystemExit("count does not reconcile with feature records for %s: %s" % (c, v))
    os.makedirs(D.OUT, exist_ok=True)
    with io.open(INDEX, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps({"class": r["class"], "dataset": r["dataset"],
                                 "feature_source": r["feature_source"],
                                 "event_id": r["event_id"], "artifact": r["artifact"],
                                 "artifact_key": r["artifact_key"],
                                 "canonical_video": r["canonical_video"], "match": r["match"],
                                 "partition": r["partition"]}, ensure_ascii=False) + "\n")
    cls = class_stats(rows, rejected, names)
    paired = paired_source_comparison(rows, names)
    sp = splits(rows, ident)
    dec = decide(cls, paired)
    proxy = proxy_separability(rows, names, dec["perception_only_classes"],
                               dec["annotation_only_classes"])
    blind = S.load(os.path.join(D.REP5D, "high_serve_blind_check.json"))
    c5 = S.load(C.OUT_JSON)["status"]
    prov_ok = all(r["video_sha256"] and r["record"].get("provenance", {}).get("source_file")
                  and r["record"].get("provenance", {}).get("rights_status")
                  and r["record"].get("contact_frame_source")
                  for r in rows)
    artifacts = [D.BFMD_WIN_NPZ, D.LOW_NPZ, D.SEED_NPZ, D.HIGH5C_NPZ, D.CACHE_NPZ]
    art = {S.rel(p): {"sha256": D.sha256_file(p), "mtime": os.path.getmtime(p)}
           for p in artifacts}
    bq = jsonl(D.BFMD_QC)
    status = collections.OrderedDict([
        ("TOTAL_FEATURE_READY_EVENTS", len(rows)),
        *[(c.upper(), counts.get(c, 0)) for c in D.NINE],
        ("UNIQUE_VIDEOS", len({r["canonical_video"] for r in rows})),
        ("UNIQUE_MATCHES", len({r["match"] for r in rows})),
        ("UNIQUE_PLAYERS", len({p for r in rows for p in r["players"] if p})),
        ("HIGH_SERVE_CONTACT_CONFIRMED", c5["HIGH_SERVE_CONTACT_CONFIRMED"]),
        ("HIGH_SERVE_CONTACT_UNCERTAIN", c5["HIGH_SERVE_CONTACT_UNCERTAIN"]),
        ("LOW_SERVE_FEATURE_READY", counts.get("low_serve", 0)),
        ("FLICK_SERVE_FEATURE_READY", counts.get("flick_serve", 0)),
        ("VIDEO_LEAKAGE", len(sp["video_leakage"]) + len(sp["cross_source_video_overlap"])),
        ("MATCH_LEAKAGE", len(sp["match_leakage"])),
        ("PLAYER_OVERLAP", "train/val %d, train/test %d, val/test %d players" % (
            len(sp["player_overlap"]["train_val"]), len(sp["player_overlap"]["train_test"]),
            len(sp["player_overlap"]["val_test"]))),
        ("UNSEEN_VIDEO_LEAKAGE", len(sp["unseen_video_leakage"])),
        ("FEATURE_SHAPE", "[31,104]"),
        ("FEATURE_ARTIFACT_FRESH", "PENDING"),
        ("PROVENANCE_COMPLETE", "YES" if prov_ok else "NO"),
        ("ALL_NINE_CLASSES_PRESENT", "YES" if not dec["zero_classes"] else "NO"),
        ("TRAINING", "NOT_PERFORMED"),
        ("FINAL_STATUS", dec["status"]),
    ])
    doc = {
        "generated_by": "scripts/phase5d_readiness_audit.py audit", "generated_at": D.now(),
        "training_performed": False, "splits_written": False,
        "status": status, "decision": dec, "classes": cls, "reconciliation": recon,
        "paired_source_comparison": paired, "source_proxy_separability": proxy,
        "split_feasibility": sp, "blind_check": blind,
        "high_serve": {"candidates": c5["HIGH_SERVE_CANDIDATES"],
                       "human_reviewed": c5.get("HIGH_SERVE_ANNOTATED"),
                       "contact_confirmed": c5["HIGH_SERVE_CONTACT_CONFIRMED"],
                       "contact_uncertain": c5["HIGH_SERVE_CONTACT_UNCERTAIN"],
                       "rejected_by_reviewer": c5.get("HIGH_SERVE_REJECTED_BY_REVIEWER", 0),
                       "deferred_awaiting_human_review": c5[
                           "HIGH_SERVE_PENDING_HUMAN_ANNOTATION"],
                       "accepted_5c": c5["HIGH_SERVE_VALID"]},
        "bfmd_uniform_qc": {"windows_checked": len(bq),
                            "passed": sum(1 for r in bq if r["qc_status"] == "PASS"),
                            "by_class": {c: {"checked": sum(1 for r in bq
                                                            if r["stroke_class"] == c),
                                             "passed": counts.get(c, 0) if c not in (
                                                 "low_serve", "high_serve") else None}
                                         for c in D.NINE if c not in ("low_serve",
                                                                      "high_serve")},
                            "any_failure_tally": dict(collections.Counter(
                                f for r in bq for f in r.get("all_failures", [])))},
        "feature_artifacts": art, "feature_index": S.rel(INDEX),
        "rights": "every source is LICENSE_BLOCKED for production (reports/"
                  "serve_dataset_audit.json); split readiness is a data question and "
                  "grants no licence",
    }
    import phase5d_report as REP
    REP.write_all(doc, REPORTS)
    # ---- freshness: fail the run if any report is older than a feature artifact it describes
    newest = max(v["mtime"] for v in art.values())
    stale = D.stale_reports(list(REPORTS.values()), artifacts)
    status["FEATURE_ARTIFACT_FRESH"] = "NO" if stale else "YES"
    doc["freshness"] = {"newest_feature_artifact_mtime": newest,
                        "report_mtimes": {S.rel(p): os.path.getmtime(p) for p in REPORTS.values()},
                        "stale_reports": [S.rel(p) for p in stale]}
    REP.write_all(doc, REPORTS)
    if stale:
        raise SystemExit("QC FAILED: reports older than feature artifacts: %s" % stale)
    print("PHASE_5D_STATUS")
    for k, v in status.items():
        print("%s: %s" % (k, v))
    return doc

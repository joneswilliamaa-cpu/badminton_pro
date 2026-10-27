"""
PHASE 5F QC: per-event equivalence (E1-E4), and QC of every newly perceived window.

Imports the Phase 5B/5C/5E code and never edits it - their hashes are pinned in the Phase 5E
fingerprint. Every window goes through phase5b_serve_seed.qc_one + the 5C refinements, the
contract every other window passed.
"""
from __future__ import annotations

import collections
import hashlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import phase5b_serve_seed as S                                          # noqa: E402
import phase5c_qc as Q5C                                                # noqa: E402
import phase5d_audit as A5D                                             # noqa: E402
import phase5e_unified_rebuild as E                                     # noqa: E402
import phase5e_qc as Q                                                  # noqa: E402
import phase5f_per_event as P                                           # noqa: E402
import phase5f_sources as SRC                                           # noqa: E402

R = S.R
EQUIV = os.path.join(P.OUT, "per_event_equivalence.json")
EQUIV_RULE = os.path.join(P.OUT, "equivalence_rule.json")
BFMD_QC = os.path.join(P.OUT, "bfmd_qc.jsonl")
BFMD_NPZ = os.path.join(P.OUT, "bfmd_features.npz")
SS_QC = SRC.SS_QC
SS_NPZ = SRC.SS_NPZ
ACCEPT = ("PASS", "CONTROL_PASS")
SPAN_REBUILT = "per-event span [contact-55, contact+55], fresh state (Phase 5F)"
SPAN_RALLY_START = ("Phase 5E rally-level span that OPENS at contact-55 - the per-event start "
                    "(proven equivalent: 5E 19/19 + 5F E3)")


def names():
    from src.stroke import feature_builder as FB
    return list(FB.FEATURE_NAMES)


def _sha(x):
    import numpy as np
    return None if x is None else hashlib.sha256(
        np.ascontiguousarray(x, np.float32).tobytes()).hexdigest()


def _records_hash(path):
    import gzip
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        d = json.load(fh)
    return d["span"], hashlib.sha256(json.dumps(d["records"], sort_keys=True).encode()).hexdigest()


def _qc(c, path):
    from src.stroke import feature_builder as FB
    try:
        S.perc_path = lambda _c: path
        r = S.qc_one(dict(c), False, FB, names())
    finally:
        S.perc_path = Q.S_PERC_PATH
    return r, r.pop("_X", None)


# ==================================================================== equivalence
def compare(c, path_a, path_b, kind, whole=False):
    """
    Both caches of one event: every measured component per window frame (5E's views), then
    qc_one on each; tensor exactness, max and mean difference, and the feature groups touched.
    """
    import numpy as np
    nm = names()
    cf = c["contact_annotation"]
    sa, ra = Q._records(path_a)
    sb, rb = Q._records(path_b)
    window = list(range(cf - S.PRE, cf + S.POST + 1))
    lo, hi = max(sa[0], sb[0]), min(sa[1], sb[1])
    overlap = list(range(lo, hi + 1))
    va = Q._views(ra, overlap, c.get("side") or "top", Q._court(c["event_id"], ra, window, cf))
    vb = Q._views(rb, overlap, c.get("side") or "top", Q._court(c["event_id"], rb, window, cf))
    comp = {k: {"window_frames_differing": len(Q._differing(va, vb, window, k)),
                "overlap_frames_differing": len(Q._differing(va, vb, overlap, k))}
            for k in Q.MEASURED + Q.BOOKKEEPING}
    a, xa = _qc(c, path_a)
    b, xb = _qc(c, path_b)
    keys = ("qc_status", "rejection_reason", "contact_estimate", "contact_frame",
            "window_start", "window_end", "court_source_frame", "camera_cut", "player_present",
            "shuttle_present", "player_track_quality", "side")
    both = xa is not None and xb is not None
    groups = {}
    if both:
        d = np.abs(np.asarray(xa, np.float64) - np.asarray(xb, np.float64))
        for g in A5D.GROUPS:
            idx = [i for i, n in enumerate(nm) if A5D.group_of(n) == g]
            if d[:, idx].max() > 0:
                groups[g] = round(float(d[:, idx].max()), 6)
    pres = [nm.index(n) for n in ("player.present", "shuttle.present", "opponent.present",
                                  "context.court_valid")]
    row = {"event_id": c["event_id"], "kind": kind, "class": c.get("proposed_class"),
           "spans": [sa, sb], "components": comp,
           "qc_identical": all(a.get(k) == b.get(k) for k in keys),
           "qc": [{k: a.get(k) for k in keys}, {k: b.get(k) for k in keys}],
           "tensors": ("both" if both else "neither" if xa is None and xb is None
                       else "only_first" if xa is not None else "only_second"),
           "tensor_sha256": [_sha(xa), _sha(xb)],
           "tensor_identical": bool(both and np.array_equal(xa, xb)),
           "max_abs_diff": float(np.abs(xa - xb).max()) if both else None,
           "mean_abs_diff": float(np.abs(np.asarray(xa, np.float64)
                                         - np.asarray(xb, np.float64)).mean()) if both else None,
           "feature_groups_differing": groups,
           "mask_identical": (bool(np.array_equal(xa[:, pres], xb[:, pres])
                                   and np.array_equal(xa == 0, xb == 0)) if both else None),
           "magnitude_in_window": Q._magnitude(ra, rb, window)}
    row["measured_identical_in_window"] = all(comp[k]["window_frames_differing"] == 0
                                              for k in Q.MEASURED)
    if whole:
        ha, hb = _records_hash(path_a), _records_hash(path_b)
        row["whole_span_identical"] = ha == hb
    row["equivalent"] = bool(row["qc_identical"] and row["measured_identical_in_window"]
                             and (row["tensors"] == "neither" or row["tensor_identical"])
                             and row.get("whole_span_identical", True))
    return row


def equivalence():
    rule = S.load(EQUIV_RULE)
    samp = P.equivalence_rows()
    ev = {e["event_id"]: e for e in Q.events()}
    rows = []
    # E1: the 17 Phase 5E mid-rally references
    for c in Q.equivalence_sample()["candidates"]:
        mine = P.cache_path(c["event_id"])
        if not os.path.exists(mine):
            rows.append({"event_id": c["event_id"], "kind": "E1", "status": "NOT_PERCEIVED"})
            continue
        rows.append(dict(compare(c, Q.ref_cache(c), mine, "E1", whole=True), status="COMPARED"))
    # E2: independence - rebuild cache vs fresh-process reverse-order re-run
    for r in samp["rebuilt"]:
        c = Q.candidate(ev[r["event_id"]])
        a, b = P.cache_path(r["event_id"]), os.path.join(
            P.EQ_RERUN, os.path.basename(P.cache_path(r["event_id"])))
        if not (os.path.exists(a) and os.path.exists(b)):
            rows.append({"event_id": r["event_id"], "kind": "E2", "status": "NOT_PERCEIVED"})
            continue
        rows.append(dict(compare(c, a, b, "E2", whole=True), status="COMPARED"))
        # E4: what rally-level processing would have given this event (reported only)
        rl = E.span_path(ev[r["event_id"]]["span_id"])
        rows.append(dict(compare(c, rl, a, "E4"), status="COMPARED", gated=False))
    # E3: rally-start events - per-event vs rally-level
    for r in samp["rally_start"]:
        c = Q.candidate(ev[r["event_id"]])
        a = os.path.join(P.EQ_START, os.path.basename(P.cache_path(r["event_id"])))
        if not os.path.exists(a):
            rows.append({"event_id": r["event_id"], "kind": "E3", "status": "NOT_PERCEIVED"})
            continue
        rows.append(dict(compare(c, a, E.span_path(ev[r["event_id"]]["span_id"]), "E3"),
                         status="COMPARED"))
    gated = [r for r in rows if r["kind"] in ("E1", "E2", "E3")]
    by_kind = {}
    for k in ("E1", "E2", "E3", "E4"):
        d = [r for r in rows if r["kind"] == k]
        done = [r for r in d if r["status"] == "COMPARED"]
        by_kind[k] = {"events": len(d), "compared": len(done),
                      "equivalent": sum(1 for r in done if r["equivalent"]),
                      "qc_identical": sum(1 for r in done if r["qc_identical"]),
                      "with_both_tensors": sum(1 for r in done if r["tensors"] == "both"),
                      "tensor_identical": sum(1 for r in done if r["tensor_identical"]),
                      "max_abs_diff": max([r["max_abs_diff"] for r in done
                                           if r["max_abs_diff"] is not None] or [None],
                                          key=lambda v: -1 if v is None else v),
                      "mean_abs_diff_mean": (round(sum(r["mean_abs_diff"] for r in done
                                                       if r["mean_abs_diff"] is not None)
                                                   / max(1, sum(1 for r in done if
                                                                r["mean_abs_diff"] is not None)),
                                                   6)),
                      "feature_groups_differing": dict(collections.Counter(
                          g for r in done for g in r.get("feature_groups_differing", {})))}
    missing = [r for r in gated if r["status"] != "COMPARED"]
    verdict = ("INCOMPLETE" if missing else
               "PASS" if all(r["equivalent"] for r in gated) else "FAIL")
    doc = {"generated_at": P.now(), "rule": rule, "rule_sha256": D_sha(EQUIV_RULE),
           "verdict_on_samples": verdict, "by_kind": by_kind,
           "equivalent_events": sum(1 for r in gated if r.get("equivalent")),
           "non_equivalent_events": sum(1 for r in gated if r["status"] == "COMPARED"
                                        and not r["equivalent"]),
           "not_compared": len(missing), "rows": rows}
    S.dump(EQUIV, doc)
    print(verdict, {k: (v["compared"], v["equivalent"]) for k, v in by_kind.items()})
    return doc


def D_sha(path):
    import phase5d_readiness_audit as D
    return D.sha256_file(path)


# ==================================================================== QC
def qc_records(cands, path_fn, extra_fn, fp_sha):
    """Q.qc's per-event body, for any candidate list and cache location."""
    from src.stroke import feature_builder as FB
    nm = names()
    recs, tensors = [], {}
    try:
        S.perc_path = path_fn
        for i, c in enumerate(cands):
            if not os.path.exists(path_fn(c)):
                recs.append(dict(extra_fn(c), event_id=c["event_id"], stroke_class=None,
                                 qc_status="PENDING_PERCEPTION", rejection_reason=None,
                                 provenance=c["provenance"]))
                continue
            rec = S.qc_one(c, False, FB, nm)
            X = rec.pop("_X", None)
            quad = Q5C.contact_local_quad(c, rec) if rec["qc_status"] != "REJECTED" else None
            rec = Q5C.refine(rec, c, quad)
            rec["court_orientation_status"] = rec.get("court_orientation")
            rec["diagnostics"] = Q5C.diagnostics(c, rec)
            rec.update(extra_fn(c), pipeline_fingerprint_sha256=fp_sha,
                       perception_cache=S.rel(path_fn(c)))
            if rec["qc_status"] in ACCEPT and X is not None:
                tensors[c["event_id"]] = X
            recs.append(rec)
            if (i + 1) % 250 == 0:
                print("  qc %d/%d" % (i + 1, len(cands)), flush=True)
    finally:
        S.perc_path = Q.S_PERC_PATH
    return recs, tensors


def write_split(recs, tensors, qc_path, npz_path):
    import numpy as np
    with io.open(qc_path + ".part", "w", encoding="utf-8") as fh:
        for r in recs:
            fh.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
    keys = sorted(r["event_id"] for r in recs if r["qc_status"] in ACCEPT)
    np.savez_compressed(npz_path + ".part.npz", keys=np.array(keys),
                        X=np.stack([tensors[k] for k in keys]) if keys
                        else np.zeros((0, S.WINDOW, 104), np.float32))
    os.replace(qc_path + ".part", qc_path)
    os.replace(npz_path + ".part.npz", npz_path)


def prior_serves(canon):
    out = []
    for origin, r in Q.serve_records():
        vp = r["provenance"]["video_path"]
        out.append({"event_id": r["event_id"], "canonical_sha": canon.get(vp, r["video_sha256"]),
                    "side": r.get("side"), "contact_frame": r["contact_frame"],
                    "origin": origin})
    return out


def qc():
    """
    BFMD: rebuilt (per-event) events through qc_one; the 27 extra flick serves likewise;
    rally-start events keep their Phase 5E record (rally-level span opening at the per-event
    start - equivalence proven, E3 re-checks it). Dedup over all of it, against the serves.
    """
    P.guard_fingerprint()
    fp_sha = E.sha(P.FINGERPRINT)
    ident = S.load(Q.IDENTITY)
    canon = ident["canonical_sha"]
    ev = {e["event_id"]: e for e in Q.events()}
    man = {r["event_id"]: r for r in P.load_manifest()}

    def meta(kind):
        def f(c):
            e = ev.get(c["event_id"])
            return {"role": (e or {}).get("role", "production"),
                    "class_source": (e or {}).get("class", c.get("proposed_class")),
                    "match_id": c.get("match_id") or c["video_id"],
                    "source_event": e, "generation": kind,
                    "perception_span": SPAN_REBUILT}
        return f
    rebuilt = [Q.candidate(ev[i]) for i in man]
    r1, t1 = qc_records(rebuilt, lambda c: P.cache_path(c["event_id"]), meta("PER_EVENT"),
                        fp_sha)
    extra = Q.jsonl(SRC.BFMD_EXTRA)
    r2, t2 = qc_records(extra, SRC.bfmd_extra_cache, meta("PER_EVENT_OUTSIDE_5E"), fp_sha)
    for r in r2:
        r.update(role="production", class_source="flick_serve")
    # rally-start: the Phase 5E record and tensor, unchanged
    old = Q.load_npz(Q.REBUILD_NPZ)
    r3, t3 = [], {}
    for r in Q.jsonl(Q.REBUILD_QC):
        if r["event_id"] in man:
            continue
        assert r.get("rejection_reason") != "DUPLICATE_EVENT", r["event_id"]   # 5E removed 0
        r = dict(r, generation="RALLY_START_RALLY_LEVEL", perception_span=SPAN_RALLY_START)
        if r["qc_status"] in ACCEPT:
            t3[r["event_id"]] = old.get(r["event_id"])
        r3.append(r)
    recs = r1 + r2 + r3
    tensors = {**t1, **t2, **{k: v for k, v in t3.items() if v is not None}}
    for r in recs:
        r.pop("duplicate_of", None)
    Q.dedup(recs, canon, prior_serves(canon))
    tensors = {r["event_id"]: tensors[r["event_id"]] for r in recs
               if r["qc_status"] in ACCEPT and r["event_id"] in tensors}
    os.makedirs(P.OUT, exist_ok=True)
    write_split(recs, tensors, BFMD_QC, BFMD_NPZ)
    print(collections.Counter((r.get("generation"), r.get("role"), r["qc_status"],
                               r.get("rejection_reason")) for r in recs).most_common(14))


def qc_shuttleset():
    P.guard_fingerprint()
    fp_sha = E.sha(P.FINGERPRINT)
    ident = S.load(Q.IDENTITY)
    canon = ident["canonical_sha"]
    cands = Q.jsonl(SRC.SS_SAMPLE)

    def meta(c):
        return {"role": "production", "class_source": c["proposed_class"],
                "match_id": c["match_id"], "players_in_match": c.get("players_in_match"),
                "contact_annotation_semantics": c.get("contact_annotation_semantics"),
                "generation": "PER_EVENT", "perception_span": SPAN_REBUILT}
    recs, tensors = qc_records(cands, SRC.cache, meta, fp_sha)
    Q.dedup(recs, canon, prior_serves(canon))
    tensors = {r["event_id"]: tensors[r["event_id"]] for r in recs
               if r["qc_status"] in ACCEPT and r["event_id"] in tensors}
    write_split(recs, tensors, SS_QC, SS_NPZ)
    print(collections.Counter((r["class_source"], r["qc_status"], r.get("rejection_reason"))
                              for r in recs).most_common(20))


def inventory():
    import phase5f_audit as FA
    return FA.inventory()

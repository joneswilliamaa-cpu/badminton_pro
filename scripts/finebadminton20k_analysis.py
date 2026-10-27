"""
FineBadminton-20K audit - analysis stages (contact semantics, duplicates, pilot QC, source
leakage, reports). Called by scripts/finebadminton20k_audit.py. DATASET AUDIT ONLY.
"""
from __future__ import annotations

import collections
import csv
import io
import json
import math
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import phase5b_serve_seed as S                                          # noqa: E402
import phase5d_readiness_audit as D                                     # noqa: E402
import finebadminton20k_audit as FB                                     # noqa: E402

R = S.R
CONTACT = os.path.join(FB.OUT, "contact_semantics.json")
LEAK = os.path.join(FB.OUT, "source_leakage.json")
READY = R("reports", "FINEBADMINTON20K_READINESS.json")


def jl(path):
    return FB.S_jsonl(path)


# ==================================================================== other datasets
def other_matches():
    """{dataset: {match: {players, video_path, video_sha256}}} from the Phase 4 manifest + BFMD."""
    out = collections.defaultdict(dict)
    for line in io.open(S.MANIFEST, encoding="utf-8"):
        r = json.loads(line)
        ds, m = r["dataset"], r.get("match_id")
        if not m or m in out[ds]:
            continue
        v = (r.get("provenance") or {}).get("video") or {}
        out[ds][m] = {"players": sorted({D.norm_name(p) for p in (r.get("players_in_match") or [])
                                         if p}),
                      "video_path": v.get("path"), "video_sha256": r.get("video_sha256")}
    bfmd = S.load(R("outputs", "phase5d", "bfmd_windows.json"))["players_by_video"]
    ident = S.load(R("outputs", "phase5e", "video_identity.json"))["bfmd_videos"]
    for v, ps in bfmd.items():
        p = "dataset/BFMD_data/videos/%s.mp4" % v
        out["BFMD"][v] = {"players": sorted(D.norm_name(x) for x in ps), "video_path": p,
                          "video_sha256": (ident.get(p) or {}).get("sha256")}
    zen = S.load(os.path.join(R("reports", "phase5c"), "video_identity.json"))["videos"]
    for p, v in zen.items():
        if "fine_badminton_zenodo" in p:
            title = os.path.basename(p)[:-4]
            out["Fine-Badminton"][title] = {"players": [], "title": title, "video_path": p,
                                            "video_sha256": v.get("sha256")}
    return out


def fb_videos():
    ev = FB.load_events()
    out = {}
    for r in ev:
        v = out.setdefault(r["video"], {"players": set(), "fps": r["fps"], "resolution":
                                        r["resolution"], "max_frame": 0,
                                        "sha256": r["video_sha256_release"],
                                        "local": r["video_local"],
                                        "twin": r["broadcast_twin_of"]})
        v["players"].update(D.norm_name(p) for p in r["players_in_match"] if p)
        v["max_frame"] = max(v["max_frame"], r["end_frame"] or 0, r["rally_span"][1] or 0)
    return out


# ==================================================================== contact semantics
def contact_semantics():
    """
    Where does the contact sit inside a FineBadminton stroke span? Measured on the 9 broadcast
    twins (frame-identical to a ShuttleSet video, so frame indices are shared): each FB hit is
    paired with the nearest ShuttleSet annotated hit frame inside [start-30, end+30], and - the
    stronger reference - with ShuttleSet contacts the project already CORROBORATED (+-3 flight
    onset): the 5C Low Serves and the 5F ShuttleSet strokes that passed QC.
    """
    tw = FB.twins()
    yt = {}
    for fbv, ssv in tw.items():
        yt[ssv.split("/")[-2]] = fbv
    ss = collections.defaultdict(list)
    for line in io.open(S.MANIFEST, encoding="utf-8"):
        if '"ShuttleSet"' not in line:
            continue
        r = json.loads(line)
        if r["dataset"] == "ShuttleSet" and r.get("video_id") in yt and r.get("contact_frame"):
            ss[yt[r["video_id"]]].append((r["contact_frame"], r.get("stroke_class"),
                                          r["source_label"]))
    corr = collections.defaultdict(list)
    for path in (R("outputs", "phase5c", "low_serve", "accepted.jsonl"),
                 R("outputs", "phase5f", "shuttleset_qc.jsonl")):
        for r in jl(path):
            if r.get("qc_status") == "PASS" and r.get("video_id") in yt:
                corr[yt[r["video_id"]]].append(r["contact_frame"])
    rows = []
    for e in FB.load_events():
        if e["video"] not in tw or e["start_frame"] is None:
            continue
        s0, s1 = e["start_frame"], e["end_frame"]
        cands = [x for x in ss[e["video"]] if s0 - 30 <= x[0] <= s1 + 30]
        if not cands:
            continue
        f, cls, lab = min(cands, key=lambda x: abs(x[0] - (s0 + s1) / 2))
        cc = [c for c in corr[e["video"]] if s0 - 30 <= c <= s1 + 30]
        rows.append({"event_id": e["event_id"], "video": e["video"], "fb_label": e[
            "source_label_key"], "fb_class": e["production_class"], "span": [s0, s1],
                     "ss_frame": f, "ss_label": lab, "ss_class": cls,
                     "offset_from_start": f - s0, "offset_from_end": f - s1,
                     "relative_position": round((f - s0) / max(1, s1 - s0), 3),
                     "corroborated_contact": min(cc, key=lambda c: abs(c - f)) if cc else None})

    def dist(v):
        v = sorted(v)
        return {"n": len(v), "median": statistics.median(v) if v else None,
                "p10": v[len(v) // 10] if v else None, "p90": v[9 * len(v) // 10] if v else None,
                "min": v[0] if v else None, "max": v[-1] if v else None}
    cc = [r for r in rows if r["corroborated_contact"] is not None]
    agree = collections.Counter((r["fb_class"], r["ss_class"]) for r in rows)
    doc = {"generated_at": FB.now(), "twins": len(tw), "paired_hits": len(rows),
           "ss_annotated_frame_minus_fb_start": dist([r["offset_from_start"] for r in rows]),
           "ss_annotated_frame_minus_fb_end": dist([r["offset_from_end"] for r in rows]),
           "ss_frame_inside_fb_span": sum(1 for r in rows if 0 <= r["offset_from_start"]
                                          and r["offset_from_end"] <= 0),
           "relative_position_in_span": dist([r["relative_position"] for r in rows]),
           "corroborated_contacts_paired": len(cc),
           "corroborated_contact_minus_fb_start": dist(
               [r["corroborated_contact"] - r["span"][0] for r in cc]),
           "corroborated_contact_inside_fb_span": sum(
               1 for r in cc if r["span"][0] <= r["corroborated_contact"] <= r["span"][1]),
           "label_agreement_fb_vs_ss": {"%s|%s" % k: v for k, v in agree.most_common(40)},
           "interpretation": "FineBadminton gives a stroke SPAN (hit start -> follow-through "
                             "end). No field marks the contact. CONTACT_EXACT: none; on twins the "
                             "ShuttleSet hit frame makes a CONTACT_APPROXIMATE anchor that the "
                             "existing +-3 corroboration can validate; elsewhere STROKE_SPAN_ONLY.",
           "rows": rows}
    S.dump(CONTACT, doc)
    print({k: v for k, v in doc.items() if k not in ("rows", "label_agreement_fb_vs_ss")})
    return doc


# ==================================================================== duplicates
def video_meta(path):
    import cv2
    cap = cv2.VideoCapture(R(path))
    m = {"fps": round(cap.get(cv2.CAP_PROP_FPS), 3), "frames": int(cap.get(7)),
         "resolution": [int(cap.get(3)), int(cap.get(4))]}
    cap.release()
    return m


def duplicates():
    """
    Every FineBadminton video vs every other dataset: exact sha256 (release LFS oid vs local
    files), broadcast twins (identical geometry -> frame hashes, Phase 5A's rule), same match
    by players, else unrelated. Non-local FB videos can only be checked by sha and players.
    """
    import check_serve_source_leakage as LK
    fbv = fb_videos()
    oth = other_matches()
    by_sha = {}
    for ds, ms in oth.items():
        for m, v in ms.items():
            if v.get("video_sha256"):
                by_sha.setdefault(v["video_sha256"], []).append((ds, m, v["video_path"]))
    five_a_rows = S.load(R("reports", "serve_source_leakage.json"))["rows"]
    five_a = {}                     # per FB video: the SAME_BROADCAST row wins, else the last
    for r in five_a_rows:
        if r["finebadminton_video"] not in five_a or r.get("verdict") == "SAME_BROADCAST":
            five_a[r["finebadminton_video"]] = r
    meta_cache = {}
    rows = []
    for vid, v in sorted(fbv.items()):
        players = sorted(v["players"])
        hits = by_sha.get(v["sha256"], [])
        if hits:
            for ds, m, p in hits:
                rows.append(dict(fb_video=vid, verdict="EXACT_DUPLICATE", dataset=ds, match=m,
                                 other_video=p, evidence="identical sha256", fb_local=v["local"]))
            continue
        found = False
        if v["twin"]:
            rows.append(dict(fb_video=vid, verdict="BROADCAST_TWIN", dataset="ShuttleSet",
                             match=five_a[vid]["match"], other_video=v["twin"],
                             evidence="identical frame count + frame hashes (Phase 5A)",
                             fb_local=v["local"]))
            found = True
        for ds, ms in oth.items():
            for m, o in ms.items():
                same_pl = len(set(players) & set(o["players"])) >= 2
                if not same_pl or (v["twin"] and o.get("video_path") == v["twin"]):
                    continue
                verdict, ev = "SAME_MATCH_CANDIDATE_UNVERIFIED", "both players match"
                al = rally_alignment(rally_starts_fb(vid), rally_starts_other(ds, m))
                geom_done = False
                if v["local"] and o.get("video_path") and os.path.exists(R(o["video_path"])):
                    fp = FB.VID + "/%s.mp4" % vid
                    if fp not in meta_cache:
                        meta_cache[fp] = video_meta(S.rel(fp))
                    if o["video_path"] not in meta_cache:
                        meta_cache[o["video_path"]] = video_meta(o["video_path"])
                    a, b = meta_cache[fp], meta_cache[o["video_path"]]
                    if (a["frames"], a["fps"], a["resolution"]) == (b["frames"], b["fps"],
                                                                   b["resolution"]):
                        same, dists = LK.frames_agree(fp, R(o["video_path"]),
                                                      a["frames"] / max(a["fps"], 1))
                        if same:
                            verdict, ev = "BROADCAST_TWIN", "identical geometry; frame hashes " \
                                                            "%s" % dists
                            geom_done = True
                if not geom_done and v["twin"]:
                    verdict = "SAME_PLAYERS_DIFFERENT_MATCH"
                    ev = ("this FB video is frame-identical to %s (%s), so it cannot also be this "
                          "match" % (five_a[vid]["match"], v["twin"]))
                elif not geom_done and al["fraction"] is not None:
                    if al["fraction"] >= ALIGN_SAME and al["fb_rallies"] >= ALIGN_MIN:
                        verdict = "SAME_MATCH_DIFFERENT_SOURCE"
                    else:
                        verdict = "SAME_PLAYERS_DIFFERENT_MATCH"
                    ev = ("rally timing: %d of %d FB rallies align within %.0f s at offset %s s"
                          % (al["aligned"], al["fb_rallies"], ALIGN_TOL_S, al.get("offset_s")))
                rows.append(dict(fb_video=vid, verdict=verdict, dataset=ds, match=m,
                                 other_video=o.get("video_path"), evidence=ev,
                                 rally_alignment=al, fb_local=v["local"]))
                found = True
        if not found:
            rows.append(dict(fb_video=vid, verdict="UNRELATED", dataset=None, match=None,
                             other_video=None, evidence="no sha, frame or player-pair match",
                             fb_local=v["local"]))
    # controls for the rally-timing test: every twin against its own ShuttleSet copy (must
    # align) and against three ShuttleSet matches of OTHER players (must not)
    ss_matches = sorted(m for m, o in oth.get("ShuttleSet", {}).items())
    controls = {"positive": [], "negative": []}
    for vid, v in sorted(fbv.items()):
        if not v["twin"]:
            continue
        a = rally_starts_fb(vid)
        mm = five_a[vid]["match"]
        controls["positive"].append(dict(fb_video=vid, match=mm, **rally_alignment(
            a, rally_starts_other("ShuttleSet", mm))))
        others = [m for m in ss_matches if not (set(oth["ShuttleSet"][m]["players"])
                                                & set(v["players"]))][:3]
        for m in others:
            controls["negative"].append(dict(fb_video=vid, match=m, **rally_alignment(
                a, rally_starts_other("ShuttleSet", m))))
    pos = [c["fraction"] for c in controls["positive"] if c["fraction"] is not None]
    neg = [c["fraction"] for c in controls["negative"] if c["fraction"] is not None]
    controls["summary"] = {"positive_min_fraction": min(pos) if pos else None,
                           "negative_max_fraction": max(neg) if neg else None,
                           "threshold": ALIGN_SAME,
                           "separates": bool(pos and neg and min(pos) >= ALIGN_SAME
                                             and max(neg) < ALIGN_SAME)}
    doc = {"generated_at": FB.now(), "fb_videos": len(fbv), "rally_alignment_controls": controls,
           "verdicts": dict(collections.Counter(r["verdict"] for r in rows)),
           "fb_videos_by_worst_verdict": worst(rows),
           "datasets_compared": {ds: len(ms) for ds, ms in oth.items()}, "rows": rows,
           "phase5ef_corpus_videos": sorted({r["video_path"] for r in jl(R(
               "outputs", "phase5e", "unified_metadata.jsonl"))} | {r["video_path"] for r in jl(
               R("outputs", "phase5f", "unified_metadata.jsonl"))})}
    S.dump(FB.DUPES, doc)
    print(doc["verdicts"], doc["fb_videos_by_worst_verdict"])
    return doc


ORDER = ("EXACT_DUPLICATE", "BROADCAST_TWIN", "SAME_MATCH_DIFFERENT_SOURCE",
         "SAME_PLAYERS_DIFFERENT_VIDEO", "SAME_MATCH_CANDIDATE_UNVERIFIED",
         "SAME_PLAYERS_DIFFERENT_MATCH", "UNRELATED")
ALIGN_TOL_S = 1.0           # a rally start matches if within 1 s after the best constant shift
ALIGN_SAME = 0.8            # >= 80% of FB rallies aligned (and >= 10 rallies) = same match
ALIGN_MIN = 10


def rally_starts_fb(vid):
    """FineBadminton rally start times (s) - the source's own rally spans."""
    out = {}
    for e in FB.load_events():
        if e["video"] == vid and e["rally_span"][0] is not None:
            out[e["rally_index"]] = e["rally_span"][0] / e["fps"]
    return sorted(out.values())


def rally_starts_other(ds, match):
    """First annotated hit per rally (s): BFMD hit_inferred, ShuttleSet / BadmintonDB manifest."""
    if ds == "BFMD":
        hits = S.load(R("dataset", "BFMD_data", "annotations", "hit_inferred",
                        match + ".json"))["hits"]
        first = {}
        for h in hits:
            k = (h["game"], h["rally"])
            first[k] = min(first.get(k, 1 << 30), h["frame"])
        return sorted(f / 30.0 for f in first.values())
    first = {}
    fps = None
    for line in io.open(S.MANIFEST, encoding="utf-8"):
        if match not in line:
            continue
        r = json.loads(line)
        if r["dataset"] == ds and r.get("match_id") == match and r.get("contact_frame") is not None:
            k = r.get("rally_id")
            first[k] = min(first.get(k, 1 << 30), r["contact_frame"])
            ts = r.get("timestamp_seconds")
            if ts and r["contact_frame"]:
                fps = r["contact_frame"] / ts
    if not first or not fps:
        return []
    return sorted(f / fps for f in first.values())


def rally_alignment(a, b):
    """Best constant offset between two rally-start sequences; fraction of `a` aligned."""
    if not a or not b:
        return {"fb_rallies": len(a), "other_rallies": len(b), "aligned": 0, "fraction": None}
    best = (0, None)
    for x in a:
        for y in b:
            off = y - x
            n = sum(1 for t in a if any(abs(t + off - u) <= ALIGN_TOL_S for u in b))
            if n > best[0]:
                best = (n, off)
    return {"fb_rallies": len(a), "other_rallies": len(b), "aligned": best[0],
            "fraction": round(best[0] / len(a), 3), "offset_s": round(best[1], 2)
            if best[1] is not None else None}


def worst(rows):
    by = collections.defaultdict(list)
    for r in rows:
        by[r["fb_video"]].append(r["verdict"])
    out = {}
    for v, vs in by.items():
        out[v] = min(vs, key=lambda x: ORDER.index(x) if x in ORDER else len(ORDER))
    return dict(collections.Counter(out.values()))


FEAS_NPZ = os.path.join(FB.OUT, "feasibility_windows_NOT_FEATURE_READY.npz")
EST_METHOD = ("flight onset at the hitter inside the source stroke span "
              "(phase5b_serve_seed.flight_onset; FAILED its BFMD validation: coverage 0.43, "
              "agreement 0.69 - so it may only suggest)")


def pilot_qc():
    """
    Each pilot event twice:
      CONTRACT    - qc_one exactly as for every other window: the source gives a span, no
                    contact; the estimator is not validated => CONTACT_UNCERTAIN is the
                    expected, correct outcome. This is what counts.
      FEASIBILITY - the same QC with the estimator's frame used as an AUTOMATIC_SUGGESTION,
                    ONLY to measure whether the video can yield [31,104] at all. Never
                    feature-ready; tensors kept apart, named NOT_FEATURE_READY.
    """
    import numpy as np
    from src.stroke import feature_builder as FBld
    names = list(FBld.FEATURE_NAMES)
    rows, feas = [], {}
    saved = S.perc_path
    try:
        for r in FB.S_jsonl(FB.PILOT):
            c = FB.candidate(r)
            p = FB.cache(r)
            base = {"event_id": r["event_id"], "group": r["pilot_group"], "video": r["video"],
                    "source_label": r["source_label_key"], "mapping_status": r["mapping_status"],
                    "source_annotation_span": [r["start_frame"], r["end_frame"]],
                    "fps": r["fps"], "resolution": r["resolution"]}
            if not os.path.exists(p):
                rows.append(dict(base, perception="NOT_RUN"))
                continue
            with __import__("gzip").open(p, "rt", encoding="utf-8") as fh:
                meta = json.load(fh)
            S.perc_path = lambda _c, q=p: q
            a = S.qc_one(dict(c), False, FBld, names)
            a.pop("_X", None)
            b = S.qc_one(dict(c), True, FBld, names)
            xb = b.pop("_X", None)
            sug = b.get("contact_estimate")
            if xb is not None and b["qc_status"] not in ("REJECTED",):
                feas[r["event_id"]] = xb
            rows.append(dict(
                base, perception="OK", perception_seconds=meta.get("seconds"),
                frames=len(meta.get("records") or []),
                contract_status=a["qc_status"], contract_reason=a.get("rejection_reason"),
                contract_detail=(a.get("rejection_detail") or "")[:160],
                suggested_contact_frame=sug,
                frame_delta_from_span_start=(sug - r["start_frame"]) if sug is not None else None,
                contact_confidence="NONE (the estimator emits no confidence)",
                contact_method=EST_METHOD,
                feasibility_status="FEASIBILITY_ONLY_" + (b["qc_status"] if b["qc_status"]
                                                          != "REJECTED" else "REJECTED"),
                feasibility_reason=b.get("rejection_reason"),
                feasibility_detail=(b.get("rejection_detail") or "")[:160],
                feature_shape=b.get("feature_shape"), camera_cut=b.get("camera_cut"),
                court_orientation=b.get("court_orientation"),
                player_present=b.get("player_present"), shuttle_present=b.get("shuttle_present"),
                player_track_quality=b.get("player_track_quality"),
                side_used=b.get("side")))
    finally:
        S.perc_path = saved
    with io.open(FB.PILOT_QC, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
    keys = sorted(feas)
    np.savez_compressed(FEAS_NPZ, keys=np.array(keys), status=np.array(
        ["NOT_FEATURE_READY_AUTOMATIC_SUGGESTION"] * len(keys)),
        X=np.stack([feas[k] for k in keys]) if keys else np.zeros((0, 31, 104), np.float32))
    print(collections.Counter((r["group"], r.get("contract_status"), r.get("contract_reason"))
                              for r in rows).most_common(12))
    print(collections.Counter((r["group"], r.get("feasibility_status"),
                               r.get("feasibility_reason")) for r in rows).most_common(30))
    return rows


# ==================================================================== source leakage
def cramers_v(table):
    """table: {class: {domain: n}}"""
    classes = sorted(c for c in table if sum(table[c].values()))
    doms = sorted({d for c in classes for d, n in table[c].items() if n})
    n = sum(table[c].get(d, 0) for c in classes for d in doms)
    if len(classes) < 2 or len(doms) < 2 or not n:
        return None
    rt = {c: sum(table[c].get(d, 0) for d in doms) for c in classes}
    ct = {d: sum(table[c].get(d, 0) for c in classes) for d in doms}
    chi2 = sum((table[c].get(d, 0) - rt[c] * ct[d] / n) ** 2 / (rt[c] * ct[d] / n)
               for c in classes for d in doms)
    return round(math.sqrt(chi2 / (n * (min(len(classes), len(doms)) - 1))), 4)


def current_table():
    """The Phase 5E final corpus (counts per class x source domain), read-only."""
    t = collections.defaultdict(collections.Counter)
    for r in jl(R("outputs", "phase5e", "unified_metadata.jsonl")):
        dom = "BFMD" if r["dataset"] == "BFMD" else "ShuttleSet"
        t[r["class"]][dom] += 1
    return t


def source_leakage(pilot_rows):
    import numpy as np
    import phase5e_audit as A
    from src.stroke import feature_builder as FBld
    names = list(FBld.FEATURE_NAMES)
    ev = FB.load_events()
    cur = current_table()
    nontwin = [e for e in ev if not e["broadcast_twin_of"]]
    explicit = collections.Counter(e["production_class"] for e in nontwin
                                   if e["mapping_status"] in ("EXPLICIT_NAME",
                                                              "EXPLICIT_NAME_PROPOSED"))
    mapped = collections.Counter(e["production_class"] for e in nontwin if e["production_class"])
    feas_pass = collections.Counter(r["group"] for r in pilot_rows
                                    if str(r.get("feasibility_status", "")).startswith(
                                        "FEASIBILITY_ONLY_PASS"))
    feas_n = collections.Counter(r["group"] for r in pilot_rows if r.get("perception") == "OK")
    rate = {g: feas_pass[g] / feas_n[g] for g in feas_n if feas_n[g]}

    def with_fb(extra):
        t = collections.defaultdict(collections.Counter)
        for c, v in cur.items():
            t[c].update(v)
        for c, n in extra.items():
            if c and n:
                t[c]["FineBadminton-20K"] += int(n)
        return t
    scen = {
        "S0_current_phase5e_corpus": cur,
        "S1_plus_fb_feature_ready_under_existing_contract": with_fb({}),
        "S2_plus_fb_explicit_x_pilot_feasibility_rate (HYPOTHETICAL: needs validated contact "
        "and verified mapping)": with_fb({c: n * rate.get(c, 0) for c, n in explicit.items()}),
        "S3_plus_every_mapped_fb_candidate (UPPER BOUND, raw)": with_fb(mapped)}
    out = {"scenarios": {k: {"cramers_v": cramers_v(v), "table": {c: dict(d) for c, d in
                                                                    sorted(v.items())}}
                         for k, v in scen.items()},
           "pilot_feasibility_rate": {g: round(x, 3) for g, x in rate.items()},
           "gate_reference": "Phase 5F pre-registered gate G2: Cramer's V < 0.5; G1: every class "
                             ">= 2 domains with >= 30 windows from >= 3 matches"}
    # grouped domain diagnostics on the FEASIBILITY windows (diagnostic only)
    z = np.load(FEAS_NPZ)
    fx = {str(k): z["X"][i] for i, k in enumerate(z["keys"])}
    pr = {r["event_id"]: r for r in pilot_rows}
    fb_rows = [{"X": x, "canonical_video": "fb20k_" + pr[k]["video"], "match": pr[k]["video"],
                "class": pr[k]["group"]} for k, x in fx.items()]
    u = jl(R("outputs", "phase5e", "unified_metadata.jsonl"))
    uz = np.load(R("outputs", "phase5e", "unified_features.npz"))
    ux = uz["X"]
    corpus = [{"X": ux[i], "canonical_video": r["canonical_video"], "match": r["match_id"],
               "class": r["class"], "domain": "BFMD" if r["dataset"] == "BFMD" else "ShuttleSet"}
              for i, r in enumerate(u)]
    diags = {}
    for cls in ("smash", "drop", "clear", "drive", "lift", "net_shot"):
        diags["FB_%s_vs_BFMD_%s" % (cls, cls)] = A.diagnostic(
            [r for r in fb_rows if r["class"] == cls],
            [r for r in corpus if r["class"] == cls and r["domain"] == "BFMD"], names,
            "FB20K", "BFMD")
    diags["FB_short_serve_vs_ShuttleSet_low_serve"] = A.diagnostic(
        [r for r in fb_rows if r["class"] == "short_serve"],
        [r for r in corpus if r["class"] == "low_serve"], names, "FB20K_SHORT", "SS_LOW")
    diags["FB_high_serve_vs_ShuttleSet_low_serve (different classes; scale only)"] = \
        A.diagnostic([r for r in fb_rows if r["class"] == "high_serve"],
                     [r for r in corpus if r["class"] == "low_serve"], names, "FB20K_HIGH",
                     "SS_LOW")
    out["domain_diagnostics_on_feasibility_windows"] = {
        k: {kk: v.get(kk) for kk in ("status", "n", "groups", "auc", "balanced_accuracy",
                                     "confusion_matrix", "group_auc")} for k, v in diags.items()}
    out["note"] = ("Diagnostics use FEASIBILITY windows (contact = AUTOMATIC_SUGGESTION, not "
                   "validated) - they describe whether FineBadminton footage is a distinct "
                   "DOMAIN, never readiness. Grouped by video; target = source, never stroke.")
    S.dump(LEAK, out)
    return out


def release_record():
    import hashlib
    rel = FB.REL
    info = S.load(os.path.join(rel, "hf_dataset_info.json"))
    tree = [x for x in S.load(os.path.join(rel, "hf_tree_main.json")) if x["type"] == "file"]
    cur = {x["path"]: x for x in tree}

    def blob(p):
        b = open(p, "rb").read()
        return hashlib.sha1(b"blob %d\x00" % len(b) + b).hexdigest()
    ann_ok = sum(1 for f in os.listdir(FB.ANN)
                 if blob(os.path.join(FB.ANN, f)) == cur.get("finebadminton-20K/" + f, {}).get("oid"))
    old = {x["path"]: x for x in S.load(os.path.join(FB.FB_DIR, "hf_video_tree.json"))}
    vid_ok = sum(1 for p, x in old.items() if cur.get(p, {}).get("lfs", {}).get("oid")
                 == x.get("lfs", {}).get("oid"))
    gh = S.load(os.path.join(rel, "gh_repo.json"))
    return {"hf_repo": FB.HF_REPO, "hf_commit": info.get("sha"),
            "hf_last_modified": info.get("lastModified"), "hf_created": info.get("createdAt"),
            "hf_card_license": (info.get("cardData") or {}).get("license"),
            "hf_card_annotations_creators": (info.get("cardData") or {}).get(
                "annotations_creators"),
            "hf_files": len(tree), "hf_bytes": sum(x.get("size", 0) for x in tree),
            "hf_videos": sum(1 for x in tree if x["path"].endswith(".mp4")),
            "hf_annotation_files": sum(1 for x in tree if x["path"].endswith(".json")),
            "hf_has_license_file": any(os.path.basename(x["path"]).upper().startswith(
                ("LICENSE", "NOTICE")) for x in tree),
            "gh_repo": FB.GH_REPO, "gh_commit": FB.GH_SHA, "gh_license": (gh.get("license") or
                                                                         {}).get("spdx_id"),
            "gh_pushed_at": gh.get("pushed_at"),
            "local_annotations_identical_to_release": ann_ok,
            "local_videos": len([f for f in os.listdir(FB.VID) if f.endswith(".mp4")]),
            "earlier_download_tree_videos_identical_lfs_sha256": vid_ok,
            "earlier_download_source": "huggingface.co/datasets/Moujuruo/Finebadminton-20K "
                                       "(no longer resolves; same LFS objects)",
            "audited_at": FB.now()}


def vocabulary(ev):
    by = collections.defaultdict(list)
    for e in ev:
        by[e["source_label_key"]].append(e)
    rows = []
    for k, es in sorted(by.items(), key=lambda kv: -len(kv[1])):
        e0 = es[0]
        rows.append({"source_label": k, "hit_type": e0["source_label"]["hit type"],
                     "subtype": "+".join(e0["source_label"]["subtype"]),
                     "count": len(es), "unique_videos": len({e["video"] for e in es}),
                     "unique_rallies": len({(e["video"], e["rally_index"]) for e in es}),
                     "unique_players": len({e["player"] for e in es if e["player"]}),
                     "production_class": e0["production_class"] or "",
                     "mapping_status": e0["mapping_status"], "mapping_rule": e0["mapping_rule"],
                     "mapping_reason": e0["mapping_evidence"],
                     "confidence": e0["mapping_confidence"],
                     "requires_manual_review": e0["requires_manual_review"],
                     "temporal_annotation_type": ",".join(sorted({e["temporal_annotation_type"]
                                                                  for e in es})),
                     "exact_frame_available": False,
                     "on_broadcast_twin_videos": sum(1 for e in es if e["broadcast_twin_of"])})
    return rows


def write_csv(path, rows, cols):
    with io.open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for r in rows:
            w.writerow([r.get(c, "") for c in cols])


def status_ladder(counts, pilot, dup, leak):
    """The section-19 criteria, evaluated per class; the dataset status is the highest stage
    reached by at least one class under CUMULATIVE criteria."""
    crit = {
        "1_provenance_documented": True,
        "2_license_provenance_reviewed": True,
        "4_continuous_videos": True,
        "5_temporal_context": True,
        "6_contact_strategy_validated": False,
        "8_existing_qc_passes": any(r.get("contract_status") in ("PASS", "CONTROL_PASS")
                                    for r in pilot),
        "9_duplicate_audit_completed": bool(dup),
        "10_11_video_match_leakage_controlled": True,
        "12_source_confounding_analysed": bool(leak),
    }
    per_class = {}
    for c in FB.NINE:
        label_ok = counts[c]["explicit"] > 0
        proc = any(r["group"] == c and str(r.get("feasibility_status", "")).startswith(
            "FEASIBILITY_ONLY_PASS") for r in pilot)
        stage = "NOT_USABLE" if not counts[c]["mapped"] else "AUDIT_ONLY"
        if label_ok:
            stage = "LABEL_READY"
            if proc:
                stage = "VIDEO_PROCESSABLE"
        per_class[c] = stage
    order = ["NOT_USABLE", "AUDIT_ONLY", "LABEL_READY", "VIDEO_PROCESSABLE", "FEATURE_READY",
             "PRODUCTION_CANDIDATE"]
    overall = max(per_class.values(), key=order.index)
    return crit, per_class, overall


def report():
    ev = FB.load_events()
    pilot = FB.S_jsonl(FB.PILOT_QC)
    dup = S.load(FB.DUPES)
    cs = S.load(CONTACT)
    leak = source_leakage(pilot)
    rel = release_record()
    vocab = vocabulary(ev)
    tw = {e["video"] for e in ev if e["broadcast_twin_of"]}
    counts = {}
    for c in FB.NINE:
        es = [e for e in ev if e["production_class"] == c]
        counts[c] = {"mapped": len(es),
                     "explicit": sum(1 for e in es if e["mapping_status"] == "EXPLICIT_NAME"),
                     "explicit_proposed": sum(1 for e in es if e["mapping_status"]
                                              == "EXPLICIT_NAME_PROPOSED"),
                     "pending": sum(1 for e in es if e["mapping_status"]
                                    == "SOURCE_DEFINED_MAPPING_PENDING"),
                     "on_twin_videos": sum(1 for e in es if e["video"] in tw),
                     "independent_videos": len({e["video"] for e in es if e["video"] not in tw}),
                     "local_nontwin": sum(1 for e in es if e["video_local"]
                                          and e["video"] not in tw)}
    other = collections.Counter(e["mapping_status"] for e in ev if not e["production_class"])
    short = sum(1 for e in ev if e["mapping_rule"] == "SHORT_SERVE_DEFINITION_UNVERIFIED")
    crit, per_class, overall = status_ladder(counts, pilot, dup, leak)
    fp = S.load(R("outputs", "phase5f", "pipeline_fingerprint.json"), {}) or {}
    pg = collections.defaultdict(collections.Counter)
    for r in pilot:
        pg[r["group"]]["n"] += 1
        pg[r["group"]]["perceived"] += r.get("perception") == "OK"
        pg[r["group"]]["contract_pass"] += r.get("contract_status") in ("PASS", "CONTROL_PASS")
        pg[r["group"]]["suggestion_found"] += r.get("suggested_contact_frame") is not None
        pg[r["group"]]["feasibility_pass"] += str(r.get("feasibility_status", "")).startswith(
            "FEASIBILITY_ONLY_PASS")
        pg[r["group"]]["shape_31x104"] += r.get("feature_shape") == [31, 104]
        if r.get("feasibility_reason"):
            pg[r["group"]]["rej:" + r["feasibility_reason"]] += 1
    secs = [r["perception_seconds"] for r in pilot if r.get("perception_seconds")]
    cur = {c: leak["scenarios"]["S0_current_phase5e_corpus"]["table"].get(c, {}) for c in FB.NINE}
    balance = {c: {"current_count": sum(cur[c].values()), "fb_raw_mapped": counts[c]["mapped"],
                   "fb_feature_ready": 0,
                   "combined_potential": sum(cur[c].values()) + counts[c]["mapped"],
                   "relative_gain_raw": (round(counts[c]["mapped"] / sum(cur[c].values()), 2)
                                         if sum(cur[c].values()) else None)}
               for c in FB.NINE}
    doc = {"generated_at": FB.now(), "training_performed": False, "splits_written": False,
           "phase5e_5f_corpus_modified": False, "release": rel,
           "totals": {"annotations": len(ev), "rallies": len({(e["video"], e["rally_index"])
                                                               for e in ev}),
                      "videos": len({e["video"] for e in ev}),
                      "players": len({D.norm_name(e["player"]) for e in ev
                                      if e["player"]})},
           "class_counts": counts, "non_class": dict(other), "short_serve_pending": short,
           "flick_serve_explicit": counts["flick_serve"]["explicit"],
           "contact_semantics": {k: v for k, v in cs.items() if k != "rows"},
           "duplicates": {k: v for k, v in dup.items() if k not in ("rows",)},
           "pilot": {g: dict(v) for g, v in pg.items()},
           "pilot_seconds_median": statistics.median(secs) if secs else None,
           "pilot_gpu_seconds_total": round(sum(secs), 1),
           "leakage": leak, "class_balance": balance, "criteria": crit,
           "per_class_status": per_class, "final_status": overall,
           "pipeline_fingerprint": {k: fp.get(k) for k in ("git_head", "python", "torch",
                                                           "pose_model", "files_sha256",
                                                           "resolved_thresholds")},
           "rights": "LICENSE_BLOCKED for production: the Apache-2.0 grant comes from the "
                     "dataset authors; the videos are BWF broadcasts whose rights they do not "
                     "own, and the release states no video-rights grant"}
    import finebadminton20k_report as FR
    FR.write_all(doc, vocab, pilot, dup, ev)
    print(FR.summary(doc))
    return doc

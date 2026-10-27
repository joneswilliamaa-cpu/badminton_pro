"""
PHASE 5F - Blocker 2: cross-source class coverage.

    .venv313/Scripts/python.exe scripts/phase5f_sources.py select-shuttleset
    .venv313/Scripts/python.exe scripts/phase5f_sources.py perceive-shuttleset   # GPU, resumable
    .venv313/Scripts/python.exe scripts/phase5f_sources.py qc-shuttleset
    .venv313/Scripts/python.exe scripts/phase5f_sources.py inventory

ShuttleSet non-serve strokes are labelled by an APPROVED mapping already in
config/stroke_attribute_schema.json (CLASSIFIED: smash, lift, clear, drive, drop, net shot
families). Nothing here invents a label: generic events stay generic, block/push/kill stay out,
long serve stays REVIEW_REQUIRED. Every sampled event goes through the SAME per-event
perception (phase5f_per_event.run_event) and the SAME qc_one contract as every other window -
including the +-3 frame contact corroboration the Low Serves passed.

The sample was fixed by the repository owner's budget (~350 per class) and drawn with a fixed
seed, stratified by match, BEFORE any of it was perceived.
"""
from __future__ import annotations

import argparse
import collections
import io
import json
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import phase5b_serve_seed as S                                          # noqa: E402
import phase5e_qc as Q                                                  # noqa: E402
import phase5f_per_event as P                                           # noqa: E402

R = S.R
SS_SAMPLE = os.path.join(P.OUT, "shuttleset_sample.jsonl")
SS_SAMPLE_DOC = os.path.join(P.OUT, "shuttleset_sample_summary.json")
SS_CACHE = os.path.join(P.OUT, "shuttleset_per_event")
SS_QC = os.path.join(P.OUT, "shuttleset_qc.jsonl")
SS_NPZ = os.path.join(P.OUT, "shuttleset_features.npz")
NON_SERVE = ("smash", "drop", "clear", "drive", "lift", "net_shot")
PER_CLASS = 350                       # the owner's budget (Phase 5F GPU question)
SEED = 20261001                       # fixed before the draw


def schema():
    return S.load(R("config", "stroke_attribute_schema.json"))["label_normalisation"]


def shuttleset_candidate(r, aligned):
    """One ShuttleSet manifest record of a CLASSIFIED non-serve label -> a qc_one candidate."""
    m = schema()["ShuttleSet"][r["source_label"]]
    assert m["status"] == "CLASSIFIED" and m["stroke"] == r["stroke_class"], r["event_id"]
    pos = ((r.get("attributes") or {}).get("player_position") or {}).get("value")
    video = (r.get("provenance") or {}).get("video") or {}
    return {
        "event_id": r["event_id"], "dataset": "ShuttleSet", "target": "shuttleset_stroke",
        "video_id": r["video_id"], "video_path": video.get("path"),
        "source_label": r["source_label"], "proposed_class": r["stroke_class"],
        "label_basis": "CLASSIFIED: ShuttleSet '%s' (%s) -> %s, config/stroke_attribute_schema."
                       "json (%s)" % (r["source_label"], m.get("en"), m["stroke"], m.get("why")),
        "side": None, "side_source": "ShuttleSet player_location %s through the contact-local "
                                     "court" % (pos,),
        "player_location": pos, "contact_annotation": r["contact_frame"], "interval": None,
        "search": [r["contact_frame"] - S.ANNOT_SEARCH, r["contact_frame"] + S.ANNOT_SEARCH],
        "source_player": r.get("player_id"), "fps_annotation": aligned["measured_fps"],
        "match_id": r.get("match_id"), "players_in_match": r.get("players_in_match"),
        "contact_annotation_semantics": (
            "ShuttleSet frame_num is the annotated HIT frame. It is NOT taken as the contact "
            "instant: it must be corroborated by the measured shuttle departure within +-3 "
            "frames (the Phase 5B contract the Low Serves passed), else CONTACT_UNCERTAIN."),
        "provenance": {"source_file": r["provenance"]["sources"][0]["source_file"],
                       "source_row": r["provenance"]["sources"][0]["source_row"],
                       "video_url": video.get("source_url"),
                       "alignment": video.get("alignment"),
                       "rights_status": (r.get("rights_reference") or {}).get("rights_status"),
                       "label_origin": "ShuttleSet human annotation, CLASSIFIED mapping",
                       "phase4_manifest": S.rel(S.MANIFEST)}}


def pool():
    """Every eligible ShuttleSet non-serve event: CLASSIFIED, VALID window, local video,
    FRAME_ALIGNMENT_PASS match, contact frame present."""
    al = S.load(S.ALIGN, {})
    ok = {v["match_id"]: v for v in al.get("videos", []) if v["verdict"] == "FRAME_ALIGNMENT_PASS"}
    out = collections.defaultdict(list)
    for line in io.open(S.MANIFEST, encoding="utf-8"):
        if '"ShuttleSet"' not in line:
            continue
        r = json.loads(line)
        if r["dataset"] != "ShuttleSet" or r.get("stroke_class") not in NON_SERVE:
            continue
        if r.get("classification_status") != "CLASSIFIED" or r.get("window_status") != "VALID":
            continue
        if r["match_id"] not in ok or r.get("contact_frame") is None or not r.get("video_sha256"):
            continue
        if not os.path.exists(R((r["provenance"].get("video") or {}).get("path") or "")):
            continue
        out[r["stroke_class"]].append((r, ok[r["match_id"]]))
    return out, ok


def select_shuttleset():
    """Stratified by match: round-robin over matches, seeded order inside each match."""
    if os.path.exists(SS_SAMPLE):
        raise SystemExit("the ShuttleSet sample is frozen (%s); never re-drawn" % SS_SAMPLE)
    pl, ok = pool()
    rng = random.Random(SEED)
    chosen = []
    for cls in NON_SERVE:
        by_match = collections.defaultdict(list)
        for r, a in sorted(pl[cls], key=lambda t: (t[0]["match_id"], t[0]["contact_frame"])):
            by_match[r["match_id"]].append((r, a))
        for m in by_match.values():
            rng.shuffle(m)
        picked = []
        while len(picked) < PER_CLASS and any(by_match.values()):
            for m in sorted(by_match):
                if by_match[m] and len(picked) < PER_CLASS:
                    picked.append(by_match[m].pop())
        chosen += [shuttleset_candidate(r, a) for r, a in picked]
    # perception order: interleave classes so a partial run is stratified by class
    by_cls = collections.defaultdict(list)
    for c in chosen:
        by_cls[c["proposed_class"]].append(c)
    order = []
    while any(by_cls.values()):
        for cls in NON_SERVE:
            if by_cls[cls]:
                order.append(by_cls[cls].pop(0))
    os.makedirs(P.OUT, exist_ok=True)
    with io.open(SS_SAMPLE, "w", encoding="utf-8") as fh:
        for i, c in enumerate(order):
            fh.write(json.dumps(dict(c, order=i), ensure_ascii=False) + "\n")
    doc = {"generated_at": P.now(), "per_class_budget": PER_CLASS, "seed": SEED,
           "aligned_matches": len(ok),
           "pool": {c: len(pl[c]) for c in NON_SERVE},
           "sampled": dict(collections.Counter(c["proposed_class"] for c in order)),
           "matches_sampled": {cls: len({c["match_id"] for c in order
                                         if c["proposed_class"] == cls}) for cls in NON_SERVE},
           "frames": len(order) * (2 * (S.ANNOT_SEARCH + S.SPAN_MARGIN) + 1),
           "rule": "per class: matches sorted, each match's events in a seeded random order, "
                   "round-robin one event per match until %d; fixed before perception" % PER_CLASS}
    S.dump(SS_SAMPLE_DOC, doc)
    print(doc)
    return doc


BFMD_EXTRA = os.path.join(P.OUT, "bfmd_extra_flick.jsonl")
BFMD_EXTRA_CACHE = os.path.join(P.OUT, "bfmd_extra_per_event")
HIT_INFERRED = R("dataset", "BFMD_data", "annotations", "hit_inferred")


def select_bfmd_flick():
    """
    Targeted acquisition for the scarcest class: BFMD's explicitly annotated flick serves that
    were never among the 10,167 cached windows (the old builder needed BFMD's own pose files;
    the perception pipeline does not). Same label (EXPLICIT flick_serve), same per-event
    perception, same QC as every other window. Side and player from hit_inferred.
    """
    import hashlib
    if os.path.exists(BFMD_EXTRA):
        raise SystemExit("the BFMD extra-flick list is frozen (%s)" % BFMD_EXTRA)
    have = {(e["source_video_id"], e["original_contact_frame"]) for e in Q.events()}
    hits = {}
    out = []
    for line in io.open(S.MANIFEST, encoding="utf-8"):
        if '"BFMD"' not in line or "flick_serve" not in line:
            continue
        r = json.loads(line)
        if r["dataset"] != "BFMD" or r.get("stroke_class") != "flick_serve":
            continue
        if (r["video_id"], r["contact_frame"]) in have:
            continue
        v = r["video_id"]
        if v not in hits:
            hits[v] = {h["frame"]: h for h in S.load(os.path.join(HIT_INFERRED, v + ".json"))["hits"]}
        h = hits[v][r["contact_frame"]]
        assert h["shot_type"] == "flick_serve", (v, r["contact_frame"])
        eid = "bfmd_%s_%d" % (hashlib.sha1(v.encode()).hexdigest()[:10], r["contact_frame"])
        c = S.bfmd_candidate(eid, v, r["contact_frame"], h["side"], "flick_serve",
                             {"result": "flick_serve",
                              "basis": "EXPLICIT_NAME (BFMD 'flick_serve', CLASSIFIED in "
                                       "config/stroke_attribute_schema.json)"},
                             "bfmd_rebuild", h["player"])
        c["match_id"] = v
        c["provenance"].update(phase4_event_id=r["event_id"], rally_id="g%d_r%d" % (
            h["game"], h["rally"]), acquisition="PHASE_5F_OUTSIDE_PHASE_5E_UNIVERSE",
            why="never one of the 10,167 cached windows; perceived per event in Phase 5F")
        out.append(c)
    out.sort(key=lambda c: (c["video_id"], c["contact_annotation"]))
    os.makedirs(P.OUT, exist_ok=True)
    with io.open(BFMD_EXTRA, "w", encoding="utf-8") as fh:
        for c in out:
            fh.write(json.dumps(c, ensure_ascii=False) + "\n")
    print("BFMD extra flick serves:", len(out), "videos:", len({c["video_id"] for c in out}))
    return out


def bfmd_extra_cache(c):
    return os.path.join(BFMD_EXTRA_CACHE, os.path.basename(Q.S_PERC_PATH(c)))


def perceive_bfmd_extra():
    P.guard_fingerprint()
    todo = [c for c in Q.jsonl(BFMD_EXTRA) if not os.path.exists(bfmd_extra_cache(c))]
    print("BFMD extra per-event perception: %d to run" % len(todo), flush=True)
    if not todo:
        return
    pipe = P._pipeline()
    for i, c in enumerate(todo):
        lo, hi = S.span_of(c)
        n, secs = P.run_event(pipe, c["event_id"], c["video_path"], lo, hi, bfmd_extra_cache(c))
        print("  [%d/%d] %s %d frames %.0fs" % (i + 1, len(todo), c["event_id"], n, secs),
              flush=True)


def cache(c):
    return os.path.join(SS_CACHE, os.path.basename(Q.S_PERC_PATH(c)))


def perceive_shuttleset(limit=None):
    P.guard_fingerprint()
    todo = [c for c in Q.jsonl(SS_SAMPLE) if not os.path.exists(cache(c))]
    if limit:
        todo = todo[:limit]
    print("ShuttleSet per-event perception: %d to run" % len(todo), flush=True)
    if not todo:
        return
    pipe = P._pipeline()
    for i, c in enumerate(todo):
        lo, hi = S.span_of(c)
        n, secs = P.run_event(pipe, c["event_id"], c["video_path"], lo, hi, cache(c))
        print("  [%d/%d] %-30s %-8s %4d frames %4.0fs" % (i + 1, len(todo), c["event_id"],
                                                         c["proposed_class"], n, secs),
              flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["select-shuttleset", "perceive-shuttleset",
                                      "select-bfmd-flick", "perceive-bfmd-extra",
                                      "qc-shuttleset", "inventory"])
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()
    if a.stage == "select-shuttleset":
        select_shuttleset()
    elif a.stage == "perceive-shuttleset":
        perceive_shuttleset(a.limit)
    elif a.stage == "select-bfmd-flick":
        select_bfmd_flick()
    elif a.stage == "perceive-bfmd-extra":
        perceive_bfmd_extra()
    else:
        import phase5f_qc as F
        {"qc-shuttleset": F.qc_shuttleset, "inventory": F.inventory}[a.stage]()


if __name__ == "__main__":
    main()

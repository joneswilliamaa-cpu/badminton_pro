"""
FineBadminton-20K dataset audit (Phase 5F/5G) - DATASET AUDIT ONLY.

    .venv313/Scripts/python.exe scripts/finebadminton20k_audit.py events
    .venv313/Scripts/python.exe scripts/finebadminton20k_audit.py pilot-select
    .venv313/Scripts/python.exe scripts/finebadminton20k_audit.py pilot-perceive   # GPU
    .venv313/Scripts/python.exe scripts/finebadminton20k_audit.py pilot-qc
    .venv313/Scripts/python.exe scripts/finebadminton20k_audit.py duplicates
    .venv313/Scripts/python.exe scripts/finebadminton20k_audit.py report

Release audited: huggingface.co/datasets/iLearn-Lab/Finebadminton-20K @ 72cae601 (local copy
verified byte-identical: 70/70 annotation blobs, 70/70 video LFS sha256) and
github.com/iLearn-Lab/MM25-FineBadminton @ d3fd88b6.

NO MODEL IS TRAINED, NO SPLIT IS WRITTEN, THE PHASE 5E/5F CORPUS IS NOT TOUCHED. No label is
remapped into the project contract: every mapping here is a PROPOSAL recorded with its rule,
evidence, confidence and whether a person must verify it. No contact frame is fabricated: the
source gives a stroke SPAN; an automatic contact is only ever an AUTOMATIC_SUGGESTION.
"""
from __future__ import annotations

import argparse
import collections
import csv
import datetime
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

R = S.R
FB_DIR = R("badminton_dataset", "raw", "finebadminton")
ANN = os.path.join(FB_DIR, "annotations")
VID = os.path.join(FB_DIR, "videos")
OUT = R("outputs", "phase5f", "finebadminton20k")
REL = os.path.join(OUT, "release")
EVENTS = os.path.join(OUT, "events.jsonl")
PILOT = os.path.join(OUT, "pilot_sample.jsonl")
PILOT_CACHE = os.path.join(OUT, "pilot_perception")
PILOT_QC = os.path.join(OUT, "pilot_qc.jsonl")
DUPES = os.path.join(OUT, "duplicates.json")
HF_REPO = "iLearn-Lab/Finebadminton-20K"
HF_SHA = "72cae601e08c83ee8ec7e19f8fd7850e9158af7d"
GH_REPO = "iLearn-Lab/MM25-FineBadminton"
GH_SHA = "d3fd88b61ebadd8773774b4fa95ab27da4811cc1"
NINE = ["smash", "drop", "clear", "drive", "lift", "net_shot", "high_serve", "flick_serve",
        "low_serve"]
SEED = 20261002
PILOT_PER_CLASS = 20
SMASH_SUBTYPES = {"jump smash", "full smash", "common smash", "slice smash"}


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


# ==================================================================== mapping (proposals)
def propose(hit_type, subtypes):
    """
    One FineBadminton (hit type, subtype list) -> a mapping PROPOSAL. Nothing here enters the
    project contract (config/stroke_attribute_schema.json has no FineBadminton table); the
    serve rows follow the findings already recorded in config/serve_source_registry.json.
    Returns (production_class | None, status, rule, evidence, confidence, manual_review).
    """
    ht = (hit_type or "").strip()
    sub = [s for s in subtypes if s]
    junk = [s for s in sub if not s.isascii()]
    sub = [s for s in sub if s.isascii()]
    if junk:
        return (None, "UNMAPPED", "NON_VOCABULARY_SUBTYPE",
                "subtype tokens outside the published vocabulary: %s" % junk, "n/a", True)
    if ht == "":
        return None, "UNMAPPED", "EMPTY_HIT_TYPE", "hit type is empty", "n/a", True
    if ht == "serve":
        s = set(sub)
        if s == {"high serve"}:
            return ("high_serve", "EXPLICIT_NAME", "subtype 'high serve' alone",
                    "subtype names the production class; registry finding EXPLICIT_NAME "
                    "(config/serve_source_registry.json)", "high", False)
        if s == {"flick serve"}:
            return ("flick_serve", "EXPLICIT_NAME", "subtype 'flick serve' alone",
                    "subtype names the production class", "high", False)
        if s == {"high serve", "flick serve"}:
            return (None, "AMBIGUOUS_MAPPING", "TWO_SERVE_SUBTYPES_ON_ONE_HIT",
                    "one hit carries both 'high serve' and 'flick serve' - contradictory",
                    "n/a", True)
        if s == {"short serve"}:
            return (None, "SOURCE_DEFINED_MAPPING_PENDING", "SHORT_SERVE_DEFINITION_UNVERIFIED",
                    "FineBadminton publishes no definition of 'short serve'; on the 9 broadcast "
                    "twins its short/long split agrees with ShuttleSet 178/178 (Phase 5A), but "
                    "ShuttleSet's short serve is Low Serve only under the landing-height "
                    "evidence rule, which FineBadminton cannot supply", "n/a", True)
        if not s:
            return None, "GENERIC_SERVE", "SERVE_WITHOUT_SUBTYPE", "generic serve", "n/a", True
        return None, "AMBIGUOUS_MAPPING", "UNEXPECTED_SERVE_SUBTYPE", str(sorted(s)), "n/a", True
    if ht == "kill":
        s = set(sub)
        if s and s <= SMASH_SUBTYPES:
            return ("smash", "SOURCE_DEFINED_MAPPING_PENDING", "KILL_WITH_SMASH_SUBTYPE",
                    "hit type is 'kill' (the project forbids Kill -> Smash) but every subtype "
                    "names a smash (%s); needs a reviewer to confirm FineBadminton's 'kill' is "
                    "the overhead smash family" % sorted(s), "medium", True)
        if "stick smash" in s:
            return (None, "AMBIGUOUS_MAPPING", "STICK_SMASH",
                    "'stick smash' is the short tap/stick kill (ShuttleSet's 點扣, which the "
                    "project keeps REVIEW_REQUIRED)", "n/a", True)
        return None, "UNSUPPORTED", "KILL_NOT_A_PRODUCTION_CLASS", "generic kill", "n/a", True
    if ht in ("block", "push shot", "net kill"):
        if ht == "push shot" and "flat lift" in sub:
            return (None, "AMBIGUOUS_MAPPING", "PUSH_LABELLED_FLAT_LIFT",
                    "hit type push (not a production class; Push -> Drive forbidden) with "
                    "subtype 'flat lift' - contradictory", "n/a", True)
        return (None, "UNSUPPORTED", "%s_NOT_A_PRODUCTION_CLASS" % ht.upper().replace(" ", "_"),
                "'%s' is not one of the nine" % ht, "n/a", True)
    explicit = {"clear": "clear", "drive": "drive", "net shot": "net_shot",
                "cross-court net shot": "net_shot", "net lift": "lift", "drop shot": "drop"}
    if ht in explicit:
        cls = explicit[ht]
        if ht == "net shot" and "flat lift" in sub:
            return (None, "AMBIGUOUS_MAPPING", "NET_SHOT_LABELLED_FLAT_LIFT",
                    "net shot with subtype 'flat lift' - contradictory", "n/a", True)
        if ht == "drop shot" and ({"blocked drop shot", "stop drop shot"} & set(sub)):
            return (cls, "SOURCE_DEFINED_MAPPING_PENDING", "DROP_VARIANT_UNVERIFIED",
                    "named a drop shot, but 'blocked'/'stop' drop may be a net-area or blocked "
                    "return rather than the overhead drop the production class means", "low",
                    True)
        why = {"net lift": "a lift played from the net (same argument as BadmintonDB Net-Lift, "
                           "CLASSIFIED in the project schema)",
               "cross-court net shot": "a net shot hit cross-court (same argument as ShuttleSet "
                                       "勾球, CLASSIFIED)"}.get(ht, "hit type names the class")
        return (cls, "EXPLICIT_NAME_PROPOSED", "HIT_TYPE_NAMES_CLASS",
                why + "; FineBadminton publishes no stroke definitions and its labels are "
                      "MLLM-proposed then human-refined", "medium", True)
    return None, "UNMAPPED", "UNKNOWN_HIT_TYPE", ht, "n/a", True


# ==================================================================== events
def twins():
    L = S.load(R("reports", "serve_source_leakage.json"))
    return {r["finebadminton_video"]: r["other_video"] for r in L["rows"]
            if r.get("verdict") == "SAME_BROADCAST" and r.get("frame_count_equal")}


def events():
    """Every hit of every rally -> one event row with its mapping proposal and temporal facts."""
    tw = twins()
    local = {f[:-4] for f in os.listdir(VID) if f.endswith(".mp4")}
    tree = {x["path"]: x for x in S.load(os.path.join(REL, "hf_tree_main.json"))
            if x["type"] == "file"}
    rows = []
    for f in sorted(os.listdir(ANN)):
        vid = f.split("_")[0]
        rallies = S.load(os.path.join(ANN, f))
        for ri, r in enumerate(rallies):
            players = [p.get("name") for p in r.get("playerList") or []]
            for hi, h in enumerate(r["hitting"]):
                fa = h.get("Foundational Actions Level") or {}
                sub = fa.get("subtype") or []
                sub = sub if isinstance(sub, list) else [sub]
                cls, status, rule, ev, conf, manual = propose(fa.get("hit type"), sub)
                s0, s1 = h.get("start_frame"), h.get("end_frame")
                rows.append({
                    "event_id": "fb20k_%s_r%03d_h%02d" % (vid, ri, hi),
                    "video": vid, "rally_index": ri, "hit_index": hi,
                    "rally_span": [r.get("start_frame"), r.get("end_frame")],
                    "source_label": {"hit type": fa.get("hit type"), "subtype": sub},
                    "source_label_key": "%s | %s" % (fa.get("hit type"), "+".join(sub) or "-"),
                    "production_class": cls, "mapping_status": status, "mapping_rule": rule,
                    "mapping_evidence": ev, "mapping_confidence": conf,
                    "requires_manual_review": manual,
                    "start_frame": s0, "end_frame": s1,
                    "temporal_annotation_type": ("STROKE_SPAN_ONLY" if s0 is not None
                                                 and s1 is not None else "UNKNOWN"),
                    "contact_representation": ("STROKE_SPAN_ONLY" if s0 is not None
                                               and s1 is not None else "UNKNOWN"),
                    "player": h.get("player"), "hitter_side": fa.get("hitter"),
                    "players_in_match": players, "fps": r.get("fps"),
                    "resolution": [r["resolution"]["width"], r["resolution"]["height"]],
                    "video_local": vid in local,
                    "video_in_release": "videos/%s.mp4" % vid in tree,
                    "video_sha256_release": (tree.get("videos/%s.mp4" % vid) or {}).get(
                        "lfs", {}).get("oid"),
                    "broadcast_twin_of": tw.get(vid),
                    "source_file": S.rel(os.path.join(ANN, f)),
                    "source_row": "%s#rally%d#hit%d" % (f, ri, hi),
                    "release": {"hf": "%s@%s" % (HF_REPO, HF_SHA),
                                "gh": "%s@%s" % (GH_REPO, GH_SHA)}})
    os.makedirs(OUT, exist_ok=True)
    with io.open(EVENTS, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    c = collections.Counter((r["production_class"], r["mapping_status"]) for r in rows)
    print(len(rows), "events"); print(sorted(c.items(), key=lambda kv: -kv[1]))
    return rows


def load_events():
    return S_jsonl(EVENTS)


# ==================================================================== pilot
def pilot_select():
    """
    Feasibility sample (NOT training examples), fixed before any of it was perceived:
    20 per proposed non-serve class, 20 short serves, every flick-only serve, 20 high serves -
    from LOCAL, NON-twin videos (a twin's events are ShuttleSet events), stratified by video,
    seeded. High Serves already perceived in Phase 5C are reused from that cache.
    """
    if os.path.exists(PILOT):
        raise SystemExit("pilot sample is frozen (%s)" % PILOT)
    rows = [r for r in load_events() if r["video_local"] and not r["broadcast_twin_of"]
            and r["start_frame"] is not None and r["end_frame"] is not None]
    rng = random.Random(SEED)
    groups = collections.defaultdict(list)
    for r in rows:
        key = r["production_class"] if r["production_class"] else (
            "short_serve" if r["mapping_rule"] == "SHORT_SERVE_DEFINITION_UNVERIFIED" else None)
        if key:
            groups[key].append(r)
    chosen = []
    for key in sorted(groups):
        by_v = collections.defaultdict(list)
        for r in groups[key]:
            by_v[r["video"]].append(r)
        for v in by_v.values():
            rng.shuffle(v)
        n = len(groups[key]) if key == "flick_serve" else PILOT_PER_CLASS
        picked = []
        while len(picked) < n and any(by_v.values()):
            for v in sorted(by_v):
                if by_v[v] and len(picked) < n:
                    picked.append(by_v[v].pop())
        chosen += [dict(r, pilot_group=key) for r in picked]
    with io.open(PILOT, "w", encoding="utf-8") as fh:
        for r in chosen:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(collections.Counter(r["pilot_group"] for r in chosen))
    return chosen


def candidate(r):
    """A pilot event in qc_one's shape: no contact annotation - only the source's stroke span."""
    return {"event_id": r["event_id"], "dataset": "FineBadminton-20K", "target": "fb20k_pilot",
            "video_id": "fb20k_" + r["video"],
            "video_path": S.rel(os.path.join(VID, r["video"] + ".mp4")),
            "source_label": r["source_label_key"], "proposed_class": r["production_class"],
            "label_basis": "%s (%s)" % (r["mapping_status"], r["mapping_rule"]),
            "side": r["hitter_side"] if r["hitter_side"] in ("top", "bottom") else None,
            "side_source": "FineBadminton 'hitter' field", "contact_annotation": None,
            "interval": [r["start_frame"], r["end_frame"]],
            "search": [r["start_frame"], r["end_frame"]], "source_player": r["player"],
            "match_id": "fb20k_" + r["video"], "players_in_match": r["players_in_match"],
            "provenance": {"source_file": r["source_file"], "source_row": r["source_row"],
                           "video_url": "https://huggingface.co/datasets/%s (videos/%s.mp4)"
                                        % (HF_REPO, r["video"]),
                           "rights_status": "LICENSE_BLOCKED",
                           "label_origin": "FineBadminton-20K (MLLM-proposed, human-refined)",
                           "release": r["release"]}}


def cache(r):
    return os.path.join(PILOT_CACHE, r["event_id"] + ".json.gz")


def pilot_perceive():
    import phase5f_per_event as P
    P.guard_fingerprint()
    todo = [r for r in S_jsonl(PILOT) if not os.path.exists(cache(r))]
    print("FineBadminton pilot perception: %d to run" % len(todo), flush=True)
    if not todo:
        return
    pipe = P._pipeline()
    for i, r in enumerate(todo):
        c = candidate(r)
        lo, hi = max(0, c["search"][0] - S.SPAN_MARGIN), c["search"][1] + S.SPAN_MARGIN
        n, secs = P.run_event(pipe, r["event_id"], c["video_path"], lo, hi, cache(r))
        print("  [%d/%d] %s %-12s %d frames %.0fs" % (i + 1, len(todo), r["event_id"],
                                                      r["pilot_group"], n, secs), flush=True)


def S_jsonl(path):
    if not os.path.exists(path):
        return []
    with io.open(path, encoding="utf-8") as fh:
        return [json.loads(l) for l in fh if l.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["events", "pilot-select", "pilot-perceive", "pilot-qc",
                                      "duplicates", "report"])
    a = ap.parse_args()
    if a.stage == "events":
        events()
    elif a.stage == "pilot-select":
        pilot_select()
    elif a.stage == "pilot-perceive":
        pilot_perceive()
    else:
        import finebadminton20k_analysis as AN
        {"pilot-qc": AN.pilot_qc, "duplicates": AN.duplicates, "report": AN.report}[a.stage]()


if __name__ == "__main__":
    main()

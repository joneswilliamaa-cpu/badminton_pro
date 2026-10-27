"""
Leakage checks for every external candidate against EVERYTHING the project has used or seen.

    1  exact sha256 duplicate        6  known broadcast twins (FineBadminton-20K x ShuttleSet)
    2  perceptual / content overlap  7  previously processed video identity (outputs/ references)
    3  filename / path duplication   8  existing feature artifacts (corpus video ids / hashes)
    4  match-identity duplication    9  existing event ids
    5  player / match metadata      10  model-selection samples (the EXPERIMENTAL corpus)

Rejections (never silent - every finding is reported):
    exact or content duplicate of a project video; the same MATCH as any project video; a
    duplicate of an earlier candidate (the earlier one is kept). SUSPECTED partial overlaps are
    kept but their overlapping time ranges are excluded from annotation. Player overlap is
    reported, not rejected (the brief requires it to be reported).
"""
from __future__ import annotations

import collections
import glob
import json
import os
import re
from typing import Dict, List

from src.external_validation import common as K, videos as V

PROJECT_VIDEO_GLOBS = ("dataset/BFMD_data/videos/*.mp4", "dataset/BFMD_data/videos_doubles/*.mp4",
                       "data/raw/broadcast/ShuttleSet/*/*.mp4",
                       "badminton_dataset/raw/finebadminton/videos/*.mp4",
                       "badminton_dataset/raw/fine_badminton_zenodo/extract/videos/*.mp4",
                       "outputs/uploads/*.mp4")
# videos of a dataset the stroke work drew training / evaluation material from (Phase 5)
PHASE5_SOURCES = ("dataset/BFMD_data/videos/", "data/raw/broadcast/ShuttleSet/",
                  "badminton_dataset/raw/finebadminton/videos/")
CLIP_GLOBS = ("badminton_dataset/raw/videobadminton/extract/VideoBadminton_Dataset/*/*.mp4",)
CORPUS_META = os.path.join(K.ROOT, "outputs", "phase5e", "unified_metadata.jsonl")
TWINS = os.path.join(K.ROOT, "outputs", "phase5f", "finebadminton20k", "duplicates.json")
SCAN_ROOTS = ("outputs",)
SCAN_MAX_BYTES = 60 * 2 ** 20
STOP = {"open", "masters", "final", "finals", "semifinal", "semifinals", "quarterfinals", "vs",
        "the", "and", "bwf", "world", "tour", "badminton", "championships", "championship",
        "super", "series", "superseries", "full", "match", "best", "mp4", "trim", "video",
        "copy", "videoplayback", "group", "yonex", "victor", "petronas", "kapal", "api",
        "total", "hsbc", "rally", "rallies", "highlights", "from", "game", "gameplay", "test",
        "night", "senior", "ranking", "tournament", "all", "india", "asian", "games", "china",
        "malaysia", "indonesia", "singapore", "england", "australian", "star", "osim", "kff",
        "tv", "hd", "1080p", "h264", "4k50fps", "chn", "ind", "tpe", "den", "ina", "mas", "jpn",
        "kor", "tha", "fra", "ms", "md", "ws", "wd", "xd", "f", "sf", "qf", "r16", "pixel"}


def tokens(name: str) -> set:
    return {t for t in re.split(r"[^a-z]+", name.lower()) if len(t) >= 3 and t not in STOP}


def match_key(name: str):
    """(tournament+year tokens, frozenset of player tokens) - a coarse match identity."""
    n = name.replace("_", " ").replace("-", " ")
    m = re.search(r"(19|20)\d{2}", n)
    return (m.group(0) if m else None, frozenset(tokens(n)))


def project_videos() -> List[Dict]:
    out, seen = [], set()
    corpus = {}
    for r in K.jl(CORPUS_META):
        corpus.setdefault(os.path.normpath(os.path.join(K.ROOT, r["video_path"])), r)
    for g in PROJECT_VIDEO_GLOBS:
        for p in sorted(glob.glob(os.path.join(K.ROOT, g))):
            p = os.path.normpath(p)
            if p in seen:
                continue
            seen.add(p)
            c = corpus.get(p)
            phase5 = any(seg in p.replace(os.sep, "/") for seg in PHASE5_SOURCES)
            out.append({"path": p, "name": os.path.basename(p),
                        "in_training_corpus": c is not None,
                        "corpus_match": c["match_id"] if c else None,
                        "corpus_dataset": c["dataset"] if c else None,
                        "disqualifying": c is not None or phase5,
                        "role": "training-corpus video (Phase 5E EXPERIMENTAL corpus)" if c
                        else "Phase 5 source video (BFMD / ShuttleSet / FineBadminton-20K)"
                        if phase5 else "project file never used for stroke training or "
                                       "selection (upload / other dataset)"})
    return out


def corpus_matches_and_players():
    matches, players = set(), set()
    for r in K.jl(CORPUS_META):
        matches.add(r["match_id"])
        for p in r.get("players_in_match") or []:
            players.add(p.lower())
    return matches, players


def twins() -> List[Dict]:
    if not os.path.exists(TWINS):
        return []
    with open(TWINS, encoding="utf-8") as fh:
        d = json.load(fh)
    return [r for r in d.get("rows", []) if r.get("verdict") == "SAME_BROADCAST"]


def previously_processed(names_and_hashes: Dict[str, List[str]]) -> Dict[str, List[str]]:
    """Where in outputs/ a candidate's file name or sha256 is referenced (bounded text scan)."""
    hits = {k: [] for k in names_and_hashes}
    needles = {k: [n.lower() for n in v if n and len(n) >= 8] for k, v in names_and_hashes.items()}
    for root in SCAN_ROOTS:
        for d, _, fs in os.walk(os.path.join(K.ROOT, root)):
            if os.path.normpath(d).startswith(os.path.normpath(K.OUT_DIR)):
                continue
            for f in fs:
                if not f.endswith((".json", ".jsonl", ".csv")):
                    continue
                p = os.path.join(d, f)
                try:
                    if os.path.getsize(p) > SCAN_MAX_BYTES:
                        continue
                    with open(p, encoding="utf-8", errors="ignore") as fh:
                        text = fh.read().lower()
                except OSError:
                    continue
                for k, ns in needles.items():
                    if any(n in text for n in ns):
                        hits[k].append(K.rel(p))
    return hits


def check(cands: List[Dict], log=print) -> Dict:
    """cands: inventory rows (with 'abs_path', 'sha256', 'id', 'group', ...)."""
    proj = project_videos()
    cand_paths = {os.path.normpath(c["abs_path"]) for c in cands}
    log("hashing / fingerprinting %d project videos" % len(proj))
    for i, p in enumerate(proj):
        idn = V.identity(p["path"])
        p.update(sha256=idn["sha256"], duration_s=idn["duration_s"], fps=idn["fps"])
        p["signature"] = V.signature(p["path"])
        if (i + 1) % 10 == 0:
            log("  project %d/%d" % (i + 1, len(proj)))
    clip_hashes = {}
    for g in CLIP_GLOBS:
        for p in glob.glob(os.path.join(K.ROOT, g)):
            clip_hashes[V.identity(p)["sha256"]] = K.rel(p)
    log("dense signatures of %d candidates" % len(cands))
    for c in cands:
        c["dense"] = V.dense_signature(c["abs_path"])
        c["keyframes"] = V.signature(c["abs_path"])
    matches, players = corpus_matches_and_players()
    corpus_keys = {match_key(m) for m in matches}
    tw = twins()
    proc = previously_processed({c["id"]: [c["original_filename"], c["sha256"],
                                           os.path.splitext(c["original_filename"])[0]]
                                 for c in cands})
    corpus_hashes = {r.get("video_sha256") for r in K.jl(CORPUS_META)} | \
        {r.get("canonical_video") for r in K.jl(CORPUS_META)}
    corpus_events = {r["event_id"] for r in K.jl(CORPUS_META)}
    results = []
    for c in cands:
        f = {"id": c["id"], "group": c["group"]}
        # 1 exact
        same = [p for p in proj if p["sha256"] == c["sha256"] and
                os.path.normpath(p["path"]) not in cand_paths]
        f["exact_duplicates"] = [K.rel(p["path"]) for p in same if p["disqualifying"]] + \
            ([clip_hashes[c["sha256"]]] if c["sha256"] in clip_hashes else [])
        f["identical_to_non_training_files"] = [K.rel(p["path"]) for p in same
                                                if not p["disqualifying"]]
        # 2 content: does any project video (other than itself / other candidates) contain it?
        content = []
        for p in proj:
            if os.path.normpath(p["path"]) == os.path.normpath(c["abs_path"]) or \
                    os.path.normpath(p["path"]) in cand_paths:
                continue
            r = V.contains(p["signature"], c["dense"])
            if r["verdict"] in ("DUPLICATE_CONTENT", "SUSPECTED"):
                content.append({"reference": K.rel(p["path"]), "role": p["role"],
                                "disqualifying": p["disqualifying"],
                                "verdict": r["verdict"], "coverage": r["coverage"],
                                "segments": r["segments"]})
        f["content_overlap"] = content
        # 3 filename
        stem = re.sub(r"[^a-z0-9]", "", os.path.splitext(c["original_filename"])[0].lower())
        f["filename_duplicates"] = [K.rel(p["path"]) for p in proj if re.sub(
            r"[^a-z0-9]", "", os.path.splitext(p["name"])[0].lower()) == stem and
            os.path.normpath(p["path"]) != os.path.normpath(c["abs_path"])]
        # 4 match identity / 5 players
        mk = match_key(c["original_filename"] + " " + c.get("source", ""))
        f["match_identity_overlap"] = sorted(m for m in matches if match_key(m)[0] == mk[0]
                                             and mk[0] is not None and
                                             len(match_key(m)[1] & mk[1]) >= 3)
        ct = tokens(c["original_filename"])
        f["player_overlap"] = sorted(p for p in players if tokens(p) and tokens(p) <= ct)
        # 6 twins
        f["known_broadcast_twin"] = [t for t in tw if c["sha256"] in json.dumps(t)]
        # 7 previously processed
        f["previously_processed"] = proc.get(c["id"], [])[:20]
        # 8-10 feature artifacts / event ids / model-selection samples
        f["in_feature_artifacts"] = c["sha256"] in corpus_hashes
        f["event_id_overlap"] = sorted(e for e in corpus_events if c["sha256"][:10] in e)[:10]
        f["in_model_selection_data"] = f["in_feature_artifacts"] or bool(f["event_id_overlap"])
        results.append(f)
    # candidate vs candidate: an earlier candidate wins
    by_id = {c["id"]: c for c in cands}
    order = [c["id"] for c in cands]
    dup_of = {}
    for i, a in enumerate(order):
        for b in order[:i]:
            if b in dup_of:
                continue
            ca, cb = by_id[a], by_id[b]
            if ca["sha256"] == cb["sha256"]:
                dup_of[a] = (b, "identical bytes")
                break
            r1 = V.contains(cb["keyframes"], ca["dense"])      # b contains a?
            if r1["verdict"] == "DUPLICATE_CONTENT":
                dup_of[a] = (b, "content of %s (coverage %.2f)" % (b, r1["coverage"]))
                break
            r2 = V.contains(ca["keyframes"], cb["dense"])      # a contains b?
            if r2["verdict"] == "DUPLICATE_CONTENT":
                dup_of[a] = (b, "%s is a clip of it (coverage %.2f)" % (b, r2["coverage"]))
                break
    # partial overlap between candidates that survive dedup: the same rally must not be
    # annotated twice (no training leakage, but double counting). The LATER candidate loses the
    # overlapping time ranges. A reference too short to judge (< 3 keyframes) is INCONCLUSIVE
    # in that direction only; the opposite direction is always evaluated too.
    partial = collections.defaultdict(list)
    inconclusive = set()
    kept = [i for i in order if i not in dup_of]
    for i, a in enumerate(kept):
        for b in kept[:i]:
            for ref, cand in ((b, a), (a, b)):
                r = V.contains(by_id[ref]["keyframes"], by_id[cand]["dense"])
                if r["verdict"] == "INCONCLUSIVE":
                    inconclusive.add(ref)
                elif r["verdict"] != "CLEAN":
                    later = a
                    segs = r["segments"] if cand == later else []
                    partial[later].append({"with": b if later == a else a,
                                           "verdict": r["verdict"], "coverage": r["coverage"],
                                           "segments": segs})
    for f in results:
        reasons, review = [], []
        training_dups = [x for x in f["content_overlap"] if x["verdict"] == "DUPLICATE_CONTENT"
                         and x["disqualifying"]]
        if f["exact_duplicates"]:
            reasons.append("EXACT_DUPLICATE of %s" % ", ".join(f["exact_duplicates"]))
        if training_dups:
            reasons.append("CONTENT_DUPLICATE of %s" % ", ".join(x["reference"]
                                                                 for x in training_dups))
        if f["match_identity_overlap"]:
            reasons.append("SAME_MATCH as project match %s" % ", ".join(
                f["match_identity_overlap"]))
        if f["known_broadcast_twin"]:
            reasons.append("KNOWN_BROADCAST_TWIN")
        if f["in_feature_artifacts"] or f["event_id_overlap"]:
            reasons.append("ALREADY_IN_FEATURE_ARTIFACTS / MODEL_SELECTION_DATA")
        if f["id"] in dup_of:
            reasons.append("DUPLICATE_OF_CANDIDATE %s (%s)" % dup_of[f["id"]])
        susp = [x for x in f["content_overlap"] if x["verdict"] == "SUSPECTED"]
        if susp:
            review.append("SUSPECTED partial overlap with %s - those time ranges are excluded "
                          "from annotation" % ", ".join(x["reference"] for x in susp))
        if f.get("identical_to_non_training_files"):
            review.append("byte-identical to %s (never used for stroke training / selection)"
                          % ", ".join(f["identical_to_non_training_files"]))
        nd = [x for x in f["content_overlap"] if not x["disqualifying"]]
        if nd:
            review.append("content shared with non-training project files: %s" % ", ".join(
                "%s (%s)" % (x["reference"], x["verdict"]) for x in nd))
        if f["player_overlap"]:
            review.append("player overlap with the training corpus: %s" % ", ".join(
                f["player_overlap"]))
        if f["previously_processed"]:
            review.append("previously referenced in outputs/ (%d files) - not in any training "
                          "artifact" % len(f["previously_processed"]) if not
                          f["in_feature_artifacts"] else "previously processed")
        if partial.get(f["id"]):
            review.append("shares footage with candidate(s) %s - overlapping ranges excluded" %
                          ", ".join(x["with"] for x in partial[f["id"]]))
        f["candidate_partial_overlap"] = partial.get(f["id"], [])
        f["decision"] = "REJECTED" if reasons else "ACCEPTED"
        f["rejection_reasons"] = reasons
        f["notes"] = review
        f["excluded_ranges_s"] = [(x["cand_start_s"], x["cand_end_s"]) for s in susp
                                  for x in s["segments"]] + \
            [(x["cand_start_s"], x["cand_end_s"]) for p in partial.get(f["id"], [])
             for x in p["segments"]]
    summary = {
        "project_videos_checked": len(proj),
        "training_corpus_videos": sum(p["in_training_corpus"] for p in proj),
        "short_clips_hash_checked": len(clip_hashes),
        "exact_duplicates": sum(bool(f["exact_duplicates"]) for f in results),
        "content_duplicates": sum(any(x["verdict"] == "DUPLICATE_CONTENT"
                                      for x in f["content_overlap"]) for f in results),
        "suspected_duplicates": sum(any(x["verdict"] == "SUSPECTED" for x in f["content_overlap"])
                                    for f in results),
        "known_broadcast_twins": sum(bool(f["known_broadcast_twin"]) for f in results),
        "match_overlap": sum(bool(f["match_identity_overlap"]) for f in results),
        "player_overlap": sum(bool(f["player_overlap"]) for f in results),
        "candidate_duplicates": len(dup_of),
        "candidate_partial_overlaps": sum(len(v) for v in partial.values()),
        "candidate_pairs_checked": len(kept) * (len(kept) - 1),
        "too_short_to_serve_as_reference": sorted(inconclusive),
        "accepted": [f["id"] for f in results if f["decision"] == "ACCEPTED"],
        "rejected": {f["id"]: f["rejection_reasons"] for f in results
                     if f["decision"] == "REJECTED"},
        "perceptual_method": "reference keyframes vs candidate frames at %g fps, 256-bit dHash, "
                             "coherent segments >= %gs; duplicate at >= %.0f%% coverage" % (
                                 V.DENSE_FPS, V.SEGMENT_MIN_S, 100 * V.DUPLICATE_COVERAGE),
        "perceptual_limits": "VideoBadminton clips (seconds long) are checked by exact hash "
                             "only; a re-edit that mirrors/crops the picture is not detected"}
    return {"summary": summary, "videos": results, "checked_at": K.now()}

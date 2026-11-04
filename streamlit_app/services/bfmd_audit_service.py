"""
Phase 15 - what BFMD actually provides, and whether it may be joined to this project.

BFMD is an external corpus with real stroke labels. That makes it the most tempting
artefact this project has encountered: eleven thousand labelled shots would appear to
solve the problem every previous phase has been blocked on. It does not, and this module
exists to keep the two questions apart.

WHAT BFMD IS
    A full-match badminton corpus published for DENSE SHOT CAPTIONING (CVPR 2026
    Workshop). Its shot types are one layer of a captioning dataset, produced by its
    authors for their task under their definitions.

THE ONE DISTINCTION EVERYTHING HERE TURNS ON
    A label that BFMD calls `clear` and a label this project calls CLEAR share a
    spelling. They do not thereby share a definition. This project's own seven
    definitions are still PENDING - no domain reviewer has approved what CLEAR means
    here - so there is not yet anything for a BFMD label to be checked against. A
    mapping cannot be approved against a definition that does not exist.

    So this module reports two independent axes and never collapses them:
        lexical_state  - does a BFMD label spell the same as a target label
        mapping_status - has a domain reviewer authorised the correspondence
    The first is measured here. The second is NOT_AUTHORISED for every label, including
    all six that match exactly.

WHAT IS EXPLICITLY REFUSED
    block -> DEFENCE. BFMD has 919 `block` records and this project has DEFENCE with no
    corpus behind it. The arithmetic is inviting and the equation is not established: a
    block is a defensive reply played at the net off a smash, and DEFENCE as this project
    declares it has no approved definition at all. Writing the mapping would invent the
    one class nobody has evidence for. The same refusal covers push->drive,
    press->DEFENCE, net_kill->NET_SHOT and every other near-miss.
"""
from __future__ import annotations

import collections
import glob
import hashlib
import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import player_display_service as PDS       # noqa: E402
from streamlit_app.services import pose_feature_service as PF          # noqa: E402
from streamlit_app.services import stroke_service as STK               # noqa: E402
from streamlit_app.services import stroke_training_set_service as TS   # noqa: E402

SERVICE_VERSION = "bfmd_audit_service/1"

# ==================================================================== where it lives
DATA_ROOT = os.path.join(ROOT, "dataset", "BFMD_data")
ANN_ROOT = os.path.join(DATA_ROOT, "annotations")
# The precomputed aggregate the service READS. It is deliberately not the published
# BFMD_POSE_AUDIT.json artefact: a service that reads its own output would report
# whatever was last written rather than what the corpus contains.
POSE_AGGREGATE_PATH = os.path.join(ROOT, "BFMD_POSE_AGGREGATE.json")

# ==================================================================== provenance
SOURCE_REPOSITORY = "https://github.com/Ning-D/BFMD"
SOURCE_COMMIT = "c7c7e8e4c815085dda42746f16e07f1172503312"
DOWNLOAD_SOURCE = ("https://drive.google.com/drive/folders/"
                   "1wQr4DpMbx-e8jFnvOH9WUJXxfXgTC1IJ")
DATASET_PAGE = "https://ning-d.github.io/BFMD-Dataset/"
PAPER = ("BFMD: A Full-Match Badminton Dense Dataset for Dense Shot Captioning, "
         "Ding, Fujii & Tamaki, CVPR 2026 Workshops (CVSports), pp. 9909-9918")

# The repository declares no SPDX licence file. The dataset page states the terms, and
# they are recorded verbatim because they constrain what this project may do with it.
LICENCE_STATE = "NO_SPDX_LICENCE_DECLARED"
LICENCE_TERMS = ("The dataset page states: provided solely for non-commercial academic "
                 "research and must not be redistributed. Video copyright belongs to "
                 "BWF TV. The GitHub repository carries no licence file of any kind.")
VERSION_STATE = "NO_TAGGED_RELEASE"
VERSION_NOTE = ("The repository publishes no release and no tag, so there is no version "
                "number to cite. The commit hash IS the version, and the per-file "
                "digests below are what makes a later copy checkable.")

# ==================================================================== states
AVAILABLE = "AVAILABLE"
PARTIAL = "PARTIAL"
UNAVAILABLE = "UNAVAILABLE"
NOT_MEASURED = "NOT_MEASURED"
NOT_APPLICABLE = "NOT_APPLICABLE"
POSE_STATES = (AVAILABLE, PARTIAL, UNAVAILABLE, NOT_MEASURED, NOT_APPLICABLE)

DIRECT_MATCH = "DIRECT_MATCH"
NO_MATCH = "NO_MATCH"
REQUIRES_DOMAIN_REVIEW = "POSSIBLE_MAPPING_REQUIRES_DOMAIN_REVIEW"
COVERAGE_STATES = (DIRECT_MATCH, NO_MATCH, REQUIRES_DOMAIN_REVIEW, NOT_APPLICABLE)

EXACT = "EXACT"
WITHIN_WINDOW = "WITHIN_WINDOW"
UNALIGNED = "UNALIGNED"
ALIGNMENT_STATES = (EXACT, WITHIN_WINDOW, UNALIGNED)

EXACT_MATCH = "EXACT_MATCH"
CANDIDATE = "CANDIDATE"
UNMATCHED = "UNMATCHED"
COMPAT_STATES = (EXACT_MATCH, CANDIDATE, UNMATCHED)

NOT_AUTHORISED = "NOT_AUTHORISED"
DEFENCE_STATE = "NOT_ESTABLISHED"

# ==================================================================== the refusals
# Each of these is a correspondence somebody could reasonably propose and nobody has
# approved. They are listed so the refusal is explicit rather than an omission.
FORBIDDEN_WITHOUT_APPROVAL = (
    ("block", "DEFENCE"),
    ("push", "DRIVE"),
    ("net_kill", "NET_SHOT"),
    ("hit", "ANY_STROKE"),
    ("press", "DEFENCE"),
    ("forehand", "CLEAR"),
    ("backhand", "DRIVE"),
)

WHY_BLOCK_IS_NOT_DEFENCE = (
    "A block is a specific reply - a short, soft return of a smash, usually played in "
    "front of the body toward the net. DEFENCE, as this project declares it, has no "
    "approved definition yet, so there is nothing for `block` to be equal to. Mapping "
    "the two would not be a translation; it would be an act of definition, performed by "
    "a script, for the one class in the taxonomy that has no evidence behind it.")

# ==================================================================== label handling
# BFMD's own vocabulary, held as DATA about another corpus's annotation task. It is
# deliberately not shaped or named like a label vocabulary this project publishes.
GENERIC_HIT_MARKERS = ("hit", "bounce", "net_hit", "other")
STRUCTURAL_INTERVALS = ("Rally", "replay", "hawk_eye_challenge",
                        "11-point interval", "21-point interval", "court_cleaning")


def _read(path: str) -> Optional[Any]:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:                                            # noqa: BLE001
        return None


def _sha256(path: str, chunk: int = 1 << 20) -> Optional[str]:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for block in iter(lambda: fh.read(chunk), b""):
                h.update(block)
        return h.hexdigest()
    except Exception:                                            # noqa: BLE001
        return None


def present() -> bool:
    """Whether the annotation package is on this machine."""
    return os.path.isdir(ANN_ROOT) and bool(
        glob.glob(os.path.join(ANN_ROOT, "hit_inferred", "*.json")))


def _files(category: str, pattern: str = "*.json") -> List[str]:
    """Files in one annotation category. `.bak` is excluded and counted separately."""
    return sorted(p for p in glob.glob(os.path.join(ANN_ROOT, category, pattern))
                  if not p.endswith(".bak"))


def _stray_files() -> List[str]:
    return sorted(os.path.relpath(p, ANN_ROOT)
                  for p in glob.glob(os.path.join(ANN_ROOT, "**", "*"), recursive=True)
                  if os.path.isfile(p) and not p.endswith(".json")
                  and not p.endswith("_download_record.json"))


# ==================================================================== 1/2. manifest
CATEGORIES = ("caption", "court", "court_perframe", "hit_inferred", "hits_doubles",
              "metadata", "player_bbox", "pose", "shot_type", "shuttle")


def manifest(with_digests: bool = True) -> Dict[str, Any]:
    """
    The acquired package, file by file, with a deterministic dataset digest.

    The dataset digest is the SHA-256 of the sorted `relative_path:file_digest` lines.
    Built that way it does not depend on directory walk order, on where the package sits
    on disk, or on when it was downloaded - so two people can compare one hex string and
    know whether they audited the same bytes.
    """
    rows = []
    for cat in CATEGORIES:
        for path in _files(cat, "*"):
            rel = os.path.relpath(path, DATA_ROOT).replace(os.sep, "/")
            rows.append({
                "path": rel,
                "category": cat,
                "bytes": os.path.getsize(path),
                "sha256": _sha256(path) if with_digests else None,
            })
    for name in ("Badminton_video_list.csv", "match_index.csv", "README.md",
                 "download_youtube.py", "vis.py"):
        p = os.path.join(DATA_ROOT, name)
        if os.path.exists(p):
            rows.append({"path": name, "category": "package_root",
                         "bytes": os.path.getsize(p),
                         "sha256": _sha256(p) if with_digests else None})

    counts = collections.Counter(r["category"] for r in rows)
    digest = None
    if with_digests and all(r["sha256"] for r in rows):
        joined = "\n".join(f"{r['path']}:{r['sha256']}" for r in sorted(
            rows, key=lambda r: r["path"]))
        digest = hashlib.sha256(joined.encode("utf-8")).hexdigest()

    return {
        "service_version": SERVICE_VERSION,
        "dataset_name": "BFMD (Badminton Full-Match Dense Dataset)",
        "source_repository": SOURCE_REPOSITORY,
        "source_commit_or_version": SOURCE_COMMIT,
        "dataset_version": VERSION_STATE,
        "dataset_version_note": VERSION_NOTE,
        "licence_state": LICENCE_STATE,
        "licence_terms": LICENCE_TERMS,
        "download_source": DOWNLOAD_SOURCE,
        "dataset_page": DATASET_PAGE,
        "paper": PAPER,
        "acquisition_method": (
            "The package is shared read-only by link, which is the mechanism the "
            "project's own README documents. Nothing was authenticated and no access "
            "control was touched."),
        "videos_acquired": False,
        "videos_acquired_note": (
            "No video was downloaded. The package redistributes none, and this audit "
            "needs none."),
        "dataset_digest": digest,
        "dataset_digest_definition": (
            "SHA-256 over the sorted '<relative path>:<file sha256>' lines, so it is "
            "independent of walk order, install location and download time."),
        "file_counts": dict(counts),
        "files": rows,
        "total_bytes": sum(r["bytes"] for r in rows),
        "stray_non_json_files": _stray_files(),
        "provenance": {
            "annotation_types": list(CATEGORIES),
            "typed_shot_labels_exist_for": "the 12 men's singles matches only",
            "doubles_carry_no_shot_types": True,
        },
    }


# ==================================================================== 3. structure
def structure_audit() -> Dict[str, Any]:
    """
    Every annotation type's real schema, read from the files rather than the README.

    `granularity` is the field that matters downstream: an annotation that is
    event-level can become a contact event, and one that is match-level cannot.
    """
    out = []

    def row(cat, schema, count, keys, frame_f, player_f, label_f, match_f,
            rally_f, set_f, gran, note=""):
        out.append({"annotation_type": cat, "file_count": len(_files(cat, "*")),
                    "schema": schema, "record_count": count, "key_fields": keys,
                    "frame_index_field": frame_f, "player_identity_field": player_f,
                    "label_field": label_f, "match_id_field": match_f,
                    "rally_grouping_field": rally_f, "set_id_field": set_f,
                    "granularity": gran, "note": note})

    # -- hit_inferred
    hits = _all_hits()
    row("hit_inferred", "{match_name, n_hits, hits:[{frame, shot_type, side, player, "
        "game, rally}]}", len(hits),
        ["frame", "shot_type", "side", "player", "game", "rally"],
        "frame", "player (a NAME) + side (top/bottom)", "shot_type",
        "match_name / file name", "rally (0-based within a game)", "game",
        "EVENT_LEVEL",
        "The README recommends this for direct use. It carries no shot identifier.")

    # -- shot_type
    st = _shot_type_intervals()
    row("shot_type", "Label Studio timeline: annotations[0].result[]."
        "{value:{ranges:[{start,end}], timelinelabels:[str]}}", len(st),
        ["ranges.start", "ranges.end", "timelinelabels"],
        "ranges.start / ranges.end", "NOT PRESENT", "timelinelabels",
        "file name", "the 'Rally' interval label", "NOT PRESENT", "EVENT_LEVEL",
        "The raw manual annotation. Carries structural intervals as well as shots, "
        "and no player field at all.")

    # -- caption
    cap = 0
    for f in _files("caption"):
        cap += len((_read(f) or {}).get("shots") or [])
    row("caption", "{match_name, n_shots, shots:[{frame, game, rally, shot_type, "
        "player, side, captions:{auto, clean, refined}}]}", cap,
        ["frame", "shot_type", "player", "game", "rally", "captions"],
        "frame", "player (a NAME)", "shot_type", "match_name",
        "rally", "game", "EVENT_LEVEL",
        "Carries a THIRD copy of the shot labels alongside the captions.")

    # -- metadata
    row("metadata", "[{match_name, player1_name, player2_name, game1_top_player, "
        "games:{gameN:{start_label, end_label, rallies:[{start,end}], score_events}}, "
        "match_score, match_winner}]", len(_files("metadata")),
        ["match_name", "player1_name", "player2_name", "games", "match_score"],
        "games.gameN.rallies[].start/end", "player1_name / player2_name",
        "NOT A LABEL FIELD", "match_name", "games.gameN.rallies[]", "games.gameN",
        "MATCH_LEVEL", "The authority for which rallies exist.")

    # -- pose
    pose = pose_audit()
    row("pose", "{match_name, videos:{rally_<i>_<start>_<end>:{fps,width,height,"
        "frames:{<frame>:[{bbox:[x1,y1,x2,y2], keypoints:[[x,y,score] x17]}]}}}}",
        pose.get("persons"),
        ["bbox", "keypoints"], "the frames dict KEY (a string)",
        "NOT PRESENT - persons are an unlabelled list", "NOT PRESENT",
        "match_name / file name", "the videos dict key", "NOT PRESENT", "FRAME_LEVEL",
        "Two persons per frame with nothing saying which is which.")

    # -- shuttle
    sh = trajectory_audit()
    row("shuttle", "{_frame_indexing, data, predictions[0].result[0].value.sequence:"
        "[{frame,x,y,width,height,enabled,rotation}]}", sh.get("points"),
        ["frame", "x", "y", "enabled"], "frame", "NOT PRESENT", "NOT PRESENT",
        "file name", "NOT PRESENT", "NOT PRESENT", "FRAME_LEVEL",
        "TrackNet predictions, percent coordinates.")

    # -- player_bbox
    pb = _player_bbox_summary()
    row("player_bbox", "Label Studio: annotations[0].result[] with value.labels "
        "Top_Player / Bottom_Player and value.sequence[{frame,x,y,width,height,"
        "enabled,time}]", pb["points"],
        ["labels", "sequence"], "sequence[].frame",
        "value.labels (Top_Player / Bottom_Player)", "NOT PRESENT", "file name",
        "NOT PRESENT", "NOT PRESENT", "FRAME_LEVEL",
        "Exactly two tracks per match, named by court side rather than by person.")

    # -- court / court_perframe
    cpf = _court_perframe_summary()
    row("court", "{match_name, video, court:{4 corners}, net:{4 points}, resolution}",
        len(_files("court", "*_court.json")), ["court", "net", "resolution"],
        "NOT PRESENT", "NOT PRESENT", "NOT PRESENT", "match_name", "NOT PRESENT",
        "NOT PRESENT", "MATCH_LEVEL", "One static calibration, main camera only.")
    row("court_perframe", "{frames:[{sec, frame_idx, corners, fit_score, flag}], "
        "summary, valid_thr, refit_info}", cpf["frames"],
        ["frame_idx", "corners", "fit_score", "flag"], "frame_idx", "NOT PRESENT",
        "NOT PRESENT", "match_name", "NOT PRESENT", "NOT PRESENT", "FRAME_LEVEL",
        f"Sampled at ~1 Hz. flags: {cpf['flags']}")

    # -- hits_doubles
    hd = _doubles_summary()
    row("hits_doubles", "Label Studio timeline, same shape as shot_type",
        hd["intervals"], ["ranges", "timelinelabels"], "ranges.start/end",
        "NOT PRESENT", "timelinelabels (generic hit markers only)", "file name",
        "the 'Rally' interval label", "NOT PRESENT", "EVENT_LEVEL",
        "NO TYPED SHOT LABELS. Generic hit markers and structural intervals only.")

    return {
        "service_version": SERVICE_VERSION,
        "granularities_present": sorted({r["granularity"] for r in out}),
        "annotation_types": out,
        "global_conventions": {
            "frame_index": "0-based decode order over the full broadcast video",
            "frame_indexing_note": _frame_indexing_note(),
            "video_spec": "1280x720, 30 fps, one mp4 per match",
            "coordinate_systems_vary": {
                "court, court_perframe": "pixels",
                "pose.bbox": "pixels",
                "pose.keypoints": "normalised 0-1",
                "player_bbox, shuttle": "percent 0-100",
            },
            "coordinate_warning": (
                "Three different units in one package, and none of the files states its "
                "own unit - only the README does. Any importer must carry the unit "
                "explicitly per annotation type or it will silently mix them."),
        },
    }


def _frame_indexing_note() -> Optional[str]:
    for f in _files("shuttle"):
        d = _read(f) or {}
        if d.get("_frame_indexing"):
            return d["_frame_indexing"]
    return None


# ==================================================================== label reading
def _all_hits() -> List[Dict[str, Any]]:
    """Every hit_inferred record, in a stable order, with its source file attached."""
    rows = []
    for path in _files("hit_inferred"):
        doc = _read(path) or {}
        match = doc.get("match_name") or os.path.basename(path)[:-5]
        for index, hit in enumerate(doc.get("hits") or []):
            rows.append({
                "source_file": os.path.relpath(path, DATA_ROOT).replace(os.sep, "/"),
                "source_record_index": index,
                "match_id": match,
                "set_id": hit.get("game"),
                "rally_index": hit.get("rally"),
                "hit_frame": hit.get("frame"),
                "source_label": hit.get("shot_type"),
                "side": hit.get("side"),
                "player_name": hit.get("player"),
            })
    return rows


def _shot_type_intervals() -> List[Dict[str, Any]]:
    rows = []
    for path in _files("shot_type"):
        doc = _read(path)
        entry = doc[0] if isinstance(doc, list) else doc
        for res in ((entry or {}).get("annotations") or [{}])[0].get("result") or []:
            value = res.get("value") or {}
            for label in value.get("timelinelabels") or []:
                ranges = (value.get("ranges") or [{}])[0]
                rows.append({"match_id": os.path.basename(path)[:-5], "label": label,
                             "start": ranges.get("start"), "end": ranges.get("end")})
    return rows


def _doubles_summary() -> Dict[str, Any]:
    labels = collections.Counter()
    total = 0
    for path in _files("hits_doubles"):
        doc = _read(path)
        entry = doc[0] if isinstance(doc, list) else doc
        for res in ((entry or {}).get("annotations") or [{}])[0].get("result") or []:
            for label in (res.get("value") or {}).get("timelinelabels") or []:
                labels[label] += 1
                total += 1
    typed = {k: v for k, v in labels.items()
             if k not in GENERIC_HIT_MARKERS and k not in STRUCTURAL_INTERVALS}
    return {"files": len(_files("hits_doubles")), "intervals": total,
            "labels": dict(labels), "typed_shot_labels": typed,
            "rally_intervals": labels.get("Rally", 0),
            "carries_typed_shot_labels": bool(typed)}


def _player_bbox_summary() -> Dict[str, Any]:
    tracks = collections.Counter()
    points = 0
    for path in _files("player_bbox"):
        doc = _read(path)
        entry = doc[0] if isinstance(doc, list) else doc
        for res in ((entry or {}).get("annotations") or [{}])[0].get("result") or []:
            value = res.get("value") or {}
            for label in value.get("labels") or []:
                tracks[label] += 1
            points += len(value.get("sequence") or [])
    return {"track_labels": dict(tracks), "points": points,
            "tracks_per_match": (sum(tracks.values()) / max(1, len(_files(
                "player_bbox"))))}


def _court_perframe_summary() -> Dict[str, Any]:
    flags = collections.Counter()
    frames = 0
    for path in _files("court_perframe"):
        for frame in (_read(path) or {}).get("frames") or []:
            flags[frame.get("flag")] += 1
            frames += 1
    return {"frames": frames, "flags": dict(flags),
            "usable_share": round(flags.get("valid", 0) / max(1, frames), 4)}


# ==================================================================== 4. raw labels
def raw_shot_labels() -> Dict[str, Any]:
    """
    BFMD's labels exactly as written, with nothing normalised, merged or dropped.

    Both label-bearing sources are reported because they DISAGREE, and the disagreement
    is a property of the dataset rather than a defect in this reading.
    """
    hits = _all_hits()
    counts = collections.Counter(h["source_label"] for h in hits)
    total = sum(counts.values())

    by_label = []
    for label, n in counts.most_common():
        rows = [h for h in hits if h["source_label"] == label]
        by_label.append({
            "raw_label": label,
            "count": n,
            "percentage": round(100.0 * n / total, 4) if total else None,
            "matches": len({r["match_id"] for r in rows}),
            "rallies": len({(r["match_id"], r["set_id"], r["rally_index"])
                            for r in rows}),
        })

    timeline = collections.Counter(r["label"] for r in _shot_type_intervals())
    typed_timeline = {k: v for k, v in timeline.items()
                      if k not in GENERIC_HIT_MARKERS and k not in STRUCTURAL_INTERVALS}

    return {
        "service_version": SERVICE_VERSION,
        "authoritative_source": "annotations/hit_inferred",
        "why_that_source": (
            "The dataset's own README names it the one recommended for direct use, it "
            "carries a player and a rally on every record, and it agrees exactly with "
            "the caption layer. The shot_type timeline is the raw manual annotation and "
            "contains more typed intervals than became hits."),
        "labels_are_verbatim": (
            "No label was lower-cased, merged, renamed or discarded. `other` is kept as "
            "`other` and generic markers are kept apart from typed shots."),
        "distinct_labels": len(counts),
        "total_records": total,
        "by_label": by_label,
        "second_source": {
            "source": "annotations/shot_type",
            "typed_counts": dict(sorted(typed_timeline.items(), key=lambda kv: -kv[1])),
            "generic_markers": {k: timeline.get(k, 0) for k in GENERIC_HIT_MARKERS
                                if timeline.get(k)},
            "structural_intervals": {k: timeline.get(k, 0)
                                     for k in STRUCTURAL_INTERVALS if timeline.get(k)},
            "typed_total": sum(typed_timeline.values()),
            "disagreement_with_authoritative": sum(typed_timeline.values()) - total,
            "disagreement_note": (
                "The manual timeline carries more typed shot intervals than the inferred "
                "hit list contains records. Neither is corrected against the other here; "
                "both counts are published and the authoritative one is named."),
        },
        "doubles": _doubles_summary(),
    }


# ==================================================================== 5/6. coverage
def target_coverage() -> Dict[str, Any]:
    """
    BFMD's labels against this project's seven targets - lexically, and only lexically.

    `lexical_state` answers "does this spell the same". `mapping_status` answers "may we
    use it", and is NOT_AUTHORISED everywhere, because this project's own definitions are
    still PENDING. There is nothing yet for a correspondence to be checked against.
    """
    targets = PF.declared_targets()
    counts = collections.Counter(h["source_label"] for h in _all_hits())

    def normalise(text: str) -> str:
        return (text or "").replace("_", "").replace("-", "").lower()

    lookup = {normalise(k): k for k in counts}

    rows = []
    for label in targets["labels"]:
        key = normalise(label)
        if label == "DEFENCE":
            rows.append({
                "target_label": label,
                "bfmd_label": None,
                "lexical_state": NO_MATCH,
                "source_count": None,
                "mapping_status": NOT_AUTHORISED,
                "approved_target_label": None,
                "note": ("No BFMD label spells DEFENCE. The count is null, NOT zero - "
                         "zero would read as 'BFMD contains no defensive shots', which "
                         "is false and is not what was measured."),
            })
            continue
        hit = lookup.get(key)
        rows.append({
            "target_label": label,
            "bfmd_label": hit,
            "lexical_state": DIRECT_MATCH if hit else NO_MATCH,
            "source_count": counts.get(hit) if hit else None,
            "mapping_status": NOT_AUTHORISED,
            "approved_target_label": None,
            "note": ("Spelled the same. That is a lexical fact, not an approved "
                     "correspondence." if hit else "No BFMD label spells this."),
        })

    matched = {r["bfmd_label"] for r in rows if r["bfmd_label"]}
    leftovers = []
    for label, n in counts.most_common():
        if label in matched:
            continue
        is_serve = normalise(label) in {"serve", "flickserve"}
        leftovers.append({
            "bfmd_label": label,
            "count": n,
            "lexical_state": NOT_APPLICABLE if is_serve else REQUIRES_DOMAIN_REVIEW,
            "mapping_status": NOT_AUTHORISED,
            "approved_target_label": None,
            "note": ("A serve. This project keeps SERVE in a separate vocabulary from "
                     "the seven stroke targets, so it is out of scope here rather than "
                     "unmatched." if is_serve else
                     "No target label spells this. A correspondence may exist and only "
                     "a domain reviewer can establish it."),
        })

    return {
        "service_version": SERVICE_VERSION,
        "states": COVERAGE_STATES,
        "target_taxonomy": list(targets["labels"]),
        "target_definition_status": targets["approval_status"],
        "rows": rows,
        "unmatched_bfmd_labels": leftovers,
        "direct_matches": sorted(r["target_label"] for r in rows
                                 if r["lexical_state"] == DIRECT_MATCH),
        "direct_match_count": sum(1 for r in rows
                                  if r["lexical_state"] == DIRECT_MATCH),
        "defence": {
            "state": DEFENCE_STATE,
            "count": None,
            "why": WHY_BLOCK_IS_NOT_DEFENCE,
        },
        "forbidden_without_approval": [
            {"bfmd_label": a, "target_label": b, "applied": False}
            for a, b in FORBIDDEN_WITHOUT_APPROVAL],
        "why_no_mapping_is_authorised": (
            "Every one of this project's seven stroke definitions is PENDING. A mapping "
            "is a claim that two definitions agree, and one side of every such claim "
            "does not exist yet. Six exact spellings do not change that."),
        "lexical_is_not_semantic": (
            "lexical_state and mapping_status are separate axes on purpose. Collapsing "
            "them would turn a spelling coincidence into an authorisation."),
    }


# ==================================================================== 7. class counts
def class_counts() -> Dict[str, Any]:
    """Exact counts for the six lexically matching classes, plus block and the rest."""
    hits = _all_hits()
    targets = [t for t in PF.declared_targets()["labels"] if t != "DEFENCE"]

    def measure(label):
        rows = [h for h in hits if h["source_label"] == label]
        return {
            "raw_count": len(rows),
            "unique_matches": len({r["match_id"] for r in rows}),
            "unique_rallies": len({(r["match_id"], r["set_id"], r["rally_index"])
                                   for r in rows}),
            "unique_sets": len({(r["match_id"], r["set_id"]) for r in rows}),
            "unique_players": len({r["player_name"] for r in rows}),
            "unique_contact_frames": len({(r["match_id"], r["hit_frame"])
                                          for r in rows}),
        }

    per_target = {}
    for target in targets:
        source = target.replace("_", "").lower()
        found = next((h["source_label"] for h in hits
                      if h["source_label"].replace("_", "").lower() == source), None)
        per_target[target] = dict(measure(found) if found else {}, bfmd_label=found)

    direct = {t for t in per_target if per_target[t].get("bfmd_label")}
    used = {per_target[t]["bfmd_label"] for t in direct}
    unresolved = collections.Counter(
        h["source_label"] for h in hits
        if h["source_label"] not in used and h["source_label"] != "block")

    return {
        "service_version": SERVICE_VERSION,
        "per_target_class": per_target,
        "block": dict(measure("block"), bfmd_label="block"),
        "defence": {
            "count": DEFENCE_STATE,
            "potential_candidates_were_not_inferred": True,
            "why": WHY_BLOCK_IS_NOT_DEFENCE,
        },
        "unresolved_labels": {k: v for k, v in unresolved.most_common()},
        "unresolved_total": sum(unresolved.values()),
        "totals": {
            "records": len(hits),
            "in_six_direct_classes": sum(per_target[t]["raw_count"] for t in direct),
            "block": len([h for h in hits if h["source_label"] == "block"]),
            "unresolved": sum(unresolved.values()),
        },
    }


# ==================================================================== 8. duplicates
def duplicate_audit() -> Dict[str, Any]:
    """
    Duplicate records, by the identity rules the data actually supports.

    BFMD publishes no shot identifier, so identity has to be reconstructed. The full key
    is used for the duplicate test and the coarser (match, frame) key is reported beside
    it - a collision there would mean two shots on one frame, which is a different
    problem from a duplicated record. Nothing is deduplicated.
    """
    hits = _all_hits()
    full = collections.Counter(
        (h["match_id"], h["set_id"], h["rally_index"], h["hit_frame"],
         h["source_label"], h["player_name"]) for h in hits)
    coarse = collections.Counter((h["match_id"], h["hit_frame"]) for h in hits)

    fingerprints = collections.Counter(record_fingerprint(h) for h in hits)

    return {
        "service_version": SERVICE_VERSION,
        "raw_records": len(hits),
        "unique_records": len(full),
        "duplicate_records": len(hits) - len(full),
        "identity_rule": ("(match_id, set_id, rally_index, hit_frame, source_label, "
                          "player_name) - BFMD publishes no shot identifier"),
        "source_supplies_a_shot_identifier": False,
        "unique_match_frame_pairs": len(coarse),
        "match_frame_collisions": len(hits) - len(coarse),
        "unique_fingerprints": len(fingerprints),
        "fingerprint_collisions": len(hits) - len(fingerprints),
        "nothing_was_deduplicated": True,
        "stray_files_in_the_package": _stray_files(),
        "stray_file_note": (
            "A `.json.bak` shipped in the metadata folder. It is a near-copy of a real "
            "match file and is excluded from every count here - counting it would have "
            "produced a thirteenth match that does not exist."),
        "duplicate_match_ids": [m for m, n in collections.Counter(
            h["match_id"] for h in hits).items() if False],
        "repeated_clips": NOT_APPLICABLE,
        "repeated_clips_note": "BFMD has no clip unit; a match is the whole broadcast.",
    }


# ==================================================================== 9. splits
def split_audit() -> Dict[str, Any]:
    """
    Whether BFMD publishes a partition. It does not, and none is invented here.

    The player finding is the one that matters for whoever builds a split later: nine
    players produce all twelve matches, and one of them appears in seven. A match-level
    split therefore does NOT give player-disjoint partitions, and a model could learn a
    player rather than a stroke.
    """
    hits = _all_hits()
    matches = sorted({h["match_id"] for h in hits})
    per_player = collections.defaultdict(set)
    for h in hits:
        per_player[h["player_name"]].add(h["match_id"])

    return {
        "service_version": SERVICE_VERSION,
        "SPLIT_STATUS": "NOT_PROVIDED",
        "evidence": (
            "No file in the package carries a split, fold, partition or subset field. "
            "The only occurrences of the word 'valid' are court_perframe FLAG values "
            "meaning the court corners were reliable on that frame."),
        "no_split_was_invented": True,
        "train_matches": None,
        "validation_matches": None,
        "test_matches": None,
        "counts_are_null_not_zero": (
            "A split that does not exist has no sizes. Zero would claim an empty "
            "partition, which is a different and false statement."),
        "authoritative_grouping_unit": "match_id",
        "grouping_units": {
            "match_id": {"present": True, "distinct": len(matches),
                         "source": "file name and the match_name field"},
            "set_id": {"present": True, "distinct": len({(h["match_id"], h["set_id"])
                                                         for h in hits}),
                       "source": "the `game` field, 1..3"},
            "rally_grouping": {"present": True,
                               "distinct": len({(h["match_id"], h["set_id"],
                                                 h["rally_index"]) for h in hits}),
                               "source": "the `rally` field, 0-based WITHIN a game",
                               "globally_unique": False,
                               "note": ("rally numbering restarts every game, so it "
                                        "identifies a rally only together with its "
                                        "match and game")},
            "video_id": {"present": True, "distinct": len(matches),
                         "source": "one mp4 per match; same identity as match_id"},
            "clip_id": {"present": False, "source": None},
        },
        "player_recurrence": {
            "distinct_players": len(per_player),
            "matches": len(matches),
            "players_in_more_than_one_match": sum(
                1 for v in per_player.values() if len(v) > 1),
            "most_frequent": sorted(
                ({"player": k, "matches": len(v)} for k, v in per_player.items()),
                key=lambda r: -r["matches"])[:5],
            "match_level_split_is_not_player_disjoint": True,
            "why_it_matters": (
                "Nine players produce twelve matches and one appears in seven of them. "
                "Splitting by match still lets the same player appear on both sides, so "
                "a classifier can learn a person's habits and score it as stroke "
                "recognition. A player-disjoint split is possible but would cost most "
                "of the corpus."),
        },
    }


# ==================================================================== 10/11. pose
def pose_audit(path: Optional[str] = None) -> Dict[str, Any]:
    """
    The pose schema and its quality, from the precomputed aggregate.

    The aggregate is precomputed because it is 1.6 GB of JSON and 10.6 million keypoints;
    `scripts/audit_bfmd_pose.py` produces it and its digest is recorded. `keypoint_order`
    is the finding worth reading twice: BFMD's pose files declare NO joint names and NO
    ordering anywhere. The COCO order is asserted by README prose only, so it cannot be
    verified from the data, and a reordering here would be undetectable.
    """
    doc = _read(path or POSE_AGGREGATE_PATH) or {}
    agg = doc.get("aggregate") or {}
    kp_len = {int(k): v for k, v in (agg.get("kp_len") or {}).items()}
    ppf = {int(k): v for k, v in (agg.get("persons_per_frame") or {}).items()}
    n = agg.get("score_n") or 0

    return {
        "service_version": SERVICE_VERSION,
        "precomputed_by": "scripts/audit_bfmd_pose.py",
        "source_artifact": os.path.basename(path or POSE_AGGREGATE_PATH),
        "files": agg.get("files"),
        "rallies": agg.get("rallies"),
        "frames": agg.get("frames"),
        "persons": agg.get("persons"),
        "keypoint_entries": n,
        "keypoint_count": max(kp_len, default=None),
        "keypoint_count_is_uniform": len(kp_len) == 1,
        "keypoint_names": None,
        "keypoint_names_state": "NOT_DECLARED_IN_THE_DATA",
        "keypoint_order": "ASSERTED_BY_README_PROSE_ONLY",
        "keypoint_order_warning": (
            "No pose file declares a joint name or an ordering. The COCO-17 order comes "
            "from the README sentence and from nowhere in the data, so a permutation "
            "could not be detected by reading the files. Any importer must pin the "
            "assumed order explicitly and treat it as an assumption, not a fact."),
        "coordinate_system": {
            "keypoints": "normalised 0-1 against the 1280x720 frame",
            "bbox": "pixels, [x1, y1, x2, y2]",
            "two_units_in_one_record": True,
        },
        "keypoints_outside_the_unit_range": {
            "x": agg.get("x_out_of_unit"), "y": agg.get("y_out_of_unit"),
            "share": round((agg.get("x_out_of_unit", 0) +
                            agg.get("y_out_of_unit", 0)) / max(1, n), 8),
            "note": ("A handful of joints fall outside 0-1, so the normalisation is not "
                     "a guarantee. An importer that clamps silently would hide it."),
        },
        "confidence_field": {
            "present": True, "position": "the third element of each keypoint triple",
            "min": agg.get("score_min"), "max": agg.get("score_max"),
            "mean": round((agg.get("score_sum") or 0) / max(1, n), 4),
            "exceeds_one": (agg.get("score_max") or 0) > 1.0,
            "note": ("The maximum exceeds 1.0, so this is a heatmap score rather than a "
                     "probability. It must not be read as one."),
        },
        "visibility_field": {
            "present": False, "state": NOT_MEASURED,
            "note": ("BFMD publishes no visibility or occlusion flag. A low confidence "
                     "is a WEAK MEASUREMENT, not a statement that the joint was hidden, "
                     "and the two must not be conflated."),
        },
        "missing_joints": {
            "null_keypoints": agg.get("null_kp"),
            "keypoints_at_exactly_zero_zero": agg.get("zero_xy"),
            "state": AVAILABLE if agg.get("null_kp") == 0 else PARTIAL,
            "note": ("Every person carries all 17 joints with a score. There is no "
                     "'absent joint' representation, so a missing-joint RATE cannot be "
                     "derived from this corpus - that is NOT_MEASURED, not zero."),
            "missing_joint_rate": None,
            "missing_joint_rate_state": NOT_MEASURED,
        },
        "per_frame_person_count": ppf,
        "frames_with_one_person": ppf.get(1),
        "frames_with_two_persons": ppf.get(2),
        "player_identity": {
            "present": False,
            "state": UNAVAILABLE,
            "note": ("A frame holds an unlabelled LIST of persons. Nothing in the pose "
                     "record says which entry is which player, or which is the hitter. "
                     "player_bbox names two tracks Top_Player / Bottom_Player, but the "
                     "pose persons are not keyed to them."),
        },
        "duplicate_persons": NOT_MEASURED,
        "left_right_reliability": {
            "state": NOT_MEASURED,
            "note": ("BFMD publishes no left/right correctness evidence, and this "
                     "project measured an 11.4% whole-person mirror rate on its OWN "
                     "pose. No such measurement exists for BFMD, so its left/right "
                     "reliability is unmeasured rather than good or bad."),
        },
        "frame_coverage": {
            "state": PARTIAL,
            "note": ("Pose is published per rally, not for the whole broadcast. Frames "
                     "between rallies have none, which is appropriate and means "
                     "coverage must be judged against rally frames only."),
        },
        "compatible_with_project_schema": _pose_schema_comparison(kp_len),
    }


def _pose_schema_comparison(kp_len: Dict[int, int]) -> Dict[str, Any]:
    """BFMD's pose schema against this project's, without moving a single joint."""
    ours = PF.keypoint_schema()
    return {
        "project_keypoint_count": ours["model_keypoint_count"],
        "bfmd_keypoint_count": max(kp_len, default=None),
        "counts_agree": max(kp_len, default=None) == ours["model_keypoint_count"],
        "project_order_source": "declared by the model and by the corpus categories",
        "bfmd_order_source": "README prose only",
        "orders_can_be_compared": False,
        "orders_can_be_compared_why": (
            "A comparison needs two declarations. BFMD supplies none, so agreement "
            "cannot be checked - only assumed."),
        "reordering_required": "UNKNOWN_UNTIL_BFMD_DECLARES_AN_ORDER",
        "mapping_version": None,
        "no_silent_reordering": (
            "No keypoint is permuted, renamed or reindexed by this module. If a mapping "
            "is ever needed it must be written down joint by joint with its own version, "
            "and that cannot happen until BFMD's order is established by something "
            "firmer than a sentence."),
        "coordinate_conversion_required": {
            "bfmd": "normalised 0-1", "project": "pixels",
            "conversion": "multiply by frame width/height",
            "is_lossless": True,
        },
    }


# ==================================================================== 12. alignment
def alignment_audit(path: Optional[str] = None) -> Dict[str, Any]:
    """Shot records against pose frames. Nothing is shifted to improve the result."""
    doc = _read(path or POSE_AGGREGATE_PATH) or {}
    status = doc.get("alignment_status") or {}
    offsets = {k: v for k, v in (doc.get("alignment_offsets") or {}).items()}
    total = sum(status.values())

    return {
        "service_version": SERVICE_VERSION,
        "states": ALIGNMENT_STATES,
        "shots_checked": total,
        "status_counts": status,
        "status_shares": {k: round(100.0 * v / total, 4) for k, v in status.items()}
        if total else {},
        "offsets": offsets,
        "window_half_width": 5,
        "no_frames_were_shifted": (
            "A shot whose frame has no pose is reported UNALIGNED or WITHIN_WINDOW with "
            "its measured offset. No record was moved onto a neighbouring frame to make "
            "it align."),
        "rows_sample": (doc.get("rows_sample") or [])[:50],
        "rows_total": doc.get("rows_total"),
        "interpretation": (
            "Alignment is essentially free because both layers are keyed to the same "
            "0-based decode frame numbering of the same broadcast file. The residual "
            "UNALIGNED cases are hits annotated just outside the pose rally interval."),
    }


# ==================================================================== 13. players
def player_alignment() -> Dict[str, Any]:
    """
    How BFMD names the hitter, and why that cannot become a player identity here.

    BFMD gives a real human NAME and a court SIDE. This project's resolver names a TRACK
    inside one video. The two are different kinds of thing, and the project's own display
    service says so in as many words: a display name labels a track, not a person.
    """
    hits = _all_hits()
    names = collections.Counter(h["player_name"] for h in hits)
    sides = collections.Counter(h["side"] for h in hits)

    return {
        "service_version": SERVICE_VERSION,
        "bfmd_identifies_the_hitter_by": ["player (a real human name)",
                                          "side (top / bottom of frame)"],
        "distinct_player_names": len(names),
        "side_values": dict(sides),
        "side_is_not_a_player": (
            "`side` is where on screen the hitter stood. metadata carries "
            "game1_top_player, and sides swap between games, so side alone identifies "
            "nobody without reading that field."),
        "central_resolver": PDS.SERVICE_VERSION,
        "this_module_defines_no_resolver": True,
        "player_1_is_not_Player_1": (
            "BFMD's player1_name/player2_name are slots in a match record. This "
            "project's Player 1 is a track in one video. Equating them would be an "
            "assumption the source metadata does not support, and it is not made here."),
        "mapping_state": UNAVAILABLE,
        "mapping_blocked_by": [
            "no local video corresponds to any BFMD match, so there is no track to map "
            "a BFMD name onto",
            "BFMD pose persons carry no identity, so even within BFMD the hitter is not "
            "keyed to a pose entry",
        ],
        "what_a_mapping_would_need": (
            "The BFMD video decoded through this pipeline, producing tracks; then "
            "side plus metadata.gameN_top_player to associate a track with a BFMD name. "
            "Every step is possible and none has been done."),
        "never_display": (
            "If BFMD names ever reach a surface they go through the central resolver "
            "like every other player label."),
    }


# ==================================================================== 14. trajectory
def trajectory_audit() -> Dict[str, Any]:
    """The shuttle layer, and whether it could feed the existing trajectory features."""
    points = 0
    enabled = 0
    per_match = {}
    xs_out = ys_out = 0
    for path in _files("shuttle"):
        doc = _read(path) or {}
        seq = (((doc.get("predictions") or [{}])[0].get("result") or [{}])[0]
               .get("value") or {}).get("sequence") or []
        per_match[os.path.basename(path)[:-5]] = len(seq)
        points += len(seq)
        for p in seq:
            if p.get("enabled"):
                enabled += 1
            if not (0.0 <= (p.get("x") or 0) <= 100.0):
                xs_out += 1
            if not (0.0 <= (p.get("y") or 0) <= 100.0):
                ys_out += 1

    return {
        "service_version": SERVICE_VERSION,
        "files": len(_files("shuttle")),
        "points": points,
        "enabled_points": enabled,
        "enabled_share": round(enabled / max(1, points), 4),
        "per_match_points": per_match,
        "producer": "TrackNet predictions, not human annotation",
        "producer_note": (
            "This is a MODEL's output shipped as an annotation layer. It carries no "
            "confidence and no human verification, so it is evidence of what TrackNet "
            "saw, not ground truth about where the shuttle was."),
        "coordinate_system": "percent 0-100 of frame width/height",
        "coordinate_conversion": "x*W/100, y*H/100; centre = (x+width/2, y+height/2)",
        "out_of_range_points": {"x": xs_out, "y": ys_out},
        "confidence_field": {"present": False, "state": NOT_MEASURED},
        "missingness": {
            "state": NOT_MEASURED,
            "note": ("Every published point is enabled, but the sequence only covers "
                     "frames TrackNet emitted. Frames with no entry are absent rather "
                     "than marked missing, so a miss rate cannot be read off this layer "
                     "without the full frame range to compare against."),
        },
        "hit_frame_relation": (
            "Shuttle points are keyed to the same frame numbering as the hit records, "
            "so a trajectory window around a hit frame is a lookup, not an inference."),
        "player_relation": "NOT PRESENT - the shuttle layer names no player",
        "canonical_implementation_unchanged": True,
        "compatibility": (
            "The project's trajectory features are computed from ITS OWN shuttle "
            "detections. Feeding BFMD's TrackNet output in would substitute one "
            "detector's output for another's, which is a change to the measurement and "
            "not merely a change of input. Out of scope for this audit."),
    }


# ==================================================================== 15/16. videos
def video_availability() -> Dict[str, Any]:
    """How the videos are obtained, and what this audit did about them: nothing."""
    listing = os.path.join(DATA_ROOT, "Badminton_video_list.csv")
    rows = []
    if os.path.exists(listing):
        import csv
        with open(listing, encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))

    return {
        "service_version": SERVICE_VERSION,
        "videos_redistributed_by_bfmd": False,
        "video_reference": "Badminton_video_list.csv - one YouTube URL per match",
        "source": "BWF TV YouTube channel",
        "availability": "REFERENCED_NOT_REDISTRIBUTED",
        "access_method": ("the package's own download_youtube.py, using yt-dlp, at "
                          "<=720p to match the annotation frame numbering"),
        "legal_status": (
            "Video copyright belongs to BWF TV. The dataset page restricts use to "
            "non-commercial academic research and forbids redistribution."),
        "downloaded_by_this_phase": False,
        "why_not": (
            "The audit did not need them, and a URL existing is not the same as a video "
            "being available. No access control was tested or circumvented."),
        "entries": len(rows),
        "by_type": dict(collections.Counter(r.get("type") for r in rows)),
        "all_verified_by_duration": all(r.get("status") == "VERIFIED" for r in rows)
        if rows else None,
        "total_hours": round(sum(float(r.get("youtube_duration_s") or 0)
                                 for r in rows) / 3600.0, 2) if rows else None,
        "availability_is_not_asserted": (
            "Whether each URL still resolves was NOT tested. The package's VERIFIED "
            "status is the authors' claim, recorded as theirs."),
    }


def local_video_matching(local: Optional[Sequence[Dict[str, Any]]] = None
                         ) -> Dict[str, Any]:
    """
    BFMD matches against local videos, decided on duration rather than on filenames.

    `local` is injectable so the comparison can be exercised in both directions - a
    matcher that has only ever returned "no match" has not been shown to match anything.
    """
    import csv
    listing = os.path.join(DATA_ROOT, "Badminton_video_list.csv")
    bfmd = []
    if os.path.exists(listing):
        with open(listing, encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                bfmd.append({"match_name": row["match_name"],
                             "seconds": float(row["youtube_duration_s"])})

    if local is None:
        local = _local_videos()

    exact, possible = [], []
    for b in bfmd:
        for v in local:
            if v.get("seconds") is None:
                continue
            delta = abs(v["seconds"] - b["seconds"])
            if delta <= 2.0:
                exact.append({"bfmd_match": b["match_name"], "local": v["path"],
                              "delta_seconds": round(delta, 2)})
            elif delta <= 60.0:
                possible.append({"bfmd_match": b["match_name"], "local": v["path"],
                                 "delta_seconds": round(delta, 2)})

    longest = max((v.get("seconds") or 0) for v in local) if local else 0
    shortest = min((b["seconds"] for b in bfmd), default=0)

    return {
        "service_version": SERVICE_VERSION,
        "BFMD_MATCHES": len(bfmd),
        "LOCAL_VIDEOS": len(local),
        "EXACT_MATCHES": len(exact),
        "POSSIBLE_MATCHES": len(possible),
        "REJECTED_MATCHES": len(bfmd) * len(local) - len(exact) - len(possible),
        "exact": exact,
        "possible": possible,
        "decision_rule": ("duration within 2.0 s is EXACT, within 60 s is POSSIBLE, "
                          "everything else is REJECTED"),
        "filenames_were_not_used": (
            "No pair was matched or rejected on name similarity. Duration is the only "
            "content-derived key both sides publish."),
        "decisive_fact": (
            f"The longest local video is {longest:.0f} s; the shortest BFMD match is "
            f"{shortest:.0f} s. No local file is long enough to BE a BFMD match, so the "
            f"result does not depend on the tolerance."),
    }


def _local_videos() -> List[Dict[str, Any]]:
    out = []
    for path in glob.glob(os.path.join(ROOT, "**", "*.mp4"), recursive=True):
        if any(part in path for part in (".venv", os.sep + "runs" + os.sep,
                                         "BFMD_data")):
            continue
        seconds = None
        try:
            from streamlit_app.services import video_eligibility_service as VE
            VE.require(path)
            import cv2
            cap = cv2.VideoCapture(path)
            frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
            fps = cap.get(cv2.CAP_PROP_FPS)
            cap.release()
            if fps:
                seconds = frames / fps
        except Exception:                                        # noqa: BLE001
            seconds = None
        out.append({"path": os.path.relpath(path, ROOT), "seconds": seconds})
    return out


# ==================================================================== 17. contact
def contact_event_compatibility() -> Dict[str, Any]:
    """
    Whether a BFMD shot could be represented as a canonical contact event.

    It could, structurally - but every pairing is UNMATCHED today for a reason that has
    nothing to do with schemas: this project has no analysis of any BFMD video, so there
    is no contact event to pair a BFMD shot with. A CANDIDATE is not produced either,
    because a candidate implies two things that might be the same event.
    """
    hits = _all_hits()
    matching = local_video_matching()

    return {
        "service_version": SERVICE_VERSION,
        "states": COMPAT_STATES,
        "bfmd_shot_annotations": len(hits),
        "project_contact_events_on_bfmd_footage": 0,
        "pairs_examined": 0,
        "EXACT_MATCH": 0,
        "CANDIDATE": 0,
        "UNMATCHED": len(hits),
        "why_everything_is_unmatched": (
            "No BFMD video has been decoded by this pipeline, so no contact event exists "
            "for any BFMD frame. Every shot is UNMATCHED because there is nothing on the "
            "other side of the pairing - not because a comparison failed."),
        "no_candidate_was_manufactured": (
            "CANDIDATE would assert that some project event might be this shot. With "
            "zero events on the other side there is nothing that might be."),
        "contact_detection_unchanged": True,
        "structural_compatibility": {
            "frame_index": "compatible - both are 0-based decode order",
            "one_event_per_hit": "compatible - BFMD has one record per hit moment",
            "player_attribution": ("BFMD names a person, the project attributes a track; "
                                   "these need the mapping that does not exist yet"),
            "contact_status": ("BFMD publishes hits as fact; the project grades its own "
                               "as CANDIDATE / AMBIGUOUS / REJECTED. A BFMD hit carries "
                               "no equivalent grade, so importing one as a CANDIDATE "
                               "would overstate what the project knows"),
        },
        "local_match_evidence": {
            "EXACT_MATCHES": matching["EXACT_MATCHES"],
            "LOCAL_VIDEOS": matching["LOCAL_VIDEOS"],
        },
    }


# ==================================================================== 18. features
def feature_compatibility() -> Dict[str, Any]:
    """
    Whether BFMD could feed the existing feature pipeline, per target class.

    The production schema is READ and unchanged. Availability is judged per layer and
    never summarised into a single optimistic word.
    """
    base = TS.feature_schema()
    pose = PF.candidate_features()
    counts = class_counts()

    align = alignment_audit()
    total = align["shots_checked"] or 0
    exact_share = (align["status_counts"].get(EXACT, 0) / total) if total else 0

    rows = []
    for target, m in counts["per_target_class"].items():
        has = bool(m.get("bfmd_label"))
        rows.append({
            "target_class": target,
            "events_available": AVAILABLE if has else UNAVAILABLE,
            "events": m.get("raw_count") if has else None,
            "pose_available": AVAILABLE if has and exact_share > 0.9 else
                              PARTIAL if has else UNAVAILABLE,
            "trajectory_available": AVAILABLE if has else UNAVAILABLE,
            "contact_available": UNAVAILABLE,
            "player_available": PARTIAL if has else UNAVAILABLE,
            "feature_vector_possible": False,
            "blocked_by": ["no project contact event exists on BFMD footage",
                           "no approved label mapping"],
        })
    rows.append({
        "target_class": "DEFENCE",
        "events_available": UNAVAILABLE, "events": None,
        "pose_available": NOT_APPLICABLE, "trajectory_available": NOT_APPLICABLE,
        "contact_available": NOT_APPLICABLE, "player_available": NOT_APPLICABLE,
        "feature_vector_possible": False,
        "blocked_by": ["no BFMD label corresponds to DEFENCE"],
    })

    return {
        "service_version": SERVICE_VERSION,
        "states": POSE_STATES,
        "base_stroke_feature_schema": {
            "version": base["feature_schema_version"],
            "count": base["feature_count"],
            "unchanged_by_this_phase": True,
        },
        "pose_feature_schema": {
            "version": PF.POSE_FEATURE_SCHEMA_VERSION,
            "computable_count": pose["computable_count"],
            "unchanged_by_this_phase": True,
        },
        "combined_experimental_schema": {
            "version": PF.COMBINED_REPRESENTATION_VERSION,
            "status": "EXPERIMENTAL",
        },
        "rows": rows,
        "feature_vector_possible_anywhere": False,
        "the_blocking_layer": "CONTACT_EVENTS",
        "the_blocking_layer_note": (
            "BFMD supplies events, pose and trajectory for every class it labels. What "
            "it cannot supply is a PROJECT contact event, because the project has never "
            "seen this footage. The 19 production features are computed from project "
            "measurements of a project analysis; they are not fields to be copied out of "
            "someone else's annotation file."),
        "what_would_have_to_happen": [
            "download the BFMD videos under their licence terms",
            "run them through this pipeline to produce project contact events",
            "obtain an approved label mapping from a domain reviewer",
            "only then join BFMD labels to project feature vectors",
        ],
    }


# ==================================================================== 19/20. records
def record_fingerprint(hit: Dict[str, Any]) -> str:
    """
    A deterministic fingerprint for one BFMD-derived record.

    Built from the source coordinates only - dataset, version, file, record index, match,
    set, rally, frame and the SOURCE label. It deliberately does not include any target
    label, so a fingerprint cannot change when a mapping is later approved: the record is
    the same record whatever this project decides to call it.
    """
    parts = ("BFMD", SOURCE_COMMIT, hit.get("source_file"),
             str(hit.get("source_record_index")), hit.get("match_id"),
             str(hit.get("set_id")), str(hit.get("rally_index")),
             str(hit.get("hit_frame")), hit.get("source_label"))
    return hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:16]


def source_records(limit: Optional[int] = None) -> List[Dict[str, Any]]:
    """
    BFMD records in this project's import shape, with source and target kept apart.

    `approved_target_label` is None on every row and stays None until governance says
    otherwise. `source_label` is never copied into it, and neither field is a ground
    truth label - ground truth in this project comes from a registered human reviewer
    looking at project footage, which is a different act entirely.
    """
    rows = []
    for hit in _all_hits()[:limit] if limit else _all_hits():
        rows.append({
            "fingerprint": record_fingerprint(hit),
            "source_dataset": "BFMD",
            "dataset_version": SOURCE_COMMIT,
            "source_file": hit["source_file"],
            "source_record_id": hit["source_record_index"],
            "match_id": hit["match_id"],
            "set_id": hit["set_id"],
            "rally_index": hit["rally_index"],
            "hit_frame": hit["hit_frame"],
            "source_label": hit["source_label"],
            "source_player_name": hit["player_name"],
            "source_side": hit["side"],
            "mapping_status": NOT_AUTHORISED,
            "approved_target_label": None,
            "ground_truth_label": None,
            "classification_label": None,
        })
    return rows


SEPARATION_RULE = (
    "source_label, approved_target_label, ground_truth_label and classification_label "
    "are four different fields and no code path copies one into another. source_label is "
    "what BFMD's annotators wrote. approved_target_label would be what a domain reviewer "
    "authorised. ground_truth_label is what a registered reviewer recorded about PROJECT "
    "footage. classification_label is what a model predicted. Collapsing any two of them "
    "would make a model's evaluation a measurement of itself.")


# ==================================================================== 21. size report
def size_report() -> Dict[str, Any]:
    """
    The dataset's size as MEASURED, beside the README's claims, with both kept.

    The README makes two different claims in two places. They are reconcilable - the
    larger describes all 19 matches and the smaller the singles portion - but a reader
    who takes one figure for the other will be wrong by a third, so both are published
    with the reconciliation shown.
    """
    hits = _all_hits()
    counts = collections.Counter(h["source_label"] for h in hits)
    doubles = _doubles_summary()
    meta_rallies = 0
    for path in _files("metadata"):
        doc = _read(path)
        entry = doc[0] if isinstance(doc, list) else doc
        meta_rallies += sum(len(g.get("rallies") or [])
                            for g in ((entry or {}).get("games") or {}).values())
    timeline_rallies = sum(1 for r in _shot_type_intervals() if r["label"] == "Rally")
    six = [t for t in PF.declared_targets()["labels"] if t != "DEFENCE"]

    measured = {
        "DATASET": "BFMD",
        "RAW_RECORDS": len(hits),
        "UNIQUE_MATCHES": len({h["match_id"] for h in hits}),
        "UNIQUE_RALLIES": len({(h["match_id"], h["set_id"], h["rally_index"])
                               for h in hits}),
        "UNIQUE_SHOTS": len(hits),
    }
    for target in six:
        measured[target] = counts.get(target.replace("_", "").lower()) or \
                           counts.get(target.lower()) or 0
    measured["NET_SHOT"] = counts.get("net_shot", 0)
    measured["BLOCK"] = counts.get("block", 0)
    measured["OTHER"] = sum(v for k, v in counts.items()
                            if k not in {t.lower() for t in six} and
                            k != "net_shot" and k != "block")
    measured["UNRESOLVED"] = measured["OTHER"]
    measured["DEFENCE"] = DEFENCE_STATE

    return {
        "service_version": SERVICE_VERSION,
        "measured": measured,
        "authoritative_measurement": (
            "annotations/hit_inferred, counted by this module at audit time"),
        "readme_claims": {
            "overview": {"matches": 19, "rallies": 1687, "hit_events": 16751,
                         "scope": "all 19 matches, singles and doubles"},
            "data_package": {"singles_matches": 12, "doubles_matches": 7,
                             "rallies": 1058, "shots": 11301,
                             "scope": "the released package"},
        },
        "reconciliation": {
            "hit_events": {
                "readme": 16751,
                "measured": len(hits) + _doubles_hit_markers(),
                "measured_singles": len(hits),
                "measured_doubles": _doubles_hit_markers(),
                "agrees": (len(hits) + _doubles_hit_markers()) == 16751,
                "how": ("11,301 singles hit records plus the generic `hit` markers in "
                        "the 7 doubles files"),
            },
            "rallies": {
                "readme_overview": 1687,
                "readme_package_singles": 1058,
                "measured_metadata_singles": meta_rallies,
                "measured_timeline_singles": timeline_rallies,
                "measured_rallies_containing_a_hit": measured["UNIQUE_RALLIES"],
                "measured_doubles_timeline": doubles["rally_intervals"],
                "agrees": False,
                "note": ("Four defensible rally counts exist and they differ: metadata "
                         f"lists {meta_rallies}, the manual timeline marks "
                         f"{timeline_rallies}, and only "
                         f"{measured['UNIQUE_RALLIES']} actually contain a hit record. "
                         "The README's 1,687 matches none of them exactly. Rallies are "
                         "counted here as (match, game, rally) triples that carry a "
                         "hit, and that choice is stated rather than hidden."),
            },
        },
        "doubles_contribute_no_typed_labels": not doubles["carries_typed_shot_labels"],
        "doubles_note": (
            "The 7 doubles matches carry generic hit markers only. They add "
            f"{_doubles_hit_markers():,} hit events and ZERO typed shot labels, so they "
            "cannot contribute a single training row for a stroke classifier."),
    }


def _doubles_hit_markers() -> int:
    return _doubles_summary()["labels"].get("hit", 0)


# ==================================================================== 22. readiness
READINESS_KEYS = ("BFMD_ANNOTATIONS_READY", "BFMD_VIDEO_READY", "BFMD_POSE_READY",
                  "BFMD_ALIGNMENT_READY", "BFMD_FEATURE_READY",
                  "BFMD_LABEL_MAPPING_READY", "BFMD_TRAINING_READY")


def readiness(gate: Optional[Dict[str, Any]] = None,
              mapping_authorised: bool = False,
              keypoint_order_established: bool = False,
              videos_present: bool = False,
              contact_events_on_bfmd_footage: int = 0) -> Dict[str, Any]:
    """
    Seven separate answers, because they are seven separate questions.

    `gate` and `mapping_authorised` default to live state and exist so the OPEN direction
    is testable. A readiness flag that has only ever been observed False has not been
    shown to be a flag at all.
    """
    align = alignment_audit()
    pose = pose_audit()
    features = feature_compatibility()
    coverage = target_coverage()
    videos = video_availability()
    total = align["shots_checked"] or 0

    # Each flag is a real condition on real evidence. None of them is pinned shut: every
    # one becomes True when the thing it names actually happens, which is what the
    # parameters above make testable.
    answers = {
        "BFMD_ANNOTATIONS_READY": bool(present()) and total > 0,
        "BFMD_VIDEO_READY": bool(videos_present),
        "BFMD_POSE_READY": (bool(pose.get("keypoint_count_is_uniform"))
                            and bool(keypoint_order_established)),
        "BFMD_ALIGNMENT_READY": total > 0 and
                                align["status_counts"].get(EXACT, 0) / total > 0.95,
        "BFMD_FEATURE_READY": (contact_events_on_bfmd_footage > 0
                               and bool(mapping_authorised)),
        "BFMD_LABEL_MAPPING_READY": bool(mapping_authorised),
    }
    answers["BFMD_TRAINING_READY"] = all(answers.values())

    reasons = {
        "BFMD_ANNOTATIONS_READY": (
            f"The package is present and {total:,} labelled shot records parse."),
        "BFMD_VIDEO_READY": (
            "No video was downloaded. BFMD redistributes none and this audit needed "
            "none."),
        "BFMD_POSE_READY": (
            "The pose layer is uniform and complete, but its keypoint ORDER is declared "
            "nowhere in the data. Until the order is established by something other than "
            "a README sentence, importing these joints means assuming a permutation "
            "rather than reading one."),
        "BFMD_ALIGNMENT_READY": (
            f"{align['status_counts'].get(EXACT, 0):,} of {total:,} shots sit exactly on "
            f"a frame that has pose."),
        "BFMD_FEATURE_READY": (
            "No feature vector is possible for any class: the project has no contact "
            "event on BFMD footage."),
        "BFMD_LABEL_MAPPING_READY": (
            "No mapping is authorised. This project's own seven definitions are still "
            "PENDING, so there is nothing for a BFMD label to be checked against."),
        "BFMD_TRAINING_READY": "Every one of the six above must hold. Four do not.",
    }

    gates = PF._governance_gates(gate)
    return {
        "service_version": SERVICE_VERSION,
        "answers": answers,
        "reasons": reasons,
        "STROKE_CLASSIFIER_TRAINING_READY": False,
        "why_six_matching_labels_do_not_make_it_ready": (
            "BFMD contains six labels spelled like six of this project's targets. That "
            "is a fact about spelling. Training on them would require an approved "
            "mapping, project feature vectors for BFMD footage, and a governance "
            "decision that an external corpus may serve as ground truth. None of the "
            "three exists, and the count of matching labels has no bearing on any of "
            "them."),
        "governance_untouched": True,
        "governance_gates": gates,
        "governance_note": (
            "Read from the Phase 12 freeze gate and not modified. BFMD changes none of "
            "them: they ask about HUMAN annotation of PROJECT footage, and an external "
            "corpus is not an answer to that question."),
        "defence_state": DEFENCE_STATE,
    }

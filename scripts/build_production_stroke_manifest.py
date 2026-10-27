"""
PHASE 4 - fuse every stroke/contact source into one canonical, deduplicated manifest.

    python scripts/build_production_stroke_manifest.py

PIPELINE (in this order, and it matters)
    source annotations -> dataset adapters -> canonical events -> video identity
    -> video dedup -> event dedup -> taxonomy normalisation -> 31-frame validation
    -> attributes -> provenance -> readiness -> leakage-safe split -> manifest

WHAT IT WILL NOT DO
    - map a label the schema does not list as defensible (config/stroke_attribute_schema.json
      IS the mapping; nothing here overrides it)
    - resolve a serve subtype without evidence
    - fill a missing attribute (masked, not imputed)
    - validate a window against a video it does not have
    - call anything production-eligible: every source video is LICENSE_BLOCKED, and the
      manifest says so per record rather than being withheld

OUTPUTS
    data/manifests/production_stroke_manifest.jsonl   one canonical event per line
    config/video_dedup_registry.json                  video identity and duplicates
    reports/phase4_fusion_summary.json                every number the reports quote
"""
from __future__ import annotations

import collections
import csv
import glob
import hashlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SCHEMA = os.path.join(ROOT, "config", "stroke_attribute_schema.json")
SS_MAIN = os.path.join(ROOT, "badminton_dataset", "raw", "shuttleset_main")
SS22 = os.path.join(ROOT, "badminton_dataset", "raw", "shuttleset", "shuttleset22")
S2 = os.path.join(ROOT, "badminton_dataset", "raw", "s2_doubles", "S2DoublesDataset")
UNIFIED = os.path.join(ROOT, "badminton_dataset", "unified", "annotations", "strokes",
                       "stroke_annotations.jsonl")
BFMD = os.path.join(ROOT, "dataset", "BFMD_data", "annotations")
VIDEO_REGISTRY = os.path.join(ROOT, "data", "production", "metadata", "video_registry.json")
BROADCAST = os.path.join(ROOT, "data", "raw", "broadcast")
SS_ALIGN = os.path.join(ROOT, "reports", "broadcast_alignment.json")
BFMD_ALIGN = os.path.join(ROOT, "reports", "bfmd_alignment.json")
BDB_ALIGN = os.path.join(ROOT, "reports", "badmintondb_alignment.json")
BDB_JSON = os.path.join(ROOT, "badminton_dataset", "raw", "badmintondb", "json")
FOUR_VIDEO_AUDIT = os.path.join(ROOT, "reports", "four_video_technical_audit.json")
SOURCE_MANIFEST = os.path.join(ROOT, "SOURCE_VIDEO_MANIFEST.json")

MANIFEST = os.path.join(ROOT, "data", "manifests", "production_stroke_manifest.jsonl")
DEDUP_REGISTRY = os.path.join(ROOT, "config", "video_dedup_registry.json")
SUMMARY = os.path.join(ROOT, "reports", "phase4_fusion_summary.json")

WINDOW, PRE, POST = 31, 15, 15
UNAVAILABLE, MISSING, MEASURED = "UNAVAILABLE", "MISSING", "MEASURED"
NOT_VALIDATED, AMBIGUOUS = "NOT_VALIDATED", "AMBIGUOUS"
IDENTITY_UNVERIFIED = "IDENTITY_UNVERIFIED"
PASS = "FRAME_ALIGNMENT_PASS"
SPLIT_SEED = "phase4-split-v1"
SPLIT_TARGET = (("train", 0.70), ("val", 0.15), ("test", 0.15))


# ============================================================ helpers
def load_json(path, default=None):
    if not os.path.exists(path):
        return default
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def read_csv(path):
    with io.open(path, encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def as_int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def as_float(v):
    try:
        f = float(v)
        return f if f == f else None
    except (TypeError, ValueError):
        return None


def digest(obj):
    blob = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def norm_name(name):
    """
    One person, one key. ShuttleSet writes 'CHOU Tien Chen', BFMD 'Chou Tien Chen', and
    word order varies ('Kento MOMOTA'), so casefold and sort the tokens. Without this the
    same player looks like two people and player overlap is under-counted - which would
    overstate player independence, the one direction that must never be wrong.
    """
    return " ".join(sorted(str(name).casefold().split())) if name else None


def frame_collisions(events):
    """
    Frames claimed by more than one DISTINCT stroke inside one source copy.

    ShuttleSet has rallies where ball 1, 3 and 5 all carry the same frame_num - nearly always
    labelled 'unknown stroke'. Two strokes cannot happen at one frame, so the frame is wrong
    for at least all but one of them. Treating them as duplicates merged N real strokes into
    one record, and in 9 cases folded a real label (a smash, a lift) into an 'unknown' one.
    They are kept apart and marked instead. Computed per source COPY, so ShuttleSet and
    ShuttleSet22's copies of one match are never mistaken for a collision with each other.
    """
    claims = collections.defaultdict(set)
    for e in events:
        if e["event_type"] not in ("CONTACT", "SERVE") or e["contact_frame"] is None:
            continue
        stroke = ((e.get("rally_id"), e.get("ball_round")) if e.get("ball_round") is not None
                  else (e.get("rally_id"), e.get("player_name")))
        claims[(e["dataset"], e["match_id"], e.get("set_id"), e["contact_frame"])].add(stroke)
    return {k: len(v) for k, v in claims.items() if len(v) > 1}


def attr(value, state, source):
    """One attribute: a value plus the evidence state that qualifies it."""
    return {"value": value, "evidence": state, "source": source}


def unavailable(source):
    return attr(None, UNAVAILABLE, source)


# ============================================================ video identity
def video_identity():
    """
    Everything known about every video, keyed several ways. The sha256 is the identity;
    every other key is only a route to it.
    """
    by_sha, by_match, by_bfmd = {}, {}, {}

    ss_align = {v["video_id"]: v for v in (load_json(SS_ALIGN, {}) or {}).get("videos", [])}
    ss_align.update({v["video_id"]: v for v in
                     (load_json(BDB_ALIGN, {}) or {}).get("videos", [])})
    for meta_path in glob.glob(os.path.join(BROADCAST, "*", "yt_*", "download_metadata.json")):
        dl = load_json(meta_path)
        if not dl or not dl.get("sha256"):
            continue
        al = ss_align.get(dl["video_id"], {})
        rec = {
            "video_sha256": dl["sha256"], "video_id": dl["video_id"],
            "source_dataset": dl["source_dataset"], "match_id": dl["match_id"],
            "path": os.path.relpath(os.path.join(os.path.dirname(meta_path), "source.mp4"),
                                    ROOT).replace("\\", "/"),
            "file_size_bytes": dl.get("file_size_bytes"),
            "source_url": dl.get("source_url"), "rights_status": dl.get("rights_status"),
            "rights_reason": dl.get("rights_status_reason"),
            "frame_count": al.get("frame_count"), "fps": al.get("measured_fps"),
            "resolution": al.get("resolution"),
            "alignment": al.get("verdict") or "FRAME_ALIGNMENT_NOT_RUN",
            "alignment_evidence": {k: al.get(k) for k in (
                "time_consistency", "hit_rate_by_offset_frames",
                "hit_rate_borrowed_location_control", "peaks_at_zero",
                "beats_spatial_control") if k in al},
            "acquisition": "DOWNLOADED_THIS_PHASE",
        }
        by_sha[rec["video_sha256"]] = rec
        by_match[rec["match_id"]] = rec

    bf_align = {v["video_id"]: v for v in (load_json(BFMD_ALIGN, {}) or {}).get("videos", [])}
    for v in load_json(VIDEO_REGISTRY, []) or []:
        al = bf_align.get(v["video_id"], {})
        rec = {
            "video_sha256": v["sha256"], "video_id": v["video_id"], "source_dataset": "BFMD",
            "match_id": v["video_id"], "path": v["path"].replace("\\", "/"),
            "file_size_bytes": v.get("bytes"),
            "source_url": "BFMD Badminton_video_list.csv (BWF TV YouTube channel)",
            "rights_status": "LICENSE_BLOCKED",
            "rights_reason": ("BFMD terms: 'non-commercial academic research' only; 'All video "
                              "content belongs to BWF TV' (reports/bfmd_rights_assessment.md)"),
            "frame_count": al.get("frame_count"), "fps": al.get("measured_fps"),
            "resolution": al.get("resolution"),
            "alignment": al.get("verdict") or "FRAME_ALIGNMENT_NOT_RUN",
            "alignment_evidence": {k: al.get(k) for k in (
                "frame_count_matches_annotators", "annotated_frames_count",
                "hit_rate_by_offset_frames", "hit_rate_borrowed_location_control",
                "peaks_at_zero", "beats_spatial_control") if k in al},
            "format": v.get("format_declared_by_directory"),
            "acquisition": "ALREADY_LOCAL",
        }
        if rec["video_sha256"] in by_sha:       # byte-identical to a video already known
            by_sha[rec["video_sha256"]].setdefault("also_known_as", []).append(rec["video_id"])
        else:
            by_sha[rec["video_sha256"]] = rec
        by_bfmd[v["video_id"]] = by_sha[rec["video_sha256"]]
    return by_sha, by_match, by_bfmd


def dedup_registry(by_sha):
    """
    Group every held video by content. Includes the operator-authorised local files, which
    carry no annotations but must be represented, and must be recognised if byte-identical
    to anything else.
    """
    groups = collections.defaultdict(list)
    for sha, rec in by_sha.items():
        groups[sha].append({"video_id": rec["video_id"], "path": rec["path"],
                            "source_dataset": rec["source_dataset"]})
        for alias in rec.get("also_known_as", []):
            groups[sha].append({"video_id": alias, "path": None, "source_dataset": "BFMD"})

    for v in (load_json(FOUR_VIDEO_AUDIT, {}) or {}).get("videos", []):
        if v.get("sha256"):
            groups[v["sha256"]].append({"video_id": v["video_key"],
                                        "path": v.get("absolute_path"),
                                        "source_dataset": "OPERATOR_LOCAL"})

    canonical, duplicates = [], []
    for sha, members in sorted(groups.items()):
        members = sorted(members, key=lambda m: (m["source_dataset"] != "ShuttleSet",
                                                 m["video_id"]))
        canon = members[0]["video_id"]
        canonical.append({"video_sha256": sha, "canonical_video_id": canon,
                          "members": members, "member_count": len(members)})
        for m in members[1:]:
            duplicates.append({"video_id": m["video_id"], "duplicate_of": canon,
                               "video_sha256": sha, "evidence": "SHA256_OF_BYTES"})

    # Near-duplicate screen on metadata. A byte-identical match is caught above; this catches
    # the same match held as two different encodes, which sha256 cannot see.
    near = []
    items = [r for r in by_sha.values() if r.get("frame_count")]
    for i, a in enumerate(items):
        for b in items[i + 1:]:
            if (a["frame_count"] == b["frame_count"] and a.get("fps") == b.get("fps")
                    and a["video_sha256"] != b["video_sha256"]):
                near.append({"a": a["video_id"], "b": b["video_id"],
                             "evidence": "identical frame_count and fps, different bytes",
                             "status": "REVIEW"})

    return {
        "registry_version": "video_dedup_registry/1",
        "identity": "sha256 of the file's bytes. A filename is never an identity.",
        "unique_videos": len(canonical),
        "duplicate_videos": len(duplicates),
        "canonical": canonical,
        "duplicates": duplicates,
        "near_duplicate_candidates": near,
        "near_duplicate_method": ("same frame_count and fps with different bytes - the "
                                  "signature of one match held as two encodes. Perceptual "
                                  "hashing was not run; this screen is the metadata step "
                                  "only."),
    }


# ============================================================ normalisation
class Normaliser:
    def __init__(self, schema):
        self.table = schema["label_normalisation"]
        self.classes = set(schema["stroke_classes"])
        self.forbidden = set(schema["never_a_production_class"])

    def lookup(self, dataset, label):
        for key in ([dataset, "ShuttleSet"] if dataset in ("S2", "ShuttleSet22")
                    else [dataset]):
            entry = self.table.get(key, {}).get(label)
            if entry:
                return entry
        return None

    def normalise(self, dataset, label, row=None):
        """-> (event_type, stroke_class, status, label_attributes, rule_note)"""
        entry = self.lookup(dataset, label)
        if entry is None:
            return ("CONTACT", None, "REVIEW_REQUIRED", {},
                    "label %r is not in the normalisation table; preserved, not mapped"
                    % label)
        event, stroke, status = entry["event"], entry.get("stroke"), entry["status"]
        attrs = dict(entry.get("attributes") or {})

        if status == "EVIDENCE_REQUIRED" and entry.get("evidence_rule") == \
                "LOW_SERVE_BY_LANDING_HEIGHT":
            # S2 names the same measurement `return_height` and documents it 1=over, 2=below
            row = row or {}
            lh = as_int(row.get("landing_height") if row.get("landing_height") not in
                        (None, "") else row.get("return_height"))
            if lh == 2:
                return (event, stroke, "CLASSIFIED", attrs,
                        "short serve accepted as low_serve: landing_height=2, the receiver "
                        "met the shuttle below the net")
            return (event, None, "REVIEW_REQUIRED", attrs,
                    "short serve NOT accepted: landing/return height=%r does not evidence a "
                    "low trajectory" % lh)

        # a guard that the table itself cannot slip a forbidden label through as a class
        if stroke is not None and stroke not in self.classes:
            return (event, None, "REVIEW_REQUIRED", attrs,
                    "table mapped to %r, which is not a production class" % stroke)
        return event, stroke, status, attrs, entry.get("why")


# ============================================================ adapters
def shuttleset_matches(root):
    """match_id -> match.csv row, for a ShuttleSet-layout directory."""
    for candidate in (os.path.join(root, "match.csv"),
                      os.path.join(os.path.dirname(root), "match.csv")):
        if os.path.exists(candidate):
            return {r.get("video") or r.get("name"): r for r in read_csv(candidate)}
    return {}


def adapt_shuttleset(dataset, root, videos_by_match, norm, validated_player_location):
    """ShuttleSet and ShuttleSet22 share one layout; `time` beside `frame_num`."""
    matches = shuttleset_matches(root)
    events = []
    for set_path in sorted(glob.glob(os.path.join(root, "set", "*", "set*.csv"))):
        match_id = os.path.basename(os.path.dirname(set_path))
        set_id = os.path.splitext(os.path.basename(set_path))[0]
        meta = matches.get(match_id, {})
        video = videos_by_match.get(match_id)
        for r in read_csv(set_path):
            frame = as_int(r.get("frame_num"))
            label = r.get("type")
            event, stroke, status, label_attrs, rule = norm.normalise(dataset, label, r)
            verified_loc = bool(video) and validated_player_location.get(
                video["video_sha256"])
            events.append({
                "dataset": dataset, "match_id": match_id, "set_id": set_id,
                "source_row": "%s/%s#rally%s-ball%s" % (match_id, set_id, r.get("rally"),
                                                       r.get("ball_round")),
                "source_file": os.path.relpath(set_path, ROOT).replace("\\", "/"),
                "rally_id": "%s:%s:%s" % (match_id, set_id, r.get("rally")),
                "ball_round": as_int(r.get("ball_round")),
                "contact_frame": frame,
                "timestamp_source": r.get("time"),
                "player_role": r.get("player"),
                "players_in_match": [p for p in (meta.get("winner"), meta.get("loser")) if p],
                "event_type": event, "source_label": label, "stroke_class": stroke,
                "classification_status": status, "normalisation_note": rule,
                "label_attributes": label_attrs,
                "raw": r, "verified_player_location": verified_loc,
                "published_video_reference": meta.get("url") or None,
            })
    return events


def adapt_s2(norm):
    """S2 doubles. start_frame is the hit; players A-D are named in Match.csv."""
    events = []
    matches = {str(as_int(r["id"])).zfill(3): r for r in read_csv(os.path.join(S2, "Match.csv"))}
    for set_path in sorted(glob.glob(os.path.join(S2, "Match *", "label", "set*.csv"))):
        num = os.path.basename(os.path.dirname(os.path.dirname(set_path))).split()[-1]
        meta = matches.get(num, {})
        match_id = meta.get("name") or "S2_Match_" + num
        set_id = os.path.splitext(os.path.basename(set_path))[0]
        names = {"A": meta.get("win_A"), "B": meta.get("win_B"),
                 "C": meta.get("lose_C"), "D": meta.get("lose_D")}
        for r in read_csv(set_path):
            label = r.get("ball_type")
            event, stroke, status, label_attrs, rule = norm.normalise("S2", label, r)
            events.append({
                "dataset": "S2", "match_id": match_id, "set_id": set_id,
                "source_row": "%s/%s#rally%s-ball%s" % (match_id, set_id, r.get("rally"),
                                                       r.get("ball_round")),
                "source_file": os.path.relpath(set_path, ROOT).replace("\\", "/"),
                "rally_id": "%s:%s:%s" % (match_id, set_id, r.get("rally")),
                "ball_round": as_int(r.get("ball_round")),
                "contact_frame": as_int(r.get("start_frame")),
                "timestamp_source": r.get("time"),
                "player_role": r.get("player"),
                "player_name": names.get(r.get("player")),
                "players_in_match": [n for n in names.values() if n],
                "event_type": event, "source_label": label, "stroke_class": stroke,
                "classification_status": status, "normalisation_note": rule,
                "label_attributes": label_attrs, "raw": r,
                "verified_player_location": False,
                "court_corners": [meta.get(k) for k in ("upleft_x", "upleft_y", "upright_x",
                                                        "upright_y", "downright_x",
                                                        "downright_y", "downleft_x",
                                                        "downleft_y")],
                "published_video_reference": None,
            })
    return events


def adapt_bfmd_strokes(norm):
    events = []
    with io.open(UNIFIED, encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            if r.get("dataset") != "BFMD":
                continue
            label = r.get("stroke_label")
            event, stroke, status, label_attrs, rule = norm.normalise("BFMD", label, r)
            events.append({
                "dataset": "BFMD", "match_id": r["video_id"], "set_id": None,
                "source_row": "%s#%s@%s" % (r["video_id"], r.get("rally_id"),
                                            r.get("contact_frame")),
                "source_file": ("dataset/BFMD_data/" + r["source"]) if r.get("source") else None,
                "rally_id": "%s:%s" % (r["video_id"], r.get("rally_id")),
                "ball_round": None,
                "contact_frame": as_int(r.get("contact_frame")),
                "timestamp_source": r.get("timestamp_ms"),
                "player_role": None, "player_name": r.get("player_id"),
                "players_in_match": [],
                "event_type": event, "source_label": label, "stroke_class": stroke,
                "classification_status": status, "normalisation_note": rule,
                "label_attributes": label_attrs, "raw": r,
                "verified_player_location": False, "published_video_reference": None,
                "bfmd_video_id": r["video_id"],
            })
    return events


def adapt_bfmd_timelines(norm, stroke_frames_by_video):
    """
    The event layer. For the 12 singles videos, the timeline 'hit' markers are the SAME
    contacts the stroke annotations describe, so emitting them too would double-count;
    they are checked for coincidence and only the unmatched ones are emitted. The doubles
    videos have no stroke annotations, so their hits are emitted as CONTACT events.
    """
    events, coincidence = [], {}
    for fam in ("shot_type", "hits_doubles"):
        for path in sorted(glob.glob(os.path.join(BFMD, fam, "*.json"))):
            video_id = os.path.splitext(os.path.basename(path))[0]
            doc = load_json(path) or {}
            strokes = stroke_frames_by_video.get(video_id, set())
            hits_total = hits_matched = 0
            for ann in doc.get("annotations") or []:
                for res in ann.get("result") or []:
                    v = res.get("value") or {}
                    for label in v.get("timelinelabels") or []:
                        entry = norm.lookup("BFMD_timeline", label)
                        if not entry:
                            continue     # replay / hawk-eye / intervals are not events
                        for rng in v.get("ranges") or []:
                            start, end = as_int(rng.get("start")), as_int(rng.get("end"))
                            if entry["event"] == "RALLY":
                                for et, fr in (("RALLY_START", start), ("RALLY_END", end)):
                                    events.append(_timeline_event(video_id, fam, et, label,
                                                                  fr, entry, path))
                                continue
                            if entry["event"] == "CONTACT":
                                hits_total += 1
                                if start in strokes:
                                    hits_matched += 1
                                    continue   # already represented by a stroke annotation
                            events.append(_timeline_event(video_id, fam, entry["event"],
                                                          label, start, entry, path))
            coincidence[video_id] = {"family": fam, "timeline_hits": hits_total,
                                     "coincide_with_stroke_annotation": hits_matched}
    return events, coincidence


def _timeline_event(video_id, fam, event_type, label, frame, entry, path):
    return {
        "dataset": "BFMD", "match_id": video_id, "set_id": None,
        "source_row": "%s#%s:%s@%s" % (video_id, fam, label, frame),
        "source_file": os.path.relpath(path, ROOT).replace("\\", "/"),
        "rally_id": None, "ball_round": None, "contact_frame": frame,
        "timestamp_source": None, "player_role": None, "player_name": None,
        "players_in_match": [], "event_type": event_type, "source_label": label,
        "stroke_class": None, "classification_status": entry["status"],
        "normalisation_note": entry.get("why"), "label_attributes": {}, "raw": {},
        "verified_player_location": False, "published_video_reference": None,
        "bfmd_video_id": video_id,
    }


def adapt_badmintondb(videos_by_match, norm):
    """
    BadmintonDB times strokes in SECONDS, so a frame is only defined against a held video:
    frame = round(StrokeBegin * measured_fps). With no video there is no frame, and none is
    invented. Hand is a '-Bh' suffix, stripped into the attribute before the label is looked
    up, so it can never become part of a class.
    """
    events = []
    for path in sorted(glob.glob(os.path.join(BDB_JSON, "*.json"))):
        stem = os.path.splitext(os.path.basename(path))[0]
        match_id = stem.rsplit("-1080p", 1)[0]
        doc = load_json(path) or {}
        video = videos_by_match.get(match_id)
        fps = video.get("fps") if video else None
        for point_id, point in doc.items():
            info = point.get("PointInfo") or {}
            for s in info.get("Rally") or []:
                raw_label = s.get("StrokeType")
                label = "None" if raw_label is None else str(raw_label)
                hand = None
                if label.endswith("-Bh"):
                    label, hand = label[:-3], "BACKHAND"
                event, stroke, status, label_attrs, rule = norm.normalise("BadmintonDB", label)
                t = s.get("StrokeBegin")
                frame = (int(round(float(t) * fps)) if (fps and isinstance(t, (int, float)))
                         else None)
                cam = s.get("Camera")
                player = s.get("Player")
                events.append({
                    "dataset": "BadmintonDB", "match_id": match_id, "set_id": None,
                    "source_row": "%s#%s-stroke%s" % (match_id, point_id, s.get("StrokeNum")),
                    "source_file": os.path.relpath(path, ROOT).replace("\\", "/"),
                    "rally_id": "%s:%s" % (match_id, point_id),
                    "ball_round": s.get("StrokeNum"),
                    "contact_frame": frame,
                    "timestamp_source": t,
                    "player_role": player,
                    "player_name": None,
                    "players_in_match": ["Anthony Sinisuka GINTING", "Kento MOMOTA"],
                    "event_type": event, "source_label": raw_label, "stroke_class": stroke,
                    "classification_status": status, "normalisation_note": rule,
                    "label_attributes": dict(label_attrs, **({"hand": hand} if hand else {})),
                    "raw": {"camera": cam if isinstance(cam, str) else "SWITCHED",
                            "hand": hand or "FOREHAND_OR_UNMARKED"},
                    "verified_player_location": False,
                    "published_video_reference": video.get("source_url") if video else None,
                    "camera_not_normal": not (cam == "normal"),
                    # ONLY when the source gives a time but the fps is not yet measured. A
                    # stroke with no StrokeBegin at all can never have a frame; it falls
                    # through to INVALID_WINDOW, which is the true reason, rather than
                    # UNVERIFIED, which would imply a measurement still pending.
                    "badmintondb_time_only": (frame is None
                                              and isinstance(t, (int, float))),
                })
    return events


# ============================================================ attributes
def attributes_for(e, video):
    """
    Layer C. Every attribute carries an evidence state. Nothing is imputed.
    """
    ds, r = e["dataset"], e["raw"]
    la = e["label_attributes"]
    out = {}

    def from_col(col, name, transform=None):
        if ds not in ("ShuttleSet", "ShuttleSet22", "S2"):
            return unavailable("%s provides no %s" % (ds, name))
        if col not in r:
            return unavailable("%s has no %s column" % (ds, col))
        raw = r.get(col)
        if raw in (None, ""):
            return attr(None, MISSING, "%s.%s is empty for this row" % (ds, col))
        return attr(transform(raw) if transform else raw, NOT_VALIDATED,
                    "%s.%s (source annotation, not checked against the video)" % (ds, col))

    # hand: annotation only, and restricted - see stroke_attribute_schema.hand_restriction
    if ds == "BadmintonDB":
        out["hand"] = attr("BACKHAND" if la.get("hand") == "BACKHAND" else "FOREHAND",
                           NOT_VALIDATED,
                           "BadmintonDB '-Bh' suffix (absent = forehand by the dataset's "
                           "convention); NOT_RELIABLE_LEFT_RIGHT restriction applies")
    elif ds in ("ShuttleSet", "ShuttleSet22", "S2") and "backhand" in r:
        b = r.get("backhand")
        out["hand"] = (attr(None, MISSING, "%s.backhand is empty" % ds) if b in ("", None)
                       else attr("BACKHAND" if as_int(b) == 1 else "FOREHAND", NOT_VALIDATED,
                                 "%s.backhand annotation; NOT_RELIABLE_LEFT_RIGHT restriction "
                                 "in shot_features.py applies" % ds))
    else:
        out["hand"] = unavailable("%s has no forehand/backhand field" % ds)
    out["around_head"] = (from_col("aroundhead", "around-the-head")
                          if ds != "S2" else unavailable("S2 has no aroundhead column"))

    out["contact_height"] = from_col("hit_height", "contact height")
    if out["contact_height"]["evidence"] == NOT_VALIDATED:
        out["contact_height"]["source"] += "; field is UNDOCUMENTED in the ShuttleSet README"

    hx, hy = as_float(r.get("hit_x")), as_float(r.get("hit_y"))
    out["contact_position"] = (attr([hx, hy], NOT_VALIDATED, "%s hit_x/hit_y (pixels)" % ds)
                               if hx is not None and hy is not None else
                               (attr(None, MISSING, "%s hit_x/hit_y empty" % ds)
                                if ds in ("ShuttleSet", "ShuttleSet22", "S2")
                                else unavailable("%s has no hit position" % ds)))

    px, py = as_float(r.get("player_location_x")), as_float(r.get("player_location_y"))
    if px is not None and py is not None:
        # MEASURED only where the alignment test verified this exact field on this video
        state = MEASURED if e.get("verified_player_location") else NOT_VALIDATED
        out["player_position"] = attr([px, py], state,
                                      "ShuttleSet player_location (pixels)%s"
                                      % ("; verified by the detector alignment test"
                                         if state == MEASURED else ""))
    elif ds == "S2" and as_float(r.get("player_A_x")) is not None:
        out["player_position"] = attr(None, AMBIGUOUS,
                                      "S2 gives all four players' positions but the hitter's "
                                      "own column depends on `player`; not resolved here")
    else:
        out["player_position"] = (attr(None, MISSING, "%s location empty" % ds)
                                  if ds in ("ShuttleSet", "ShuttleSet22")
                                  else unavailable("%s has no player position" % ds))

    ox, oy = as_float(r.get("opponent_location_x")), as_float(r.get("opponent_location_y"))
    out["opponent_position"] = (attr([ox, oy], NOT_VALIDATED, "ShuttleSet opponent_location")
                                if ox is not None and oy is not None else
                                unavailable("%s has no opponent position" % ds)
                                if ds not in ("ShuttleSet", "ShuttleSet22") else
                                attr(None, MISSING, "opponent location empty"))

    out["landing_zone"] = from_col("landing_area", "landing zone")
    out["landing_height"] = from_col("landing_height", "landing height")

    # speed and trajectory: no source annotates them
    out["shuttle_speed"] = unavailable("no source annotates shuttle speed; measurable from "
                                       "video by shuttle tracking, not yet run")
    direction = la.get("shuttle_direction")
    out["shuttle_direction"] = (attr(direction, NOT_VALIDATED,
                                     "implied by the source label %r" % e["source_label"])
                                if direction else unavailable("not annotated"))

    cp = la.get("court_position")
    out["court_position"] = (attr(cp, NOT_VALIDATED, "implied by the source label")
                             if cp else unavailable("not annotated"))

    if la.get("rally_phase"):
        out["rally_phase"] = attr(la["rally_phase"], NOT_VALIDATED,
                                  "implied by the source label")
    elif e.get("ball_round") is not None:
        br = e["ball_round"]
        out["rally_phase"] = attr("SERVE" if br == 1 else "RETURN" if br == 2 else "RALLY",
                                  MEASURED, "derived from ball_round=%d" % br)
    else:
        out["rally_phase"] = unavailable("%s gives no stroke position in the rally" % ds)

    ad = la.get("attack_defence_state")
    out["attack_defence_state"] = (attr(ad, NOT_VALIDATED, "implied by the source label")
                                   if ad else unavailable("not annotated"))

    out["serve_court"] = (unavailable("no source annotates the service court")
                          if e["event_type"] == "SERVE" else
                          attr(None, UNAVAILABLE, "not a serve"))

    corners = e.get("court_corners")
    if corners and all(c not in (None, "") for c in corners):
        out["court_geometry"] = attr([as_float(c) for c in corners], NOT_VALIDATED,
                                     "S2 court-corner pixel coordinates per match")
    elif ds == "BFMD":
        out["court_geometry"] = attr(None, NOT_VALIDATED,
                                     "BFMD ships court / court_perframe annotation families; "
                                     "not joined per event here")
    else:
        out["court_geometry"] = unavailable("%s provides no court geometry" % ds)

    out["pose"] = (attr(None, NOT_VALIDATED, "BFMD ships a pose annotation family; not "
                                             "joined per event here")
                   if ds == "BFMD" else
                   unavailable("%s ships no pose; derivable from video by the pose stage"
                               % ds))
    out["racket"] = unavailable("no source annotates the racket, and the production "
                                "representation excludes it (RACKET_STATUS)")
    return out


# ============================================================ assembly
def build():
    schema = load_json(SCHEMA)
    norm = Normaliser(schema)
    by_sha, by_match, by_bfmd = video_identity()
    registry = dedup_registry(by_sha)

    validated_loc = {sha: (v.get("alignment") == PASS) for sha, v in by_sha.items()
                     if v["source_dataset"] == "ShuttleSet"}

    ss = adapt_shuttleset("ShuttleSet", SS_MAIN, by_match, norm, validated_loc)
    # ShuttleSet22 publishes no video reference. Its eight matches that are content-identical
    # to ShuttleSet matches ARE the same video, so they inherit its identity; the other 50
    # stay without one rather than being matched to a video by title.
    ss22 = adapt_shuttleset("ShuttleSet22", SS22, by_match, norm, validated_loc)
    s2 = adapt_s2(norm)
    bdb = adapt_badmintondb(by_match, norm)
    bf = adapt_bfmd_strokes(norm)
    stroke_frames = collections.defaultdict(set)
    for e in bf:
        if e["contact_frame"] is not None:
            stroke_frames[e["bfmd_video_id"]].add(e["contact_frame"])
    bf_tl, coincidence = adapt_bfmd_timelines(norm, stroke_frames)

    # BFMD rows name only their own hitter; the match's players are every name on the video.
    # Without this, BFMD contributed no players to the overlap check, and player independence
    # read True for want of anything to compare.
    bfmd_players = collections.defaultdict(set)
    for e in bf:
        if e.get("player_name"):
            bfmd_players[e["bfmd_video_id"]].add(e["player_name"])
    for e in bf + bf_tl:
        e["players_in_match"] = sorted(bfmd_players.get(e["bfmd_video_id"], set()))

    raw_events = ss + ss22 + s2 + bdb + bf + bf_tl
    counts_raw = collections.Counter(e["dataset"] for e in raw_events)
    collisions = frame_collisions(raw_events)

    # ---------------------------------------------------- per-event resolution
    records, rejected = [], collections.Counter()
    by_identity = {}
    for e in raw_events:
        video = (by_bfmd.get(e.get("bfmd_video_id")) if e["dataset"] == "BFMD"
                 else by_match.get(e["match_id"]) if e["dataset"] in ("ShuttleSet",
                                                                      "ShuttleSet22",
                                                                      "BadmintonDB")
                 else None)
        sha = video["video_sha256"] if video else None

        # player identity
        if e["dataset"] in ("ShuttleSet", "ShuttleSet22", "BadmintonDB"):
            player = ("%s:%s" % (e["match_id"], e["player_role"])
                      if e.get("player_role") else IDENTITY_UNVERIFIED)
        elif e.get("player_name"):
            player = e["player_name"]
        else:
            player = IDENTITY_UNVERIFIED

        c = e["contact_frame"]
        reasons = []

        # ---- window
        if c is None and e.get("badmintondb_time_only"):
            # not an invalid window: a seconds-timed stroke has no frame until its video's
            # fps is measured. Calling it INVALID_WINDOW would misstate why it is held back.
            window = (None, None)
            wstat = "UNVERIFIED" if video else "MISSING_SOURCE_VIDEO"
        elif c is None:
            window, wstat = (None, None), "INVALID_WINDOW"
            reasons.append("INVALID_WINDOW: no contact frame")
        else:
            window = (c - PRE, c + POST)
            if not video:
                wstat = "MISSING_SOURCE_VIDEO"
                reasons.append("MISSING_SOURCE_VIDEO: no held video, so the window cannot "
                               "be decoded or bounds-checked")
            elif not video.get("frame_count"):
                wstat = "UNVERIFIED"
                reasons.append("frame count not yet measured for this video")
            elif window[0] < 0 or window[1] >= video["frame_count"]:
                wstat = "INVALID_WINDOW"
                reasons.append("INVALID_WINDOW: [%d,%d] outside the video's %d frames"
                               % (window[0], window[1], video["frame_count"]))
            else:
                wstat = "VALID"
        if window[0] is not None and window[1] - window[0] + 1 != WINDOW:
            wstat = "INVALID_WINDOW"
            reasons.append("INVALID_WINDOW: span is not 31")

        # ---- alignment
        align = video["alignment"] if video else "NO_VIDEO"
        if video and align != PASS:
            reasons.append("FRAME_ALIGNMENT not PASS (%s)" % align)

        # ---- class
        status = e["classification_status"]
        if e["event_type"] in ("CONTACT", "SERVE") and status != "CLASSIFIED":
            if status in ("REVIEW_REQUIRED", "MANUAL_REQUIRED", "INSUFFICIENT_EVIDENCE"):
                reasons.append(status)

        if player == IDENTITY_UNVERIFIED:
            reasons.append(IDENTITY_UNVERIFIED)
        if e.get("camera_not_normal"):
            reasons.append("INSUFFICIENT_EVIDENCE: the broadcast cut to another camera during "
                           "this stroke, so its window does not show the court view")
        if e.get("badmintondb_time_only"):
            reasons.append("MISSING_SOURCE_VIDEO: BadmintonDB times strokes in seconds; with "
                           "no measured fps there is no frame, and none is invented")

        # ---- source frame defect
        shared = collisions.get((e["dataset"], e["match_id"], e.get("set_id"), c))
        if shared:
            reasons.append("INSUFFICIENT_EVIDENCE: contact frame shared by %d distinct "
                           "strokes in one rally; the source frame is not trustworthy" % shared)
            wstat = "SOURCE_FRAME_DEFECT"

        # ---- identity and event dedup
        identity = ((sha, c, player) if sha else
                    ("NOVIDEO", e["dataset"] if e["dataset"] != "ShuttleSet22"
                     else "ShuttleSet", e["match_id"], e.get("set_id"), c, player))
        if shared:
            # keep each colliding stroke as its own record; the rally position is what
            # tells them apart, and a cross-copy duplicate still collides on it
            identity = tuple(identity) + ("FRAME_DEFECT", e.get("rally_id"),
                                          e.get("ball_round"))
        if c is None:
            # NEVER form an identity from null fields. With no frame, (match, None, player)
            # is one key per player per match, and it merged 9,700 distinct BadmintonDB
            # strokes into a handful of records - the same identity collapse that once hashed
            # 4,785 Roboflow rows to a single id. With no frame, the stroke's position in its
            # rally is what identifies it; an exact repeated source row still collides.
            family = "ShuttleSet" if e["dataset"] == "ShuttleSet22" else e["dataset"]
            identity = ("NOFRAME", family, e["match_id"], e.get("rally_id"),
                        e.get("ball_round"), player, e["event_type"],
                        None if e.get("ball_round") is not None else e["source_row"])
        ident_key = digest(list(identity) + [e["event_type"]])
        source_ref = {"dataset": e["dataset"], "source_row": e["source_row"],
                      "source_file": e["source_file"], "source_label": e["source_label"]}
        if ident_key in by_identity:
            prior = by_identity[ident_key]
            prior["provenance"]["sources"].append(source_ref)
            prior["provenance"]["duplicate_sources"] += 1
            rejected["DUPLICATE_EVENT"] += 1
            # a genuine label conflict inside one identity is recorded, not resolved
            if (prior["source_label"] != e["source_label"]
                    and e["event_type"] in ("CONTACT", "SERVE")):
                prior["provenance"].setdefault("label_conflicts", []).append(
                    e["source_label"])
            continue

        technically_ready = (
            e["event_type"] in ("CONTACT", "SERVE") and status == "CLASSIFIED"
            and wstat == "VALID" and align == PASS and player != IDENTITY_UNVERIFIED
            and not e.get("camera_not_normal"))
        rights = video["rights_status"] if video else "NOT_APPLICABLE_NO_VIDEO"

        rec = {
            "event_id": "evt_" + ident_key[:24],
            "video_sha256": sha,
            "video_id": video["video_id"] if video else None,
            "dataset": e["dataset"],
            "session_id": UNAVAILABLE,
            "match_id": e["match_id"],
            "event_type": e["event_type"],
            "source_label": e["source_label"],
            "stroke_class": e["stroke_class"],
            "classification_status": status,
            "normalisation_note": e["normalisation_note"],
            "contact_frame": c,
            "timestamp_seconds": (round(c / video["fps"], 3)
                                  if (c is not None and video and video.get("fps")) else None),
            "timestamp_source": e["timestamp_source"],
            "window_start": window[0], "window_end": window[1], "window_frames": WINDOW,
            "window_status": wstat,
            "player_id": player,
            "players_in_match": sorted({norm_name(p) for p in (e.get("players_in_match")
                                                                or []) if p}),
            "rally_id": e.get("rally_id"),
            "attributes": attributes_for(e, video),
            "measurement_sources": {
                "contact_frame": "%s annotation" % e["dataset"],
                "window": ("bounds-checked against the measured frame count"
                           if wstat == "VALID" else wstat),
                "alignment": align,
            },
            "provenance": {
                "sources": [source_ref],
                "duplicate_sources": 0,
                "video": ({k: video.get(k) for k in ("video_id", "path", "source_url",
                                                     "acquisition", "alignment")}
                          if video else None),
                "published_video_reference": e.get("published_video_reference"),
            },
            "rights_reference": {
                "registry": "config/stroke_video_rights_registry.json",
                "rights_status": rights,
                "reason": (video.get("rights_reason") if video else
                           "no video held; annotation-only record"),
            },
            "license_status_at_annotation": rights,
            "technically_ready": technically_ready,
            "production_eligible": False,
            "not_production_eligible_because": (
                ["RIGHTS: %s" % rights] + reasons if technically_ready or reasons
                else ["RIGHTS: %s" % rights]),
        }
        if e["event_type"] not in ("CONTACT", "SERVE"):
            rec["stroke_class"] = None
        by_identity[ident_key] = rec
        records.append(rec)

    # ---------------------------------------------------- leakage-safe split
    split = make_split(records)
    for rec in records:
        rec["split"] = split["assignment"].get(rec["video_sha256"]) if rec[
            "technically_ready"] else None
        body = {k: v for k, v in rec.items() if k != "record_digest"}
        rec["record_digest"] = digest(body)

    return {"records": records, "registry": registry, "split": split,
            "counts_raw": dict(counts_raw), "rejected": dict(rejected),
            "coincidence": coincidence, "by_sha": by_sha}


UNIFIED_SPLITS = os.path.join(ROOT, "badminton_dataset", "unified", "splits")
PARTITIONS = ("train", "val", "test", "unseen_video_test")


def existing_split():
    """
    The project's authoritative video-level split, as src/stroke/temporal_dataset.py reads
    it. Keyed (dataset, id). Its own docstring: 'Constructing a new split would be a second
    opinion about which videos are held out, and the unseen-video test would stop meaning
    anything.'
    """
    out = {}
    for part in PARTITIONS:
        path = os.path.join(UNIFIED_SPLITS, part + ".txt")
        if not os.path.exists(path):
            continue
        with io.open(path, encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    ds, ident = line.rstrip("\n").split("\t", 1)
                    out[(ds, ident)] = part
    return out


def make_split(records):
    """
    Group by video_sha256, so no two windows from one video can land on different sides.

    INHERITS FIRST. The first version of this function ignored badminton_dataset/unified/
    splits and hashed every video afresh. It disagreed with the authoritative split on 5 of
    12 BFMD videos - and put the designated unseen_video_test video into TRAIN, which would
    have silently invalidated the unseen-video evaluation. Now:

      1. a video the existing split already assigns keeps that assignment, including
         unseen_video_test, which stays its own held-out partition
      2. a ShuttleSet download that is the SAME video as a listed ShuttleSet22 match
         inherits that match's assignment (the two copies are one video)
      3. only videos the existing split has never seen are assigned here - deterministically,
         by keyed hash, greedily toward 70/15/15, and never into unseen_video_test
    """
    authoritative = existing_split()
    ready = [r for r in records if r["technically_ready"]]
    groups = collections.defaultdict(list)
    for r in ready:
        groups[r["video_sha256"]].append(r)

    assignment, inherited = {}, {}
    for sha, rs in groups.items():
        r = rs[0]
        keys = [(r["dataset"], r["match_id"])]
        if r["dataset"] == "ShuttleSet":
            keys.append(("ShuttleSet22", r["match_id"]))
        for k in keys:
            if k in authoritative:
                assignment[sha] = authoritative[k]
                inherited[sha] = "%s:%s" % k
                break

    new = [sha for sha in groups if sha not in assignment]
    order = sorted(new, key=lambda s: hashlib.sha256((SPLIT_SEED + s).encode()).hexdigest())
    total = sum(len(groups[s]) for s in groups)
    filled = collections.Counter()
    for sha in assignment:
        filled[assignment[sha]] += len(groups[sha])
    targets = dict(SPLIT_TARGET)
    for sha in order:
        name = min(targets, key=lambda n: filled[n] / (targets[n] * total) if total else 0)
        assignment[sha] = name
        filled[name] += len(groups[sha])

    players = {n: set() for n in PARTITIONS}
    matches = {n: set() for n in PARTITIONS}
    for sha, name in assignment.items():
        for r in groups[sha]:
            players[name].update(r["players_in_match"])
            matches[name].add(r["match_id"])
    shared = {}
    for i, a in enumerate(PARTITIONS):
        for b in PARTITIONS[i + 1:]:
            shared["%s&%s" % (a, b)] = sorted(players[a] & players[b])
    per_sha = collections.defaultdict(set)
    for sha, name in assignment.items():
        per_sha[sha].add(name)
    video_overlap = [sha for sha, parts in per_sha.items() if len(parts) > 1]
    return {
        "unit": "video_sha256",
        "authority": "badminton_dataset/unified/splits (inherited), new videos assigned here",
        "inherited_videos": len(inherited),
        "newly_assigned_videos": len(new),
        "inherited_from": inherited,
        "unit_note": ("every window from one video stays in one split. The 8 ShuttleSet / "
                      "ShuttleSet22 duplicate matches share one sha256 AND inherit the "
                      "ShuttleSet22 assignment, so both copies travel together."),
        "algorithm": ("inherit the authoritative split; assign unseen videos by keyed-hash "
                      "ordering, greedy toward 70/15/15; never into unseen_video_test"),
        "assignment": assignment,
        "events": {n: filled.get(n, 0) for n in PARTITIONS},
        "videos": {n: sum(1 for s in assignment.values() if s == n) for n in PARTITIONS},
        "players": {n: sorted(players[n]) for n in PARTITIONS},
        "matches": {n: len(matches[n]) for n in PARTITIONS},
        "shared_players": shared,
        "player_independent": all(not v for v in shared.values()),
        "video_overlap": video_overlap,
        "video_independent": not video_overlap,
    }


def main():
    out = build()
    recs = out["records"]
    os.makedirs(os.path.dirname(MANIFEST), exist_ok=True)
    with io.open(MANIFEST, "w", encoding="utf-8", newline="\n") as fh:
        for r in recs:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    io.open(DEDUP_REGISTRY, "w", encoding="utf-8").write(
        json.dumps(out["registry"], ensure_ascii=False, indent=1))

    ev = collections.Counter(r["event_type"] for r in recs)
    cls = collections.Counter(r["stroke_class"] for r in recs if r["stroke_class"])
    ready_cls = collections.Counter(r["stroke_class"] for r in recs if r["technically_ready"])
    status = collections.Counter(r["classification_status"] for r in recs)
    wstat = collections.Counter(r["window_status"] for r in recs)
    by_ds = collections.Counter(r["dataset"] for r in recs)
    src_labels = collections.Counter((r["dataset"], r["source_label"]) for r in recs)
    summary = {
        "raw_events_by_dataset": out["counts_raw"],
        "raw_events": sum(out["counts_raw"].values()),
        "deduplicated_events": len(recs),
        "duplicates_merged": out["rejected"].get("DUPLICATE_EVENT", 0),
        "events_by_dataset": dict(by_ds),
        "event_types": dict(ev),
        "classification_status": dict(status),
        "stroke_class_all": dict(cls),
        "stroke_class_technically_ready": dict(ready_cls),
        "window_status": dict(wstat),
        "technically_ready": sum(1 for r in recs if r["technically_ready"]),
        "production_eligible": sum(1 for r in recs if r["production_eligible"]),
        "source_labels": {"%s|%s" % k: v for k, v in src_labels.most_common()},
        "bfmd_hit_coincidence": out["coincidence"],
        "split": {k: v for k, v in out["split"].items() if k != "assignment"},
        "video_registry": {k: out["registry"][k] for k in ("unique_videos",
                                                           "duplicate_videos")},
        "duplicates": out["registry"]["duplicates"],
    }
    io.open(SUMMARY, "w", encoding="utf-8").write(json.dumps(summary, ensure_ascii=False,
                                                             indent=1))
    print("raw events           :", summary["raw_events"], summary["raw_events_by_dataset"])
    print("deduplicated events  :", summary["deduplicated_events"],
          "(merged %d)" % summary["duplicates_merged"])
    print("event types          :", summary["event_types"])
    print("classification       :", summary["classification_status"])
    print("window status        :", summary["window_status"])
    print("technically ready    :", summary["technically_ready"], dict(ready_cls))
    print("production eligible  :", summary["production_eligible"])
    print("unique/dup videos    :", summary["video_registry"])
    print("split events         :", summary["split"]["events"])
    print("player independent   :", summary["split"]["player_independent"])
    print("wrote", os.path.relpath(MANIFEST, ROOT))
    return out


if __name__ == "__main__":
    main()

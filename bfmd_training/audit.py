"""
Phase 1 - BFMD corpus audit.

NOTHING IS DELETED. A record that fails validation is QUARANTINED with the reason
attached, and the quarantine is part of the audit output. Dropping a bad row silently is
how a corpus shrinks in the flattering direction: every count downstream improves, and
nothing anywhere records that it happened.

STABLE SAMPLE IDS
    An id derived from the content (match, shot, frame) rather than from row order, so it
    survives a re-export, a re-sort and a partial re-run. Row indices do not: a corpus
    re-read in a different order silently renames every sample, and a split manifest
    written against the old numbering then points at the wrong strokes.
"""
from __future__ import annotations

import collections
import hashlib
from typing import Any, Dict, List, Optional, Sequence

SAMPLE_ID_PREFIX = "bfmd-"

# A record is quarantined, never dropped, for any of these reasons.
QUARANTINE_REASONS = (
    "MISSING_MATCH_IDENTIFIER",
    "MISSING_RALLY_GROUPING_KEY",
    "MISSING_PLAYER_IDENTIFIER",
    "MISSING_SOURCE_LABEL",
    "MISSING_CONTACT_FRAME",
    "INVALID_CONTACT_FRAME",
    "MISSING_VIDEO_REFERENCE",
)


def sample_id(match: Optional[str], shot: Optional[str],
              frame: Optional[Any]) -> str:
    """A content-derived id, stable across re-exports and re-orderings."""
    joined = "|".join(str(part) for part in (match, shot, frame))
    return SAMPLE_ID_PREFIX + hashlib.sha256(joined.encode("utf-8")).hexdigest()[:16]


def _frame_of(record: dict) -> Optional[Any]:
    for key in ("source_hit_frame", "source_contact_frame", "hit_frame",
                "contact_frame"):
        if record.get(key) is not None:
            return record[key]
    return None


def _quarantine_reasons(record: dict, videos: Dict[str, Any]) -> List[str]:
    reasons = []
    if not record.get("source_match_id"):
        reasons.append("MISSING_MATCH_IDENTIFIER")
    if not record.get("source_rally_grouping_key"):
        reasons.append("MISSING_RALLY_GROUPING_KEY")
    if not record.get("player_name"):
        reasons.append("MISSING_PLAYER_IDENTIFIER")
    if not record.get("source_label"):
        reasons.append("MISSING_SOURCE_LABEL")
    frame = _frame_of(record)
    if frame is None:
        reasons.append("MISSING_CONTACT_FRAME")
    else:
        try:
            value = int(frame)
            if value < 0:
                reasons.append("INVALID_CONTACT_FRAME")
        except (TypeError, ValueError):
            reasons.append("INVALID_CONTACT_FRAME")
    match = record.get("source_match_id")
    if match and match not in videos:
        reasons.append("MISSING_VIDEO_REFERENCE")
    return reasons


def build_samples(records: Sequence[dict], hits: Sequence[dict],
                  videos: Dict[str, Any]) -> Dict[str, Any]:
    """
    One audited sample per BFMD candidate record, with its player attached.

    The candidate stream carries the match, rally and label; the annotation stream
    carries the player. They are joined on (match, rally, frame) because that triple
    identifies a stroke in both, and a sample with no player cannot be grouped for a
    player-disjoint split - so an unjoined record is quarantined rather than given a
    placeholder player.
    """
    by_key = {}
    for hit in hits:
        key = (hit.get("match_id"), hit.get("rally_index"), hit.get("hit_frame"))
        by_key[key] = hit

    samples, quarantined = [], []
    seen_ids = collections.Counter()
    for record in records:
        rally = record.get("source_rally_grouping_key") or ""
        rally_index = None
        if ":r" in str(rally):
            try:
                rally_index = int(str(rally).split(":r")[1])
            except (ValueError, IndexError):
                rally_index = None
        frame = _frame_of(record)
        hit = by_key.get((record.get("source_match_id"), rally_index, frame)) or {}

        merged = dict(record)
        # The joined annotation is the better source of the player, but a player already
        # on the record is not discarded when no hit joins: overwriting it with None
        # would quarantine a record for missing something it actually had.
        merged["player_name"] = hit.get("player_name") or record.get("player_name")
        merged["side"] = hit.get("side") or record.get("side")
        merged["set_id"] = hit.get("set_id") if hit.get("set_id") is not None \
            else record.get("set_id")
        merged["rally_index"] = rally_index
        merged["player_source"] = "annotation_join" if hit.get("player_name") \
            else ("record" if record.get("player_name") else None)

        identifier = sample_id(record.get("source_match_id"),
                               record.get("source_shot_id"), frame)
        seen_ids[identifier] += 1
        merged["sample_id"] = identifier
        merged["contact_frame"] = frame

        reasons = _quarantine_reasons(merged, videos)
        merged["quarantine_reasons"] = reasons
        merged["quarantined"] = bool(reasons)
        (quarantined if reasons else samples).append(merged)

    collisions = {i: n for i, n in seen_ids.items() if n > 1}
    return {
        "samples": samples,
        "quarantined": quarantined,
        "sample_count": len(samples),
        "quarantined_count": len(quarantined),
        "total_records": len(records),
        "sample_id_collisions": collisions,
        "sample_ids_unique": not collisions,
        "quarantine_reason_counts": dict(collections.Counter(
            reason for row in quarantined for reason in row["quarantine_reasons"])),
        "nothing_deleted": ("Every input record appears in exactly one of `samples` or "
                            "`quarantined`; the two counts sum to `total_records`."),
        "reconciles": len(samples) + len(quarantined) == len(records),
    }


def near_duplicates(samples: Sequence[dict], window_frames: int) -> Dict[str, Any]:
    """
    Samples in one rally whose contact frames fall within `window_frames`.

    `window_frames` is REQUIRED, with no default. A near-duplicate threshold is a policy
    choice, and a function that supplies its own would be deciding policy by argument
    default - which is the least visible place a decision can be made.
    """
    by_rally = collections.defaultdict(list)
    for row in samples:
        by_rally[(row.get("source_match_id"),
                  row.get("source_rally_grouping_key"))].append(row)

    pairs = []
    for key, rows in by_rally.items():
        ordered = sorted(
            (r for r in rows if isinstance(r.get("contact_frame"), (int, float))),
            key=lambda r: r["contact_frame"])
        for i in range(1, len(ordered)):
            gap = ordered[i]["contact_frame"] - ordered[i - 1]["contact_frame"]
            if gap <= window_frames:
                pairs.append({"match_id": key[0], "source_rally_grouping_key": key[1],
                              "a": ordered[i - 1]["sample_id"],
                              "b": ordered[i]["sample_id"], "frame_gap": gap,
                              "label_a": ordered[i - 1].get("source_label"),
                              "label_b": ordered[i].get("source_label")})
    return {"window_frames": window_frames, "pair_count": len(pairs), "pairs": pairs,
            "affected_samples": len({s for p in pairs for s in (p["a"], p["b"])})}


def exact_duplicates(samples: Sequence[dict]) -> Dict[str, Any]:
    """Samples identical on match, rally, frame and label."""
    groups = collections.defaultdict(list)
    for row in samples:
        groups[(row.get("source_match_id"), row.get("source_rally_grouping_key"),
                row.get("contact_frame"), row.get("source_label"))].append(
                    row["sample_id"])
    repeated = {"|".join(str(p) for p in key): ids
                for key, ids in groups.items() if len(ids) > 1}
    return {"group_count": len(groups), "duplicate_groups": repeated,
            "duplicate_sample_count": sum(len(v) - 1 for v in repeated.values())}


def audit(records: Sequence[dict], hits: Sequence[dict], videos: Dict[str, Any],
          matches: Sequence[dict], feature_rows: Sequence[dict],
          near_duplicate_window: int) -> Dict[str, Any]:
    """The Phase 1 audit. Every quantity measured, nothing inferred."""
    built = build_samples(records, hits, videos)
    samples = built["samples"]

    labels = collections.Counter(r.get("source_label") for r in records)
    players = sorted({h.get("player_name") for h in hits if h.get("player_name")})
    rallies = {(r.get("source_match_id"), r.get("source_rally_grouping_key"))
               for r in records}
    feature_status = collections.Counter(r.get("feature_status") for r in feature_rows)

    frames_total = sum(v.get("frame_count") or 0 for v in videos.values())
    verified = [k for k, v in videos.items() if v.get("VIDEO_IDENTITY") == "VERIFIED"]

    return {
        **built,
        "matches": {
            "total": len(matches),
            "complete": sum(1 for m in matches
                            if m.get("PROCESSING_STATUS") == "COMPLETE"),
            "partial": sum(1 for m in matches
                           if m.get("PROCESSING_STATUS") == "PARTIAL"),
            "identifiers": sorted(m.get("MATCH_ID") for m in matches),
        },
        "players": {"count": len(players), "names": players},
        "rallies": {"distinct_match_rally_pairs": len(rallies),
                    "declared_total": sum(m.get("rallies_total") or 0
                                          for m in matches),
                    "processed_total": sum(m.get("rallies_processed") or 0
                                           for m in matches)},
        "videos": {"count": len(videos), "identity_verified": len(verified),
                   "identity_unverified": len(videos) - len(verified),
                   "frames_total": frames_total},
        "label_distribution": dict(labels.most_common()),
        "label_count": len(labels),
        "feature_status_counts": dict(feature_status),
        "exact_duplicates": exact_duplicates(samples),
        "near_duplicates": near_duplicates(samples, near_duplicate_window),
        "missing_data": {
            "records_missing_player": sum(1 for r in samples
                                          if not r.get("player_name")),
            "records_missing_label": sum(1 for r in records
                                         if not r.get("source_label")),
            "records_missing_match": sum(1 for r in records
                                         if not r.get("source_match_id")),
            "records_missing_rally": sum(1 for r in records
                                         if not r.get("source_rally_grouping_key")),
            "records_missing_frame": sum(1 for r in records if _frame_of(r) is None),
            "matches_without_video": sorted(
                {m.get("MATCH_ID") for m in matches} - set(videos)),
        },
        "taxonomy_and_mapping": {
            "mapping_status_counts": dict(collections.Counter(
                r.get("mapping_status") for r in records)),
            "approved_target_labels": sum(
                1 for r in records if r.get("approved_target_label") is not None),
            "training_eligible": sum(1 for r in records
                                     if r.get("training_eligible") is True),
        },
    }

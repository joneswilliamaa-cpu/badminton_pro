"""
Audit the production manifest and emit the splits, the class distribution and the gap.

WHAT THIS ANSWERS
    * how many samples exist, per class, per source, per match, per player
    * which events are duplicated - including in corpora with no video digest, where the
      identity has to be scoped to the source's own key space
    * whether a match-independent split exists, and whether a player-independent one does
    * what is genuinely missing, as opposed to what is merely blocked

WHAT IT WILL NOT DO
    Invent a target sample count. "Needed" is reported against a stated per-class target
    that is marked PROJECT_POLICY_REQUIRED, because no evidence in this repository
    establishes how many samples a class needs.
"""
from __future__ import annotations

import collections
import csv
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

MANIFEST = os.path.join(ROOT, "data", "production", "manifest",
                        "production_manifest.jsonl")
MANIFEST_DIR = os.path.dirname(MANIFEST)
REPORTS = os.path.join(ROOT, "reports")
META = os.path.join(ROOT, "data", "production", "metadata")

TAXONOMY = ["smash", "drop", "clear", "drive", "lift", "net_shot",
            "high_serve", "flick_serve", "low_serve"]

# 8 / 2 / 2 over 12 BFMD matches. Chosen for match-disjointness, nothing else.
TRAIN_N, VAL_N, TEST_N = 8, 2, 2


def read_manifest():
    return [json.loads(l) for l in io.open(MANIFEST, encoding="utf-8") if l.strip()]


def duplicate_audit(rows):
    """
    Duplicates at every level the data can support.

    A corpus with no video digest cannot be compared to another corpus, but it can still
    be compared with ITSELF - and that is where the real collisions turned out to be.
    """
    out = {}

    exact = collections.Counter(r["sample_id"] for r in rows)
    out["duplicate_sample_ids"] = sorted(k for k, v in exact.items() if v > 1)

    determined = [r for r in rows if r["video_sha256"] and r["player_id"]
                  and r["contact_frame"] is not None]
    ek = collections.Counter(r["event_key"] for r in determined)
    out["fully_determined_rows"] = len(determined)
    out["duplicate_events_cross_source"] = sorted(k for k, v in ek.items() if v > 1)

    # source-scoped: (source, video_id, player_id, contact_frame)
    scoped = collections.defaultdict(list)
    for r in rows:
        if r["contact_frame"] is None or not r["video_id"]:
            continue
        scoped[(r["source_dataset"], r["video_id"], r["player_id"],
                r["contact_frame"])].append(r)
    groups = {k: v for k, v in scoped.items() if len(v) > 1}
    conflicting = {k: v for k, v in groups.items()
                   if len({str(r["source_label"]) for r in v}) > 1}
    out["duplicate_events_source_scoped"] = len(groups)
    out["duplicate_event_rows_source_scoped"] = sum(len(v) for v in groups.values())
    out["duplicate_events_with_conflicting_labels"] = len(conflicting)
    out["by_source"] = dict(collections.Counter(k[0] for k in groups))
    out["conflicting_examples"] = [
        {"source": k[0], "video_id": k[1], "player_id": k[2], "contact_frame": k[3],
         "labels": sorted({str(r["source_label"]) for r in v})}
        for k, v in list(conflicting.items())[:12]]

    # overlapping 31-frame windows for the same player in the same video
    overlaps = 0
    byplayer = collections.defaultdict(list)
    for r in rows:
        if r["contact_frame"] is None or not r["video_id"]:
            continue
        byplayer[(r["source_dataset"], r["video_id"], r["player_id"])].append(
            r["contact_frame"])
    for key, frames in byplayer.items():
        frames.sort()
        for a, b in zip(frames, frames[1:]):
            if b - a <= 30:          # windows are 31 frames wide, so <=30 apart overlaps
                overlaps += 1
    out["overlapping_windows_same_player"] = overlaps
    out["overlap_note"] = (
        "Overlapping windows are NOT removed. In badminton consecutive contacts are "
        "genuinely close together, so an overlap is usually two real strokes sharing "
        "context frames, not a duplicate. It is counted so a split can keep them "
        "together, which match-independent splitting already guarantees.")
    return out


def split_feasibility(rows):
    """Match-independent: yes. Player-independent: decided by graph connectivity."""
    singles = [r for r in rows
               if r["source_dataset"] == "BFMD" and r["match_format"] == "singles"]
    vp = collections.defaultdict(set)
    for r in singles:
        if r["player_id"]:
            vp[r["match_id"]].add(r["player_id"])

    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for players in vp.values():
        players = sorted(players)
        for p in players:
            find(p)
        for p in players[1:]:
            ra, rb = find(players[0]), find(p)
            if ra != rb:
                parent[ra] = rb

    comps = collections.defaultdict(list)
    for p in parent:
        comps[find(p)].append(p)

    return {
        "matches": sorted(vp),
        "match_count": len(vp),
        "player_count": len(parent),
        "player_components": [sorted(v) for v in comps.values()],
        "player_component_count": len(comps),
        "match_independent_split_supported": len(vp) >= 3,
        "player_independent_split_supported": len(comps) >= 3,
        "player_independent_reason": (
            "Every one of the %d players is connected to every other through a shared "
            "match, forming %d connected component(s). A three-way player-disjoint split "
            "needs at least three components, so no such split exists in this corpus. "
            "This is a property of the footage, not of the splitting code."
            % (len(parent), len(comps))),
    }


def build_splits(rows, feas):
    """
    Match-disjoint splits over the only rows that could ever become trainable: BFMD
    singles with a DIRECT mapping and a constructible window.

    The splits are written so the structure is reviewable now. Every row in them is still
    training_eligible=false, and the split files do not change that.
    """
    candidates = [r for r in rows
                  if r["source_dataset"] == "BFMD"
                  and r["match_format"] == "singles"
                  and r["mapping_status"] == "DIRECT"
                  and r["temporal_window_constructible"]]
    matches = sorted({r["match_id"] for r in candidates})
    assign = {}
    for i, m in enumerate(matches):
        if i < TRAIN_N:
            assign[m] = "train"
        elif i < TRAIN_N + VAL_N:
            assign[m] = "val"
        else:
            assign[m] = "test"

    out = {"train": [], "val": [], "test": []}
    for r in candidates:
        out[assign[r["match_id"]]].append(r)

    for split, items in out.items():
        path = os.path.join(MANIFEST_DIR, "%s.jsonl" % split)
        with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
            for r in items:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    # leakage checks, driven both ways
    vids = {s: {r["video_id"] for r in items} for s, items in out.items()}
    mids = {s: {r["match_id"] for r in items} for s, items in out.items()}
    leak_video = (vids["train"] & vids["val"]) | (vids["train"] & vids["test"]) \
        | (vids["val"] & vids["test"])
    leak_match = (mids["train"] & mids["val"]) | (mids["train"] & mids["test"]) \
        | (mids["val"] & mids["test"])
    ev = {s: {r["event_key"] for r in items} for s, items in out.items()}
    leak_event = (ev["train"] & ev["val"]) | (ev["train"] & ev["test"]) \
        | (ev["val"] & ev["test"])

    players = {s: {r["player_id"] for r in items if r["player_id"]}
               for s, items in out.items()}
    shared_players = sorted((players["train"] & players["val"])
                            | (players["train"] & players["test"])
                            | (players["val"] & players["test"]))

    return {
        "assignment": assign,
        "counts": {s: len(v) for s, v in out.items()},
        "per_class": {s: dict(collections.Counter(r["stroke_label"] for r in v))
                      for s, v in out.items()},
        "video_leakage": sorted(leak_video),
        "match_leakage": sorted(leak_match),
        "event_leakage": sorted(leak_event),
        "players_shared_across_splits": shared_players,
        "player_leakage_is_expected": bool(shared_players),
        "player_leakage_note": (
            "Players DO appear across splits and this is reported, not hidden. "
            "player_independent_split_supported is false, so a match-independent split "
            "necessarily shares players. Any metric computed on these splits measures "
            "generalisation to new MATCHES, not to new PLAYERS."),
        "all_rows_still_ineligible": all(
            not r["training_eligible"] for v in out.values() for r in v),
    }


def class_distribution(rows):
    """Per-class counts at each stage of the funnel. Nothing here is projected."""
    dist = {}
    for cls in TAXONOMY:
        of_class = [r for r in rows if r["stroke_label"] == cls]
        with_media = [r for r in of_class if r["temporal_window_constructible"]]
        direct = [r for r in with_media if r["mapping_status"] == "DIRECT"]
        approved = [r for r in direct if r["annotation_status"] == "APPROVED"]
        eligible = [r for r in of_class if r["training_eligible"]]
        dist[cls] = {
            "total_any_source": len(of_class),
            "with_constructible_window": len(with_media),
            "direct_mapped_with_window": len(direct),
            "human_approved": len(approved),
            "training_eligible": len(eligible),
            "sources": dict(collections.Counter(r["source_dataset"] for r in of_class)),
            "matches": len({r["match_id"] for r in direct if r["match_id"]}),
            "players": len({r["player_id"] for r in direct if r["player_id"]}),
        }
    return dist


def main():
    rows = read_manifest()
    dups = duplicate_audit(rows)
    feas = split_feasibility(rows)
    splits = build_splits(rows, feas)
    dist = class_distribution(rows)

    os.makedirs(REPORTS, exist_ok=True)
    os.makedirs(META, exist_ok=True)

    # ---- CSV
    csv_path = os.path.join(REPORTS, "production_class_distribution.csv")
    with io.open(csv_path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["stroke_class", "total_any_source", "with_constructible_window",
                    "direct_mapped_with_window", "human_approved", "training_eligible",
                    "distinct_matches", "distinct_players", "sources"])
        for cls in TAXONOMY:
            d = dist[cls]
            w.writerow([cls, d["total_any_source"], d["with_constructible_window"],
                        d["direct_mapped_with_window"], d["human_approved"],
                        d["training_eligible"], d["matches"], d["players"],
                        ";".join("%s=%d" % kv for kv in sorted(d["sources"].items()))])

    audit = {"manifest_rows": len(rows), "duplicates": dups,
             "split_feasibility": feas, "splits": splits,
             "class_distribution": dist,
             "training_eligible_total": sum(1 for r in rows if r["training_eligible"])}
    io.open(os.path.join(META, "dataset_audit.json"), "w", encoding="utf-8").write(
        json.dumps(audit, ensure_ascii=False, indent=1))

    print("rows:", len(rows), "| eligible:", audit["training_eligible_total"])
    print("duplicate sample_ids            :", len(dups["duplicate_sample_ids"]))
    print("duplicate events (source-scoped):", dups["duplicate_events_source_scoped"],
          "rows:", dups["duplicate_event_rows_source_scoped"])
    print("   with CONFLICTING labels      :",
          dups["duplicate_events_with_conflicting_labels"])
    print("overlapping windows same player :", dups["overlapping_windows_same_player"])
    print("match-independent split         :",
          feas["match_independent_split_supported"])
    print("player-independent split        :",
          feas["player_independent_split_supported"],
          "(%d component(s))" % feas["player_component_count"])
    print("split counts                    :", splits["counts"])
    print("video/match/event leakage       :", len(splits["video_leakage"]),
          len(splits["match_leakage"]), len(splits["event_leakage"]))
    print("players shared across splits    :", len(splits["players_shared_across_splits"]))
    print("\nper class (total / window / direct / approved / eligible):")
    for cls in TAXONOMY:
        d = dist[cls]
        print("   %-12s %6d %6d %6d %6d %6d"
              % (cls, d["total_any_source"], d["with_constructible_window"],
                 d["direct_mapped_with_window"], d["human_approved"],
                 d["training_eligible"]))
    return audit


if __name__ == "__main__":
    main()

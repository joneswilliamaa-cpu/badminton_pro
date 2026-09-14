"""
Build a clip-disjoint, selection-history-independent DEVELOPMENT / VALIDATION / FROZEN
split for independent attribution evaluation - or refuse and say exactly what is missing.

    python scripts/build_attribution_evaluation_split.py

Writes ATTRIBUTION_EVENT_LEAKAGE_AUDIT.{json,md} and then either
ATTRIBUTION_EVALUATION_SPLIT_MANIFEST.json or ATTRIBUTION_EVALUATION_SPLIT_REFUSAL.json.
Never both, and never a manifest for a split whose structural requirements fail.
"""
from __future__ import annotations

import collections
import os
import sys
from typing import Dict, List

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.eval import attribution_footage as F                            # noqa: E402
from src.eval import attribution_ground_truth as G                       # noqa: E402

OUT = os.path.join(HERE, "outputs", "attribution_independent")
FOOT = os.path.join(HERE, "outputs", "attribution_footage")

# STEP 12 thresholds. Every one of them is null because no approved product requirement,
# documented evaluation standard or explicitly approved policy sets one in this
# repository. A number invented here would be an acceptance bar chosen by the person being
# graded, so the adequacy check reports NOT_APPROVED and promotion refuses.
ADEQUACY_THRESHOLDS = {
    "min_meaningful_clips": None,
    "min_events_per_clip": None,
    "max_positive_share": None,
    "min_multi_player_events": None,
    "min_ambiguity_events": None,
}
ADEQUACY_AUTHORITY_NOTE = (
    "no approved authority exists for any of these thresholds. CONTACT_GROUND_TRUTH_FINAL"
    ".json records its own acceptance criteria as 'PROPOSED', which is not an approval, "
    "and no product requirement or evaluation standard in this repository sets a bar for "
    "attribution. They stay null and SAMPLE_ADEQUACY reports NOT_APPROVED.")


# ==================================================================== event leakage
def event_leakage(events: List[dict], packets: List[dict],
                  clip_to_session: Dict[str, str]) -> dict:
    findings: List[dict] = []
    n = 0

    def add(kind, sev, ids, clips, method, resolution):
        nonlocal n
        n += 1
        findings.append({"finding_id": f"EL{n:04d}", "type": kind, "severity": sev,
                         "event_ids": sorted(set(ids)), "clip_ids": sorted(set(clips)),
                         "detection_method": method, "resolution": resolution})

    seen: Dict[str, dict] = {}
    for e in events:
        if e["event_id"] in seen:
            add("DUPLICATE_EVENT_ID", "CRITICAL", [e["event_id"]], [e["clip_id"]],
                "event id set", "one physical event, one row")
        seen[e["event_id"]] = e

    by_clip: Dict[str, List[dict]] = collections.defaultdict(list)
    for e in events:
        by_clip[e["clip_id"]].append(e)
    for clip, rows in sorted(by_clip.items()):
        rows = sorted(rows, key=lambda r: (r["temporal_start"], r["event_id"]))
        for i, a in enumerate(rows):
            for b in rows[i + 1:]:
                if b["temporal_start"] > a["temporal_end"]:
                    break
                same = a["player_track_id"] == b["player_track_id"]
                add("OVERLAPPING_TEMPORAL_WINDOW", "CRITICAL" if same else "INFO",
                    [a["event_id"], b["event_id"]], [clip], "window intersection",
                    "one track's window split in two" if same else
                    "two players over one stretch of time - distinct incidents")

    per_key: Dict[tuple, set] = collections.defaultdict(set)
    for e in events:
        per_key[(e["clip_id"], e["player_track_id"], e["temporal_start"])].add(
            e["sampling_stratum"])
    for key, strata in sorted(per_key.items(), key=lambda kv: str(kv[0])):
        if len(strata) > 1:
            add("SAME_INCIDENT_MULTIPLE_STRATA", "CRITICAL", [], [key[0]],
                "stratum set per incident", "unreachable by construction")

    by_digest: Dict[str, List[str]] = collections.defaultdict(list)
    for p in packets:
        if p.get("render_digest"):
            by_digest[p["render_digest"]].append(p["event_id"])
    for d, ids in sorted(by_digest.items()):
        if len(set(ids)) > 1:
            add("DUPLICATE_RENDER", "CRITICAL", ids,
                [next(p["video_id"] for p in packets if p["event_id"] == ids[0])],
                f"sha256 of rendered sheet {d[:12]}", "identical render for two events")

    # A session is a rally source: two events from one session are not independent draws.
    per_session = collections.Counter(clip_to_session.get(e["clip_id"], "?")
                                      for e in events)
    return {"events": len(events), "packets": len(packets),
            "findings": findings,
            "finding_counts": dict(sorted(collections.Counter(
                f["type"] for f in findings).items())),
            "blocking": [f for f in findings if f["severity"] == "CRITICAL"],
            "events_per_session": dict(sorted(per_session.items())),
            "split_unit": "SESSION (>= CLIP). No event from one session may appear in "
                          "both development and frozen.",
            "hierarchy": "source/video > clip > rally/session > physical event > packet "
                         "> frame. Frozen evaluation never splits below the clip."}


# ==================================================================== split
def main() -> int:
    groups = G.read_json(os.path.join(HERE, "ATTRIBUTION_EVENT_GROUPS.json")) or {}
    events = groups.get("events", [])
    packets = (G.read_json(os.path.join(OUT, "packet_manifest.json")) or {}).get(
        "packets", [])
    ses = G.read_json(os.path.join(FOOT, "sessions.json")) or {}
    c2s = ses.get("clip_to_session") or {}
    audit = G.read_json(os.path.join(HERE, "ATTRIBUTION_FOOTAGE_LEAKAGE_AUDIT.json")) or {}
    content = G.read_json(os.path.join(OUT, "content_roles.json")) or {}
    adj = G.read_json(os.path.join(HERE, "ATTRIBUTION_ADJUDICATION.json")) or {}
    roster = F.ReviewerRoster.from_dict(
        G.read_json(os.path.join(HERE, "ATTRIBUTION_REVIEWER_REGISTRY.json")) or {})

    leak = event_leakage(events, packets, c2s)
    leak["built_at_local_time"] = F.now_local()
    leak["LEAKAGE_STATUS"] = "CLEAN" if not leak["blocking"] else "CONTAMINATED"
    G.write_json(os.path.join(HERE, "ATTRIBUTION_EVENT_LEAKAGE_AUDIT.json"), leak)
    print("-> ATTRIBUTION_EVENT_LEAKAGE_AUDIT.json")

    eligible_clips = set(audit.get("frozen_eligible_clips") or [])
    badminton = set(content.get("counts_toward_badminton_diversity") or [])
    events_per_clip = collections.Counter(e["clip_id"] for e in events)
    clips_with_events = sorted(set(events_per_clip) & eligible_clips & badminton)
    sessions_with_events = sorted({c2s.get(c, "?") for c in clips_with_events})
    settled = adj.get("settled", 0)
    humans = roster.independent_human_reviewers()

    positives = collections.Counter(
        e["clip_id"] for e in events if e["sampling_stratum"] == G.S_ATTRIBUTED)
    adequacy = F.sample_adequacy(
        {c: events_per_clip[c] for c in clips_with_events},
        {c: positives.get(c, 0) for c in clips_with_events},
        multi_player_events=sum(1 for e in events if e.get("frames", 0) > 0),
        ambiguity_events=sum(1 for e in events
                             if e["sampling_stratum"] == G.S_AMBIGUOUS),
        thresholds=ADEQUACY_THRESHOLDS)
    adequacy["authority_note"] = ADEQUACY_AUTHORITY_NOTE

    checks = [
        ("clips_registered_before_inspection", True,
         all(not v.get("pre_registration_violation")
             for v in (G.read_json(os.path.join(HERE,
                                                "ATTRIBUTION_FOOTAGE_REGISTRY.json"))
                       or {"videos": {}})["videos"].values())),
        ("footage_leakage_audit_clean", True,
         not any(r["disqualifying"] for r in (audit.get("clips") or {}).values())),
        ("event_leakage_audit_clean", True, leak["LEAKAGE_STATUS"] == "CLEAN"),
        ("selection_history_independent", True, bool(clips_with_events)),
        ("valid_badminton_content", True, bool(badminton)),
        ("minimum_independent_sessions", 2, len(sessions_with_events) >= 2),
        ("two_independent_human_reviewers", 2, humans >= 2),
        ("settled_ground_truth_labels", 1, settled >= 1),
        ("sample_adequacy_thresholds_approved", True,
         adequacy["SAMPLE_ADEQUACY"] != "NOT_APPROVED"),
    ]
    rows = [{"requirement": k, "required": r, "result": "PASS" if ok else "FAIL"}
            for k, r, ok in checks]
    failed = [r["requirement"] for r in rows if r["result"] == "FAIL"]

    if not clips_with_events:
        state = F.REFUSED_SELECTION_CONTAMINATION
    elif leak["LEAKAGE_STATUS"] != "CLEAN":
        state = F.REFUSED_CONTENT_OVERLAP
    elif humans < 2 or settled < 1:
        state = F.REFUSED_REVIEWER_EVIDENCE
    elif len(sessions_with_events) < 2:
        state = F.REFUSED_INSUFFICIENT_CLIP_DIVERSITY
    elif failed:
        state = F.REFUSED_INSUFFICIENT_EVENTS
    else:
        state = F.SPLIT_VALID

    doc = {
        "split_version": G.SPLIT_VERSION,
        "SPLIT_STATUS": state,
        "structural_checks": rows,
        "failed_requirements": failed,
        "independent_sessions_with_events": sessions_with_events,
        "clips_with_events": clips_with_events,
        "events_per_clip": dict(sorted(events_per_clip.items())),
        "events_per_session": leak["events_per_session"],
        "independent_human_reviewers": humans,
        "settled_labels": settled,
        "sample_adequacy": adequacy,
        "split_unit": leak["split_unit"],
        "built_at_local_time": F.now_local(),
    }
    if state == F.SPLIT_VALID:
        half = len(sessions_with_events) // 2
        doc["development_sessions"] = sessions_with_events[:half]
        doc["frozen_sessions"] = sessions_with_events[half:]
        G.write_json(os.path.join(HERE, "ATTRIBUTION_EVALUATION_SPLIT_MANIFEST.json"), doc)
        print("-> ATTRIBUTION_EVALUATION_SPLIT_MANIFEST.json")
    else:
        doc["no_manifest_written"] = True
        doc["note"] = ("no ATTRIBUTION_EVALUATION_SPLIT_MANIFEST.json was written. A "
                       "manifest naming a frozen split that does not validly exist would "
                       "make every later number look supported by held-out evidence.")
        G.write_json(os.path.join(HERE, "ATTRIBUTION_EVALUATION_SPLIT_REFUSAL.json"), doc)
        print("-> ATTRIBUTION_EVALUATION_SPLIT_REFUSAL.json")

    L = ["# ATTRIBUTION EVENT-LEVEL LEAKAGE AUDIT", "",
         f"**LEAKAGE_STATUS: {leak['LEAKAGE_STATUS']}** · {leak['events']} events · "
         f"{leak['packets']} packets · {len(leak['blocking'])} blocking findings", "",
         "## Split hierarchy", "", f"`{leak['hierarchy']}`", "", leak["split_unit"], "",
         "## Findings", "", "| type | count |", "|---|---|"]
    for k, v in (leak["finding_counts"] or {"none": 0}).items():
        L.append(f"| `{k}` | {v} |")
    L += ["", "## Events per session", "", "| session | events |", "|---|---|"]
    for k, v in sorted(leak["events_per_session"].items()):
        L.append(f"| `{k}` | {v} |")
    L += ["", "Two events from one session are not independent draws: they share court, "
          "camera, lighting and players. Confidence intervals resample **sessions**."]
    with open(os.path.join(HERE, "ATTRIBUTION_EVENT_LEAKAGE_AUDIT.md"), "w",
              encoding="utf-8") as f:
        f.write("\n".join(L).rstrip() + "\n")
    print("-> ATTRIBUTION_EVENT_LEAKAGE_AUDIT.md")
    print(f"  SPLIT_STATUS {state}  failed {failed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""
Intake check for NEW doubles footage (calibration and final test of the hybrid identity layer).

    python scripts/hybrid_collection_intake.py            # status against the declared plan
    python scripts/hybrid_collection_intake.py template   # the collection manifest template

Reads (never writes) the human-written records:
    outputs/hybrid_identity/collection/collection_manifest.json   one entry per source, filled
                                                                  in by the owner or operator
    config/footage_rights_declaration.json                        rights, per video sha256
    config/first_party_recording_consent.json                     consent, per recording session
and writes outputs/hybrid_identity/collection/intake_status.json.

A source is ELIGIBLE only when all of these hold (the registries' own gate rules):
  * its bytes match the declared sha256, and that sha256 is used by no existing development,
    validation, regression or trial clip and appears once in the collection (independence);
  * a rights declaration for that sha256 with an accepted rights_basis, commercial training and
    deployment permitted, and player consent obtained;
  * a COMPLETE consent session with participant_consent, temporal annotation and commercial ML
    training true, listing every player of the source with a consent document reference;
  * a whole-source split (CALIBRATION or FINAL_TEST) assigned, by a named person, before the
    footage was analysed.
Targets (reports/HYBRID_IDENTITY_DOUBLES_CALIBRATION.md, declared before collection): for
CALIBRATION >= 30 distinct teammate pairs (>= 10 same-kit), >= 6 matches, >= 4 sources, >= 2
camera set-ups, men's, women's and mixed doubles, >= 2 lighting conditions and about 5.5 h of
footage - the binding figure is >= 298 label-free anchors, counted after perception by
scripts/hybrid_crossing_calibration.py. FINAL_TEST: whole sources never used for calibration or
development; its >= 300 same-team crossings and >= 30 human-verified swaps are counted after
perception and human ground truth. The crossing resolver stays disabled until the pre-registered
calibration rule passes.
"""
from __future__ import annotations

import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

CDIR = os.path.join(ROOT, "outputs", "hybrid_identity", "collection")
MANIFEST = os.path.join(CDIR, "collection_manifest.json")
RIGHTS = os.path.join(ROOT, "config", "footage_rights_declaration.json")
CONSENT = os.path.join(ROOT, "config", "first_party_recording_consent.json")
LINEAGE = os.path.join(ROOT, "outputs", "hybrid_identity", "lineage", "LINEAGE_MANIFEST.json")
RIGHTS_REGISTRY = os.path.join(ROOT, "config", "stroke_video_rights_registry.json")
TARGETS = {"pairs": 30, "same_kit_pairs": 10, "matches": 6, "sources": 4, "camera_setups": 2,
           "formats": {"MD", "WD", "XD"}, "lighting": 2, "hours": 5.5}
SPLITS = ("CALIBRATION", "FINAL_TEST")


def sha256_file(p):
    import hashlib
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def known_sources():
    """sha256 of every video the identity work has already used or registered."""
    out = {}
    if os.path.exists(LINEAGE):
        for c in json.load(open(LINEAGE, encoding="utf-8"))["clips"]:
            if c.get("source_video_sha256"):
                out.setdefault(c["source_video_sha256"], []).append(f"lineage:{c['clip_id']}")
    if os.path.exists(RIGHTS_REGISTRY):
        for v in json.load(open(RIGHTS_REGISTRY, encoding="utf-8")).get("videos", []):
            s = (v.get("file") or {}).get("sha256")
            if s:
                out.setdefault(s, []).append(f"rights_registry:{v.get('video_id')}")
    return out


def check_source(src, rights, consent, known, seen, measure=None):
    problems = []
    sha = src.get("video_sha256")
    if measure and src.get("video_path") and os.path.exists(src["video_path"]):
        actual = measure(src["video_path"])
        if actual != sha:
            problems.append("the file's sha256 differs from the declared video_sha256")
    elif measure:
        problems.append("the video file is not available at video_path")
    if not sha:
        problems.append("no video_sha256")
    if sha in known:
        problems.append(f"NOT INDEPENDENT: already used as {known[sha]}")
    if sha in seen:
        problems.append(f"duplicate of source {seen[sha]} in this collection")
    accepted = set(rights.get("rights_basis_values") or [])
    decl = [d for d in rights.get("declarations") or [] if d.get("video_sha256") == sha]
    if not decl:
        problems.append("no rights declaration for this sha256")
    else:
        d = decl[-1]
        if d.get("rights_basis") not in accepted:
            problems.append(f"rights_basis {d.get('rights_basis')!r} is not accepted")
        for k in ("commercial_training_permitted", "deployment_permitted",
                  "player_consent_obtained"):
            if d.get(k) is not True:
                problems.append(f"rights: {k} is {d.get(k)!r}, not true")
    sess = [s for s in consent.get("declarations") or []
            if s.get("session_id") == src.get("consent_session_id")]
    players = sorted({p for team in src.get("teams") or [] for p in team})
    if not sess:
        problems.append("no first-party consent session for consent_session_id")
    else:
        s = sess[-1]
        if s.get("declaration_status") != "COMPLETE":
            problems.append(f"consent session is {s.get('declaration_status')!r}, not COMPLETE")
        for k in ("participant_consent", "temporal_annotation", "commercial_ml_training"):
            if s.get(k) is not True:
                problems.append(f"consent: {k} is {s.get(k)!r}, not true")
        listed = {p.get("participant_id") if isinstance(p, dict) else p: p
                  for p in s.get("participants") or []}
        for p in players:
            entry = listed.get(p)
            ref = entry.get("consent_document_reference") if isinstance(entry, dict) else None
            if entry is None:
                problems.append(f"player {p} is not a participant of the consent session")
            elif not ref or str(ref).upper() == "WITHDRAWN":
                problems.append(f"player {p} has no (or a withdrawn) consent document")
    if len(src.get("teams") or []) != 2 or any(len(t) != 2 for t in src.get("teams") or []):
        problems.append("teams must be two teams of two players (doubles)")
    if src.get("split") not in SPLITS:
        problems.append(f"split must be one of {SPLITS}")
    if not src.get("split_assigned_by") or not src.get("split_assigned_at"):
        problems.append("split_assigned_by / split_assigned_at missing")
    if src.get("analysed_at") and src.get("split_assigned_at") and \
            src["analysed_at"] < src["split_assigned_at"]:
        problems.append("the split was assigned after the footage was analysed")
    return problems


def evaluate(manifest, rights, consent, known, measure=None):
    sources = (manifest or {}).get("sources") or []
    seen, rows = {}, []
    for src in sources:
        probs = check_source(src, rights, consent, known, seen, measure)
        if src.get("video_sha256"):
            seen.setdefault(src["video_sha256"], src.get("source_id"))
        rows.append({"source_id": src.get("source_id"), "split": src.get("split"),
                     "eligible": not probs, "problems": probs})
    ok = {r["source_id"] for r in rows if r["eligible"]}
    per = {}
    for split in SPLITS:
        ss = [s for s in sources if s.get("split") == split and s.get("source_id") in ok]
        pairs, same_kit = set(), set()
        for s in ss:
            for k, team in enumerate(s.get("teams") or []):
                pr = tuple(sorted(team))
                pairs.add(pr)
                if (s.get("same_kit_teams") or [False, False])[k]:
                    same_kit.add(pr)
        per[split] = {"eligible_sources": len(ss),
                      "hours": round(sum(float(s.get("duration_s") or 0) for s in ss) / 3600,
                                     2),
                      "distinct_teammate_pairs": len(pairs),
                      "same_kit_pairs": len(same_kit),
                      "matches": len({s.get("match_id") for s in ss if s.get("match_id")}),
                      "camera_setups": sorted({s.get("camera_setup") for s in ss
                                               if s.get("camera_setup")}),
                      "formats": sorted({s.get("format") for s in ss if s.get("format")}),
                      "lighting": sorted({s.get("lighting") for s in ss if s.get("lighting")}),
                      "players": sorted({p for s in ss for t in s.get("teams") or []
                                         for p in t})}
    c = per["CALIBRATION"]
    progress = {"teammate_pairs": [c["distinct_teammate_pairs"], TARGETS["pairs"]],
                "same_kit_pairs": [c["same_kit_pairs"], TARGETS["same_kit_pairs"]],
                "matches": [c["matches"], TARGETS["matches"]],
                "sources": [c["eligible_sources"], TARGETS["sources"]],
                "camera_setups": [len(c["camera_setups"]), TARGETS["camera_setups"]],
                "formats": [c["formats"], sorted(TARGETS["formats"])],
                "lighting": [len(c["lighting"]), TARGETS["lighting"]],
                "hours_indicative": [c["hours"], TARGETS["hours"]]}
    met = (c["distinct_teammate_pairs"] >= TARGETS["pairs"] and
           c["same_kit_pairs"] >= TARGETS["same_kit_pairs"] and
           c["matches"] >= TARGETS["matches"] and c["eligible_sources"] >= TARGETS["sources"]
           and len(c["camera_setups"]) >= TARGETS["camera_setups"] and
           TARGETS["formats"] <= set(c["formats"]) and
           len(c["lighting"]) >= TARGETS["lighting"] and c["hours"] >= TARGETS["hours"])
    overlap = sorted(set(per["CALIBRATION"]["players"]) & set(per["FINAL_TEST"]["players"]))
    for v in per.values():
        v["players"] = len(v["players"])
    status = ("NOT_STARTED" if not sources else
              "COLLECTION_TARGETS_MET_PENDING_ANCHOR_COUNT" if met else "IN_PROGRESS")
    return {"status": status, "sources_declared": len(sources), "sources": rows,
            "per_split": per, "calibration_progress": progress,
            "players_in_both_splits": len(overlap),
            "note": "hours are indicative; calibration is decided by the anchor count after "
                    "perception (>= 298, >= 149 per side) and the unchanged pre-registered rule; "
                    "the crossing resolver stays disabled until then"}


def template():
    return {"_read_me": [
        "A TEMPLATE. Copy to collection_manifest.json and fill one entry per source. The agent "
        "never fills this file: it records who recorded what, with whose consent, and which "
        "split each whole source was assigned to before anyone analysed it.",
        "teams use the participant ids of the consent session; same_kit_teams marks a team "
        "whose two players wear identical shirts."],
        "sources": [{"source_id": "<FILL: stable id>", "video_path": "<FILL: path on disk>",
                     "video_sha256": "<FILL: sha256 of the exact bytes>",
                     "consent_session_id": "<FILL: session_id in "
                                           "first_party_recording_consent.json>",
                     "match_id": "<FILL>", "event": "<FILL>", "recording_date": "<FILL>",
                     "venue": "<FILL>", "camera_setup": "<FILL: e.g. elevated_end / side / "
                                                       "broadcast_high>",
                     "format": "<FILL: MD | WD | XD>", "lighting": "<FILL: indoor / daylight>",
                     "duration_s": "<FILL>",
                     "teams": [["<FILL: player id>", "<FILL>"], ["<FILL>", "<FILL>"]],
                     "same_kit_teams": [False, False],
                     "split": "<FILL: CALIBRATION | FINAL_TEST>",
                     "split_assigned_by": "<FILL: the person>",
                     "split_assigned_at": "<FILL: ISO time, before any analysis>",
                     "analysed_at": None}]}


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    os.makedirs(CDIR, exist_ok=True)
    if argv[:1] == ["template"]:
        path = os.path.join(CDIR, "COLLECTION_MANIFEST.template.json")
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(template(), fh, indent=1)
        print("written", path)
        return 0
    manifest = json.load(open(MANIFEST, encoding="utf-8")) if os.path.exists(MANIFEST) else None
    res = evaluate(manifest, json.load(open(RIGHTS, encoding="utf-8")),
                   json.load(open(CONSENT, encoding="utf-8")), known_sources(),
                   measure=sha256_file)
    res.update(measured_at=time.strftime("%Y-%m-%dT%H:%M:%S"),
               inputs={"collection_manifest": os.path.exists(MANIFEST),
                       "rights_declarations": len(json.load(open(RIGHTS, encoding="utf-8"))
                                                  .get("declarations") or []),
                       "consent_sessions": len(json.load(open(CONSENT, encoding="utf-8"))
                                               .get("declarations") or []),
                       "known_sources": len(known_sources())})
    path = os.path.join(CDIR, "intake_status.json")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(res, fh, indent=1)
    print(json.dumps({k: v for k, v in res.items() if k != "sources"}, indent=1))
    print("written", path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

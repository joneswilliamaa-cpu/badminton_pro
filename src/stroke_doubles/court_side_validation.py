"""
Frozen validation protocol for court-side hitter attribution
(`court_side_attribution_validation/1`). PROTOCOL AND EVALUATOR ONLY: no evaluation has run.

WHAT IT COMPARES
    the ORIGINAL rule   src/contact_events/doubles_attribution.attribute, through
                        DoublesStrokePipeline.attribute_hitter, unchanged
    the CANDIDATE rule  src/stroke_doubles/research_court_side_attribution.evaluate
                        (court_side_attribution_candidate/1, DIAGNOSTIC_ONLY)
    on the SAME adjudicated ground-truth contacts: real contact frames marked by people on
    rights-cleared doubles footage. The diagnostic shuttle-path anchors are never contacts, are
    never read here, and are never pooled with these results.

WHAT IS ENFORCED, NOT JUST WRITTEN DOWN (`eligibility`)
    - the freeze: every rule, dependency and evaluator file, both rule configurations, the
      protocol and the acceptance criteria must equal their frozen sha256 (`verify_freeze`);
      any change after the freeze refuses the evaluation
    - no tuning: a configuration override for either rule is refused
    - one read: a second final read of the same frozen protocol is refused (`ACCESS_LOG`)
    - the ground truth (`gt_problems`): the frozen protocol's hash; held-out sessions with four
      pseudonymous player slots; three distinct people (two blind passes and an adjudicator);
      hashes of both passes and the adjudicated file; each contact MANUAL, labelled with no AI or
      reference suggestion visible, and adjudicated; hitters as boxes the annotator DREW
      (contact_hitter_label/1), matched to a track only at scoring time; no anchor-derived item
    - rights: a caller-supplied check against the footage rights-review log must pass for every
      session's bytes, for EVALUATION; none supplied means RIGHTS_NOT_VERIFIED
    - data use: no session may overlap any development, detector-training or consumed final-test
      unit in the data-usage registry (the 21 rallies the candidate was designed on can never be
      the final set)

WHAT IT REPORTS (`metrics`), each rule on the same contacts
    coverage and abstention; accuracy among assigned hitters; the wrong-player assignment rate;
    the candidate-only assignments and how many are right; per match; per player (match + slot);
    by the candidate's own category (far-side overlap among them); by the annotators' recorded
    conditions; assignments made where people could not name the hitter. Intervals are 95%
    match-cluster bootstrap intervals (contacts in one match are not independent), with paired
    differences resampled by match; fewer than 2 matches gives NOT_ESTIMABLE, fewer than 10 is
    flagged FEW_MATCHES.

ACCEPTANCE (`decide`)
    The criteria are PROPOSED_NOT_APPROVED and every threshold the owner must set is null, so the
    verdict is INCOMPLETE. Nothing here approves anything.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import math
import os
import platform
import random
import re
from typing import Any, Callable, Dict, List, Optional, Sequence

VERSION = "court_side_attribution_validation/1"
GT_SCHEMA = "court_side_attribution_ground_truth/1"
FREEZE_SCHEMA = "court_side_attribution_freeze/1"
PROTOCOL_SCHEMA = "court_side_attribution_protocol/1"
CRITERIA_SCHEMA = "court_side_attribution_acceptance_criteria/1"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VALIDATION_DIR = os.path.join(ROOT, "outputs", "court_side_attribution", "validation")
PROTOCOL_PATH = os.path.join(VALIDATION_DIR, "protocol.json")
CRITERIA_PATH = os.path.join(VALIDATION_DIR, "acceptance_criteria.json")
FREEZE_PATH = os.path.join(VALIDATION_DIR, "freeze_manifest.json")
ACCESS_LOG = os.path.join(VALIDATION_DIR, "final_access_log.jsonl")
EXPERIMENT = os.path.join(ROOT, "outputs", "court_side_attribution", "experiment.json")
RIGHTS_LEDGER = os.path.join(ROOT, "config", "footage_rights_review_ledger.jsonl")
REVIEWER_REGISTRY = os.path.join(ROOT, "config", "reviewer_registry.json")

NOT_EVALUATED, EVALUATED = "NOT_EVALUATED", "EVALUATED"
INCOMPLETE, PASS, FAIL = "INCOMPLETE", "PASS", "FAIL"
ELIGIBLE_ADJUDICATION = ("CONFIRMED_AGREEMENT", "RESOLVED")
ADJUDICATIONS = ELIGIBLE_ADJUDICATION + ("UNRESOLVED_DISAGREEMENT",)
HITTER_KINDS = ("PERSON_BOX", "UNSURE", "NOT_VISIBLE")          # = contact_hitter_label/1
CONDITIONS = ("PLAYERS_OVERLAP", "HITTER_WRIST_HIDDEN", "PARTNER_COLLISION",
              "TRACK_SWITCH_SUSPECTED", "NET_LINE_AMBIGUOUS", "HITTER_OFF_FRAME",
              "CONTACT_FRAME_UNCERTAIN")
SLOT = re.compile(r"^P[1-4]$")
SHA = re.compile(r"^[0-9a-f]{64}$")
NAME_KEY = re.compile(r"(^|_)(name|player_name|full_name|athlete)$", re.I)
ANCHOR_MARK = re.compile(r"ANCHOR", re.I)
SEED, BOOTSTRAP_B = 20261023, 10000
MIN_MATCHES_FOR_INTERVAL, FEW_MATCHES = 2, 10

# the files whose bytes decide either rule's answer, plus the evaluator itself
FROZEN_FILES = {
    "original_rule": ["src/contact_events/doubles_attribution.py",
                      "src/contact_events/player_evidence.py",
                      "src/contact_events/shuttle_trajectory.py",
                      "src/contact_events/court_policy.py",
                      "src/contact_events/production_layers.py",
                      "src/contact_events/timeline.py",
                      "src/stroke/court_frame.py",
                      "src/stroke_doubles/pipeline.py",
                      "streamlit_app/services/contact_stroke_service.py"],
    "candidate_rule": ["src/stroke_doubles/research_court_side_attribution.py",
                       "src/stroke_doubles/research_features.py"],
    "evaluator": ["src/stroke_doubles/court_side_validation.py",
                  "src/contact_events/evaluation_manifest.py",
                  "src/contact_events/eval_plan.py",
                  "src/contact_events/data_usage.py"],
}

PROTOCOL: Dict[str, Any] = {
    "schema": PROTOCOL_SCHEMA, "version": VERSION, "status": "FROZEN_PROTOCOL_NOT_RUN",
    "question": "On the same adjudicated contacts, does the court-side candidate rule name the "
                "right hitter often enough, and add no more wrong-player assignments than the "
                "owner tolerates, compared with the original rule?",
    "rules": {"original": "doubles_attribution (via DoublesStrokePipeline.attribute_hitter)",
              "candidate": "court_side_attribution_candidate/1"},
    "unit": "one adjudicated ground-truth contact (a real contact frame); never a shuttle-path "
            "anchor",
    "rule_inputs": {"contact_frame": "the adjudicated contact frame",
                    "side": None,
                    "side_note": "no served-detector side: both rules see attribution evidence "
                                 "only, as in the diagnostic experiment; the truth's own half is "
                                 "never passed in"},
    "truth": {"hitter_label": "contact_hitter_label/1: PERSON_BOX drawn by the annotator, blind "
                              "to every model output, or UNSURE / NOT_VISIBLE",
              "track_match": "src/contact_events/evaluation_manifest.hitter_track_from_box, IoU "
                             ">= 0.5 with exactly one track at the contact frame; no track or "
                             "two tracks = excluded and counted",
              "player": "the session's pseudonymous slot P1-P4 (one match only)"},
    "eligibility": ["rights-cleared for evaluation on the exact bytes (footage rights-review "
                    "log)", "participant consent recorded", "HELDOUT partition, match-disjoint "
                    "from every development, detector-training and consumed final-test unit",
                    "two blind passes plus a distinct adjudicator; AI and reference suggestions "
                    "hidden", "only CONFIRMED_AGREEMENT and RESOLVED contacts count"],
    "metrics": ["coverage", "abstention_rate", "accuracy_among_assigned", "wrong_player_rate",
                "wrong_among_assigned", "forced_on_human_unknown", "gained_assignments",
                "per_match", "per_player", "subgroups_by_candidate_category",
                "by_annotated_condition", "paired_differences"],
    "intervals": {"method": "percentile bootstrap resampling whole MATCHES with replacement",
                  "resamples": BOOTSTRAP_B, "seed": SEED,
                  "paired": "both rules on the same resampled matches",
                  "minimum_matches_for_an_interval": MIN_MATCHES_FOR_INTERVAL,
                  "few_matches_flag_below": FEW_MATCHES},
    "one_read": "the final set is read once; a second read of the same frozen protocol is "
                "refused, and the units are then registered CONSUMED_FINAL_TEST",
    "no_tuning": "neither rule's configuration may change after the freeze; an override is "
                 "refused; a changed file breaks the freeze and refuses the evaluation",
    "anchors": "diagnostic shuttle-path anchors (outputs/court_side_attribution/experiment.json) "
               "are development evidence only and are never read by the evaluator",
}

DEFAULT_CRITERIA: Dict[str, Any] = {
    "schema": CRITERIA_SCHEMA, "status": "PROPOSED_NOT_APPROVED",
    "owner_approval_reference": None,
    "status_note": "Which results the candidate must show before it may even be proposed for "
                   "anything beyond research. EVERY threshold marked owner_sets is null: only the "
                   "project owner sets it, before any held-out result is seen, and records an "
                   "approval reference; the protocol is then re-frozen BEFORE the final read. "
                   "Until then decide() returns INCOMPLETE. Nothing here was tuned or chosen by "
                   "an engineer; the two fixed rows are structural, not tuned.",
    "bound_rule": "match-cluster bootstrap 95% interval: the LOWER bound for '>=' and '>', the "
                  "UPPER bound for '<='",
    "criteria": [
        {"id": "C1", "metric": "paired.wrong_player_rate_difference", "op": "<=",
         "value": None, "owner_sets": True,
         "why": "non-inferiority: the candidate may add at most this many wrong-player "
                "assignments per known-hitter contact"},
        {"id": "C2", "metric": "gained.accuracy", "op": ">=", "value": None, "owner_sets": True,
         "why": "the assignments only the candidate makes must be right often enough"},
        {"id": "C3", "metric": "subgroups.FAR_SIDE_OVERLAP_VALIDATED_COURT.candidate."
                               "accuracy_among_assigned_ci", "op": ">=", "value": None,
         "owner_sets": True, "why": "the far-side-overlap subgroup is what the candidate changes"},
        {"id": "C4", "metric": "rules.candidate.accuracy_among_assigned_ci", "op": ">=",
         "value": None, "owner_sets": True, "why": "overall accuracy of named hitters"},
        {"id": "C5", "metric": "rules.candidate.forced_on_human_unknown_ci", "op": "<=",
         "value": None, "owner_sets": True,
         "why": "assignments where people could not name the hitter are unverifiable"},
        {"id": "C6", "metric": "paired.coverage_difference", "op": ">", "value": 0.0,
         "owner_sets": False, "why": "structural: a candidate that adds no coverage has no "
                                     "purpose"},
    ],
    "dataset_minimums": [
        {"id": "D1", "metric": "independent_matches", "op": ">=", "value": None,
         "owner_sets": True},
        {"id": "D2", "metric": "known_hitter_contacts", "op": ">=", "value": None,
         "owner_sets": True},
        {"id": "D3", "metric": "far_side_subgroup_contacts", "op": ">=", "value": None,
         "owner_sets": True},
        {"id": "D4", "metric": "max_match_share_of_known_contacts", "op": "<=", "value": None,
         "owner_sets": True},
        {"id": "D5", "metric": "distinct_people_per_session", "op": ">=", "value": 3,
         "owner_sets": False, "why": "structural: two blind passes and an adjudicator"},
    ],
}


# ------------------------------------------------------------------ hashing and the freeze
def sha_file(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _rel(p: str) -> str:
    """Repository-relative when inside the repository, else the absolute path."""
    try:
        rel = os.path.relpath(p, ROOT)
    except ValueError:                                 # another drive
        return os.path.abspath(p)
    return os.path.abspath(p) if rel.startswith("..") else rel.replace("\\", "/")


def write_json(path: str, doc: Dict[str, Any]) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1, sort_keys=True)
        fh.write("\n")
    return sha_file(path)


def rule_identity() -> Dict[str, Any]:
    from src.contact_events import doubles_attribution as DA
    from src.stroke_doubles import research_court_side_attribution as CS
    return {"original": {"layer_version": DA.LAYER_VERSION,
                         "config": DA.DEFAULT_CONFIG,
                         "config_fingerprint": DA.config_fingerprint(DA.DEFAULT_CONFIG)},
            "candidate": {"version": CS.VERSION, "config": CS.DEFAULT_CONFIG,
                          "config_fingerprint": DA.config_fingerprint(CS.DEFAULT_CONFIG)}}


def final_reads(access_log: str = ACCESS_LOG) -> List[Dict[str, Any]]:
    if not os.path.isfile(access_log):
        return []
    with open(access_log, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def build_freeze(protocol_path: str = PROTOCOL_PATH, criteria_path: str = CRITERIA_PATH,
                 root: str = ROOT) -> Dict[str, Any]:
    files = {group: {p: sha_file(os.path.join(root, p)) for p in paths}
             for group, paths in FROZEN_FILES.items()}
    exp = EXPERIMENT if os.path.isfile(EXPERIMENT) else None
    return {"schema": FREEZE_SCHEMA, "version": VERSION,
            "frozen_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            "files": files, "rules": rule_identity(),
            "protocol": {"path": _rel(protocol_path), "sha256": sha_file(protocol_path)},
            "acceptance_criteria": {"path": _rel(criteria_path),
                                    "sha256": sha_file(criteria_path)},
            "development_evidence": {
                "note": "what was seen while designing the candidate: label-free anchors on the "
                        "21 registered DEVELOPMENT rallies. Never final-test data.",
                "experiment": None if exp is None else {"path": _rel(exp),
                                                        "sha256": sha_file(exp)}},
            "python": platform.python_version(),
            "status": "FROZEN_BEFORE_ANY_ELIGIBLE_EVALUATION"}


def freeze(protocol_path: str = PROTOCOL_PATH, criteria_path: str = CRITERIA_PATH,
           freeze_path: str = FREEZE_PATH, access_log: str = ACCESS_LOG,
           write_protocol: bool = True) -> Dict[str, Any]:
    """Write the protocol (and the PROPOSED criteria when absent), then the freeze manifest and
    its sha256 sidecar. Refused once any final read has happened: a freeze after seeing final
    results would be tuning."""
    if final_reads(access_log):
        raise PermissionError("REFREEZE_REFUSED_AFTER_A_FINAL_READ")
    if write_protocol:
        write_json(protocol_path, PROTOCOL)
    if not os.path.isfile(criteria_path):
        write_json(criteria_path, DEFAULT_CRITERIA)
    man = build_freeze(protocol_path, criteria_path)
    sha = write_json(freeze_path, man)
    with open(freeze_path + ".sha256", "w", encoding="utf-8", newline="\n") as fh:
        fh.write(sha + "\n")
    return man


def verify_freeze(freeze_path: str = FREEZE_PATH, root: str = ROOT) -> List[str]:
    """Every way the current code, configuration, protocol or criteria differ from the freeze."""
    if not os.path.isfile(freeze_path):
        return ["NO_FREEZE_MANIFEST"]
    out = []
    side = freeze_path + ".sha256"
    if not os.path.isfile(side) or open(side, encoding="utf-8").read().strip() != \
            sha_file(freeze_path):
        out.append("FREEZE_MANIFEST_SHA256_MISMATCH")
    man = json.load(open(freeze_path, encoding="utf-8"))
    if man.get("schema") != FREEZE_SCHEMA:
        out.append("FREEZE_SCHEMA")
    for group, files in (man.get("files") or {}).items():
        for p, sha in files.items():
            full = os.path.join(root, p)
            if not os.path.isfile(full):
                out.append("FROZEN_FILE_MISSING:%s" % p)
            elif sha_file(full) != sha:
                out.append("FROZEN_FILE_CHANGED:%s" % p)
    for group, paths in FROZEN_FILES.items():
        for p in paths:
            if p not in (man.get("files") or {}).get(group, {}):
                out.append("FILE_NOT_IN_FREEZE:%s" % p)
    now = rule_identity()
    for r in ("original", "candidate"):
        if (man.get("rules") or {}).get(r, {}).get("config_fingerprint") != \
                now[r]["config_fingerprint"]:
            out.append("RULE_CONFIG_CHANGED:%s" % r)
    for k in ("protocol", "acceptance_criteria"):
        ref = man.get(k) or {}
        full = os.path.join(root, ref.get("path") or "")
        if not ref.get("path") or not os.path.isfile(full):
            out.append("%s_MISSING" % k.upper())
        elif sha_file(full) != ref.get("sha256"):
            out.append("%s_CHANGED" % k.upper())
    return out


# ------------------------------------------------------------------ the ground truth
def _walk(x, path=""):
    if isinstance(x, dict):
        for k, v in x.items():
            yield path + "." + str(k), str(k)
            yield from _walk(v, path + "." + str(k))
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from _walk(v, "%s[%d]" % (path, i))


def gt_problems(gt: Any, protocol_sha256: Optional[str]) -> List[str]:
    """Every reason this ground truth may not be used; [] when it may."""
    if not isinstance(gt, dict):
        return ["NOT_AN_OBJECT"]
    e = []
    if gt.get("schema") != GT_SCHEMA:
        e.append("SCHEMA_NOT_%s" % GT_SCHEMA)
    if gt.get("template") is not False:
        e.append("TEMPLATE_IS_NOT_A_DATASET")
    if not protocol_sha256 or gt.get("protocol_sha256") != protocol_sha256:
        e.append("NOT_LABELLED_UNDER_THE_FROZEN_PROTOCOL")
    for path, key in _walk(gt):
        if NAME_KEY.search(key):
            e.append("NAME_FIELD_FORBIDDEN:%s" % path)
    sessions = gt.get("sessions")
    if not isinstance(sessions, list) or not sessions:
        return e + ["NO_SESSIONS"]
    ids, videos = set(), set()
    for i, s in enumerate(sessions):
        w = "sessions[%d]" % i
        if not s.get("session_id") or s["session_id"] in ids:
            e.append("%s:SESSION_ID_MISSING_OR_DUPLICATE" % w)
        ids.add(s.get("session_id"))
        v = str(s.get("video_sha256") or "")
        if not SHA.match(v) or v in videos:
            e.append("%s:VIDEO_SHA256_INVALID_OR_DUPLICATE" % w)
        videos.add(v)
        if not s.get("match_group"):
            e.append("%s:MATCH_GROUP_MISSING" % w)
        if s.get("partition") != "HELDOUT":
            e.append("%s:NOT_HELDOUT" % w)
        slots = s.get("player_slots") or []
        if len(set(slots)) != 4 or not all(isinstance(x, str) and SLOT.match(x)
                                           for x in slots):
            e.append("%s:DOUBLES_NEEDS_FOUR_PLAYER_SLOTS" % w)
        perm = s.get("permissions") or {}
        for k in ("rights_decision_ref", "declaration_sha256", "consent_ref"):
            if not perm.get(k):
                e.append("%s:PERMISSION_REFERENCE_MISSING:%s" % (w, k))
        ann = s.get("annotators") or {}
        people = [ann.get(k) for k in ("pass_1", "pass_2", "adjudicator")]
        if not all(people) or len(set(people)) != 3:
            e.append("%s:THREE_DISTINCT_PEOPLE_REQUIRED" % w)
        lf = s.get("label_files") or {}
        for k in ("pass_1_sha256", "pass_2_sha256", "adjudicated_sha256"):
            if not SHA.match(str(lf.get(k) or "")):
                e.append("%s:LABEL_FILE_HASH_INVALID:%s" % (w, k))
        rec = s.get("records") or {}
        if not rec.get("path") or not SHA.match(str(rec.get("sha256") or "")):
            e.append("%s:PERCEPTION_RECORDS_NOT_FROZEN" % w)
        vc = s.get("video_context") or {}
        if not (isinstance(vc.get("fps"), (int, float)) and vc["fps"] > 0 and
                isinstance(vc.get("width"), int) and isinstance(vc.get("height"), int)):
            e.append("%s:VIDEO_CONTEXT_INVALID" % w)
        frames = set()
        for j, c in enumerate(s.get("contacts") or []):
            cw = "%s.contacts[%d]" % (w, j)
            f = c.get("frame")
            if not isinstance(f, int) or isinstance(f, bool) or f < 0 or f in frames:
                e.append("%s:FRAME_INVALID_OR_DUPLICATE" % cw)
            frames.add(f)
            if ANCHOR_MARK.search(json.dumps([c.get("origin"), c.get("source"),
                                              c.get("kind")], default=str)):
                e.append("%s:ANCHORS_ARE_NOT_CONTACTS" % cw)
            if c.get("origin") != "MANUAL":
                e.append("%s:ORIGIN_NOT_MANUAL" % cw)
            if c.get("ai_suggestions_shown") is not False or \
                    c.get("reference_suggestions_shown") is not False:
                e.append("%s:SUGGESTIONS_VISIBLE_OR_UNRECORDED" % cw)
            if c.get("adjudication") not in ADJUDICATIONS:
                e.append("%s:ADJUDICATION_INVALID" % cw)
            h = c.get("hitter") or {}
            if h.get("kind") not in HITTER_KINDS:
                e.append("%s:HITTER_KIND_INVALID" % cw)
            if h.get("kind") == "PERSON_BOX":
                b = h.get("box")
                if not (isinstance(b, list) and len(b) == 4 and
                        all(isinstance(v, (int, float)) for v in b) and b[2] > b[0] and
                        b[3] > b[1]):
                    e.append("%s:HITTER_BOX_INVALID" % cw)
                if h.get("player_slot") not in slots:
                    e.append("%s:HITTER_SLOT_NOT_DECLARED" % cw)
            bad = [x for x in c.get("conditions") or [] if x not in CONDITIONS]
            if bad:
                e.append("%s:CONDITION_UNKNOWN:%s" % (cw, ",".join(map(str, bad))))
        if not frames:
            e.append("%s:NO_CONTACTS" % w)
    return e


def usage_problems(gt: Dict[str, Any], table: Optional[Dict[str, Any]]) -> List[str]:
    """No session may already have a use in the data-usage registry (development, detector
    training or a consumed final test). `table` = data_usage.used(); None = not checked."""
    if table is None:
        return ["DATA_USAGE_NOT_CHECKED"]
    from src.contact_events import data_usage as DU
    out = []
    for s in gt.get("sessions") or []:
        sha = str(s.get("video_sha256") or "")
        uses = set()
        for src in ("VIDEO_SHA256", s.get("source_dataset") or "VIDEO_SHA256"):
            uses |= DU.usages_of(DU.unit_key(src, sha), table)
        uses |= {u for key, us in table.items() if sha and sha in key for u in us}
        if uses:
            out.append("%s:PRIOR_USE:%s" % (s.get("session_id"), ",".join(sorted(uses))))
    return out


def eligibility(gt: Any, *, freeze_path: str = FREEZE_PATH,
                rights_check: Optional[Callable[[Dict[str, Any]], bool]] = None,
                usage_table: Optional[Dict[str, Any]] = None,
                access_log: str = ACCESS_LOG,
                config_overrides: Optional[Dict[str, Any]] = None,
                root: str = ROOT) -> List[str]:
    """Every reason the final evaluation may not run; [] when it may."""
    out = verify_freeze(freeze_path, root)
    man = json.load(open(freeze_path, encoding="utf-8")) if os.path.isfile(freeze_path) else {}
    if config_overrides:
        out.append("CONFIG_OVERRIDE_NOT_ALLOWED")
    if gt is None:
        return out + ["NO_ELIGIBLE_GROUND_TRUTH"]
    out += gt_problems(gt, (man.get("protocol") or {}).get("sha256"))
    if final_reads(access_log):
        out.append("FINAL_SET_ALREADY_READ")
    if rights_check is None:
        out.append("RIGHTS_NOT_VERIFIED:NO_RIGHTS_CHECK_SUPPLIED")
    else:
        for s in gt.get("sessions") or [] if isinstance(gt, dict) else []:
            try:
                if rights_check(s) is not True:
                    out.append("%s:RIGHTS_NOT_CLEARED_FOR_EVALUATION" % s.get("session_id"))
            except Exception as exc:                                   # noqa: BLE001
                out.append("%s:RIGHTS_CHECK_FAILED:%s" % (s.get("session_id"),
                                                          type(exc).__name__))
    if isinstance(gt, dict):
        out += usage_problems(gt, usage_table)
    return out


# ------------------------------------------------------------------ per-contact outcomes
def outcome_rows(session: Dict[str, Any], records: Sequence[dict]) -> List[Dict[str, Any]]:
    """Both frozen rules at every ground-truth contact of one session, and the truth."""
    from src.contact_events.evaluation_manifest import hitter_track_from_box
    from src.stroke_doubles import pipeline as P
    from src.stroke_doubles import research_court_side_attribution as CS
    vc = session["video_context"]
    video = {"fps": float(vc["fps"]), "width": int(vc["width"]), "height": int(vc["height"]),
             "match_format": P.DOUBLES}
    pipe = P.DoublesStrokePipeline(config=dict(P.DEFAULTS), backend=None)
    ctx = pipe.build_context(records, video)
    rows = []
    for c in session.get("contacts") or []:
        f = int(c["frame"])
        h = c.get("hitter") or {}
        truth, track = None, None
        if c.get("adjudication") not in ELIGIBLE_ADJUDICATION:
            truth = "ADJUDICATION_UNRESOLVED"
        elif h.get("kind") != "PERSON_BOX":
            truth = "HUMAN_" + str(h.get("kind"))
        else:
            players = [p for p in ((ctx.by_frame.get(f) or {}).get("players") or [])
                       if isinstance(p, dict)]
            m = hitter_track_from_box(h["box"], players)
            truth = "KNOWN" if m["status"] == "MATCHED" else "BOX_" + m["status"]
            track = m["track_id"]
        hit = {"event_id": "gt_%s_%d" % (session["session_id"], f), "frame_index": f,
               "contact_status": "GROUND_TRUTH_CONTACT", "side": None, "contact_time_s": None}
        orig = pipe.attribute_hitter(hit, ctx)
        cand = CS.evaluate(ctx, hit, orig)
        rows.append({"session": session["session_id"], "match": session["match_group"],
                     "frame": f, "truth": truth, "truth_track": track,
                     "player": "%s/%s" % (session["match_group"], h.get("player_slot"))
                     if truth == "KNOWN" else None,
                     "conditions": list(c.get("conditions") or []),
                     "original": {"assigned": orig["attribution"] == "TRACK",
                                  "track": orig["track_id"],
                                  "reasons": list(orig["unknown_reasons"])},
                     "candidate": {"assigned": cand["candidate"]["attribution"] == "TRACK",
                                   "track": cand["candidate"]["track_id"],
                                   "category": cand["category"], "outcome": cand["outcome"]}})
    return rows


# ------------------------------------------------------------------ metrics
def _ratio(k: int, n: int) -> Optional[float]:
    return round(k / n, 4) if n else None


def _rule_counts(rows: Sequence[Dict[str, Any]], r: str) -> Dict[str, int]:
    known = [x for x in rows if x["truth"] == "KNOWN"]
    unk = [x for x in rows if x["truth"] in ("HUMAN_UNSURE", "HUMAN_NOT_VISIBLE")]
    a = [x for x in known if x[r]["assigned"]]
    c = [x for x in a if x[r]["track"] == x["truth_track"]]
    return {"known": len(known), "assigned": len(a), "correct": len(c),
            "wrong": len(a) - len(c), "human_unknown": len(unk),
            "forced": sum(1 for x in unk if x[r]["assigned"])}


def _summ(cnt: Dict[str, int]) -> Dict[str, Any]:
    k, a = cnt["known"], cnt["assigned"]
    return {**cnt, "coverage": _ratio(a, k),
            "abstention_rate": None if not k else round(1 - a / k, 4),
            "accuracy_among_assigned": _ratio(cnt["correct"], a),
            "wrong_player_rate": _ratio(cnt["wrong"], k),
            "wrong_among_assigned": _ratio(cnt["wrong"], a),
            "forced_on_human_unknown": _ratio(cnt["forced"], cnt["human_unknown"])}


def _per_match(rows) -> Dict[str, Dict[str, float]]:
    out: Dict[str, Dict[str, float]] = {}
    for m in sorted({x["match"] for x in rows}):
        mr = [x for x in rows if x["match"] == m]
        o, c = _rule_counts(mr, "original"), _rule_counts(mr, "candidate")
        known = [x for x in mr if x["truth"] == "KNOWN"]
        gained = [x for x in known if x["candidate"]["assigned"] and
                  not x["original"]["assigned"]]
        far = [x for x in known if x["candidate"]["category"] ==
               "FAR_SIDE_OVERLAP_VALIDATED_COURT"]
        out[m] = {"known": o["known"], "human_unknown": o["human_unknown"],
                  **{"o_" + k: v for k, v in o.items() if k not in ("known", "human_unknown")},
                  **{"c_" + k: v for k, v in c.items() if k not in ("known", "human_unknown")},
                  "gained": len(gained),
                  "gained_correct": sum(1 for x in gained if
                                        x["candidate"]["track"] == x["truth_track"]),
                  "far_known": len(far),
                  "far_c_assigned": sum(1 for x in far if x["candidate"]["assigned"]),
                  "far_c_correct": sum(1 for x in far if x["candidate"]["assigned"] and
                                       x["candidate"]["track"] == x["truth_track"])}
    return out


def _boot(per_match, num, den, b, seed, alpha=0.05) -> Dict[str, Any]:
    keys = sorted(per_match)
    N = sum(per_match[k][den] for k in keys)
    val = _ratio(sum(per_match[k][num] for k in keys), N)
    if len(keys) < MIN_MATCHES_FOR_INTERVAL:
        return {"value": val, "ci95": None, "interval": "NOT_ESTIMABLE", "matches": len(keys)}
    from src.contact_events import eval_plan as EP
    r = EP.cluster_bootstrap(per_match, num, den, b=b, seed=seed, alpha=alpha)
    return {"value": val, "ci95": r["ci95"], "matches": len(keys),
            "flag": "FEW_MATCHES" if len(keys) < FEW_MATCHES else None}


def _paired(per_match, num_c, num_o, den, b, seed, alpha=0.05) -> Dict[str, Any]:
    keys = sorted(per_match)
    N = sum(per_match[k][den] for k in keys)
    if not N:
        return {"value": None, "ci95": None, "matches": len(keys)}
    val = round((sum(per_match[k][num_c] for k in keys) -
                 sum(per_match[k][num_o] for k in keys)) / N, 4)
    if len(keys) < MIN_MATCHES_FOR_INTERVAL:
        return {"value": val, "ci95": None, "interval": "NOT_ESTIMABLE", "matches": len(keys)}
    rnd = random.Random(seed)
    stats = []
    for _ in range(int(b)):
        s = [keys[rnd.randrange(len(keys))] for _ in keys]
        d = sum(per_match[k][den] for k in s)
        if d > 0:
            stats.append((sum(per_match[k][num_c] for k in s) -
                          sum(per_match[k][num_o] for k in s)) / d)
    if not stats:
        return {"value": val, "ci95": None, "interval": "NOT_ESTIMABLE", "matches": len(keys)}
    stats.sort()
    lo = stats[int((alpha / 2) * (len(stats) - 1))]
    hi = stats[int((1 - alpha / 2) * (len(stats) - 1))]
    return {"value": val, "ci95": [round(lo, 4), round(hi, 4)], "matches": len(keys),
            "flag": "FEW_MATCHES" if len(keys) < FEW_MATCHES else None}


def metrics(rows: Sequence[Dict[str, Any]], b: int = BOOTSTRAP_B,
            seed: int = SEED) -> Dict[str, Any]:
    """The full report from per-contact outcome rows. Pure; never reads data itself."""
    pm = _per_match(rows)
    rules = {}
    for r, p in (("original", "o_"), ("candidate", "c_")):
        cnt = _rule_counts(rows, r)
        rules[r] = {**_summ(cnt),
                    "coverage_ci": _boot(pm, p + "assigned", "known", b, seed),
                    "accuracy_among_assigned_ci": _boot(pm, p + "correct", p + "assigned", b,
                                                        seed),
                    "wrong_player_rate_ci": _boot(pm, p + "wrong", "known", b, seed),
                    "forced_on_human_unknown_ci": _boot(pm, p + "forced", "human_unknown", b,
                                                        seed)}
    known = [x for x in rows if x["truth"] == "KNOWN"]
    gained = [x for x in known if x["candidate"]["assigned"] and not x["original"]["assigned"]]
    lost = [x for x in known if x["original"]["assigned"] and not x["candidate"]["assigned"]]
    changed = [x for x in known if x["original"]["assigned"] and x["candidate"]["assigned"]
               and x["original"]["track"] != x["candidate"]["track"]]
    subgroups = {}
    for cat in sorted({x["candidate"]["category"] for x in known}):
        sub = [x for x in rows if x["candidate"]["category"] == cat]
        subgroups[cat] = {"original": _summ(_rule_counts(sub, "original")),
                          "candidate": _summ(_rule_counts(sub, "candidate"))}
    far = "FAR_SIDE_OVERLAP_VALIDATED_COURT"
    if far in subgroups:
        subgroups[far]["candidate"]["accuracy_among_assigned_ci"] = _boot(
            pm, "far_c_correct", "far_c_assigned", b, seed)
    by_condition = {}
    for cond in CONDITIONS:
        sub = [x for x in rows if cond in x["conditions"]]
        if sub:
            by_condition[cond] = {"original": _summ(_rule_counts(sub, "original")),
                                  "candidate": _summ(_rule_counts(sub, "candidate"))}
    players = {}
    for pl in sorted({x["player"] for x in known}):
        sub = [x for x in rows if x["player"] == pl]
        players[pl] = {"original": _summ(_rule_counts(sub, "original")),
                       "candidate": _summ(_rule_counts(sub, "candidate"))}
    per_match = {m: {"original": _summ(_rule_counts([x for x in rows if x["match"] == m],
                                                    "original")),
                     "candidate": _summ(_rule_counts([x for x in rows if x["match"] == m],
                                                     "candidate"))} for m in pm}
    truth_counts: Dict[str, int] = {}
    for x in rows:
        truth_counts[x["truth"]] = truth_counts.get(x["truth"], 0) + 1
    shares = [v["known"] / len(known) for v in pm.values()] if known else []
    return {
        "contacts": len(rows), "truth": truth_counts, "matches": len(pm),
        "independent_matches": len(pm),
        "known_hitter_contacts": len(known),
        "max_match_share_of_known_contacts": round(max(shares), 4) if shares else None,
        "far_side_subgroup_contacts": sum(1 for x in known
                                          if x["candidate"]["category"] == far),
        "rules": rules,
        "paired": {"coverage_difference": _paired(pm, "c_assigned", "o_assigned", "known", b,
                                                  seed),
                   "wrong_player_rate_difference": _paired(pm, "c_wrong", "o_wrong", "known",
                                                           b, seed)},
        "gained": {"n": len(gained),
                   "correct": sum(1 for x in gained if
                                  x["candidate"]["track"] == x["truth_track"]),
                   "accuracy": _boot(pm, "gained_correct", "gained", b, seed)},
        "lost": len(lost), "changed_track": len(changed),
        "subgroups": subgroups, "by_condition": by_condition,
        "per_match": per_match, "per_player": players,
        "interval_method": PROTOCOL["intervals"],
    }


# ------------------------------------------------------------------ the decision
def _lookup(report: Dict[str, Any], dotted: str):
    cur: Any = report
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def decide(report: Dict[str, Any], criteria: Dict[str, Any],
           distinct_people: Optional[int] = None) -> Dict[str, Any]:
    """INCOMPLETE until the owner has approved every value; then PASS only when every criterion
    holds on its declared bound."""
    missing = []
    if criteria.get("status") != "APPROVED" or not criteria.get("owner_approval_reference"):
        missing.append("CRITERIA_NOT_APPROVED_BY_THE_OWNER")
    rows = list(criteria.get("criteria") or []) + list(criteria.get("dataset_minimums") or [])
    missing += ["VALUE_NOT_SET:%s" % c["id"] for c in rows if c.get("value") is None]
    if missing:
        return {"verdict": INCOMPLETE, "missing": missing, "checks": {}}
    checks = {}
    for c in criteria.get("criteria") or []:
        m = _lookup(report, c["metric"])
        if isinstance(m, dict) and "ci95" in m:
            bound = (m["ci95"] or [None, None])[1 if c["op"] == "<=" else 0]
        else:
            bound = m if isinstance(m, (int, float)) else None
        if bound is None:
            checks[c["id"]] = False
            continue
        checks[c["id"]] = {"<=": bound <= c["value"], ">=": bound >= c["value"],
                           ">": bound > c["value"]}[c["op"]]
    for d in criteria.get("dataset_minimums") or []:
        v = distinct_people if d["metric"] == "distinct_people_per_session" else \
            report.get(d["metric"])
        checks[d["id"]] = v is not None and ({"<=": v <= d["value"],
                                              ">=": v >= d["value"]}[d["op"]])
    return {"verdict": PASS if all(checks.values()) else FAIL, "checks": checks,
            "failed": sorted(k for k, v in checks.items() if not v)}


# ------------------------------------------------------------------ the evaluation
def evaluate(gt: Any, records_by_session: Optional[Dict[str, Sequence[dict]]] = None, *,
             criteria: Optional[Dict[str, Any]] = None, access_log: str = ACCESS_LOG,
             b: int = BOOTSTRAP_B, **gates) -> Dict[str, Any]:
    """NOT_EVALUATED with every reason unless every gate passes; then both rules on the same
    contacts, the report, the decision, and one access-log entry (the single read)."""
    reasons = eligibility(gt, access_log=access_log, **gates)
    base = {"version": VERSION, "label": "NO VALIDATION HAS OCCURRED UNLESS status IS "
                                         "EVALUATED", "anchors_used": False}
    if reasons:
        return {**base, "status": NOT_EVALUATED, "reasons": reasons, "report": None,
                "decision": None}
    rows = []
    for s in gt["sessions"]:
        recs = (records_by_session or {}).get(s["session_id"])
        if recs is None:
            return {**base, "status": NOT_EVALUATED, "reasons": [
                "%s:RECORDS_NOT_SUPPLIED" % s["session_id"]], "report": None, "decision": None}
        rows += outcome_rows(s, recs)
    report = metrics(rows, b=b)
    people = min(len({(s.get("annotators") or {}).get(k) for k in
                      ("pass_1", "pass_2", "adjudicator")}) for s in gt["sessions"])
    decision = decide(report, criteria or DEFAULT_CRITERIA, people)
    os.makedirs(os.path.dirname(access_log) or ".", exist_ok=True)
    with open(access_log, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"at": datetime.datetime.now().astimezone().isoformat(
            timespec="seconds"), "sessions": [s["session_id"] for s in gt["sessions"]],
            "contacts": len(rows), "verdict": decision["verdict"]}, sort_keys=True) + "\n")
    return {**base, "status": EVALUATED, "reasons": [], "report": report, "decision": decision,
            "rows": rows}


# ------------------------------------------------------------------ today's status
def status(gt_path: Optional[str] = None, freeze_path: str = FREEZE_PATH,
           criteria_path: str = CRITERIA_PATH, rights_ledger: str = RIGHTS_LEDGER,
           registry_path: str = REVIEWER_REGISTRY, access_log: str = ACCESS_LOG,
           root: str = ROOT) -> Dict[str, Any]:
    """Read-only: why the evaluation cannot run today. Nothing is constructed that could write."""
    blockers = []
    fz = verify_freeze(freeze_path, root)
    if fz:
        blockers.append({"blocker": "FREEZE_NOT_VERIFIED", "detail": fz})
    if not gt_path or not os.path.isfile(gt_path):
        blockers.append({"blocker": "NO_ELIGIBLE_GROUND_TRUTH",
                         "detail": "no adjudicated court-side ground-truth file exists"})
    cleared = 0
    if os.path.isfile(rights_ledger):
        for line in open(rights_ledger, encoding="utf-8"):
            if line.strip():
                e = json.loads(line)
                cleared += int(e.get("decision") == "RIGHTS_CLEARED" and
                               "evaluation" in (e.get("permitted_uses") or []))
    if not cleared:
        blockers.append({"blocker": "NO_RIGHTS_CLEARED_FOOTAGE_FOR_EVALUATION",
                         "detail": "footage rights-review ledger: %s RIGHTS_CLEARED decisions "
                                   "permitting evaluation%s" % (
                                       cleared, "" if os.path.isfile(rights_ledger)
                                       else " (the ledger does not exist)")})
    reg = json.load(open(registry_path, encoding="utf-8")) if os.path.isfile(
        registry_path) else {}
    active = [r for r in reg.get("reviewers") or [] if r.get("status") == "ACTIVE"]
    ann = sum(1 for r in active if "contact_annotation" in (r.get("scope") or []))
    adj = sum(1 for r in active if "contact_adjudication" in (r.get("scope") or []))
    if ann < 2 or adj < 1:
        blockers.append({"blocker": "NOT_ENOUGH_REGISTERED_PEOPLE",
                         "detail": "active reviewers with contact_annotation: %d (2 needed); "
                                   "with contact_adjudication: %d (1 needed, distinct)"
                                   % (ann, adj)})
    crit = json.load(open(criteria_path, encoding="utf-8")) if os.path.isfile(
        criteria_path) else {}
    if crit.get("status") != "APPROVED":
        blockers.append({"blocker": "ACCEPTANCE_CRITERIA_NOT_APPROVED",
                         "detail": "status %s; owner values unset" % crit.get("status")})
    app_schema = os.path.join(root, "four_player_annotation", "schema.py")
    if os.path.isfile(app_schema) and "PERSON_BOX" not in open(app_schema,
                                                               encoding="utf-8").read():
        blockers.append({"blocker": "NO_TOOL_RECORDS_A_BLIND_HITTER_BOX_FOR_DOUBLES",
                         "detail": "the four-player annotation app records a hitter SLOT (A-D) "
                                   "and, only while AI output is shown, a tracker id; the "
                                   "protocol needs a box the annotator draws blind"})
    return {"version": VERSION, "status": NOT_EVALUATED,
            "label": "NO VALIDATION HAS OCCURRED", "final_reads": len(final_reads(access_log)),
            "blockers": blockers,
            "metrics": {k: NOT_EVALUATED for k in PROTOCOL["metrics"]}}

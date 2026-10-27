"""
Stroke events for the dashboard: the taxonomy declared, and nothing forced into it.

WHAT THIS MODULE IS
    A reader. `src/components/shot_classification.py` is the engine; it runs in the
    pipeline and writes a record per frame. This module reads those records, counts them
    by status, and shapes them for a screen. It classifies nothing.

THE THING A READER MOST NEEDS TO KNOW
    This build cannot name a badminton stroke, and that is a decision rather than a gap.

    `SHOT_LABEL_TAXONOMY.json` declares CLEAR, DROP, SMASH, DRIVE, LIFT, NET_SHOT and
    SERVE at level 3 with status INACTIVE. The classifier's active label set holds exactly
    one label, `SHOT_CANDIDATE`, whose truth condition is a statement about the RECORD
    ("the feature contract was satisfied") and not about the world ("a smash happened").
    The engine lists those names in `FORBIDDEN_SHOT_LABELS` and refuses to emit them.

    Activating one requires independent ground truth at the granularity the classifier
    operates on, plus an authority's approval. Neither exists. So this module declares the
    vocabulary — a coach should be able to see what the system is aiming at — and reports
    every name in it as INACTIVE, with the requirement each one is waiting on.

    A dashboard that showed "Smash 8" would be emitting a label three layers below it
    refuse to emit, over evidence that cannot distinguish a racket head from a shuttle.

NEVER FORCE AN EVENT INTO A CATEGORY
    An event whose features were absent is NOT_CLASSIFIABLE. One whose features were
    contradictory is AMBIGUOUS. Neither is folded into a stroke name, and neither is
    dropped from a count: an event that disappears from a chart makes the chart look
    complete.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import analysis_capability as CAP               # noqa: E402
from streamlit_app.services import analytics_service as AS                  # noqa: E402
from streamlit_app.services import shot_event_service as SE                 # noqa: E402

SERVICE_VERSION = "stroke_service/1"

# ==================================================== the declared vocabulary
#
# READ FROM `SHOT_LABEL_TAXONOMY.json`, NOT WRITTEN HERE.
#
# An earlier pass hardcoded nine names, three of which — HIGH_SERVE, LOW_SERVE and
# FLICK_SERVE — the taxonomy does not declare at all. Showing them as INACTIVE said
# something false: INACTIVE means "declared, awaiting activation", and a label the
# vocabulary has never contained is in a different and weaker state. It also omitted
# SERVE and DEFENCE, which the taxonomy does declare.
#
# So the list comes from the file. A label this dashboard cannot find there is reported
# as NOT_DECLARED, which is the honest answer to "how many smashes" for a name nobody has
# written down.
TAXONOMY_PATH = os.path.join(ROOT, "SHOT_LABEL_TAXONOMY.json")

NOT_DECLARED = "NOT_DECLARED"



def _player_shot_counts(records, names=None):
    """Per-player shot counts, keyed by persistent player when the analysis is resolved."""
    from streamlit_app.services import player_identity_service as PIDS
    return PIDS.player_shot_counts(records, names)

def _taxonomy_document() -> Dict[str, Any]:
    """The taxonomy file, or an empty document when it cannot be read."""
    import json

    try:
        with open(TAXONOMY_PATH, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return {}


def taxonomy_version() -> Optional[str]:
    """
    The version string the taxonomy declares for itself, or None if it declares none.

    Added so a consumer that has to record which taxonomy it used can ask this module
    instead of opening `SHOT_LABEL_TAXONOMY.json` for itself. A second reader of the same
    file is a second answer waiting to disagree with this one.
    """
    return _taxonomy_document().get("taxonomy_version")


def declared_labels() -> Dict[str, str]:
    """Every label the taxonomy declares, with the status it declares for it."""
    document = _taxonomy_document()
    return {name: str((entry or {}).get("status") or INACTIVE)
            for name, entry in (document.get("labels") or {}).items()}


def _level_labels(level: str) -> List[str]:
    document = _taxonomy_document()
    levels = document.get("levels") or {}
    return list((levels.get(level) or {}).get("labels") or [])


# Level 3 is where the badminton stroke names live. Split into the two groups the
# dashboard shows separately: a serve is not a rally stroke, and merging them would put
# SMASH and SERVE in one table as if they were alternatives to each other.
def _level_three() -> List[str]:
    return _level_labels("level_3")


def serve_labels() -> tuple:
    """
    The serve labels the taxonomy declares, RE-READ on every call.

    Deliberately a function rather than a module constant. A tuple computed at import
    time freezes the vocabulary for the life of the process: adding a label to the
    taxonomy would leave the dashboard showing the old list until somebody restarted it,
    and nothing on screen would say the list was stale.
    """
    return tuple(name for name in _level_three() if "SERVE" in name.upper())


def shot_labels() -> tuple:
    """The rally-stroke labels the taxonomy declares, re-read on every call."""
    return tuple(name for name in _level_three() if "SERVE" not in name.upper())


def stroke_taxonomy() -> tuple:
    """The whole level-3 vocabulary, serves last."""
    return shot_labels() + serve_labels()


class _LiveLabels(tuple):
    """
    A tuple that re-reads the taxonomy every time it is used.

    The module previously exported `SHOT_LABELS` and `SERVE_LABELS` as plain tuples, and
    several call sites and tests read them as constants. Making them live keeps those
    call sites working while removing the import-time freeze — the name still behaves
    like a tuple, and the contents come from the file at the moment of use.
    """

    def __new__(cls, source):
        instance = super().__new__(cls, source())
        instance._source = source                                     # noqa: SLF001
        return instance

    def _live(self):
        return tuple(self._source())

    def __iter__(self):
        return iter(self._live())

    def __len__(self):
        return len(self._live())

    def __getitem__(self, item):
        return self._live()[item]

    def __contains__(self, item):
        return item in self._live()

    def __eq__(self, other):
        return self._live() == tuple(other) if isinstance(other, (tuple, list)) \
            else NotImplemented

    def __hash__(self):
        return hash(self._live())

    def __add__(self, other):
        return self._live() + tuple(other)

    def __repr__(self):
        return repr(self._live())


SERVE_LABELS = _LiveLabels(serve_labels)
SHOT_LABELS = _LiveLabels(shot_labels)
STROKE_TAXONOMY = _LiveLabels(stroke_taxonomy)

# Names a brief may ask about that the taxonomy has never declared. Reported so the
# distinction between "declared and inactive" and "not in the vocabulary" stays visible.
UNDECLARED_SERVE_SUBTYPES = ("HIGH_SERVE", "LOW_SERVE", "FLICK_SERVE")

ACTIVE = "ACTIVE"
INACTIVE = "INACTIVE"
UNAVAILABLE = "UNAVAILABLE"
NOT_VALIDATED_STATE = "NOT_VALIDATED"
POLICY_NOT_LOCKED = "POLICY_NOT_LOCKED"

LABEL_STATES = (ACTIVE, INACTIVE, UNAVAILABLE, NOT_VALIDATED_STATE, POLICY_NOT_LOCKED)

# The five conditions a stroke label must satisfy before it may be emitted. All five are
# required; none is weighted, and there is no partial credit.
#
# `policy_authority` is the one that no amount of data can satisfy. It needs a named
# human to approve the label set, and it is listed explicitly so that three satisfied
# input conditions are never read as "nearly active".
STROKE_ACTIVATION_REQUIREMENTS = {
    "trajectory": True,
    "contact_validation": True,
    "player_association": True,
    "classification_validation": True,
    "policy_authority": True,
}

ACTIVATION_LABELS = {
    "trajectory": "validated shuttle trajectory",
    "contact_validation": "validated contact detection",
    "player_association": "validated player association",
    "classification_validation": "validated stroke classification",
    "policy_authority": "an approved stroke label policy",
}

NEVER_SILENTLY_PROMOTED = (
    "A label is never promoted to ACTIVE by data arriving. Every condition must hold AND "
    "a named authority must approve the label set, because a classifier evaluated "
    "against a boundary it also uses to label is evaluated against itself.")

# What the engine may actually emit, plus the three outcomes that are not stroke names.
SHOT_CANDIDATE = "SHOT_CANDIDATE"
UNKNOWN = "UNKNOWN"
AMBIGUOUS = "AMBIGUOUS"
NOT_CLASSIFIABLE = "NOT_CLASSIFIABLE"

NON_STROKE_OUTCOMES = (UNKNOWN, AMBIGUOUS, NOT_CLASSIFIABLE)

# Per-event classification status, in the dashboard's shared vocabulary.
MEASURED = "MEASURED"
INFERRED = "INFERRED"

STATUS_GLYPH = {MEASURED: "🟢", INFERRED: "◐", AMBIGUOUS: "⚠️",
                NOT_CLASSIFIABLE: "—", UNKNOWN: "?"}

TAXONOMY_IS_NOT_PERMISSION = (
    "A taxonomy is a vocabulary. An active label set is a permission. Every badminton "
    "stroke name below is declared so a future corpus has somewhere to attach, and none "
    "of them may be emitted by this build.")

ACTIVATION_REQUIREMENT = (
    "Independent ground truth for this label, at the granularity the classifier operates "
    "on, approved by a named authority.")

NOT_VALIDATED = (
    "Stroke classification has not been validated against independent ground truth.")


# ==================================================== the taxonomy, with its status
def taxonomy(records: Optional[Sequence[dict]] = None) -> List[Dict[str, Any]]:
    """
    Every declared stroke name, its status, what it is waiting on, and why.

    The `reason` is derived from the CURRENT analysis where it can be — a reader looking
    at a video with no shuttle trajectory should be told that, not only that the label is
    inactive in principle. The policy condition is unconditional and is named last,
    because it is the one that would still block activation if every input arrived.
    """
    checked = activation_state(records)
    unmet = [name for name, met in checked["conditions"].items() if not met]
    reason = _activation_reason(checked)
    declared = declared_labels()
    return [{"label": label,
             "status": declared.get(label, NOT_DECLARED),
             "level": "badminton stroke name",
             "activation_requirement": ACTIVATION_REQUIREMENT,
             "unmet_conditions": unmet,
             "reason": reason}
            for label in STROKE_TAXONOMY]


# ==================================================== why a category is unusable
#
# SIX STATES, NEVER COLLAPSED INTO "NOT AVAILABLE".
#
# They are not synonyms and they do not have the same remedy:
#
#   NOT_DECLARED                     the label is not in the vocabulary. Someone must
#                                    add it before it can even be inactive.
#   DECLARED_INACTIVE                declared, awaiting an authority's activation.
#   INPUT_UNAVAILABLE                active, but the measurements it needs are absent.
#   PLAYER_ATTRIBUTION_UNAVAILABLE   classifiable, but no event can be assigned to a
#                                    player — a MATCH count may still be honest.
#   NOT_VALIDATED                    everything present, nothing checked against truth.
#   DECLARED_ACTIVE                  usable.
#
# A reader told only "not available" cannot tell which of these they are looking at, and
# the fourth one is the difference between "we cannot count smashes" and "we can count
# them but not say whose they were".
NOT_DECLARED_STATE = "NOT_DECLARED"
DECLARED_INACTIVE = "DECLARED_INACTIVE"
# The input gate, split by WHICH input is absent. One "INPUT_UNAVAILABLE" would tell a
# reader to go looking without saying what for, and the three have different fixes:
# a trajectory needs the shuttle tracked across frames, a contact needs the contact
# layer to fire, and a feature needs the contract satisfied once both exist.
TRAJECTORY_UNAVAILABLE = "TRAJECTORY_UNAVAILABLE"
CONTACT_UNAVAILABLE = "CONTACT_UNAVAILABLE"
FEATURE_UNAVAILABLE = "FEATURE_UNAVAILABLE"
PLAYER_ATTRIBUTION_UNAVAILABLE = "PLAYER_ATTRIBUTION_UNAVAILABLE"
NOT_VALIDATED_GATE = "NOT_VALIDATED"
DECLARED_ACTIVE = "DECLARED_ACTIVE"

# Retained so callers written against the coarse gate keep working; it is never returned.
INPUT_UNAVAILABLE = "INPUT_UNAVAILABLE"

INPUT_GATES = (TRAJECTORY_UNAVAILABLE, CONTACT_UNAVAILABLE, FEATURE_UNAVAILABLE)

GATES = (NOT_DECLARED_STATE, DECLARED_INACTIVE, TRAJECTORY_UNAVAILABLE,
         CONTACT_UNAVAILABLE, FEATURE_UNAVAILABLE, PLAYER_ATTRIBUTION_UNAVAILABLE,
         NOT_VALIDATED_GATE, DECLARED_ACTIVE)

# Scope. A category can be usable for the match and not for a player: the events exist,
# and nothing says whose they were.
MATCH = "MATCH"
PLAYER = "PLAYER"
SCOPES = (MATCH, PLAYER)

GATE_REASON = {
    NOT_DECLARED_STATE:
        "{label} is not declared in the current shot taxonomy, so it has no status to "
        "activate and no count to report.",
    DECLARED_INACTIVE:
        "{label} is declared in the taxonomy but is not currently an active "
        "classification category, so no {lower} count is produced.",
    TRAJECTORY_UNAVAILABLE:
        "{label} is active, but no shuttle trajectory support was measured for this "
        "analysis, and its classification requires one.",
    CONTACT_UNAVAILABLE:
        "{label} is active, but no contact event was detected in this analysis, and its "
        "classification requires one.",
    FEATURE_UNAVAILABLE:
        "{label} is active and its inputs exist, but the shot feature contract was not "
        "satisfied for any event in this analysis.",
    PLAYER_ATTRIBUTION_UNAVAILABLE:
        "{label} events exist, but the current analysis cannot reliably assign them to a "
        "player. A match-level count is still available.",
    NOT_VALIDATED_GATE:
        "{label} classification has not been validated against independent ground truth.",
    DECLARED_ACTIVE: "",
}


def evaluate(label: str,
             records: Optional[Sequence[dict]] = None,
             per_player: bool = False) -> Dict[str, Any]:
    """
    Which gate this category stops at, and why — evaluated in order, first failure wins.

    `per_player` adds the attribution gate. A match-level count can be honest without
    attribution: the events were classified, and nobody is being told whose they were.
    A player-level count cannot.
    """
    declared = declared_labels()
    inputs = CAP.inputs(records)
    attribution = attribution_state(records)
    events_found = events(records)
    # The per-event chain, which is what the classifier actually consumes. The old gate
    # asked `inputs["trajectory"]`, i.e. `shuttle.temporal_support`, which is written
    # only by `shuttle_temporal_filter` — a component shipped DISABLED on measured
    # evidence and read by nothing downstream. It reported TRAJECTORY_UNAVAILABLE on
    # every analysis in this repository, including ones whose events carry fully
    # measured shuttle motion.
    chain_state = SE.chain(records)

    if label not in declared:
        gate = NOT_DECLARED_STATE
    elif declared[label] != "ACTIVE":
        gate = DECLARED_INACTIVE
    elif not events_found:
        # An active category with no classified event. Which LINK is missing is the
        # useful answer, and the three have different fixes.
        gate = (TRAJECTORY_UNAVAILABLE if not inputs["shuttle"]["frames_with"]
                else CONTACT_UNAVAILABLE if not chain_state["events"]
                else FEATURE_UNAVAILABLE)
    elif per_player and not attribution["available"]:
        gate = PLAYER_ATTRIBUTION_UNAVAILABLE
    else:
        gate = DECLARED_ACTIVE

    return {
        "service_version": SERVICE_VERSION,
        "label": label,
        "display": label.replace("_", " ").title(),
        "scope": PLAYER if per_player else MATCH,
        "gate": gate,
        "declared": label in declared,
        "taxonomy_status": declared.get(label, NOT_DECLARED),
        "usable": gate == DECLARED_ACTIVE,
        "reason": GATE_REASON[gate].format(
            label=label.replace("_", " ").title(),
            lower=label.replace("_", " ").lower()),
        "evidence": {
            # Kept, and no longer the trajectory gate's input: it is the count of frames
            # carrying `shuttle.temporal_support`, which is 0 on every analysis here
            # because the filter that writes it ships disabled.
            "temporal_support_frames": inputs["trajectory"]["frames_with"],
            "trajectory_events_available": chain_state["trajectory_available"],
            "trajectory_states": chain_state["trajectory"],
            "contact_frames": inputs["contact_frame"]["frames_with"],
            "contact_events": chain_state["events"],
            "shuttle_frames": inputs["shuttle"]["frames_with"],
            "frames_total": inputs["shuttle"]["frames_total"],
            "events": len(events_found),
            "attribution": attribution["status"],
            "attribution_events": chain_state["attribution"],
        },
        "gates": GATES,
    }


def evaluate_category(analysis: Optional[Dict[str, Any]] = None,
                      category: str = "",
                      scope: str = MATCH,
                      records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    The documented entry point: one category, one scope, evaluated against this analysis.

    `scope` is MATCH or PLAYER. The distinction is not cosmetic — a category can be
    usable for the match and blocked for a player, because the events exist and nothing
    says whose they were.
    """
    if records is None and analysis is not None:
        from streamlit_app.services import pipeline_service as PS
        records = PS.frame_records(analysis.get("session_id"))
    return evaluate(category, records, per_player=(scope == PLAYER))


def match_count(category: str,
                records: Optional[Sequence[dict]] = None) -> Optional[int]:
    """
    The measured match-level count for a category, or None where there is no count.

    Read from the events the classifier emitted, never summed from player rows: a match
    total assembled by adding per-player counts would be a figure no analytics layer
    publishes, and it would silently exclude every unattributed event.
    """
    gate = evaluate(category, records, per_player=False)
    if not gate["usable"]:
        return None
    return len([e for e in events(records) if e["stroke"] == category
                or category == SHOT_CANDIDATE])


def label_rows(labels: Sequence[str],
               records: Optional[Sequence[dict]] = None,
               per_player: bool = False) -> List[Dict[str, Any]]:
    """
    One row per label: its count, its status, and why there is no count.

    The count is **None** for every label in this build, and that is not a zero. A zero
    would say the classifier looked and found none; None says the category was never
    active for it to look with.
    """
    declared = declared_labels()
    rows = []
    for label in labels:
        status = declared.get(label, NOT_DECLARED)
        gate = evaluate(label, records, per_player=per_player)
        # A usable category could carry a count. None does on this build, so the count
        # stays None — and None is never rendered as 0, because 0 would say the
        # classifier looked and found none.
        rows.append({
            "label": label,
            "display": gate["display"],
            "count": None,
            "count_display": "—",
            "status": status,
            "gate": gate["gate"],
            "usable": gate["usable"],
            "measured": False,
            "reason": gate["reason"],
        })
    return rows


def shot_rows(records: Optional[Sequence[dict]] = None,
              per_player: bool = False) -> List[Dict[str, Any]]:
    """The rally strokes, as the taxonomy declares them."""
    return label_rows(SHOT_LABELS, records, per_player)


def serve_rows(records: Optional[Sequence[dict]] = None,
               per_player: bool = False) -> List[Dict[str, Any]]:
    """
    The serve labels, kept separate from the rally strokes.

    The taxonomy declares one — `SERVE`. The three subtypes a coach might expect
    (high, low, flick) are NOT in the vocabulary, and are listed after it as
    NOT_DECLARED rather than silently omitted: a reader looking for "flick serve" should
    be told the system has no such label, not shown a table that quietly lacks it.
    """
    return label_rows(tuple(SERVE_LABELS) + UNDECLARED_SERVE_SUBTYPES, records,
                      per_player)


def _activation_reason(checked: Dict[str, Any]) -> str:
    missing = [ACTIVATION_LABELS[name]
               for name, met in checked["conditions"].items() if not met]
    if not missing:
        return ("Every activation condition is satisfied. Activation still requires a "
                "named authority to approve the label set.")
    return f"{_join(missing)} {'is' if len(missing) == 1 else 'are'} not available."


def _join(parts: Sequence[str]) -> str:
    parts = list(parts)
    if len(parts) == 1:
        return parts[0]
    return ", ".join(parts[:-1]) + " and " + parts[-1]


def activation_state(records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    The five conditions a stroke label must satisfy, evaluated against this analysis.

    Reported as a structure rather than a boolean so a refusal can name which condition
    failed. `policy_authority` is the one that cannot be satisfied by data: it needs a
    named human to approve the label set, and it is listed so nobody reads three green
    ticks as "nearly active".
    """
    parts = CAP.inputs(records)
    contact = CAP.contact_capability(records)

    conditions = {
        "trajectory": parts["trajectory"]["state"] in (CAP.AVAILABLE, CAP.LIMITED),
        "contact_validation": False,
        "player_association": False,
        "classification_validation": False,
        "policy_authority": False,
    }
    return {
        "service_version": SERVICE_VERSION,
        "conditions": conditions,
        "requirements": dict(STROKE_ACTIVATION_REQUIREMENTS),
        "all_met": all(conditions.values()),
        "state": POLICY_NOT_LOCKED,
        "detail": {
            "trajectory": parts["trajectory"]["state"],
            "contact_validation": ("contact detection accuracy is NOT_MEASURED and the "
                                   "layer is DO_NOT_SHIP_ENABLED"),
            "player_association": ("player-racket attribution accuracy is NOT_MEASURED "
                                   "and its ground-truth corpus was contaminated"),
            "classification_validation": ("no independent ground truth exists at the "
                                          "granularity the classifier operates on"),
            "policy_authority": "no authority has approved a stroke label set",
        },
        "contact_state": contact["state"],
        "never_silently_promoted": NEVER_SILENTLY_PROMOTED,
    }


def active_labels() -> List[str]:
    """What this build may actually emit. One label, and it describes a record."""
    return [SHOT_CANDIDATE]


# ==================================================== events
def _status_of(prediction: Dict[str, Any]) -> str:
    """
    One event's classification status, in the dashboard's vocabulary.

    Mapped from the engine's own status words rather than re-derived from the payload: a
    second reading of what CANDIDATE means would eventually disagree with the layer that
    wrote it.
    """
    raw = str(prediction.get("status") or "").upper()
    if raw in ("HIGH_EVIDENCE",):
        return MEASURED
    if raw in ("CANDIDATE",):
        return INFERRED
    if raw in ("AMBIGUOUS",):
        return AMBIGUOUS
    if raw in ("UNAVAILABLE", "MISSING_FEATURES", "REJECTED"):
        return NOT_CLASSIFIABLE
    return UNKNOWN


def events(records: Optional[Sequence[dict]] = None,
           names: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
    """
    Every stroke event the engine emitted, shaped for a table.

    The `stroke` field is the engine's own predicted label — `SHOT_CANDIDATE_NOT_VALIDATED`
    on this build — never a badminton stroke name, because the engine emits none.
    """
    frames = list(records or [])
    # The per-event JOIN, not the per-frame classification block alone. Reading the
    # classifier's block by itself is what left `track_id` permanently None: the block
    # carries the label and the event id, and the track lives in the attribution block
    # beside it. Nothing joined the two, so no event could ever name a player.
    by_event = {e["event_id"]: e for e in SE.shot_events(frames, names)}
    from streamlit_app.services import player_identity_service as PIDS
    owners = PIDS.persistent_index(frames)

    out = []
    for prediction in AS.shot_predictions(frames):
        event = by_event.get(prediction.get("event_id")) or {}
        # ONLY an ATTRIBUTED event carries a track. An ambiguous one keeps its place in
        # the list and names nobody.
        track = PIDS.owner_key(event, owners) if event.get("attributed") else None
        out.append({
            "frame_index": prediction.get("frame_index"),
            "timestamp_seconds": prediction.get("timestamp_seconds"),
            "player": (names or {}).get(track) if track else None,
            "track_id": track,
            "stroke": prediction.get("predicted_label") or UNKNOWN,
            "status": _status_of(prediction),
            "glyph": STATUS_GLYPH.get(_status_of(prediction), "?"),
            "engine_status": prediction.get("status"),
            "evidence_id": prediction.get("evidence_id") or prediction.get("event_id"),
            "attribution_status": event.get("attribution_status"),
            "trajectory_status": (event.get("trajectory") or {}).get("status"),
            "is_named_stroke": False,
        })
    return out


def summary(records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    The headline counts, or None where a count would be an invention.

    Every bucket is reported even when it is empty, because a bucket that vanishes makes
    the remaining ones look like the whole picture.
    """
    capability = CAP.stroke_capability(records)
    if not capability["countable"]:
        return {
            "service_version": SERVICE_VERSION,
            "available": False,
            "capability": capability,
            "total": None, "classified": None, "measured": None, "inferred": None,
            "ambiguous": None, "not_classifiable": None,
            "message": ("The current analysis does not provide sufficient measured "
                        "racket, shuttle, trajectory or contact information to classify "
                        "badminton strokes."),
            "not_validated": NOT_VALIDATED,
        }

    found = events(records)
    by_status = {status: len([e for e in found if e["status"] == status])
                 for status in (MEASURED, INFERRED, AMBIGUOUS, NOT_CLASSIFIABLE,
                                UNKNOWN)}
    return {
        "service_version": SERVICE_VERSION,
        "available": True,
        "capability": capability,
        "total": len(found),
        # "Classified" means the engine reached a decision it was permitted to emit. It
        # does NOT mean a stroke was named, because no stroke name is emittable here.
        "classified": by_status[MEASURED] + by_status[INFERRED],
        "measured": by_status[MEASURED],
        "inferred": by_status[INFERRED],
        "ambiguous": by_status[AMBIGUOUS],
        "not_classifiable": by_status[NOT_CLASSIFIABLE],
        "unknown": by_status[UNKNOWN],
        "named_strokes": None,
        "why_no_named_strokes": capability["why_no_named_strokes"],
        "message": "",
        "not_validated": NOT_VALIDATED,
    }


def distribution(records: Optional[Sequence[dict]] = None) -> List[Dict[str, Any]]:
    """
    Events grouped by the label the engine emitted, with uncertainty as its own rows.

    Unknown, ambiguous and not-classifiable are categories, not omissions. Charting only
    the confident rows would show a clean distribution over a minority of the events.
    """
    found = events(records)
    if not found:
        return []
    buckets: Dict[str, Dict[str, Any]] = {}
    for event in found:
        key = event["stroke"] if event["status"] in (MEASURED, INFERRED) \
            else event["status"]
        row = buckets.setdefault(key, {"label": key, "count": 0, "statuses": set()})
        row["count"] += 1
        row["statuses"].add(event["status"])
    rows = []
    for key, row in buckets.items():
        rows.append({"label": key, "count": row["count"],
                     "status": sorted(row["statuses"])[0],
                     "glyph": STATUS_GLYPH.get(sorted(row["statuses"])[0], "?"),
                     "is_uncertainty_bucket": key in NON_STROKE_OUTCOMES})
    return sorted(rows, key=lambda r: (-r["count"], r["label"]))


def timeline(records: Optional[Sequence[dict]] = None,
             names: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
    """
    Events in time order, each carrying its status so the four never merge.

    Timestamped events are sorted and the untimed ones follow, rather than sorting with
    an `or 0` sentinel. The sentinel was safe here — a sort key is not a measurement —
    but `or 0` anywhere in a service that reports counts is a pattern worth not having,
    because the next use of it will be the one that turns an absence into a zero.
    """
    found = events(records, names)
    timed = [e for e in found if e["timestamp_seconds"] is not None]
    untimed = [e for e in found if e["timestamp_seconds"] is None]
    return sorted(timed, key=lambda e: e["timestamp_seconds"]) + untimed


# ==================================================== contact frames
def contact_frames(records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    Contact events, with an inferred contact never called a measured one.

    The engine's own statuses are carried through. `CONTACT_EVENT_CANDIDATE` is an
    inference from proximity and timing; calling it MEASURED would erase the distinction
    the contact layer was built to preserve, in a repository where the shuttle detector is
    documented to fire on a racket head.
    """
    capability = CAP.contact_capability(records)
    found = AS.contact_events(list(records or []))
    shaped = []
    for event in found:
        raw = str(event.get("status") or "").upper()
        status = (INFERRED if raw == "CONTACT_EVENT_CANDIDATE"
                  else AMBIGUOUS if raw == "CONTACT_EVENT_AMBIGUOUS"
                  else NOT_CLASSIFIABLE)
        shaped.append({
            "event_id": event.get("event_id"),
            "frame_index": event.get("start_frame"),
            "timestamp_seconds": event.get("timestamp_seconds"),
            "status": status,
            "glyph": STATUS_GLYPH.get(status, "?"),
            "engine_status": event.get("status"),
            "reason": ("Closest available trajectory intersection."
                       if status == INFERRED else
                       "The supporting evidence did not agree."),
        })
    return {
        "service_version": SERVICE_VERSION,
        "capability": capability,
        "available": bool(capability["countable"]),
        "events": shaped,
        "count": len(shaped) if capability["countable"] else None,
        "message": ("Contact frames are not available in this analysis."
                    if not capability["countable"] else ""),
        "not_confirmed": capability["not_confirmed"],
    }


# ==================================================== attribution
# THE VOCABULARY IS THE PIPELINE'S, NOT THIS MODULE'S.
#
# `perception_schema.ATTRIBUTION_STATUSES` is ("ATTRIBUTED", "AMBIGUOUS", "REJECTED",
# "UNAVAILABLE"). This module used to declare its available status as the string
# "AVAILABLE", which the attribution layer has never emitted — so the available branch
# was unreachable, and seven genuinely ATTRIBUTED events across two stored analyses were
# discarded in silence while the page said attribution was unavailable for everything.
#
# Imported rather than re-typed (see the import at the top), so they cannot drift apart.
ATTRIBUTION_AVAILABLE = SE.ATTRIBUTED
ATTRIBUTION_UNAVAILABLE = SE.UNAVAILABLE
ATTRIBUTION_AMBIGUOUS = SE.AMBIGUOUS
ATTRIBUTION_REJECTED = SE.REJECTED
ATTRIBUTION_NOT_VALIDATED = "NOT_VALIDATED"
ATTRIBUTION_STATUSES = SE.ATTRIBUTION_STATUSES

ATTRIBUTION_REFUSAL = (
    "Shot event attribution is not available for this analysis, so no shot event is "
    "assigned to a player.")

ATTRIBUTION_PARTIAL = (
    "Some shot events in this analysis are attributed to a player and some are not. An "
    "unattributed or ambiguous event is counted for the match and for nobody.")


def attribution_state(records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    Whether a shot event may be attributed to a player at all.

    Read from the attribution layer's own per-frame status rather than inferred from
    whether a track id happens to be present: a populated field is not a validated
    attribution, and this layer is DO_NOT_SHIP_ENABLED with accuracy NOT_MEASURED.

    Anything other than a clean AVAILABLE means the dashboard says so instead of naming
    a player. "Aarav hit a smash" is the sentence this gate exists to prevent, and it
    would be wrong twice over — the attribution and the stroke name are both unavailable.
    """
    frames = list(records or [])
    states = []
    for frame in frames:
        block = ((frame.get("experimental_analytics") or {})
                 .get("contact_event_attribution") or {})
        status = str(block.get("status") or "")
        if status:
            states.append(status)

    usable = [s for s in states if s == ATTRIBUTION_AVAILABLE]
    # The per-status breakdown, so the panel can say "0 available / 2 ambiguous /
    # 298 unavailable" rather than one word. Two ambiguous frames and 298 unavailable
    # ones are a different situation from 300 unavailable, and the reader can see which.
    breakdown: Dict[str, int] = {}
    for state in states:
        breakdown[state] = breakdown.get(state, 0) + 1

    # PER EVENT as well as per frame. The frame breakdown is dominated by the ~800 frames
    # that carry no event at all and are therefore UNAVAILABLE about nothing; the event
    # breakdown is the one that answers "can any player be given a count".
    events_breakdown: Dict[str, int] = {}
    for event in SE.shot_events(frames):
        key = event["attribution_status"] or SE.NOT_EVALUATED
        events_breakdown[key] = events_breakdown.get(key, 0) + 1

    return {
        "service_version": SERVICE_VERSION,
        "status": (ATTRIBUTION_AVAILABLE if usable else
                   ATTRIBUTION_AMBIGUOUS if ATTRIBUTION_AMBIGUOUS in states else
                   ATTRIBUTION_UNAVAILABLE),
        "available": bool(usable),
        "frames_seen": len(states),
        "frames_available": len(usable),
        "breakdown": breakdown,
        "events": events_breakdown,
        "events_attributed": events_breakdown.get(ATTRIBUTION_AVAILABLE, 0),
        "message": "" if usable else ATTRIBUTION_REFUSAL,
        "never_named": ("A shot event is never attributed to the nearest player, the "
                        "last player to move, or the player whose racket was closest."),
        "not_validated": ("Player attribution for contact events is experimental; its "
                          "accuracy is not measured and its ground-truth corpus was "
                          "found contaminated."),
    }


def candidates_by_player(records: Optional[Sequence[dict]] = None,
                         names: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """
    Shot candidates, per player where attribution allows it and pooled where it does not.

    A SHOT CANDIDATE IS NOT A STROKE. It means an event record reached the classifier and
    satisfied the feature contract. It is never renamed, never counted under a stroke
    category, and never split across categories.
    """
    found = events(records, names)
    attribution = attribution_state(records)
    gate = evaluate(SHOT_CANDIDATE, records, per_player=False)

    # THREE STATES, NOT TWO.
    #
    #   detected 0   the detector ran on this analysis and found none — a measurement
    #   MISSING      the detector could run but produced nothing for this analysis
    #   UNAVAILABLE  no frames at all; there was nothing to run on
    #
    # Collapsing the first into the others loses a real result; collapsing the others
    # into the first invents one.
    if not records:
        detection = UNAVAILABLE
    elif gate["gate"] in (TRAJECTORY_UNAVAILABLE, CONTACT_UNAVAILABLE,
                          FEATURE_UNAVAILABLE):
        detection = "MISSING"
    else:
        detection = MEASURED

    total = len(found) if detection == MEASURED else None

    if not attribution["available"]:
        return {
            "service_version": SERVICE_VERSION,
            "attributed": False,
            "attribution": attribution,
            "detection": detection,
            # The MATCH count survives the attribution failure: the events happened, and
            # nobody is being told whose they were. Hiding it would lose a real
            # measurement to a limitation of a different layer.
            "total": total,
            "rows": [],
            "excluded": _player_shot_counts(records, names)["excluded"],
            "excluded_rows": SE.player_shot_counts(records,
                                                   names)["excluded_rows"],
            "message": attribution["message"],
            "is_not_a_stroke": IS_NOT_A_STROKE,
        }

    counts: Dict[str, int] = {}
    for event in found:
        track = event.get("track_id")
        if track:
            counts[track] = counts.get(track, 0) + 1
    # What did NOT reach a player row, per reason. Reported rather than dropped: the
    # per-player rows plus these must account for every event in `total`.
    counted = SE.player_shot_counts(records, names)
    excluded, excluded_rows = counted["excluded"], counted["excluded_rows"]
    return {
        "service_version": SERVICE_VERSION,
        "attributed": True,
        "attribution": attribution,
        "detection": detection,
        "total": total,
        # `player` is None, never the track id, when the map has no name for this track.
        # A raw `track_9` on a coach's screen is an internal identifier presented as a
        # person; the view renders the absence instead, and the id stays in the row for
        # Advanced Details.
        "rows": [{"track_id": track, "player": (names or {}).get(track),
                  "candidates": count}
                 for track, count in sorted(counts.items())],
        "excluded": excluded,
        "excluded_rows": excluded_rows,
        "message": "",
        "is_not_a_stroke": IS_NOT_A_STROKE,
    }


IS_NOT_A_STROKE = (
    "A shot candidate means an event record satisfied the feature contract. It is not a "
    "smash, a drop, a clear, a drive, a lift or a net shot, and it is never mapped into "
    "one.")


# ==================================================== match distribution
MATCH_TOTAL_UNAVAILABLE = (
    "Match total not available from current analytics. No analytics layer publishes a "
    "per-category match total, and adding two players' counts inside the dashboard would "
    "produce a figure no measurement layer stands behind.")


def match_distribution(records: Optional[Sequence[dict]] = None,
                       names: Optional[Dict[str, str]] = None,
                       labels: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """
    The per-category match table, with every cell reporting its own state.

    The TOTAL column is present only if an analytics layer publishes one. None does, so
    it is reported as unavailable rather than computed here — `player_1 + player_2` is
    arithmetic on measurements, and this layer does none.
    """
    rows = label_rows(labels if labels is not None else SHOT_LABELS, records)
    players = list((names or {}).values())
    for row in rows:
        # Every player's cell carries the same state as the category, because the
        # category is inactive for all of them. A per-player 0 would imply the classifier
        # ran for that player and found none.
        row["players"] = {player: {"count": None, "display": "—",
                                   "status": row["status"]} for player in players}
        row["total"] = None
        row["total_display"] = "—"
    return {
        "service_version": SERVICE_VERSION,
        "rows": rows,
        "players": players,
        "total_available": False,
        "total_message": MATCH_TOTAL_UNAVAILABLE,
        "attribution": attribution_state(records),
    }


# ==================================================== comparison
COMPARABLE = "COMPARABLE"
CATEGORY_UNAVAILABLE = "CATEGORY_UNAVAILABLE"
ONE_PLAYER_MISSING = "ONE_PLAYER_MISSING"
BOTH_MISSING = "BOTH_MISSING"

NO_RANKING_UNASKED = (
    "A comparison states two measured values and their difference. It ranks only when a "
    "reader asks which is larger, and even then it describes measured events rather than "
    "playing ability.")


def compare_category(label: str, label_a: str, label_b: str,
                     records: Optional[Sequence[dict]] = None,
                     ranked: bool = False) -> Dict[str, Any]:
    """
    Two players on one category, or the reason there is nothing to compare.

    The category gate is checked FIRST. Comparing an inactive category would produce
    "0 versus 0", which reads as two players who never smashed rather than as a category
    nobody can count.

    `ranked` is only true when the reader asked which is larger. Unasked, the comparison
    states both values and the difference and stops — the difference is a measurement,
    "better" is not.
    """
    gate = evaluate(label, records, per_player=True)
    if not gate["usable"]:
        return {
            "service_version": SERVICE_VERSION,
            "label": label, "display": gate["display"],
            "status": CATEGORY_UNAVAILABLE,
            "comparable": False,
            "counts": {label_a: None, label_b: None},
            "difference": None,
            "sentences": [gate["reason"]],
            "no_ranking_unasked": NO_RANKING_UNASKED,
        }

    # Reachable only once a category is active AND attributable. Counts come from the
    # attributed events; neither side is defaulted to zero.
    per_player = candidates_by_player(records)
    counts = {row["player"]: row["candidates"] for row in per_player.get("rows") or []}
    value_a, value_b = counts.get(label_a), counts.get(label_b)

    if value_a is None and value_b is None:
        return {
            "service_version": SERVICE_VERSION,
            "label": label, "display": gate["display"],
            "status": BOTH_MISSING, "comparable": False,
            "counts": {label_a: None, label_b: None}, "difference": None,
            "sentences": [f"{gate['display']} comparison is not available because "
                          f"player-attributed measurements are not available."],
            "no_ranking_unasked": NO_RANKING_UNASKED,
        }
    if value_a is None or value_b is None:
        present, absent = ((label_a, label_b) if value_a is not None
                           else (label_b, label_a))
        return {
            "service_version": SERVICE_VERSION,
            "label": label, "display": gate["display"],
            "status": ONE_PLAYER_MISSING, "comparable": False,
            "counts": {label_a: value_a, label_b: value_b}, "difference": None,
            "sentences": [f"{gate['display']} events are available for {present} but are "
                          f"not available for {absent}, so a complete comparison cannot "
                          f"be made from this analysis."],
            "no_ranking_unasked": NO_RANKING_UNASKED,
        }

    difference = abs(value_a - value_b)
    sentences = [
        f"{label_a} recorded {value_a} measured {gate['display'].lower()} "
        f"event{'' if value_a == 1 else 's'}.",
        f"{label_b} recorded {value_b} measured {gate['display'].lower()} "
        f"event{'' if value_b == 1 else 's'}.",
        f"The measured difference was {difference} "
        f"event{'' if difference == 1 else 's'}.",
    ]
    if ranked and value_a != value_b:
        more, fewer = ((label_a, label_b) if value_a > value_b
                       else (label_b, label_a))
        high, low = max(value_a, value_b), min(value_a, value_b)
        sentences.append(
            f"{more} recorded more measured {gate['display'].lower()} events in this "
            f"analysis: {high} compared with {fewer}'s {low}. This describes measured "
            f"classified events and does not establish overall playing ability.")

    return {
        "service_version": SERVICE_VERSION,
        "label": label, "display": gate["display"],
        "status": COMPARABLE, "comparable": True,
        "counts": {label_a: value_a, label_b: value_b},
        "difference": difference,
        "sentences": sentences,
        "no_ranking_unasked": NO_RANKING_UNASKED,
    }


# ==================================================== per player
def for_player(records: Optional[Sequence[dict]] = None,
               track_id: Optional[str] = None,
               label: str = "") -> Dict[str, Any]:
    """
    One player's stroke events, or an honest absence.

    Attribution of an event to a player is itself DO_NOT_SHIP_ENABLED with accuracy
    NOT_MEASURED, so an event with no attributed track is reported as unattributed rather
    than assigned to whoever is nearest.
    """
    found = [e for e in events(records) if e["track_id"] == track_id]
    unattributed = [e for e in events(records) if e["track_id"] is None]
    capability = CAP.stroke_capability(records)
    return {
        "service_version": SERVICE_VERSION,
        "player": label,
        "track_id": track_id,
        "available": bool(capability["countable"]) and bool(found),
        "events": found,
        "count": len(found) if capability["countable"] else None,
        "unattributed": len(unattributed) if capability["countable"] else None,
        "message": ("Stroke events are not available for this player in this analysis."
                    if not found else ""),
        "attribution_note": ("Player attribution for stroke events is experimental and "
                             "its accuracy is not measured. Events with no attributed "
                             "player are counted separately, never assigned to the "
                             "nearest one."),
    }

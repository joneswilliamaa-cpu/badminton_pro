"""
The three-state decision policy (brief sections 5, 7, 16, 25).

    strong evidence           -> AUTO_CONFIRMED       (a player_id)
    some evidence, not enough -> NEEDS_CONFIRMATION   (a candidate, never a player_id)
    no usable evidence        -> UNKNOWN              (no candidate either)
plus USER_CONFIRMED, IDENTITY_CONFLICT, OFF_COURT and NEW_TRACK_CANDIDATE.

A player_id is emitted ONLY for AUTO_CONFIRMED and USER_CONFIRMED. NEEDS_CONFIRMATION and
UNKNOWN carry no identity at all, so nothing downstream can mistake a candidate for an answer:
a false merge is worse than a false split, and "low confidence -> ask", never "-> guess".

Rules, in order (the first that applies decides; every decision names its rule):
    U1  the user's latest statement about THIS identity segment: "me" -> USER_CONFIRMED;
        "not me" where the base says the user's player -> UNKNOWN (USER_REJECTED)
    R1  a TRANSITION identity segment -> UNKNOWN
    R2  off-court person -> OFF_COURT
    R3  identity conflict (base IDENTITY_CONFLICT, rejected switch, contradictory answers)
        -> IDENTITY_CONFLICT
    R4  a part of a tracker segment split at a possible person change -> NEEDS_CONFIRMATION
        (v3: the split points are V6-P purity change runs AND the crossings V4 itself left
        unverified; and a segment that holds the player of an earlier segment of its track
        across a jump the tracker split on, without a decisive match of its own, is
        NEEDS_CONFIRMATION too)
    R5  a confirmed base assignment:
          adverse purity of the segment or its chain          -> NEEDS_CONFIRMATION, unless
            (policy v2) the verdict is SUSPECT, never IMPURE, and the segment's own cross-cut
            match is decisive (policy.suspect_override); then the remaining checks decide, on
            the category the base would have given without the purity cap
          propagated from a user anchor by within-shot continuity -> AUTO_CONFIRMED (anchored)
          category below policy.auto_min_category              -> NEEDS_CONFIRMATION
          margin to the next candidate below the EXISTING ambiguity margin -> NEEDS_CONFIRMATION
          fewer than policy.min_measured_evidence valid components, unless the assignment
            founded or newly created the player (tracker continuity defines it) -> NEEDS_CONFIRMATION
          otherwise                                             -> AUTO_CONFIRMED
    R6  a new track that matches no player -> NEW_TRACK_CANDIDATE
    R7  any other state: a scored candidate and at least one valid component
        -> NEEDS_CONFIRMATION, else UNKNOWN
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

AUTO_CONFIRMED = "AUTO_CONFIRMED"
USER_CONFIRMED = "USER_CONFIRMED"
NEEDS_CONFIRMATION = "NEEDS_CONFIRMATION"
UNKNOWN = "UNKNOWN"
IDENTITY_CONFLICT = "IDENTITY_CONFLICT"
OFF_COURT = "OFF_COURT"
NEW_TRACK_CANDIDATE = "NEW_TRACK_CANDIDATE"
STATES = (AUTO_CONFIRMED, USER_CONFIRMED, NEEDS_CONFIRMATION, UNKNOWN, IDENTITY_CONFLICT,
          OFF_COURT, NEW_TRACK_CANDIDATE)
IDENTIFIED = (AUTO_CONFIRMED, USER_CONFIRMED)
# brief section 4 output names
OUTPUT = {AUTO_CONFIRMED: "IDENTITY_AUTO_CONFIRMED",
          USER_CONFIRMED: "IDENTITY_CONFIRMED_BY_USER",
          NEEDS_CONFIRMATION: "IDENTITY_UNCERTAIN", UNKNOWN: "IDENTITY_UNCERTAIN",
          IDENTITY_CONFLICT: "IDENTITY_CONFLICT", OFF_COURT: "OFF_COURT_PERSON",
          NEW_TRACK_CANDIDATE: "NEW_TRACK_CANDIDATE"}
# what a user ever sees (brief sections 25, 30)
UI_LABEL = {AUTO_CONFIRMED: "High confidence", USER_CONFIRMED: "Confirmed by you",
            NEEDS_CONFIRMATION: "Needs your help", IDENTITY_CONFLICT: "Needs your help",
            UNKNOWN: "Unknown", NEW_TRACK_CANDIDATE: "Unknown", OFF_COURT: "Not a player"}
# canonical player_identity/1 state each hybrid state is published as
CANONICAL = {AUTO_CONFIRMED: "CONFIRMED_PLAYER", USER_CONFIRMED: "CONFIRMED_PLAYER",
             NEEDS_CONFIRMATION: "IDENTITY_UNCERTAIN", UNKNOWN: "IDENTITY_UNCERTAIN",
             IDENTITY_CONFLICT: "IDENTITY_CONFLICT", OFF_COURT: "OFF_COURT_PERSON",
             NEW_TRACK_CANDIDATE: "NEW_TRACK_CANDIDATE"}

SOURCE_AUTOMATIC = "AUTOMATIC"
SOURCE_USER = "USER_CONFIRMED"
SOURCE_CORRECTED = "USER_CORRECTED"
SOURCE_UNKNOWN = "UNKNOWN"

PART_WHOLE, PART_BEFORE, PART_TRANSITION, PART_AFTER = "WHOLE", "BEFORE", "TRANSITION", "AFTER"
PART_BETWEEN = "BETWEEN"                 # a part between two transitions
PARTS_OF_A_SPLIT = (PART_BEFORE, PART_BETWEEN, PART_AFTER)

_RANK = {"HIGH": 0, "MEDIUM": 1, "LOW": 2, "UNCERTAIN": 3}
ADVERSE_PURITY = ("TRACK_SUSPECT", "TRACK_IMPURE")
DEFINING_DECISIONS = ("FOUNDING_FIRST_APPEARANCE", "NEW_PLAYER_NO_EXISTING_MATCH")
CONFLICT_DECISIONS = ("IDENTITY_SWITCH_REJECTED",)
WITHIN_SHOT = "WITHIN_SHOT_CONTINUITY"


CROSS_CUT_MATCHES = ("CROSS_CUT_CONFIRMED", "CROSS_CUT_RECOVERED_LATER")
# the components measured by the existing stages themselves (not context added here)
STAGE_COMPONENTS = ("court_position", "spatial_continuity", "tracklet_continuity",
                    "pose_consistency", "appearance_similarity", "lower_body_similarity",
                    "jersey_similarity")


def suspect_overridden(*, segment_purity: Optional[str], chain_purity: Optional[str],
                       decision: Optional[str], margin: Optional[float], n_measured: int,
                       policy: Dict[str, Any]) -> bool:
    """Policy v2: a SUSPECT purity verdict (never IMPURE) is outweighed by a DECISIVE
    cross-cut match of the segment itself - margin and measured components both at least the
    declared values. Measured on the validation clip: the SUSPECT verdicts on its two longest
    segments were false alarms that V6-P itself assigns correctly."""
    so = policy.get("suspect_override") or {}
    if not so.get("enabled"):
        return False
    states = {segment_purity, chain_purity} & set(ADVERSE_PURITY)
    if not states or "TRACK_IMPURE" in states:
        return False
    return (decision in CROSS_CUT_MATCHES and margin is not None and
            margin >= float(so["min_margin"]) and n_measured >= int(so["min_measured_evidence"]))


def decide(*, part: str, canonical_state: Optional[str], source: Optional[str],
           category: Optional[str], decision: Optional[str], segment_purity: Optional[str],
           chain_purity: Optional[str], margin: Optional[float], ambiguity_margin: float,
           measured: List[str], candidate: Optional[str], base_player: Optional[str],
           propagated_via: Optional[str], user_conflict: bool,
           statement: Optional[Dict[str, Any]], user_player: Optional[str],
           policy: Dict[str, Any], uncapped_category: Optional[str] = None,
           part_reason: Optional[str] = None, carried_across_jump: bool = False
           ) -> Dict[str, Any]:
    """One decision. `statement`: the user's latest statement about this identity segment
    ({"me": bool, "corrected": bool, "statement_id": ...}) or None."""
    def out(state, rule, reason, player=None, src=SOURCE_AUTOMATIC):
        return {"state": state, "rule": rule, "reason": reason,
                "player_id": player if state in IDENTIFIED else None,
                "candidate_player_id": (candidate if state in (NEEDS_CONFIRMATION,
                                                               NEW_TRACK_CANDIDATE) else None),
                "source": src}

    corrected = bool(statement and statement.get("corrected"))
    user_src = SOURCE_CORRECTED if corrected else SOURCE_USER
    if statement is not None:
        if statement.get("me"):
            return out(USER_CONFIRMED, "U1", "USER_SAYS_THIS_IS_THEM",
                       player=user_player or base_player, src=user_src)
        if base_player is not None and base_player == user_player:
            return out(UNKNOWN, "U1", "USER_SAYS_NOT_THEM", src=user_src)
    if part == PART_TRANSITION:
        return out(UNKNOWN, "R1", "TRANSITION_BETWEEN_PEOPLE")
    if canonical_state == "OFF_COURT_PERSON" or source == "USER_IGNORED":
        return out(OFF_COURT, "R2", "NOT_A_PLAYER")
    if canonical_state == "IDENTITY_CONFLICT" or decision in CONFLICT_DECISIONS or user_conflict:
        return out(IDENTITY_CONFLICT, "R3",
                   "CONTRADICTORY_USER_ANSWERS" if user_conflict else "IDENTITY_CONFLICT")
    if part in PARTS_OF_A_SPLIT:
        return out(NEEDS_CONFIRMATION if (candidate or base_player) else UNKNOWN, "R4",
                   part_reason or "POSSIBLE_PERSON_CHANGE_IN_TRACKER_SEGMENT")
    if carried_across_jump and canonical_state == "CONFIRMED_PLAYER" and \
            source not in ("USER_CONFIRMED", "USER_REFERENCE"):
        # v3: the box jumped (KINEMATIC_JUMP / TELEPORT, the id-switch signature) and the
        # player of an earlier segment of the same track was carried over without a decisive
        # match of this segment's own; never automatic
        return out(NEEDS_CONFIRMATION, "R4", "IDENTITY_CARRIED_ACROSS_TRACK_JUMP")
    if canonical_state == "CONFIRMED_PLAYER" and base_player is not None:
        if source in ("USER_CONFIRMED", "USER_REFERENCE"):
            return out(USER_CONFIRMED, "R5", "USER_ANCHOR", player=base_player, src=user_src)
        overridden = suspect_overridden(
            segment_purity=segment_purity, chain_purity=chain_purity, decision=decision,
            margin=margin, n_measured=len([m for m in measured if m in STAGE_COMPONENTS]),
            policy=policy)
        if segment_purity in ADVERSE_PURITY and not overridden:
            return out(NEEDS_CONFIRMATION, "R5", f"SEGMENT_{segment_purity}")
        if chain_purity in ADVERSE_PURITY and not overridden:
            return out(NEEDS_CONFIRMATION, "R5", f"CHAIN_{chain_purity}")
        if overridden:
            # the base capped the category BECAUSE of the purity verdict being outweighed
            category = uncapped_category or category
        if source == "PROPAGATED_FROM_USER" and propagated_via == WITHIN_SHOT:
            return out(AUTO_CONFIRMED, "R5", "PROPAGATED_FROM_USER_ANCHOR_WITHIN_SHOT",
                       player=base_player)
        if _RANK.get(category or "UNCERTAIN", 3) > _RANK[policy["auto_min_category"]]:
            return out(NEEDS_CONFIRMATION, "R5", f"CATEGORY_{category}")
        if margin is not None and margin < ambiguity_margin:
            return out(NEEDS_CONFIRMATION, "R5", "AMBIGUOUS_MARGIN")
        if len(measured) < int(policy["min_measured_evidence"]) and \
                decision not in DEFINING_DECISIONS:
            return out(NEEDS_CONFIRMATION, "R5", "INSUFFICIENT_EVIDENCE")
        return out(AUTO_CONFIRMED, "R5",
                   "DECISIVE_MATCH_OUTWEIGHS_SUSPECT_PURITY" if overridden else
                   "STRONG_EVIDENCE", player=base_player)
    if canonical_state == "NEW_TRACK_CANDIDATE":
        return out(NEW_TRACK_CANDIDATE, "R6", "MATCHES_NO_PLAYER")
    if candidate is not None and measured:
        return out(NEEDS_CONFIRMATION, "R7", f"BASE_{canonical_state}")
    return out(UNKNOWN, "R7", f"NO_USABLE_EVIDENCE_{canonical_state}")

"""
Which question to ask, if any (brief sections 10, 11, 19-21, 28, 30).

The user is asked about THEMSELVES, never asked to label every player:
    WHICH_PLAYER   "Which player are you?"  - when the user's player in this video is unknown;
                   the options are the automatically identified players, each shown by frames
                   of its first confident appearance, plus "Not sure"
    IS_THIS_YOU    "Is this you?"           - one uncertain segment that could be the user
    SAME_PLAYER    "Are these all you?"     - several uncertain segments the system has
                   evidence belong together (one within-shot chain, never overlapping in time,
                   none with a suspected person change), asked once instead of one by one
    PROPOSAL       "Is this you?"           - a player a previous video's profile resembles
                   (cross-video), when the evidence is not strong enough to link silently
    (policy v4 - about ANY player, not only the user:)
    CONTINUITY     "Is this the same player in all of these pictures?" - the pieces of one
                   tracker segment cut at crossings nobody could verify (or a segment and the
                   one its player was carried from across a tracker jump). One answer settles
                   every crossing of that track.
    CROSSING       "Did these two players swap places here?" - one crossing, with both players
                   before and after; asked only on a track someone said was NOT the same player
                   throughout, to find where it changed.

Priority (section 20): the number of unresolved observations the answer can settle - the
segment itself plus the later segments of its chain - times a camera-cut factor, with the
confidence gap breaking ties. Never asked: segments the user already answered, segments they
skipped ("Not sure") unless the evidence changed, segments too short to judge, transitions,
and anything once the per-video budget is spent. No internal value (score, candidate id, model
name) appears in a question.
"""
from __future__ import annotations

import hashlib
import json
import string
from typing import Any, Dict, List, Optional, Sequence

from src.identity.hybrid import policy as P

WHICH_PLAYER, IS_THIS_YOU, SAME_PLAYER, PROPOSAL = ("WHICH_PLAYER", "IS_THIS_YOU",
                                                    "SAME_PLAYER", "PROPOSAL")
CONTINUITY, CROSSING = "CONTINUITY", "CROSSING"
KINDS = (WHICH_PLAYER, IS_THIS_YOU, SAME_PLAYER, PROPOSAL, CONTINUITY, CROSSING)
VERDICT_KINDS = (CONTINUITY, CROSSING)
YES, NOT_ME, NOT_SURE = "YES", "NOT_ME", "NOT_SURE"
NONE_OF_THESE = "NONE_OF_THESE"
SAME_THROUGHOUT, NOT_THE_SAME = "SAME_PLAYER_THROUGHOUT", "NOT_THE_SAME_PLAYER"
NO_SWAP, SWAPPED = "NO_SWAP", "SWAPPED"
TEXT = {WHICH_PLAYER: "Which player are you?", IS_THIS_YOU: "Is this you?",
        SAME_PLAYER: "Are these all you?", PROPOSAL: "Is this you?",
        CONTINUITY: "Is this the same player in all of these pictures?",
        CROSSING: "Did these two players swap places here?"}
CHOICES = {IS_THIS_YOU: [YES, NOT_ME, NOT_SURE], SAME_PLAYER: [YES, NOT_ME, NOT_SURE],
           PROPOSAL: [YES, NOT_ME, NOT_SURE],
           CONTINUITY: [SAME_THROUGHOUT, NOT_THE_SAME, NOT_SURE],
           CROSSING: [NO_SWAP, SWAPPED, NOT_SURE]}
# a verdict answer as a statement: me=1 "the same person" / me=0 "not the same" / None skip
VERDICT_ME = {SAME_THROUGHOUT: True, NOT_THE_SAME: False, NO_SWAP: True, SWAPPED: False,
              NOT_SURE: None}
LETTERS = string.ascii_uppercase


def _qid(kind: str, segs: Sequence[str], extra: Any = None) -> str:
    body = json.dumps([kind, sorted(segs), extra], sort_keys=True)
    return "q_" + hashlib.sha256(body.encode()).hexdigest()[:16]


def evidence_key(d: Dict[str, Any]) -> str:
    """What a question was asked ON: a skip is final until this changes."""
    return hashlib.sha256(json.dumps([d["state"], d["candidate_player_id"],
                                      d["evidence_summary"]["MEASURED"]],
                                     sort_keys=True).encode()).hexdigest()[:12]


def options(decisions: Sequence[Dict[str, Any]], attempt: int = 0) -> List[Dict[str, Any]]:
    """The automatically identified players, each shown by ONE whole segment:
        attempt 0  its first confident appearance
        attempt 1  its longest confident segment whose purity is VERIFIED (segment and chain
                   TRACK_PURE) and that attempt 0 did not show - asked only after the user said
                   "not sure" to attempt 0 (first appearances can show two people)"""
    per: Dict[str, List[Dict[str, Any]]] = {}
    for d in sorted(decisions, key=lambda d: (d["frame_start"], d["identity_segment_id"])):
        if d["state"] == P.AUTO_CONFIRMED and d["part"] == P.PART_WHOLE and \
                d["player_id"] and d["observations"] > 0:
            per.setdefault(d["player_id"], []).append(d)
    pick: Dict[str, Dict[str, Any]] = {}
    for pid, segs in per.items():
        if attempt == 0:
            pick[pid] = segs[0]
            continue
        pure = [d for d in segs[1:] if d["base"].get("segment_purity") == "TRACK_PURE" and
                d["base"].get("chain_purity") == "TRACK_PURE"]
        if pure:
            pick[pid] = max(pure, key=lambda d: (d["observations"], -d["frame_start"]))
    out = []
    for k, (pid, d) in enumerate(sorted(pick.items(), key=lambda kv: (
            kv[1]["frame_start"], kv[0]))):
        out.append({"option": f"Player {LETTERS[k % 26]}", "player_id": pid,
                    "identity_segment_id": d["identity_segment_id"]})
    return out


def _impact(d: Dict[str, Any], decisions: Sequence[Dict[str, Any]]) -> int:
    later = [x for x in decisions if x["base"].get("chain") and
             x["base"]["chain"] == d["base"].get("chain") and
             x["frame_start"] > d["frame_end"] and x["state"] not in P.IDENTIFIED]
    return d["observations"] + sum(x["observations"] for x in later)


def candidates(decisions: Sequence[Dict[str, Any]], user_player: Optional[str],
               answered: set, skipped: Dict[str, str], cfg: Dict[str, Any]
               ) -> List[Dict[str, Any]]:
    """Uncertain identity segments that could be the user, ranked."""
    pol, q = cfg["policy"], cfg["questions"]
    # while the user is not found yet, any uncertain segment may be them ("Is this you?" needs
    # no candidate) - except segments of players they already said they are not
    open_states = (P.NEEDS_CONFIRMATION, P.NEW_TRACK_CANDIDATE) + (
        (P.UNKNOWN,) if user_player is None else ())
    rejected = {d["player_id"] for d in decisions if d["player_id"] and
                d["identity_segment_id"] in answered} if user_player is None else set()
    out = []
    for d in decisions:
        iid = d["identity_segment_id"]
        if d["state"] not in open_states or \
                d["part"] == P.PART_TRANSITION or iid in answered or \
                d["observations"] < int(pol["min_question_observations"]):
            continue
        if rejected and ({d.get("candidate_player_id"), d["base"].get("player_id")} &
                         rejected):
            continue
        if skipped.get(iid) == evidence_key(d) or d.get("not_user_by_occupancy"):
            continue
        cand = d["candidate_player_id"]
        if user_player is not None and cand is not None and cand != user_player:
            # could only be the user if the user's player is among its scored candidates
            if user_player not in (d.get("candidate_set") or []):
                continue
        if user_player is not None and cand is None:
            continue
        cut = float(q["cut_priority_factor"]) if d["evidence"]["camera_cut_context"][
            "value"] else 1.0
        gap = 1.0 - min(1.0, float(d["margin"])) if d["margin"] is not None else 1.0
        out.append(dict(d, priority=round(_impact(d, decisions) * cut, 3), gap=round(gap, 4)))
    out.sort(key=lambda d: (-d["priority"], -d["gap"], d["frame_start"],
                            d["identity_segment_id"]))
    return out


def group(first: Dict[str, Any], ranked: Sequence[Dict[str, Any]], max_n: int
          ) -> List[Dict[str, Any]]:
    """Segments safe to ask about together with `first`: same within-shot chain and candidate,
    whole segments only, none overlapping another in time."""
    chain = first["base"].get("chain")
    if not chain or first["part"] != P.PART_WHOLE:
        return [first]
    members = [first]
    for d in ranked:
        if d is first or d["identity_segment_id"] == first["identity_segment_id"]:
            continue
        if d["base"].get("chain") != chain or d["part"] != P.PART_WHOLE or \
                d["candidate_player_id"] != first["candidate_player_id"]:
            continue
        if any(not (d["frame_end"] < m["frame_start"] or d["frame_start"] > m["frame_end"])
               for m in members):
            continue
        members.append(d)
        if len(members) >= max_n:
            break
    return sorted(members, key=lambda d: (d["frame_start"], d["identity_segment_id"]))


def verdict_candidates(hybrid: Dict[str, Any], answered: set, skipped: Dict[str, str],
                       cfg: Dict[str, Any], round_: int = 0) -> List[Dict[str, Any]]:
    """Policy v4 questions about the identity STRUCTURE, ranked by the observations an answer
    can make identified again (value). A skip is final until what was shown changes."""
    q = cfg["questions"]
    if not q.get("verdict_questions"):
        return []
    min_v = int(q.get("min_verdict_value_observations", 0))
    units = hybrid.get("verdict_units") or []
    evs = hybrid.get("crossing_events") or []
    on_track: Dict[str, List[str]] = {}
    for ev in evs:
        for t in ev["track_segments"].values():
            for x in {v for v in t.values() if v}:
                on_track.setdefault(x, []).append(ev.get("outcome"))
    out: List[Dict[str, Any]] = []
    for u in units:
        if u["value"] < min_v or u["answered_no"] or u["target"] in answered or \
                skipped.get(u["target"]) == u["ref_digest"]:
            continue
        outs = on_track.get(u["track_segment_id"])
        if outs and not u.get("jump") and not any(
                o in ("NEEDS_USER_CONFIRMATION", "UNRESOLVED") for o in outs):
            continue                 # every crossing of this track is already settled
        out.append({"question_id": _qid(CONTINUITY, [u["target"]], [u["ref_digest"], round_]),
                    "kind": CONTINUITY, "text": TEXT[CONTINUITY], "target": u["target"],
                    "ref_digest": u["ref_digest"], "identity_segment_ids": list(u["pieces"]),
                    "choices": CHOICES[CONTINUITY], "value": u["value"]})
    no_tracks = {u["track_segment_id"]: u["value"] for u in units if u["answered_no"]}
    with_unit = {u["track_segment_id"] for u in units if not u.get("jump")}
    open_ev = [ev for ev in hybrid.get("crossing_events") or []
               if ev.get("outcome") == "NEEDS_USER_CONFIRMATION"]
    for ev in open_ev:
        segs = {x for t in ev["track_segments"].values() for x in t.values() if x}
        hit = segs & set(no_tracks)
        if ev["event_id"] in answered or skipped.get(ev["event_id"]) == ev["ref_digest"]:
            continue
        if hit:
            # a track someone said is NOT the same player throughout: find where it changed
            n_on = sum(1 for e2 in open_ev if segs & {x for t in e2["track_segments"].values()
                                                       for x in t.values() if x})
            value = max(no_tracks[s_] for s_ in hit) // max(1, n_on)
        elif not segs & with_unit:
            # no continuity question can cover this crossing (no piece on one side of it,
            # e.g. at the end of the video): ask about the crossing itself
            value = int(ev.get("value") or 0)
            if value < min_v:
                continue
        else:
            continue
        out.append({"question_id": _qid(CROSSING, [ev["event_id"]], [ev["ref_digest"], round_]),
                    "kind": CROSSING, "text": TEXT[CROSSING], "target": ev["event_id"],
                    "ref_digest": ev["ref_digest"], "identity_segment_ids": [],
                    "choices": CHOICES[CROSSING], "value": value})
    # equal value: a crossing question first - it pinpoints the change a "not the same player"
    # answer reported, where another continuity question would only repeat it
    out.sort(key=lambda x: (-x["value"], 0 if x["kind"] == CROSSING else 1, x["target"]))
    return out


def next_question(hybrid: Dict[str, Any], answered: set, skipped: Dict[str, str],
                  asked_in_video: int, cfg: Dict[str, Any], round_: int = 0,
                  more: bool = False) -> Optional[Dict[str, Any]]:
    """The one question with the highest expected identity benefit, or None. `round_` counts
    the user's corrections in this video: after a correction the same question may be asked
    again (it gets a new id), never before. Past max_per_video the system stops OFFERING;
    `more` (the person asked to keep helping) continues when questions.continue_after_budget.
    Finding out who the user is comes first (which player / proposal); after that the user's
    own segments and the v4 structure questions compete on the observations they can settle."""
    if asked_in_video >= int(cfg["questions"]["max_per_video"]) and not (
            more and cfg["questions"].get("continue_after_budget")):
        return None
    uq = _user_question(hybrid, answered, skipped, cfg, round_)
    if uq is not None and uq["kind"] in (WHICH_PLAYER, PROPOSAL):
        return uq
    vq = verdict_candidates(hybrid, answered, skipped, cfg, round_)
    if vq and (uq is None or vq[0]["value"] > int(uq.get("unresolved_observations") or 0)):
        return vq[0]
    return uq


def _user_question(hybrid: Dict[str, Any], answered: set, skipped: Dict[str, str],
                   cfg: Dict[str, Any], round_: int = 0) -> Optional[Dict[str, Any]]:
    """The questions about the user's own identity (policy v1-v3 order)."""
    decisions = hybrid["decisions"]
    user_player = hybrid["user"]["player_id"]
    cross = hybrid.get("cross_video") or {}
    if user_player is None:
        if cross.get("status") == "PROPOSED":
            seg = next((o for o in options(decisions) if o["player_id"] == cross["player_id"]),
                       None)
            if seg and seg["identity_segment_id"] not in answered and \
                    skipped.get(seg["identity_segment_id"]) != "PROPOSAL":
                return {"question_id": _qid(PROPOSAL, [seg["identity_segment_id"]], round_),
                        "kind": PROPOSAL, "text": TEXT[PROPOSAL],
                        "identity_segment_ids": [seg["identity_segment_id"]],
                        "choices": CHOICES[PROPOSAL]}
        attempts = [options(decisions, a) for a in (0, 1)]
        # "None of these is me" marks every option shown as not the user: other frames of the
        # same players will not help, so the next step is "Is this you?" (below). An attempt
        # whose options were all answered is never offered again.
        ruled_out = any(opts and all(o["identity_segment_id"] in answered for o in opts)
                        for opts in attempts)
        for attempt, opts in (enumerate(attempts) if not ruled_out else ()):
            if not opts:
                break
            key = _qid(WHICH_PLAYER, [o["identity_segment_id"] for o in opts], round_)
            if key in skipped:
                continue                       # "not sure" to these frames: try other frames
            return {"question_id": key, "kind": WHICH_PLAYER, "text": TEXT[WHICH_PLAYER],
                    "attempt": attempt,
                    "options": [{"option": o["option"],
                                 "identity_segment_id": o["identity_segment_id"]}
                                for o in opts],
                    "choices": [o["option"] for o in opts] + [NONE_OF_THESE, NOT_SURE]}
        if not ruled_out and (any(attempts) or
                              not cfg["questions"].get("ask_when_no_player_is_automatic")):
            return None                        # "not sure" twice: stop asking
        # (v3) no player is automatic, so there is nobody to choose from: ask "Is this you?"
        # about the most useful uncertain segment instead of never asking at all
    ranked = candidates(decisions, user_player, answered, skipped, cfg)
    if not ranked:
        return None
    members = group(ranked[0], ranked, int(cfg["questions"]["group_max_segments"]))
    kind = SAME_PLAYER if len(members) > 1 else IS_THIS_YOU
    ids = [m["identity_segment_id"] for m in members]
    return {"question_id": _qid(kind, ids, [user_player, round_]), "kind": kind,
            "text": TEXT[kind],
            "identity_segment_ids": ids, "choices": CHOICES[kind],
            "unresolved_observations": sum(m["observations"] for m in members),
            "priority": ranked[0]["priority"],
            "evidence_keys": {m["identity_segment_id"]: evidence_key(m) for m in members}}


def user_facing(question: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """What the screen may show: the words, the choices, the segments to draw frames from.
    Never a score, a candidate id, a priority or a model name (section 30)."""
    if question is None:
        return None
    keep = ("question_id", "kind", "text", "choices", "identity_segment_ids")
    out = {k: question[k] for k in keep if k in question}
    if question.get("kind") in VERDICT_KINDS:
        out["review_card"] = "fetch with review_card(question_id)"
    if "options" in question:
        out["options"] = [{"option": o["option"], "identity_segment_id": o[
            "identity_segment_id"]} for o in question["options"]]
    return out

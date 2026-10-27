"""
HybridIdentityResolver (brief sections 3-9, 15-18, 27, 31-32).

    tracker output -> base identity (the existing persistent stack: V4 within-shot, V5 cross-cut,
    V5.1 same-kit protection, V6-P purity, user anchors) -> identity segments -> evidence
    vector -> three-state policy -> a player_identity/1 document + the `hybrid` block

What the user says is stored as STATEMENTS about identity segments ("this is me" / "this is
not me"), never as player ids. At resolve time the statements become anchors for the existing
machinery: the earliest whole-segment "me" is the user's REFERENCE, every other whole "me"
segment is confirmed as the same person as the reference, every "not me" is rejected against
it. The existing persistent resolver then propagates them through its own within-shot and
same-kit-exclusion paths. A statement about PART of a tracker segment (an identity segment cut
at a suspected person change) stays local: it never labels the other part (section 17).

The output is a player_identity/1 document whose track_map has one row per IDENTITY segment, a
player_id only where the policy says AUTO_CONFIRMED or USER_CONFIRMED - so every existing
consumer, metric and the four-key event contract work on it unchanged - plus the `hybrid` block
with one auditable decision per identity segment.
"""
from __future__ import annotations

import copy
import hashlib
import json
import types
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from src.identity import identity_confirmations as IC
from src.identity import player_identity as PI
from src.identity import track_purity as TP
from src.identity.hybrid import config as HC
from src.identity.hybrid import crossing_evidence as CE
from src.identity.hybrid import crossings as CX
from src.identity.hybrid import evidence as EV
from src.identity.hybrid import policy as P

RESOLVER_VERSION = "hybrid_resolver/3"
USER_PLAYER = "P_USER"          # only when the user is someone no automatic player holds
CUT_CONTEXT_S = 1.0


def _canon(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)


def _sha(obj: Any) -> str:
    return hashlib.sha256(_canon(obj).encode()).hexdigest()


def _cos(a: Optional[np.ndarray], b: Optional[np.ndarray]) -> Optional[float]:
    if a is None or b is None:
        return None
    na, nb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
    if na == 0 or nb == 0:
        return None
    return float(np.dot(a, b) / (na * nb))


def mean_appearance(obs: Sequence[Any]) -> Optional[np.ndarray]:
    v = [np.asarray(o.app, float) for o in obs if getattr(o, "app", None) is not None]
    return np.mean(v, axis=0) if v else None


def margin_of(e: Dict[str, Any]) -> Optional[float]:
    """Score gap between the two best scored candidates (or the joint margin)."""
    cc = e.get("cross_cut") or {}
    scored = sorted((c for c in (cc.get("candidates") or [])
                     if c.get("player_id") and c.get("score") is not None),
                    key=lambda c: -float(c["score"]))
    if len(scored) >= 2:
        return float(scored[0]["score"]) - float(scored[1]["score"])
    jm = cc.get("joint_margin")
    return None if jm is None else float(jm)


def stage_measured(e: Dict[str, Any]) -> int:
    """How many of the existing stages' own components measured this segment."""
    ev = (e.get("provenance") or {}).get("evidence") or {}
    return sum(1 for k in ("court", "motion", "tracklet", "pose", "appearance", "lower_body",
                           "jersey") if ev.get(k) is not None)


def latest_statements(statements: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Latest statement per identity segment (append order). Skips ("not sure") are not
    statements about identity and never override one."""
    out: Dict[str, Dict[str, Any]] = {}
    for s in sorted(statements, key=lambda s: (s.get("seq") or 0, s["statement_id"])):
        if s.get("me") is None:
            continue
        out[s["identity_segment_id"]] = s
    return out


def bind_statements(statements: Sequence[Dict[str, Any]], isegs: Dict[str, Dict[str, Any]]
                    ) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """v3: a statement applies only to the identity segment it was made about - the same id
    AND the same frame span (`frames`, from its hashed evidence snapshot). A statement whose
    segment has been cut differently since (another resolver version or policy) is NEVER
    re-targeted onto other frames; it is returned as not applied, with the reason. Skips
    ("not sure") are not identity statements and are ignored here."""
    bound, stale = [], []
    for s in statements:
        if s.get("me") is None:
            continue
        seg = isegs.get(s["identity_segment_id"])
        fr = s.get("frames") or [None, None]
        if seg is None:
            stale.append({"statement_id": s["statement_id"],
                          "identity_segment_id": s["identity_segment_id"], "frames": fr,
                          "reason": "SEGMENT_NOT_IN_THIS_RESOLUTION"})
        elif fr[0] is not None and (int(fr[0]), int(fr[1])) != (seg["frame_start"],
                                                               seg["frame_end"]):
            stale.append({"statement_id": s["statement_id"],
                          "identity_segment_id": s["identity_segment_id"], "frames": fr,
                          "current_frames": [seg["frame_start"], seg["frame_end"]],
                          "reason": "SEGMENT_SPAN_CHANGED"})
        else:
            bound.append(s)
    return bound, stale


# --------------------------------------------------------------------- verdicts (policy v4)
# Verdicts are statements about the STRUCTURE of the identity, not about who the user is:
#   "X<a>-<b>@<f0>-<f1>"  a crossing event: same people after it (me=1) or swapped (me=0)
#   "C:<track segment>"   continuity: every piece of that tracker segment is one person
#                         (me=1) or not (me=0)
#   "J:<track segment>"   a jump carry: the person after the jump is the person before (me=1)
# Each is bound to the digest of exactly what was shown (`ref_digest`); a verdict whose event
# or pieces changed since is never re-targeted - it is reported as not applied.
def is_verdict_target(target: str) -> bool:
    return isinstance(target, str) and (target.startswith("C:") or target.startswith("J:") or
                                         (target.startswith("X") and "@" in target))


def latest_verdicts(statements: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for st in sorted(statements, key=lambda x: (x.get("seq") or 0, x["statement_id"])):
        if st.get("me") is None or not is_verdict_target(st["identity_segment_id"]):
            continue
        out[st["identity_segment_id"]] = st
    return out


def _digest(obj: Any) -> str:
    return _sha(obj)[:16]


def verdict_units(segs_by_track: Dict[str, List[Dict[str, Any]]], rows: Dict[str, dict]
                  ) -> Dict[str, Dict[str, Any]]:
    """The units a person can confirm in one answer:
        C:<sid>  the pieces (every part but transitions) of a tracker segment cut at possible
                 person changes - "is this the same player in all of these pictures?"
        J:<sid>  a segment whose player was carried across a tracker jump, with the last piece
                 of the segment it was carried from - "is this the same player as before?" """
    units: Dict[str, Dict[str, Any]] = {}
    for sid, parts in segs_by_track.items():
        pieces = [p for p in parts if p["part"] != P.PART_TRANSITION]
        if len(parts) > 1 and len(pieces) >= 2:
            ref = {"target": f"C:{sid}", "pieces": [[p["identity_segment_id"], p["frame_start"],
                                                     p["frame_end"]] for p in pieces]}
            units[f"C:{sid}"] = {"target": f"C:{sid}", "kind": "CONTINUITY",
                                 "track_segment_id": sid,
                                 "pieces": [p["identity_segment_id"] for p in pieces],
                                 "ref": ref, "ref_digest": _digest(ref)}
        carry = next((p.get("carried_across_jump") for p in parts
                      if p.get("carried_across_jump")), None)
        if carry:
            src_sid = carry["carried_from_segment"]
            src_parts = [p for p in segs_by_track.get(src_sid, [])
                         if p["part"] != P.PART_TRANSITION]
            if src_parts:
                last = src_parts[-1]
                ref = {"target": f"J:{sid}", "pieces": [
                    [last["identity_segment_id"], last["frame_start"], last["frame_end"]]] +
                    [[p["identity_segment_id"], p["frame_start"], p["frame_end"]]
                     for p in parts if p["part"] != P.PART_TRANSITION]}
                units[f"J:{sid}"] = {"target": f"J:{sid}", "kind": "CONTINUITY",
                                     "track_segment_id": sid, "jump": True,
                                     "pieces": [x[0] for x in ref["pieces"]],
                                     "ref": ref, "ref_digest": _digest(ref)}
    return units


class HybridIdentityResolver:
    def __init__(self, hcfg: Dict[str, Any], base_cfg: Dict[str, Any],
                 crossing_model: Optional[CE.CrossingModel] = None,
                 crossing_channels: Optional[Sequence[str]] = None,
                 crossing_model_status: Optional[Dict[str, Any]] = None):
        self.h = hcfg
        cfg = dict(base_cfg)
        cfg["mode"] = PI.MODE_PERSISTENT
        self.base_cfg = PI.merge_config(cfg)
        self.amb = float(self.base_cfg["v5"]["recovery"]["ambiguity_margin"])
        # policy v4: the crossing model. From the configuration only when it is a calibrated
        # artifact whose hash matches (config.validate refuses anything else); a benchmark may
        # inject one (benchmark-only arms), and says so in the status it passes.
        self.crossing_channels = tuple(crossing_channels or CE.PRODUCTION_CHANNELS)
        if crossing_model is not None:
            self.crossing_model = crossing_model
            self.crossing_model_status = dict(crossing_model_status or {},
                                              status=(crossing_model_status or {}).get(
                                                  "status", "INJECTED"))
        else:
            self.crossing_model, self.crossing_model_status = HC.crossing_model(hcfg)
        self._events_cache: Dict[int, Tuple[Any, List[Dict[str, Any]]]] = {}

    # ------------------------------------------------------------------ base identity
    def finalize(self, m, confirmations: Sequence[dict]) -> Tuple[dict, Any]:
        f = m.fork(self.base_cfg)
        f.identity_confirmations = list(confirmations)
        return f.finalize(), f

    # ------------------------------------------------------------------ identity segments
    def identity_segments(self, f, rows: Sequence[dict],
                          groups: Optional[Dict[str, Dict[str, Any]]] = None
                          ) -> Dict[str, List[Dict[str, Any]]]:
        """Track segment -> its identity segments. One WHOLE segment, unless there is a
        possible person change inside it:
          * its own V6-P purity verdict is SUSPECT / IMPURE (and not outweighed, policy v2):
            the strongest persistent change run of V6-P's own analyzer;
          * (v3) a crossing V4 itself left UNVERIFIED on a confirmed segment - an
            IDENTITY_UNCERTAIN interval whose reason is one of
            policy.segment_boundaries.unverified_reasons (no measurable evidence, or a
            contradiction too weak to act on). Same-kit teammates can swap there invisibly.
        Each change window becomes a TRANSITION part; the pieces around it are BEFORE /
        BETWEEN / AFTER. Every part records the evidence of the boundaries next to it. The
        tracker output is never touched. The boundary evidence (partners, V4 verdicts) comes
        from each interval's `crossing` record (attached by resolve) or `groups` by id."""
        pol = self.h["policy"]
        sb = pol.get("segment_boundaries") or {}
        unverified = set(sb.get("unverified_reasons") or [])
        jumps = set(sb.get("jump_split_reasons") or [])
        # court sides exactly as the identity layer defines them (PI._court_side): the median
        # of >= 3 court positions, at least swap.court_side_min_distance_m from the net
        side_min = float(self.base_cfg["swap"]["court_side_min_distance_m"])
        ctx = int(self.base_cfg["v4"]["context_frames"])
        track_obs: Dict[Any, List[Any]] = {}
        for t in f.tracklets:
            track_obs.setdefault(getattr(t, "track_id", None), []).extend(
                getattr(t, "real_obs", None) or [])

        def side_in(tid, lo, hi):
            ys = [o.court[1] for o in track_obs.get(tid, ())
                  if lo <= o.frame <= hi and getattr(o, "court", None) is not None]
            if len(ys) < 3:
                return None
            y = float(np.median(ys))
            if abs(y - PI.NET_Y) < side_min:
                return None
            return "near" if y >= PI.NET_Y else "far"

        def side_at(tid, lo, hi):
            """The track's court side at the crossing, else in V4's context window."""
            return side_in(tid, lo, hi) or side_in(tid, lo - ctx, hi + ctx)
        pcfg = dict(self.base_cfg["v6_production"]["purity"])
        pcfg.pop("enabled", None)
        analyzer = TP.TrackPurityAnalyzer(pcfg, fps=f.fps)
        by_id = {t.id: t for t in f.tracklets}
        w = int(pol["transition_half_window_frames"])
        groups = groups or {}
        out: Dict[str, List[Dict[str, Any]]] = {}
        earlier: Dict[str, List[dict]] = {}
        per_track: Dict[int, List[dict]] = {}
        for e in rows:
            per_track.setdefault(e.get("track_id"), []).append(e)
        for es in per_track.values():
            es.sort(key=lambda e: e["start_frame"])
            for i, e in enumerate(es):
                earlier[e["segment_id"]] = es[:i]
        for e in rows:
            sid, a, b = e["segment_id"], int(e["start_frame"]), int(e["end_frame"])
            seg_pur = ((e.get("purity") or {}).get("segment") or {}).get("purity_state")
            t = by_id.get(sid)
            windows: List[Dict[str, Any]] = []
            not_split: List[Dict[str, Any]] = []
            overridden = P.suspect_overridden(
                segment_purity=seg_pur,
                chain_purity=((e.get("purity") or {}).get("chain") or {}).get("purity_state"),
                decision=(e.get("cross_cut") or {}).get("decision"), margin=margin_of(e),
                n_measured=stage_measured(e), policy=pol)
            if pol["split_identity_on_purity"] and seg_pur in P.ADVERSE_PURITY and t and \
                    not overridden:
                pts = analyzer.detect_change_points(t.real_obs)
                runs = analyzer._runs(pts, True) or analyzer._runs(pts, False)
                if runs:
                    def worst(r):
                        return min((p.similarity for p in r if p.similarity is not None),
                                   default=1.0)
                    run = min(runs, key=lambda r: (worst(r), r[0].frame))
                    windows.append({"start": max(a, run[0].frame - w),
                                    "end": min(b, run[-1].frame + w),
                                    "sources": [{"kind": "PURITY_CHANGE_RUN",
                                                 "frames": [p.frame for p in run],
                                                 "segment_purity": seg_pur,
                                                 "worst_agreement": worst(run)}]})
            # every person row, not only confirmed ones: on an uncertain row a boundary costs
            # no automatic identity, and it keeps one "Yes, this is me" from covering two people
            if sb.get("enabled") and sb.get("unverified_crossings") and \
                    e.get("canonical_state") != PI.OFF_COURT_PERSON and \
                    (e.get("canonical_state") == PI.CONFIRMED_PLAYER or
                     not sb.get("confirmed_rows_only")):
                for iv in e.get("intervals") or []:
                    reasons = set(str(iv.get("reason") or "").split("|"))
                    if iv.get("state") != PI.IDENTITY_UNCERTAIN or not (reasons & unverified):
                        continue
                    lo, hi = max(a, int(iv["start_frame"])), min(b, int(iv["end_frame"]))
                    if lo > hi:
                        continue
                    g = iv.get("crossing") or groups.get(iv.get("group")) or {}
                    me = e.get("track_id")
                    partners = sorted({x for pr in (g.get("pairs") or []) for x in pr
                                       if me in pr and x != me})
                    verdicts = {k: {"verdict": v.get("verdict"), "why": v.get("why"),
                                    "uncertain": v.get("uncertain"), "delta": v.get("delta"),
                                    "channels": v.get("channels"),
                                    "evidence_frames": v.get("evidence_frames")}
                                for k, v in (g.get("v4_pairs") or {}).items()
                                if str(me) in k.split("-")}
                    c0 = g.get("f0") if g.get("f0") is not None else lo
                    c1 = g.get("f1") if g.get("f1") is not None else hi
                    sides = {str(k): side_at(k, c0, c1) for k in [me] + partners}
                    pv = g.get("v4_pairs") or {}

                    def why_of(p):
                        v = pv.get(f"{me}-{p}") or pv.get(f"{p}-{me}")
                        return (v or {}).get("why")
                    # the interval's reason pools every pair of the crossing group; only a
                    # partner whose OWN pair with this track V4 left unverified (or has no pair
                    # record) can have swapped with it
                    open_ = [p for p in partners if why_of(p) is None or why_of(p) in unverified]
                    # an invisible swap needs two people on the SAME half: a box handed over
                    # the net would have to jump metres on court, which the tracker splits on
                    # (KINEMATIC_JUMP / TELEPORT, the jump rule below). Unknown side: a boundary.
                    cross_net = [p for p in open_ if sides[str(me)] and sides[str(p)] and
                                 sides[str(me)] != sides[str(p)]]
                    src = {"kind": "UNVERIFIED_CROSSING", "group": iv.get("group"),
                           "reason": iv.get("reason"),
                           "interval": [int(iv["start_frame"]), int(iv["end_frame"])],
                           "crossing_frames": [g.get("f0"), g.get("f1")],
                           "v4_decision": g.get("v4_decision") or g.get("decision"),
                           "partner_tracks": partners, "unverified_partners": open_,
                           "court_sides": sides, "v4": verdicts}
                    if partners and not open_:
                        not_split.append(dict(src, kind="ONLY_VERIFIED_PAIRS_NOT_SPLIT"))
                        continue
                    if sb.get("same_half_only") and open_ and len(cross_net) == len(open_):
                        not_split.append(dict(src, kind="CROSS_NET_PAIR_NOT_SPLIT"))
                        continue
                    # policy v4: the crossing event's resolution for every partner that can
                    # still have swapped with this track (calibrated evidence or a verdict)
                    live = [p for p in open_ if not (sb.get("same_half_only") and
                                                     p in cross_net)]
                    res = iv.get("resolution") or {}
                    src["crossing_events"] = {str(p): res[p] for p in live if res.get(p)}
                    outs = [(res.get(p) or {}).get("outcome") for p in live]
                    if live and all(o == CX.SAME for o in outs):
                        not_split.append(dict(src, kind="RESOLVED_SAME_IDENTITY"))
                        continue
                    changed = [p for p in live if (res.get(p) or {}).get("outcome") ==
                               CX.DIFFERENT]
                    if changed:
                        src["identity_changed_with"] = changed
                        if len(changed) == 1:
                            src["swap_candidate"] = (res[changed[0]] or {}).get(
                                "partner_player_before")
                    windows.append({"start": lo, "end": hi, "sources": [src]})
            windows.sort(key=lambda x: (x["start"], x["end"]))
            merged: List[Dict[str, Any]] = []
            for x in windows:
                if merged and x["start"] <= merged[-1]["end"] + 1:
                    merged[-1]["end"] = max(merged[-1]["end"], x["end"])
                    merged[-1]["sources"] += x["sources"]
                else:
                    merged.append(dict(x, sources=list(x["sources"])))
            # ids are positional, so they never depend on which pieces are empty: with one
            # window BEFORE /I0, TRANSITION /I1, AFTER /I2 (exactly v2); with n windows the
            # piece before window k is /I{2k}, window k /I{2k+1}, the last piece /I{2n}
            parts: List[Dict[str, Any]] = []
            cursor = a
            for k, x in enumerate(merged):
                if x["start"] > cursor:
                    parts.append({"slot": 2 * k,
                                  "part": P.PART_BEFORE if k == 0 else P.PART_BETWEEN,
                                  "frame_start": cursor, "frame_end": x["start"] - 1})
                parts.append({"slot": 2 * k + 1, "part": P.PART_TRANSITION,
                              "frame_start": x["start"], "frame_end": x["end"],
                              "boundary_evidence": x["sources"],
                              "change_run": [f_ for s_ in x["sources"]
                                             for f_ in s_.get("frames") or []]})
                cursor = x["end"] + 1
            if merged and cursor <= b:
                parts.append({"slot": 2 * len(merged), "part": P.PART_AFTER,
                              "frame_start": cursor, "frame_end": b})
            if not merged:
                parts = [{"slot": 0, "part": P.PART_WHOLE, "frame_start": a, "frame_end": b}]
            for i, p_ in enumerate(parts):
                p_["identity_segment_id"] = f"{sid}/I{p_.pop('slot')}"
                if not_split:
                    p_["crossings_not_split"] = [
                        x for x in not_split if x["interval"][1] >= p_["frame_start"] and
                        x["interval"][0] <= p_["frame_end"]] or None
                if p_["part"] in P.PARTS_OF_A_SPLIT:
                    near = [q for q in (parts[i - 1] if i else None,
                                        parts[i + 1] if i + 1 < len(parts) else None)
                            if q and q["part"] == P.PART_TRANSITION]
                    p_["boundary_evidence"] = [s_ for q in near for s_ in q["boundary_evidence"]]
                    kinds = {s_["kind"] for s_ in p_["boundary_evidence"]}
                    p_["part_reason"] = ("UNVERIFIED_CROSSING_IN_TRACKER_SEGMENT"
                                         if kinds == {"UNVERIFIED_CROSSING"} else
                                         "POSSIBLE_PERSON_CHANGE_IN_TRACKER_SEGMENT")
                    # v4: the piece right AFTER a crossing where the people swapped (decisive
                    # evidence or the user) - the partner's player is its candidate
                    prev_t = parts[i - 1] if i and parts[i - 1]["part"] == \
                        P.PART_TRANSITION else None
                    sw = [s_ for s_ in (prev_t or {}).get("boundary_evidence") or []
                          if s_.get("identity_changed_with")]
                    if sw:
                        p_["part_reason"] = "IDENTITY_CHANGED_AT_CROSSING"
                        cands = {s_.get("swap_candidate") for s_ in sw}
                        p_["candidate_override"] = cands.pop() if len(cands) == 1 else None
            # v3: a segment that starts at a jump the tracker split on (KINEMATIC_JUMP /
            # TELEPORT: the box moved implausibly - the id-switch signature) and holds the
            # player of an EARLIER confirmed segment of the same track (looking past short
            # uncertain blips between them), without a decisive cross-cut match of its own:
            # the identity was carried across the jump, not re-established
            cc = e.get("cross_cut") or {}
            decisive = cc.get("decision") in P.CROSS_CUT_MATCHES and \
                (margin_of(e) or 0.0) >= self.amb
            src = next((x for x in reversed(earlier.get(sid) or [])
                        if x.get("canonical_state") == PI.CONFIRMED_PLAYER and
                        x.get("player_id") and x.get("player_id") == e.get("player_id")), None)
            if sb.get("enabled") and sb.get("kinematic_jump_carry") and \
                    e.get("split_reason") in jumps and \
                    e.get("canonical_state") == PI.CONFIRMED_PLAYER and src is not None and \
                    not decisive and e.get("jump_verdict") != CX.VERDICT_SAME:
                between = [x["segment_id"] for x in earlier.get(sid) or []
                           if x["start_frame"] > src["end_frame"]]
                for p_ in parts:
                    if e.get("jump_verdict") == CX.VERDICT_CHANGED:
                        # v4: the user said the person after the jump is someone else
                        p_["candidate_override"] = None
                        p_["jump_rejected_by_user"] = True
                    p_["carried_across_jump"] = {
                        "carried_from_segment": src["segment_id"],
                        "carried_from_end_frame": src["end_frame"],
                        "segments_between": between, "player_id": e.get("player_id"),
                        "jump_frame": e["start_frame"], "split_reason": e.get("split_reason"),
                        "own_decision": cc.get("decision"),
                        "own_association": e.get("association_method"),
                        "own_margin": margin_of(e)}
            elif e.get("jump_verdict") == CX.VERDICT_SAME:
                for p_ in parts:
                    p_["jump_verified_by_user"] = True
            out[sid] = parts
        return out

    # ------------------------------------------------------------------ statements -> anchors
    @staticmethod
    def _reference(latest: Dict[str, Dict[str, Any]], isegs: Dict[str, Dict[str, Any]]
                   ) -> Optional[str]:
        me = [i for i, s in latest.items() if s["me"] and i in isegs and
              isegs[i]["part"] == P.PART_WHOLE]
        if not me:
            return None
        return min(me, key=lambda i: (isegs[i]["frame_start"], i))

    def anchors(self, video_id: str, user_ref: str, latest: Dict[str, Dict[str, Any]],
                isegs: Dict[str, Dict[str, Any]], rows: Dict[str, dict], ref: Optional[str]
                ) -> List[dict]:
        """Persistent confirmations for whole-segment statements, relative to the reference."""
        if ref is None:
            return []
        ref_seg = isegs[ref]["track_segment_id"]
        ref_row = rows.get(ref_seg) or {}
        out = []
        for iid, s in sorted(latest.items(), key=lambda kv: (isegs.get(kv[0], {}).get(
                "frame_start", 0), kv[0])):
            seg = isegs.get(iid)
            if seg is None or seg["part"] != P.PART_WHOLE or iid == ref:
                continue
            e = rows.get(seg["track_segment_id"])
            if e is None:
                continue
            out.append(IC.make_confirmation(
                video_id, seg["track_segment_id"], IC.PLAYER if s["me"] else IC.REJECT,
                confirmed_by=user_ref, track_id=e["track_id"], start_frame=e["start_frame"],
                end_frame=e["end_frame"], target_player_id=ref_row.get("public_player_id"),
                target_reference_segment_id=ref_seg, note=f"hybrid statement {s['statement_id']}",
                confirmed_at=s.get("created_at") or "1970-01-01T00:00:00+00:00"))
        return out

    # ------------------------------------------------------------------ resolve
    def resolve(self, m, *, video_id: str, user_ref: str = "user",
                statements: Sequence[Dict[str, Any]] = (),
                profile_features: Optional[Sequence[float]] = None,
                rollout: str = HC.HYBRID, base0: Optional[Tuple[dict, Any]] = None,
                cues: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """`cues` (optional, src/identity/hybrid/cues): {"index", "cfg", "purpose", "roster"}.
        Without it the resolution is exactly what it was before the multi-cue work."""
        doc0, f0 = base0 or self.finalize(m, [])
        groups = {g["id"]: g for g in list(doc0.get("encounters") or []) +
                  list(doc0.get("v4_crossings") or []) if g.get("id")}
        rows0 = {e["segment_id"]: e for e in doc0["track_map"]}
        events = self.crossing_events(video_id, doc0, f0)
        mc = self._multi_cue(cues, events, f0) if cues is not None else None
        id_statements = [x for x in statements if not is_verdict_target(x["identity_segment_id"])]
        verdicts = latest_verdicts(statements)
        ev_by_id = {ev["event_id"]: ev for ev in events}
        vstale: List[Dict[str, Any]] = []
        cross_v: Dict[str, Dict[str, Any]] = {}
        for tgt, st in verdicts.items():
            if not tgt.startswith("X"):
                continue
            ev = ev_by_id.get(tgt)
            if ev is None or (st.get("ref_digest") and st["ref_digest"] != CX.ref_digest(ev)):
                vstale.append({"statement_id": st["statement_id"], "target": tgt,
                               "reason": "EVENT_NOT_IN_THIS_RESOLUTION" if ev is None
                               else "EVENT_CHANGED"})
                continue
            cross_v[tgt] = st
        res = self._resolutions(events, cross_v, {}, rows0, mc)
        segs_by_track = self.identity_segments(f0, self._annotate(doc0, groups, events, res, {}))
        units = verdict_units(segs_by_track, rows0)
        cont_v: Dict[str, Dict[str, Any]] = {}
        for tgt, st in verdicts.items():
            if tgt.startswith("X"):
                continue
            u = units.get(tgt)
            if u is None or (st.get("ref_digest") and st["ref_digest"] != u["ref_digest"]):
                vstale.append({"statement_id": st["statement_id"], "target": tgt,
                               "reason": "UNIT_NOT_IN_THIS_RESOLUTION" if u is None
                               else "UNIT_CHANGED"})
                continue
            cont_v[tgt] = st
        if cont_v:
            # second pass: continuity and jump verdicts are about the pieces of the first pass
            # (what the person was shown); they resolve those crossings / carries
            res = self._resolutions(events, cross_v, cont_v, rows0, mc)
            jump_v = {t[2:]: (CX.VERDICT_SAME if st["me"] else CX.VERDICT_CHANGED)
                      for t, st in cont_v.items() if t.startswith("J:")}
            segs_by_track = self.identity_segments(
                f0, self._annotate(doc0, groups, events, res, jump_v))
        isegs = {p["identity_segment_id"]: dict(p, track_segment_id=sid)
                 for sid, parts in segs_by_track.items() for p in parts}
        bound, stale = bind_statements(id_statements, isegs)
        latest = latest_statements(bound)
        ref = self._reference(latest, isegs)
        confs = self.anchors(video_id, user_ref, latest, isegs, rows0, ref)
        doc, f = self.finalize(m, confs) if confs else (doc0, f0)
        structure = {"events": events, "resolutions": res, "units": units,
                     "verdicts_applied": {k: {"statement_id": v["statement_id"],
                                              "same": bool(v["me"])}
                                          for k, v in list(cross_v.items()) +
                                          list(cont_v.items())},
                     "verdicts_not_applied": vstale,
                     "continuity_no": sorted(t for t, st in cont_v.items()
                                             if t.startswith("C:") and not st["me"])}
        out = self._publish(doc, f, video_id, segs_by_track, isegs, latest, ref, confs,
                            profile_features, rollout, stale, structure)
        if mc is not None:
            out["hybrid"]["multi_cue"] = self._multi_cue_report(mc, out["hybrid"], res,
                                                                  out.get("camera_cuts"))
        return out

    # ------------------------------------------------------------------ multi-cue evidence
    def _multi_cue(self, cues: Dict[str, Any], events, f0) -> Dict[str, Any]:
        """Per-piece evidence and per-event proposals; never raises into the resolution."""
        from src.identity.hybrid.cues import common as MCC
        from src.identity.hybrid.cues import extract as MCX
        from src.identity.hybrid.cues import fusion as MCF
        cfg, idx = cues["cfg"], cues.get("index") or {}
        purpose = cues.get("purpose", "identity")
        mc: Dict[str, Any] = {"cfg": cfg, "purpose": purpose, "index": idx,
                              "roster": cues.get("roster"), "E": None, "events": {},
                              "apply": False, "apply_why": None, "status": "OK"}
        try:
            segs = {sid: {"track_id": s_["track_id"], "frames": s_["frames"]}
                    for sid, s_ in MCX._segments(f0).items()}
            if idx.get("source_digest") != MCC.sha(segs):
                mc["status"] = "STALE_INDEX"
                return mc
            E = MCF.Evidence(idx, events, cfg, mc["roster"])
            mc["E"] = E
            mc["events"] = {ev["event_id"]: MCF.event_decision(ev, E) for ev in events}
            mc["apply"], mc["apply_why"] = MCF.may_apply(cfg, purpose)
        except Exception as exc:                                          # noqa: BLE001
            mc.update(status=f"FAILED: {type(exc).__name__}", E=None, events={}, apply=False)
        return mc

    def _multi_cue_report(self, mc: Dict[str, Any], hyb: Dict[str, Any], res,
                          camera_cuts=None) -> Dict[str, Any]:
        from src.identity.hybrid.cues import diagnostics as MCD
        from src.identity.hybrid.cues import fusion as MCF
        cfg, E, idx = mc["cfg"], mc["E"], mc["index"]
        rep: Dict[str, Any] = {"status": mc["status"], "purpose": mc["purpose"],
                               "version": idx.get("version"),
                               "index_status": idx.get("status"),
                               "providers": idx.get("providers"),
                               "roster": ({"match_id": mc["roster"].match_id,
                                           "version": mc["roster"].version}
                                          if mc["roster"] is not None else None),
                               "applied_to_crossings": mc["apply"],
                               "apply_why": mc["apply_why"], "events": mc["events"],
                               "cut_links": [], "identity_checks": [], "diagnostics": [],
                               "timing": idx.get("timing")}
        rep["applied"] = sorted(eid for eid, r in res.items() if r.get("source") == "MULTI_CUE")
        rep["fusion_rules_version"] = MCF.FUSION_RULES_VERSION
        # a person's answer overrides the cues; where they disagree, it is recorded for review
        conflicts = []
        for eid, r in res.items():
            cd = (mc.get("events") or {}).get(eid) or {}
            if str(r.get("source", "")).startswith("USER") and cd.get("proposal"):
                user = "CONTINUE" if r["outcome"] == CX.SAME else "SWAP"
                if user != cd["proposal"]:
                    conflicts.append({"event_id": eid, "user_outcome": user,
                                      "cue_proposal": cd["proposal"],
                                      "statement_id": r.get("statement_id"),
                                      "applied": "USER", "status": "REVIEW"})
        rep["user_cue_conflicts"] = conflicts
        try:
            if E is not None:
                cuts = [int(c["frame"]) for c in (camera_cuts or [])
                        if isinstance(c, dict) and "frame" in c]
                rep["cut_links"] = MCF.cut_links(E, cuts, int(cfg["fusion"]
                                                             ["cut_link_window_frames"]))
                rep["identity_checks"] = MCF.identity_checks(hyb["decisions"], E)
            ctx = {"roster_version": rep["roster"] and rep["roster"]["version"],
                   "calibration_status": ("UNCALIBRATED_BENCHMARK" if mc["purpose"] ==
                                          "benchmark" else "UNCALIBRATED: no human-labelled "
                                          "calibration data"),
                   "resolver_version": hyb.get("resolver_version"),
                   "config_sha256": idx.get("config_sha256"),
                   "fusion_rules_version": MCF.FUSION_RULES_VERSION,
                   "identity_checks": rep["identity_checks"]}
            rep["diagnostics"] = MCD.build(hyb["decisions"], E, mc["events"], ctx)
        except Exception as exc:                                          # noqa: BLE001
            rep["status"] = f"REPORT_FAILED: {type(exc).__name__}"
        return rep

    # ------------------------------------------------------------------ crossings (policy v4)
    def crossing_events(self, video_id: str, doc0: Dict[str, Any], f0) -> List[Dict[str, Any]]:
        """Every unverified crossing as a first-class event, decided by the calibrated model
        (UNRESOLVED / NEEDS_USER_CONFIRMATION when there is none). Built once per base."""
        sb = self.h["policy"].get("segment_boundaries") or {}
        if not (sb.get("enabled") and sb.get("unverified_crossings")):
            return []
        hit = self._events_cache.get(id(doc0))
        if hit is not None and hit[0] is doc0:
            return hit[1]
        size = CE.SizeModel(f0.tracks)
        events = CX.build_events(
            doc0, f0, size, video_id=video_id, unverified=sb.get("unverified_reasons") or [],
            net_y=PI.NET_Y, side_min=float(self.base_cfg["swap"]["court_side_min_distance_m"]))
        for ev in events:
            ev["decision"] = CX.decide(ev, self.crossing_model, self.crossing_channels)
            ev["ref_digest"] = CX.ref_digest(ev)
        if len(self._events_cache) > 8:
            self._events_cache.clear()
        self._events_cache[id(doc0)] = (doc0, events)
        return events

    def _resolutions(self, events, cross_v, cont_v, rows0, mc=None
                     ) -> Dict[str, Dict[str, Any]]:
        """The effective outcome of every event: a crossing verdict, else a continuity verdict
        "all the same person" on a track through it, else the model's decision, else (only
        when allowed) a decidable multi-cue proposal."""
        cont_yes = {t[2:] for t, st in cont_v.items() if t.startswith("C:") and st["me"]}
        out = {}
        for ev in events:
            d = ev["decision"]
            r = {"event_id": ev["event_id"], "outcome": d["outcome"], "source": "EVIDENCE"
                 if d["outcome"] in (CX.SAME, CX.DIFFERENT) else "NONE", "z": d.get("z"),
                 "reason": d.get("reason")}
            cd = (mc or {}).get("events", {}).get(ev["event_id"])
            if mc is not None and mc.get("apply") and cd and cd.get("decidable") and \
                    r["outcome"] not in (CX.SAME, CX.DIFFERENT):
                r.update(outcome=CX.SAME if cd["proposal"] == "CONTINUE" else CX.DIFFERENT,
                         source="MULTI_CUE", reason=";".join(cd["reasons"]))
            segs = {x for X in ev["track_segments"].values() for x in X.values() if x}
            if segs & cont_yes:
                r.update(outcome=CX.SAME, source="USER_CONTINUITY",
                         statement_id=next(cont_v[f"C:{s_}"]["statement_id"]
                                           for s_ in sorted(segs & cont_yes)))
            st = cross_v.get(ev["event_id"])
            if st is not None:
                r.update(outcome=CX.SAME if st["me"] else CX.DIFFERENT, source="USER_CROSSING",
                         statement_id=st["statement_id"])
            out[ev["event_id"]] = r
        return out

    def _annotate(self, doc0, groups, events, res, jump_v) -> List[dict]:
        """Rows for identity_segments: every interval carries its crossing record and, per
        partner, the resolution of its event; rows carry their jump verdict."""
        by_pair_group: Dict[Tuple[int, int, str], Dict[str, Any]] = {}
        for ev in events:
            a, b = ev["tracks"]
            r = dict(res[ev["event_id"]])
            for gid in ev["groups"]:
                by_pair_group[(a, b, gid)] = r
        before_player = {}
        for e in doc0["track_map"]:
            if e.get("canonical_state") == PI.CONFIRMED_PLAYER:
                before_player.setdefault(e["track_id"], []).append(
                    (e["start_frame"], e["end_frame"], e.get("player_id")))
        rows = []
        for e in doc0["track_map"]:
            if not e.get("intervals") and e["segment_id"] not in jump_v:
                rows.append(e)
                continue
            me = e["track_id"]
            ivs = []
            for iv in e.get("intervals") or []:
                gr = groups.get(iv.get("group")) or {}
                resol = {}
                for pr in gr.get("pairs") or []:
                    if me not in pr:
                        continue
                    p = pr[0] if pr[1] == me else pr[1]
                    r = by_pair_group.get((min(me, p), max(me, p), iv.get("group")))
                    if r is not None:
                        f0 = int(gr.get("f0", iv["start_frame"]))
                        pb = next((pid for s0, s1, pid in before_player.get(p, ())
                                   if s0 <= f0 - 1 <= s1), None)
                        resol[p] = dict(r, partner_player_before=pb)
                ivs.append(dict(iv, crossing=gr or None, resolution=resol))
            row = dict(e, intervals=ivs)
            if e["segment_id"] in jump_v:
                row["jump_verdict"] = jump_v[e["segment_id"]]
            rows.append(row)
        return rows

    def _publish(self, doc, f, video_id, segs_by_track, isegs, latest, ref, confs,
                 profile_features, rollout, stale=(), structure=None) -> Dict[str, Any]:
        rows = {e["segment_id"]: e for e in doc["track_map"]}
        by_t = {t.id: t for t in f.tracklets}
        cuts = sorted(int(c["frame"]) for c in doc.get("camera_cuts") or [])
        feats = ((doc.get("persistent") or {}).get("features") or {})

        def model_state(key):
            x = feats.get(key) or {}
            if not x.get("enabled"):
                return "OFF"
            return "ACTIVE" if x.get("approval_status") == "APPROVED" else "NOT_APPROVED"
        jersey_state, reid_state = model_state("jersey_ocr"), model_state("reid")

        # the user's player: whoever now holds the reference segment
        user_player = None
        if ref is not None:
            user_player = (rows.get(isegs[ref]["track_segment_id"]) or {}).get("player_id")
            if user_player is None:
                user_player = USER_PLAYER
        cross = self.cross_video(doc, f, user_player, profile_features, jersey_state, reid_state)
        # a cross-video link made without asking (only possible with two independent evidence
        # kinds) marks the user's segments, at LOW trust; it never creates a USER_CONFIRMED one
        user_auto = cross.get("player_id") if cross.get("status") == "AUTO_BOUND" else None
        me_obs = [o for i, s in latest.items() if s["me"]
                  for o in self._obs(by_t, isegs[i])]
        anchor_app = mean_appearance(me_obs)
        history: Dict[str, List[Tuple[int, int]]] = {}
        for e in doc["track_map"]:
            if e.get("canonical_state") == PI.CONFIRMED_PLAYER and e.get("player_id"):
                history.setdefault(e["player_id"], []).append((e["start_frame"],
                                                               e["end_frame"]))
        for v in history.values():
            v.sort()

        decisions, track_map = [], []
        whole_state: Dict[str, str] = {}
        for sid in sorted(segs_by_track, key=lambda s: (rows.get(s, {}).get("start_frame", 0),
                                                        s)):
            e = rows.get(sid)
            if e is None:
                continue
            prov = e.get("provenance") or {}
            cc = e.get("cross_cut") or {}
            pur = e.get("purity") or {}
            cands = [c for c in (cc.get("candidates") or []) if c.get("player_id")]
            scored = [c for c in cands if c.get("score") is not None]
            scored.sort(key=lambda c: -float(c["score"]))
            margin = margin_of(e)
            base_player = e.get("player_id") if e.get("canonical_state") == \
                PI.CONFIRMED_PLAYER else None
            candidate = base_player or (scored[0]["player_id"] if scored else None) or \
                ((e.get("possible_players") or [None])[0])
            t = by_t.get(sid)
            if len(segs_by_track[sid]) > 1:
                # v4: what the WHOLE tracker segment would be if its boundaries were resolved
                # ("same player throughout") - the value of a continuity question
                whole_obs = list(t.real_obs) if t is not None else []
                vec_w = EV.vector(
                    frames=(e["start_frame"], e["end_frame"]), provenance=prov,
                    decision=cc.get("decision"), candidate=candidate, prev_gap_s=None,
                    court_fraction=(sum(1 for o in whole_obs if o.court is not None) /
                                    len(whole_obs) if whole_obs else None),
                    anchor_similarity=None, anchors_exist=False, after_cut=False,
                    jersey_state=jersey_state, reid_state=reid_state)
                d_w = P.decide(
                    part=P.PART_WHOLE, canonical_state=e.get("canonical_state"),
                    source=prov.get("source"), category=prov.get("confidence_category"),
                    decision=cc.get("decision"),
                    segment_purity=(pur.get("segment") or {}).get("purity_state"),
                    chain_purity=(pur.get("chain") or {}).get("purity_state"),
                    margin=margin, ambiguity_margin=self.amb,
                    measured=EV.measured_identity_components(vec_w), candidate=candidate,
                    base_player=base_player, propagated_via=None, user_conflict=False,
                    statement=None, user_player=user_player, policy=self.h["policy"],
                    uncapped_category=self._uncapped(prov))
                whole_state[sid] = d_w["state"]
            for seg in segs_by_track[sid]:
                iid = seg["identity_segment_id"]
                cand_seg = seg["candidate_override"] if "candidate_override" in seg \
                    else candidate
                obs = self._obs(by_t, isegs[iid])
                a = seg["frame_start"]
                gap = None
                for s0, e0 in history.get(candidate or "", []):
                    if e0 < a:
                        gap = (a - e0) / f.fps
                court_frac = (sum(1 for o in obs if o.court is not None) / len(obs)
                              if obs else None)
                after_cut = any(0 <= a - c <= CUT_CONTEXT_S * f.fps for c in cuts)
                vec = EV.vector(
                    frames=(a, seg["frame_end"]), provenance=prov,
                    decision=cc.get("decision"), candidate=candidate, prev_gap_s=gap,
                    court_fraction=court_frac,
                    anchor_similarity=_cos(mean_appearance(obs), anchor_app),
                    anchors_exist=anchor_app is not None, after_cut=after_cut,
                    jersey_state=jersey_state, reid_state=reid_state)
                measured = EV.measured_identity_components(vec)
                user = getattr(t, "user", None) or {}
                d = P.decide(
                    part=seg["part"], canonical_state=e.get("canonical_state"),
                    source=prov.get("source"), category=prov.get("confidence_category"),
                    decision=cc.get("decision"),
                    segment_purity=(pur.get("segment") or {}).get("purity_state"),
                    chain_purity=(pur.get("chain") or {}).get("purity_state"),
                    margin=margin, ambiguity_margin=self.amb, measured=measured,
                    candidate=cand_seg, base_player=base_player,
                    propagated_via=user.get("propagated_via"),
                    user_conflict=bool(getattr(t, "user_conflict", None)),
                    statement=latest.get(iid), user_player=user_player,
                    policy=self.h["policy"], uncapped_category=self._uncapped(prov),
                    part_reason=seg.get("part_reason"),
                    carried_across_jump=bool(seg.get("carried_across_jump")))
                refs = sorted(set(([latest[iid]["statement_id"]] if iid in latest else []) +
                                  [x for x in (user.get("anchor_confirmations") or [])] +
                                  ([user["confirmation_id"]] if user.get("confirmation_id")
                                   else [])))
                rec = {
                    "identity_segment_id": iid, "track_segment_id": sid,
                    "track_id": e["track_id"], "part": seg["part"],
                    "frame_start": a, "frame_end": seg["frame_end"],
                    "time_start_s": round(a / f.fps, 3),
                    "time_end_s": round(seg["frame_end"] / f.fps, 3),
                    "observations": len(obs),
                    "state": d["state"], "output": P.OUTPUT[d["state"]],
                    "ui_label": P.UI_LABEL[d["state"]],
                    "decision_type": ("AUTO" if d["state"] == P.AUTO_CONFIRMED else
                                      d["source"] if d["state"] == P.USER_CONFIRMED else
                                      d["state"]),
                    "source": d["source"] if d["state"] in P.IDENTIFIED or d["rule"] == "U1"
                    else P.SOURCE_UNKNOWN if d["state"] != P.OFF_COURT else P.SOURCE_AUTOMATIC,
                    "rule": d["rule"], "reason": d["reason"],
                    "player_id": d["player_id"],
                    "is_user": bool(d["player_id"] is not None and
                                    d["player_id"] == (user_player or user_auto)),
                    "user_binding": ("USER_STATEMENT" if user_player is not None else
                                     "CROSS_VIDEO_AUTO_LOW_TRUST" if user_auto else None),
                    "candidate_player_id": d["candidate_player_id"],
                    "candidate_set": sorted(set(([base_player] if base_player else []) +
                                                [c["player_id"] for c in scored])),
                    "score": prov.get("identity_score"),
                    "score_is_probability": False,
                    "confidence_category": prov.get("confidence_category"),
                    "margin": None if margin is None else round(float(margin), 4),
                    "evidence": vec, "evidence_summary": EV.summary(vec),
                    "component_scores": prov.get("evidence") or {},
                    "anchor_references": refs,
                    "base": {"canonical_state": e.get("canonical_state"),
                             "player_id": e.get("player_id"),
                             "decision": cc.get("decision"),
                             "association_method": e.get("association_method"),
                             "segment_purity": (pur.get("segment") or {}).get("purity_state"),
                             "chain_purity": (pur.get("chain") or {}).get("purity_state"),
                             "chain": cc.get("chain"), "scene": cc.get("scene")},
                    "decision_version": RESOLVER_VERSION,
                }
                if seg.get("change_run"):
                    rec["change_run"] = seg["change_run"]
                if seg.get("boundary_evidence"):
                    rec["boundary_evidence"] = seg["boundary_evidence"]
                if seg.get("carried_across_jump"):
                    rec["carried_across_jump"] = seg["carried_across_jump"]
                if seg.get("crossings_not_split"):
                    rec["crossings_not_split"] = seg["crossings_not_split"]
                for k_ in ("jump_rejected_by_user", "jump_verified_by_user"):
                    if seg.get(k_):
                        rec[k_] = True
                decisions.append(rec)
                row = copy.deepcopy(e)
                row.update(start_frame=a, end_frame=seg["frame_end"],
                           player_id=d["player_id"],
                           public_player_id=(e.get("public_player_id")
                                             if d["player_id"] == e.get("player_id")
                                             else d["player_id"]),
                           canonical_state=P.CANONICAL[d["state"]],
                           association_method=f"HYBRID_{d['rule']}",
                           association_reason=d["reason"], identity_segment_id=iid,
                           hybrid_state=d["state"])
                row["intervals"] = [dict(iv, start_frame=max(iv["start_frame"], a),
                                         end_frame=min(iv["end_frame"], seg["frame_end"]))
                                    for iv in e.get("intervals") or []
                                    if iv["end_frame"] >= a and iv["start_frame"] <=
                                    seg["frame_end"]]
                track_map.append(row)
        out = copy.deepcopy({k: v for k, v in doc.items() if k != "track_map"})
        out["track_map"] = track_map
        if user_player == USER_PLAYER and not any(p["player_id"] == USER_PLAYER
                                                  for p in out["players"]):
            out["players"].append({"player_id": USER_PLAYER, "public_player_id": USER_PLAYER,
                                   "display_index": None, "participant": True,
                                   "canonical_state": PI.CONFIRMED_PLAYER,
                                   "first_seen_frame": min(d["frame_start"] for d in decisions
                                                           if d["player_id"] == USER_PLAYER),
                                   "last_seen_frame": max(d["frame_end"] for d in decisions
                                                          if d["player_id"] == USER_PLAYER),
                                   "origin": "user statements only"})
        # occupancy: the user cannot be two boxes at once, so any segment overlapping one of
        # the user's own segments in time is not the user - never asked about (section 11)
        mine = [(d["frame_start"], d["frame_end"], d["track_id"]) for d in decisions
                if d["is_user"]]
        for d in decisions:
            d["not_user_by_occupancy"] = (not d["is_user"]) and any(
                a <= d["frame_end"] and d["frame_start"] <= b and tid != d["track_id"]
                for a, b, tid in mine)
        counts: Dict[str, int] = {}
        obs_counts: Dict[str, int] = {}
        for d in decisions:
            counts[d["state"]] = counts.get(d["state"], 0) + 1
            obs_counts[d["state"]] = obs_counts.get(d["state"], 0) + d["observations"]
        body = {
            "version": HC.VERSION, "resolver_version": RESOLVER_VERSION,
            "config_digest": HC.digest(self.h), "base_config_digest": doc.get("config_digest"),
            "code_fingerprint": HC.code_fingerprint(), "rollout": rollout,
            "video_id": video_id,
            "user": {"reference_identity_segment_id": ref, "player_id": user_player,
                     "auto_bound_player_id": user_auto,
                     "statements_applied": len(latest),
                     "statements_not_applied": list(stale),
                     "anchors_passed_to_base": [c["confirmation_id"] for c in confs]},
            "cross_video": cross,
            "decisions": decisions, "state_counts": counts, "state_observations": obs_counts,
            "identity_segments_split": sum(1 for v in segs_by_track.values() if len(v) > 1),
            "player_id_only_for": list(P.IDENTIFIED),
            "score_is_probability": False,
        }
        body.update(self._structure_block(structure, decisions, whole_state))
        body["decisions_sha256"] = _sha(decisions)
        out["hybrid"] = body
        return out

    def _structure_block(self, structure, decisions, whole_state) -> Dict[str, Any]:
        """Policy v4 output: the crossing model's status, every crossing event (first class),
        the confirmable units with their value, and which verdicts applied."""
        structure = structure or {"events": [], "resolutions": {}, "units": {},
                                  "verdicts_applied": {}, "verdicts_not_applied": [],
                                  "continuity_no": []}
        obs_of = {}
        for d in decisions:
            obs_of[d["track_segment_id"]] = obs_of.get(d["track_segment_id"], 0) + \
                d["observations"]
        evs = []
        for ev in structure["events"]:
            r = structure["resolutions"].get(ev["event_id"], {})
            evs.append({
                "event_id": ev["event_id"], "video_id": ev["video_id"],
                "tracks": ev["tracks"], "track_segments": ev["track_segments"],
                "frames": ev["frames"], "time_s": ev["time_s"], "groups": ev["groups"],
                "windows": {k: {"before": v["before"], "after": v["after"]}
                            for k, v in ev["windows"].items()},
                "sides": ev["sides"], "same_half": ev["same_half"],
                "both_continue": ev["both_continue"], "evidence": ev["evidence"],
                "statistic": {k: (None if v is None else round(v, 4))
                              for k, v in ev["statistic"].items()},
                "samples": ev["samples"], "hypotheses": ev["hypotheses"], "v4": ev["v4"],
                "model_decision": ev["decision"], "outcome": r.get("outcome"),
                "outcome_source": r.get("source"), "statement_id": r.get("statement_id"),
                "needs_user_confirmation": r.get("outcome") == CX.NEEDS_USER,
                # what a "same players" answer could make identified again: the observations
                # of its tracker segments whose whole segment would be automatic
                "value": sum(obs_of.get(sid, 0) for sid in
                             {x for t in ev["track_segments"].values() for x in t.values() if x}
                             if whole_state.get(sid) == P.AUTO_CONFIRMED),
                "ref_digest": ev["ref_digest"], "evidence_version": ev["evidence_version"]})
        units = []
        for tgt, u in structure["units"].items():
            sid = u["track_segment_id"]
            st = whole_state.get(sid)
            units.append(dict(u, ref=None, if_confirmed_state=st,
                              value=obs_of.get(sid, 0) if st == P.AUTO_CONFIRMED else 0,
                              answered_no=tgt in structure["continuity_no"]))
        return {"crossing_model": self.crossing_model_status, "crossing_events": evs,
                "verdict_units": sorted(units, key=lambda u: (-u["value"], u["target"])),
                "verdicts": {"applied": structure["verdicts_applied"],
                             "not_applied": structure["verdicts_not_applied"]}}

    def _uncapped(self, prov: Dict[str, Any]) -> Optional[str]:
        """The category the base gives this score WITHOUT its purity cap."""
        sc = prov.get("identity_score")
        if sc is None:
            return prov.get("confidence_category")
        thr = self.base_cfg["persistent"]["confidence"]
        return ("HIGH" if sc >= float(thr["high"]) else
                "MEDIUM" if sc >= float(thr["medium"]) else "LOW")

    @staticmethod
    def _obs(by_t, seg) -> List[Any]:
        t = by_t.get(seg["track_segment_id"])
        if t is None:
            return []
        return [o for o in t.real_obs if seg["frame_start"] <= o.frame <= seg["frame_end"]]

    # ------------------------------------------------------------------ cross-video
    def cross_video(self, doc, f, user_player, profile_features, jersey_state, reid_state
                    ) -> Dict[str, Any]:
        """Section 27: a profile from earlier videos may PROPOSE the user's player here; it
        binds automatically only with min_independent_evidence kinds of evidence (colour is
        one kind - "same shirt" is never "same person")."""
        cv = self.h["cross_video"]
        if user_player is not None:
            return {"status": "BOUND_BY_USER_IN_THIS_VIDEO"}
        if profile_features is None:
            return {"status": "NO_PROFILE"}
        prof = np.asarray(profile_features, float)
        by_t = {t.id: t for t in f.tracklets}
        per: Dict[str, List[Any]] = {}
        parts = {p["player_id"] for p in doc["players"] if p.get("participant")}
        for e in doc["track_map"]:
            pid = e.get("player_id")
            if pid in parts and e.get("canonical_state") == PI.CONFIRMED_PLAYER:
                t = by_t.get(e["segment_id"])
                if t is not None:
                    per.setdefault(pid, []).extend(t.real_obs)
        sims = sorted(((round(_cos(mean_appearance(o), prof) or -1.0, 4), pid)
                       for pid, o in per.items()), reverse=True)
        sims = [s for s in sims if s[0] > -1.0]
        if not sims:
            return {"status": "NO_MATCH", "reason": "no participant with appearance evidence"}
        kinds = evidence_kinds(jersey_state, reid_state)
        best, pid = sims[0]
        margin = round(best - sims[1][0], 4) if len(sims) > 1 else None
        rec = {"player_id": pid, "similarity": best, "margin": margin,
               "evidence_kinds": kinds, "ranking": [{"player_id": p, "similarity": s}
                                                    for s, p in sims]}
        strong = best >= float(cv["propose_min_similarity"]) and (
            margin is None or margin >= float(cv["propose_min_margin"]))
        if not strong:
            return dict(rec, status="NO_MATCH", reason="below the proposal thresholds")
        if len(kinds) >= int(cv["min_independent_evidence"]):
            return dict(rec, status="AUTO_BOUND", trust="LOW")
        return dict(rec, status="PROPOSED",
                    reason=f"{len(kinds)} independent evidence kind(s) ({', '.join(kinds)}); "
                           f"{cv['min_independent_evidence']} needed to link videos without "
                           f"asking")


def evidence_kinds(jersey_state: str, reid_state: str) -> List[str]:
    """The independent kinds of cross-video evidence currently available."""
    out = ["appearance_colour"]
    if jersey_state == "ACTIVE":
        out.append("jersey")
    if reid_state == "ACTIVE":
        out.append("reid")
    return out


def as_simple_segment(track_segment_id, start, end, obs):
    """A tracklet stand-in restricted to one identity segment (representative frames)."""
    return types.SimpleNamespace(id=track_segment_id, start=start, end=end, real_obs=list(obs))

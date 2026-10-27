"""
PERSISTENT PLAYER IDENTITY MANAGER (player_identity.mode: persistent) - automatic identity with
a human-assisted fallback.

    Video -> person detection -> ByteTrack -> track segments -> [THIS] -> player_id -> analytics

It is not a second identity scorer. The evidence, the global assignment, the state machine and
the false-merge protection are the existing, benchmarked stages - the within-shot stitching of
V4, the cross-cut assignment of V5, the same-kit protection of V5.1 and the track-purity gates
of V6-P - and every one of them keeps reproducing its own stored results. What this layer adds
is what none of them has:

    USER ANCHORS     A person answers "this segment is Player 2" once. That segment (and, when
                     its within-shot chain is not suspected of holding two people, the rest of
                     that chain) is committed BEFORE its batch is assigned: it holds Player 2
                     for occupancy, writes a trusted gallery sample, and seeds V5.1's same-kit
                     exclusion - so the evidence the person added propagates to compatible
                     chains through the existing machinery, never around it. "This is NOT
                     Player 2" makes that pairing infeasible. "Not a player" removes the
                     segment from every player. Contradictory answers are reported, not applied.
    PROVENANCE       Every track segment carries how it got its identity: source (AUTOMATIC,
                     USER_CONFIRMED, USER_REFERENCE, PROPAGATED_FROM_USER, USER_IGNORED), the
                     decision, the decomposable identity_score and its components, the
                     confirmation that caused it, and its uncertainty reasons. Missing
                     evidence is null, never 0.
    CONFIDENCE       HIGH / MEDIUM / LOW / UNCERTAIN from declared thresholds. identity_score is
                     NOT a probability: nothing here is calibrated, and nothing says otherwise.
    REVIEW QUEUE     The uncertain segments worth a person's time, each with a handful of
                     representative frames (beginning, middle, end, best quality, clearest
                     pose, clearest back, first frame after a cut, most typical appearance)
                     and the reference frames of every player it could be.

WHEN UNCERTAIN, IT STAYS UNCERTAIN. A user answer is the only path from IDENTITY_UNCERTAIN to
CONFIRMED_PLAYER that this layer adds, and it is labelled as such everywhere.
"""
from __future__ import annotations

import time
from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from src.identity import identity_confirmations as IC
from src.identity import player_identity as PI
from src.identity import player_identity_production as VP
from src.identity import player_identity_v5 as V5
from src.identity import player_identity_v5_1 as V51
from src.identity import track_purity as TP

PERSISTENT_VERSION = "persistent/1"

# ---------------------------------------------------------------- vocabulary
SOURCE_AUTOMATIC = "AUTOMATIC"
SOURCE_USER = "USER_CONFIRMED"
SOURCE_REFERENCE = "USER_REFERENCE"
SOURCE_PROPAGATED = "PROPAGATED_FROM_USER"
SOURCE_IGNORED = "USER_IGNORED"
SOURCES = (SOURCE_AUTOMATIC, SOURCE_USER, SOURCE_REFERENCE, SOURCE_PROPAGATED, SOURCE_IGNORED)

HIGH, MEDIUM, LOW, UNCERTAIN = "HIGH", "MEDIUM", "LOW", "UNCERTAIN"
NOT_A_PLAYER = "NOT_A_PLAYER"
CATEGORIES = (HIGH, MEDIUM, LOW, UNCERTAIN, NOT_A_PLAYER)

CROSS_CUT_CONFIRMED = "CROSS_CUT_CONFIRMED"
CROSS_CUT_AMBIGUOUS = "CROSS_CUT_AMBIGUOUS"
CROSS_CUT_REJECTED = "CROSS_CUT_REJECTED"

# the brief's evidence names, and which existing component measures each
EVIDENCE_MAP = (("court", ("court", "court_context")),
                ("footpoint", ()),
                ("motion", ("motion",)),
                ("tracklet", ("tracklet", "history")),
                ("pose", ("pose", "body_shape")),
                ("appearance", ("appearance",)),
                ("lower_body", ("lower_body",)),
                ("jersey", ("jersey_name",)),
                ("reid", ("reid",)))
FOOTPOINT_NOTE = ("not a separate component: the court position IS the ground-contact point "
                  "through the frame's validated homography (court evidence)")

USER_ANCHOR = "USER_ANCHOR"
PROPAGATION_WITHIN_SHOT = "WITHIN_SHOT_CONTINUITY"
PROPAGATION_EXCLUSION = "SAME_KIT_EXCLUSION"


# ======================================================================= the resolver
class CrossCutResolverPersistent(VP.CrossCutResolverProduction):
    """V6-P (purity gates, V5.1 protection, V5 assignment) + user anchors."""

    def __init__(self, m):
        super().__init__(m)
        self.pc = m.cfg["persistent"]
        self.uc: IC.UserConstraints = getattr(m, "user_constraints", None) or \
            IC.UserConstraints()
        self.class_player: Dict[str, str] = {}      # user class -> internal player id
        self.user_chain: Dict[str, str] = {}        # chain id -> user class
        self.within_shot: Dict[str, List[str]] = {}  # chain id -> segments it propagated to
        self._seed: Dict[str, Any] = {}             # player -> user chain of this batch
        self.seg_chain: Dict[str, Any] = {}         # segment -> the chain it is in
        self.pstats = Counter()

    # ------------------------------------------------------------------ chains
    def _confirmed_only(self, chain) -> bool:
        return all(self.uc.source_of(t.id) is not None for t in chain.tracklets)

    def chains(self):
        if self.uc.empty:
            out = super().chains()
            self.seg_chain = {t.id: c for c in out for t in c.tracklets}
            return out
        groups: Dict[tuple, List[Any]] = defaultdict(list)
        for t in self.m.tracklets:
            if t.id in self.uc.ignore:
                continue
            k = self.uc.of(t.id)
            elig = self._eligible(t)
            if k is None and not elig:
                continue
            sc = V5.scene_of(self.m, t.first_real)
            key = (t.player_id, sc) if (t.player_id and elig) else ("T", t.id)
            groups[key].append(t)
        out: List[Any] = []
        user: Dict[tuple, list] = defaultdict(list)
        for key, ts in groups.items():
            sc = V5.scene_of(self.m, min(t.first_real for t in ts))
            base_id = f"C{sc}.{key[0] if key[0] != 'T' else key[1]}"
            legacy = key[0] if key[0] != "T" else None
            classes = {self.uc.of(t.id) for t in ts} - {None}
            if not classes:
                out.append(V5.Chain(base_id, sc, ts, legacy))
                continue
            whole = False
            if len(classes) == 1 and any(t.id in self.uc.reference for t in ts):
                # a REFERENCE segment's chain is the player the person was shown as "Player N"
                # - the automatic system already held these segments together. It stays whole:
                # splitting it would strip the rest of the chain from its player (measured on
                # upload_85833c4c32: one answer unassigned 470 correctly identified frames)
                whole = True
                self.pstats["reference_chain_kept_whole"] += 1
            elif len(classes) == 1 and \
                    len(ts) > sum(self.uc.of(t.id) is not None for t in ts):
                # the person vouched for one segment; the rest of its within-shot chain follows
                # only if nothing suggests the chain holds two people
                rep = self.chain_purity(V5.Chain(base_id + "~whole", sc, ts, legacy))
                whole = rep["purity_state"] not in TP.ADVERSE
                self.pstats["within_shot_propagation_" + ("granted" if whole else
                                                           "withheld_purity")] += 1
            if whole or len(ts) == sum(self.uc.of(t.id) is not None for t in ts) and \
                    len(classes) == 1:
                k = next(iter(classes))
                user[(sc, k)].append((ts, legacy))
                continue
            by: Dict[Optional[str], List[Any]] = defaultdict(list)
            for t in ts:
                by[self.uc.of(t.id)].append(t)
            for k, tt in by.items():
                if k is None:
                    out.append(V5.Chain(base_id, sc, tt, legacy))
                else:
                    user[(V5.scene_of(self.m, min(t.first_real for t in tt)), k)].append(
                        (tt, legacy))
        for (sc, k), parts in user.items():
            ts = [t for tt, _ in parts for t in tt]
            legacy = next((lg for _, lg in parts if lg), None)
            ch = V5.Chain(f"C{sc}.{k}", sc, ts, legacy)
            self.user_chain[ch.id] = k
            prop = [t.id for t in ts if self.uc.of(t.id) is None]
            if prop:
                self.within_shot[ch.id] = prop
            out.append(ch)
        self.seg_chain = {t.id: c for c in out for t in c.tracklets}
        # a user chain sorts as the within-shot identity it came from: an answer must not
        # change which player is founded first, or "Player 1" would be renumbered under the
        # person who just named it
        return sorted(out, key=lambda c: (c.scene, c.start,
                                          f"C{c.scene}.{c.legacy_pid}" if c.legacy_pid
                                          else c.id, c.id))

    # ------------------------------------------------------------------ privileges
    def may_anchor(self, chain) -> bool:
        """A chain made only of segments a person confirmed was SEEN to be one person (its
        beginning, middle and end were shown): it may anchor an exclusion whatever the
        purity analyzer could measure."""
        if chain.id in self.user_chain and self._confirmed_only(chain):
            return True
        return super().may_anchor(chain)

    def may_name(self, chain) -> bool:
        if chain.id in self.user_chain and self._confirmed_only(chain):
            return True
        return super().may_name(chain)

    # ------------------------------------------------------------------ scoring
    def _rejected_players(self, chain) -> set:
        """Players a person said this chain is NOT: the player that holds each rejected
        reference segment (whatever its chain was decided to be)."""
        out = set()
        for t in chain.tracklets:
            for ref, c in self.uc.reject.get(t.id, []):
                if self.uc.status.get(c["confirmation_id"], {}).get("status") != IC.APPLIED:
                    continue
                rc = self.seg_chain.get(ref)
                if rc is not None and rc.player is not None:
                    out.add(rc.player)
        return out

    def _score(self, chain, prof, p):
        if self.uc.reject and p.pid in self._rejected_players(chain):
            self.pstats["user_rejections_enforced"] += 1
            return {"feasible": False, "reason": "USER_REJECTED", "components": {}}
        return super()._score(chain, prof, p)

    def assign(self, rows, profs):
        users = [c for c in rows if c.id in self.user_chain]
        if not users:
            return super().assign(rows, profs)
        others = [c for c in rows if c.id not in self.user_chain]
        # the person's players are on screen with these chains: they hold their player while
        # the rest of the batch is assigned (occupancy), and are not competitors in it
        held = []
        for c in users:
            pid = self.class_player.get(self.user_chain[c.id])
            if pid is not None:
                p = self._player(pid)
                p.chains.append(c)
                held.append((p, c))
        try:
            recs_o, scores_o = super().assign(others, profs) if others else ([], [])
        finally:
            for p, c in held:
                p.chains.remove(c)
        it_r, it_s = iter(recs_o), iter(scores_o or [])
        recs, scores = [], []
        P = list(self.players)
        for c in rows:
            if c.id in self.user_chain:
                ev = [dict(self.score(c, profs[c.id], p), player_id=p.pid) for p in P]
                cands = sorted(({"player_id": e["player_id"], "score": e.get("score")}
                                for e in ev if e.get("feasible") and e.get("score") is not None),
                               key=lambda x: -x["score"])
                recs.append({"chain": c.id, "player": None, "score": None,
                             "candidates": cands, "user_anchor": True})
                scores.append([{"feasible": False, "reason": USER_ANCHOR, "components": {}}
                               for _ in P])
                c.v_auto = {e["player_id"]: e for e in ev}
            else:
                recs.append(next(it_r))
                scores.append(next(it_s) if scores_o else None)
        return recs, (scores if scores_o or users else None)

    # ------------------------------------------------------------------ decisions
    def decide(self, rows, recs, scores, profs, first, phase):
        uidx = [i for i, c in enumerate(rows) if c.id in self.user_chain]
        if phase != "batch" or not uidx:
            self._seed = {}
            before = {c.id: c.decision for c in rows}
            super().decide(rows, recs, scores, profs, first, phase)
            self._suggest_only(rows, phase, before)
            return
        self._seed = {}
        for i in uidx:
            c, r = rows[i], recs[i]
            k = self.user_chain[c.id]
            c.record = dict(r)
            pid = self.class_player.get(k)
            if pid is None:
                # the first appearance of the person the user identified founds their player
                c.decision, c.player = (V5.D_FOUNDING if not self.players else V5.D_NEW), None
            else:
                auto = (getattr(c, "v_auto", {}) or {}).get(pid) or {}
                c.decision, c.player = V5.D_CONFIRMED, pid
                c.record.update(player=pid, score=1.0, joint_margin=1.0,
                                automatic_score=auto.get("score"),
                                components=auto.get("components") or {})
                self._seed[pid] = c
            c.record["user"] = {"class": k, "segments": self._user_segments(c)}
            self.pstats["user_chains"] += 1
        rest = [i for i in range(len(rows)) if i not in uidx]
        if rest:
            sub = [rows[i] for i in rest]
            before = {c.id: c.decision for c in sub}
            self._decide_seeded(sub, [recs[i] for i in rest],
                                [scores[i] for i in rest] if scores is not None else None,
                                profs, first, phase,
                                dict(self._seed) if self.pc["propagation"][
                                    "user_anchors_seed_exclusion"] else {})
            self._suggest_only(sub, phase, before)

    def _withheld(self, c) -> Optional[str]:
        """Why an automatic association of `c` may only be a suggestion, or None."""
        if not self.pc["automatic_assignment"]:
            return "AUTOMATIC_ASSIGNMENT_DISABLED"
        prev = [x for x in self._player(c.player).chains if x is not c] if c.player else []
        last = max(prev, key=lambda x: x.end) if prev else None
        same_shot = last is not None and last.scene == c.scene
        if not self.pc["camera_cut_recovery"]["enabled"] and not same_shot:
            return "CAMERA_CUT_RECOVERY_DISABLED"
        if not self.pc["tracklet_stitching"]["enabled"] and same_shot:
            return "TRACKLET_STITCHING_DISABLED"
        return None

    def _suggest_only(self, rows, phase, before) -> None:
        """A switched-off association mechanism: the automatic decision stays a SUGGESTION
        (shown in the review queue) and never feeds a gallery; founders still found, and the
        person's anchors still apply."""
        for c in rows:
            if c.id in self.user_chain:
                continue
            if c.decision in (V5.D_CONFIRMED, V51.D_EXCLUSION):
                why = self._withheld(c)
                if why is None:
                    continue
                c.record["suggested_player"] = c.player
                c.record["suggestion_reason"] = why
                if phase == "batch":
                    c.decision, c.player = V5.D_AMBIGUOUS, None
                else:                            # recovery: the chain stays as it was
                    c.decision, c.player = before.get(c.id, V5.D_AMBIGUOUS), None
                self.pstats["automatic_suggestions_withheld"] += 1

    def _decide_seeded(self, rows, recs, scores, profs, first, phase, seed) -> None:
        """V5.1's `decide`, with the user's chains of this batch already in `anchors` - so a
        same-kit teammate of a user-confirmed chain can be resolved by exclusion exactly as
        it would be by an own-evidence anchor. Identical to V5.1 when `seed` is empty."""
        P = list(self.players)
        idx = {c.id: i for i, c in enumerate(rows)}
        tentative = []
        for c, r in zip(rows, recs):
            if phase == "batch":
                c.record = dict(r)
            if profs[c.id]["frames"] < self.rec["confirmation_frames"] and \
                    r.get("player") is not None:
                c.decision = V5.D_PENDING if phase == "batch" else c.decision
                continue
            if r.get("player") is not None:
                ok = (r["score"] >= self.rec["min_identity_score"] and
                      r["joint_margin"] >= self.rec["ambiguity_margin"])
                if ok:
                    tentative.append((c, r))
                elif phase == "batch":
                    c.decision = V5.D_AMBIGUOUS
                    c.record["provisional_player"] = r["player"]
                continue
            if phase != "batch":
                continue
            best = r.get("best_existing")
            founder = c.cls in (PI.CONFIRMED_PLAYER, PI.PLAYER_CANDIDATE) and \
                len(c.real) >= self.m.cfg["candidate"]["min_valid_observations"]
            if best is not None and best >= self.rec["new_player_max_score"]:
                c.decision = V5.D_LOST
            elif not founder:
                c.decision = (V5.D_PENDING if r.get("candidates") else V5.D_UNMATCHED)
            elif c.v4_uncertain:
                c.decision = V5.D_KEPT_UNCERTAIN
            else:
                c.decision = V5.D_FOUNDING if first else V5.D_NEW
                if not first and self.e_on:
                    self._unmatched_policy(c, profs[c.id])
        anchors: Dict[str, Any] = dict(seed)
        results: Dict[str, Tuple[str, dict]] = {}
        for c, r in tentative:
            d, det = self._evaluate(c, r, scores[idx[c.id]], P, phase, dict(seed), rows)
            results[c.id] = (d, det)
            if d == V5.D_CONFIRMED:
                anchors[r["player"]] = c
        if phase == "batch":
            for c, r in tentative:
                if results[c.id][0] in (V51.D_OWN, V51.D_SAME_KIT, V51.D_SWITCH):
                    results[c.id] = self._evaluate(c, r, scores[idx[c.id]], P, phase, anchors,
                                                   rows)
        for c, r in tentative:
            d, det = results[c.id]
            c.record.setdefault("v51", {}).update(det)
            if d in (V5.D_CONFIRMED, V51.D_EXCLUSION):
                c.decision, c.player = d, r["player"]
                if d == V51.D_EXCLUSION:
                    a = next(anchors[mt] for mt in det["same_kit"]["teammates"]
                             if mt in anchors)
                    c.record["v51"]["anchor_chain"] = a.id
                    if a.id in self.user_chain:
                        c.record["propagated_from_user"] = {
                            "via": PROPAGATION_EXCLUSION, "anchor_chain": a.id,
                            "confirmations": self._confirmation_ids(a)}
                        self.pstats["exclusions_from_user_anchor"] += 1
            else:
                c.decision = d
                c.record["provisional_player"] = r["player"]
            if phase != "batch":
                c.record["v51"]["recovery_decision"] = d
            self.v51[d] += 1

    def confirm_frame(self, chain, pid, taken):
        if chain.id in self.user_chain:
            return chain.start, None                 # a person confirmed it: no pending span
        return super().confirm_frame(chain, pid, taken)

    def _commit(self, c, p, prof, conf, confirm_at):
        super()._commit(c, p, prof, conf, confirm_at)
        k = self.user_chain.get(c.id)
        if k is not None:
            self.class_player.setdefault(k, p.pid)
            if not hasattr(p, "user_anchor_start"):
                p.user_anchor_start = c.start

    # ------------------------------------------------------------------ helpers
    def _user_segments(self, chain) -> dict:
        return {t.id: self.uc.source_of(t.id) or SOURCE_PROPAGATED for t in chain.tracklets}

    def _confirmation_ids(self, chain) -> List[str]:
        out = []
        for t in chain.tracklets:
            c = self.uc.confirmed.get(t.id) or self.uc.reference.get(t.id)
            if c is not None:
                out.append(c["confirmation_id"])
        return sorted(set(out))

    # ------------------------------------------------------------------ write back
    def apply(self, chains) -> None:
        super().apply(chains)
        m = self.m
        ren = getattr(m, "v5_renaming", None) or {}
        forced = set()
        for c in chains:
            k = self.user_chain.get(c.id)
            if k is not None:
                pid = ren.get(c.player) if c.player else None
                if pid:
                    forced.add(pid)
                for t in c.tracklets:
                    conf = self.uc.confirmed.get(t.id) or self.uc.reference.get(t.id)
                    src = self.uc.source_of(t.id) or SOURCE_PROPAGATED
                    t.user = {"source": src, "class": k,
                              "confirmation_id": conf["confirmation_id"] if conf else None,
                              "confirmed_by": conf["confirmed_by"] if conf else None,
                              "confirmed_at": conf["confirmed_at"] if conf else None,
                              "propagated_via": (None if conf else PROPAGATION_WITHIN_SHOT),
                              "anchor_confirmations": self._confirmation_ids(c)}
                    t.reason = "PERSISTENT_" + (src if conf else SOURCE_PROPAGATED)
                    t.state = PI.CONFIRMED
                    t.confidence = 1.0
                    if conf is not None:
                        # a person looked at this segment: the analyzer's doubt over it is
                        # answered; doubt over propagated segments stays
                        t.intervals = [iv for iv in (t.intervals or [])
                                       if not str(iv.get("reason", "")).startswith("PURITY_")]
                continue
            prop = c.record.get("propagated_from_user")
            if prop:
                for t in c.tracklets:
                    t.user = {"source": SOURCE_PROPAGATED, "class": None,
                              "confirmation_id": None, "propagated_via": prop["via"],
                              "anchor_chain": prop["anchor_chain"],
                              "anchor_confirmations": prop["confirmations"]}
        # "not a player": out of every identity
        if self.uc.ignore:
            for ident in m.identities:
                ident.tracklets = [t for t in ident.tracklets if t.id not in self.uc.ignore]
            m.identities = [i for i in m.identities if i.tracklets]
            for t in m.tracklets:
                c = self.uc.ignore.get(t.id)
                if c is None:
                    continue
                t.player_id, t.method = None, PI.M_UNASSIGNED
                t.cls, t.state, t.reason = PI.OFF_COURT_PERSON, PI.OFF_COURT, "USER_IGNORED"
                t.user = {"source": SOURCE_IGNORED, "class": None,
                          "confirmation_id": c["confirmation_id"],
                          "confirmed_by": c["confirmed_by"], "confirmed_at": c["confirmed_at"]}
        for t in m.tracklets:
            if t.id in self.uc.conflict_segments:
                t.user_conflict = list(self.uc.conflict_segments[t.id])
        m.user_forced_participants = forced
        m.persistent_class_player = {k: ren.get(v, v) for k, v in self.class_player.items()}

    def summary(self, chains) -> dict:
        out = super().summary(chains)
        out["persistent"] = {"user_chains": len(self.user_chain),
                             "within_shot_propagation": {k: v for k, v in
                                                         self.within_shot.items()},
                             "stats": dict(self.pstats),
                             "class_player": dict(getattr(self.m, "persistent_class_player",
                                                          {}) or {})}
        return out


def resolve_cross_cut(m) -> dict:
    """The persistent mode's cross-cut step (finalize calls it). Always the full stack - V5
    assignment, V5.1 protection, V6 evidence, V6-P purity - with the user's anchors."""
    m.user_constraints = build_constraints(m)
    m._v5_bounds = None
    events = V5.camera_cut_events(m)
    cut_events = [dict(e, detection_status=(V51.CAMERA_CUT_DETECTION_UNCERTAIN
                                            if e["event"] == V5.LOW_CONFIDENCE_BOUNDARY
                                            else V5.NOT_VALIDATED)) for e in events]
    out = CrossCutResolverPersistent(m).run()
    if not m.cfg["persistent"]["camera_cut_recovery"]["enabled"]:
        out["status"] = "CAMERA_CUT_RECOVERY_DISABLED_SUGGESTIONS_ONLY"
    out["camera_cuts"] = cut_events
    out.update(v5_1_enabled=True, v6_enabled=True, v6_production_enabled=True,
               persistent_enabled=True)
    return out


def _abs(path: str) -> str:
    import os
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return path if os.path.isabs(path) else os.path.join(root, path)


# ======================================================================= constraints
def build_constraints(m) -> IC.UserConstraints:
    pc = m.cfg["persistent"]
    if not pc["user_confirmation"]:
        m.confirmation_source = {"kind": "disabled"}
        return IC.UserConstraints()
    records = getattr(m, "identity_confirmations", None)
    m.confirmation_source = {"kind": "explicit", "records": len(records or [])}
    if records is None:
        store = IC.ConfirmationStore(_abs(pc["confirmations_dir"]))
        records, bad = store.read(m.video_id)
        m.confirmation_source = {"kind": "store", "path": store.path_for(m.video_id),
                                 "sha256": store.digest(m.video_id), "damaged_lines": bad}
    if not records:
        return IC.UserConstraints()
    segs = {t.id: (t.track_id, t.start, t.end, {o.frame for o in t.real_obs})
            for t in m.tracklets}
    return IC.UserConstraints.build(records, segs, m.video_id,
                                    int(m.cfg["v5"]["assignment"]["handover_overlap_frames"]))


# ======================================================================= provenance
def _evidence(components: Optional[dict]) -> Dict[str, Optional[float]]:
    comp = components or {}
    out: Dict[str, Optional[float]] = {}
    for name, keys in EVIDENCE_MAP:
        val = None
        for k in keys:
            v = comp.get(k)
            if isinstance(v, dict):
                v = v.get("value") if v.get("state", PI.MEASURED) == PI.MEASURED else None
            if v is not None:
                val = round(float(v), 4)
                break
        out[name] = val
    return out


def confidence_category(state: str, source: str, score: Optional[float],
                        decision: Optional[str], purity_state: Optional[str],
                        cfg: dict) -> str:
    if state == PI.OFF_COURT_PERSON:
        return NOT_A_PLAYER
    if state != PI.CONFIRMED_PLAYER:
        return UNCERTAIN
    if source in (SOURCE_USER, SOURCE_REFERENCE):
        return HIGH
    cap = HIGH
    if decision == V51.D_EXCLUSION or source == SOURCE_PROPAGATED:
        cap = MEDIUM                     # decided by elimination / continuity, not own evidence
    if purity_state in TP.ADVERSE:
        cap = MEDIUM if cap == HIGH else cap
    if score is None:
        cat = HIGH if decision in (V5.D_FOUNDING, V5.D_NEW) else MEDIUM
    elif score >= float(cfg["high"]):
        cat = HIGH
    elif score >= float(cfg["medium"]):
        cat = MEDIUM
    else:
        cat = LOW
    order = {HIGH: 0, MEDIUM: 1, LOW: 2}
    return cat if order[cat] >= order[cap] else cap


def cross_cut_state(decision: Optional[str]) -> Optional[str]:
    if decision is None:
        return None
    if decision in (V5.D_CONFIRMED, V5.D_RECOVERED, V51.D_EXCLUSION):
        return CROSS_CUT_CONFIRMED
    if decision in (V5.D_FOUNDING, V5.D_NEW, V5.D_UNMATCHED):
        return None
    if decision in (V51.D_SWITCH,) or str(decision).startswith("IDENTITY_CONFLICT"):
        return CROSS_CUT_REJECTED
    return CROSS_CUT_AMBIGUOUS


def provenance_of(m, t, entry: dict) -> dict:
    """The explanation of one track_map row (brief section 17)."""
    pc = m.cfg["persistent"]
    user = getattr(t, "user", None) or {}
    source = user.get("source") or SOURCE_AUTOMATIC
    cc = getattr(t, "cross_cut", None) or {}
    decision = cc.get("decision")
    state = entry.get("canonical_state")
    purity = ((getattr(t, "purity", None) or {}).get("chain") or {}).get("purity_state")
    if source in (SOURCE_USER, SOURCE_REFERENCE):
        score = None
    elif decision in (V5.D_CONFIRMED, V5.D_RECOVERED, V51.D_EXCLUSION) and \
            cc.get("score") is not None:
        score = cc.get("score")
    else:
        score = entry.get("association_confidence")
    score = None if score is None else round(float(score), 4)
    reasons = []
    if state not in (PI.CONFIRMED_PLAYER, PI.OFF_COURT_PERSON):
        reasons.append(state)
    if decision and cross_cut_state(decision) == CROSS_CUT_AMBIGUOUS:
        reasons.append(decision)
    if t.reason and t.reason.startswith(("V51_", "V5_", "V6", "V4_")) and \
            state != PI.CONFIRMED_PLAYER:
        reasons.append(t.reason)
    if purity in TP.NOT_ESTABLISHED:
        reasons.append(f"PURITY_{purity}")
    if getattr(t, "user_conflict", None):
        reasons.append("USER_CONFIRMATION_CONFLICT")
    for iv in entry.get("intervals") or []:
        reasons.append(f"{iv['state']}:{iv['start_frame']}-{iv['end_frame']}:{iv.get('reason')}")
    out = {
        "player_id": entry.get("public_player_id"),
        "internal_player_id": entry.get("player_id"),
        "track_id": entry.get("track_id"),
        "track_segment_id": entry.get("segment_id"),
        "identity_state": state,
        "source": source,
        "decision": decision or entry.get("association_method"),
        "cross_cut_state": cross_cut_state(decision),
        "identity_score": score,
        "identity_score_is_probability": False,
        "confidence_category": confidence_category(state, source, score, decision, purity,
                                                   pc["confidence"]),
        "evidence": _evidence(t.components if source == SOURCE_AUTOMATIC or
                              source == SOURCE_PROPAGATED else
                              {k: v.get("value") if isinstance(v, dict) else v
                               for k, v in (cc.get("components") or {}).items()}
                              or t.components),
        "evidence_notes": {"footpoint": FOOTPOINT_NOTE},
        "purity_state": purity,
        "uncertainty_reasons": sorted(set(reasons)),
    }
    if source != SOURCE_AUTOMATIC:
        out.update({k: user.get(k) for k in ("confirmation_id", "confirmed_by", "confirmed_at",
                                             "propagated_via", "anchor_confirmations")
                    if user.get(k) is not None})
    return out


# ======================================================================= representative frames
def representative_frames(m, t, max_frames: int, min_separation_s: float,
                          cuts: Sequence[int] = ()) -> List[dict]:
    """Section 16: a handful of distinct frames that let a person decide - never dozens."""
    real = [o for o in t.real_obs]
    if not real:
        return []
    roles: List[Tuple[str, Any]] = [("beginning", real[0]), ("middle", real[len(real) // 2]),
                                    ("end", real[-1])]
    roles.append(("highest_quality", max(real, key=lambda o: (o.h, o.conf or 0.0))))
    posed = [o for o in real if o.pose_q is not None]
    if posed:
        roles.append(("clearest_pose", max(posed, key=lambda o: (o.pose_q, o.h))))
    back = [o for o in real if o.facing == "BACK"]
    if back:
        roles.append(("clearest_jersey", max(back, key=lambda o: o.h)))
    for c in sorted(cuts):
        if t.start <= c <= t.end:
            post = next((o for o in real if o.frame >= c), None)
            if post is not None:
                roles.append(("post_camera_cut", post))
    apps = [o for o in real if o.app is not None]
    if len(apps) >= 2:
        mean = np.mean([o.app for o in apps], axis=0)
        roles.append(("strongest_evidence",
                      max(apps, key=lambda o: float(np.dot(o.app, mean) /
                                                    (np.linalg.norm(o.app) *
                                                     np.linalg.norm(mean) + 1e-9)))))
    sep = max(1, int(round(min_separation_s * m.fps)))
    picked: List[dict] = []
    for role, o in roles:
        near = next((p for p in picked if abs(p["frame"] - o.frame) < sep), None)
        if near is not None:
            if role not in near["roles"]:
                near["roles"].append(role)
            continue
        if len(picked) >= max_frames:
            continue
        picked.append({"frame": o.frame, "bbox": [round(v, 1) for v in o.bbox],
                       "roles": [role], "box_height_px": round(o.h, 1),
                       "facing": o.facing})
    return sorted(picked, key=lambda p: p["frame"])


def _reference_segment(rows: List[dict], pid: str) -> Optional[dict]:
    """The segment an answer "this is Player N" binds to: the player's FIRST APPEARANCE.

    Its chain is the earliest of that player, so an anchored class always founds (or joins)
    the player in the place the automatic resolution put it. A later segment would let the
    answered segment come first, found a new player and split "Player N" in two (measured on
    upload_85833c4c32 before this rule). The frames shown for the option come from this same
    segment, so the answer means exactly what the person saw."""
    mine = [e for e in rows if e.get("public_player_id") == pid and
            e.get("canonical_state") == PI.CONFIRMED_PLAYER]
    if not mine:
        return None
    return min(mine, key=lambda e: (e["start_frame"], e["segment_id"]))


def review_queue(m, track_map: List[dict], players: List[dict]) -> dict:
    """Section 15: the uncertain segments worth a person's time, most impactful first, with
    the reference frames of every player they could be. Not stored as a decision."""
    rc = m.cfg["persistent"]["review"]
    cuts = sorted(e["frame"] for e in ((getattr(m, "v5_result", None) or {}).get("camera_cuts")
                                       or []))
    by_id = {t.id: t for t in m.tracklets}
    parts = sorted((p for p in players if p.get("participant")),
                   key=lambda p: p.get("display_index") or 10 ** 6)
    options = []
    for p in parts:
        ref = _reference_segment(track_map, p["player_id"])
        t = by_id.get(ref["segment_id"]) if ref else None
        options.append({
            "player_id": p["player_id"], "label": f"Player {p.get('display_index')}",
            "reference_segment_id": ref["segment_id"] if ref else None,
            "reference_frames": (representative_frames(m, t, 3, rc["min_frame_separation_s"])
                                 if t is not None else [])})
    items = []
    for e in track_map:
        t = by_id.get(e["segment_id"])
        if t is None or (getattr(t, "user", None) or {}).get("source") in (
                SOURCE_USER, SOURCE_IGNORED):
            continue
        state = e.get("canonical_state")
        prov = e.get("provenance") or {}
        uncertain = state in (PI.IDENTITY_UNCERTAIN, PI.IDENTITY_CONFLICT, PI.RECOVERY_PENDING,
                              PI.PLAYER_CANDIDATE, PI.NEW_TRACK_CANDIDATE) or \
            prov.get("confidence_category") in (LOW, UNCERTAIN) and state != PI.OFF_COURT_PERSON
        if not uncertain or t.cls == PI.OFF_COURT_PERSON:
            continue
        n_real = len(t.real_obs)
        if n_real < int(rc["min_segment_observations"]):
            continue
        cand = [x for x in (e.get("cross_cut") or {}).get("candidates") or []
                if x.get("player_id")][:3]
        items.append({
            "track_segment_id": e["segment_id"], "track_id": e["track_id"],
            "start_frame": e["start_frame"], "end_frame": e["end_frame"],
            "observations": n_real, "duration_s": round(n_real / m.fps, 2),
            "identity_state": state,
            "confidence_category": prov.get("confidence_category"),
            "reasons": prov.get("uncertainty_reasons") or [],
            "current_player_id": e.get("public_player_id"),
            "suggestions": [{"player_id": x["player_id"],
                             "identity_score": (None if x.get("score") is None
                                                else round(float(x["score"]), 4))}
                            for x in cand],
            "representative_frames": representative_frames(
                m, t, int(rc["max_frames"]), float(rc["min_frame_separation_s"]), cuts),
        })
    items.sort(key=lambda x: -x["observations"])
    total = sum(x["observations"] for x in items)
    return {"items": items[:int(rc["max_items"])], "pending_segments": len(items),
            "pending_observations": total, "player_options": options,
            "choices": ["PLAYER", "NEW_PLAYER", "IGNORE"],
            "note": "AI uncertain: a person decides; answers are anchors, never overwritten"}


def feature_manifest(cfg: dict) -> dict:
    """Section 27: every feature with its version, model, thresholds, licence and approval -
    the licence and approval come from the model registries, never from this configuration
    (a second, editable copy of an approval would be a way to forge one)."""
    from src.identity import player_identity_v6_evidence as EV
    pc = cfg["persistent"]

    def reg(kind, name):
        if not name or name == "none":
            return {"model": None, "license_status": "NOT_APPLICABLE",
                    "approval_status": "NOT_APPLICABLE"}
        path, key = ((EV.JERSEY_REGISTRY, "providers") if kind == "jersey"
                     else (EV.REID_REGISTRY, "models"))
        e = EV._entry(EV.load_registry(path), key, name) or {}
        ap = e.get("approval") or {}
        return {"model": name, "license_status": e.get("license") or "NOT_IN_REGISTRY",
                "approval_status": ap.get("status") or "NOT_IN_REGISTRY",
                "approved_by": ap.get("approved_by"), "sha256": e.get("sha256") or
                e.get("model_blob_sha256")}
    none = {"model": None, "license_status": "NOT_APPLICABLE (own code)",
            "approval_status": "NOT_APPLICABLE"}
    return {
        "automatic_assignment": dict(none, enabled=pc["automatic_assignment"],
                                     version="V5 assignment + V5.1 acceptance",
                                     thresholds={k: cfg["v5"]["recovery"][k] for k in (
                                         "min_identity_score", "ambiguity_margin",
                                         "new_player_max_score")}),
        "user_confirmation": dict(none, enabled=pc["user_confirmation"],
                                  version=PERSISTENT_VERSION, thresholds=None),
        "camera_cut_recovery": dict(none, enabled=pc["camera_cut_recovery"]["enabled"],
                                    version="V5 cross-cut", thresholds=None),
        "tracklet_stitching": dict(none, enabled=pc["tracklet_stitching"]["enabled"],
                                   version="v1/V4 stitching",
                                   thresholds={"max_gap_seconds":
                                               cfg["stitching"]["max_gap_seconds"]}),
        "same_kit_protection": dict(none, enabled=bool(
                                        cfg["v5_1"]["same_kit"]["conflict_detection"]),
                                    switch=pc["same_kit_protection"]["enabled"],
                                    version="V5.1",
                                    thresholds={"appearance_dominance_limit": cfg["v5_1"][
                                        "same_kit"]["appearance_dominance_limit"]}),
        "false_merge_protection": dict(none, enabled=bool(
                                           cfg["v5_1"]["identity_inertia"]["enabled"] or
                                           cfg["v5_1"]["temporal_confirmation"]["enabled"] or
                                           cfg["v6_production"]["purity"]["enabled"]),
                                       switch=pc["false_merge_protection"]["enabled"],
                                       components={
                                           "identity_inertia":
                                               cfg["v5_1"]["identity_inertia"]["enabled"],
                                           "temporal_confirmation":
                                               cfg["v5_1"]["temporal_confirmation"]["enabled"],
                                           "track_purity":
                                               cfg["v6_production"]["purity"]["enabled"]},
                                       version="V5.1 inertia + V6-P purity gates",
                                       thresholds={k: cfg["v6_production"]["purity"][k] for k in (
                                           "suspect_similarity", "impure_similarity",
                                           "min_votes")}),
        "jersey_ocr": dict(reg("jersey", pc["jersey_ocr"]["provider"]),
                           enabled=pc["jersey_ocr"]["enabled"], version="V6 consensus",
                           thresholds={k: cfg["v6"]["jersey"][k] for k in (
                               "match_similarity", "mismatch_similarity")}),
        "reid": dict(reg("reid", pc["reid"]["provider"]), enabled=pc["reid"]["enabled"],
                     version="V6 provider interface", thresholds={"weight": cfg["v6"]["reid"][
                         "weight"]}),
    }


def persistent_block(m, track_map: List[dict], players: List[dict]) -> dict:
    """The `persistent` section of a resolution document."""
    uc = getattr(m, "user_constraints", None) or IC.UserConstraints()
    cats = Counter((e.get("provenance") or {}).get("confidence_category") for e in track_map)
    srcs = Counter((e.get("provenance") or {}).get("source") for e in track_map)
    missing = [e["segment_id"] for e in track_map if not e.get("provenance") or
               (e["provenance"].get("source") not in SOURCES)]
    return {
        "version": PERSISTENT_VERSION,
        "identity_namespace": {"video_id": m.video_id,
                               "video_identity_id_format": "<video_id>:<player_id>",
                               "cross_video": "never automatic: a persistent_user_player_id "
                                              "exists only after a person links one"},
        "features": feature_manifest(m.cfg),
        "user_constraints": uc.summary(),
        "confirmation_source": getattr(m, "confirmation_source", None),
        "confidence_counts": dict(cats),
        "source_counts": dict(srcs),
        "provenance_complete": not missing,
        "segments_without_provenance": missing,
        "review": review_queue(m, track_map, players),
        "identity_score_is_probability": False,
    }


# ======================================================================= the API
class TrackSegment(dict):
    """Section 7 - one identity-consistent piece of a tracker track, as the manager sees it."""


class PersistentIdentityManager:
    """The persistent identity API (brief section 2).

        mgr = PersistentIdentityManager(cfg, video_id=..., fps=..., expected_player_count=4)
        for rec in frame_records: mgr.ingest(rec)       # tracker output, one frame at a time
        mgr.attach_video(path)                          # appearance evidence (one decode)
        doc = mgr.resolve()                             # player_identity/1 + `persistent`
        mgr.player_of(track_id, frame)                  # the downstream contract
        mgr.review_queue()                              # what to ask a person
        mgr.confirm("T33.1", "PLAYER", player_id="P2", confirmed_by="coach")   # then resolve()

    The underlying stages are `player_identity.PlayerIdentityManager` in mode `persistent`.
    """

    def __init__(self, config: Optional[dict] = None, *, video_id: str, fps: float,
                 match_mode: Optional[str] = None, confirmations: Optional[List[dict]] = None,
                 store: Optional[IC.ConfirmationStore] = None):
        cfg = dict(config or {})
        cfg.setdefault("mode", PI.MODE_PERSISTENT)
        if cfg["mode"] != PI.MODE_PERSISTENT:
            raise PI.PlayerIdentityError("PersistentIdentityManager runs mode `persistent`")
        self.cfg = PI.merge_config(cfg)
        self.video_id, self.fps, self.match_mode = video_id, float(fps), match_mode
        self.store = store
        self._confirmations: Optional[List[dict]] = (list(confirmations)
                                                     if confirmations is not None else None)
        self.m = PI.PlayerIdentityManager(self.cfg, video_id=video_id, fps=fps,
                                          match_mode=match_mode)
        self.doc: Optional[dict] = None

    # ---- input
    def ingest(self, record: dict) -> None:
        self.m.update(record)

    def ingest_records(self, records: Iterable[dict]) -> int:
        n = 0
        for r in records:
            self.m.update(r)
            n += 1
        return n

    def attach_video(self, video_path: Optional[str]) -> dict:
        from src.identity import player_identity_io as IO
        return IO.add_appearance(self.m, video_path)

    # ---- resolution
    def confirmations(self) -> List[dict]:
        if self._confirmations is not None:
            return list(self._confirmations)
        if self.store is not None:
            return self.store.read(self.video_id)[0]
        return []

    def resolve(self) -> dict:
        m = self.m.fork(self.cfg)
        m.identity_confirmations = self.confirmations()
        self.doc = m.finalize()
        self._resolved = m
        return self.doc

    def _need(self) -> dict:
        if self.doc is None:
            raise PI.PlayerIdentityError("resolve() first")
        return self.doc

    # ---- accessors
    def player_of(self, track_id: Optional[int], frame: int) -> dict:
        """Section 21: {frame_id, player_id, track_id, track_segment_id, identity_state,
        confidence_category, source}. Raw tracker ids are kept, never promoted."""
        doc = self._need()
        res = PI.Resolution(doc)
        base = res.event_contract(track_id, frame)
        e = res.entry(track_id, frame) if track_id is not None else None
        prov = (e or {}).get("provenance") or {}
        state = res.canonical_state(track_id, frame)
        return {"frame_id": int(frame), "player_id": base.get("player_id"),
                "track_id": base.get("track_id"),
                "track_segment_id": base.get("track_segment_id"),
                "identity_state": state,
                "confidence_category": (prov.get("confidence_category")
                                        if state == PI.CONFIRMED_PLAYER else
                                        (NOT_A_PLAYER if state == PI.OFF_COURT_PERSON
                                         else UNCERTAIN)),
                "source": prov.get("source")}

    def provenance(self, track_segment_id: str) -> Optional[dict]:
        doc = self._need()
        e = next((x for x in doc["track_map"] if x["segment_id"] == track_segment_id), None)
        return None if e is None else e.get("provenance")

    def segments(self) -> List[TrackSegment]:
        doc = self._need()
        m = self._resolved
        by_id = {t.id: t for t in m.tracklets}
        out = []
        for e in doc["track_map"]:
            t = by_id.get(e["segment_id"])
            real = t.real_obs if t is not None else []
            court = [o.court for o in real if o.court is not None]
            spd = []
            for a, b in zip(real, real[1:]):
                if a.court is not None and b.court is not None and b.t > a.t:
                    spd.append(float(np.hypot(b.court[0] - a.court[0],
                                              b.court[1] - a.court[1]) / (b.t - a.t)))
            prov = e.get("provenance") or {}
            out.append(TrackSegment(
                segment_id=e["segment_id"], track_id=e["track_id"],
                first_frame=e["start_frame"], last_frame=e["end_frame"],
                duration_s=round((e["end_frame"] - e["start_frame"] + 1) / m.fps, 3),
                court_positions=[(round(c[0], 3), round(c[1], 3)) for c in court[::10]],
                footpoints=[None if o.foot_img is None else
                            (round(o.foot_img[0], 1), round(o.foot_img[1], 1))
                            for o in real[::10]],
                pose_summary={"mean_pose_quality": (round(float(np.mean(
                    [o.pose_q for o in real if o.pose_q is not None])), 4)
                    if any(o.pose_q is not None for o in real) else None)},
                motion={"median_speed_mps": (round(float(np.median(spd)), 3) if spd else None),
                        "samples": len(spd)},
                appearance_evidence={"samples": sum(o.app is not None for o in real)},
                jersey_evidence=None,
                quality={"real_observations": len(real),
                         "mean_box_height_px": (round(float(np.mean([o.h for o in real])), 1)
                                                if real else None)},
                identity_candidates=(e.get("cross_cut") or {}).get("candidates") or [],
                assigned_player_id=e.get("public_player_id"),
                confidence=prov.get("identity_score"),
                confidence_category=prov.get("confidence_category"),
                uncertainty_reasons=prov.get("uncertainty_reasons") or [],
                source=prov.get("source")))
        return out

    def gallery(self) -> List[dict]:
        """Section 14: the in-video identity gallery (one namespace per video)."""
        doc = self._need()
        return [{"player_id": p["player_id"], "public_player_id": p.get("public_player_id"),
                 "video_identity_id": IC.UserPlayerRegistry.video_identity_id(
                     self.video_id, p["player_id"]),
                 "creation_frame": p["first_seen_frame"], "last_seen_frame": p["last_seen_frame"],
                 "court_position_history": p.get("court_history"),
                 "identity_confidence": p.get("identity_confidence"),
                 "state": p.get("canonical_state"), "gallery": p.get("gallery"),
                 "participant": p.get("participant")}
                for p in doc["players"]]

    def review_queue(self) -> dict:
        return (self._need().get("persistent") or {}).get("review") or {}

    def confirm(self, track_segment_id: str, decision: str, *, confirmed_by: str,
                player_id: Optional[str] = None,
                presented_frames: Optional[Sequence[int]] = None, note: str = "") -> dict:
        """Record a person's answer (append-only) and return it. Call resolve() to apply."""
        doc = self._need()
        e = next((x for x in doc["track_map"] if x["segment_id"] == track_segment_id), None)
        if e is None:
            raise IC.ConfirmationError(f"no segment {track_segment_id} in this resolution")
        opt = None
        if decision in (IC.PLAYER, IC.REJECT):
            opts = {o["player_id"]: o for o in self.review_queue().get("player_options") or []}
            opt = opts.get(player_id)
            if opt is None or not opt.get("reference_segment_id"):
                raise IC.ConfirmationError(f"{player_id!r} is not a player shown to the person")
        rec = IC.make_confirmation(
            self.video_id, track_segment_id, decision, confirmed_by=confirmed_by,
            track_id=e["track_id"], start_frame=e["start_frame"], end_frame=e["end_frame"],
            target_player_id=player_id, target_player_label=(opt or {}).get("label"),
            target_reference_segment_id=(opt or {}).get("reference_segment_id"),
            presented_frames=presented_frames,
            reference_frames=[f["frame"] for f in (opt or {}).get("reference_frames") or []],
            resolution_digest=PI.config_digest({"track_map_rows": len(doc["track_map"]),
                                                "players": [p["player_id"]
                                                            for p in doc["players"]]}),
            config_digest=doc.get("config_digest"), note=note)
        if self.store is not None:
            self.store.append(rec)
        if self._confirmations is not None or self.store is None:
            self._confirmations = (self._confirmations or []) + [rec]
        return rec

    def overlay(self, frame: int) -> List[dict]:
        """Section 22: what the debug overlay draws for one frame."""
        doc = self._need()
        res = PI.Resolution(doc)
        out = []
        for e in doc["track_map"]:
            if not e["start_frame"] <= frame <= e["end_frame"]:
                continue
            c = self.player_of(e["track_id"], frame)
            prov = e.get("provenance") or {}
            out.append(overlay_label(c, prov, res.label(c["player_id"])
                                     if c["player_id"] else None))
        return out


def overlay_label(contract: dict, prov: dict, label: Optional[str]) -> dict:
    """PLAYER_2 / ID: HIGH / SRC: AUTO   or   PLAYER_3 / ID: UNCERTAIN / ... / REASON: ...
    An uncertain player is never drawn as identified."""
    cat = contract.get("confidence_category") or UNCERTAIN
    src = {SOURCE_AUTOMATIC: "AUTO", SOURCE_USER: "USER", SOURCE_REFERENCE: "USER",
           SOURCE_PROPAGATED: "AUTO+USER", SOURCE_IGNORED: "USER"}.get(
        contract.get("source") or "", "AUTO")
    certain = contract.get("identity_state") == PI.CONFIRMED_PLAYER and cat in (HIGH, MEDIUM,
                                                                                LOW)
    name = (label or "").upper().replace(" ", "_") if certain and label else (
        "OFF_COURT" if contract.get("identity_state") == PI.OFF_COURT_PERSON else "UNKNOWN")
    reasons = prov.get("uncertainty_reasons") or []
    lines = [name, f"ID: {cat}", f"SRC: {src}",
             f"T{contract.get('track_id')} {contract.get('track_segment_id')}"]
    if not certain and reasons:
        specific = [r for r in reasons if r not in PI.CANONICAL_STATES and
                    not str(r).startswith(("V51_", "V5_"))]
        lines.append("REASON: " + str((specific or reasons)[0])[:40])
    return {"track_id": contract.get("track_id"),
            "track_segment_id": contract.get("track_segment_id"),
            "player_id": contract.get("player_id") if certain else None,
            "label": name, "confidence_category": cat, "source": src,
            "identity_state": contract.get("identity_state"), "lines": lines,
            "identified": certain}

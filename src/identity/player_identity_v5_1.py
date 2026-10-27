"""
Identity V5.1 (player_identity.mode: v5_1): V5 HARDENED AGAINST SAME-KIT TEAMMATE SWAPS.

F-V5-1 (reports/PLAYER_IDENTITY_V5_1_FAILURE_AUDIT.md): across a camera cut V5 confirmed
same-kit teammates into each other's persistent players - the joint margin was measured against
a dummy "new player" column and against the teammate's evidence, the cross-team guard removed a
true teammate, colour channels that saturate (or invert) for one kit decided, and one wrong
commit wrote each teammate's crops into the other's gallery.

V5.1 keeps V5's evidence (`player_identity_v5.CrossCutResolver._score`, the same components,
weights, constraints and gallery) and changes HOW a cross-cut decision is accepted. Every
mechanism is switchable (the ablation arms of the V5.1 benchmark):

    B  identity inertia       a chain whose raw tracker id continues across the cut has a
                              CURRENT identity (the player that piece of track carried). A
                              switch away from it needs its own score margin >= switch_margin;
                              otherwise IDENTITY_SWITCH_REJECTED -> IDENTITY_CONFLICT (never a
                              silent retention: the tracker swaps teammates at cuts too)
    C  switch cost            the same inertia inside the joint assignment: switching pays
                              switch_cost
    D  temporal confirmation  (i) the chain's own evidence must not rank another free player
                              above the assigned one - unless that player is held by a chain of
                              the same batch, on screen at the same time, that prefers it
                              itself; (ii) most 30-frame windows must favour the assigned player
    E  same-kit protection    SAME_KIT = the cross-team guard cannot separate two players'
                              shirts. A decision between same-kit players needs the chain's OWN
                              appearance-type margin over every competing teammate (pose,
                              history, court and the new-player column cannot create it); a
                              teammate the guard removed still competes. The other teammate of
                              such an anchor, born in the SAME post-cut batch and on screen
                              with it, follows by exclusion. Otherwise
                              SAME_KIT_CONFLICT_UNRESOLVED -> IDENTITY_UNCERTAIN. Gallery: no
                              write from an exclusion, none from the first frames after a cut,
                              none from a chain closer to a teammate. An unmatched chain that
                              still resembles a known player does not found a new player while
                              the roster of the declared format is full: RECOVERY_PENDING.
    F  adaptive body crops    partially occluded boxes contribute the regions that are visible
                              (player_identity_io.best_visible_body_crop)
    (G ReID: no approved model exists; the provider stays UNAVAILABLE)

Temporal recovery runs under the same rules (exclusion never applies there), and a recovery
decision that changes the first pass's provisional player is a switch.
"""
from __future__ import annotations

import math
import time
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from src.identity import player_identity as PI
from src.identity import player_identity_v5 as V5

# ---------------------------------------------------------------- vocabulary
D_EXCLUSION = "CROSS_CUT_CONFIRMED_BY_EXCLUSION"
D_SAME_KIT = "SAME_KIT_CONFLICT_UNRESOLVED"
D_SWITCH = "IDENTITY_SWITCH_REJECTED"
D_WINDOWS = "TEMPORAL_CONFIRMATION_FAILED"
D_OWN = "ASSIGNMENT_AGAINST_OWN_EVIDENCE"
D_PENDING_KNOWN = "RECOVERY_PENDING_POSSIBLE_KNOWN_PLAYER"
V51_DECISIONS = (D_EXCLUSION, D_SAME_KIT, D_SWITCH, D_WINDOWS, D_OWN, D_PENDING_KNOWN)
DECISIONS = V5.DECISIONS + V51_DECISIONS
ASSIGNED = V5.ASSIGNED + (D_EXCLUSION,)
OPEN = (V5.D_AMBIGUOUS, V5.D_LOST, V5.D_PENDING, V5.D_KEPT_UNCERTAIN, D_SAME_KIT, D_SWITCH,
        D_WINDOWS, D_OWN, D_PENDING_KNOWN)
# how V5's write-back treats each V5.1 decision (the tracklet then gets the V5.1 reason/state)
AS_V5 = {D_EXCLUSION: V5.D_CONFIRMED, D_SAME_KIT: V5.D_AMBIGUOUS, D_SWITCH: V5.D_AMBIGUOUS,
         D_WINDOWS: V5.D_AMBIGUOUS, D_OWN: V5.D_AMBIGUOUS, D_PENDING_KNOWN: V5.D_PENDING}
ROSTER = {PI.SINGLES: 2, PI.DOUBLES: 4}
CAMERA_CUT_DETECTION_UNCERTAIN = "CAMERA_CUT_DETECTION_UNCERTAIN"
BODY_PARTS = ("upper_body", "lower_body", "shoes", "pose", "reid")


class CrossCutResolverV51(V5.CrossCutResolver):
    def __init__(self, m):
        super().__init__(m)
        self.c51 = m.cfg["v5_1"]
        # V5.1 accepts decisions with its own recovery values (equal to V5's by default);
        # a new dict - the configuration is never mutated
        self.rec = dict(self.rec, **self.c51["recovery"])
        self.ii = self.c51["identity_inertia"]
        self.tc = self.c51["temporal_confirmation"]
        self.sk = self.c51["same_kit"]
        self.g51 = self.c51["gallery"]
        self.bc = self.c51["body_crops"]
        self.adaptive = bool(self.bc["adaptive_selection"])
        self.e_on = bool(self.sk["conflict_detection"])
        self.all_chains: List[V5.Chain] = []
        self.chain_of: Dict[int, V5.Chain] = {}
        self._allowed_cache: Dict[str, set] = {}
        self.v51 = Counter()

    # ------------------------------------------------------------------ evidence
    def _allowed(self, chain: V5.Chain) -> set:
        a = self._allowed_cache.get(chain.id)
        if a is None:
            a = set()
            for t in chain.tracklets:
                a |= {o.frame for o in self.m._gallery_obs(t) if o.real}
            self._allowed_cache[chain.id] = a
        return a

    def _profile_from(self, chain: V5.Chain, sub: list) -> dict:
        """V5's profile over the real observations `sub`, plus (adaptive) the visible regions
        of partially occluded boxes."""
        need = int(self.m.cfg["swap"]["min_samples"])
        minq = float(self.gc["min_quality"])
        allowed = self._allowed(chain)
        obs = [o for o in sub if o.frame in allowed and o.h >= minq]
        part = [o.partial for o in obs if self.adaptive and o.partial]
        out: Dict[str, Any] = {"frames": len(sub)}
        es = [o.app for o in obs if o.app is not None] if self.m.cfg["appearance"] else []
        if self.bc["upper_body"]:
            es += [p["appearance"] for p in part if p.get("appearance") is not None]
        out["n_appearance"] = len(es)
        if len(es) >= need:
            out["appearance"] = PI._mean_unit(es)
        if self.m.cfg["lower_body"]:
            for ch in PI.LOWER_CHANNELS:
                es = [o.low[ch] for o in obs if o.low and o.low.get(ch) is not None]
                if self.bc["lower_body"] and (ch != "shoes" or self.bc["shoes"]):
                    es += [p[ch] for p in part if p.get(ch) is not None]
                if len(es) >= need:
                    out[ch] = PI._mean_unit(es)
        if self.m.cfg["pose"]:
            vs = [o.pose_vec for o in obs if o.pose_vec is not None]
            if len(vs) >= self.m.cfg["pose_evidence"]["min_frames"]:
                out["pose"] = np.median(np.stack(vs), axis=0)
        es = [o.reid for o in obs if o.reid is not None]
        if self.reid.available() and len(es) >= need:
            out["reid"] = PI._mean_unit(es)
        ys = [o.court[1] for o in obs if o.court is not None]
        out["half"] = (None if not ys else "NEAR" if float(np.median(ys)) >= PI.NET_Y
                       else "FAR")
        out["n_partial"] = len(part)
        return out

    def profile(self, chain: V5.Chain, window: Optional[int] = None,
                start_frame: Optional[int] = None) -> dict:
        if not self.adaptive and start_frame is None:
            return super().profile(chain, window)          # V5's own code path
        sub = chain.real if window is None else chain.real[:max(0, int(window))]
        if start_frame is not None:
            sub = [o for o in sub if o.frame >= start_frame]
        return self._profile_from(chain, sub)

    def profile_range(self, chain: V5.Chain, lo: int, hi: int) -> Optional[dict]:
        sub = chain.real[lo:hi]
        return self._profile_from(chain, sub) if sub else None

    def _app_type(self, chain: V5.Chain, prof: dict, p: V5.Player) -> Optional[float]:
        """Appearance-type evidence only (ReID, shirt, lower body) - the same values V5's
        components carry - computed WITHOUT the cross-team guard or the occupancy rule, so a
        teammate those removed can still be compared."""
        g, t, vals = p.gallery, chain.t0, []
        if self.reid.available() and prof.get("reid") is not None and g.has("reid"):
            v = g.similarity("reid", prof["reid"], t)
            if v is not None:
                vals.append(v)
        if prof.get("appearance") is not None and g.has("appearance"):
            raw = g.similarity("appearance", prof["appearance"], t)
            if raw is not None:
                vals.append(self._map(raw))
        sims = [g.similarity(ch, prof[ch], t) for ch in PI.LOWER_CHANNELS
                if prof.get(ch) is not None and g.has(ch)]
        sims = [s for s in sims if s is not None]
        if sims:
            vals.append(self._map(float(np.mean(sims))))
        return float(np.mean(vals)) if vals else None

    def _raw_shirt(self, chain: V5.Chain, prof: dict, p: V5.Player) -> Optional[float]:
        if prof.get("appearance") is None or not p.gallery.has("appearance"):
            return None
        return p.gallery.similarity("appearance", prof["appearance"], chain.t0)

    def body_parts(self, prof: dict) -> dict:
        """Brief section 20: each body region MEASURED or UNAVAILABLE on its own - a region
        that was not visible is missing evidence, never evidence against."""
        def st(ok):
            return V5.MEASURED if ok else V5.UNAVAILABLE
        return {"upper_body": st(prof.get("appearance") is not None),
                "lower_body": st(any(prof.get(c) is not None for c in ("shorts", "shins"))),
                "shoes": st(prof.get("shoes") is not None),
                "pose": st(prof.get("pose") is not None),
                "reid": st(prof.get("reid") is not None),
                "reid_reason": None if self.reid.available() else self.reid.reason,
                "partial_crops_used": int(prof.get("n_partial") or 0)}

    # ------------------------------------------------------------------ players / kits
    def _player(self, pid: str) -> V5.Player:
        return next(p for p in self.players if p.pid == pid)

    def kit_mates(self, pid: str, t: float) -> List[str]:
        """Players whose shirt galleries the cross-team guard could not tell from pid's."""
        p = self._player(pid)
        c0 = p.gallery.centroid("appearance", t)
        if c0 is None:
            return []
        out = []
        for q in self.players:
            if q is p:
                continue
            cq = q.gallery.centroid("appearance", t)
            if cq is not None and (PI._cos01(c0, cq) or 0.0) >= self.sk["kit_similarity"]:
                out.append(q.pid)
        return out

    def tracker_identity(self, c: V5.Chain) -> Optional[str]:
        """The player the SAME raw track carried just before this chain - only across a scene
        boundary (inside a shot V4 already decided), only if that latest piece was itself
        assigned, and only within max_gap_frames."""
        if not self.ii["enabled"]:
            return None
        t0 = min(c.tracklets, key=lambda t: t.start)
        prev = None
        for t in self.m.tracklets:
            if t.track_id == t0.track_id and t.end < t0.start and \
                    (prev is None or t.end > prev.end):
                prev = t
        if prev is None or t0.start - prev.end > self.ii["max_gap_frames"]:
            return None
        d = self.chain_of.get(id(prev))
        if d is None or d.scene >= c.scene or d.decision not in ASSIGNED or d.player is None:
            return None
        return d.player

    @staticmethod
    def _overlap(a: V5.Chain, b: V5.Chain, tol: int) -> bool:
        return len(a.frames & b.frames) > tol

    # ------------------------------------------------------------------ assignment
    def assign(self, rows: List[V5.Chain], profs: Dict[str, dict]) -> Tuple[List[dict], list]:
        """V5's joint assignment, with the switch cost of identity inertia (arm C)."""
        P = list(self.players)
        n, k = len(rows), len(P)
        tau_new = float(self.rec["new_player_max_score"])
        scores = [[self.score(ch, profs[ch.id], p) for p in P] for ch in rows]
        cost = float(self.ii["switch_cost"]) if self.ii["enabled"] else 0.0
        V = np.full((n, k + n), V5.NEG)
        for i, ch in enumerate(rows):
            T = ch.v51.get("current_identity")
            t_ok = T is not None and any(P[j].pid == T and scores[i][j]["feasible"] and
                                         scores[i][j].get("score") is not None
                                         for j in range(k))
            for j in range(k):
                s = scores[i][j]
                if s["feasible"] and s.get("score") is not None:
                    V[i, j] = s["score"] - (cost if t_ok and P[j].pid != T else 0.0)
            V[i, k + i] = tau_new
        best, pairs = self._solve(V)
        out = []
        for i, j in pairs:
            ch = rows[i]
            feas = sorted([(P[jj].pid, scores[i][jj]["score"]) for jj in range(k)
                           if scores[i][jj]["feasible"] and scores[i][jj].get("score")
                           is not None], key=lambda x: -x[1])
            rec = {"chain": ch.id, "candidates": [{"player_id": pid, "score": s}
                                                  for pid, s in feas[:4]],
                   "infeasible": [{"player_id": P[jj].pid,
                                   "reason": scores[i][jj].get("reason"),
                                   "appearance_raw": scores[i][jj].get("appearance_raw")}
                                  for jj in range(k) if not scores[i][jj]["feasible"]]}
            if j < k:
                Vf = V.copy()
                Vf[i, j] = V5.NEG
                alt, _ = self._solve(Vf)
                rec.update(player=P[j].pid, score=scores[i][j]["score"],
                           joint_margin=round(best - alt, 4),
                           components=scores[i][j]["components"])
            else:
                rec.update(player=None, score=None,
                           best_existing=feas[0][1] if feas else None)
            out.append(rec)
        return out, scores

    # ------------------------------------------------------------------ the V5.1 checks
    def _windows(self, c: V5.Chain, j: str, rivals: List[str], app_only: bool
                 ) -> Tuple[int, int]:
        """(evidence windows, windows whose best player is j) over consecutive windows of the
        chain's own real frames, against the rivals."""
        t0 = time.perf_counter()
        W, minf = int(self.tc["window_frames"]), int(self.tc["min_window_frames"])
        n_ev = n_ok = 0
        try:
            for lo in range(0, len(c.real), W):
                pr = self.profile_range(c, lo, lo + W)
                if pr is None or pr["frames"] < minf:
                    continue
                vals = {}
                for pid in [j] + [r for r in rivals if r != j]:
                    p = self._player(pid)
                    if app_only:
                        v = self._app_type(c, pr, p)
                    else:
                        s = self._score(c, pr, p)
                        v = s.get("score") if s["feasible"] else None
                    if v is not None:
                        vals[pid] = v
                if j not in vals or len(vals) < 2:
                    continue
                n_ev += 1
                n_ok += vals[j] >= max(vals.values())
            return n_ev, n_ok
        finally:
            self.timing["window_checks_s"] += time.perf_counter() - t0

    def _windows_fail(self, n_ev: int, n_ok: int) -> bool:
        return n_ev >= int(self.tc["min_windows"]) and \
            n_ok / n_ev < float(self.tc["min_support"])

    def _evaluate(self, c: V5.Chain, r: dict, row: List[dict], P: List[V5.Player],
                  phase: str, anchors: Dict[str, V5.Chain], batch: List[V5.Chain]
                  ) -> Tuple[str, dict]:
        """One tentatively accepted pair (c -> r["player"]): the V5.1 checks in order.
        Returns (decision, details). `anchors`: player -> the chain of THIS batch that holds it
        on its own evidence (empty in recovery)."""
        j = r["player"]
        S = {P[jj].pid: s for jj, s in enumerate(row)}
        feas = {pid: s["score"] for pid, s in S.items()
                if s["feasible"] and s.get("score") is not None}
        tol = self.max_overlap
        det: Dict[str, Any] = {}

        def held_by_anchor(pid):
            a = anchors.get(pid)
            return a is not None and a is not c and self._overlap(a, c, tol)

        # ---- B: identity inertia (a switch away from the current identity)
        cur = c.v51.get("current_identity")
        if self.ii["enabled"] and cur is not None and cur in feas and cur != j:
            m = round(feas[j] - feas[cur], 4)
            det["switch"] = {"from": cur, "to": j, "own_margin": m,
                             "required": self.ii["switch_margin"],
                             "source": c.v51.get("current_identity_source")}
            if m < float(self.ii["switch_margin"]) and not held_by_anchor(cur):
                det["possible_players"] = [j, cur]
                return D_SWITCH, det
        # ---- D: temporal confirmation (own preference + windows)
        if self.tc["enabled"]:
            best = max(feas, key=feas.get) if feas else j
            if best != j and feas[best] > feas[j] and not held_by_anchor(best):
                det["own_preference"] = {"preferred": best, "by": round(feas[best] - feas[j], 4)}
                det["possible_players"] = [j, best]
                return D_OWN, det
            # the chain's OWN consistency: its appearance-type evidence, window by window,
            # against every other player - not only those V5's occupancy rule leaves feasible
            # (an occupancy can itself come from a wrong chain; an impure chain must not pass
            # because its rival is "on screen elsewhere"). A player a decisive chain of this
            # batch visibly holds is not a rival.
            rivals = [p.pid for p in P if p.pid != j and not held_by_anchor(p.pid)]
            if rivals:
                n_ev, n_ok = self._windows(c, j, rivals, app_only=True)
                det["windows"] = {"evidence": n_ev, "supporting": n_ok, "rivals": rivals}
                if self._windows_fail(n_ev, n_ok):
                    det["possible_players"] = [j] + rivals[:2]
                    return D_WINDOWS, det
        # ---- E: same-kit protection
        if self.e_on:
            mates = self.kit_mates(j, c.t0)
            comp = []
            for mt in mates:
                s = S.get(mt) or {}
                if s.get("feasible") or s.get("reason") == "PLAYER_ON_SCREEN_ELSEWHERE" or \
                        (self.sk["guard_competitor"] and
                         s.get("reason") == "APPEARANCE_CONTRADICTS"):
                    comp.append(mt)
            if comp:
                prof = c.v51["profile"]
                own = self._app_type(c, prof, self._player(j))
                margins = {mt: (None if own is None or
                                self._app_type(c, prof, self._player(mt)) is None else
                                round(own - self._app_type(c, prof, self._player(mt)), 4))
                           for mt in comp}
                lim = float(self.sk["appearance_dominance_limit"])
                det["same_kit"] = {"teammates": comp, "own_appearance_margins": margins,
                                   "required": lim}
                decisive = all(v is not None and v >= lim for v in margins.values())
                if decisive and self.tc["enabled"]:
                    n_ev, n_ok = self._windows(c, j, comp, app_only=True)
                    det["same_kit"]["windows"] = {"evidence": n_ev, "supporting": n_ok}
                    decisive = not self._windows_fail(n_ev, n_ok)
                if decisive:
                    det["same_kit"]["resolution"] = "OWN_EVIDENCE"
                    return V5.D_CONFIRMED, det
                # the other teammate of an anchor born in this batch, on screen with it
                if phase == "batch" and self.sk["exclusion"] and \
                        all(held_by_anchor(mt) for mt in comp) and \
                        all(v is None or v > -lim for v in margins.values()):
                    det["same_kit"]["resolution"] = "EXCLUSION"
                    det["same_kit"]["anchors"] = {mt: anchors[mt].id for mt in comp}
                    return D_EXCLUSION, det
                det["same_kit"]["resolution"] = "UNRESOLVED"
                det["possible_players"] = [j] + comp
                return D_SAME_KIT, det
        return V5.D_CONFIRMED, det

    def decide(self, rows: List[V5.Chain], recs: List[dict], scores: Optional[list],
               profs: Dict[str, dict], first: bool, phase: str) -> None:
        """V5's acceptance, then the V5.1 checks. Anchors (accepted on their own evidence)
        are settled first, then the chains that depend on them."""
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
        # ---- the V5.1 checks: anchors first (no dependency), then dependants
        anchors: Dict[str, V5.Chain] = {}
        results: Dict[str, Tuple[str, dict]] = {}
        for c, r in tentative:
            d, det = self._evaluate(c, r, scores[idx[c.id]], P, phase, {}, rows)
            results[c.id] = (d, det)
            if d == V5.D_CONFIRMED:
                anchors[r["player"]] = c
        if phase == "batch":
            # only the failures an anchor can resolve are re-evaluated: a preferred player, the
            # tracker's identity or a teammate that a decisive chain of this batch visibly holds.
            # A failed window check is the chain's OWN inconsistency (an impure chain) and stands.
            for c, r in tentative:
                if results[c.id][0] in (D_OWN, D_SAME_KIT, D_SWITCH):
                    results[c.id] = self._evaluate(c, r, scores[idx[c.id]], P, phase, anchors,
                                                   rows)
        for c, r in tentative:
            d, det = results[c.id]
            c.record.setdefault("v51", {}).update(det)
            if d in (V5.D_CONFIRMED, D_EXCLUSION):
                c.decision, c.player = d, r["player"]
                if d == D_EXCLUSION:
                    c.record["v51"]["anchor_chain"] = next(
                        anchors[mt].id for mt in det["same_kit"]["teammates"])
            else:
                c.decision = d
                c.record["provisional_player"] = r["player"]
            if phase != "batch":
                c.record["v51"]["recovery_decision"] = d
            self.v51[d] += 1

    def _unmatched_policy(self, c: V5.Chain, prof: dict) -> None:
        if self.c51["assignment"]["unmatched_policy"] != "PENDING_IF_RESEMBLES_KNOWN":
            return
        roster = ROSTER.get(self.m.declared_mode)
        if roster is None or len(self.players) < roster:
            return
        low = float(self.m.cfg["appearance_encoder"]["similarity_low"])
        like = [(p.pid, self._raw_shirt(c, prof, p)) for p in self.players]
        like = sorted([x for x in like if x[1] is not None and x[1] >= low], key=lambda x: -x[1])
        if like:
            c.decision = D_PENDING_KNOWN
            c.record.setdefault("v51", {}).update(
                possible_players=[pid for pid, _ in like[:3]],
                unmatched={"roster": roster, "players": len(self.players),
                           "resembles": [[pid, round(v, 4)] for pid, v in like[:3]],
                           "similarity_low": low})
            self.v51[D_PENDING_KNOWN] += 1

    # ------------------------------------------------------------------ run
    def run(self) -> dict:
        t0 = time.perf_counter()
        chains = self.chains()
        self.all_chains = chains
        self.chain_of = {id(t): c for c in chains for t in c.tracklets}
        for c in chains:
            c.v51 = {}
        bw = int(self.c5["assignment"]["batch_window_frames"])
        batches: List[List[V5.Chain]] = []
        for c in chains:
            if batches and c.scene == batches[-1][0].scene and \
                    c.start - batches[-1][0].start <= bw:
                batches[-1].append(c)
            else:
                batches.append([c])
        n_ids = 0

        def new_player() -> V5.Player:
            nonlocal n_ids
            n_ids += 1
            p = V5.Player(f"V{n_ids}", V5.PlayerIdentityGallery(
                self.gc["max_samples_per_player"], self.gc["temporal_decay_per_minute"]))
            self.players.append(p)
            return p

        for rows in batches:
            sc = rows[0].scene
            profs = {c.id: self.profile(c) for c in rows}
            for c in rows:
                c.v51["profile"] = profs[c.id]
                cur = self.tracker_identity(c)
                c.v51["current_identity"] = cur
                c.v51["current_identity_source"] = "TRACKER_CONTINUITY" if cur else None
            first = not self.players
            if first:
                recs = [{"chain": c.id, "player": None, "score": None, "candidates": []}
                        for c in rows]
                scores = None
            else:
                recs, scores = self.assign(rows, profs)
            self.decide(rows, recs, scores, profs, first, phase="batch")
            for c in rows:
                c.record.setdefault("v51", {})
                c.record["v51"]["current_identity"] = c.v51["current_identity"]
                c.record["v51"]["body_parts"] = self.body_parts(profs[c.id])
            taken = {c.player for c in rows if c.decision == V5.D_CONFIRMED}
            confirm = {}
            for c in rows:                       # founders and own-evidence confirmations
                if c.decision in (V5.D_FOUNDING, V5.D_NEW):
                    p = new_player()
                    c.player = p.pid
                    self._commit(c, p, profs[c.id], conf=1.0, confirm_at=None)
                elif c.decision == V5.D_CONFIRMED:
                    p = self._player(c.player)
                    cf, w = self.confirm_frame(c, p.pid, taken - {p.pid})
                    c.record.update(confirm_frame=cf, confirm_window=w)
                    confirm[c.id] = cf
                    self._commit(c, p, profs[c.id], conf=c.record["score"], confirm_at=cf)
            for c in rows:                       # exclusions follow their anchor's certainty
                if c.decision == D_EXCLUSION:
                    p = self._player(c.player)
                    cf = max(confirm.get(c.record["v51"]["anchor_chain"], c.start), c.start)
                    c.record.update(confirm_frame=min(cf, c.end), confirm_window=None)
                    self._commit(c, p, profs[c.id], conf=c.record["score"], confirm_at=cf)
            self.scenes.append({"scene": sc, "batch_start": rows[0].start, "chains": rows})
        # ---- temporal recovery under the same rules; exclusion never applies here, and a
        # player other than the first pass's provisional one is a switch
        if self.rec["temporal_recovery"]:
            open_ = [c for c in chains if c.decision in OPEN
                     and len(c.real) >= self.rec["confirmation_frames"]]
            by_scene: Dict[int, List[V5.Chain]] = defaultdict(list)
            for c in open_:
                by_scene[c.scene].append(c)
            for sc in sorted(by_scene):
                rows = by_scene[sc]
                profs = {c.id: self.profile(c) for c in rows}
                for c in rows:
                    c.v51["profile"] = profs[c.id]
                    # the tracker's continuity stays the current identity; without one, the
                    # first pass's provisional player is. (A rejected switch's provisional
                    # player IS the switch target - it must never become the identity to keep.)
                    prov = c.record.get("provisional_player")
                    if c.v51.get("current_identity") is None and prov is not None:
                        c.v51["current_identity"] = prov
                        c.v51["current_identity_source"] = "FIRST_PASS_PROVISIONAL"
                recs, scores = self.assign(rows, profs)
                before = {c.id: c.decision for c in rows}
                self.decide(rows, recs, scores, profs, False, phase="recovery")
                for c, r in zip(rows, recs):
                    if c.decision == V5.D_CONFIRMED and before[c.id] != V5.D_CONFIRMED:
                        pl = self._player(r["player"])
                        c.record.update(recovered_player=pl.pid, recovered_score=r["score"],
                                        recovered_margin=r["joint_margin"],
                                        recovered_components=r.get("components"),
                                        previous_decision=before[c.id])
                        c.decision, c.player = V5.D_RECOVERED, pl.pid
                        c.record["confirm_frame"] = c.end
                        pl.chains.append(c)          # occupancy only; no gallery update
                    elif c.decision not in OPEN:
                        c.decision = before[c.id]
        self.timing["seconds"] = time.perf_counter() - t0
        self.apply(chains)
        return self.summary(chains)

    # ------------------------------------------------------------------ gallery
    def _commit(self, c: V5.Chain, p: V5.Player, prof: dict, conf: float,
                confirm_at: Optional[int]) -> None:
        """V5's commit, plus (same-kit protection on) the V5.1 gallery rules: no write from an
        exclusion, none from the first frames after a cut, none from a chain whose own
        appearance is closer to a teammate of `p`."""
        if not self.e_on or c.decision in (V5.D_FOUNDING,):
            return super()._commit(c, p, prof, conf, confirm_at)
        gprof, why = prof, None
        bounds = V5._scene_bounds(self.m)
        start = bounds[c.scene - 1] if c.scene > 0 else None
        delay = int(self.g51["post_cut_update_delay"])
        if start is not None and delay and c.start < start + delay:
            gprof = self.profile(c, start_frame=start + delay)
        if c.decision == D_EXCLUSION and self.g51["no_update_from_exclusion"]:
            why = "EXCLUSION_IS_NOT_OWN_EVIDENCE"
        elif c.decision in (V5.D_CONFIRMED, D_EXCLUSION):
            own = self._app_type(c, gprof, p)
            for mt in self.kit_mates(p.pid, c.t0):
                other = self._app_type(c, gprof, self._player(mt))
                if own is not None and other is not None and \
                        other - own > self.gc["contamination_margin"]:
                    why = "CLOSER_TO_TEAMMATE"
                    break
        if why is None:
            super()._commit(c, p, gprof, conf, confirm_at)
            c.record["gallery_profile_frames"] = gprof.get("frames")
            return
        p.chains.append(c)
        if c.real:
            p.last_t, p.last_frame = c.real[-1].t, c.real[-1].frame
        if prof.get("half") is not None:
            p.last_half = prof["half"]
        c.record["gallery_updated"] = False
        c.record["gallery_refused"] = why
        p.gallery.rejected[why] += 1

    # ------------------------------------------------------------------ write back
    def apply(self, chains: List[V5.Chain]) -> None:
        """V5's write-back with the V5.1 decisions mapped onto V5's categories, then the V5.1
        reason / state on every tracklet (an identity switch rejected is IDENTITY_CONFLICT)."""
        v51 = {}
        for c in chains:
            if c.decision in AS_V5:
                v51[c.id] = c.decision
                poss = (c.record.get("v51") or {}).get("possible_players") or []
                if poss:                          # the possible players come first
                    cand = list(c.record.get("candidates") or [])
                    have = {x["player_id"] for x in cand}
                    head = [next(x for x in cand if x["player_id"] == pid) if pid in have
                            else {"player_id": pid, "score": None} for pid in poss]
                    c.record["candidates"] = head + [x for x in cand if x["player_id"]
                                                     not in set(poss)]
                c.decision = AS_V5[c.decision]
        super().apply(chains)
        for c in chains:
            d = v51.get(c.id)
            if d is None:
                continue
            c.decision = d
            for t in c.tracklets:
                t.cross_cut["decision"] = d
                t.reason = "V51_" + d
                if d == D_SWITCH:
                    t.state = PI.IDENTITY_CONFLICT
                if t.recovery:
                    t.recovery["reason"] = t.reason

    def summary(self, chains: List[V5.Chain]) -> dict:
        out = super().summary(chains)
        out["timing"]["window_checks_s"] = round(self.timing["window_checks_s"], 4)
        out["v5_1"] = {
            "mechanisms": {"identity_inertia": bool(self.ii["enabled"]),
                           "switch_margin": self.ii["switch_margin"],
                           "switch_cost": self.ii["switch_cost"],
                           "temporal_confirmation": bool(self.tc["enabled"]),
                           "same_kit_protection": self.e_on,
                           "appearance_dominance_limit": self.sk["appearance_dominance_limit"],
                           "adaptive_body_crops": self.adaptive,
                           "reid": V5.UNAVAILABLE if not self.reid.available() else "AVAILABLE"},
            "checks": dict(self.v51),
            "decisions": {d: sum(1 for c in chains if c.decision == d) for d in V51_DECISIONS},
            "gallery_refused": dict(Counter(c.record.get("gallery_refused") for c in chains
                                            if c.record.get("gallery_refused"))),
        }
        return out


def resolve_cross_cut(m) -> dict:
    """The V5.1 step of PlayerIdentityManager.finalize (v5_1.enabled false: V5 exactly)."""
    m._v5_bounds = None
    events = V5.camera_cut_events(m)
    if not m.cfg["v5"]["enabled"]:
        return {"camera_cuts": events, "status": "DISABLED"}
    r = CrossCutResolverV51(m) if m.cfg["v5_1"]["enabled"] else V5.CrossCutResolver(m)
    out = r.run()
    # brief section 23: a weak boundary is reported as uncertain detection, never silently
    # compensated downstream (it still separates scenes, as in V5)
    out["camera_cuts"] = [dict(e, detection_status=(CAMERA_CUT_DETECTION_UNCERTAIN
                                                    if e["event"] == V5.LOW_CONFIDENCE_BOUNDARY
                                                    else V5.NOT_VALIDATED))
                          for e in events]
    out["v5_1_enabled"] = bool(m.cfg["v5_1"]["enabled"])
    return out

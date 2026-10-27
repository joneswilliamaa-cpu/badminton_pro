"""
Identity V6 (player_identity.mode: v6): V5.1 + GENUINELY NEW identity evidence across cuts.

V5.1 showed that colour, pose, court and tracker inertia cannot separate same-kit teammates:
one gets zero teammate swaps or same-kit cut recovery, never both. V6 adds evidence that names
the person (reports/PLAYER_IDENTITY_V6_ARCHITECTURE.md):

    jersey text  the name / number printed on the shirt, read by a registry provider from a few
                 keyframes of a chain (player_identity_v6_crops) and reduced to ONE consensus per
                 chain (player_identity_v6_evidence.jersey_consensus): one read is never identity
    identity     an embedding from a registry provider on the keyframes (obs.v6_reid), carried as
    embedding    the `reid` appearance-type component V5 already has

Both are SUPPORTING evidence, never ground truth; both are UNAVAILABLE unless the owner approved
the provider (or the benchmark set `evaluation_only`). With both off, V6 is V5.1 exactly.

How the jersey decides (V5.1's same-kit protection, given new evidence)
    - OCR runs lazily: only when a batch has a chain whose candidates include two same-kit
      players. The batch is then assigned again with the jersey components in the score
      (dynamic weights over MEASURED components only; a missing read weighs nothing).
    - A player's NAME is learned only from its founding chain and own-evidence confirmations
      (never an exclusion, a recovery, an uncertain chain); two different names on one player
      make its name evidence unusable (a possible contamination is not evidence).
    - Teammate conflict:  chain name matches the assigned player (and no competing teammate) or
                          mismatches every competing teammate        -> decided by JERSEY
                          chain name matches a competing TEAMMATE    -> IDENTITY_CONFLICT
                          no usable consensus                         -> V5.1's own rule
      Identity inertia and the own-preference check still apply (the scores include the jersey).
"""
from __future__ import annotations

import time
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from src.identity import player_identity as PI
from src.identity import player_identity_v5 as V5
from src.identity import player_identity_v5_1 as V51
from src.identity import player_identity_v6_evidence as EV

D6_JERSEY_CONFLICT = "IDENTITY_CONFLICT_JERSEY_NAMES_A_TEAMMATE"
V6_DECISIONS = (D6_JERSEY_CONFLICT,)
DECISIONS = V51.DECISIONS + V6_DECISIONS


class _ReIDAdapter:
    """V5's `self.reid` interface over a V6 provider (its `reid` component and gallery channel
    then carry the V6 embedding)."""

    def __init__(self, p: EV.PersonReIDProviderV6):
        self.p = p
        self.reason = p.reason

    def available(self) -> bool:
        return self.p.available()

    def meta(self) -> dict:
        return dict(self.p.model_info(), is_a_trained_person_reid_model=bool(
            self.p.info.get("kind") == "PERSON_REID"))


class CrossCutResolverV6(V51.CrossCutResolverV51):
    def __init__(self, m):
        super().__init__(m)
        self.c6 = m.cfg["v6"]
        purpose = "benchmark" if self.c6["evaluation_only"] else "identity"
        jc, rc = self.c6["jersey"], self.c6["reid"]
        self.jersey = (EV.make_jersey(jc["provider"], purpose) if jc["enabled"]
                       else EV.DisabledJersey())
        self.reid6 = (EV.make_reid_v6(rc["provider"], purpose) if rc["enabled"]
                      else EV.DisabledReIDV6())
        if self.reid6.available():
            self.reid = _ReIDAdapter(self.reid6)
            self.w = dict(self.w, reid=float(rc["weight"]))
        self.jc = jc
        self.crop_cfg = self.c6["crops"]
        self.crops = getattr(m, "identity_crops", None) or {}
        self._jersey_active = False
        self._chain_jersey: Dict[str, dict] = {}
        self._player_name: Dict[Tuple, dict] = {}
        self._last_name: Dict[str, dict] = {}
        self.v6 = Counter()

    # ------------------------------------------------------------------ embedding
    def profile(self, chain, window=None, start_frame=None):
        out = super().profile(chain, window, start_frame)
        if self.reid6.available():
            sub = chain.real if window is None else chain.real[:max(0, int(window))]
            if start_frame is not None:
                sub = [o for o in sub if o.frame >= start_frame]
            self._add_reid(chain, sub, out)
        return out

    def profile_range(self, chain, lo, hi):
        out = super().profile_range(chain, lo, hi)
        if out is not None and self.reid6.available():
            self._add_reid(chain, chain.real[lo:hi], out)
        return out

    def _add_reid(self, chain, sub, out):
        allowed = self._allowed(chain)
        minq = float(self.gc["min_quality"])
        es = [o.v6_reid for o in sub if o.frame in allowed and o.h >= minq
              and o.v6_reid is not None]
        if len(es) >= int(self.m.cfg["swap"]["min_samples"]):
            out["reid"] = PI._mean_unit(es)

    # ------------------------------------------------------------------ jersey
    def _keyframes(self, chain) -> List[Tuple[int, int]]:
        cc = self.crop_cfg
        allowed = self._allowed(chain)
        keys = []
        for t in chain.tracklets:
            for o in t.real_obs:
                k = (o.frame, t.track_id)
                c = self.crops.get(k)
                if c is None or o.frame not in allowed:
                    continue
                if c["h"] < cc["min_height_px"] or c["coverage"] > cc["max_occlusion"] or \
                        c["sharpness"] < cc["min_sharpness"]:
                    continue
                keys.append(k)
        return sorted(keys, key=lambda k: (self.crops[k]["facing"] != "BACK",
                                           -self.crops[k]["h"], -self.crops[k]["sharpness"]))

    def jersey_of(self, chain) -> dict:
        """The chain's jersey consensus (lazy OCR of its best keyframes; memoised)."""
        got = self._chain_jersey.get(chain.id)
        if got is not None:
            return got
        if not self.jersey.available():
            got = {"state": EV.UNAVAILABLE, "reason": self.jersey.reason}
        else:
            keys = self._keyframes(chain)
            reads = []
            t0 = time.perf_counter()
            # a founding / new-player chain names the player for every later decision
            budget = int(self.jc["founding_max_reads"] if chain.decision in
                         (V5.D_FOUNDING, V5.D_NEW) else self.jc["max_reads_per_chain"])
            for k in keys[:budget]:
                reads.append(self.jersey.read_jpeg(self.crops[k]["upper"]))
                self.v6["ocr_reads"] += 1
                cons = EV.jersey_consensus(reads, self.jc["consensus"])
                if cons["state"] == EV.MEASURED and cons.get("agreement") == 1.0 and \
                        len(reads) >= int(self.jc["consensus"]["min_reads"]):
                    break
            self.timing["jersey_s"] += time.perf_counter() - t0
            got = EV.jersey_consensus(reads, self.jc["consensus"]) if keys else \
                {"state": EV.NOT_VISIBLE, "name": None, "number": None, "support": 0, "reads": 0}
            got["keyframes"] = len(keys)
        self._chain_jersey[chain.id] = got
        self.v6["chains_read"] += 1
        return got

    def _naming_chains(self, p) -> List:
        out = []
        for c in sorted(p.chains, key=lambda c: c.start):
            sk = ((c.record.get("v51") or {}).get("same_kit") or {}).get("resolution")
            if c.decision in (V5.D_FOUNDING, V5.D_NEW) or \
                    (c.decision == V5.D_CONFIRMED and sk != "EXCLUSION"):
                out.append(c)
        return out

    def name_of(self, p) -> dict:
        """The player's printed name from its trusted chains (founding, own-evidence
        confirmations); two different names -> AMBIGUOUS (never used)."""
        chains = self._naming_chains(p)
        key = (p.pid, tuple(c.id for c in chains))
        got = self._player_name.get(key)
        if got is not None:
            return got
        names = []
        for c in chains:
            j = self.jersey_of(c)
            if j.get("state") == EV.MEASURED and j.get("name"):
                names.append((j["name"], c.id))
            if len(names) >= 3 and all((EV.name_similarity(n, names[0][0]) or 0) >=
                                       float(self.jc["match_similarity"]) for n, _ in names):
                break
        if not names:
            got = {"state": EV.NOT_VISIBLE, "name": None, "from": []}
        else:
            ref = names[0][0]
            clash = [n for n, _ in names if (EV.name_similarity(n, ref) or 0) <
                     float(self.jc["match_similarity"])]
            got = ({"state": EV.AMBIGUOUS, "name": None, "conflicting": [n for n, _ in names],
                    "from": [c for _, c in names]} if clash else
                   {"state": EV.MEASURED, "name": max((n for n, _ in names), key=len),
                    "from": [c for _, c in names]})
            if clash:
                self.v6["player_name_conflicts"] += 1
        self._player_name[key] = got
        self._last_name[p.pid] = got
        return got

    def jersey_component(self, chain, p) -> dict:
        if not self.jersey.available():
            return {"state": EV.UNAVAILABLE, "value": None, "why": self.jersey.reason}
        cj, pn = self.jersey_of(chain), self.name_of(p)
        if cj.get("state") != EV.MEASURED or pn.get("state") != EV.MEASURED:
            return {"state": V5.MISSING if cj.get("state") == EV.MEASURED else
                    cj.get("state", V5.MISSING), "value": None,
                    "chain": cj.get("name"), "player": pn.get("name")}
        sim = EV.name_similarity(cj["name"], pn["name"]) or 0.0
        if sim >= float(self.jc["match_similarity"]):
            v = 1.0
        elif sim <= float(self.jc["mismatch_similarity"]):
            v = 0.0
        else:
            return {"state": EV.AMBIGUOUS, "value": None, "similarity": round(sim, 3),
                    "chain": cj["name"], "player": pn["name"]}
        return {"state": V5.MEASURED, "value": v, "similarity": round(sim, 3),
                "chain": cj["name"], "player": pn["name"], "support": cj.get("support")}

    # ------------------------------------------------------------------ scoring
    def _score(self, chain, prof, p) -> dict:
        base = super()._score(chain, prof, p)
        if not self._jersey_active:
            return base
        relaxed = False
        if not base.get("feasible"):
            # jersey priority (brief section 18): a same-kit player the cross-team guard removed
            # only narrowly (shirt similarity >= the encoder's no-resemblance floor) stays
            # comparable when the chain's printed name matches that player's
            low = float(self.m.cfg["appearance_encoder"]["similarity_low"])
            if base.get("reason") != "APPEARANCE_CONTRADICTS" or \
                    (base.get("appearance_raw") or 0.0) < low:
                return base
            jn = self.jersey_component(chain, p)
            if not (jn.get("state") == V5.MEASURED and jn.get("value") == 1.0):
                return base
            keep = self.cons
            self.cons = dict(self.cons, min_cross_cut_appearance=0.0)
            try:
                base = super()._score(chain, prof, p)
            finally:
                self.cons = keep
            if not base.get("feasible"):
                return base
            relaxed = True
            self.v6["guard_relaxed_by_jersey"] += 1
        comp = dict(base["components"])
        jn = self.jersey_component(chain, p)
        comp["jersey_name"] = {k: v for k, v in jn.items() if k in ("state", "value",
                                                                  "similarity", "why")}
        w = dict(self.w, jersey_name=float(self.jc["name_weight"]))
        num = den = 0.0
        for c, v in comp.items():
            wt = float(w.get(c, 0.0))
            if v.get("state") == V5.MEASURED and v.get("value") is not None and wt > 0:
                num += wt * v["value"]
                den += wt
        return dict(base, score=round(num / den, 4) if den else base.get("score"),
                    components=comp, guard_relaxed_by_jersey=relaxed)

    def _same_kit_batch(self, rows, scores) -> bool:
        P = list(self.players)
        for i, c in enumerate(rows):
            cand = [P[j].pid for j in range(len(P))
                    if scores[i][j].get("feasible") or
                    scores[i][j].get("reason") == "APPEARANCE_CONTRADICTS"]
            for a in cand:
                if any(b in cand for b in self.kit_mates(a, c.t0)):
                    return True
        return False

    def assign(self, rows, profs):
        recs, scores = super().assign(rows, profs)
        if not self.jersey.available() or not self.players or \
                not self._same_kit_batch(rows, scores):
            return recs, scores
        self.v6["jersey_batches"] += 1
        self._jersey_active = True
        try:
            return super().assign(rows, profs)
        finally:
            self._jersey_active = False

    # ------------------------------------------------------------------ acceptance
    def _competing_mates(self, j, S, t):
        comp = []
        for mt in self.kit_mates(j, t):
            s = S.get(mt) or {}
            if s.get("feasible") or s.get("reason") == "PLAYER_ON_SCREEN_ELSEWHERE" or \
                    s.get("reason") == "APPEARANCE_CONTRADICTS":
                comp.append(mt)
        return comp

    def _evaluate(self, c, r, row, P, phase, anchors, batch):
        if not self.jersey.available() or not self.e_on:
            return super()._evaluate(c, r, row, P, phase, anchors, batch)
        j = r["player"]
        S = {P[jj].pid: s for jj, s in enumerate(row)}
        mates = self._competing_mates(j, S, c.t0)
        if not mates:
            return super()._evaluate(c, r, row, P, phase, anchors, batch)
        cj = self.jersey_component(c, self._player(j))
        cm = {mt: self.jersey_component(c, self._player(mt)) for mt in mates}

        def is_(x, v):
            return x.get("state") == V5.MEASURED and x.get("value") == v
        match_j, mismatch_j = is_(cj, 1.0), is_(cj, 0.0)
        mate_match = [mt for mt in mates if is_(cm[mt], 1.0)]
        mates_mismatch = all(is_(cm[mt], 0.0) for mt in mates)
        cons = self.jersey_of(c)
        det: Dict[str, Any] = {"jersey": {"chain": cons.get("name"),
                                          "chain_state": cons.get("state"),
                                          "support": cons.get("support"),
                                          # reported, never scored (kit is mostly unnumbered)
                                          "number": cons.get("number"),
                                          "assigned": cj, "teammates": cm}}
        if mate_match and not match_j:
            det["possible_players"] = [j] + mate_match
            self.v6[D6_JERSEY_CONFLICT] += 1
            return D6_JERSEY_CONFLICT, det
        if (match_j and not mate_match) or (mates_mismatch and not mismatch_j):
            d, det2 = self._inertia_and_preference(c, r, row, P, anchors)
            det.update(det2)
            if d is not None:
                return d, det
            det["same_kit"] = {"teammates": mates,
                               "resolution": "JERSEY" if match_j else "JERSEY_EXCLUDES_TEAMMATES"}
            self.v6["jersey_resolved"] += 1
            return V5.D_CONFIRMED, det
        d, det2 = super()._evaluate(c, r, row, P, phase, anchors, batch)
        det2.setdefault("jersey", det["jersey"])
        return d, det2

    def _inertia_and_preference(self, c, r, row, P, anchors) -> Tuple[Optional[str], dict]:
        """V5.1's identity inertia and own-preference checks (the scores carry the jersey)."""
        j = r["player"]
        feas = {P[jj].pid: s["score"] for jj, s in enumerate(row)
                if s["feasible"] and s.get("score") is not None}
        det: Dict[str, Any] = {}

        def held_by_anchor(pid):
            a = anchors.get(pid)
            return a is not None and a is not c and self._overlap(a, c, self.max_overlap)
        cur = c.v51.get("current_identity")
        if self.ii["enabled"] and cur is not None and cur in feas and cur != j:
            mg = round(feas[j] - feas[cur], 4)
            det["switch"] = {"from": cur, "to": j, "own_margin": mg,
                             "required": self.ii["switch_margin"],
                             "source": c.v51.get("current_identity_source")}
            if mg < float(self.ii["switch_margin"]) and not held_by_anchor(cur):
                det["possible_players"] = [j, cur]
                return V51.D_SWITCH, det
        if self.tc["enabled"]:
            best = max(feas, key=feas.get) if feas else j
            if best != j and feas[best] > feas[j] and not held_by_anchor(best):
                det["own_preference"] = {"preferred": best, "by": round(feas[best] - feas[j], 4)}
                det["possible_players"] = [j, best]
                return V51.D_OWN, det
        return None, det

    # ------------------------------------------------------------------ write back
    def apply(self, chains) -> None:
        v6 = {c.id: c.decision for c in chains if c.decision in V6_DECISIONS}
        for c in chains:
            if c.id in v6:
                c.decision = V51.D_SWITCH         # written back as IDENTITY_CONFLICT
        super().apply(chains)
        for c in chains:
            d = v6.get(c.id)
            if d is None:
                continue
            c.decision = d
            for t in c.tracklets:
                t.cross_cut["decision"] = d
                t.reason = "V6_" + d
                if t.recovery:
                    t.recovery["reason"] = t.reason

    def summary(self, chains) -> dict:
        out = super().summary(chains)
        out["timing"]["jersey_s"] = round(self.timing["jersey_s"], 4)
        out["timing"]["ocr_reads"] = int(self.v6["ocr_reads"])
        out["v6"] = {
            "jersey": {"provider": self.jersey.model_info(),
                       "available": self.jersey.available(),
                       "ocr_reads": int(self.v6["ocr_reads"]),
                       "chains_read": int(self.v6["chains_read"]),
                       "batches_with_jersey": int(self.v6["jersey_batches"]),
                       "resolved_by_jersey": int(self.v6["jersey_resolved"]),
                       "conflicts": int(self.v6[D6_JERSEY_CONFLICT]),
                       "player_name_conflicts": int(self.v6["player_name_conflicts"]),
                       "ocr_latency_s": round(self.jersey.latency_s, 3),
                       "provider_stats": dict(self.jersey.stats)},
            "reid": {"provider": self.reid6.model_info(), "available": self.reid6.available(),
                     "rejected_crops": dict(self.reid6.rejected)},
            # only names already read for a decision: reporting never triggers OCR
            "player_names": {self.m.v5_renaming.get(pid, pid): v
                             for pid, v in self._last_name.items()},
            "evaluation_only": bool(self.c6["evaluation_only"]),
            "decisions": {d: sum(1 for c in chains if c.decision == d) for d in V6_DECISIONS},
        }
        return out


def resolve_cross_cut(m) -> dict:
    """The V6 step of PlayerIdentityManager.finalize (v6.enabled false: V5.1 exactly)."""
    if not m.cfg["v6"]["enabled"]:
        return V51.resolve_cross_cut(m)
    m._v5_bounds = None
    events = V5.camera_cut_events(m)
    if not m.cfg["v5"]["enabled"]:
        return {"camera_cuts": events, "status": "DISABLED"}
    r = (CrossCutResolverV6(m) if m.cfg["v5_1"]["enabled"] else V5.CrossCutResolver(m))
    out = r.run()
    out["camera_cuts"] = [dict(e, detection_status=(V51.CAMERA_CUT_DETECTION_UNCERTAIN
                                                    if e["event"] == V5.LOW_CONFIDENCE_BOUNDARY
                                                    else V5.NOT_VALIDATED))
                          for e in events]
    out["v5_1_enabled"] = bool(m.cfg["v5_1"]["enabled"])
    out["v6_enabled"] = True
    return out

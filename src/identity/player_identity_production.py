"""
Identity V6-P (player_identity.mode: v6_production) - THE PRODUCTION CANDIDATE.

V6 exactly, plus TRACK PURITY as a gate on the privileges that caused F-V6-1.

WHAT F-V6-1 WAS
    Cross-cut chain C15.P63 of `heldout_compilation_560` contains two men: ByteTrack track 33
    is NAVEEN for frames 20373-20768 and VISHWANATHAN for 20770-20945. Its back-facing
    keyframes all come from the VISHWANATHAN half, so the jersey consensus read
    "YSWANATHAN" - CORRECT for the frames it read - and V6 applied it to the whole chain,
    confirming it to the wrong player. V5.1's exclusion rule then handed the batch's other
    same-kit chain the remaining identity by elimination. Two wrong same-team links.

    Consensus guards against a bad READ. Nothing guarded against a chain that is two people.

WHAT THIS MODULE CHANGES
    Three privileges, each gated on `src/identity/track_purity.py`:

    1. A chain whose purity is not positively established may not supply a jersey name - not
       for naming a player, and not for comparing itself against one. No OCR is even
       attempted on it, which also removes its cost.
    2. A chain with ADVERSE purity evidence may not write a player's gallery.
    3. A chain whose purity is not established may not anchor a same-kit EXCLUSION, because
       elimination is only sound if the anchor really is one person.

    The asymmetry between 1/3 and 2 is deliberate and measured - see `track_purity.py`.

    Nothing is deleted and no label is touched. A gated chain keeps whatever identity its
    appearance and temporal evidence support on its own, and carries an interval that lowers
    its certainty over the span the purity evidence objects to.

AND THREE OCR COST RULES (brief sections 18-21)
    4. `skip_when_resolved`: if the batch is already confidently assigned without the jersey,
       the jersey pass does not run at all.
    5. `stratify_keyframes`: a chain's reads are spread over `strata` equal bands of its own
       time span instead of being taken BACK-facing-first from wherever they happen to be -
       F-V6-1's proximate mechanism.
    6. `conflict_stop`: reads that keep disagreeing stop at `conflict_min_reads` and the
       chain is recorded `OCR_CONFLICT`, instead of spending the whole budget. V6 measured a
       founding chain still AMBIGUOUS after 12 and even 16 reads at 3-19 s each.

EVERY MECHANISM IS SWITCHABLE
    `v6_production.privileges.*` and `v6_production.jersey.*` each return to V6's behaviour
    independently, so the benchmark can attribute an effect to the mechanism that caused it.
"""
from __future__ import annotations

import time
from collections import Counter
from typing import Any, Dict, List, Optional

from src.identity import player_identity as PI
from src.identity import player_identity_v5 as V5
from src.identity import player_identity_v5_1 as V51
from src.identity import player_identity_v6 as V6
from src.identity import player_identity_v6_evidence as EV
from src.identity import track_purity as TP

# ---------------------------------------------------------------- vocabulary
D_PURITY_BLOCKED = "JERSEY_WITHHELD_IMPURE_CHAIN"
D_OCR_CONFLICT = "OCR_CONFLICT"
PRODUCTION_DECISIONS = (D_PURITY_BLOCKED, D_OCR_CONFLICT)
PURITY_NOT_ESTABLISHED = "PURITY_NOT_ESTABLISHED"


class CrossCutResolverProduction(V6.CrossCutResolverV6):
    def __init__(self, m):
        super().__init__(m)
        self.cp = m.cfg["v6_production"]
        self.priv = self.cp["privileges"]
        self.pj = self.cp["jersey"]
        pcfg = dict(self.cp["purity"])
        self._purity_on = bool(pcfg.pop("enabled", True))
        try:
            self.purity = TP.TrackPurityAnalyzer(pcfg, fps=m.fps)
            self._purity_error = None
        except PI.PlayerIdentityError:
            raise
        except Exception as exc:                                      # noqa: BLE001
            # Failure safety (brief section 30): the identity pass must not die because the
            # purity analyzer could not be built. Everything then reads TRACK_UNCERTAIN,
            # which withholds the naming and exclusion privileges - the safe direction.
            self.purity, self._purity_error = None, f"{type(exc).__name__}: {exc}"
        self._chain_purity: Dict[str, dict] = {}
        self._seg_purity: Dict[str, dict] = {}
        self.prod = Counter()

    # ------------------------------------------------------------------ purity
    def chain_purity(self, chain) -> dict:
        """The purity report of one chain, over the chain's OWN observations.

        Chain granularity is the right granularity: naming a player and anchoring an
        exclusion are both chain-level decisions, and a chain can union tracklets from
        several raw tracks, so a discontinuity BETWEEN two stitched tracklets matters as much
        as one inside a single track.
        """
        got = self._chain_purity.get(chain.id)
        if got is not None:
            return got
        if not self._purity_on:
            got = dict(TP.unavailable("v6_production.purity.enabled is false"),
                       purity_state=TP.TRACK_PURE, trusted=True,
                       why="purity gating disabled: V6 behaviour")
        elif self.purity is None:
            got = TP.unavailable(f"purity analyzer unavailable: {self._purity_error}")
        else:
            t0 = time.perf_counter()
            try:
                got = self.purity.analyze(chain.id, chain.real,
                                          track_id=chain.tracklets[0].track_id)
            except Exception as exc:                                  # noqa: BLE001
                got = TP.unavailable(f"purity analysis failed: {type(exc).__name__}: {exc}")
                self.prod["purity_errors"] += 1
            self.timing["purity_s"] = self.timing.get("purity_s", 0.0) + \
                time.perf_counter() - t0
        self._chain_purity[chain.id] = got
        self.prod[f"chain_{got['purity_state']}"] += 1
        return got

    def segment_purity(self, t) -> dict:
        """The purity report of one tracklet, for the track_map row."""
        got = self._seg_purity.get(t.id)
        if got is not None:
            return got
        if not self._purity_on:
            got = dict(TP.unavailable("v6_production.purity.enabled is false"),
                       purity_state=TP.TRACK_PURE, trusted=True,
                       why="purity gating disabled: V6 behaviour")
        elif self.purity is None:
            got = TP.unavailable(f"purity analyzer unavailable: {self._purity_error}")
        else:
            try:
                got = self.purity.analyze(t.id, t.obs, track_id=t.track_id)
            except Exception as exc:                                  # noqa: BLE001
                got = TP.unavailable(f"purity analysis failed: {type(exc).__name__}: {exc}")
        self._seg_purity[t.id] = got
        return got

    def may_name(self, chain) -> bool:
        if not self.priv["purity_gates_naming"]:
            return True
        return TP.may_name_player(self.chain_purity(chain)["purity_state"])

    def may_gallery(self, chain) -> bool:
        if not self.priv["purity_gates_gallery"]:
            return True
        return TP.may_write_gallery(self.chain_purity(chain)["purity_state"])

    def may_anchor(self, chain) -> bool:
        if not self.priv["purity_gates_exclusion"]:
            return True
        return TP.may_anchor_exclusion(self.chain_purity(chain)["purity_state"])

    # ------------------------------------------------------------------ jersey: purity gate
    def jersey_of(self, chain) -> dict:
        """V6's chain consensus, with the purity gate in front of it.

        The gate comes BEFORE the reads, not after. A chain that may be two people cannot
        contribute a name in either direction - it must not name a player, and its own read
        must not be compared against a player's name, which is the comparison that bound
        F-V6-1's chain to the wrong man. Skipping the reads also removes their cost.
        """
        got = self._chain_jersey.get(chain.id)
        if got is not None:
            return got
        if not self.may_name(chain):
            rep = self.chain_purity(chain)
            got = {"state": EV.UNAVAILABLE, "name": None, "number": None,
                   "support": 0, "reads": 0, "keyframes": 0,
                   "reason": PURITY_NOT_ESTABLISHED,
                   "purity_state": rep["purity_state"],
                   "purity_score": rep["purity_score"],
                   "why": ("this chain's purity is not positively established, so it may "
                           "neither name a player nor be compared against one "
                           "(F-V6-1); no OCR was attempted")}
            self._chain_jersey[chain.id] = got
            self.prod["chains_jersey_withheld"] += 1
            self.prod[D_PURITY_BLOCKED] += 1
            return got
        return self._read_jersey(chain)

    def _read_jersey(self, chain) -> dict:
        """The read loop: stratified keyframes, early stop on agreement, stop on conflict."""
        if not self.jersey.available():
            got = {"state": EV.UNAVAILABLE, "reason": self.jersey.reason}
            self._chain_jersey[chain.id] = got
            self.prod["chains_read"] += 1
            return got
        keys = self._keyframes(chain)
        reads: List[Any] = []
        t0 = time.perf_counter()
        budget = int(self.jc["founding_max_reads"] if chain.decision in
                     (V5.D_FOUNDING, V5.D_NEW) else self.jc["max_reads_per_chain"])
        stopped = None
        for k in keys[:budget]:
            reads.append(self.jersey.read_jpeg(self.crops[k]["upper"]))
            self.v6["ocr_reads"] += 1
            cons = EV.jersey_consensus(reads, self.jc["consensus"])
            if cons["state"] == EV.MEASURED and cons.get("agreement") == 1.0 and \
                    len(reads) >= int(self.jc["consensus"]["min_reads"]):
                stopped = "UNANIMOUS"
                break
            # Brief section 20: reads that keep disagreeing are not going to converge, and
            # each costs 3-19 s. Stop and say so, rather than spending the budget.
            if self.pj["conflict_stop"] and \
                    len(reads) >= int(self.pj["conflict_min_reads"]) and \
                    cons["state"] == EV.AMBIGUOUS and \
                    len([r for r in reads if (r or {}).get("name")]) >= 2:
                stopped = D_OCR_CONFLICT
                self.prod[D_OCR_CONFLICT] += 1
                break
        self.timing["jersey_s"] += time.perf_counter() - t0
        got = (EV.jersey_consensus(reads, self.jc["consensus"]) if keys else
               {"state": EV.NOT_VISIBLE, "name": None, "number": None, "support": 0,
                "reads": 0})
        got["keyframes"] = len(keys)
        got["stopped"] = stopped
        got["budget"] = budget
        if stopped == D_OCR_CONFLICT:
            got["state"] = EV.AMBIGUOUS
            got["name"] = None
            got["why"] = ("reads disagreed persistently; stopped at "
                          f"{len(reads)} of {budget} (OCR_CONFLICT)")
        self._chain_jersey[chain.id] = got
        self.v6["chains_read"] += 1
        self.prod["reads_spent"] += len(reads)
        return got

    # ------------------------------------------------------------------ jersey: keyframes
    def _keyframes(self, chain) -> List[tuple]:
        """V6's quality-ordered keyframes, STRATIFIED over the chain's time span.

        V6 ordered by BACK-facing, then height, then sharpness, and took the first `budget`.
        On F-V6-1's chain every one of those came from the second half - the half belonging to
        the other man - so the read described a part of the chain and was applied to all of
        it. Taking them from `strata` equal time bands means a name derived from one part of a
        chain can be contradicted by another part instead of standing for the whole.
        """
        keys = super()._keyframes(chain)
        if not self.pj["stratify_keyframes"] or len(keys) < 2:
            return keys
        lo, hi = chain.start, max(chain.end, chain.start + 1)
        n = max(1, int(self.pj["strata"]))
        bands: List[List[tuple]] = [[] for _ in range(n)]
        for k in keys:                      # keys are (frame, track_id), already best-first
            b = min(n - 1, int(n * (k[0] - lo) / max(1, hi - lo)))
            bands[b].append(k)
        out: List[tuple] = []
        while any(bands):                   # round-robin: best of each band, then the next
            for b in bands:
                if b:
                    out.append(b.pop(0))
        return out

    # ------------------------------------------------------------------ naming
    def _naming_chains(self, p) -> List:
        """V6's trusted naming chains, minus any whose purity is not established."""
        chains = super()._naming_chains(p)
        if not self.priv["purity_gates_naming"]:
            return chains
        kept = [c for c in chains if self.may_name(c)]
        if len(kept) != len(chains):
            self.prod["naming_chains_withheld"] += len(chains) - len(kept)
        return kept

    # ------------------------------------------------------------------ gallery
    def _commit(self, c, p, prof, conf: float, confirm_at: Optional[int]) -> None:
        """V5.1's gallery rules, plus: no write from a chain with ADVERSE purity evidence."""
        if self.priv["purity_gates_gallery"] and not self.may_gallery(c):
            rep = self.chain_purity(c)
            p.chains.append(c)
            if c.real:
                p.last_t, p.last_frame = c.real[-1].t, c.real[-1].frame
            if prof.get("half") is not None:
                p.last_half = prof["half"]
            c.record["gallery_updated"] = False
            c.record["gallery_refused"] = f"PURITY_{rep['purity_state']}"
            p.gallery.rejected[f"PURITY_{rep['purity_state']}"] += 1
            self.prod["gallery_writes_withheld"] += 1
            return
        super()._commit(c, p, prof, conf, confirm_at)

    # ------------------------------------------------------------------ exclusion anchor
    def _evaluate(self, c, r, row, P, phase, anchors, batch):
        """V6's acceptance, with impure anchors removed before an exclusion can use them."""
        if self.priv["purity_gates_exclusion"] and anchors:
            keep = {pid: ch for pid, ch in anchors.items() if self.may_anchor(ch)}
            if len(keep) != len(anchors):
                self.prod["exclusion_anchors_withheld"] += len(anchors) - len(keep)
                anchors = keep
        return super()._evaluate(c, r, row, P, phase, anchors, batch)

    # ------------------------------------------------------------------ assignment
    def assign(self, rows, profs):
        """V6's jersey re-assignment, skipped when the batch needs no help (section 18)."""
        recs, scores = V51.CrossCutResolverV51.assign(self, rows, profs)
        if not self.jersey.available() or not self.players or \
                not self._same_kit_batch(rows, scores):
            return recs, scores
        if self.pj["skip_when_resolved"] and self._batch_resolved(recs):
            self.prod["jersey_batches_skipped_already_resolved"] += 1
            return recs, scores
        self.v6["jersey_batches"] += 1
        self._jersey_active = True
        try:
            return V51.CrossCutResolverV51.assign(self, rows, profs)
        finally:
            self._jersey_active = False

    def _batch_resolved(self, recs) -> bool:
        """Is every chain of this batch already confidently assigned without the jersey?

        If so, no read could change the assignment, so section 18 forbids paying for one.
        A chain with no player at all counts as unresolved: the jersey may yet place it.
        """
        need = float(self.rec["min_identity_score"])
        marg = float(self.rec["ambiguity_margin"])
        for r in recs:
            if r.get("player") is None:
                return False
            if (r.get("score") or 0.0) < need or (r.get("joint_margin") or 0.0) < marg:
                return False
        return True

    # ------------------------------------------------------------------ write back
    def apply(self, chains) -> None:
        super().apply(chains)
        # Purity is stamped on every tracklet, and an ADVERSE verdict lowers certainty over
        # the span it objects to - the existing interval mechanism, which keeps the identity
        # and reports the doubt. It never removes an assignment.
        for c in chains:
            rep = self.chain_purity(c)
            for t in c.tracklets:
                seg = self.segment_purity(t)
                t.purity = {
                    "segment": {k: seg.get(k) for k in ("purity_state", "purity_score",
                                                        "trusted", "why")},
                    "chain": {k: rep.get(k) for k in ("purity_state", "purity_score",
                                                      "trusted", "why")},
                    "privileges": {
                        "may_write_gallery": self.may_gallery(c),
                        "may_name_player": self.may_name(c),
                        "may_anchor_exclusion": self.may_anchor(c),
                    },
                }
                if rep["purity_state"] in TP.ADVERSE:
                    spans = [f for run in (rep["evidence"].get("impure_runs") or []) +
                             (rep["evidence"].get("suspect_runs") or []) for f in (run[0],
                                                                                   run[-1])]
                    lo, hi = (min(spans), max(spans)) if spans else (t.start, t.end)
                    a, b = max(lo, t.start), min(hi, t.end)
                    if a <= b:
                        t.intervals = list(t.intervals) + [{
                            "start_frame": a, "end_frame": b,
                            "state": PI.IDENTITY_UNCERTAIN, "group": c.id,
                            "reason": f"PURITY_{rep['purity_state']}"}]
        self.m.purity_summary = self.purity_summary()

    # ------------------------------------------------------------------ record
    def purity_summary(self) -> dict:
        states = Counter(r["purity_state"] for r in self._chain_purity.values())
        seg = Counter(r["purity_state"] for r in self._seg_purity.values())
        return {
            "enabled": bool(self._purity_on),
            "analyzer": (self.purity.summary() if self.purity is not None
                         else {"error": self._purity_error}),
            "chain_states": dict(states),
            "segment_states": dict(seg),
            "privileges": dict(self.priv),
            "privilege_policy": TP.PRIVILEGES,
            "withheld": {
                "gallery_writes": int(self.prod["gallery_writes_withheld"]),
                "jersey_chains": int(self.prod["chains_jersey_withheld"]),
                "naming_chains": int(self.prod["naming_chains_withheld"]),
                "exclusion_anchors": int(self.prod["exclusion_anchors_withheld"]),
            },
            "errors": int(self.prod["purity_errors"]),
        }

    def summary(self, chains) -> dict:
        out = super().summary(chains)
        out["timing"]["purity_s"] = round(self.timing.get("purity_s", 0.0), 4)
        out["purity"] = self.purity_summary()
        out["v6_production"] = {
            "jersey_cost": {
                "reads_spent": int(self.prod["reads_spent"]),
                "ocr_conflicts": int(self.prod[D_OCR_CONFLICT]),
                "batches_skipped_already_resolved": int(
                    self.prod["jersey_batches_skipped_already_resolved"]),
                "chains_withheld_for_purity": int(self.prod["chains_jersey_withheld"]),
                "stratified": bool(self.pj["stratify_keyframes"]),
                "conflict_stop": bool(self.pj["conflict_stop"]),
                "skip_when_resolved": bool(self.pj["skip_when_resolved"]),
            },
            "decisions": {d: int(self.prod[d]) for d in PRODUCTION_DECISIONS},
        }
        return out


def resolve_cross_cut(m) -> dict:
    """The V6-P step of PlayerIdentityManager.finalize.

    `v6_production.enabled: false` is V6 exactly, and `v6.enabled: false` below that is V5.1
    exactly - so the candidate can be switched off at either level without a code change.
    """
    if not m.cfg["v6_production"]["enabled"]:
        return V6.resolve_cross_cut(m)
    if not m.cfg["v6"]["enabled"]:
        return V51.resolve_cross_cut(m)
    m._v5_bounds = None
    events = V5.camera_cut_events(m)
    if not m.cfg["v5"]["enabled"]:
        return {"camera_cuts": events, "status": "DISABLED"}
    r = (CrossCutResolverProduction(m) if m.cfg["v5_1"]["enabled"]
         else V5.CrossCutResolver(m))
    out = r.run()
    out["camera_cuts"] = [dict(e, detection_status=(V51.CAMERA_CUT_DETECTION_UNCERTAIN
                                                    if e["event"] == V5.LOW_CONFIDENCE_BOUNDARY
                                                    else V5.NOT_VALIDATED))
                          for e in events]
    out["v5_1_enabled"] = bool(m.cfg["v5_1"]["enabled"])
    out["v6_enabled"] = True
    out["v6_production_enabled"] = True
    return out

"""
Identity V5 (player_identity.mode: v5): PERSISTENT-PLAYER RE-IDENTIFICATION ACROSS CAMERA CUTS.

V5 keeps everything V4 does inside a shot (tracker-preserving crossings, kinematic splits,
short-tracklet attachment, gallery hygiene) and replaces only how identity is carried ACROSS
a camera cut. `PlayerIdentityManager.finalize` calls `resolve_cross_cut` between `stitch` and
`_participants` when the version is v5.

    1. CAMERA_CUT events   every scene boundary the layer knows (perception shot detector +
                           pixel cuts + dissolves) becomes an event with a confidence, the shot
                           ids on either side, and the reason.
    2. chains              within one scene, the tracklets V4 linked into one identity are one
                           CHAIN (V4's within-shot decision is kept as it is). A tracklet V4
                           left unassigned is a chain of its own. Links ACROSS scenes are
                           re-decided here, never inherited from the v1 re-identification.
    3. persistent players  each has a PlayerIdentityGallery: per-chain mean embeddings of the
                           shirt, shorts, shins, shoes, pose proportions and (if a model is
                           approved) ReID, plus its last half and last time on court. Only
                           CONFIRMED, confident, quality-gated chains enter it, and only after
                           their cross-cut identity is confirmed.
    4. global assignment   per scene, in time order: every chain of the scene against every
                           persistent player, plus a "not an existing player" option per chain
                           (value = new_player_max_score). Linear assignment (Hungarian) on the
                           whole scene, so two chains that are on screen together can never get
                           one player. Each accepted pair needs score >= min_identity_score AND
                           a JOINT margin >= ambiguity_margin: how much worse the best whole-
                           scene assignment becomes if that pair is forbidden.
    5. recovery window     a chain with fewer than confirmation_frames real frames is
                           RECOVERY_PENDING (no identity). A confirmed chain is confirmed from
                           the first window (window_frames, doubling) whose evidence alone is
                           already decisive; the frames before it carry a RECOVERY_PENDING
                           interval (identity kept, certainty pending - as V4 intervals).
    6. temporal recovery   after the last scene, every chain left ambiguous is tried once more
                           against the final galleries (the players' later evidence), with the
                           same thresholds and the co-occurrence constraint.

    strong evidence  -> CONFIRMED_PLAYER      moderate (too few frames) -> RECOVERY_PENDING
    ambiguous        -> IDENTITY_UNCERTAIN    contradicted              -> infeasible pair
A camera cut never founds a player by itself: a chain founds a new persistent player only
when it resembles no existing player (best score < new_player_max_score) and is a
substantial player-class chain.
"""
from __future__ import annotations

import bisect
import math
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from src.identity import player_identity as PI
from src.identity import person_reid as PR

# ---------------------------------------------------------------- vocabulary
CAMERA_CUT = "CAMERA_CUT"
LOW_CONFIDENCE_BOUNDARY = "LOW_CONFIDENCE_BOUNDARY"
MEASURED, MISSING, UNAVAILABLE, AMBIGUOUS, NOT_VALIDATED = (
    "MEASURED", "MISSING", "UNAVAILABLE", "AMBIGUOUS", "NOT_VALIDATED")

D_FOUNDING = "FOUNDING_FIRST_APPEARANCE"
D_CONFIRMED = "CROSS_CUT_CONFIRMED"
D_RECOVERED = "CROSS_CUT_RECOVERED_LATER"
D_NEW = "NEW_PLAYER_NO_EXISTING_MATCH"
D_AMBIGUOUS = "CROSS_CUT_AMBIGUOUS"
D_LOST = "LOST_JOINT_ASSIGNMENT"
D_PENDING = "RECOVERY_PENDING_INSUFFICIENT_EVIDENCE"
D_UNMATCHED = "UNMATCHED_NOT_A_PLAYER_CHAIN"
D_KEPT_UNCERTAIN = "V4_UNCERTAIN_NOT_FOUNDED"
DECISIONS = (D_FOUNDING, D_CONFIRMED, D_RECOVERED, D_NEW, D_AMBIGUOUS, D_LOST, D_PENDING,
             D_UNMATCHED, D_KEPT_UNCERTAIN)
ASSIGNED = (D_FOUNDING, D_CONFIRMED, D_RECOVERED, D_NEW)

COMPONENTS = ("reid", "appearance", "lower_body", "pose", "body_shape", "gallery",
              "court_context", "history")
APPEARANCE_TYPE = ("reid", "appearance", "lower_body")
GALLERY_CHANNELS = ("appearance", "shorts", "shins", "shoes", "reid")
NOT_EVIDENCE_REASONS = ("OCCLUDED_EDGE_NOT_EVIDENCE", "ENCOUNTER_OVERLAP_NOT_EVIDENCE")
NEG = -1.0e6


# ======================================================================= camera cuts
def camera_cut_events(m) -> List[dict]:
    """
    Every scene boundary as an event. Confidence is a DECLARED function of detector agreement
    and the pixel signal - no labelled cut ground truth exists, so it is NOT_VALIDATED:
        shot detector AND pixels within 2 frames   0.95
        shot detector only                          0.75
        pixels only                                 0.60 + 0.35 * clip((ratio - 4) / 16)
        a gradual transition (pixel run > 1 frame)  x 0.8
        dissolve flagged by the shot detector       0.50
    Every boundary still separates scenes for identity (never assume continuity across a
    possible cut); `confidence_threshold` only labels the weak ones LOW_CONFIDENCE_BOUNDARY.
    """
    cc = m.cfg["v5"]["camera_cut"]
    signal = {int(s["frame"]): s for s in (getattr(m, "scene_cut_signal", None) or [])}
    pixel = set(m.pixel_cuts) | set(signal)
    detector = set(m.boundaries) - set(m.pixel_cuts)
    events = []
    frames = sorted(set(m.boundaries) | set(m.dissolves))
    for b in frames:
        dissolve = b in m.dissolves and b not in m.boundaries
        det = b in detector
        pix = b in pixel or any(abs(b - p) <= 2 for p in pixel)
        sig = signal.get(b)
        if dissolve:
            conf, reason = 0.50, "DISSOLVE"
        elif det and pix:
            conf, reason = 0.95, "HARD_CUT_SHOT_DETECTOR_AND_PIXELS"
        elif det:
            conf, reason = 0.75, "SHOT_DETECTOR"
        else:
            ratio = (sig or {}).get("ratio")
            conf = 0.60 + (0.35 * float(np.clip((ratio - 4.0) / 16.0, 0.0, 1.0))
                           if ratio is not None else 0.0)
            reason = "HARD_CUT_PIXELS"
            if sig and (sig.get("run_frames") or 1) > 1:
                conf *= 0.8
                reason = "GRADUAL_TRANSITION_PIXELS"
        info = m.frame_info.get(b) or {}
        ts = info.get("t")
        events.append({
            "event": CAMERA_CUT if conf >= cc["confidence_threshold"] else
            LOW_CONFIDENCE_BOUNDARY,
            "frame": int(b),
            "timestamp": round(float(ts if ts is not None else b / m.fps), 3),
            "confidence": round(float(conf), 3),
            "confidence_status": NOT_VALIDATED,
            "previous_shot_id": f"shot_{scene_of(m, b - 1)}",
            "new_shot_id": f"shot_{scene_of(m, b)}",
            "reason": reason,
            "sources": [s for s, on in (("SHOT_DETECTOR", det), ("PIXELS", pix),
                                        ("DISSOLVE_FLAG", dissolve)) if on],
            "pixel_signal": ({k: sig.get(k) for k in ("change", "local_median", "ratio",
                                                       "run_frames")} if sig else None),
        })
    return events


def _scene_bounds(m) -> List[int]:
    if getattr(m, "_v5_bounds", None) is None:
        m._v5_bounds = sorted(set(m.boundaries) | set(m.dissolves))
    return m._v5_bounds


def scene_of(m, frame: int) -> int:
    """Scene index: shots split by every boundary AND every dissolve."""
    return bisect.bisect_right(_scene_bounds(m), frame)


# ======================================================================= the gallery
class PlayerIdentityGallery:
    """
    One persistent player's trusted evidence: per CONFIRMED chain, one mean unit embedding per
    channel (shirt, shorts, shins, shoes, ReID) and one median pose-proportion vector, with
    the chain's time and confidence. Only `add` writes, and the resolver calls it only for a
    confirmed, confident, uncontaminated chain. Similarity is the weighted mean of the top-3
    sample similarities; weights are confidence x exp(-decay * age_minutes).
    """

    def __init__(self, max_samples: int, decay_per_minute: float):
        self.max_samples = int(max_samples)
        self.decay = float(decay_per_minute)
        self.samples: Dict[str, List[Tuple[np.ndarray, float, float]]] = defaultdict(list)
        self.pose: List[Tuple[np.ndarray, float, float]] = []
        self.updates = 0
        self.rejected = Counter()

    def add(self, profile: dict, t: float, conf: float) -> None:
        for ch in GALLERY_CHANNELS:
            v = profile.get(ch)
            if v is not None:
                self.samples[ch].append((v, float(t), float(conf)))
                self.samples[ch] = self.samples[ch][-self.max_samples:]
        if profile.get("pose") is not None:
            self.pose.append((profile["pose"], float(t), float(conf)))
            self.pose = self.pose[-self.max_samples:]
        self.updates += 1

    def has(self, ch: str) -> bool:
        return bool(self.pose if ch == "pose" else self.samples.get(ch))

    def _w(self, ts: float, conf: float, t: float) -> float:
        return max(1e-6, conf) * math.exp(-self.decay * abs(t - ts) / 60.0)

    def similarity(self, ch: str, vec, t: float) -> Optional[float]:
        rows = self.samples.get(ch) or []
        sims = [(PI._cos01(vec, v), self._w(ts, c, t)) for v, ts, c in rows]
        sims = sorted([(s, w) for s, w in sims if s is not None], key=lambda x: -x[0])[:3]
        if not sims:
            return None
        return float(sum(s * w for s, w in sims) / sum(w for _, w in sims))

    def centroid(self, ch: str, t: float):
        rows = self.samples.get(ch) or []
        if not rows:
            return None
        W = [self._w(ts, c, t) for _, ts, c in rows]
        m = sum(w * v for w, (v, _, _) in zip(W, rows)) / sum(W)
        n = float(np.linalg.norm(m))
        return m / n if n > 1e-9 else None

    def pose_median(self):
        return np.median(np.stack([v for v, _, _ in self.pose]), axis=0) if self.pose else None

    def summary(self) -> dict:
        return {"updates": self.updates,
                "samples": {ch: len(v) for ch, v in self.samples.items()},
                "pose_samples": len(self.pose), "rejected": dict(self.rejected)}


# ======================================================================= chains & players
class Chain:
    def __init__(self, cid: str, scene: int, tracklets: List[Any], legacy_pid: Optional[str]):
        self.id = cid
        self.scene = scene
        self.tracklets = sorted(tracklets, key=lambda t: t.start)
        self.legacy_pid = legacy_pid
        self.start = min(t.start for t in tracklets)
        self.end = max(t.end for t in tracklets)
        self.real = sorted((o for t in self.tracklets for o in t.real_obs), key=lambda o: o.frame)
        self.frames = {o.frame for o in self.real}
        classes = {t.cls for t in tracklets}
        self.cls = next((c for c in (PI.CONFIRMED_PLAYER, PI.PLAYER_CANDIDATE, PI.UNCERTAIN,
                                     PI.TRACK_CANDIDATE) if c in classes), PI.TRACK_CANDIDATE)
        self.t0 = self.real[0].t if self.real else 0.0
        # V4 left (part of) this chain uncertain inside its shot: cross-cut evidence may still
        # CONFIRM it as an existing player, but it never founds a new one (V5 must not turn a
        # within-shot doubt - e.g. an impure tracklet - into a new participant)
        self.v4_uncertain = any(t.state in (PI.IDENTITY_UNCERTAIN, PI.IDENTITY_CONFLICT)
                                or t.method == PI.M_PROVISIONAL for t in tracklets)
        self.decision: Optional[str] = None
        self.player: Optional[str] = None
        self.record: Dict[str, Any] = {}


class Player:
    def __init__(self, pid: str, gallery: PlayerIdentityGallery):
        self.pid = pid
        self.gallery = gallery
        self.chains: List[Chain] = []
        self.last_t: Optional[float] = None
        self.last_frame: Optional[int] = None
        self.last_half: Optional[str] = None

    def occupied(self, chain: Chain, max_overlap: int) -> bool:
        """Is this player already on screen while `chain` is (two people at once)?"""
        return any(len(c.frames & chain.frames) > max_overlap for c in self.chains)


# ======================================================================= the resolver
class CrossCutResolver:
    def __init__(self, m):
        self.m = m
        self.c5 = m.cfg["v5"]
        self.rec = self.c5["recovery"]
        self.gc = self.c5["gallery"]
        self.w = self.c5["weights"]
        self.cons = self.c5["constraints"]
        # the tracker births a new id while the old one is still coasting: a short overlap
        # at a hand-over is not two people on screen
        self.max_overlap = int(self.c5["assignment"]["handover_overlap_frames"])
        rc = self.c5["cross_cut_reid"]
        self.reid = PR.make_person_reid(rc["provider"], enabled=bool(rc["enabled"]))
        self.players: List[Player] = []
        self.scenes: List[dict] = []
        self.timing = Counter()

    # ------------------------------------------------------------------ evidence
    def _eligible(self, t) -> bool:
        return (t.cls != PI.OFF_COURT_PERSON and t.state not in (PI.OFF_COURT,
                                                                   PI.IDENTITY_CONFLICT)
                and not t.occluded_edge and t.reason not in NOT_EVIDENCE_REASONS)

    def chains(self) -> List[Chain]:
        groups: Dict[tuple, List[Any]] = defaultdict(list)
        for t in self.m.tracklets:
            if not self._eligible(t):
                continue
            sc = scene_of(self.m, t.first_real)
            key = (t.player_id, sc) if t.player_id else ("T", t.id)
            groups[key].append(t)
        out = []
        for key, ts in groups.items():
            sc = scene_of(self.m, min(t.first_real for t in ts))
            cid = f"C{sc}.{key[0] if key[0] != 'T' else key[1]}"
            out.append(Chain(cid, sc, ts, key[0] if key[0] != "T" else None))
        return sorted(out, key=lambda c: (c.scene, c.start, c.id))

    def profile(self, chain: Chain, window: Optional[int] = None) -> dict:
        """Per-channel aggregate of the chain's first `window` real frames (None: all),
        quality-gated, interval frames excluded. A channel without enough samples is absent."""
        need = int(self.m.cfg["swap"]["min_samples"])
        minq = float(self.gc["min_quality"])
        limit = (chain.real[min(window, len(chain.real)) - 1].frame
                 if window is not None and chain.real else None)
        allowed = set()
        for t in chain.tracklets:
            allowed |= {o.frame for o in self.m._gallery_obs(t) if o.real}
        obs = [o for o in chain.real if o.frame in allowed and o.h >= minq
               and (limit is None or o.frame <= limit)]
        out: Dict[str, Any] = {"frames": sum(1 for o in chain.real
                                             if limit is None or o.frame <= limit)}
        es = [o.app for o in obs if o.app is not None] if self.m.cfg["appearance"] else []
        out["n_appearance"] = len(es)
        if len(es) >= need:
            out["appearance"] = PI._mean_unit(es)
        if self.m.cfg["lower_body"]:
            for ch in PI.LOWER_CHANNELS:
                es = [o.low[ch] for o in obs if o.low and o.low.get(ch) is not None]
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
        return out

    def _map(self, raw: float) -> float:
        ac = self.m.cfg["appearance_encoder"]
        return float(np.clip((raw - ac["similarity_low"]) /
                             (ac["similarity_high"] - ac["similarity_low"]), 0.0, 1.0))

    def score(self, chain: Chain, prof: dict, p: Player) -> dict:
        import time
        t0 = time.perf_counter()
        try:
            return self._score(chain, prof, p)
        finally:
            self.timing["gallery_scoring_s"] += time.perf_counter() - t0
            self.timing["gallery_comparisons"] += 1

    def _score(self, chain: Chain, prof: dict, p: Player) -> dict:
        """Component evidence of `chain` being persistent player `p`. A component is
        MEASURED, MISSING (this chain or this gallery has no sample) or UNAVAILABLE (no
        estimator / no approved model) - only MEASURED ones carry weight."""
        comp: Dict[str, dict] = {}
        g = p.gallery
        t = chain.t0
        gap = (t - p.last_t) if p.last_t is not None else None
        if gap is not None and gap > self.rec["max_gap_seconds"]:
            return {"feasible": False, "reason": "GAP_BEYOND_MAX", "components": {}}
        if p.occupied(chain, self.max_overlap):
            return {"feasible": False, "reason": "PLAYER_ON_SCREEN_ELSEWHERE", "components": {}}
        # ---- ReID
        if not self.reid.available():
            comp["reid"] = {"state": UNAVAILABLE, "value": None, "why": self.reid.reason}
        elif prof.get("reid") is None or not g.has("reid"):
            comp["reid"] = {"state": MISSING, "value": None}
        else:
            comp["reid"] = {"state": MEASURED, "value": g.similarity("reid", prof["reid"], t)}
        # ---- shirt appearance (+ the cross-team guard v1 already applies across a cut)
        raw = None
        if prof.get("appearance") is not None and g.has("appearance"):
            raw = g.similarity("appearance", prof["appearance"], t)
        if raw is None:
            comp["appearance"] = {"state": MISSING, "value": None}
        else:
            if raw < self.cons["min_cross_cut_appearance"]:
                return {"feasible": False, "reason": "APPEARANCE_CONTRADICTS",
                        "appearance_raw": round(raw, 4), "components": {}}
            comp["appearance"] = {"state": MEASURED, "value": self._map(raw), "raw": raw}
        # ---- lower body
        sims = [g.similarity(ch, prof[ch], t) for ch in PI.LOWER_CHANNELS
                if prof.get(ch) is not None and g.has(ch)]
        sims = [s for s in sims if s is not None]
        comp["lower_body"] = ({"state": MEASURED, "value": self._map(float(np.mean(sims))),
                               "raw": float(np.mean(sims))} if sims
                              else {"state": MISSING, "value": None})
        # ---- pose proportions (scale-free limb ratios)
        pm = g.pose_median()
        if prof.get("pose") is not None and pm is not None:
            d = float(np.mean(np.abs(prof["pose"] - pm)))
            comp["pose"] = {"state": MEASURED,
                            "value": math.exp(-d / self.m.cfg["pose_evidence"]["tau"])}
        else:
            comp["pose"] = {"state": MISSING, "value": None}
        # ---- body shape: no camera-independent stature estimator exists in this layer
        comp["body_shape"] = {"state": UNAVAILABLE, "value": None,
                              "why": "no camera-independent body-size estimate"}
        # ---- gallery consistency: all channels against the player's long-term centroid
        cs = []
        for ch in ("appearance",) + PI.LOWER_CHANNELS:
            c = g.centroid(ch, t)
            if prof.get(ch) is not None and c is not None:
                s = PI._cos01(prof[ch], c)
                if s is not None:
                    cs.append(s)
        comp["gallery"] = ({"state": MEASURED, "value": self._map(float(np.mean(cs)))}
                           if cs else {"state": MISSING, "value": None})
        # ---- court context: players do not change ends between rallies of one game
        if prof.get("half") is None or p.last_half is None:
            comp["court_context"] = {"state": MISSING, "value": None}
        elif prof["half"] == p.last_half:
            comp["court_context"] = {"state": MEASURED, "value": 1.0}
        elif gap is not None and gap < self.cons["change_of_ends_min_seconds"]:
            # evidence against, not a veto: a missed cut can hide a change of ends
            comp["court_context"] = {"state": MEASURED, "value": 0.0,
                                     "why": "opposite half within a game"}
        else:
            comp["court_context"] = {"state": MEASURED, "value": 0.5,
                                     "why": "opposite half after a possible change of ends"}
        # ---- player history: recency of the player's last confirmed appearance
        comp["history"] = ({"state": MEASURED,
                            "value": math.exp(-max(0.0, gap) / self.rec["history_tau_seconds"])}
                           if gap is not None else {"state": MISSING, "value": None})
        if not any(comp[c]["state"] == MEASURED for c in APPEARANCE_TYPE):
            return {"feasible": False, "reason": "NO_APPEARANCE_EVIDENCE",
                    "components": _public(comp)}
        num = den = 0.0
        for c, v in comp.items():
            w = float(self.w.get(c, 0.0))
            if v["state"] == MEASURED and v["value"] is not None and w > 0:
                num += w * v["value"]
                den += w
        return {"feasible": True, "score": round(num / den, 4) if den else None,
                "components": _public(comp)}

    # ------------------------------------------------------------------ assignment
    def _solve(self, V: np.ndarray) -> Tuple[float, List[Tuple[int, int]]]:
        import time
        from scipy.optimize import linear_sum_assignment
        t0 = time.perf_counter()
        r, c = linear_sum_assignment(-V)
        self.timing["assignment_s"] += time.perf_counter() - t0
        self.timing["assignments_solved"] += 1
        pairs = [(int(i), int(j)) for i, j in zip(r, c)]
        return float(sum(V[i, j] for i, j in pairs)), pairs

    def assign_scene(self, rows: List[Chain], profs: Dict[str, dict]) -> List[dict]:
        P = list(self.players)
        n, k = len(rows), len(P)
        tau_new = float(self.rec["new_player_max_score"])
        scores = [[self.score(ch, profs[ch.id], p) for p in P] for ch in rows]
        V = np.full((n, k + n), NEG)
        for i in range(n):
            for j in range(k):
                s = scores[i][j]
                if s["feasible"] and s.get("score") is not None:
                    V[i, j] = s["score"]
            V[i, k + i] = tau_new                       # "not an existing player"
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
                Vf[i, j] = NEG
                alt, _ = self._solve(Vf)
                rec.update(player=P[j].pid, score=round(float(V[i, j]), 4),
                           joint_margin=round(best - alt, 4),
                           components=scores[i][j]["components"])
            else:
                rec.update(player=None, score=None,
                           best_existing=feas[0][1] if feas else None)
            out.append(rec)
        return out

    def _alternative(self, chain: Chain, prof: dict, pid: str, taken: set) -> Tuple[
            Optional[float], Optional[float]]:
        """(score for pid, best alternative among free players or the new-player value)."""
        tau_new = float(self.rec["new_player_max_score"])
        own, alt = None, tau_new
        for p in self.players:
            s = self.score(chain, prof, p)
            if not s["feasible"] or s.get("score") is None:
                continue
            if p.pid == pid:
                own = s["score"]
            elif p.pid not in taken:
                alt = max(alt, s["score"])
        return own, alt

    def confirm_frame(self, chain: Chain, pid: str, taken: set) -> Tuple[int, Optional[int]]:
        """The first window (window_frames, doubling) whose evidence alone already confirms
        `pid`: (frame, window). None: only the whole chain is decisive."""
        import time
        t0 = time.perf_counter()
        try:
            return self._confirm_frame(chain, pid, taken)
        finally:
            self.timing["recovery_window_s"] += time.perf_counter() - t0

    def _confirm_frame(self, chain: Chain, pid: str, taken: set) -> Tuple[int, Optional[int]]:
        n = len(chain.real)
        w = int(self.rec["window_frames"])
        while w < n:
            prof = self.profile(chain, w)
            own, alt = self._alternative(chain, prof, pid, taken)
            if own is not None and prof["frames"] >= self.rec["confirmation_frames"] and \
                    own >= self.rec["min_identity_score"] and \
                    own - alt >= self.rec["ambiguity_margin"]:
                return chain.real[w - 1].frame, w
            w *= 2
        return chain.end, None

    # ------------------------------------------------------------------ run
    def run(self) -> dict:
        import time
        t0 = time.perf_counter()
        chains = self.chains()
        # ASSIGNMENT BATCHES: chains of one scene born within `batch_window_frames` of each
        # other (the players re-appearing right after a cut) are assigned jointly. A chain born
        # later in a long scene is its own batch, and is matched against every player that is
        # not on screen at that moment - including players founded earlier in the same scene.
        bw = int(self.c5["assignment"]["batch_window_frames"])
        batches: List[List[Chain]] = []
        for c in chains:
            if batches and c.scene == batches[-1][0].scene and \
                    c.start - batches[-1][0].start <= bw:
                batches[-1].append(c)
            else:
                batches.append([c])
        n_ids = 0

        def new_player() -> Player:
            nonlocal n_ids
            n_ids += 1
            p = Player(f"V{n_ids}", PlayerIdentityGallery(self.gc["max_samples_per_player"],
                                                          self.gc["temporal_decay_per_minute"]))
            self.players.append(p)
            return p

        for rows in batches:
            sc = rows[0].scene
            profs = {c.id: self.profile(c) for c in rows}
            first = not self.players
            recs = self.assign_scene(rows, profs) if not first else [
                {"chain": c.id, "player": None, "score": None, "candidates": []} for c in rows]
            decided = []
            taken: set = set()
            for c, r in zip(rows, recs):
                c.record = dict(r)
                if profs[c.id]["frames"] < self.rec["confirmation_frames"] and \
                        r.get("player") is not None:
                    c.decision = D_PENDING
                elif r.get("player") is not None:
                    ok = (r["score"] >= self.rec["min_identity_score"] and
                          r["joint_margin"] >= self.rec["ambiguity_margin"])
                    c.decision = D_CONFIRMED if ok else D_AMBIGUOUS
                    if ok:
                        c.player = r["player"]
                        taken.add(r["player"])
                else:
                    best = r.get("best_existing")
                    founder = c.cls in (PI.CONFIRMED_PLAYER, PI.PLAYER_CANDIDATE) and \
                        len(c.real) >= self.m.cfg["candidate"]["min_valid_observations"]
                    if best is not None and best >= self.rec["new_player_max_score"]:
                        c.decision = D_LOST            # resembles a player another chain took
                    elif not founder:
                        c.decision = (D_PENDING if r.get("candidates") else D_UNMATCHED)
                    elif c.v4_uncertain:
                        c.decision = D_KEPT_UNCERTAIN
                    else:
                        c.decision = D_FOUNDING if first else D_NEW
                decided.append(c)
            # founding / confirming, then the recovery window, then the gallery
            for c in decided:
                if c.decision in (D_FOUNDING, D_NEW):
                    p = new_player()
                    c.player = p.pid
                    self._commit(c, p, profs[c.id], conf=1.0, confirm_at=None)
                elif c.decision == D_CONFIRMED:
                    p = next(x for x in self.players if x.pid == c.player)
                    cf, w = self.confirm_frame(c, p.pid, taken - {p.pid})
                    c.record.update(confirm_frame=cf, confirm_window=w)
                    self._commit(c, p, profs[c.id], conf=c.record["score"], confirm_at=cf)
            self.scenes.append({"scene": sc, "batch_start": rows[0].start, "chains": rows})
        # ---- temporal recovery: the chains still unresolved are assigned AGAIN, jointly per
        # scene (the same Hungarian + joint margin), against the FINAL galleries - later
        # evidence may decide what the first pass could not, but a teammate chain on screen at
        # the same time still competes for the same player (an individual re-check let it win
        # by default). Recovered chains never feed a gallery.
        if self.rec["temporal_recovery"]:
            open_ = [c for c in chains if c.decision in (D_AMBIGUOUS, D_LOST, D_PENDING,
                                                         D_KEPT_UNCERTAIN)
                     and len(c.real) >= self.rec["confirmation_frames"]]
            by_scene: Dict[int, List[Chain]] = defaultdict(list)
            for c in open_:
                by_scene[c.scene].append(c)
            for sc in sorted(by_scene):
                rows = by_scene[sc]
                profs = {c.id: self.profile(c) for c in rows}
                for c, r in zip(rows, self.assign_scene(rows, profs)):
                    if r.get("player") is None:
                        continue
                    if r["score"] >= self.rec["min_identity_score"] and \
                            r["joint_margin"] >= self.rec["ambiguity_margin"]:
                        pl = next(x for x in self.players if x.pid == r["player"])
                        c.record.update(recovered_player=pl.pid, recovered_score=r["score"],
                                        recovered_margin=r["joint_margin"],
                                        recovered_components=r.get("components"),
                                        previous_decision=c.decision)
                        c.decision, c.player = D_RECOVERED, pl.pid
                        c.record["confirm_frame"] = c.end  # decided only with later evidence
                        pl.chains.append(c)                # occupancy only; no gallery update
        self.timing["seconds"] = time.perf_counter() - t0
        self.apply(chains)
        return self.summary(chains)

    def _commit(self, c: Chain, p: Player, prof: dict, conf: float,
                confirm_at: Optional[int]) -> None:
        """Attach a decided chain; update the gallery only from a trusted, confident,
        uncontaminated chain (never from the first post-cut crop before confirmation)."""
        p.chains.append(c)
        if c.real:
            p.last_t, p.last_frame = c.real[-1].t, c.real[-1].frame
        if prof.get("half") is not None:
            p.last_half = prof["half"]
        why = None
        if conf < self.gc["update_confidence"]:
            why = "LOW_CONFIDENCE"
        elif c.cls not in (PI.CONFIRMED_PLAYER, PI.PLAYER_CANDIDATE):
            why = "NOT_A_PLAYER_CLASS_CHAIN"
        elif prof.get("appearance") is not None and p.gallery.has("appearance"):
            own = p.gallery.similarity("appearance", prof["appearance"], c.t0) or 0.0
            other = max([q.gallery.similarity("appearance", prof["appearance"], c.t0) or 0.0
                         for q in self.players if q is not p and q.gallery.has("appearance")]
                        or [0.0])
            if other - own > self.gc["contamination_margin"]:
                why = "CLOSER_TO_ANOTHER_PLAYER"
        c.record["gallery_updated"] = why is None
        if why is not None:
            p.gallery.rejected[why] += 1
            return
        p.gallery.add(prof, c.t0, conf)

    # ------------------------------------------------------------------ write back
    def apply(self, chains: List[Chain]) -> None:
        """Rebuild the manager's identities from the persistent players. Tracklets outside
        every chain (off-court, conflicts, occlusion edges) keep what V4 decided. Every
        identity is numbered once, at the end: persistent players by first appearance,
        then provisional (ambiguous) chains, then the untouched V4 identities."""
        m = self.m
        in_chain = {id(t) for c in chains for t in c.tracklets}
        keep = [i for i in m.identities if all(id(t) not in in_chain for t in i.tracklets)]
        order = sorted(self.players, key=lambda p: min(c.start for c in p.chains))
        persistent, provisional = [], []
        for p in order:
            founder_chain = min((c for c in p.chains if c.decision in (D_FOUNDING, D_NEW)),
                                key=lambda c: c.start,
                                default=min(p.chains, key=lambda c: c.start))
            ident = PI.Identity(p.pid, founder_chain.tracklets[0])
            ident.tracklets = sorted((t for c in p.chains for t in c.tracklets),
                                     key=lambda t: t.start)
            ident.gallery = [v for v, _, _ in p.gallery.samples.get("appearance", [])]
            ident.lower_gallery = {ch: [v for v, _, _ in p.gallery.samples.get(ch, [])]
                                   for ch in PI.LOWER_CHANNELS if p.gallery.samples.get(ch)}
            ident.reid_gallery = [v for v, _, _ in p.gallery.samples.get("reid", [])]
            ident.gallery_rejected = Counter(p.gallery.rejected)
            ident.reassociations = sum(1 for c in p.chains
                                       if c.decision in (D_CONFIRMED, D_RECOVERED))
            persistent.append(ident)
        for c in chains:
            prior = {id(t): (t.method, t.player_id) for t in c.tracklets}
            for t in c.tracklets:
                t.cross_cut = {"chain": c.id, "scene": c.scene, "decision": c.decision,
                               "player_id": c.player, "score": c.record.get("score"),
                               "joint_margin": c.record.get("joint_margin"),
                               "confirm_frame": c.record.get("confirm_frame"),
                               "candidates": list(c.record.get("candidates") or [])}
                t.possible_players = []
                t.recovery = None
                if c.decision in ASSIGNED:
                    founder = c.decision in (D_FOUNDING, D_NEW)
                    was_unsafe = prior[id(t)][0] in (PI.M_PROVISIONAL, PI.M_UNASSIGNED)
                    t.player_id = c.player
                    if t.state in (PI.IDENTITY_UNCERTAIN, PI.NEW_TRACK_CANDIDATE, PI.CANDIDATE):
                        t.state = (PI.CONFIRMED if t.cls == PI.CONFIRMED_PLAYER or not founder
                                   else PI.CANDIDATE)
                    if was_unsafe or not founder:
                        t.method = (PI.M_INITIALISED if founder and t is c.tracklets[0]
                                    else PI.M_STITCHED)
                        t.reason = "V5_" + c.decision
                    if c.decision in (D_CONFIRMED, D_RECOVERED):
                        t.confidence = c.record.get("score") or c.record.get("recovered_score")
                        t.components = {k: v.get("value") for k, v in
                                        (c.record.get("components")
                                         or c.record.get("recovered_components") or {}).items()}
                        cf = c.record.get("confirm_frame")
                        if cf is not None and t.start < cf:
                            t.intervals = list(t.intervals) + [{
                                "start_frame": t.start, "end_frame": min(t.end, cf - 1),
                                "state": PI.RECOVERY_PENDING, "group": c.id,
                                "reason": "V5_CROSS_CUT_CONFIRMATION_PENDING"}]
                elif c.decision == D_PENDING:
                    t.player_id, t.method = None, PI.M_UNASSIGNED
                    t.state, t.reason = PI.IDENTITY_UNCERTAIN, "V5_" + D_PENDING
                    t.recovery = {"status": PI.RECOVERY_PENDING, "reason": t.reason,
                                  "candidates": t.cross_cut["candidates"]}
                    t.possible_players = [x["player_id"] for x in t.cross_cut["candidates"][:3]]
                elif c.decision in (D_AMBIGUOUS, D_LOST, D_KEPT_UNCERTAIN):
                    t.player_id, t.method = None, PI.M_UNASSIGNED
                    t.state, t.reason = PI.IDENTITY_UNCERTAIN, "V5_" + c.decision
                    t.possible_players = [x["player_id"] for x in t.cross_cut["candidates"][:3]]
                else:                                       # D_UNMATCHED
                    t.player_id, t.method = None, PI.M_UNASSIGNED
                    if t.state != PI.IDENTITY_UNCERTAIN:
                        t.state = PI.NEW_TRACK_CANDIDATE
                    t.reason = "V5_" + D_UNMATCHED
            # an ambiguous / lost substantial chain keeps its tracklets together under one
            # PROVISIONAL identity (never a participant) - as v1 does for an unsafe join
            if c.decision in (D_AMBIGUOUS, D_LOST, D_KEPT_UNCERTAIN) and \
                    c.cls in (PI.CONFIRMED_PLAYER, PI.PLAYER_CANDIDATE):
                prov = PI.Identity(f"_prov_{c.id}", c.tracklets[0], kind=PI.PROVISIONAL_KIND)
                prov.tracklets = list(c.tracklets)
                prov.state = PI.IDENTITY_UNCERTAIN
                prov.possibly_same_as = list(c.tracklets[0].possible_players)
                prov.uncertain = 1
                for t in c.tracklets:
                    t.player_id, t.method = prov.player_id, PI.M_PROVISIONAL
                provisional.append(prov)
        # one numbering for everything; tracklets, candidates and possible players follow
        idents = persistent + provisional + keep
        ren = {i.player_id: f"P{n + 1}" for n, i in enumerate(idents)}
        for i in idents:
            for t in i.tracklets:
                if t.player_id == i.player_id:
                    t.player_id = ren[i.player_id]
            i.possibly_same_as = [ren.get(x, x) for x in i.possibly_same_as]
            i.player_id = ren[i.player_id]
        for c in chains:
            c.record["player_id"] = ren.get(c.player) if c.player else None
            for t in c.tracklets:
                t.possible_players = [ren.get(x, x) for x in t.possible_players]
                cc = t.cross_cut
                cc["player_id"] = ren.get(cc["player_id"]) if cc["player_id"] else None
                cc["candidates"] = [dict(x, player_id=ren.get(x["player_id"], x["player_id"]))
                                    for x in cc["candidates"]]
                if t.recovery:
                    t.recovery["candidates"] = cc["candidates"]
        m.identities = idents
        m.v5_players = {ren[p.pid]: p for p in order}
        m.v5_renaming = ren

    # ------------------------------------------------------------------ record
    def summary(self, chains: List[Chain]) -> dict:
        dec = Counter(c.decision for c in chains)
        obs = Counter()
        for c in chains:
            obs[c.decision] += len(c.real)
        return {"reid": self.reid.meta(),
                "chains": len(chains), "decisions": dict(dec),
                "decision_observations": dict(obs),
                "persistent_players": len(self.players),
                "galleries": {k: p.gallery.summary()
                              for k, p in (getattr(self.m, "v5_players", None) or {}).items()},
                "batches": [{"scene": s["scene"], "batch_start": s["batch_start"],
                             "chains": [self._chain_record(c) for c in s["chains"]]}
                            for s in self.scenes],
                "seconds": round(self.timing["seconds"], 4),
                "timing": {"total_s": round(self.timing["seconds"], 4),
                           "gallery_scoring_s": round(self.timing["gallery_scoring_s"], 4),
                           "gallery_comparisons": int(self.timing["gallery_comparisons"]),
                           "assignment_s": round(self.timing["assignment_s"], 4),
                           "assignments_solved": int(self.timing["assignments_solved"]),
                           "recovery_window_s": round(self.timing["recovery_window_s"], 4),
                           "reid_s": 0.0 if not self.reid.available() else None,
                           "reid_note": ("ReID UNAVAILABLE: no embedding was computed"
                                         if not self.reid.available() else
                                         "ReID embeddings are computed in the video pass "
                                         "(player_identity_io.embed_video: reid_seconds)")}}

    def _chain_record(self, c: Chain) -> dict:
        ren = getattr(self.m, "v5_renaming", None) or {}
        r = {k: v for k, v in c.record.items() if k not in ("candidates", "player")}
        r.update(chain=c.id, decision=c.decision, cls=c.cls, start=c.start, end=c.end,
                 real=len(c.real), player_id=ren.get(c.player) if c.player else None,
                 v4_identity=c.legacy_pid,       # V4's own id for the chain (V4 numbering)
                 candidates=[dict(x, player_id=ren.get(x["player_id"], x["player_id"]))
                             for x in c.record.get("candidates") or []])
        r["infeasible"] = [dict(x, player_id=ren.get(x["player_id"], x["player_id"]))
                           for x in c.record.get("infeasible") or []]
        if r.get("recovered_player"):
            r["recovered_player"] = ren.get(r["recovered_player"], r["recovered_player"])
        return r


def _public(comp: dict) -> dict:
    out = {}
    for k, v in comp.items():
        d = {"state": v["state"], "value": None if v.get("value") is None
             else round(float(v["value"]), 4)}
        if v.get("raw") is not None:
            d["raw"] = round(float(v["raw"]), 4)
        if v.get("why"):
            d["why"] = v["why"]
        out[k] = d
    return out


def resolve_cross_cut(m) -> dict:
    """The V5 step of PlayerIdentityManager.finalize."""
    m._v5_bounds = None
    events = camera_cut_events(m)
    if not m.cfg["v5"]["enabled"]:
        return {"camera_cuts": events, "status": "DISABLED"}
    r = CrossCutResolver(m)
    out = r.run()
    out["camera_cuts"] = events
    return out

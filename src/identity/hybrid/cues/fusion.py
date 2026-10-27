"""
Evidence fusion: where jersey number, printed name, shoes and the resolver's structure meet.

NOT a score sum. Text (number / name) is the only cue that can PROPOSE an outcome; shoes can
only SUPPORT or CONTRADICT it; a missing cue never votes; adjacent frames are never independent
confirmations (views, see text.py / shoes.py); number and name read from the same crops are one
text cue, so their agreement is consistency, not a second confirmation.

UNITS. A track segment is cut into PIECES at the crossing events on its track: the evidence of
a crossing's "before" side is the piece that ends at it, and of its "after" side the piece that
starts after it. Reads within `crossing_guard_frames` of any crossing on the track are excluded
(the crop may show the other player).

CROSSING EVENT (`event_decision`), players A and B, sides before (b) / after (a):
  * text keys must be MEASURED on all four sides, else NO_DECISION (TEXT_NOT_ON_ALL_SIDES);
  * A_b == B_b: the text is shared by the teammates (a country, a club) and identifies nobody
    -> NO_DECISION (NON_IDENTIFYING_TEXT);
  * A_b == A_a and B_b == B_a -> proposal CONTINUE; A_b == B_a and B_b == A_a -> SWAP;
    anything else -> NO_DECISION (TEXT_INCONSISTENT);
  * shoes, when MEASURED on all four sides and the teammates' shoes differ: a shoe statistic
    against the proposal beyond `shoe_contradiction_margin` -> CONTRADICTED (no decision);
    in favour -> recorded as support (it never decides on its own);
  * roster: decidable only when the four keys are VERIFIED roster players, unless
    `require_roster` is false (benchmark arms only - validation refuses it elsewhere).
CAMERA CUT (`cut_links`): a piece ending before a cut and one starting after it with the same
distinct text key -> a LINK PROPOSAL (reported; never applied: carrying an identity across a cut
needs more than a cue match).
EXISTING IDENTITY (`identity_checks`): one player id whose pieces carry two different distinct
text keys -> POSSIBLE_FALSE_MERGE (reported, and a question is warranted).
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.identity.hybrid.cues import common as C
from src.identity.hybrid.cues import roster as RO
from src.identity.hybrid.cues import shoes as SH
from src.identity.hybrid.cues import text as TX

FUSION_RULES_VERSION = "multi_cue_fusion/1"
CONTINUE, SWAP = "CONTINUE", "SWAP"
NO_DECISION, CONTRADICTED = "NO_DECISION", "CONTRADICTED"


def _by_track(items: Sequence[Dict[str, Any]]) -> Dict[int, List[Dict[str, Any]]]:
    out: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for it in items:
        out[int(it["track_id"])].append(it)
    return out


def event_frames(ev: Dict[str, Any]) -> Tuple[int, int]:
    f0, f1 = ev["frames"]
    return int(f0), int(f1)


def pieces(segments: Dict[str, Dict[str, Any]], events: Sequence[Dict[str, Any]]
           ) -> Dict[str, List[Tuple[int, int]]]:
    """track segment id -> its pieces between the crossing events on its track."""
    by_track = defaultdict(list)
    for ev in events:
        for X in ev["tracks"]:
            by_track[int(X)].append(event_frames(ev))
    out = {}
    for sid, s in segments.items():
        a, b = s["frames"]
        cuts = sorted((f0, f1) for f0, f1 in by_track[int(s["track_id"])] if f1 >= a and f0 <= b)
        ps, cur = [], a
        for f0, f1 in cuts:
            if f0 - 1 >= cur:
                ps.append((cur, f0 - 1))
            cur = max(cur, f1 + 1)
        if cur <= b:
            ps.append((cur, b))
        out[sid] = ps
    return out


def guard_ranges(track_id: int, events: Sequence[Dict[str, Any]], g: int
                 ) -> List[Tuple[int, int]]:
    return [(event_frames(ev)[0] - g, event_frames(ev)[1] + g) for ev in events
            if int(track_id) in [int(x) for x in ev["tracks"]]]


class Evidence:
    """Per-piece cue evidence of one video (computed once, lazily)."""

    def __init__(self, index: Dict[str, Any], events: Sequence[Dict[str, Any]],
                 cfg: Dict[str, Any], roster: Optional[RO.Roster] = None):
        self.index, self.events, self.cfg, self.roster = index, list(events), cfg, roster
        self.reads = _by_track(index.get("reads") or [])
        self.shoe_obs = _by_track(index.get("shoes") or [])
        self.segments = index.get("segments") or {}
        self.pieces = pieces(self.segments, self.events)
        self._cache: Dict[Tuple[int, int, int], Dict[str, Any]] = {}

    def at(self, track_id: int, s: int, e: int) -> Dict[str, Any]:
        k = (int(track_id), int(s), int(e))
        if k in self._cache:
            return self._cache[k]
        g = guard_ranges(track_id, self.events, int(self.cfg["association"]["crossing_guard_frames"]))
        rs = [r for r in self.reads.get(int(track_id), []) if s <= r["frame"] <= e]
        tcfg = {"max_overlap": self.cfg["association"]["max_overlap"]}
        num = TX.aggregate(rs, TX.NUMBER, dict(self.cfg["jersey_number"], **tcfg),
                           self.roster, None, g) if self.cfg["jersey_number"]["enabled"] \
            else {"cue": TX.NUMBER, "state": C.UNAVAILABLE, "why": ["cue disabled"]}
        nam = TX.aggregate(rs, TX.NAME, dict(self.cfg["player_name"], **tcfg),
                           self.roster, None, g) if self.cfg["player_name"]["enabled"] \
            else {"cue": TX.NAME, "state": C.UNAVAILABLE, "why": ["cue disabled"]}
        so = [o for o in self.shoe_obs.get(int(track_id), []) if s <= o["frame"] <= e]
        sho = SH.aggregate(so, self.cfg["shoes"], g) if self.cfg["shoes"]["enabled"] \
            else {"cue": "shoes", "state": C.UNAVAILABLE, "why": ["cue disabled"]}
        out = {"track_id": int(track_id), "frames": [int(s), int(e)],
               "jersey_number": num, "player_name": nam, "shoes": sho,
               "text_identity": TX.text_identity(num, nam)}
        self._cache[k] = out
        return out

    def piece_of(self, sid: str, frame: int, side: str) -> Optional[Tuple[int, int]]:
        ps = self.pieces.get(sid) or []
        if side == "before":
            cand = [p for p in ps if p[1] < frame]
            return cand[-1] if cand else None
        cand = [p for p in ps if p[0] > frame]
        return cand[0] if cand else None


def _key(ev_side: Dict[str, Any]) -> Optional[str]:
    ti = ev_side.get("text_identity") or {}
    return ti.get("key") if ti.get("state") == C.MEASURED else None


def event_decision(ev: Dict[str, Any], E: Evidence) -> Dict[str, Any]:
    cfg = E.cfg
    f0, f1 = event_frames(ev)
    sides: Dict[str, Optional[Dict[str, Any]]] = {}
    for X in ev["tracks"]:
        segs = ev["track_segments"][str(X)]
        for side, frame in (("before", f0), ("after", f1)):
            sid = segs.get(side)
            p = E.piece_of(sid, frame, side) if sid else None
            sides[f"{X}:{side}"] = E.at(int(X), *p) if p else None
    A, B = [str(x) for x in ev["tracks"]]
    keys = {k: (_key(v) if v else None) for k, v in sides.items()}
    out: Dict[str, Any] = {"event_id": ev["event_id"], "proposal": None, "status": NO_DECISION,
                           "frames": [f0, f1], "track_segment_ids": sorted({
                               v for X in ev["track_segments"].values() for v in X.values()
                               if v}),
                           "decidable": False, "roster_verified": False, "reasons": [],
                           "supporting": [], "contradicting": [],
                           "keys": keys, "evidence_frames": sorted({
                               e_["frame"] for v in sides.values() if v
                               for c in (TX.NUMBER, TX.NAME)
                               for e_ in (v[c].get("evidence") or [])})}
    conflicts = [k for k, v in sides.items() if v and v["text_identity"]["state"] == C.CONFLICT]
    if conflicts:
        out["reasons"].append("CONFLICTING_TEXT_ON_A_SIDE")
        out["contradicting"].append({"cue": "text", "sides": conflicts})
        return out
    if any(v is None for v in keys.values()):
        out["reasons"].append("TEXT_NOT_ON_ALL_SIDES")
        return out
    ab, aa, bb, ba = (keys[f"{A}:before"], keys[f"{A}:after"], keys[f"{B}:before"],
                      keys[f"{B}:after"])
    if ab == bb or aa == ba:
        out["reasons"].append("NON_IDENTIFYING_TEXT")
        return out
    if ab == aa and bb == ba:
        prop = CONTINUE
    elif ab == ba and bb == aa:
        prop = SWAP
    else:
        out["reasons"].append("TEXT_INCONSISTENT")
        return out
    out["proposal"] = prop
    out["supporting"].append({"cue": "text", "sources": sorted({
        s for v in sides.values() for s in v["text_identity"]["sources"]})})
    # shoes: support or contradict, never decide
    sh = {k: (v["shoes"] if v else None) for k, v in sides.items()}
    hists = {k: (s.get("chroma_hist") if s and s.get("state") == C.MEASURED else None)
             for k, s in sh.items()}
    if all(h is not None for h in hists.values()):
        sim = SH.similarity
        teammates = sim(hists[f"{A}:before"], hists[f"{B}:before"])
        stat = (sim(hists[f"{A}:before"], hists[f"{A}:after"]) +
                sim(hists[f"{B}:before"], hists[f"{B}:after"]) -
                sim(hists[f"{A}:before"], hists[f"{B}:after"]) -
                sim(hists[f"{B}:before"], hists[f"{A}:after"]))
        out["shoes"] = {"statistic": round(stat, 4), "teammate_similarity": round(teammates, 4)}
        m = float(cfg["fusion"]["shoe_contradiction_margin"])
        if teammates >= float(cfg["fusion"]["shoe_teammates_indistinct"]):
            out["reasons"].append("SHOES_UNINFORMATIVE_TEAMMATES_ALIKE")
        elif (prop == CONTINUE and stat < -m) or (prop == SWAP and stat > m):
            out["status"] = CONTRADICTED
            out["contradicting"].append({"cue": "shoes", "statistic": round(stat, 4)})
            out["reasons"].append("SHOES_CONTRADICT_TEXT")
            return out
        elif (prop == CONTINUE and stat > m) or (prop == SWAP and stat < -m):
            out["supporting"].append({"cue": "shoes", "statistic": round(stat, 4)})
    else:
        out["reasons"].append("SHOES_NOT_ON_ALL_SIDES")
    statuses = [v["text_identity"].get("roster_status") for v in sides.values()]
    out["roster_verified"] = all(s == RO.VERIFIED_UNIQUE for s in statuses)
    if cfg["fusion"]["require_roster"] and not out["roster_verified"]:
        out["status"] = "SUPPORTED_NOT_ROSTER_VERIFIED"
        out["reasons"].append("TEXT_NOT_VERIFIED_BY_ROSTER")
        return out
    out.update(status=prop, decidable=True)
    out["reasons"].append(f"TEXT_{prop}")
    return out


def cut_links(E: Evidence, cuts: Sequence[int], window_frames: int) -> List[Dict[str, Any]]:
    out = []
    for c in sorted(int(x) for x in cuts):
        before, after = [], []
        for sid, ps in E.pieces.items():
            tid = E.segments[sid]["track_id"]
            for s, e in ps:
                if c - window_frames <= e < c:
                    before.append((sid, tid, s, e))
                elif c <= s <= c + window_frames:
                    after.append((sid, tid, s, e))
        kb = {x: _key(E.at(x[1], x[2], x[3])) for x in before}
        ka = {x: _key(E.at(x[1], x[2], x[3])) for x in after}
        dup_b = {k for k in kb.values() if k and list(kb.values()).count(k) > 1}
        dup_a = {k for k in ka.values() if k and list(ka.values()).count(k) > 1}
        for xb, k in kb.items():
            if not k or k in dup_b or k in dup_a:
                continue
            for xa, k2 in ka.items():
                if k2 == k:
                    out.append({"cut_frame": c, "before": f"{xb[0]}@{xb[2]}-{xb[3]}",
                                "after": f"{xa[0]}@{xa[2]}-{xa[3]}", "key": k,
                                "status": "LINK_PROPOSED_NOT_APPLIED",
                                "reasons": ["SAME_DISTINCT_TEXT_ACROSS_CUT"]})
    return out


def identity_checks(decisions: Sequence[Dict[str, Any]], E: Evidence) -> List[Dict[str, Any]]:
    by_player: Dict[str, List[Tuple[str, str]]] = defaultdict(list)
    for d in decisions:
        pid = d.get("player_id")
        sid = d.get("track_segment_id")
        if not pid or sid not in E.segments:
            continue
        tid = E.segments[sid]["track_id"]
        for s, e in E.pieces.get(sid) or []:
            if e < d["frame_start"] or s > d["frame_end"]:
                continue
            k = _key(E.at(tid, max(s, d["frame_start"]), min(e, d["frame_end"])))
            if k:
                by_player[pid].append((d["identity_segment_id"], k))
    out = []
    for pid, items in sorted(by_player.items()):
        keys = sorted({k for _, k in items})
        if len(keys) > 1:
            out.append({"player_id": pid, "keys": keys,
                        "segments": sorted({i for i, _ in items}),
                        "status": "POSSIBLE_FALSE_MERGE",
                        "reasons": ["ONE_IDENTITY_TWO_DISTINCT_TEXTS"]})
    return out


def may_apply(cfg: Dict[str, Any], purpose: str) -> Tuple[bool, str]:
    """Whether cue proposals may change crossing outcomes in this run."""
    f = cfg["fusion"]
    if not f["apply_to_crossings"]:
        return False, "fusion.apply_to_crossings is off"
    if purpose == "benchmark":
        return True, "BENCHMARK_RUN_UNCALIBRATED"
    if not f.get("calibration_file"):
        return False, "no calibration record (human-labelled data) for the fusion"
    return True, "CALIBRATED"

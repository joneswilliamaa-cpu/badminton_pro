"""
Identity evaluation against HUMAN ground truth (src/identity_gt/eval_dataset.py). Pure metric
functions: every rate comes with its numerator, its denominator and - where n >= 1 - a 95 %
Wilson interval. Observations of one track are correlated, so the intervals are optimistic for
clustered data: the per-clip and per-track counts are reported beside them.

Labels: PLAYER_n is a person; UNKNOWN / OFF_COURT / TRANSITION are explicit non-answers and are
never scored as a person (an identity given there is counted separately).
"""
from __future__ import annotations

import bisect
import math
import re
from collections import Counter, defaultdict
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

PLAYER = re.compile(r"^PLAYER_\d+$")
CONTINUE, SWAP, UNDETERMINED = "CONTINUE", "SWAP", "UNDETERMINED"


def wilson(k: int, n: int, z: float = 1.96) -> Optional[List[float]]:
    if not n:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)]


def rate(k: int, n: int) -> Dict[str, Any]:
    return {"value": round(k / n, 4) if n else None, "k": k, "n": n, "ci95": wilson(k, n)}


class Labels:
    """track -> sorted identity segments of the frozen human ground truth."""

    def __init__(self, records: Sequence[Dict[str, Any]]):
        self.by_track: Dict[int, List[Tuple[int, int, str]]] = defaultdict(list)
        for r in records:
            self.by_track[int(r["track_id"])].append(
                (int(r["frame_start"]), int(r["frame_end"]), r["semantic_identity"]))
        self._starts = {}
        for t, v in self.by_track.items():
            v.sort()
            self._starts[t] = [a for a, _, _ in v]

    def at(self, track: int, frame: int) -> Optional[str]:
        v = self.by_track.get(int(track))
        if not v:
            return None
        i = bisect.bisect_right(self._starts[int(track)], frame) - 1
        if i >= 0 and v[i][0] <= frame <= v[i][1]:
            return v[i][2]
        return None

    def person(self, track: int, a: int, b: int, purity: float = 0.9) -> Optional[str]:
        c = Counter(lab for f in range(a, b + 1) for lab in [self.at(track, f)]
                    if lab and PLAYER.match(lab))
        if not c:
            return None
        p, n = c.most_common(1)[0]
        return p if n / sum(c.values()) >= purity else UNDETERMINED


def identity_metrics(labels: Labels, observations: Iterable[Tuple[int, int]],
                     assign: Callable[[int, int], Optional[str]], min_obs: int = 15
                     ) -> Dict[str, Any]:
    """Automatic precision, coverage / abstention, false merges and false splits."""
    labelled, on_non_person = [], 0
    for t, f in observations:
        lab = labels.at(t, f)
        pid = assign(t, f)
        if lab and PLAYER.match(lab):
            labelled.append((t, f, lab, pid))
        elif pid:
            on_non_person += 1
    got = [x for x in labelled if x[3]]
    pair = Counter((x[3], x[2]) for x in got)
    maj = {}
    for (pid, person), n in pair.items():
        if n > maj.get(pid, (None, -1))[1]:
            maj[pid] = (person, n)
    correct_maj = sum(n for (pid, person), n in pair.items() if maj[pid][0] == person)
    # one-to-one mapping (IDF1 style): greedy on co-occurrence counts
    used_p, used_q, one = set(), set(), {}
    for (pid, person), n in sorted(pair.items(), key=lambda kv: -kv[1]):
        if pid not in used_p and person not in used_q:
            one[pid] = person
            used_p.add(pid)
            used_q.add(person)
    matched = sum(n for (pid, person), n in pair.items() if one.get(pid) == person)
    persons_of = defaultdict(Counter)
    pids_of = defaultdict(Counter)
    for (pid, person), n in pair.items():
        persons_of[pid][person] += n
        pids_of[person][pid] += n
    merges = [{"player_id": p, "persons": {k: v for k, v in c.items() if v >= min_obs}}
              for p, c in sorted(persons_of.items())
              if sum(1 for v in c.values() if v >= min_obs) > 1]
    splits = [{"person": q, "player_ids": {k: v for k, v in c.items() if v >= min_obs}}
              for q, c in sorted(pids_of.items())
              if sum(1 for v in c.values() if v >= min_obs) > 1]
    return {"labelled_person_observations": len(labelled),
            "tracks": len({x[0] for x in labelled}),
            "coverage": rate(len(got), len(labelled)),
            "abstention": rate(len(labelled) - len(got), len(labelled)),
            "precision_majority": rate(correct_maj, len(got)),
            "precision_one_to_one": rate(matched, len(got)),
            "false_merges": merges, "false_splits": splits,
            "identities_on_unknown_or_non_player": on_non_person}


def crossing_truth(labels: Labels, ev: Dict[str, Any], window: int = 45) -> str:
    f0, f1 = (int(v) for v in ev["frames"])
    p = {}
    for X in ev["tracks"]:
        p[(X, "b")] = labels.person(int(X), f0 - window, f0 - 1)
        p[(X, "a")] = labels.person(int(X), f1 + 1, f1 + window)
    if any(v in (None, UNDETERMINED) for v in p.values()):
        return UNDETERMINED
    A, B = ev["tracks"]
    if p[(A, "b")] == p[(B, "b")]:
        return UNDETERMINED
    if p[(A, "b")] == p[(A, "a")] and p[(B, "b")] == p[(B, "a")]:
        return CONTINUE
    if p[(A, "b")] == p[(B, "a")] and p[(B, "b")] == p[(A, "a")]:
        return SWAP
    return UNDETERMINED


def crossing_metrics(labels: Labels, events: Sequence[Dict[str, Any]],
                     outcome_of: Callable[[Dict[str, Any]], Optional[str]]) -> Dict[str, Any]:
    """`outcome_of(ev)` -> CONTINUE / SWAP / None (abstained)."""
    rows = []
    for ev in events:
        rows.append((crossing_truth(labels, ev), outcome_of(ev), ev["event_id"]))
    det = [r for r in rows if r[0] != UNDETERMINED]
    dec = [r for r in det if r[1] in (CONTINUE, SWAP)]
    wrong = [r[2] for r in dec if r[0] != r[1]]
    return {"crossings": len(rows), "with_determined_truth": len(det),
            "truth": dict(Counter(r[0] for r in rows)),
            "decided": rate(len(dec), len(det)),
            "accuracy_of_decided": rate(len(dec) - len(wrong), len(dec)),
            "swaps_decided_correctly": sum(1 for r in dec if r[0] == SWAP and r[1] == SWAP),
            "wrong_examples": wrong[:10]}


def cut_link_metrics(labels: Labels, links: Sequence[Dict[str, Any]],
                     continuations: Sequence[Tuple[Tuple[int, int, int], Tuple[int, int, int]]]
                     ) -> Dict[str, Any]:
    """`links`: {"before": (track, a, b), "after": (track, a, b)} proposed or made across a
    cut; `continuations`: every (before, after) piece pair adjacent to a cut - the truth says
    which are the same person."""
    def same(x, y):
        a, b = labels.person(*x), labels.person(*y)
        return a not in (None, UNDETERMINED) and a == b
    truth = [c for c in continuations if same(*c)]
    ok = [l_ for l_ in links if same(tuple(l_["before"]), tuple(l_["after"]))]
    judged = [l_ for l_ in links if labels.person(*tuple(l_["before"])) not in
              (None, UNDETERMINED) and labels.person(*tuple(l_["after"])) not in
              (None, UNDETERMINED)]
    return {"links": len(links), "judged": len(judged), "precision": rate(len(ok), len(judged)),
            "true_continuations": len(truth),
            "coverage": rate(sum(1 for c in truth if any(
                tuple(l_["before"]) == c[0] and tuple(l_["after"]) == c[1] for l_ in ok)),
                len(truth))}


def _norm(cue: str, t: Optional[str]) -> Optional[str]:
    if not t:
        return None
    if cue == "jersey_number":
        return re.sub(r"[^0-9]", "", t).lstrip("0") or "0"
    return re.sub(r"[^A-Z]", "", t.upper())


def text_metrics(truth_obs: Sequence[Dict[str, Any]], reads: Sequence[Dict[str, Any]],
                 cue: str, strata: Optional[Dict[str, Callable[[Dict, Dict], str]]] = None
                 ) -> Dict[str, Any]:
    """Reading accuracy against human text truth, matched on (frame, track_id). Outcomes:
    EXACT, NORMALIZED (equal after normalisation), MISREAD, FALSE_READ (a value where the
    truth is not readable), ABSTAINED (no value on a readable text), CORRECT_ABSTENTION."""
    gcue = "printed_name" if cue == "player_name" else cue
    by = {(int(o["frame"]), int(o["track_id"])): o for o in truth_obs}
    out = Counter()
    per = defaultdict(Counter)
    for r in reads:
        if r.get("cue") != cue:
            continue
        o = by.get((int(r["frame"]), int(r["track_id"])))
        if o is None:
            continue
        t = o[gcue]
        val = r.get("value") if r.get("state") == "MEASURED" else None
        if t["state"] == "READABLE":
            if val is None:
                k = "ABSTAINED"
            elif val == t["text"]:
                k = "EXACT"
            elif _norm(cue, val) == _norm(cue, t["text"]):
                k = "NORMALIZED"
            else:
                k = "MISREAD"
        else:
            k = "FALSE_READ" if val is not None else "CORRECT_ABSTENTION"
        out[k] += 1
        for name, fn in (strata or {}).items():
            per[f"{name}={fn(r, o)}"][k] += 1
    read_readable = out["EXACT"] + out["NORMALIZED"] + out["MISREAD"]
    readable = read_readable + out["ABSTAINED"]
    not_readable = out["FALSE_READ"] + out["CORRECT_ABSTENTION"]
    return {"cue": cue, "outcomes": dict(out),
            "accuracy_when_read": rate(out["EXACT"] + out["NORMALIZED"], read_readable),
            "exact_when_read": rate(out["EXACT"], read_readable),
            "read_rate_on_readable": rate(read_readable, readable),
            "false_read_rate_on_unreadable": rate(out["FALSE_READ"], not_readable),
            "strata": {k: dict(v) for k, v in sorted(per.items())}}


def bin_of(value: Optional[float], edges: Sequence[float], unit: str = "") -> str:
    if value is None:
        return "unknown"
    lo = None
    for e in edges:
        if value < e:
            return f"<{e}{unit}" if lo is None else f"{lo}-{e}{unit}"
        lo = e
    return f">={edges[-1]}{unit}"

"""
Data-usage registry: which contact data has already been used, and for what.

WHY THIS EXISTS
    A frozen final test can be read exactly once. Development data can be read any number of
    times, but it can then never become a final test. Neither fact survives in anyone's
    memory, so it is written down, append-only, and a future evaluation plan refuses any unit
    that appears here (`eval_plan.check_dataset`).

USAGES
    DETECTOR_TRAINING      fitted, calibrated or tested the served detector
    CONSUMED_FINAL_TEST    read in a frozen one-time evaluation; never evaluable again
    DEVELOPMENT            read for debugging or diagnostics; never a final test
Entries are only ever appended. A unit may carry several usages.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Any, Dict, Iterable, List, Optional, Set

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REGISTRY = os.path.join(ROOT, "outputs", "contact_stroke", "data_usage_registry.jsonl")
USAGES = ("DETECTOR_TRAINING", "CONSUMED_FINAL_TEST", "DEVELOPMENT")


class UsageError(ValueError):
    pass


def unit_key(source: str, video_key: str, interval: Optional[Iterable[int]] = None) -> str:
    """A unit is a video (interval None) or a frame interval of one video."""
    iv = "" if interval is None else "%d-%d" % tuple(int(x) for x in interval)
    return f"{source}|{video_key}|{iv}"


def entries(path: str = REGISTRY) -> List[Dict[str, Any]]:
    if not os.path.exists(path):
        return []
    return [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]


def append(usage: str, units: Iterable[str], reason: str, evidence: str,
           path: str = REGISTRY) -> Dict[str, Any]:
    if usage not in USAGES:
        raise UsageError(f"usage {usage!r} not in {USAGES}")
    units = sorted(set(units))
    if not units:
        raise UsageError("an entry must name at least one unit")
    prev = entries(path)
    rec = {"seq": len(prev) + 1, "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "usage": usage,
           "units": units, "reason": reason, "evidence": evidence,
           "prev_sha256": (prev[-1]["entry_sha256"] if prev else None)}
    rec["entry_sha256"] = hashlib.sha256(json.dumps(rec, sort_keys=True).encode()).hexdigest()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(rec, sort_keys=True) + "\n")
    return rec


def verify_chain(path: str = REGISTRY) -> List[str]:
    problems, prev = [], None
    for i, e in enumerate(entries(path), start=1):
        body = {k: v for k, v in e.items() if k != "entry_sha256"}
        if e.get("seq") != i:
            problems.append(f"entry {i}: seq {e.get('seq')}")
        if e.get("prev_sha256") != prev:
            problems.append(f"entry {i}: broken link")
        if hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest() != \
                e.get("entry_sha256"):
            problems.append(f"entry {i}: content changed")
        prev = e.get("entry_sha256")
    return problems


def used(path: str = REGISTRY) -> Dict[str, Set[str]]:
    """unit -> usages. A video-level unit also covers every interval of that video."""
    out: Dict[str, Set[str]] = {}
    for e in entries(path):
        for u in e["units"]:
            out.setdefault(u, set()).add(e["usage"])
    return out


def _interval(iv: str):
    if not iv:
        return None
    a, b = iv.split("-")
    return int(a), int(b)


def usages_of(unit: str, table: Optional[Dict[str, Set[str]]] = None) -> Set[str]:
    """Every usage recorded for this unit, its whole video, or any OVERLAPPING interval."""
    table = used() if table is None else table
    source, video, iv = unit.split("|", 2)
    mine = _interval(iv)
    out: Set[str] = set()
    for key, uses in table.items():
        s, v, other = key.split("|", 2)
        if s != source or v != video:
            continue
        o = _interval(other)
        if o is None or mine is None or not (mine[1] < o[0] or o[1] < mine[0]):
            out |= uses
    return out

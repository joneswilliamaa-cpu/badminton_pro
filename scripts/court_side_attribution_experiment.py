"""
Court-side-aware hitter attribution experiment: DIAGNOSTIC_ONLY, read-only.

    python scripts/court_side_attribution_experiment.py [--out PATH] [--seeds N]
        default PATH: outputs/court_side_attribution/experiment.json

INPUTS: exactly those of scripts/upstream_evidence_audit.py
    the stored perception records of the 21 BFMD doubles DEVELOPMENT rallies (registered in
    the data-usage registry as DEVELOPMENT, read-only evidence diagnostics; a unit overlapping a
    consumed final test or detector training is refused; the records' video path is never
    read), their stored frame size, and the audit's stored output
    (outputs/upstream_evidence_audit/audit.json), which the reproduction step compares against.
    No video, no label, no model and no checkpoint is read.

STEPS
    1 reproduce  rebuild each rally's context, its label-free anchors (sharp observed shuttle
                 turns: NOT contacts) and the UNCHANGED doubles_attribution answer at each;
                 compare with the stored audit output anchor by anchor
    2 candidate  src/stroke_doubles/research_court_side_attribution.evaluate beside each
                 original answer; the original is kept verbatim
    3 compare    coverage, categories, outcomes, refusal reasons and match-level coverage,
                 original vs candidate; the gained cases listed with their evidence
    4 sensitivity (a) no court for any shot; (b) every validated court's corners jittered by
                 Gaussian noise of sigma px over seeded repetitions (a jittered quad that fails
                 the plan's own quad rules counts as no court); (c) the side margin swept;
                 (d) the court quality-flag rule switched off

Every output is DIAGNOSTIC_ONLY. Accuracy is NOT_EVALUATED: no eligible hitter ground truth
exists, and higher coverage is NOT evidence of higher accuracy.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import random
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import upstream_evidence_audit as UA                                        # noqa: E402

VERSION = "court_side_attribution_experiment/1"
LABEL = "DIAGNOSTIC_ONLY"
OUT = os.path.join(ROOT, "outputs", "court_side_attribution", "experiment.json")
STORED_AUDIT = os.path.join(ROOT, "outputs", "upstream_evidence_audit", "audit.json")
SIGMAS_PX = (2.0, 5.0, 10.0, 20.0)
MARGINS = (0.0, 0.05, 0.10, 0.15)
STATEMENT = ("Higher candidate coverage is not evidence of higher accuracy. No eligible hitter "
             "ground truth exists, so the accuracy of the original and of the candidate is "
             "NOT_EVALUATED. The anchors are shuttle-path turns, not contacts.")


# ------------------------------------------------------------------ one unit
class Unit:
    """One rally's rebuilt context, anchors and original answers (kept in memory)."""

    def __init__(self, unit: Dict[str, Any], records: Sequence[dict], fps: float):
        from src.contact_events.evaluation import tolerance_frames
        from src.stroke_doubles import pipeline as P
        self.unit = unit
        video = {"fps": fps, "width": unit["width"], "height": unit["height"],
                 "match_format": P.DOUBLES}
        self.pipe = P.DoublesStrokePipeline(config=dict(P.DEFAULTS), backend=None)
        self.ctx = self.pipe.build_context(records, video)
        self.anchors = UA.anchors(self.ctx.traj, tolerance_frames(fps))
        self.hits = [{"event_id": "anchor_%d" % a["frame"], "frame_index": a["frame"],
                      "contact_status": "TURN_ANCHOR", "side": None, "contact_time_s": None}
                     for a in self.anchors]
        self.base_courts = dict(self.ctx.courts)

    def run(self, cfg: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        from src.stroke_doubles import research_court_side_attribution as CS
        out = []
        for h in self.hits:
            original = self.pipe.attribute_hitter(h, self.ctx)
            out.append({"original_record": original,
                        "candidate": CS.evaluate(self.ctx, h, original, cfg)})
        return out

    def with_courts(self, courts: Dict[Any, Any]):
        self.ctx.courts = courts
        return self

    def restore(self):
        self.ctx.courts = dict(self.base_courts)
        return self


def jitter_courts(u: Unit, sigma: float, rng: random.Random) -> Dict[Any, Any]:
    """Every validated court's corners moved by N(0, sigma) px; a quad the plan's own rules
    reject (court_policy.revalidate) becomes no court."""
    from src.contact_events import court_policy as CP
    from src.stroke.court_frame import CourtFrame
    out = {}
    wh = tuple(u.ctx.plan["frame_wh"]) if u.ctx.plan.get("frame_wh") else (0.0, 0.0)
    for s in u.ctx.plan["shots"]:
        if s["shot_id"] not in u.base_courts or not s.get("quad"):
            continue
        q = [[x + rng.gauss(0.0, sigma), y + rng.gauss(0.0, sigma)] for x, y in s["quad"]]
        if not CP.revalidate(q, wh, u.ctx.video_id):
            out[s["shot_id"]] = CourtFrame(u.ctx.video_id, q, net=None,
                                           source=CP.PLAN_VERSION + "+jitter")
    return out


# ------------------------------------------------------------------ steps
def reproduce(units: Sequence[Unit], base: Dict[str, List[Dict[str, Any]]],
              stored_path: str = STORED_AUDIT) -> Dict[str, Any]:
    """The original answers rebuilt now vs the audit's stored ones, anchor by anchor."""
    if not os.path.isfile(stored_path):
        return {"status": "NO_STORED_AUDIT", "compared": 0}
    stored = {u["unit_id"]: u["anchors"] for u in
              json.load(open(stored_path, encoding="utf-8"))["per_unit"]}
    compared = mismatches = 0
    missing = []
    for u in units:
        uid = u.unit["unit_id"]
        if uid not in stored:
            missing.append(uid)
            continue
        old = [(a["frame"], a["attribution"], list(a["reasons"])) for a in stored[uid]]
        new = [(r["candidate"]["frame"], r["original_record"]["attribution"],
                list(r["original_record"]["unknown_reasons"])) for r in base[uid]]
        compared += len(new)
        mismatches += sum(1 for a, b in zip(old, new) if a != b) + abs(len(old) - len(new))
    return {"status": "ORIGINAL_REPRODUCED" if not mismatches and not missing and compared
            else "MISMATCH", "compared": compared, "mismatches": mismatches,
            "units_missing_from_stored_audit": missing,
            "stored_audit": UA._rel(stored_path)}


def gained_cases(units: Sequence[Unit], base) -> List[Dict[str, Any]]:
    out = []
    for u in units:
        for r in base[u.unit["unit_id"]]:
            c = r["candidate"]
            if not c["changed"]:
                continue
            pv = c["provenance"]
            out.append({
                "unit_id": u.unit["unit_id"], "match_ref": u.unit["match_ref"],
                "frame": c["frame"], "candidate_track": c["candidate"]["track_id"],
                "hitter_side": pv["hitter"]["side"],
                "hitter_court_y": [p["court_xy"][1] for p in pv["hitter"]["positions"]
                                   if p["court_xy"]],
                "partners": [{"track_id": p["track_id"], "side": p["side"],
                              "overlap_frames": p["overlap_frames"],
                              "court_y": [q["court_xy"][1] for q in p["positions"]
                                          if q["court_xy"]]} for p in pv["partners"]],
                "court_support_share": pv["court"]["support_share"],
                "original_uncertainty": c["original"]["uncertainty_status"],
                "nearest_reach_ratio": min((x["reach_ratio"] for x in
                                            r["original_record"]["evidence_refs"]
                                            ["players_considered"]
                                            if x["reach_ratio"] is not None), default=None),
                "margin_ratio": c["original"]["margin_ratio"]})
    return out


def by_match(units: Sequence[Unit], base) -> Dict[str, Any]:
    acc: Dict[str, List[int]] = collections.defaultdict(lambda: [0, 0, 0])
    for u in units:
        m = u.unit["match_ref"]
        for r in base[u.unit["unit_id"]]:
            acc[m][0] += int(r["candidate"]["original"]["attribution"] == "TRACK")
            acc[m][1] += int(r["candidate"]["candidate"]["attribution"] == "TRACK")
            acc[m][2] += 1
    return {m: {"anchors": n, "original": UA.ratio(o, n), "candidate": UA.ratio(c, n)}
            for m, (o, c, n) in sorted(acc.items())}


def _gained_keys(units, results) -> set:
    return {(u.unit["unit_id"], r["candidate"]["frame"]) for u in units
            for r in results[u.unit["unit_id"]] if r["candidate"]["changed"]}


def _originals(units, results) -> List[tuple]:
    return [(u.unit["unit_id"], r["candidate"]["frame"],
             r["original_record"]["attribution"],
             tuple(r["original_record"]["unknown_reasons"]))
            for u in units for r in results[u.unit["unit_id"]]]


def _coverage(units, results) -> Dict[str, Any]:
    o = sum(1 for u in units for r in results[u.unit["unit_id"]]
            if r["candidate"]["original"]["attribution"] == "TRACK")
    c = sum(1 for u in units for r in results[u.unit["unit_id"]]
            if r["candidate"]["candidate"]["attribution"] == "TRACK")
    n = sum(len(results[u.unit["unit_id"]]) for u in units)
    return {"original": o, "candidate": c, "n": n}


def sensitivity(units: Sequence[Unit], base, seeds: int = 20,
                sigmas: Sequence[float] = SIGMAS_PX,
                margins: Sequence[float] = MARGINS) -> Dict[str, Any]:
    base_gain = _gained_keys(units, base)
    base_orig = _originals(units, base)
    out: Dict[str, Any] = {"base_gained": len(base_gain)}
    # (a) no court anywhere
    res = {}
    for u in units:
        res[u.unit["unit_id"]] = u.with_courts({}).run()
        u.restore()
    changed = sum(1 for a, b in zip(_originals(units, res), base_orig) if a != b)
    out["no_court"] = {"gained": len(_gained_keys(units, res)),
                       "original_answers_unchanged": changed == 0,
                       "original_answers_changed": changed,
                       "coverage": _coverage(units, res),
                       "why_originals_change": "doubles_attribution's player window admits a "
                                               "track as plausible when it is flagged a player "
                                               "OR stands inside a validated court, so removing "
                                               "the court changes the players it considers"}
    # (b) jittered courts
    jit = {}
    for sigma in sigmas:
        gains, kept, extra, dropped_courts, orig_same = [], [], [], 0, True
        for s in range(seeds):
            rng = random.Random(1000003 * s + int(sigma * 1000))
            res = {}
            for u in units:
                courts = jitter_courts(u, sigma, rng)
                dropped_courts += len(u.base_courts) - len(courts)
                res[u.unit["unit_id"]] = u.with_courts(courts).run()
                u.restore()
            g = _gained_keys(units, res)
            gains.append(len(g))
            kept.append(len(g & base_gain))
            extra.append(len(g - base_gain))
            orig_same = orig_same and _originals(units, res) == base_orig
        jit[str(sigma)] = {"seeds": seeds, "gained_min": min(gains), "gained_max": max(gains),
                           "gained_mean": round(sum(gains) / len(gains), 3),
                           "base_gains_retained_mean": round(sum(kept) / len(kept), 3),
                           "new_gains_not_in_base_mean": round(sum(extra) / len(extra), 3),
                           "courts_rejected_after_jitter": dropped_courts,
                           "original_answers_unchanged": orig_same}
    out["court_jitter_px"] = jit
    # (c) side margin
    out["side_margin"] = {}
    for m in margins:
        res = {u.unit["unit_id"]: u.run({"side_margin": m}) for u in units}
        g = _gained_keys(units, res)
        out["side_margin"][str(m)] = {"gained": len(g), "base_gains_retained": len(
            g & base_gain), "new_gains_not_in_base": len(g - base_gain)}
    # (d) quality flags allowed
    res = {u.unit["unit_id"]: u.run({"reject_court_quality_flags": False}) for u in units}
    out["court_quality_flags_allowed"] = {"gained": len(_gained_keys(units, res))}
    return out


def run(out_path: str = OUT, seeds: int = 20, plan_path: str = UA.DEV_PLAN,
        dry_run_path: str = UA.DRY_RUN, perc: str = UA.PERC, used=None,
        stored_audit: str = STORED_AUDIT, sigmas: Sequence[float] = SIGMAS_PX,
        margins: Sequence[float] = MARGINS) -> Dict[str, Any]:
    from src.contact_events import doubles_attribution as DA
    from src.stroke_doubles import research_court_side_attribution as CS
    sel = UA.load_units(plan_path, dry_run_path, used)
    units = []
    for u in sel["units"]:
        g = UA.read_records(u["unit_id"], perc)
        units.append(Unit(u, g["records"], g["fps"]))
    base = {u.unit["unit_id"]: u.run() for u in units}
    records = [r["candidate"] for u in units for r in base[u.unit["unit_id"]]]
    doc = {
        "label": LABEL, "version": VERSION, "candidate_rule": CS.VERSION,
        "attribution_layer": DA.LAYER_VERSION,
        "attribution_config_fingerprint": DA.config_fingerprint(DA.DEFAULT_CONFIG),
        "statement": STATEMENT, "accuracy": "NOT_EVALUATED",
        "labels_used": False, "models_loaded": False, "videos_opened": False,
        "anchors_are_contacts": False,
        "refused_units": sel["refused"],
        "reproduction": reproduce(units, base, stored_audit),
        "summary": CS.summarise(records),
        "by_match": by_match(units, base),
        "gained_cases": gained_cases(units, base),
        "sensitivity": sensitivity(units, base, seeds, sigmas, margins),
        "records": records,
    }
    if out_path:
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, indent=1)
            fh.write("\n")
    return doc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--seeds", type=int, default=20)
    a = ap.parse_args(argv)
    doc = run(a.out, a.seeds)
    s = doc["summary"]
    print("reproduction:", doc["reproduction"]["status"], doc["reproduction"]["compared"])
    print("coverage original %s -> candidate %s; gained %d (%s)" % (
        s["original_coverage"], s["candidate_coverage"], s["gained"], LABEL))
    print("written", a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

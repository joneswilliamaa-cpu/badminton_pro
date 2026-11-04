"""
The hitter and landing layers against KNOWN answers, on generated rallies only.

    python -X utf8 scripts/trajectory_layers_evaluation.py [out.json]

WHAT THIS IS NOT: production accuracy. Every rally comes from src/contact_events/synthetic_rally.py
and the contacts are given, so the figures show how the rules behave, how often they abstain and
whether they ever name a wrong answer under controlled noise. They say nothing about real footage.
Real doubles accuracy needs footage the rights gate clears for `evaluation` and a separately
annotated set; neither exists (reports/COURTSIDE_PRODUCTION_INTEGRATION.md). Stroke classification
is not scored here: no classifier that supports doubles exists to score.

No video, stored analysis, dataset or model is read. Writes only the one output file.
"""
from __future__ import annotations

import collections
import copy
import json
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.contact_events import hitter_attribution as HA                    # noqa: E402
from src.contact_events import landing_estimate as LE                      # noqa: E402
from src.contact_events import production_layers as PL                     # noqa: E402
from src.contact_events import synthetic_rally as SR                       # noqa: E402
from src.eval import trajectory_scoring as TS                              # noqa: E402

GEOM = {"width": 1280, "height": 720, "status": "VALID", "source": "SYNTHETIC_DECLARED"}
SEEDS = 40
OUT = os.path.join(ROOT, "outputs", "trajectory_layers", "evaluation_synthetic.json")
COLLAPSED = [[1040.0, 650.0], [1042.0, 651.0], [440.0, -30.0], [840.0, 200.0]]

# contacts end on the far player so the flight lands on the near half, and the other way round
SINGLES = (((12, 2), (36, 1), (60, 2), (84, 1)), ((12, 2), (36, 1), (60, 2)))
DOUBLES = (((12, 2), (36, 1), (60, 4), (84, 3)), ((12, 4), (36, 3), (60, 2)))


def _noisy(world, rng, px):
    """Detection noise on the shuttle's image position, frame by frame."""
    w = copy.deepcopy(world)
    if px:
        for rec in w["records"]:
            sh = rec.get("shuttle")
            if isinstance(sh, dict) and sh.get("bbox"):
                dx, dy = rng.uniform(-px, px), rng.uniform(-px, px)
                b = sh["bbox"]
                sh["bbox"] = [b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy]
    return w


def _landing(rng, contacts, doubles):
    """A floor point on the half opposite the last hitter: mostly inside, some near or over a line."""
    far_hit = SR.side_of_track(contacts[-1][1]) == "top"
    y0, y1 = (7.4, 12.4) if far_hit else (1.0, 6.0)
    kind = rng.random()
    if kind < 0.7:
        x = rng.uniform(1.0, 5.1)
    elif kind < 0.85:
        x = rng.choice([0.46, 5.64]) if not doubles else rng.choice([0.0, 6.10])
        x += rng.uniform(-0.15, 0.15)
    else:
        x = rng.choice([-0.5, 6.6])
    return (round(x, 3), round(rng.uniform(y0, y1), 3))


def _scenarios(rng, doubles):
    """(name, rally kwargs). Each removes or moves evidence in one way."""
    contacts = list(DOUBLES if doubles else SINGLES)
    c = rng.choice(contacts)
    last = c[-1][0]
    land = _landing(rng, c, doubles)
    base = {"contacts": c, "doubles": doubles, "landing_m": land}
    hitter = c[-2][1]
    hit_f = c[-2][0]
    yield "clean", base, 0.0
    yield "noise_1px", base, 1.0
    yield "noise_3px", base, 3.0
    yield "noise_6px", base, 6.0
    yield "missing_pose_all", {**base, "pose": False}, 0.0
    yield "hidden_hitter_wrist", {**base, "hidden_wrist_tracks": (hitter,)}, 0.0
    yield "occluded_hitter", {**base, "absent": {hitter: (hit_f - 3, hit_f + 3)}}, 0.0
    yield "shuttle_gap_at_contact", {**base, "shuttle_gaps": [(hit_f - 2, hit_f + 2)]}, 0.0
    yield "shuttle_occluded_on_landing", {**base, "shuttle_gaps": [(last + 18, last + 40)]}, 0.0
    yield "shuttle_leaves_frame", {**base, "landing_m": None, "leave_frame": True}, 0.0
    yield "camera_cut_in_flight", {**base, "cut_at": last + 12}, 0.0
    yield "court_rotated", {**base, "record_quad": SR.ROTATED_QUAD}, 0.0
    yield "court_mirrored", {**base, "record_quad": SR.MIRRORED_QUAD}, 0.0
    yield "first_court_rotated", {**base, "first_valid_frame": 3,
                                  "first_valid_quad": SR.ROTATED_QUAD}, 0.0
    yield "first_court_collapsed", {**base, "first_valid_frame": 3,
                                    "first_valid_quad": COLLAPSED}, 0.0
    yield "court_displaced", {**base, "record_quad": [[x, y + rng.choice([-80.0, 80.0])]
                                                      for x, y in SR.SOUND_QUAD]}, 0.0


def _run(world, discipline):
    events = [{"frame": k["frame"], "side": k["side"]} for k in world["contacts"]]
    result = {"contact": {"events": events}, "rally": {"rallies": []},
              "discipline": {"state": discipline}}
    ctx = PL.Context(world["records"], SR.analysis(world), result, None, GEOM)
    return HA.layer(ctx), LE.layer(ctx, result)


def evaluate(seeds=SEEDS):
    by = collections.defaultdict(lambda: {"hitter": [], "landing": []})
    reasons = collections.defaultdict(collections.Counter)
    failures = []
    for seed in range(seeds):
        rng = random.Random(seed)
        for doubles in (False, True):
            discipline = "DOUBLES" if doubles else "SINGLES"
            for name, kw, noise in _scenarios(rng, doubles):
                w = _noisy(SR.rally(**kw), rng, noise)
                truth = {k["frame"]: k["track"] for k in w["contacts"]}
                att, land = _run(w, discipline)
                group = (name, discipline)
                for r in att["records"]:
                    by[group]["hitter"].append({"truth": truth[r["frame"]], "pred": r["track_id"]})
                    for why in r["reasons"]:
                        reasons["hitter"][why] += 1
                    if r["track_id"] is not None and r["track_id"] != truth[r["frame"]]:
                        failures.append({"layer": "hitter", "scenario": name, "seed": seed,
                                         "discipline": discipline, "frame": r["frame"],
                                         "truth": truth[r["frame"]], "pred": r["track_id"]})
                for r in land["records"]:
                    if r["status"] == LE.NOT_APPLICABLE:
                        continue
                    t = w.get("landing")
                    tm = t["court_m"] if t else None
                    tc = (LE.line_call(tm, 0.0, discipline)["call"]
                          if tm is not None else None)
                    pc = (r.get("line_call") or {}).get("call")
                    by[group]["landing"].append({"truth_m": tm, "pred_m": r.get("court_xy_m"),
                                                 "uncertainty_m": r.get("uncertainty_m"),
                                                 "truth_call": tc, "pred_call": pc})
                    for why in r["reasons"]:
                        reasons["landing"][why] += 1
                    if tc in ("IN", "OUT") and pc in ("IN", "OUT") and pc != tc:
                        failures.append({"layer": "line_call", "scenario": name, "seed": seed,
                                         "discipline": discipline, "truth_m": tm, "truth": tc,
                                         "pred_m": r.get("court_xy_m"), "pred": pc,
                                         "uncertainty_m": r.get("uncertainty_m")})
    per_scenario = {}
    all_h, all_l = [], []
    for (name, discipline), rows in sorted(by.items()):
        per_scenario["%s/%s" % (name, discipline)] = {
            "hitter": TS.hitter_metrics(rows["hitter"]),
            "landing": TS.landing_metrics(rows["landing"])}
        all_h += rows["hitter"]
        all_l += rows["landing"]
    return TS.report(
        TS.EVIDENCE_SYNTHETIC, generator=SR.GENERATOR_VERSION, seeds=seeds,
        contacts_given="the contact frames and detector sides are the known ones",
        stroke="NOT_SCORED: no classifier supporting doubles exists",
        overall={"hitter": TS.hitter_metrics(all_h), "landing": TS.landing_metrics(all_l)},
        per_scenario=per_scenario,
        reasons={k: dict(v.most_common()) for k, v in reasons.items()},
        wrong_answers=failures[:50], wrong_answer_count=len(failures))


def main(argv) -> int:
    out = argv[0] if argv else OUT
    doc = evaluate()
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1)
        fh.write("\n")
    print(json.dumps({k: doc[k] for k in ("evidence_class", "production_accuracy", "overall",
                                          "wrong_answer_count")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

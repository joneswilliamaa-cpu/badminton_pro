"""
Tests for the pre-registered ablation analysis (src/eval/ablation_analysis.py).

    .venv313\\Scripts\\python.exe -X utf8 tests/test_ablation_analysis.py

Synthetic predictions only: no model, checkpoint or video is involved. Expected values are either
exact properties (identical predictions -> zero degradation) or recomputed here independently
from the definitions, never copied from the implementation.
"""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import numpy as np                                                          # noqa: E402

from src.eval import ablation_analysis as AA                     # noqa: E402

_PASSED, _FAILED = [], []
ORDER = ["clear", "drop", "lift", "smash"]
DECLARED = ["clear", "drop", "smash"]
REGISTERED = {"min_matches": 3, "min_events_per_reported_class": 30,
              "max_macro_f1_degradation": 0.05, "max_per_class_f1_loss": 0.10,
              "bootstrap_replicates": 400, "seed": 20261026}


def settings(policy="BLOCK", **over):
    return {**REGISTERED, "low_support_policy": policy, **over}


def world(spec):
    """spec: {match: [(label, pred_A, pred_B, count), ...]} -> (condition A, condition B)."""
    ids, mids, lab, pa, pb = [], [], [], [], []
    for m in sorted(spec):
        for (l, a, b, n) in spec[m]:
            for _ in range(n):
                ids.append("%s_e%04d" % (m, len(ids)))
                mids.append(m)
                lab.append(l)
                pa.append(a)
                pb.append(b)
    a = {"event_ids": ids, "match_ids": mids, "labels": lab, "predictions": pa,
         "class_order": list(ORDER)}
    b = {**a, "event_ids": list(ids), "match_ids": list(mids), "labels": list(lab),
         "predictions": pb}
    return a, b


def run(spec, **kw):
    a, b = world(spec)
    return AA.analyse(a, b, class_order=ORDER, declared_classes=kw.pop("declared", DECLARED),
                      settings=kw.pop("settings", settings()))


def balanced(n=12, wrong_b=0, wrong_a=0, matches=("m1", "m2", "m3")):
    """Each match: n events per declared class, of which `wrong_a` / `wrong_b` are predicted as
    lift under condition A / B (the same events when both are set: wrong_a == wrong_b)."""
    out = {}
    for m in matches:
        rows = []
        for c in DECLARED:
            w = max(wrong_a, wrong_b)
            rows.append((c, c, c, n - w))
            if w:
                rows.append((c, "lift" if wrong_a else c, "lift" if wrong_b else c, w))
        out[m] = rows
    return out


def f1(tp, fp, fn):
    return 2 * tp / (2 * tp + fp + fn)


# ==================================================================== tests
def test_01_perfect_predictions_in_both_conditions():
    r = run(balanced())
    assert r["status"] == AA.MEETS, r.get("reasons")
    assert r["point_estimates"]["macro_f1_A"] == 1.0 == r["point_estimates"]["macro_f1_B"]
    assert r["point_estimates"]["degradation"] == 0.0 and r["interval_95"]["degradation"] == [0.0, 0.0]
    assert r["reported_classes"] == DECLARED and r["sample"]["matches"] == 3


def test_02_identical_imperfect_predictions_give_exactly_zero_degradation():
    r = run(balanced(wrong_a=3, wrong_b=3))
    assert r["point_estimates"]["macro_f1_A"] == r["point_estimates"]["macro_f1_B"] < 1.0
    assert r["point_estimates"]["degradation"] == 0.0 and r["point_estimates"]["predictions_changed"] == 0
    assert r["interval_95"]["degradation"] == [0.0, 0.0] and r["status"] == AA.MEETS
    # per-class F1 recomputed by hand: 36 support, 27 correct, 9 to lift (no false positives)
    assert abs(r["per_class"]["clear"]["A"]["f1"] - f1(27, 0, 9)) < 1e-12
    assert r["per_class"]["lift"]["A"]["f1"] is None            # no lift ground truth: undefined
    assert r["per_class"]["lift"]["A"]["precision"] == 0.0 and r["per_class"]["lift"]["reported"] is False


def test_03_ablation_worse_than_baseline():
    r = run(balanced(wrong_b=6))
    exp_b = f1(36 - 18, 0, 18)                       # 6 per class per match -> 18 wrong of 36
    assert abs(r["point_estimates"]["macro_f1_B"] - exp_b) < 1e-12
    assert abs(r["point_estimates"]["degradation"] - (1.0 - exp_b)) < 1e-12
    assert r["point_estimates"]["change"] == -r["point_estimates"]["degradation"]
    assert r["status"] == AA.FAILS and "MACRO_F1_DEGRADATION_UPPER_BOUND_ABOVE_LIMIT" in r["reasons"]
    # confusion matrices in class order: rows truth, columns prediction
    cm = r["confusion_matrix_B"]
    assert cm[ORDER.index("clear")][ORDER.index("lift")] == 18 and cm[ORDER.index("clear")][0] == 18
    assert sum(map(sum, r["confusion_matrix_A"])) == r["sample"]["events"] == 108


def test_04_ablation_better_than_baseline():
    r = run(balanced(wrong_a=6))
    assert r["point_estimates"]["degradation"] < 0 < r["point_estimates"]["change"]
    assert all(r["per_class"][c]["loss"] < 0 for c in DECLARED)
    assert r["status"] == AA.MEETS and r["interval_95"]["degradation"][1] <= 0.05


def test_05_zero_predictions_and_zero_support_are_undefined_never_zero_or_one():
    spec = {m: [("clear", "clear", "drop", 12), ("drop", "drop", "drop", 12),
                ("smash", "smash", "smash", 12)] for m in ("m1", "m2", "m3")}
    r = run(spec)
    b = r["per_class"]["clear"]["B"]
    assert b["tp"] == 0 and b["precision"] is None and b["f1"] == 0.0 and b["recall"] == 0.0
    assert r["per_class"]["lift"]["A"]["f1"] is None and r["per_class"]["lift"]["A"]["support"] == 0
    assert r["status"] == AA.FAILS and "CLASS_F1_LOSS_ABOVE_LIMIT:clear" in r["reasons"]


def test_06_fewer_than_three_matches_is_blocked():
    r = run(balanced(n=20, matches=("m1", "m2")))
    assert r["status"] == AA.BLOCKED and any(x.startswith("FEWER_THAN_3_MATCHES") for x in r["reasons"])
    assert "interval_95" not in r and "point_estimates" not in r


def test_07_fewer_than_thirty_events_for_a_declared_class():
    spec = balanced()
    for m in spec:
        spec[m] = [t for t in spec[m] if t[0] != "smash"] + [("smash", "smash", "smash", 5)]
    r = run(spec)                                                       # BLOCK policy
    assert r["status"] == AA.BLOCKED and "CLASS_BELOW_30_EVENTS:smash:15" in r["reasons"]
    r2 = run(spec, settings=settings("LIST_NOT_SCORE"))
    assert r2["status"] == AA.MEETS and r2["reported_classes"] == ["clear", "drop"]
    assert r2["listed_not_scored"] == [{"class": "smash", "support": 15}]
    tiny = {m: [(c, c, c, 3) for c in DECLARED] for m in ("m1", "m2", "m3")}
    r3 = run(tiny, settings=settings("LIST_NOT_SCORE"))
    assert r3["status"] == AA.BLOCKED and "NO_DECLARED_CLASS_REACHES_30_EVENTS" in r3["reasons"]


def test_08_duplicated_or_mismatched_event_identifiers_are_invalid():
    a, b = world(balanced())
    dup = {**a, "event_ids": [a["event_ids"][0]] + a["event_ids"][1:-1] + [a["event_ids"][0]]}
    r = AA.analyse(dup, {**b, "event_ids": dup["event_ids"]}, class_order=ORDER,
                   declared_classes=DECLARED, settings=settings())
    assert r["status"] == AA.INVALID and "DUPLICATE_EVENT_IDS:A" in r["reasons"]
    swapped = {**b, "event_ids": list(reversed(b["event_ids"]))}
    r = AA.analyse(a, swapped, class_order=ORDER, declared_classes=DECLARED, settings=settings())
    assert r["status"] == AA.INVALID and "PAIRING_MISMATCH:event_ids" in r["reasons"]


def test_09_mismatched_truth_class_order_lengths_and_missing_settings_are_invalid():
    a, b = world(balanced())
    lab = list(b["labels"])
    lab[0] = "drop" if lab[0] != "drop" else "clear"
    cases = [({**b, "labels": lab}, ORDER, settings(), "PAIRING_MISMATCH:labels"),
             ({**b, "class_order": list(reversed(ORDER))}, ORDER, settings(), "CLASS_ORDER_MISMATCH:B"),
             ({**b, "predictions": b["predictions"][:-1]}, ORDER, settings(), "LENGTH_MISMATCH:B:predictions"),
             ({**b, "predictions": ["push"] + b["predictions"][1:]}, ORDER, settings(),
              "PREDICTION_MISSING_OR_OUTSIDE_CLASS_ORDER:B"),
             (b, ORDER, {**settings(), "low_support_policy": None}, "SETTING_MISSING:low_support_policy"),
             (b, ORDER, settings("WHATEVER"), "LOW_SUPPORT_POLICY_UNKNOWN")]
    for bb, order, st, code in cases:
        r = AA.analyse(a, bb, class_order=order, declared_classes=DECLARED, settings=st)
        assert r["status"] == AA.INVALID and code in r["reasons"], (code, r["reasons"])
    missing = {**a, "labels": [None] + a["labels"][1:]}
    r = AA.analyse(missing, {**b, "labels": missing["labels"]}, class_order=ORDER,
                   declared_classes=DECLARED, settings=settings())
    assert r["status"] == AA.INVALID and "LABEL_MISSING_OR_OUTSIDE_CLASS_ORDER:A" in r["reasons"]


def _hetero():
    """Matches disagree strongly: blanking hurts m1, helps m2, changes nothing in m3 and m4."""
    out = {}
    for m, (wa, wb) in {"m1": (0, 8), "m2": (8, 0), "m3": (2, 2), "m4": (4, 4)}.items():
        out[m] = sum(([(c, c, c, 12 - max(wa, wb))] +
                      ([(c, "lift" if wa else c, "lift" if wb else c, max(wa, wb))]
                       if max(wa, wb) else []) for c in DECLARED), [])
    return out


def _macro_deg(labels, pa, pb):
    def macro(pred):
        vals = []
        for c in DECLARED:
            tp = sum(1 for t, p in zip(labels, pred) if t == c and p == c)
            fp = sum(1 for t, p in zip(labels, pred) if t != c and p == c)
            fn = sum(1 for t, p in zip(labels, pred) if t == c and p != c)
            if tp + fn == 0:
                return None
            vals.append(f1(tp, fp, fn))
        return sum(vals) / len(vals)
    ma, mb = macro(pa), macro(pb)
    return None if None in (ma, mb) else ma - mb


def test_10_the_bootstrap_resamples_whole_matches_preserving_the_pairing():
    spec = _hetero()
    a, b = world(spec)
    st = settings(bootstrap_replicates=300)
    r = AA.analyse(a, b, class_order=ORDER, declared_classes=DECLARED, settings=st)
    assert r["status"] in (AA.MEETS, AA.FAILS) and r["bootstrap"]["undefined_replicates"] == 0
    # recompute every replicate here from WHOLE matches (events copied as often as drawn)
    matches = sorted(set(a["match_ids"]))
    draws = AA.match_bootstrap(len(matches), st["bootstrap_replicates"], st["seed"])
    assert draws.shape == (300, len(matches))
    degs = []
    for row in draws:
        sel = [i for mi in row for i, m in enumerate(a["match_ids"]) if m == matches[mi]]
        degs.append(_macro_deg([a["labels"][i] for i in sel], [a["predictions"][i] for i in sel],
                               [b["predictions"][i] for i in sel]))
    lo, hi = np.percentile(np.asarray(degs), [2.5, 97.5], method="linear")
    assert r["interval_95"]["degradation"] == [round(lo, 12), round(hi, 12)]
    # an EVENT-level bootstrap (the forbidden shortcut) gives a clearly different, narrower interval
    rng = np.random.default_rng(st["seed"])
    n = len(a["labels"])
    ev = []
    for _ in range(300):
        sel = rng.integers(0, n, size=n)
        ev.append(_macro_deg([a["labels"][i] for i in sel], [a["predictions"][i] for i in sel],
                             [b["predictions"][i] for i in sel]))
    elo, ehi = np.percentile(np.asarray([x for x in ev if x is not None]), [2.5, 97.5])
    assert (hi - lo) > 1.5 * (ehi - elo), ((lo, hi), (elo, ehi))


def test_11_reproducible_with_the_same_seed():
    r1, r2 = run(_hetero()), run(_hetero())
    assert json.dumps(r1, sort_keys=True) == json.dumps(r2, sort_keys=True)
    r3 = run(_hetero(), settings=settings(seed=7))
    assert r3["interval_95"] != r1["interval_95"] and r3["bootstrap"]["seed"] == 7


def test_12_a_small_degradation_passes_the_macro_limit():
    # one extra error per class in every match under B: degradation about 0.04
    r = run(balanced(n=12, wrong_b=1))
    assert 0 < r["point_estimates"]["degradation"] < 0.05
    assert r["interval_95"]["degradation"][1] <= 0.05 and r["status"] == AA.MEETS, r["interval_95"]


def test_13_a_larger_degradation_fails_the_macro_limit():
    r = run(balanced(n=12, wrong_b=2))
    assert r["interval_95"]["degradation"][1] > 0.05
    assert r["status"] == AA.FAILS and "MACRO_F1_DEGRADATION_UPPER_BOUND_ABOVE_LIMIT" in r["reasons"]


def test_14_one_class_losing_more_than_ten_points_fails_even_when_the_macro_limit_holds():
    spec = {}
    for m in ("m1", "m2", "m3"):
        spec[m] = [("clear", "clear", "clear", 40), ("drop", "drop", "drop", 40),
                   ("smash", "smash", "smash", 31), ("smash", "smash", "lift", 9)]
    r = run(spec)
    loss = r["per_class"]["smash"]["loss"]                 # 27 of 120 smash events lost under B
    assert abs(loss - (1.0 - f1(93, 0, 27))) < 1e-12 and loss > 0.10
    assert r["interval_95"]["degradation"][1] <= 0.05      # the macro limit alone would pass
    assert r["status"] == AA.FAILS and "CLASS_F1_LOSS_ABOVE_LIMIT:smash" in r["reasons"]
    assert "MACRO_F1_DEGRADATION_UPPER_BOUND_ABOVE_LIMIT" not in r["reasons"]


def test_15_replicates_missing_a_reported_class_make_the_result_inconclusive():
    spec = {"m1": [("clear", "clear", "clear", 30), ("drop", "drop", "drop", 30),
                   ("smash", "smash", "smash", 30)],
            "m2": [("clear", "clear", "clear", 30), ("drop", "drop", "drop", 30)],
            "m3": [("clear", "clear", "clear", 30), ("drop", "drop", "drop", 30)]}
    r = run(spec)                         # smash exists only in m1: some replicates lack it
    assert r["status"] == AA.INCONCLUSIVE and r["bootstrap"]["undefined_replicates"] > 0
    assert "interval_95" not in r


def test_16_the_registered_configuration_supplies_every_value_except_the_open_policy():
    path = os.path.join(ROOT, "outputs", "stroke_classification", "proposals",
                        "loader_hardening_20261026", "ablation_config.proposed.json")
    if not os.path.isfile(path):
        return
    cfg = json.load(open(path, encoding="utf-8"))
    st = AA.settings_from_config(cfg, None)
    assert {k: st[k] for k in REGISTERED} == {**REGISTERED, "bootstrap_replicates": 2000}
    assert st["low_support_policy"] is None
    r = run(balanced(), settings=st)
    assert r["status"] == AA.INVALID and r["reasons"] == ["SETTING_MISSING:low_support_policy"]


def test_17_no_model_checkpoint_video_or_file_is_touched():
    opened, armed = [], [True]

    def hook(event, args):
        if armed[0] and event == "open" and args and isinstance(args[0], (str, bytes, os.PathLike)):
            opened.append(os.fsdecode(args[0]))
    sys.addaudithook(hook)
    try:
        r = run(_hetero())
    finally:
        armed[0] = False
    assert r["status"] in (AA.MEETS, AA.FAILS)
    assert not [p for p in opened if not p.endswith((".py", ".pyc", ".pyd", ".dll"))
                and "__pycache__" not in p], opened[:5]
    src = open(AA.__file__, encoding="utf-8").read().split('"""', 2)[2]
    for banned in ("import torch", "open(", "torch.load", "cv2", "import av", "subprocess"):
        assert banned not in src, banned


def test_18_the_upper_end_of_the_interval_decides_not_the_point_or_the_lower_end():
    # three unaffected matches and one where blanking costs 2 events per class: a small point
    # degradation whose interval straddles the limit - the registered rule (upper end) fails it
    spec = {m: [(c, c, c, 12) for c in DECLARED] for m in ("m1", "m2", "m3")}
    spec["m4"] = sum(([(c, c, c, 10), (c, c, "lift", 2)] for c in DECLARED), [])
    r = run(spec)
    lo, hi = r["interval_95"]["degradation"]
    assert r["point_estimates"]["degradation"] < 0.05 and lo <= 0.05 < hi, (lo, hi)
    assert r["status"] == AA.FAILS and r["reasons"] == ["MACRO_F1_DEGRADATION_UPPER_BOUND_ABOVE_LIMIT"]


# ==================================================================== runner
def _all():
    return sorted((k, v) for k, v in globals().items() if k.startswith("test_") and callable(v))


if __name__ == "__main__":
    for name, fn in _all():
        try:
            fn()
            _PASSED.append(name)
            print(f"  PASS {name}")
        except Exception as exc:                                          # noqa: BLE001
            _FAILED.append(name)
            print(f"  FAIL {name}: {type(exc).__name__}: {exc}")
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    raise SystemExit(1 if _FAILED else 0)

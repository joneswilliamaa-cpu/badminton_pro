"""
Train the 9-class temporal stroke classifier — or refuse, with the reason.

    python scripts/train_temporal_stroke_classifier.py            # check gates only
    python scripts/train_temporal_stroke_classifier.py --train    # train if gates pass

WHAT THIS REFUSES
    Training on anything that fails the dataset contract. `--train` does not override a gate;
    it only says "go ahead if they pass". With 0 eligible samples the run stops before the
    model is even built, and reports which clause every row failed.

WHY THERE IS NO --force
    A flag that trains on ineligible data would produce a checkpoint indistinguishable from a
    legitimate one. The blocked sources are licence-blocked footage and unapproved
    annotations; a model trained on them cannot be un-trained.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_temporal import classifier as CL                        # noqa: E402
from src.stroke_temporal import dataset as DS                           # noqa: E402
from src.stroke_temporal import labels as LB                            # noqa: E402
from src.stroke_temporal import modalities as MO                        # noqa: E402

CONFIG = os.path.join(ROOT, "config", "temporal_stroke_classifier.json")
OUT_DIR = os.path.join(ROOT, "outputs", "stroke_temporal")


def config():
    with io.open(CONFIG, encoding="utf-8") as fh:
        return json.load(fh)


def gates(report):
    """Every precondition for training, each independently reported."""
    el = report["eligibility"]
    sp = report["split"]
    return {
        "approved_annotations_exist": (el["eligible_count"] > 0,
                                       "%d eligible sample(s)" % el["eligible_count"]),
        "all_nine_classes_represented": (
            el["all_nine_represented"],
            "classes with zero: %s" % (el["classes_with_zero"] or "none")),
        "match_disjoint_split_exists": (sp["possible"],
                                        sp.get("reason") or "%d matches"
                                        % sp.get("match_count", 0)),
        "no_temporal_leakage": (sp.get("no_leakage", False),
                                json.dumps(sp.get("leakage", {}))[:80]),
        "rights_verified_on_every_sample": (
            el["eligible_count"] > 0 and not any(
                "rights_status" in k for k in el["refusal_reasons"]),
            "; ".join(k for k in el["refusal_reasons"] if "rights" in k) or "n/a"),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--train", action="store_true",
                    help="proceed with training if every gate passes")
    ap.add_argument("--arch", default=None)
    ap.add_argument("--modalities", default=None,
                    help="comma-separated subset, for an ablation arm")
    args = ap.parse_args()

    cfg = config()
    report = DS.report()
    g = gates(report)

    print("=" * 78)
    print("TEMPORAL STROKE CLASSIFIER - TRAINING GATES")
    print("=" * 78)
    for name, (ok, note) in g.items():
        print("%-8s %-40s %s" % ("PASS" if ok else "BLOCKED", name, note[:60]))
    all_pass = all(ok for ok, _n in g.values())
    print()
    print("training_possible:", all_pass)

    mods = args.modalities.split(",") if args.modalities else None
    clf = CL.TemporalStrokeClassifier(arch=args.arch or cfg["architecture"]["arch"],
                                      modalities=mods)
    d = clf.describe()
    print()
    print("model that WOULD be trained:")
    print("   arch            :", d["arch"], "(from %s)" % d["architecture_source"])
    print("   classes         :", d["n_classes"], "->", ", ".join(d["classes"]))
    print("   window x feats  :", "%d x %d" % (d["window"], d["n_features"]))
    print("   modalities      :", ", ".join(d["modalities_used"]))
    print("   active columns  :", d["active_column_count"])
    print("   loss            :", cfg["training"]["loss"],
          "(gamma=%s)" % cfg["training"]["focal_gamma"])
    print("   seed            :", cfg["training"]["seed"],
          "deterministic=%s" % cfg["training"]["deterministic"])
    print("   vram budget     :", cfg["training"]["vram_budget_mb"], "MB")

    result = {
        "config_version": cfg["config_version"],
        "gates": {k: {"pass": ok, "note": n} for k, (ok, n) in g.items()},
        "training_possible": all_pass,
        "training_started": False,
        "model_plan": d,
        "dataset": report,
        "ablation_arms": MO.ablation_arms(),
    }

    if not all_pass:
        result["status"] = "BLOCKED_DATASET_CONTRACT"
        result["blocked_reason"] = report["training_blocked_because"]
        print()
        print("STATUS: BLOCKED_DATASET_CONTRACT")
        print("reason:", report["training_blocked_because"])
        print()
        print("refusal reasons across every row read:")
        for reason, n in sorted(report["eligibility"]["refusal_reasons"].items(),
                                key=lambda kv: -kv[1])[:10]:
            print("   %-56s %5d" % (reason[:56], n))
        if not report["eligibility"]["refusal_reasons"]:
            print("   (no rows were read at all: the annotation workflow has produced "
                  "nothing yet)")
        print()
        print("No checkpoint was written. There is no --force: a model trained on "
              "ineligible data\ncannot be distinguished afterwards from one trained "
              "properly.")
    elif not args.train:
        result["status"] = "GATES_PASS_TRAINING_NOT_REQUESTED"
        print()
        print("STATUS: gates pass. Re-run with --train to proceed.")
    else:
        result["status"] = "WOULD_TRAIN"
        print()
        print("STATUS: gates pass and --train was given. Training would start here.")

    os.makedirs(OUT_DIR, exist_ok=True)
    dest = os.path.join(OUT_DIR, "training_gate_report.json")
    io.open(dest, "w", encoding="utf-8").write(
        json.dumps(result, ensure_ascii=False, indent=1, default=str))
    print("\nwrote", os.path.relpath(dest, ROOT))
    return result


if __name__ == "__main__":
    main()

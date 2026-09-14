"""
Inter-reviewer agreement for independent attribution labels.

    python scripts/evaluate_attribution_agreement.py

Reads the reviewer roster and the raw labels, computes agreement at EVENT level between
the first two INDEPENDENT_HUMAN reviewers, and refuses to produce a number when fewer than
two exist. MODEL_ASSISTED labels are retained and reported, and never counted as
independent human evidence.
"""
from __future__ import annotations

import collections
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.eval import attribution_footage as F                            # noqa: E402
from src.eval import attribution_ground_truth as G                       # noqa: E402

OUT = os.path.join(HERE, "outputs", "attribution_independent")


def load():
    roster = F.ReviewerRoster.from_dict(
        G.read_json(os.path.join(HERE, "ATTRIBUTION_REVIEWER_REGISTRY.json")) or {})
    labels = (G.read_json(os.path.join(OUT, "labels.json")) or {}).get("labels", [])
    return roster, labels


def main() -> int:
    roster, labels = load()
    doc = F.agreement(labels, roster)
    doc["labels_total"] = len(labels)
    doc["labels_by_reviewer_type"] = dict(sorted(collections.Counter(
        l["reviewer_type"] for l in labels).items()))
    doc["model_assisted_excluded"] = sum(
        1 for l in labels if l["reviewer_type"] == F.MODEL_ASSISTED)
    doc["built_at_local_time"] = F.now_local()
    G.write_json(os.path.join(HERE, "ATTRIBUTION_INTER_REVIEWER_AGREEMENT.json"), doc)
    print("-> ATTRIBUTION_INTER_REVIEWER_AGREEMENT.json")

    L = ["# ATTRIBUTION INTER-REVIEWER AGREEMENT", "",
         f"**INTER_REVIEWER_AGREEMENT: {doc['INTER_REVIEWER_AGREEMENT']}**", "",
         f"Independent human reviewers: **{doc['independent_human_reviewers']}**  ·  "
         f"labels on file: **{doc['labels_total']}**  ·  "
         f"MODEL_ASSISTED labels excluded from agreement: "
         f"**{doc['model_assisted_excluded']}**", "",
         "## Unit of analysis", "", doc["unit_note"], ""]
    if doc["INTER_REVIEWER_AGREEMENT"] == F.NOT_MEASURED:
        L += ["## Structural reason", "", doc["structural_reason"], "",
              "No figure is reported and none is inferred. The workflow refuses promotion "
              "evaluation on this basis alone, independently of how good the footage is.",
              "", "## What is already in place for when two reviewers exist", "",
              "Event-level agreement per label dimension, the full confusion matrix, "
              "per-class Jaccard, the ambiguous/unavailable rate, and a chance-corrected "
              "statistic **only where it is valid** — `_agreement_block` withholds kappa "
              "when expected agreement by chance exceeds 0.9, because kappa is unstable at "
              "that prevalence and quoting it would misrepresent the evidence."]
    else:
        L += ["| dimension | n | raw | statistic | value |", "|---|---|---|---|---|"]
        for k, v in doc["per_dimension"].items():
            L.append(f"| `{k}` | {v['n']} | {v['raw_agreement']} | {v['statistic']} | "
                     f"{v.get('value')} |")
        L += ["", f"Ambiguous / unavailable rate: "
              f"**{doc['ambiguous_or_unavailable_rate']}**"]
    L += ["", "## Reviewer types", "", "| type | labels |", "|---|---|"]
    for k, v in doc["labels_by_reviewer_type"].items():
        L.append(f"| `{k}` | {v} |")
    L += ["", "Only `INDEPENDENT_HUMAN` counts toward agreement. `MODEL_ASSISTED` labels "
          "are kept — they are useful for corpus construction and error analysis — and are "
          "never silently promoted into independent human evidence."]
    with open(os.path.join(HERE, "ATTRIBUTION_INTER_REVIEWER_AGREEMENT.md"), "w",
              encoding="utf-8") as f:
        f.write("\n".join(L).rstrip() + "\n")
    print("-> ATTRIBUTION_INTER_REVIEWER_AGREEMENT.md")
    print(f"  {doc['INTER_REVIEWER_AGREEMENT']}  independent humans "
          f"{doc['independent_human_reviewers']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

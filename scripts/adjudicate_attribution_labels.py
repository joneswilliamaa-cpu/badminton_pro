"""
Adjudicate independent attribution labels without overwriting any of them.

    python scripts/adjudicate_attribution_labels.py --adjudicator adj_1

Every event keeps its reviewer labels, its agreement status, its adjudication status, the
final label if one exists, the adjudicator and the reason. An event that no two independent
humans settled is UNRESOLVED and carries no final label, so nothing downstream can read its
absence as a negative example.
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.eval import attribution_footage as F                            # noqa: E402
from src.eval import attribution_ground_truth as G                       # noqa: E402

OUT = os.path.join(HERE, "outputs", "attribution_independent")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--adjudicator", default="adj_1")
    a = ap.parse_args()
    roster = F.ReviewerRoster.from_dict(
        G.read_json(os.path.join(HERE, "ATTRIBUTION_REVIEWER_REGISTRY.json")) or {})
    labels = (G.read_json(os.path.join(OUT, "labels.json")) or {}).get("labels", [])
    doc = F.adjudicate(labels, roster, a.adjudicator)
    doc["built_at_local_time"] = F.now_local()
    G.write_json(os.path.join(HERE, "ATTRIBUTION_ADJUDICATION.json"), doc)
    print("-> ATTRIBUTION_ADJUDICATION.json")

    counts = doc["outcome_counts"]
    L = ["# ATTRIBUTION ADJUDICATION REPORT", "",
         f"{doc['events']} events · **{doc['settled']} settled** · adjudicator "
         f"`{doc['adjudicator']}`", "",
         "| outcome | events |", "|---|---|"]
    for k, v in counts.items():
        L.append(f"| `{k}` | {v} |")
    L += ["", "## Rules", "", doc["rule"], "",
          f"Raw label digest `{doc['labels_digest'][:16]}…` — the labels are embedded in "
          "each adjudication record, so the original disagreement is recoverable from "
          "this file alone even if the label store is lost.", "",
          "## Why every event is UNRESOLVED", "",
          "`CONSENSUS` requires two or more **independent human** reviewers giving "
          "identical settled labels. The roster currently holds "
          f"{roster.independent_human_reviewers()} independent human reviewer(s), so no "
          "event can reach consensus and none is adjudicated to a final label.", "",
          "This is not a defect in the adjudicator. It is the adjudicator refusing to "
          "manufacture a ground truth from a single opinion — which is exactly what it "
          "would have to do to let the pipeline continue."]
    with open(os.path.join(HERE, "ATTRIBUTION_ADJUDICATION_REPORT.md"), "w",
              encoding="utf-8") as f:
        f.write("\n".join(L).rstrip() + "\n")
    print("-> ATTRIBUTION_ADJUDICATION_REPORT.md")
    print(f"  {doc['outcome_counts']}  settled {doc['settled']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""
Record the two Phase 1 decisions. One command per decision, each naming its approver.

    # see the gate
    python scripts/approve_phase1.py --status

    # decision 1
    python scripts/approve_phase1.py --strategy OPTION_B_12_FEATURE --approver "Your Name"

    # decision 2, one per label
    python scripts/approve_phase1.py --label 過度切球 --decision PRESERVE_UNCHANGED_PENDING_MANUAL_REVIEW --approver "Your Name"
    python scripts/approve_phase1.py --label 未知球種 --decision EXCLUDE_FROM_TRAINING --approver "Your Name"

Writing the decision into the record is the approval. There is no flag that approves
everything, and no default approver: an unattributed approval is indistinguishable from
one this process wrote for itself.
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.governance import comparison_scope as scope
from src.governance import phase1_gate as gate


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--status", action="store_true", help="show the gate and exit")
    parser.add_argument("--strategy", choices=gate.VALID_STRATEGIES)
    parser.add_argument("--scope", choices=scope.VALID_SCOPES, default=scope.OFFICIAL,
                        help="official (default) records the project's baseline "
                             "strategy; comparison records a strategy that may be run "
                             "alongside it WITHOUT superseding it")
    parser.add_argument("--compare-against", dest="compare_against",
                        help="required with --scope comparison: the official strategy "
                             "this comparison is measured against")
    parser.add_argument("--supersede", action="store_true",
                        help="required to replace an existing official strategy")
    parser.add_argument("--reason", default="")
    parser.add_argument("--label")
    parser.add_argument("--decision", choices=gate.VALID_LABEL_DECISIONS)
    parser.add_argument("--approver", help="the person recording this decision")
    parser.add_argument("--note", default="")
    args = parser.parse_args(argv)

    if args.status or not (args.strategy or args.label):
        print(gate.summary())
        approvals = scope.approved_comparisons()
        if approvals:
            print("\n" + "-" * 58)
            for name in sorted(approvals):
                print(scope.summary(name))
        return 0 if gate.evaluate()["all_passed"] else 1

    try:
        if args.strategy and args.scope == scope.COMPARISON:
            if not args.compare_against:
                parser.error("--scope comparison requires --compare-against")
            entry = scope.approve(args.strategy, args.approver or "",
                                  args.compare_against, args.reason)
            print("recorded COMPARISON approval: %s vs %s (by %s)"
                  % (entry["strategy"], entry["comparison_target"], entry["approver"]))
            print("official strategy unchanged: %s"
                  % gate.evaluate()["selected_strategy"])
            print()
            print(scope.summary(entry["strategy"]))
            return 0
        if args.strategy:
            record = gate.record_strategy(args.strategy, args.approver or "",
                                          args.note, supersede=args.supersede)
            print("recorded OFFICIAL strategy: %s (by %s)"
                  % (record["selected_option"], record["decided_by"]))
        if args.label:
            if not args.decision:
                parser.error("--label requires --decision")
            record = gate.record_label_decision(args.label, args.decision,
                                                args.approver or "", args.note)
            print("recorded label decision: %s -> %s" % (args.label, args.decision))
            print("label policy approved: %s" % record["policy_approved"])
    except (gate.ApprovalError, scope.ComparisonScopeError) as error:
        print("REFUSED: %s" % error, file=sys.stderr)
        return 2

    print()
    print(gate.summary())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

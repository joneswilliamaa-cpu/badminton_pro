"""
Record REAL badminton domain governance decisions.

This is the intake a qualified human uses to put their decisions into the repository.
Nothing in it decides anything: every value comes from the command line, and a missing
one is a refusal rather than a default.

    # 1. register yourself (and a second reviewer, if there is one)
    python scripts/record_domain_governance.py register \
        --reviewer-id jw --name "Jane W" \
        --role BADMINTON_DOMAIN_REVIEWER \
        --qualification "BWF level 2 coach, 12 seasons county badminton"

    # 2. resolve the twelve domain questions. Q1, Q2 and Q10 bound DEFENCE and must
    #    take one of the two protocol rulings, not free text.
    python scripts/record_domain_governance.py decide \
        --question Q1 --status APPROVED \
        --decision DROP_DEFENCE_ANNOTATE_TRAJECTORY_ONLY \
        --rationale "trajectory is observable from this footage; posture is not" \
        --reviewer-id jw

    # 3. approve each of the seven stroke definitions
    python scripts/record_domain_governance.py approve \
        --label SMASH --mode ADOPT_REPOSITORY_WORDING \
        --rationale "the protocol wording is correct as written" \
        --reviewer-id jw

    # 4. annotate a blind packet
    python scripts/record_domain_governance.py annotate \
        --packet-id pkt_xxxxxxxxxxxx --state LABELED --label SMASH \
        --rationale "overhead contact, steeply downward" --reviewer-id jw

    # at any point
    python scripts/record_domain_governance.py status
    python scripts/record_domain_governance.py packets

WHAT IT REFUSES
    An unregistered reviewer, a role that may not decide, a blank qualification basis or
    rationale, a forbidden authority, an invented label, a state that is not in the
    protocol's vocabulary, and any write that would alter an existing record.

WHAT IT SHOWS A REVIEWER
    `packets` prints the blind packets only: the window, the menu and the taxonomy
    version. No feature value, no prediction, no confidence, and an opaque packet id.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from streamlit_app.services import domain_review_service as DRV        # noqa: E402
from streamlit_app.services import governance_store as GS              # noqa: E402
from streamlit_app.services import pipeline_service as PS             # noqa: E402
from streamlit_app.services import project_annotation_service as PA    # noqa: E402


def _analyses():
    out = {}
    for path in sorted(glob.glob(os.path.join(ROOT, "outputs", "analysis", "*.json"))):
        session = os.path.basename(path)[:-5]
        try:
            out[session] = PS.frame_records(session)
        except Exception:                                    # noqa: BLE001
            continue
    return out


def _candidate_for(packet_id, analyses):
    for candidate in PA.eligible_candidates(analyses):
        if PA.packet_id(candidate["analysis_id"], candidate["event_id"]) == packet_id:
            return candidate
    raise SystemExit(f"no eligible event has packet id {packet_id!r}. "
                     f"Run `packets` to list them.")


def cmd_register(args):
    result = GS.persist_reviewer(args.reviewer_id, args.name, args.role,
                                 args.qualification)
    print(f"registered {result['record']['reviewer_id']} as "
          f"{result['record']['reviewer_role']}")
    print(f"may decide domain questions: "
          f"{result['record']['may_decide_domain_questions']}")
    print(f"registry now holds {result['registered_reviewers']} reviewer(s)")


def cmd_decide(args):
    result = GS.persist_decision(args.question, args.status, args.decision,
                                 args.rationale, args.reviewer_id)
    print(f"recorded {args.question} as {args.status}")
    print(f"decision history now holds {result['recorded_decisions']} record(s)")
    ruling = DRV.defence_ruling(
        GS._read(GS.REVIEW_PATH).get(GS.DECISIONS_KEY) or [])
    if args.question in DRV.DEFENCE_QUESTION_IDS:
        print(f"DEFENCE boundary resolved: {ruling['resolved']} "
              f"({ruling['ruling'] or 'no named ruling yet'})")
        if not ruling["resolved"]:
            print(f"  still open: {ruling['unresolved_questions']}")
            print(f"  acceptable rulings: {ruling['acceptable_rulings']}")


def cmd_approve(args):
    result = GS.persist_approval(args.label, args.mode, args.reviewer_id,
                                 args.rationale, wording=args.wording)
    print(f"approved {args.label}: {result['record']['approved_definition']}")
    print(f"approvals now hold {result['recorded_approvals']} record(s)")


def cmd_annotate(args):
    analyses = _analyses()
    candidate = _candidate_for(args.packet_id, analyses)
    label, unclear_reason = PA.label_for_state(args.state, args.label)
    result = GS.persist_annotation(candidate, label, args.reviewer_id, args.rationale,
                                   unclear_reason=unclear_reason, analyses=analyses)
    record = result["record"]
    print(f"recorded {record['annotation_status']} for packet {args.packet_id}")
    print(f"  event {record['event_id']} in {record['analysis_id']}")
    print(f"  corpus now holds {result['recorded_annotations']} annotation(s)")


def cmd_approve_policy(args):
    fields = {name: getattr(args, name) for name, _ in PA.INTER_RATER_POLICY_FIELDS}
    result = GS.persist_inter_rater_policy(args.reviewer_id, args.rationale, fields)
    print(f"approved {result['record']['policy_version']} by "
          f"{result['record']['approver_role']}")
    print(f"minimum agreement: {result['record']['minimum_agreement']}")
    print(f"policy history now holds {result['recorded_policies']} record(s)")


def cmd_audit(args):
    analyses = _analyses()
    audit = PA.final_ground_truth_audit(analyses)
    print(f"AUDIT PASSES: {audit['audit_passes']}\n")
    for row in audit["checks"]:
        print(f"  {row['result']:<8} {row['check']:<30} {row['verifies']}")
    if audit["failed"]:
        print(f"\nFAILED: {', '.join(audit['failed'])}")
    if audit["vacuous"]:
        print(f"VACUOUS ({len(audit['vacuous'])}): nothing to examine yet")
        print(f"  {audit['a_vacuous_check_is_not_a_pass']}")


def cmd_packets(args):
    analyses = _analyses()
    queue = PA.annotation_queue(args.reviewer_id or "UNASSIGNED_REVIEWER", analyses)
    print(f"{queue['packet_count']} blind packet(s), "
          f"seed {queue['randomization_seed']}")
    for index, packet in enumerate(queue["packets"], 1):
        safe = PA.verify_packet(packet)
        print(f"\n[{index}] {packet['packet_id']}  (safe: {safe['safe']})")
        print(f"    frames {packet['window']['first_frame']}"
              f"-{packet['window']['last_frame']}, contact at {packet['peak_frame']}")
        print(f"    player: {packet['player_reference']}")
        print(f"    menu: {', '.join(packet['menu'])}")


def cmd_status(args):
    store = GS.store_status()
    analyses = _analyses()
    readiness = PA.readiness(analyses)
    approval = DRV.get_definition_approval_status()
    print("PERSISTENT STORES")
    for key in ("reviewers", "eligible_reviewers", "decisions", "approvals",
                "annotations"):
        print(f"  {key:<22} {store[key]}")
    print(f"\nDEFINITION_APPROVED      {approval['definition_approved']}")
    print(f"QUESTIONS_UNRESOLVED     "
          f"{len(approval['questions']['unresolved'])}")
    print(f"ANNOTATION_AVAILABLE     {readiness['annotation_available']}")
    print(f"DATASET_READY            {readiness['dataset_ready']}")
    print("\nBLOCKERS")
    for blocker in readiness["blockers"]:
        print(f"  {blocker}")
    if store["empty"]:
        print(f"\n{store['what_is_missing']}")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Record real badminton domain governance decisions.")
    sub = parser.add_subparsers(dest="command", required=True)

    register = sub.add_parser("register", help="register a reviewer")
    register.add_argument("--reviewer-id", required=True)
    register.add_argument("--name", required=True)
    register.add_argument("--role", required=True, choices=list(DRV.REVIEWER_ROLES))
    register.add_argument("--qualification", required=True,
                          help="the basis for this person's badminton authority")
    register.set_defaults(func=cmd_register)

    decide = sub.add_parser("decide", help="resolve a domain question")
    decide.add_argument("--question", required=True)
    decide.add_argument("--status", required=True,
                        choices=[s for s in DRV.QUESTION_STATUSES if s != DRV.OPEN])
    decide.add_argument("--decision", required=True)
    decide.add_argument("--rationale", required=True)
    decide.add_argument("--reviewer-id", required=True)
    decide.set_defaults(func=cmd_decide)

    approve = sub.add_parser("approve", help="approve a stroke definition")
    approve.add_argument("--label", required=True)
    approve.add_argument("--mode", required=True, choices=list(DRV.APPROVAL_MODES))
    approve.add_argument("--rationale", required=True)
    approve.add_argument("--reviewer-id", required=True)
    approve.add_argument("--wording", default=None,
                         help="required for SUPPLY_NEW_WORDING")
    approve.set_defaults(func=cmd_approve)

    annotate = sub.add_parser("annotate", help="annotate one blind packet")
    annotate.add_argument("--packet-id", required=True)
    annotate.add_argument("--state", required=True,
                          choices=[s for s in PA.ANNOTATION_STATES
                                   if s not in (PA.NOT_ANNOTATED, PA.CONFLICT)])
    annotate.add_argument("--label", default=None, help="required for LABELED")
    annotate.add_argument("--rationale", required=True)
    annotate.add_argument("--reviewer-id", required=True)
    annotate.set_defaults(func=cmd_annotate)

    policy = sub.add_parser("approve-policy",
                            help="approve the inter-rater policy")
    policy.add_argument("--reviewer-id", required=True)
    policy.add_argument("--rationale", required=True)
    for name, needs in PA.INTER_RATER_POLICY_FIELDS:
        policy.add_argument(f"--{name.replace('_', '-')}", dest=name, required=True,
                            help=needs)
    policy.set_defaults(func=cmd_approve_policy)

    audit = sub.add_parser("audit", help="the twelve-point final ground-truth audit")
    audit.set_defaults(func=cmd_audit)

    packets = sub.add_parser("packets", help="list the blind packets")
    packets.add_argument("--reviewer-id", default=None)
    packets.set_defaults(func=cmd_packets)

    status = sub.add_parser("status", help="what the stores hold")
    status.set_defaults(func=cmd_status)

    args = parser.parse_args(argv)
    try:
        args.func(args)
    except (DRV.DomainReviewError, PA.AnnotationRefused,
            GS.GovernanceWriteRefused) as error:
        raise SystemExit(f"REFUSED: {error}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

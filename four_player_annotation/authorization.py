"""
The authorization checklist: a READ-ONLY account of what the rights gate needs for one video,
which of it exists, and who must supply or approve the rest. It decides nothing - the verdict
is the gate's (rights.py over src/stroke_temporal/data_readiness.py) - and it records nothing:
every record it names is written by the person the project designates, through the project's
existing procedure (scripts/stroke_annotation_governance.py, or the record file itself).

STATES (only where the records support the distinction)
    MISSING          no record exists
    PENDING_REVIEW   a record exists but still needs a person's review or a fresh decision: a
                     declaration nobody has reviewed, a decision made stale by an edit or
                     invalidated for reconsideration, a consent declaration not COMPLETE, a
                     contract approval for other bytes
    APPROVED         the record exists, is valid and covers this use
    REJECTED         a record refuses the use: a REJECTED or LICENSE_BLOCKED decision, a use the
                     declaration or consent forbids, withdrawn consent, a refused rights basis
    EXPIRED          a permission's `effective_until` has passed (the only expiry any project
                     record carries)
    BLOCKED          anything else that stops the video (malformed, contradictory, unauthorised,
                     a broken chain)
Checks that are not records written by a person (identity, source family, grouping, prior use)
show the gate's status only.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

MISSING, PENDING, APPROVED = "MISSING", "PENDING_REVIEW", "APPROVED"
REJECTED, EXPIRED, BLOCKED = "REJECTED", "EXPIRED", "BLOCKED"
NOT_APPLICABLE = "NOT_APPLICABLE"
CLI = "python scripts/stroke_annotation_governance.py"
OWNER_LIST = "four_player_annotation/config/owner_candidates.json"

# check -> label, whether it is a record a person writes, who supplies or approves it, the
# record it lives in, and how it is recorded (the project's existing procedure)
ITEMS: Dict[str, Dict[str, Any]] = {
    "demo_scope": {
        "label": "Practice scope", "human": False,
        "role": "none: the practice gate clears only the synthetic demo video",
        "record": "four_player_annotation/demo.py",
        "how": "Choose 'Project data (rights-gated)' for project footage."},
    "rights_gate": {
        "label": "Rights records readable", "human": False,
        "role": "whoever maintains the record files",
        "record": "the rights record files",
        "how": "Fix the record that cannot be read; the gate fails closed until then."},
    "source_identity": {
        "label": "Source identity", "human": False,
        "role": "project records, or PROJECT_OWNER through the owner candidate list",
        "record": "content-hash index, rights registry, uploads folder, " + OWNER_LIST,
        "how": "When no project record knows these bytes, the owner adds an entry for this "
               "sha256 (source, dataset) to the owner candidate list."},
    "license_scope": {
        "label": "Licence scope of the source family", "human": False,
        "role": "none: fixed project policy (research-only families)",
        "record": "src/stroke_temporal/data_readiness.py (RESEARCH_ONLY)",
        "how": "Research-only or broadcast footage is never cleared for training, evaluation "
               "or product use."},
    "documentary_finding": {
        "label": "Documentary rights finding", "human": True,
        "role": "a DATASET_RIGHTS_REVIEW holder lifts NEEDS_HUMAN_RIGHTS_REVIEW with a "
                "RIGHTS_CLEARED decision; nothing lifts LICENSE_BLOCKED except PROJECT_OWNER "
                "citing documentary evidence (a new licence)",
        "record": "config/stroke_video_rights_registry.json",
        "how": "See 'Rights review decision'."},
    "rights_review": {
        "label": "Rights review decision", "human": True,
        "role": "a person holding DATASET_RIGHTS_REVIEW in the permission ledger (granted only "
                "by PROJECT_OWNER), who is not assigned to annotate this video",
        "record": "config/footage_rights_review_ledger.jsonl (append-only, hash-chained)",
        "how": "The rights reviewer records the decision on the project host. It names these "
               "exact bytes, the declaration it rests on, the evidence reference and the "
               "permitted uses; the reviewer and time are recorded with it.",
        "command": CLI + " rights-decision --sha256 {sha} --decision RIGHTS_CLEARED "
                   "--reviewer <REVIEWER_ID> --evidence <WHERE_THE_EVIDENCE_IS_HELD> "
                   "--uses {uses} --declaration-sha256 {decl} --confirm"},
    "rights_declaration": {
        "label": "Rights declaration (source and licence)", "human": True,
        "role": "the person who obtained the footage (the rights holder or their authorised "
                "agent) - never a coding agent",
        "record": "config/footage_rights_declaration.json",
        "how": "One entry keyed by video_sha256 = {sha}, with declared_by, declared_at, "
               "rights_basis (an accepted value), rights_evidence (where the documents are), "
               "commercial_training_permitted, deployment_permitted, player_consent_obtained "
               "and player_consent_evidence. It is a CLAIM until a rights reviewer's decision "
               "names its sha256."},
    "player_consent": {
        "label": "Participant consent", "human": True,
        "role": "the person who ran the recording session and holds the signed consent "
                "documents; PROJECT_OWNER links this video to that session",
        "record": "config/first_party_recording_consent.json (+ session_id in " + OWNER_LIST
                  + ")",
        "how": "One entry per session: every participant with their own signed consent "
               "document reference, temporal_annotation true, declaration_status COMPLETE. "
               "Withdrawal: set that participant's reference to WITHDRAWN with a date. Consent "
               "is never inferred from having the video, a licence or the venue."},
    "collection_context": {
        "label": "Collection context", "human": True,
        "role": "the person who ran the recording session",
        "record": "config/first_party_recording_consent.json",
        "how": "recording_owner, recording_location and recording_date in the session's "
               "consent declaration."},
    "storage_permitted": {
        "label": "Storage permission", "human": True,
        "role": "follows the rights declaration, and the rights reviewer's decision must name "
                "'storage'",
        "record": "config/footage_rights_declaration.json + the rights review decision",
        "how": "A valid rights declaration, and a RIGHTS_CLEARED decision whose uses include "
               "storage. A file being present locally is never permission to keep it."},
    "reviewer_authorization": {
        "label": "Two annotators and an adjudicator", "human": True,
        "role": "PROJECT_OWNER registers each person (config/reviewer_registry.json), grants "
                "STROKE_ANNOTATE_PASS_1 / STROKE_ANNOTATE_PASS_2 / STROKE_ADJUDICATE (PROJECT_"
                "OWNER or an effective contract approver), and assigns them in the owner list",
        "record": "config/stroke_permission_ledger.jsonl + reviewers in " + OWNER_LIST,
        "how": "Two distinct annotators (one PASS_1, one PASS_2) and a third person as "
               "adjudicator. Approvers hold no labelling permission.",
        "command": CLI + " grant --reviewer <ID> --permission STROKE_ANNOTATE_PASS_1 "
                   "--authorised-by PROJECT_OWNER --reference <WHERE_IT_IS_WRITTEN_DOWN> "
                   "--confirm"},
    "annotation_contract": {
        "label": "Annotation contract approval", "human": True,
        "role": "an APPROVING_AUTHORITY holding STROKE_CONTRACT_APPROVE (granted by "
                "PROJECT_OWNER) who holds no labelling permission",
        "record": "config/stroke_annotation_contract.approvals.jsonl (bound to the contract's "
                  "bytes) + annotation_contract_version in " + OWNER_LIST,
        "how": "The approver approves the current contract version ({contract}); the owner "
               "list names that version for this video.",
        "command": CLI + " approve-contract --approver <APPROVER_ID> "
                   "--reference <WHERE_IT_IS_WRITTEN_DOWN> --confirm"},
    "match_grouping": {
        "label": "Match or session group", "human": False,
        "role": "PROJECT_OWNER (owner list `group`; a per-video default otherwise)",
        "record": OWNER_LIST, "how": "Set `group` in the owner list entry."},
    "prior_use": {
        "label": "Prior project use", "human": False,
        "role": "project records (not changeable by an approval)",
        "record": "outputs/contact_stroke/production_readiness/registered_video_hashes.json",
        "how": "Footage already consumed as a final test set is never reused."},
    "near_duplicate": {
        "label": "Near-duplicate check", "human": True,
        "role": "PROJECT_OWNER", "record": OWNER_LIST,
        "how": "near_duplicate_check {{method, result: NONE_FOUND}} in the owner list entry."},
    "partition": {
        "label": "Dataset partition", "human": True,
        "role": "PROJECT_OWNER (training and evaluation only)", "record": OWNER_LIST,
        "how": "partition TRAIN / DEV / HELDOUT in the owner list entry."},
    "rights_reviewer_independence": {
        "label": "Separation of duties", "human": True,
        "role": "PROJECT_OWNER assigns people so the rights reviewer is not one of them",
        "record": OWNER_LIST + " + the rights review decision",
        "how": "Whoever cleared these bytes' rights may not annotate or adjudicate them."},
}

# reason -> state for records written by people (exact codes, then code prefixes)
_STATE = {
    MISSING: ("NO_RIGHTS_REVIEW_DECISION", "NO_RIGHTS_DECLARATION", "NO_SESSION_ID_FOR_CONSENT",
              "NO_CONSENT_DECLARATION", "NEEDS_TWO_ANNOTATORS_AND_AN_ADJUDICATOR",
              "NEAR_DUPLICATE_CHECK_NOT_RECORDED", "NO_PARTITION_ASSIGNED"),
    PENDING: ("DECLARATION_CHANGED_SINCE_THE_DECISION",
              "DECISION_INVALIDATED_PENDING_RECONSIDERATION", "RIGHTS_REVIEW:NEEDS_MORE_EVIDENCE",
              "DOCUMENTARY_FINDING:NEEDS_HUMAN_RIGHTS_REVIEW", "CONSENT_DECLARATION_NOT_COMPLETE:"),
    REJECTED: ("RIGHTS_REVIEW:REJECTED", "RIGHTS_REVIEW:LICENSE_BLOCKED",
               "DOCUMENTARY_FINDING:LICENSE_BLOCKED", "CONSENT_NOT_GIVEN_OR_UNDOCUMENTED",
               "CONSENT_WITHDRAWN", "NEAR_DUPLICATE_FOUND",
               "RIGHTS_REVIEWER_IS_ASSIGNED_TO_THIS_VIDEO", "USE_NOT_PERMITTED:",
               "USE_NOT_CONSENTED:", "RIGHTS_BASIS_NOT_ACCEPTED:", "CONTRADICTS_"),
}

EXPLAIN = {
    "NO_RIGHTS_REVIEW_DECISION": "No rights reviewer has recorded a decision for these exact "
                                 "bytes.",
    "DECLARATION_CHANGED_SINCE_THE_DECISION": "The rights declaration changed after the "
                                              "decision, so the decision no longer counts.",
    "DECISION_INVALIDATED_PENDING_RECONSIDERATION": "The rights decision was invalidated for "
                                                    "reconsideration; a new decision is needed.",
    "RIGHTS_REVIEW:NEEDS_MORE_EVIDENCE": "The rights reviewer asked for more evidence.",
    "RIGHTS_REVIEW:REJECTED": "The rights reviewer rejected these bytes.",
    "RIGHTS_REVIEW:LICENSE_BLOCKED": "A rights decision found these bytes licence-blocked.",
    "USES_NOT_CLEARED_BY_REVIEW:": "The rights decision does not name this intended use:",
    "RIGHTS_REVIEW_LOG_CHAIN_BROKEN": "The rights-review log's hash chain is broken; nothing "
                                      "in it counts until it is investigated.",
    "REVIEWER_NOT_AUTHORISED_AT_DECISION:": "The decision was recorded by someone without "
                                            "DATASET_RIGHTS_REVIEW at the time:",
    "NO_RIGHTS_DECLARATION": "No rights declaration names these bytes' sha256.",
    "RIGHTS_DECLARATION_MALFORMED": "The rights declaration lacks required fields or has "
                                    "malformed values.",
    "RIGHTS_BASIS_NOT_ACCEPTED:": "The declared rights basis is not one the project accepts "
                                  "(availability is not permission):",
    "CONFLICTING_RIGHTS_DECLARATIONS": "Different declarations name these bytes.",
    "USE_NOT_PERMITTED:": "The rights declaration forbids:",
    "USE_PERMISSION_UNKNOWN:": "The rights declaration leaves this use UNKNOWN:",
    "CONTRADICTS_": "The record contradicts another record:",
    "NO_SESSION_ID_FOR_CONSENT": "No recording session is linked to these bytes, so no "
                                 "consent record can be found.",
    "NO_CONSENT_DECLARATION": "The linked session has no consent declaration.",
    "CONSENT_DECLARATION_NOT_COMPLETE:": "The session's consent declaration is not COMPLETE:",
    "CONSENT_DECLARATION_MALFORMED": "The consent declaration lacks required fields.",
    "CONFLICTING_CONSENT_DECLARATIONS": "More than one consent declaration has this session id.",
    "CONSENT_NOT_GIVEN_OR_UNDOCUMENTED": "A participant has no signed consent reference, did "
                                         "not consent, or is a minor without a guardian.",
    "CONSENT_WITHDRAWN": "A participant, or the whole session, has withdrawn consent.",
    "CONSENT_UNKNOWN": "Participant consent is recorded as UNKNOWN.",
    "USE_NOT_CONSENTED:": "The participants did not consent to:",
    "USE_CONSENT_UNKNOWN:": "Consent for this use is UNKNOWN:",
    "COLLECTION_CONTEXT_INCOMPLETE": "The consent declaration lacks the recording owner, "
                                     "location or date.",
    "STORAGE_NEEDS_A_VALID_RIGHTS_DECLARATION": "Holding the bytes needs a valid rights "
                                                "declaration.",
    "NEEDS_TWO_ANNOTATORS_AND_AN_ADJUDICATOR": "Two annotators and an adjudicator are not "
                                               "assigned to these bytes in the owner list.",
    "ANNOTATOR_NOT_AUTHORISED": "An assigned annotator holds no labelling permission.",
    "NO_DISTINCT_PASS_1_AND_PASS_2_ANNOTATORS": "There is no distinct pair of a PASS_1 and a "
                                                "PASS_2 annotator.",
    "ADJUDICATOR_NOT_AUTHORISED": "The assigned adjudicator holds no STROKE_ADJUDICATE.",
    "REVIEWERS_NOT_DISTINCT": "The same person is assigned twice.",
    "ANNOTATION_CONTRACT_NOT_APPROVED": "The annotation contract has no current approval.",
    "CONTRACT_VERSION_MISMATCH": "The owner list names a contract version other than the "
                                 "approved one.",
    "NEAR_DUPLICATE_CHECK_NOT_RECORDED": "No near-duplicate check is recorded for these bytes.",
    "NEAR_DUPLICATE_FOUND": "The recorded near-duplicate check found a duplicate.",
    "DOCUMENTARY_FINDING:LICENSE_BLOCKED": "The rights registry's documentary finding is "
                                           "LICENSE_BLOCKED; no routine review lifts it.",
    "DOCUMENTARY_FINDING:NEEDS_HUMAN_RIGHTS_REVIEW": "The rights registry asks for a human "
                                                     "rights review of these bytes.",
    "RIGHTS_REVIEWER_IS_ASSIGNED_TO_THIS_VIDEO": "The person who cleared these bytes' rights "
                                                 "is also assigned to annotate or adjudicate "
                                                 "them.",
    "SOURCE_IDENTITY_INCOMPLETE": "The bytes, source family or dataset are not identified.",
    "RESEARCH_ONLY_SOURCE_NOT_PERMITTED_FOR:": "A research-only source cannot be used for:",
    "PREVIOUSLY_USED:": "These bytes were already used by the project as:",
    "NO_PARTITION_ASSIGNED": "No dataset partition is assigned.",
    "NO_MATCH_OR_SESSION_GROUP": "No match or session group.",
    "DEMO_GATE_CLEARS_ONLY_THE_SYNTHETIC_DEMO_ASSET": "Practice mode opens only the synthetic "
                                                     "demo video.",
    "RIGHTS_GATE_ERROR:": "The records could not be read, so the gate refuses:",
    "NO_CURRENT_RIGHTS_DECISION": "There is no current rights decision to compare.",
}


def explain(reason: Optional[str]) -> str:
    """Plain words for a gate reason; a reason with no entry is shown as it is."""
    if not reason:
        return ""
    parts = []
    for code in str(reason).split(","):
        code = code.strip()
        if code in EXPLAIN:
            parts.append(EXPLAIN[code])
            continue
        prefix = next((p for p in EXPLAIN if p.endswith((":", "_")) and code.startswith(p)),
                      None)
        parts.append("%s %s" % (EXPLAIN[prefix], code[len(prefix):]) if prefix else code)
    return " ".join(parts)


def _state_of_reason(reason: Optional[str]) -> str:
    for state, codes in _STATE.items():
        for code in codes:
            if reason == code or (code.endswith((":", "_")) and str(reason or "").startswith(
                    code)):
                return state
    return BLOCKED


def _people_state(evidence: Dict[str, Any]) -> Optional[str]:
    """EXPIRED when an assigned person's needed permission lapsed (effective_until passed)."""
    for p in evidence.get("people") or []:
        need = ("STROKE_ADJUDICATE",) if p.get("assigned_as") == "adjudicator" else \
            ("STROKE_ANNOTATE_PASS_1", "STROKE_ANNOTATE_PASS_2")
        reasons = [p.get(k) for k in need]
        if "GRANTED" not in reasons and "GRANT_EXPIRED" in reasons:
            return EXPIRED
    return None


def state(check: Dict[str, Any], by_check: Dict[str, Dict[str, Any]],
          evidence: Dict[str, Any]) -> str:
    """The approval state of one check, or '' for checks that are not records people write.
    APPROVED only when the GATE passed the check - never because something was submitted."""
    name, status, reason = check["check"], check["status"], check.get("reason")
    spec = ITEMS.get(name, {})
    if status == "NOT_APPLICABLE":
        return NOT_APPLICABLE
    if not spec.get("human"):
        return ""
    review_ok = (by_check.get("rights_review") or {}).get("status") == "PASS"
    if name == "rights_declaration" and status == "PASS" and not review_ok:
        return PENDING                     # a claim nobody has reviewed yet
    if name == "storage_permitted":
        if status != "PASS":
            decl = by_check.get("rights_declaration") or {}
            return _state_of_reason(decl.get("reason")) if decl else MISSING
        if not review_ok:
            return state(by_check["rights_review"], by_check, evidence) \
                if "rights_review" in by_check else MISSING
        return APPROVED
    if status == "PASS":
        return APPROVED
    if name == "annotation_contract" and reason == "ANNOTATION_CONTRACT_NOT_APPROVED":
        st = (evidence.get("contract_approval") or {}).get("status")
        return {"NOT_APPROVED": MISSING, "STALE": PENDING}.get(st, BLOCKED)
    if name == "reviewer_authorization" and status == "FAIL":
        return _people_state(evidence) or BLOCKED
    return _state_of_reason(reason)


def checklist(gate: Dict[str, Any]) -> List[Dict[str, Any]]:
    """One row per gate check: the gate's own status, the approval state, what is missing,
    who must supply or approve it, the record and the procedure (with this video's sha256)."""
    evidence = gate.get("evidence") or {}
    checks = list(gate.get("checks") or [])
    by_check = {c["check"]: c for c in checks}
    sha = gate.get("sha256") or ""
    decl = evidence.get("declaration_sha256") or "<THE_DECLARATION_SHA256: record the rights " \
                                                 "declaration first>"
    contract = (evidence.get("contract_approval") or {}).get("contract_version") or "?"
    fill = {"sha": sha, "decl": decl, "uses": ",".join(gate.get("uses") or []),
            "contract": contract}
    rows = []
    for c in checks:
        spec = ITEMS.get(c["check"], {"label": c["check"], "human": False, "role": "?",
                                      "record": "?", "how": ""})
        is_open = c["status"] not in ("PASS", NOT_APPLICABLE)
        detail = explain(c.get("reason"))
        if c["check"] == "annotation_contract" and c.get("reason") == \
                "ANNOTATION_CONTRACT_NOT_APPROVED":
            why = (evidence.get("contract_approval") or {}).get("reasons") or []
            detail = (detail + " " + ", ".join(why)).strip()
        rows.append({"check": c["check"], "item": spec["label"], "gate_status": c["status"],
                     "reason": c.get("reason") or "" if is_open else "",
                     "state": state(c, by_check, evidence),
                     "missing": detail if is_open else "",
                     "role": spec["role"], "record": spec["record"],
                     "how": spec["how"].format(**fill),
                     "command": spec.get("command", "").format(**fill) if is_open else ""})
    return rows


def source_facts(gate: Dict[str, Any], size_bytes: Optional[int] = None) -> Dict[str, Any]:
    """Where the identity of these bytes comes from, and which evidence is verified (a record
    or decision the gate accepts) versus claimed (written but not yet reviewed)."""
    cand = gate.get("candidate") or {}
    facts = gate.get("candidate_facts") or {}
    ev = gate.get("evidence") or {}
    review = ev.get("rights_review") or {}
    by = {c["check"]: c for c in gate.get("checks") or []}
    decl_n = ev.get("declarations_for_these_bytes") or 0
    if not decl_n:
        decl_standing = "none"
    elif (by.get("rights_review") or {}).get("status") == "PASS":
        decl_standing = "VERIFIED: a current RIGHTS_CLEARED decision names this declaration"
    else:
        decl_standing = "CLAIM: not yet covered by a current rights decision"
    return {"sha256": gate.get("sha256"), "bytes": size_bytes,
            "known_from": facts.get("known_from"), "source": cand.get("source"),
            "dataset": cand.get("dataset"), "owner_list": facts.get("owner_list"),
            "rights_declaration": decl_standing,
            "declaration_sha256": ev.get("declaration_sha256"),
            "rights_decision": review.get("decision") or review.get("state"),
            "permitted_uses": review.get("permitted_uses"),
            "rights_reviewer": ev.get("rights_reviewer"),
            "rights_decided_at": ev.get("rights_decided_at"),
            "rights_evidence_reference": ev.get("rights_evidence_reference"),
            "rights_reviewer_authorised_now": review.get("reviewer_authorised_now")}

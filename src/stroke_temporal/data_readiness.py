"""
Per-video data-rights readiness for nine-class stroke work (`stroke_data_readiness/1`).

READ-ONLY. It validates candidate videos against the records only a human may write and it never
writes, infers or approves any of them:

    config/footage_rights_declaration.json        rights declarations, keyed by video sha256
    config/first_party_recording_consent.json     per-session participant consent
    config/stroke_video_rights_registry.json      documentary findings (e.g. LICENSE_BLOCKED)
    config/reviewer_registry.json                 who may annotate / adjudicate, with scopes
    config/stroke_annotation_contract.approval.json   approval of the annotation contract
    outputs/contact_stroke/production_readiness/registered_video_hashes.json   prior project use

STATUSES, per check
    PASS            the evidence exists, is well-formed, and covers the intended use
    BLOCKED         a required record is MISSING (a declaration, a consent, a reviewer, an
                    approval, a duplicate check). Missing stays missing: nothing is assumed
    FAIL            a record exists and is malformed, contradictory, or forbids the use - or
                    the source is research-only and the use is training / evaluation / product
    NOT_APPLICABLE  the check does not apply to the intended uses (e.g. no partition for
                    annotation-only use)

WHAT NEVER COUNTS AS CONSENT OR RIGHTS
    a filename, an upload record, the operator having the file, a model inference, a candidate
    field that says "consent: true", a licence of any kind (consent is per person, and CC
    licences exclude personality rights). Only a COMPLETE consent declaration naming every
    participant with a signed-document reference counts.

WITHDRAWAL
    The consent record's own mechanism: a participant's consent reference is set to WITHDRAWN
    (with a date). Any sign of withdrawal - that reference, a `withdrawn_at`, `withdrawn: true`
    or `consent_status: WITHDRAWN`, on a participant or the session - FAILs the session
    (CONSENT_WITHDRAWN). A withdrawn reference is never a signed-document reference.

PRIVACY
    the report carries a pseudonymous candidate id, a sha256 PREFIX and the source family. No
    path, filename, title, player name or reviewer id is written.
"""
from __future__ import annotations

import collections
import datetime
import hashlib
import json
import os
import re
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VERSION = "stroke_data_readiness/1"

PASS, BLOCKED, FAIL, NA = "PASS", "BLOCKED", "FAIL", "NOT_APPLICABLE"
USES = ("storage", "annotation", "training", "evaluation", "product")
PARTITIONS = ("TRAIN", "DEV", "HELDOUT")

PATHS = {
    "rights": os.path.join(ROOT, "config", "footage_rights_declaration.json"),
    "consent": os.path.join(ROOT, "config", "first_party_recording_consent.json"),
    "registry": os.path.join(ROOT, "config", "stroke_video_rights_registry.json"),
    "reviewers": os.path.join(ROOT, "config", "reviewer_registry.json"),
    "ledger": os.path.join(ROOT, "config", "stroke_permission_ledger.jsonl"),
    "contract_approvals": os.path.join(ROOT, "config",
                                       "stroke_annotation_contract.approvals.jsonl"),
    "rights_reviews": os.path.join(ROOT, "config", "footage_rights_review_ledger.jsonl"),
    "hash_index": os.path.join(ROOT, "outputs", "contact_stroke", "production_readiness",
                               "registered_video_hashes.json"),
    # the held-out freeze (heldout_freeze.py): per-video readiness needs it for HELDOUT videos
    "requirements": os.path.join(ROOT, "config", "stroke_training_requirements.proposed.json"),
    "requirements_approvals": os.path.join(ROOT, "config",
                                           "stroke_training_requirements.approvals.jsonl"),
    "acceptance_criteria": os.path.join(ROOT, "config",
                                        "stroke_acceptance_criteria.proposed.json"),
    "heldout_freeze": os.path.join(ROOT, "config", "stroke_heldout_freeze.approvals.jsonl"),
}

# Source families whose footage is research-only or third-party broadcast. Fixed here, not
# inferred: each is documented in reports/bfmd_rights_assessment.md, the FineBadminton-20K
# audit and the four-video rights audit.
RESEARCH_ONLY = ("BFMD", "BFMD_SINGLES", "BFMD_DOUBLES", "BWF", "BWF_TV", "HIGH_SERVE",
                 "FINEBADMINTON", "FINEBADMINTON_20K", "SHUTTLESET", "SHUTTLESET22",
                 "VIDEOBADMINTON", "EXTERNAL_BROADCAST")
RIGHTS_REQUIRED = ("video_sha256", "declared_by", "declared_at", "rights_basis",
                   "rights_evidence", "commercial_training_permitted", "deployment_permitted",
                   "player_consent_obtained", "player_consent_evidence")
CONSENT_REQUIRED = ("session_id", "recording_owner", "recording_location", "recording_date",
                    "participants", "commercial_ml_training", "commercial_model_deployment",
                    "temporal_annotation", "participant_consent", "consent_document_reference",
                    "declaration_status")
_SHA = re.compile(r"^[0-9a-f]{64}$")


def _load(path: str):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def load_context(paths: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Every authoritative record, read once. Missing files read as empty, never as a pass."""
    p = {**PATHS, **(paths or {})}
    rights = _load(p["rights"]) or {}
    consent = _load(p["consent"]) or {}
    registry = _load(p["registry"]) or {}
    reviewers = (_load(p["reviewers"]) or {}).get("reviewers") or []
    # the contract counts as approved only through the governance approval log (an effective
    # STROKE_CONTRACT_APPROVE holder, these exact bytes) - the rule every other gate uses
    from src.stroke_temporal import annotation_contract as AC
    from src.stroke_temporal import governance as GV
    from src.stroke_temporal import heldout_freeze as HF
    from src.stroke_temporal import rights_review as RR
    try:
        contract = AC.load(p.get("contract", AC.CONTRACT_PATH))
        st = AC.approval_status(contract, p["contract_approvals"], p["reviewers"], p["ledger"])
        approval = {"status": st["status"], "reasons": st["reasons"],
                    "contract_version": contract.get("contract_version")}
    except (OSError, ValueError):
        approval = {"status": "NOT_APPROVED", "reasons": ["NO_CONTRACT"],
                    "contract_version": None}
    index = (_load(p["hash_index"]) or {}).get("videos") or {}
    decl = collections.defaultdict(list)
    for d in rights.get("declarations") or []:
        if isinstance(d, dict):
            decl[str(d.get("video_sha256") or "").lower()].append(d)
    cons = collections.defaultdict(list)
    for d in consent.get("declarations") or []:
        if isinstance(d, dict):
            cons[str(d.get("session_id") or "")].append(d)
    findings = {}
    for v in registry.get("videos") or []:
        sha = str(((v.get("file") or {}).get("sha256")) or "").lower()
        if sha:
            findings[sha] = v.get("final_rights_status") or v.get("rights_status")
    return {"rights": dict(decl), "consent": dict(cons), "findings": findings,
            "reviewers": {r.get("reviewer_id"): r for r in reviewers
                          if isinstance(r, dict) and r.get("reviewer_id")},
            "contract_approval": approval, "prior_use": index,
            "gov": GV.Governance(p["reviewers"], p["ledger"]),
            "reviews": RR.RightsReviews(p["rights_reviews"], p["reviewers"], p["ledger"]),
            "heldout_freeze": HF.status(p),
            "accepted_bases": rights.get("rights_basis_values") or [],
            "refused_bases": rights.get("rights_basis_values_explicitly_not_accepted") or []}


def _iso(v) -> bool:
    if not isinstance(v, str) or not v.strip():
        return False
    try:
        datetime.datetime.fromisoformat(v.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False


def _tri(v):
    """true / false / UNKNOWN. Anything else is malformed."""
    if v is True or v is False:
        return v
    if v == "UNKNOWN":
        return "UNKNOWN"
    return "MALFORMED"


def _withdrawn(entry) -> bool:
    """Consent withdrawn, by any of the signs the consent record allows. Fail closed."""
    if not isinstance(entry, dict):
        return False
    ref = str(entry.get("consent_document_reference") or "").strip().upper()
    return ref.startswith("WITHDRAWN") or bool(entry.get("withdrawn_at")) or \
        entry.get("withdrawn") is True or \
        str(entry.get("consent_status") or "").strip().upper() == "WITHDRAWN"


def _check(name, status, reason=None, **detail):
    out = {"check": name, "status": status}
    if reason:
        out["reason"] = reason
    if detail:
        out["detail"] = detail
    return out


def _use_rights(uses: Sequence[str]) -> Dict[str, List[str]]:
    """Which permission each intended use needs: (rights-declaration flags, consent flags)."""
    need = {"rights": set(), "consent": set()}
    for u in uses:
        if u in ("training", "evaluation"):
            need["rights"].add("commercial_training_permitted")
            need["consent"].add("commercial_ml_training")
        if u in ("annotation", "training", "evaluation"):
            need["consent"].add("temporal_annotation")
        if u == "product":
            need["rights"].add("deployment_permitted")
            need["consent"].add("commercial_model_deployment")
    return {k: sorted(v) for k, v in need.items()}


def validate_candidate(c: Dict[str, Any], ctx: Dict[str, Any],
                       contract_version: Optional[str] = None) -> Dict[str, Any]:
    """Every check for one candidate. Never raises on bad input: bad input is a FAIL."""
    uses = [u for u in (c.get("intended_uses") or []) if u in USES]
    bad_uses = [u for u in (c.get("intended_uses") or []) if u not in USES]
    sha = str(c.get("content_sha256") or "").lower()
    source = str(c.get("source") or "").upper()
    checks = []

    # 1 identity
    if not _SHA.match(sha) or not source or not c.get("dataset") or bad_uses or not uses:
        checks.append(_check("source_identity", FAIL, "SOURCE_IDENTITY_INCOMPLETE",
                             sha_valid=bool(_SHA.match(sha)), source=bool(source),
                             dataset=bool(c.get("dataset")), unknown_uses=bad_uses,
                             uses=bool(uses)))
    else:
        checks.append(_check("source_identity", PASS))
    # 2 licence scope of the source family
    research = any(source == r or source.startswith(r + "_") for r in RESEARCH_ONLY)
    blocked_uses = [u for u in uses if u in ("training", "evaluation", "product")]
    if research and blocked_uses:
        checks.append(_check("license_scope", FAIL, "RESEARCH_ONLY_SOURCE_NOT_PERMITTED_FOR:"
                             + ",".join(blocked_uses)))
    else:
        checks.append(_check("license_scope", PASS if not research else NA,
                             None if not research else "RESEARCH_ONLY_SOURCE_NO_PRODUCT_USE"))
    finding = ctx["findings"].get(sha)
    decls = ctx["rights"].get(sha) or []
    from src.stroke_temporal import rights_review as RR
    decl_sha = RR.declaration_sha(decls[0]) if len(decls) == 1 else None
    review = ctx["reviews"].current(sha, decl_sha) if ctx.get("reviews") else \
        {"state": "NONE", "reason": "NO_RIGHTS_REVIEW_DECISION"}
    cleared = review.get("state") == "DECIDED" and review.get("decision") == "RIGHTS_CLEARED"
    # 2b the documentary rights finding follows the BYTES, whatever the candidate calls its
    #    source: a re-upload of a licence-blocked broadcast is still licence-blocked, and NO
    #    review decision lifts LICENSE_BLOCKED. NEEDS_HUMAN_RIGHTS_REVIEW stays blocked until a
    #    documented, current RIGHTS_CLEARED decision exists for these bytes.
    if finding == "LICENSE_BLOCKED":
        checks.append(_check("documentary_finding", FAIL, "DOCUMENTARY_FINDING:LICENSE_BLOCKED"))
    elif finding and finding != "RIGHTS_CLEARED" and not cleared:
        checks.append(_check("documentary_finding", BLOCKED, "DOCUMENTARY_FINDING:%s" % finding))
    elif finding:
        checks.append(_check("documentary_finding", PASS, None,
                             lifted_by="RIGHTS_REVIEW" if finding != "RIGHTS_CLEARED" else None))
    else:
        checks.append(_check("documentary_finding", NA, "NO_DOCUMENTARY_FINDING_FOR_THESE_BYTES"))
    # 2c a human rights-review decision for these bytes, current against the declaration
    rstate = review.get("state")
    if rstate in ("BROKEN", "INVALID"):
        checks.append(_check("rights_review", FAIL, review.get("reason")))
    elif rstate in ("NONE", "STALE", "INVALIDATED"):
        checks.append(_check("rights_review", BLOCKED, review.get("reason")))
    elif review.get("decision") in ("REJECTED", "LICENSE_BLOCKED"):
        checks.append(_check("rights_review", FAIL, "RIGHTS_REVIEW:" + review["decision"]))
    elif review.get("decision") != "RIGHTS_CLEARED":
        checks.append(_check("rights_review", BLOCKED, "RIGHTS_REVIEW:" + str(review.get(
            "decision"))))
    else:
        missing_uses = [u for u in uses if u not in review.get("permitted_uses", [])]
        checks.append(_check("rights_review", FAIL if missing_uses else PASS,
                             ("USES_NOT_CLEARED_BY_REVIEW:" + ",".join(missing_uses))
                             if missing_uses else None))
    # 3 rights declaration
    need = _use_rights(uses)
    rights_ok = False
    if not decls:
        checks.append(_check("rights_declaration", BLOCKED, "NO_RIGHTS_DECLARATION"))
    elif len(decls) > 1 and any(json.dumps(d, sort_keys=True) != json.dumps(decls[0],
                                                                            sort_keys=True)
                                for d in decls[1:]):
        checks.append(_check("rights_declaration", FAIL, "CONFLICTING_RIGHTS_DECLARATIONS"))
    else:
        d = decls[0]
        missing = [k for k in RIGHTS_REQUIRED if d.get(k) in (None, "")]
        malformed = [k for k in ("commercial_training_permitted", "deployment_permitted",
                                 "player_consent_obtained") if _tri(d.get(k)) == "MALFORMED"]
        if not _iso(d.get("declared_at")):
            malformed.append("declared_at")
        basis = d.get("rights_basis")
        if missing or malformed:
            checks.append(_check("rights_declaration", FAIL, "RIGHTS_DECLARATION_MALFORMED",
                                 missing=missing, malformed=sorted(set(malformed))))
        elif basis in ctx["refused_bases"] or basis not in ctx["accepted_bases"]:
            checks.append(_check("rights_declaration", FAIL, "RIGHTS_BASIS_NOT_ACCEPTED:%s"
                                 % basis))
        elif finding in ("LICENSE_BLOCKED",):
            checks.append(_check("rights_declaration", FAIL,
                                 "CONTRADICTS_DOCUMENTARY_FINDING:%s" % finding))
        else:
            denied = [k for k in need["rights"] if d.get(k) is False]
            unknown = [k for k in need["rights"] if d.get(k) == "UNKNOWN"]
            if denied:
                checks.append(_check("rights_declaration", FAIL,
                                     "USE_NOT_PERMITTED:" + ",".join(denied)))
            elif unknown:
                checks.append(_check("rights_declaration", BLOCKED,
                                     "USE_PERMISSION_UNKNOWN:" + ",".join(unknown)))
            else:
                checks.append(_check("rights_declaration", PASS))
                rights_ok = True
    # 4-6 consent, collection context, permitted uses (consent side)
    session = c.get("session_id")
    sdecl = ctx["consent"].get(str(session or "")) or []
    if not session:
        checks.append(_check("player_consent", BLOCKED, "NO_SESSION_ID_FOR_CONSENT"))
        checks.append(_check("collection_context", BLOCKED, "NO_SESSION_ID_FOR_CONSENT"))
    elif not sdecl:
        checks.append(_check("player_consent", BLOCKED, "NO_CONSENT_DECLARATION"))
        checks.append(_check("collection_context", BLOCKED, "NO_CONSENT_DECLARATION"))
    elif len(sdecl) > 1:
        checks.append(_check("player_consent", FAIL, "CONFLICTING_CONSENT_DECLARATIONS"))
        checks.append(_check("collection_context", FAIL, "CONFLICTING_CONSENT_DECLARATIONS"))
    else:
        s = sdecl[0]
        missing = [k for k in CONSENT_REQUIRED if s.get(k) in (None, "", [])]
        parts = s.get("participants") if isinstance(s.get("participants"), list) else []
        undocumented = sum(1 for p in parts if not (isinstance(p, dict)
                                                    and p.get("consent_document_reference")))
        minors = sum(1 for p in parts if isinstance(p, dict) and p.get("minor") is True
                     and not p.get("guardian"))
        status = s.get("declaration_status")
        pc = _tri(s.get("participant_consent"))
        rights_says = (decls[0].get("player_consent_obtained") if decls else None)
        withdrawn = sum(1 for p in parts if _withdrawn(p))
        if missing or pc == "MALFORMED" or not parts:
            checks.append(_check("player_consent", FAIL, "CONSENT_DECLARATION_MALFORMED",
                                 missing=missing))
        elif withdrawn or _withdrawn(s):
            checks.append(_check("player_consent", FAIL, "CONSENT_WITHDRAWN",
                                 withdrawn_participants=withdrawn,
                                 session_withdrawn=_withdrawn(s)))
        elif status != "COMPLETE":
            checks.append(_check("player_consent", BLOCKED,
                                 "CONSENT_DECLARATION_NOT_COMPLETE:%s" % status))
        elif pc is False or undocumented or minors:
            checks.append(_check("player_consent", FAIL, "CONSENT_NOT_GIVEN_OR_UNDOCUMENTED",
                                 undocumented_participants=undocumented,
                                 minors_without_guardian=minors))
        elif pc == "UNKNOWN":
            checks.append(_check("player_consent", BLOCKED, "CONSENT_UNKNOWN"))
        elif rights_says is False:
            checks.append(_check("player_consent", FAIL,
                                 "CONTRADICTS_RIGHTS_DECLARATION_PLAYER_CONSENT_FALSE"))
        else:
            denied = [k for k in need["consent"] if s.get(k) is False]
            unknown = [k for k in need["consent"] if s.get(k) == "UNKNOWN"]
            if denied:
                checks.append(_check("player_consent", FAIL,
                                     "USE_NOT_CONSENTED:" + ",".join(denied)))
            elif unknown:
                checks.append(_check("player_consent", BLOCKED,
                                     "USE_CONSENT_UNKNOWN:" + ",".join(unknown)))
            else:
                checks.append(_check("player_consent", PASS))
        ctx_missing = [k for k in ("recording_owner", "recording_location", "recording_date")
                       if not s.get(k)]
        if ctx_missing:
            checks.append(_check("collection_context", FAIL, "COLLECTION_CONTEXT_INCOMPLETE",
                                 missing=ctx_missing))
        else:
            checks.append(_check("collection_context", PASS))
    # 7 storage: holding the bytes is permitted only under a valid rights declaration
    checks.append(_check("storage_permitted", PASS if rights_ok else BLOCKED,
                         None if rights_ok else "STORAGE_NEEDS_A_VALID_RIGHTS_DECLARATION"))
    # 8 reviewers
    needs_people = any(u in ("annotation", "training", "evaluation") for u in uses)
    rv = c.get("reviewers") or {}
    ann = list(rv.get("annotators") or [])
    adj = rv.get("adjudicator")
    if not needs_people:
        checks.append(_check("reviewer_authorization", NA))
    elif len(ann) < 2 or not adj:
        checks.append(_check("reviewer_authorization", BLOCKED,
                             "NEEDS_TWO_ANNOTATORS_AND_AN_ADJUDICATOR",
                             annotators=len(ann), adjudicator=bool(adj)))
    else:
        from src.stroke_temporal import governance as GV
        gov = ctx["gov"]
        problems = []
        p1 = [a for a in ann if gov.effective(a, GV.PASS_1)[0]]
        p2 = [a for a in ann if gov.effective(a, GV.PASS_2)[0]]
        if any(a not in p1 and a not in p2 for a in ann):
            problems.append("ANNOTATOR_NOT_AUTHORISED")
        if not p1 or not p2 or not any(x != y for x in p1 for y in p2):
            problems.append("NO_DISTINCT_PASS_1_AND_PASS_2_ANNOTATORS")
        if not gov.effective(adj, GV.ADJUDICATE)[0]:
            problems.append("ADJUDICATOR_NOT_AUTHORISED")
        if len(set(ann)) != len(ann) or adj in ann:
            problems.append("REVIEWERS_NOT_DISTINCT")
        checks.append(_check("reviewer_authorization", FAIL if problems else PASS,
                             ",".join(sorted(set(problems))) or None))
    # 9 annotation contract
    approval = ctx.get("contract_approval")
    want = c.get("annotation_contract_version")
    if not needs_people:
        checks.append(_check("annotation_contract", NA))
    elif not isinstance(approval, dict) or approval.get("status") != "APPROVED":
        checks.append(_check("annotation_contract", BLOCKED,
                             "ANNOTATION_CONTRACT_NOT_APPROVED"))
    elif not want or want != approval.get("contract_version") or (
            contract_version and want != contract_version):
        checks.append(_check("annotation_contract", FAIL, "CONTRACT_VERSION_MISMATCH"))
    else:
        checks.append(_check("annotation_contract", PASS))
    # 10 grouping
    checks.append(_check("match_grouping", PASS if c.get("group") else FAIL,
                         None if c.get("group") else "NO_MATCH_OR_SESSION_GROUP"))
    # 11 prior use (exact duplicate of footage the project already used)
    prior = ctx["prior_use"].get(sha) or {}
    usages = sorted(set(prior.get("usages") or []))
    part = c.get("partition")
    if usages and ("CONSUMED_FINAL_TEST" in usages or (part == "HELDOUT")):
        checks.append(_check("prior_use", FAIL, "PREVIOUSLY_USED:" + ",".join(usages)))
    elif usages:
        checks.append(_check("prior_use", PASS, None, previous_usages=usages))
    else:
        checks.append(_check("prior_use", PASS))
    # 12 near-duplicates: a recorded check is required; none is ever assumed
    nd = c.get("near_duplicate_check")
    if not isinstance(nd, dict) or not nd.get("method") or not nd.get("result"):
        checks.append(_check("near_duplicate", BLOCKED, "NEAR_DUPLICATE_CHECK_NOT_RECORDED"))
    elif nd.get("result") != "NONE_FOUND":
        checks.append(_check("near_duplicate", FAIL, "NEAR_DUPLICATE_FOUND"))
    else:
        checks.append(_check("near_duplicate", PASS))
    # 13 partition
    if not any(u in ("training", "evaluation") for u in uses):
        checks.append(_check("partition", NA))
    elif part not in PARTITIONS:
        checks.append(_check("partition", BLOCKED, "NO_PARTITION_ASSIGNED"))
    else:
        checks.append(_check("partition", PASS))
    statuses = [k["status"] for k in checks]
    verdict = FAIL if FAIL in statuses else BLOCKED if BLOCKED in statuses else PASS
    return {"candidate_id": c.get("candidate_id"), "source": source or None,
            "sha256_prefix": sha[:12] or None, "intended_uses": uses,
            "declaration_sha256_prefix": (decl_sha or "")[:12] or None,
            "rights_review_state": review.get("state"),
            # a decision made by a reviewer since revoked still stands (owner decision
            # 2026-10-12); the revocation is shown, never hidden
            "rights_reviewer_authorised_now": review.get("reviewer_authorised_now"),
            "verdict": verdict, "checks": checks}


def validate_set(candidates: Sequence[Dict[str, Any]], ctx: Optional[Dict[str, Any]] = None,
                 contract_version: Optional[str] = None) -> Dict[str, Any]:
    """Every candidate, plus the set-level leakage checks (duplicates, groups across splits)."""
    ctx = ctx or load_context()
    rows = [validate_candidate(c, ctx, contract_version) for c in candidates]
    shas = collections.Counter(str(c.get("content_sha256") or "").lower() for c in candidates)
    groups = collections.defaultdict(set)
    for c in candidates:
        if c.get("group") and c.get("partition"):
            groups[c["group"]].add(c["partition"])
    set_checks = []
    dup = sorted(s[:12] for s, n in shas.items() if s and n > 1)
    if dup:
        set_checks.append(_check("duplicate_in_candidate_set", FAIL, "SAME_BYTES_LISTED_TWICE",
                                 sha256_prefixes=dup))
    else:
        set_checks.append(_check("duplicate_in_candidate_set", PASS))
    spans = sorted(hashlib.sha256(str(g).encode()).hexdigest()[:10]
                   for g, ps in groups.items() if len(ps) > 1)
    if spans:
        set_checks.append(_check("group_partition_leakage", FAIL, "GROUP_SPANS_PARTITIONS",
                                 groups=spans))
    else:
        set_checks.append(_check("group_partition_leakage", PASS))
    for r, c in zip(rows, candidates):
        sha = str(c.get("content_sha256") or "").lower()
        if shas.get(sha, 0) > 1 or (c.get("group") and len(groups.get(c["group"], ())) > 1):
            r["verdict"] = FAIL
    verdicts = collections.Counter(r["verdict"] for r in rows)
    reasons = collections.Counter(k.get("reason") for r in rows for k in r["checks"]
                                  if k["status"] in (BLOCKED, FAIL) and k.get("reason"))
    ready = bool(rows) and verdicts.get(PASS, 0) == len(rows) and all(
        s["status"] == PASS for s in set_checks)
    return {"version": VERSION, "candidates": len(rows), "verdicts": dict(verdicts),
            "status": "READY" if ready else "BLOCKED", "set_checks": set_checks,
            "blocking_reasons": dict(reasons.most_common()), "rows": rows,
            "read_only": True,
            "approves_nothing": "no declaration, consent, reviewer or approval is created here"}

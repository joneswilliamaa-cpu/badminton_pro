"""
SYNTHETIC governance fixtures for the stroke readiness tests. Everything is written into a
temporary folder the caller owns: a reviewer registry of invented test identities, a permission
ledger whose grants cite `synthetic-test-fixture`, contract / requirements approvals, rights
declarations, consent, rights-review decisions. Nothing here touches a real record, and no real
person is named.
"""
from __future__ import annotations

import hashlib
import json
import os

from src.stroke_temporal import annotation_contract as AC
from src.stroke_temporal import data_readiness as DR
from src.stroke_temporal import governance as GV
from src.stroke_temporal import rights_review as RR

ISO = "2026-10-01T09:00:00+00:00"
REF = "synthetic-test-fixture"
ALL_USES = ["storage", "annotation", "training", "evaluation"]


def _person(rid, role="BADMINTON_DOMAIN_REVIEWER", status="ACTIVE", **over):
    p = {"reviewer_id": rid, "display_name": "Test %s" % rid, "role": role, "status": status,
         "registered_at": ISO, "scope": []}
    p.update(over)
    return p


def registry_doc():
    return {"registry_version": "reviewer_registry/2", "reviewers": [
        _person("ann1"), _person("ann2"), _person("ann3"), _person("adj1"),
        _person("rev1"), _person("own1", role="APPROVING_AUTHORITY"),
        _person("own2", role="APPROVING_AUTHORITY"),
        _person("old1", status="INACTIVE"), _person("anon", display_name="")]}


def write(d, name, doc):
    p = os.path.join(d, name)
    with open(p, "w", encoding="utf-8") as fh:
        if isinstance(doc, str):
            fh.write(doc)
        else:
            json.dump(doc, fh)
    return p


def sha(i):
    return hashlib.sha256(("video-%s" % i).encode()).hexdigest()


def rights_decl(s, **over):
    d = {"video_path": "<withheld>", "video_sha256": s, "declared_by": "Owner Person",
         "declared_at": ISO, "rights_basis": "SELF_RECORDED_OWN_EQUIPMENT",
         "rights_evidence": "recorded on own equipment", "commercial_training_permitted": True,
         "deployment_permitted": True, "derived_clip_redistribution_permitted": False,
         "third_party_upload_permitted": False, "player_consent_obtained": True,
         "player_consent_evidence": "signed forms on file"}
    d.update(over)
    return d


def consent_decl(session="s1", **over):
    d = {"session_id": session, "recording_owner": "Club", "recording_location": "Hall, City, X",
         "recording_date": "2026-10-01",
         "participants": [{"participant": "P1", "consent_document_reference": "doc-1"},
                          {"participant": "P2", "consent_document_reference": "doc-2"}],
         "video_rights_owner": "Club", "commercial_ml_training": True,
         "commercial_model_deployment": True, "temporal_annotation": True,
         "third_party_processing": False, "participant_consent": True,
         "consent_document_reference": "cabinet A", "restrictions": "none",
         "declaration_status": "COMPLETE"}
    d.update(over)
    return d


def _real_lists():
    r = json.load(open(DR.PATHS["rights"], encoding="utf-8"))
    return {"rights_basis_values": r["rights_basis_values"],
            "rights_basis_values_explicitly_not_accepted":
                r["rights_basis_values_explicitly_not_accepted"]}


def complete_criteria():
    """The proposed acceptance criteria with the owner-only values filled SYNTHETICALLY (test
    fixtures only - the real file keeps them null until the owner sets them)."""
    with open(os.path.join(os.path.dirname(DR.PATHS["rights"]),
                           "stroke_acceptance_criteria.proposed.json"), encoding="utf-8") as fh:
        doc = json.load(fh)
    doc["criteria"]["per_class_recall"]["floor"] = 0.5      # synthetic, tests only
    doc["criteria"]["abstention_rate"]["ceiling"] = 0.2     # synthetic, tests only
    return doc


def align_criteria(paths, policy):
    """Make a world's synthetic criteria agree with its synthetic minimums policy (the criteria
    validator rejects a held-out coverage that contradicts the policy)."""
    with open(paths["acceptance_criteria"], encoding="utf-8") as fh:
        doc = json.load(fh)
    held = set((policy.get("class_minimums") or {}).get("HELDOUT", {}).values())
    assert len(held) == 1, "a synthetic policy must use one held-out minimum for every class"
    es = doc["criteria"]["evaluation_set"]
    es["heldout_examples_per_class_minimum"] = held.pop()
    es["heldout_independent_sessions_minimum"] = \
        (policy.get("minimum_independent_sessions") or {}).get("HELDOUT")
    with open(paths["acceptance_criteria"], "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


def requirements_policy():
    with open(DR.PATHS["requirements"], encoding="utf-8") as fh:
        return json.load(fh)


def world(d, *, grants=True, approve_contract=True, declarations=None, consent=None,
          registry_videos=None, index=None, review_shas=None, registry=None):
    """A complete temporary record set. `review_shas`: content hashes to clear by a rights
    review decision (default: the three standard synthetic videos). The requirements policy and
    acceptance criteria are temporary copies; nothing is approved or frozen here."""
    decls = declarations if declarations is not None else [rights_decl(sha(i)) for i in range(3)]
    paths = {
        "reviewers": write(d, "reviewers.json", registry or registry_doc()),
        "ledger": os.path.join(d, "ledger.jsonl"),
        "contract_approvals": os.path.join(d, "contract_approvals.jsonl"),
        "rights_reviews": os.path.join(d, "rights_reviews.jsonl"),
        "requirements_approvals": os.path.join(d, "requirements_approvals.jsonl"),
        "dataset_approvals": os.path.join(d, "dataset_approvals.jsonl"),
        "rights": write(d, "rights.json", {**_real_lists(), "declarations": decls}),
        "consent": write(d, "consent.json", {"declarations": consent if consent is not None
                                             else [consent_decl()]}),
        "registry": write(d, "registry.json", {"videos": registry_videos or []}),
        "hash_index": write(d, "index.json", {"videos": index or {}}),
        "requirements": write(d, "requirements.json", requirements_policy()),
        "acceptance_criteria": write(d, "criteria.json", complete_criteria()),
        "heldout_freeze": os.path.join(d, "heldout_freeze.jsonl"),
    }
    gov = GV.Governance(paths["reviewers"], paths["ledger"])
    if grants:
        for rid, perm in (("ann1", GV.PASS_1), ("ann2", GV.PASS_2), ("ann3", GV.PASS_1),
                          ("ann3", GV.PASS_2), ("adj1", GV.ADJUDICATE),
                          ("own1", GV.CONTRACT_APPROVE), ("own1", GV.REQUIREMENTS_APPROVE),
                          ("rev1", GV.RIGHTS_REVIEW)):
            gov.grant(rid, perm, authorised_by=GV.OWNER, reference=REF, effective_from=ISO)
    if grants and approve_contract:
        AC.approve(AC.load(), approver="own1", reference=REF,
                   approvals_path=paths["contract_approvals"], registry_path=paths["reviewers"],
                   ledger_path=paths["ledger"])
    if grants:
        rr = RR.RightsReviews(paths["rights_reviews"], paths["reviewers"], paths["ledger"])
        by_sha = {x["video_sha256"]: x for x in decls if isinstance(x, dict)}
        for s in (review_shas if review_shas is not None else [sha(i) for i in range(3)]):
            if s in by_sha:
                rr.record(content_sha256=s, decision="RIGHTS_CLEARED", reviewer="rev1",
                          evidence_reference=REF, permitted_uses=ALL_USES,
                          declaration_sha256=RR.declaration_sha(by_sha[s]))
    return paths


def candidate(i=0, contract=None, **over):
    contract = contract or AC.load()
    c = {"candidate_id": "c%d" % i, "source": "FIRST_PARTY", "dataset": "club_sessions",
         "content_sha256": sha(i), "group": "match_%d" % i, "session_id": "s1",
         "intended_uses": list(ALL_USES), "partition": ("TRAIN", "DEV", "HELDOUT")[i % 3],
         "reviewers": {"annotators": ["ann1", "ann2"], "adjudicator": "adj1"},
         "annotation_contract_version": contract["contract_version"],
         "near_duplicate_check": {"method": "perceptual+sha", "result": "NONE_FOUND"}}
    c.update(over)
    return c


def record(cls=None, state=None, p=1, who="ann1", frame=100, vid=0, between=None,
           contract=None, blinding=None, **ev):
    contract = contract or AC.load()
    nine = [c["name"] for c in contract["classes"]]
    serves = ("high_serve", "flick_serve", "low_serve")
    lab = {"class_id": nine.index(cls) if cls else None, "class_name": cls,
           "review_state": state, "between": between or []}
    evidence = {"contact_visible": True, "flight_visible": True,
                "rally_opening": cls in serves if cls else "UNKNOWN",
                "camera_cut_in_window": False, "timestamp_reliable": True,
                "window_complete": True, "contact_uncertainty_s": 0.03}
    evidence.update(ev)
    return {"schema": AC.RECORD_SCHEMA, "contract_version": contract["contract_version"],
            "event": {"event_id": None, "video_sha256": sha(vid), "contact_frame": frame,
                      "contact_time_s": frame / 30.0, "time_source": "PTS_PYAV",
                      "contact_marked_by": "ANNOTATOR"},
            "pass": p, "reviewer_id": who, "label": lab, "evidence": evidence,
            # the labelling tool's attestation: no model output, and (for passes 1 and 2) the
            # other pass hidden. An adjudicator necessarily sees both passes.
            "blinding": blinding if blinding is not None else {
                "model_output_shown": False, "other_pass_shown": p == "ADJUDICATION"},
            "confidence": "HIGH", "created_at": ISO}

"""
Access to footage and actions, decided by the PROJECT's existing gates. Nothing here grants,
records or infers a right.

    video gate    src/stroke_temporal/data_readiness.validate_candidate, intended uses
                  `storage` + `annotation` (and, separately, + `training` for eligibility).
                  Annotating means holding the bytes, so the rights reviewer's decision must
                  name `storage` too: a file being present locally is never permission to keep it
    people        src/stroke_temporal/governance.Governance.effective: STROKE_ANNOTATE_PASS_1 /
                  STROKE_ANNOTATE_PASS_2 to annotate, STROKE_ADJUDICATE to review

ONE CHECK IS ADDED ON TOP OF THE PROJECT GATE (it can only make the verdict stricter):
    rights_reviewer_independence   the person whose decision cleared these bytes' rights is not
                                   assigned to annotate or adjudicate them (separation of duties)

THE GATE'S INPUT (the candidate) is built the way scripts/stroke_data_readiness.py builds it:
    from the project's own records: the bytes' sha256, the source family the records give them
        (content-hash index, rights registry, operator uploads), a default group;
    from the owner's candidate list (optional; written by the owner, never by this app): the
        facts no record can know - consent session, assigned annotators and adjudicator,
        near-duplicate check, contract version.
    Anything neither supplies stays EMPTY, so the gate BLOCKS. A file path, local possession, a
    repository or what the annotator types is never evidence.

FAIL CLOSED: any error while reading the records is a BLOCKED verdict naming the error.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from typing import Any, Dict, List, Optional, Sequence, Tuple

from four_player_annotation import settings as S

ANNOTATION_USES = ("storage", "annotation")
TRAINING_USES = ("storage", "annotation", "training")
PASS, BLOCKED, FAIL, NA = "PASS", "BLOCKED", "FAIL", "NOT_APPLICABLE"

_FP_CACHE: Dict[Tuple[str, int, int], str] = {}
_FP_LOCK = threading.Lock()


def fingerprint(path: str, fresh: bool = False) -> str:
    """sha256 of the file's bytes (`sha256_of_file_bytes/1`), the key every rights record uses.
    Cached per (path, size, mtime); the file is only read. `fresh` re-reads the bytes whatever
    the cache holds: an explicit rights check must catch bytes changed in place with their size
    and modification time restored."""
    st = os.stat(path)
    key = (os.path.abspath(path), st.st_size, st.st_mtime_ns)
    with _FP_LOCK:
        if not fresh and key in _FP_CACHE:
            return _FP_CACHE[key]
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 22), b""):
            h.update(chunk)
    sha = h.hexdigest()
    with _FP_LOCK:
        _FP_CACHE[key] = sha
    return sha


def _load_json(path: Optional[str]):
    if not path or not os.path.isfile(path):
        return None
    try:
        # utf-8-sig: an owner list saved by Windows tools starts with a BOM; the content, and
        # therefore the gate's decision, is the same either way
        with open(path, encoding="utf-8-sig") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return "UNREADABLE"


class RightsGate:
    """`paths` overrides the project's record paths (as data_readiness.load_context accepts);
    a synthetic world passes its own, nothing else does."""

    def __init__(self, paths: Optional[Dict[str, str]] = None,
                 owner_candidates_path: Optional[str] = None,
                 uploads_dir: Optional[str] = None):
        from src.stroke_temporal import data_readiness as DR
        self.paths = {**DR.PATHS, **(paths or {})}
        self.owner_candidates_path = owner_candidates_path
        self.uploads_dir = os.path.normcase(os.path.abspath(
            uploads_dir or os.path.join(S.ROOT, "outputs", "uploads")))

    # ------------------------------------------------------------------ the candidate
    def record_facts(self, sha: str, path: Optional[str]) -> Dict[str, Any]:
        """What the project's own records say about these bytes (source family, dataset)."""
        from src.stroke_temporal import data_readiness as DR
        idx = (DR._load(self.paths["hash_index"]) or {}).get("videos") or {}
        if sha in idx:
            rec = idx[sha] or {}
            return {"source": (rec.get("sources") or ["UNKNOWN"])[0],
                    "dataset": "registered_project_video", "known_from": "CONTENT_HASH_INDEX"}
        for v in (DR._load(self.paths["registry"]) or {}).get("videos") or []:
            if str(((v.get("file") or {}).get("sha256")) or "").lower() == sha:
                src = "BWF_TV" if "BWF" in str(v.get("source") or "").upper() \
                    else "EXTERNAL_UNVERIFIED"
                return {"source": src, "dataset": "external_validation_candidate",
                        "known_from": "RIGHTS_REGISTRY"}
        if path and os.path.normcase(os.path.abspath(path)).startswith(self.uploads_dir + os.sep):
            return {"source": "OPERATOR_UPLOAD", "dataset": "operator_upload",
                    "known_from": "UPLOADS_FOLDER"}
        return {"source": "UNREGISTERED_LOCAL_FILE", "dataset": "unregistered_local_file",
                "known_from": "NO_PROJECT_RECORD"}

    def owner_entry(self, sha: str) -> Tuple[Optional[Dict[str, Any]], List[str]]:
        doc = _load_json(self.owner_candidates_path)
        if doc is None:
            return None, ["NO_OWNER_CANDIDATE_LIST"]
        if doc == "UNREADABLE" or not isinstance(doc, dict):
            return None, ["OWNER_CANDIDATE_LIST_UNREADABLE"]
        rows = [c for c in doc.get("candidates") or []
                if isinstance(c, dict) and str(c.get("content_sha256") or "").lower() == sha]
        if not rows:
            return None, ["VIDEO_NOT_IN_OWNER_CANDIDATE_LIST"]
        if len(rows) > 1:
            return None, ["VIDEO_LISTED_MORE_THAN_ONCE_IN_OWNER_CANDIDATE_LIST"]
        return rows[0], []

    def candidate(self, sha: str, path: Optional[str], uses: Sequence[str]) -> Dict[str, Any]:
        facts = self.record_facts(sha, path)
        owner, notes = self.owner_entry(sha)
        c = {"candidate_id": "fpa_" + sha[:10], "content_sha256": sha,
             "source": facts["source"], "dataset": facts["dataset"],
             "group": "grp_" + sha[:10], "intended_uses": list(uses)}
        if owner:
            for k in ("session_id", "reviewers", "near_duplicate_check",
                      "annotation_contract_version", "group"):
                if owner.get(k) not in (None, "", [], {}):
                    c[k] = owner[k]
            # the records' source family wins: an owner list cannot re-label known footage
            if facts["known_from"] == "NO_PROJECT_RECORD":
                for k in ("source", "dataset"):
                    if owner.get(k):
                        c[k] = owner[k]
        c["_facts"] = {"known_from": facts["known_from"], "owner_list": notes or ["FOUND"]}
        return c

    # ------------------------------------------------------------------ the gate
    def check(self, sha: str, path: Optional[str], uses: Sequence[str] = ANNOTATION_USES
              ) -> Dict[str, Any]:
        from src.stroke_temporal import annotation_contract as AC
        from src.stroke_temporal import data_readiness as DR
        sha = str(sha or "").lower()
        try:
            cand = self.candidate(sha, path, uses)
            ctx = DR.load_context(self.paths)
            contract_version = AC.load(self.paths.get("contract", AC.CONTRACT_PATH)).get(
                "contract_version")
            row = DR.validate_candidate({k: v for k, v in cand.items() if k != "_facts"}, ctx,
                                        contract_version)
            evidence = self._evidence(sha, cand, ctx)
        except Exception as exc:                                      # noqa: BLE001
            return {"verdict": BLOCKED, "uses": list(uses), "sha256": sha,
                    "checks": [{"check": "rights_gate", "status": BLOCKED,
                                "reason": "RIGHTS_GATE_ERROR:%s" % type(exc).__name__}],
                    "reasons": ["RIGHTS_GATE_ERROR:%s" % type(exc).__name__],
                    "candidate": None}
        checks = list(row["checks"]) + [evidence.pop("independence")]
        statuses = [k["status"] for k in checks]
        # the added check can only make the project gate's verdict stricter, never looser
        verdict = FAIL if FAIL in statuses or row["verdict"] == FAIL else \
            BLOCKED if BLOCKED in statuses or row["verdict"] != PASS else PASS
        reasons = sorted({k.get("reason") or k["check"] for k in checks
                          if k["status"] in (BLOCKED, FAIL)})
        return {"verdict": verdict, "uses": list(uses), "sha256": sha,
                "checks": checks, "reasons": reasons,
                "candidate": {k: v for k, v in cand.items() if k != "_facts"},
                "candidate_facts": cand["_facts"], "evidence": evidence}

    @staticmethod
    def _evidence(sha: str, cand: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
        """What the authorization checklist shows beside the checks, read from the same records
        in the same pass: the declaration's sha256, the current rights decision and who made
        it, the contract approval, and each assigned person's permissions. Plus the separation
        check: whoever cleared these bytes' rights is not assigned to annotate or adjudicate
        them."""
        from src.stroke_temporal import governance as GV
        from src.stroke_temporal import rights_review as RR
        decls = ctx["rights"].get(sha) or []
        decl_sha = RR.declaration_sha(decls[0]) if len(decls) == 1 else None
        review = ctx["reviews"].current(sha, decl_sha)
        entry = next((e for e in ctx["reviews"].history(sha)
                      if e.get("entry_sha256") == review.get("entry_sha256")), {})
        rv = cand.get("reviewers") or {}
        assigned = [("annotator", a) for a in rv.get("annotators") or []] + \
            ([("adjudicator", rv["adjudicator"])] if rv.get("adjudicator") else [])
        people = [{"reviewer_id": rid, "assigned_as": role,
                   **{p: ctx["gov"].effective(rid, p)[1]
                      for p in (GV.PASS_1, GV.PASS_2, GV.ADJUDICATE)}}
                  for role, rid in assigned]
        reviewer = entry.get("reviewer")
        if review.get("state") != "DECIDED" or not reviewer:
            indep = {"check": "rights_reviewer_independence", "status": NA,
                     "reason": "NO_CURRENT_RIGHTS_DECISION"}
        elif any(GV._norm_identity(reviewer) == GV._norm_identity(rid) for _, rid in assigned):
            indep = {"check": "rights_reviewer_independence", "status": FAIL,
                     "reason": "RIGHTS_REVIEWER_IS_ASSIGNED_TO_THIS_VIDEO"}
        else:
            indep = {"check": "rights_reviewer_independence", "status": PASS}
        return {"declaration_sha256": decl_sha, "declarations_for_these_bytes": len(decls),
                "rights_review": {k: review.get(k) for k in (
                    "state", "reason", "decision", "permitted_uses", "reviewer_authorised_now")},
                "rights_reviewer": reviewer, "rights_decided_at": entry.get("decided_at"),
                "rights_evidence_reference": entry.get("evidence_reference"),
                "contract_approval": dict(ctx.get("contract_approval") or {}),
                "people": people, "independence": indep}

    # ------------------------------------------------------------------ people
    def person(self, rid: str, permission: str) -> Tuple[bool, str]:
        from src.stroke_temporal import governance as GV
        if not isinstance(rid, str) or not rid.strip():
            return False, "NO_IDENTITY_GIVEN"
        try:
            return GV.Governance(self.paths["reviewers"], self.paths["ledger"]).effective(
                rid.strip(), permission)
        except Exception as exc:                                      # noqa: BLE001
            return False, "GOVERNANCE_ERROR:%s" % type(exc).__name__

    def roles(self, rid: str, gate: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """What `rid` may do on the video `gate` was computed for."""
        from src.stroke_temporal import governance as GV
        p1 = self.person(rid, GV.PASS_1)
        p2 = self.person(rid, GV.PASS_2)
        adj = self.person(rid, GV.ADJUDICATE)
        cand = (gate or {}).get("candidate") or {}
        rv = cand.get("reviewers") or {}
        assigned_ann = rid in (rv.get("annotators") or [])
        assigned_adj = rid == rv.get("adjudicator")
        video_ok = (gate or {}).get("verdict") == PASS
        why_not_annotate = []
        if not video_ok:
            why_not_annotate.append("VIDEO_NOT_CLEARED_FOR_ANNOTATION")
        if not (p1[0] or p2[0]):
            why_not_annotate.append("NO_ANNOTATION_PERMISSION:%s" % p1[1])
        if not assigned_ann:
            why_not_annotate.append("NOT_AN_ASSIGNED_ANNOTATOR_FOR_THIS_VIDEO")
        why_not_review = []
        if not video_ok:
            why_not_review.append("VIDEO_NOT_CLEARED_FOR_ANNOTATION")
        if not adj[0]:
            why_not_review.append("NO_ADJUDICATION_PERMISSION:%s" % adj[1])
        if not assigned_adj:
            why_not_review.append("NOT_THE_ASSIGNED_ADJUDICATOR_FOR_THIS_VIDEO")
        return {"reviewer_id": rid, "annotate": not why_not_annotate,
                "review": not why_not_review, "why_not_annotate": why_not_annotate,
                "why_not_review": why_not_review,
                "permissions": {"STROKE_ANNOTATE_PASS_1": p1[1], "STROKE_ANNOTATE_PASS_2": p2[1],
                                "STROKE_ADJUDICATE": adj[1]}}

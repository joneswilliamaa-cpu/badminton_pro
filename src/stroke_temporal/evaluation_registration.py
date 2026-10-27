"""
Authoritative evaluation registration (`evaluation_registration/1`): the only record that may say
"these exact bytes are a HELD-OUT evaluation match for this frozen protocol".

WHY IT EXISTS
    The project gate (data_readiness check 13) needs a partition for the `evaluation` use, and no
    project record assigns one; the four-player gate deliberately never copies one from its
    unsigned owner list, and the frozen court-side evaluator accepts whatever partition a ground
    truth document declares about itself. A partition is a governance fact. Here it becomes one
    only through an append-only, hash-chained, anchored ledger entry that binds the evidence for
    it - and the evidence itself is never typed into the request: it is read from the record that
    owns it.

WHAT A REQUEST NAMES (written by the person running the registration; canonical JSON, hashed)
    video_sha256, video_bytes      the exact bytes (confirmed by re-reading the file at REGISTER)
    source, dataset                the source family claimed for the footage
    session_id, match_group        the consent session and the match it records
    purpose, protocol_sha256       an authorised evaluation purpose, bound to its frozen protocol
    partition                      HELDOUT (the only designation this ledger records)
    reviewers                      pass_1, pass_2, adjudicator (ids)
    near_duplicate_check           method, result, checked_by, checked_at
    annotation_contract_version, registrant

WHERE EACH FACT IS PROVED (independent evidence; the request only names)
    rights            the rights-review ledger's CURRENT decision for these bytes and their single
                      declaration: RIGHTS_CLEARED, permitting every use of the purpose; decided by
                      a DATASET_RIGHTS_REVIEW holder who is none of the people below
    consent           the session's consent declaration, complete and not withdrawn, covering the
                      purpose's uses (data_readiness decides, with its rules unchanged)
    people            the permission ledger (PASS_1 / PASS_2 / ADJUDICATE, distinct people), and
                      an AUTHENTICATED attestation from every person named, over this request
    match holdout     no use of these bytes in EITHER prior-use registry (below); no other video of
                      the session with a prior use; one session <-> one match group in this ledger;
                      a near-duplicate check by someone other than the registrant; an approval by
                      a STROKE_REQUIREMENTS_APPROVE holder who is none of the people above
    protocol          the frozen manifest (sidecar hash matching) names this protocol sha256, and
                      no final read has happened
    all of it         data_readiness.validate_candidate for the purpose's uses must PASS every check

THE TWO PRIOR-USE REGISTRIES, AND THEIR CONFLICTS
    usage registry   outputs/contact_stroke/data_usage_registry.jsonl - authoritative, chained;
                     units keyed by a dataset's match name or by sha256
    content index    outputs/contact_stroke/production_readiness/registered_video_hashes.json -
                     DERIVED from the usage registry by hashing the dataset files, so a match-name
                     unit can be found by content
    Registration is refused, pending an authorised resolution, when: either registry reports a use
    of these bytes; they disagree about the uses; the index was built from a different number of
    registry entries (stale); the index could not hash some units (incomplete); either chain is
    broken; either file is unreadable. Nothing here edits either registry.

ORDER: RECORDS BEFORE BYTES
    The file is read (fingerprinted) only after the records show these bytes cleared for the
    purpose. A rights-blocked file is never opened, not even to hash it.

AUTHENTICATION
    Every act needs attestations checked by a VERIFIER: (identity, statement_sha256, attestation)
    -> (ok, reason). The default verifier refuses everything (NO_AUTHENTICATION_PROVIDER): the
    project has no authenticated identity today, so no registration can be made until the owner
    supplies a provider. A typed id is never accepted as proof of who acted.

THE LEDGER (config/evaluation_registrations.jsonl - not shipped, never created by checks)
    APPROVE    request + request_sha256, approver, authorisation reference, evidence snapshot
    REGISTER   request_sha256, approval entry, registrant, evidence snapshot incl. the bytes check
    WITHDRAW   the registration (or approval) it ends, actor, reason, evidence reference
    status() re-validates a registration against the CURRENT records every time: a withdrawn
    consent, an invalidated rights decision, a new prior use or changed bytes make it INVALIDATED
    with no ledger entry needed.

REGISTRATION IS NOT ELIGIBILITY. A valid registration is one prerequisite. Evaluation also needs
adjudicated ground truth, approved acceptance criteria, frozen perception records and the frozen
protocol's own checks - none of which this module decides.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from src.contact_events import data_usage as DU
from src.stroke_temporal import data_readiness as DR
from src.stroke_temporal import governance as GV

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCHEMA = "evaluation_registration/1"
REQUEST_SCHEMA = "evaluation_registration_request/1"
APPROVE, REGISTER, WITHDRAW = "APPROVE", "REGISTER", "WITHDRAW"
HELDOUT = "HELDOUT"
APPROVE_PERMISSION = GV.REQUIREMENTS_APPROVE
VALIDATION_DIR = os.path.join(ROOT, "outputs", "court_side_attribution", "validation")
PATHS = {**DR.PATHS,
         "registrations": os.path.join(ROOT, "config", "evaluation_registrations.jsonl"),
         "usage_registry": DU.REGISTRY,
         "freeze_manifest": os.path.join(VALIDATION_DIR, "freeze_manifest.json"),
         "final_access_log": os.path.join(VALIDATION_DIR, "final_access_log.jsonl"),
         # optional: an owner candidate list, used ONLY to find more reasons to refuse
         "owner_candidates": None}
PURPOSES = {"court_side_attribution_validation": {
    "uses": ("storage", "annotation", "evaluation"),
    "freeze_manifest": "freeze_manifest", "final_access_log": "final_access_log"}}
REVIEWER_ROLES = ("pass_1", "pass_2", "adjudicator")
APPROVAL_ROLES = ("registrant", "approver") + REVIEWER_ROLES + ("near_duplicate_checker",)
REQUEST_FIELDS = ("schema", "video_sha256", "video_bytes", "source", "dataset", "session_id",
                  "match_group", "purpose", "protocol_sha256", "partition", "reviewers",
                  "near_duplicate_check", "annotation_contract_version", "registrant")
STATE_REGISTERED, STATE_INVALIDATED = "REGISTERED_HELDOUT", "INVALIDATED"
STATE_NONE, STATE_WITHDRAWN, STATE_BROKEN = "NOT_REGISTERED", "WITHDRAWN", "LEDGER_BROKEN"
ELIGIBILITY_NOTE = ("registration is one prerequisite of evaluation; eligibility also needs "
                    "adjudicated ground truth, approved acceptance criteria, frozen perception "
                    "records and the frozen protocol's own checks, none decided here")

Verifier = Callable[[str, str, Any], Tuple[bool, str]]


class RegistrationRefused(ValueError):
    def __init__(self, problems: Sequence[str]):
        self.problems = list(problems)
        super().__init__("; ".join(self.problems) or "REFUSED")


def no_provider(identity: str, statement_sha256: str, attestation: Any) -> Tuple[bool, str]:
    """The default verifier: no authenticated identity exists in the project."""
    return False, "NO_AUTHENTICATION_PROVIDER"


def canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def request_sha(request: Dict[str, Any]) -> str:
    return hashlib.sha256(canonical(request).encode("utf-8")).hexdigest()


def statement_sha(subject_sha256: str, role: str, identity: str, act: str) -> str:
    """What an attestation signs: one person, in one role, doing one act on one subject."""
    return hashlib.sha256(canonical({"schema": SCHEMA, "subject_sha256": subject_sha256,
                                     "role": role, "identity": identity, "act": act})
                          .encode("utf-8")).hexdigest()


def _is_sha(v: Any) -> bool:
    return isinstance(v, str) and len(v) == 64 and all(c in "0123456789abcdef" for c in v)


def _iso(v: Any) -> bool:
    if not isinstance(v, str) or not v.strip():
        return False
    try:
        datetime.datetime.fromisoformat(v.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False


def _file_sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def request_problems(req: Any) -> List[str]:
    """The request's own shape. Nothing here is evidence: it only says what is asked."""
    if not isinstance(req, dict):
        return ["REQUEST_INVALID:NOT_AN_OBJECT"]
    out = ["REQUEST_INVALID:MISSING:%s" % k for k in REQUEST_FIELDS if k not in req]
    extra = sorted(set(req) - set(REQUEST_FIELDS))
    if extra:
        out.append("REQUEST_INVALID:UNKNOWN_FIELDS:%s" % ",".join(extra))
    if req.get("schema") != REQUEST_SCHEMA:
        out.append("REQUEST_INVALID:SCHEMA")
    if not _is_sha(req.get("video_sha256")):
        out.append("REQUEST_INVALID:VIDEO_SHA256")
    b = req.get("video_bytes")
    if not isinstance(b, int) or isinstance(b, bool) or b <= 0:
        out.append("REQUEST_INVALID:VIDEO_BYTES")
    for k in ("source", "dataset", "session_id", "match_group", "registrant",
              "annotation_contract_version"):
        if not isinstance(req.get(k), str) or not req.get(k, "").strip():
            out.append("REQUEST_INVALID:%s" % k.upper())
    if req.get("purpose") not in PURPOSES:
        out.append("PURPOSE_NOT_AUTHORISED")
    if not _is_sha(req.get("protocol_sha256")):
        out.append("REQUEST_INVALID:PROTOCOL_SHA256")
    if req.get("partition") != HELDOUT:
        out.append("PARTITION_MUST_BE_HELDOUT")
    rv = req.get("reviewers")
    if not isinstance(rv, dict) or set(rv) != set(REVIEWER_ROLES) or any(
            not isinstance(rv.get(r), str) or not rv[r].strip() for r in REVIEWER_ROLES):
        out.append("REQUEST_INVALID:REVIEWERS")
    nd = req.get("near_duplicate_check")
    if not isinstance(nd, dict) or not str(nd.get("method") or "").strip() or \
            not str(nd.get("result") or "").strip() or \
            not str(nd.get("checked_by") or "").strip() or not _iso(nd.get("checked_at")):
        out.append("REQUEST_INVALID:NEAR_DUPLICATE_CHECK")
    return out


# ------------------------------------------------------------------ the registrar
class Registrar:
    def __init__(self, paths: Optional[Dict[str, Optional[str]]] = None,
                 verifier: Optional[Verifier] = None, provider_name: Optional[str] = None,
                 anchor_dir: Optional[str] = None):
        self.paths = {**PATHS, **(paths or {})}
        self.verifier = verifier or no_provider
        self.provider_name = (provider_name or "UNNAMED_PROVIDER") if verifier else None
        self.log = GV.ChainedLog(self.paths["registrations"], anchor_dir)

    # -------------------------------------------------------------- ledger reading
    def entries(self) -> List[Dict[str, Any]]:
        return self.log.entries()

    def _withdrawn(self, rows) -> set:
        return {e.get("target_entry_sha256") for e in rows if e.get("action") == WITHDRAW}

    def active(self, action: str, rows=None) -> List[Dict[str, Any]]:
        rows = self.entries() if rows is None else rows
        gone = self._withdrawn(rows)
        return [e for e in rows if e.get("action") == action and e["entry_sha256"] not in gone]

    def _used_approvals(self, rows) -> set:
        """An approval is spent by the registration that cites it, even if that registration is
        later withdrawn: a withdrawn match needs a NEW approval to be registered again."""
        return {e.get("approval_entry_sha256") for e in rows if e.get("action") == REGISTER}

    def approval_for(self, request_sha256: str, rows=None) -> Optional[Dict[str, Any]]:
        rows = self.entries() if rows is None else rows
        used = self._used_approvals(rows)
        ok = [e for e in self.active(APPROVE, rows) if e.get("request_sha256") == request_sha256
              and e["entry_sha256"] not in used]
        return ok[-1] if ok else None

    def registration_for(self, video_sha256: str, rows=None) -> Optional[Dict[str, Any]]:
        ok = [e for e in self.active(REGISTER, rows) if e.get("video_sha256") == video_sha256]
        return ok[-1] if ok else None

    # -------------------------------------------------------------- the checks
    def check(self, req: Dict[str, Any], *, act: str,
              attestations: Optional[Dict[str, Any]] = None, approver: Optional[str] = None,
              video_path: Optional[str] = None) -> Dict[str, Any]:
        """Every reason the act may not happen; [] problems when it may. Read-only."""
        res = {"request_sha256": request_sha(req) if isinstance(req, dict) else None,
               "problems": [], "evidence": {}, "bytes_checked": False}
        p, ev = res["problems"], res["evidence"]
        p += request_problems(req)
        if p:
            return res
        purpose = PURPOSES[req["purpose"]]
        p += self._protocol(req, purpose, ev)
        ctx = DR.load_context(self.paths)
        p += self._project_gate(req, purpose, ctx, ev)
        p += self._people(req, ctx, ev, approver, act)
        p += self._prior_use(req["video_sha256"], ev)
        p += self._holdout(req, ev, act)
        if act in (APPROVE, REGISTER):
            p += self._authentication(req, res["request_sha256"], attestations or {}, act,
                                      approver)
        if video_path is not None:
            if not ev.get("rights_cleared_for_purpose"):
                ev["bytes"] = "NOT_READ: the records do not clear these bytes for the purpose"
            elif not os.path.isfile(video_path):
                p.append("VIDEO_FILE_MISSING")
            else:
                size, sha = os.path.getsize(video_path), _file_sha(video_path)
                res["bytes_checked"] = True
                ev["bytes"] = {"sha256": sha, "size": size}
                if sha != req["video_sha256"]:
                    p.append("BYTES_CHANGED: the file is not the requested bytes")
                if size != req["video_bytes"]:
                    p.append("BYTES_SIZE_MISMATCH")
        elif act == REGISTER:
            p.append("BYTES_NOT_CHECKED: registration re-reads the file")
        return res

    def _protocol(self, req, purpose, ev) -> List[str]:
        mp = self.paths[purpose["freeze_manifest"]]
        if not mp or not os.path.isfile(mp):
            return ["PROTOCOL_NOT_FROZEN"]
        raw = open(mp, "rb").read()
        side = mp + ".sha256"
        out = []
        if not os.path.isfile(side) or open(side, encoding="utf-8").read().strip() != \
                hashlib.sha256(raw).hexdigest():
            out.append("FREEZE_MANIFEST_SIDECAR_MISMATCH")
        try:
            man = json.loads(raw.decode("utf-8"))
        except ValueError:
            return out + ["FREEZE_MANIFEST_UNREADABLE"]
        proto = (man.get("protocol") or {}).get("sha256")
        if proto != req["protocol_sha256"]:
            out.append("PROTOCOL_SHA256_MISMATCH")
        log = self.paths[purpose["final_access_log"]]
        if log and os.path.isfile(log) and any(l.strip() for l in open(log, encoding="utf-8")):
            out.append("PROTOCOL_FINAL_READ_ALREADY_HAPPENED")
        ev["protocol"] = {"sha256": proto, "manifest_sha256": hashlib.sha256(raw).hexdigest()}
        return out

    def _project_gate(self, req, purpose, ctx, ev) -> List[str]:
        """The project's own per-video gate for the purpose's uses; its rules, unchanged."""
        from src.stroke_temporal import annotation_contract as AC
        from src.stroke_temporal import rights_review as RR
        sha, rv = req["video_sha256"], req["reviewers"]
        cand = {"candidate_id": "evreg_" + sha[:10], "content_sha256": sha,
                "source": req["source"], "dataset": req["dataset"],
                "group": req["match_group"], "session_id": req["session_id"],
                "intended_uses": list(purpose["uses"]),
                "reviewers": {"annotators": [rv["pass_1"], rv["pass_2"]],
                              "adjudicator": rv["adjudicator"]},
                "near_duplicate_check": {k: req["near_duplicate_check"][k]
                                         for k in ("method", "result")},
                "annotation_contract_version": req["annotation_contract_version"],
                # the designation being REQUESTED; the gate's own prior-use rule is stricter for
                # HELDOUT. It proves nothing by itself: only the ledger entry does
                "partition": HELDOUT}
        try:
            version = AC.load(self.paths.get("contract", AC.CONTRACT_PATH)).get(
                "contract_version")
        except (OSError, ValueError):
            version = None
        row = DR.validate_candidate(cand, ctx, version)
        out = ["PROJECT_GATE:%s:%s" % (k["check"], k.get("reason") or k["status"])
               for k in row["checks"] if k["status"] not in (DR.PASS, DR.NA)]
        decls = ctx["rights"].get(sha) or []
        decl = RR.declaration_sha(decls[0]) if len(decls) == 1 else None
        cur = ctx["reviews"].current(sha, decl)
        entry = next((e for e in ctx["reviews"].history(sha)
                      if e.get("entry_sha256") == cur.get("entry_sha256")), {})
        cons = ctx["consent"].get(req["session_id"]) or []
        ev["rights"] = {"decision_entry_sha256": cur.get("entry_sha256"),
                        "declaration_sha256": decl, "decision": cur.get("decision"),
                        "permitted_uses": cur.get("permitted_uses"),
                        "reviewer": entry.get("reviewer")}
        ev["consent_declaration_sha256"] = hashlib.sha256(canonical(cons[0]).encode()) \
            .hexdigest() if len(cons) == 1 else None
        ev["project_gate"] = row["verdict"]
        ev["rights_cleared_for_purpose"] = bool(
            cur.get("state") == "DECIDED" and cur.get("decision") == "RIGHTS_CLEARED" and
            decl and set(purpose["uses"]) <= set(cur.get("permitted_uses") or []) and
            not ctx["findings"].get(sha))
        return out

    def _people(self, req, ctx, ev, approver, act) -> List[str]:
        rv, nd = req["reviewers"], req["near_duplicate_check"]
        people = {"registrant": req["registrant"], "pass_1": rv["pass_1"],
                  "pass_2": rv["pass_2"], "adjudicator": rv["adjudicator"]}
        if approver is not None:
            people["approver"] = approver
        out = []
        names = list(people.values())
        if len(set(names)) != len(names):
            out.append("ROLES_NOT_DISTINCT: registrant, approver, both annotators and the "
                       "adjudicator must be different people")
        checker = nd["checked_by"]
        if checker in (req["registrant"], approver):
            out.append("NEAR_DUPLICATE_CHECK_NOT_INDEPENDENT")
        rights_reviewer = (ev.get("rights") or {}).get("reviewer")
        if rights_reviewer and rights_reviewer in set(names) | {checker}:
            out.append("RIGHTS_REVIEWER_NOT_INDEPENDENT")
        reg = GV.load_registry(self.paths["reviewers"])
        named = [("registrant", req["registrant"]), ("near_duplicate_checker", checker)]
        if approver is not None:
            named.append(("approver", approver))
        for role, rid in named:
            r = reg.get(rid) or {}
            if r.get("status") != "ACTIVE" or not r.get("display_name") or \
                    not r.get("registered_at"):
                out.append("NOT_A_REGISTERED_PERSON:%s" % role)
        if approver is not None:
            ok, why = ctx["gov"].effective(approver, APPROVE_PERMISSION)
            ev["approver_authorised_now"] = ok
            # at status time an approval by a since-revoked approver still stands, shown, never
            # hidden - the project's rule for rights decisions (owner decision 2026-10-12)
            if not ok and act != "STATUS":
                out.append("APPROVER_NOT_AUTHORISED:%s" % why)
        elif act in (APPROVE, REGISTER):
            out.append("NO_APPROVER")
        ev["people"] = {**people, "near_duplicate_checker": checker}
        return out

    def prior_use(self, video_sha256: str) -> Dict[str, Any]:
        """Both registries' view of these bytes, and every way they fail to give one answer."""
        problems, a, b = [], set(), set()
        try:
            idx = json.load(open(self.paths["hash_index"], encoding="utf-8"))
            videos = idx["videos"]
        except (OSError, ValueError, KeyError, TypeError):
            return {"problems": ["CONTENT_INDEX_UNREADABLE"], "content_index": None,
                    "usage_registry": None}
        try:
            rows = DU.entries(self.paths["usage_registry"])
            chain = DU.verify_chain(self.paths["usage_registry"])
            table = DU.used(self.paths["usage_registry"])
        except (OSError, ValueError, KeyError):
            return {"problems": ["USAGE_REGISTRY_UNREADABLE"], "content_index": None,
                    "usage_registry": None}
        if chain:
            problems.append("USAGE_REGISTRY_CHAIN_BROKEN")
        if idx.get("chain_problems"):
            problems.append("CONTENT_INDEX_BUILT_FROM_A_BROKEN_REGISTRY")
        if idx.get("registry_entries") != len(rows):
            problems.append("REGISTRIES_OUT_OF_SYNC: index built from %s entries, registry has "
                            "%d" % (idx.get("registry_entries"), len(rows)))
        if idx.get("missing_files"):
            problems.append("CONTENT_INDEX_INCOMPLETE:%d" % len(idx["missing_files"]))
        rec = videos.get(video_sha256) or {}
        a = set(rec.get("usages") or [])
        refs = set(rec.get("video_key_refs") or [])
        for key, uses in table.items():
            _src, video, _iv = key.split("|", 2)
            if video == video_sha256 or hashlib.sha256(video.encode()).hexdigest()[:12] in refs:
                b |= set(uses)
        if a:
            problems.append("PRIOR_USE:CONTENT_INDEX:%s" % ",".join(sorted(a)))
        if b:
            problems.append("PRIOR_USE:USAGE_REGISTRY:%s" % ",".join(sorted(b)))
        if a != b:
            problems.append("REGISTRIES_DISAGREE: content index %s, usage registry %s"
                            % (sorted(a), sorted(b)))
        return {"problems": problems, "content_index": sorted(a), "usage_registry": sorted(b),
                "index_registry_entries": idx.get("registry_entries"),
                "registry_entries": len(rows),
                "registry_head_sha256": rows[-1].get("entry_sha256") if rows else None}

    def _prior_use(self, sha, ev) -> List[str]:
        pu = self.prior_use(sha)
        ev["prior_use"] = {k: v for k, v in pu.items() if k != "problems"}
        return list(pu["problems"])

    def _holdout(self, req, ev, act) -> List[str]:
        out = []
        if self.log.verify():
            return ["LEDGER_BROKEN"]
        rows = self.entries()
        sha, sess, grp = req["video_sha256"], req["session_id"], req["match_group"]
        for e in self.active(REGISTER, rows):
            if e.get("video_sha256") == sha:
                if act in (APPROVE, REGISTER):
                    out.append("ALREADY_REGISTERED")
                continue
            if e.get("session_id") == sess and e.get("match_group") != grp:
                out.append("SESSION_REGISTERED_UNDER_ANOTHER_MATCH_GROUP")
            if e.get("match_group") == grp and e.get("session_id") != sess:
                out.append("MATCH_GROUP_BELONGS_TO_ANOTHER_SESSION")
        owners = self.paths.get("owner_candidates")
        if owners and os.path.isfile(owners):
            try:
                cands = (json.load(open(owners, encoding="utf-8-sig")) or {}).get(
                    "candidates") or []
            except ValueError:
                cands = []
                out.append("OWNER_LIST_UNREADABLE")
            for c in cands:
                if not isinstance(c, dict):
                    continue
                other = str(c.get("content_sha256") or "").lower()
                if c.get("session_id") == sess and other != sha:
                    if c.get("group") not in (None, grp):
                        out.append("SESSION_GROUP_INCONSISTENT_IN_OWNER_LIST")
                    if _is_sha(other) and [x for x in self.prior_use(other)["problems"]
                                           if x.startswith("PRIOR_USE")]:
                        out.append("SESSION_HAS_PRIOR_USE:%s" % other[:12])
        ev["holdout"] = {"session_id": sess, "match_group": grp,
                         "near_duplicate_check": dict(req["near_duplicate_check"])}
        return sorted(set(out))

    def _authentication(self, req, rsha, attestations, act, approver) -> List[str]:
        if act == APPROVE:
            roles = {"registrant": req["registrant"], "near_duplicate_checker":
                     req["near_duplicate_check"]["checked_by"], **req["reviewers"]}
            if approver is not None:
                roles["approver"] = approver
        else:
            roles = {"registrant": req["registrant"]}
        out = []
        for role in sorted(roles):
            ok, why = self.verifier(roles[role], statement_sha(rsha, role, roles[role], act),
                                    attestations.get(role))
            if not ok:
                out.append("NOT_AUTHENTICATED:%s:%s" % (role, why))
        return out

    # -------------------------------------------------------------- the acts
    def approve(self, req: Dict[str, Any], *, approver: str, attestations: Dict[str, Any],
                authorisation_reference: str,
                video_path: Optional[str] = None) -> Dict[str, Any]:
        """The approver's decision that this request may be registered. Appends APPROVE."""
        if not isinstance(authorisation_reference, str) or not authorisation_reference.strip():
            raise RegistrationRefused(["NO_AUTHORISATION_REFERENCE"])
        res = self.check(req, act=APPROVE, attestations=attestations, approver=approver,
                         video_path=video_path)
        if res["problems"]:
            raise RegistrationRefused(res["problems"])
        GV.Governance(self.paths["reviewers"], self.paths["ledger"]).assert_registry_sound()
        return self.log.append({"registration_version": SCHEMA, "action": APPROVE,
                                "request_sha256": res["request_sha256"], "request": req,
                                "approver": approver,
                                "authorisation_reference": authorisation_reference.strip(),
                                "authenticated_by": self.provider_name,
                                "evidence": res["evidence"]})

    def register(self, req: Dict[str, Any], *, attestations: Dict[str, Any],
                 video_path: str) -> Dict[str, Any]:
        """Append REGISTER: an approved request whose evidence still holds and whose file is
        still the requested bytes."""
        rsha = request_sha(req) if isinstance(req, dict) else None
        if self.log.verify():
            raise RegistrationRefused(["LEDGER_BROKEN"])
        approval = self.approval_for(rsha) if rsha else None
        if approval is None:
            raise RegistrationRefused(["NO_APPROVAL_FOR_THIS_REQUEST"])
        res = self.check(req, act=REGISTER, attestations=attestations,
                         approver=approval["approver"], video_path=video_path)
        if res["problems"]:
            raise RegistrationRefused(res["problems"])
        if not res["bytes_checked"]:
            raise RegistrationRefused(["BYTES_NOT_CHECKED"])
        GV.Governance(self.paths["reviewers"], self.paths["ledger"]).assert_registry_sound()
        return self.log.append({"registration_version": SCHEMA, "action": REGISTER,
                                "request_sha256": rsha,
                                "approval_entry_sha256": approval["entry_sha256"],
                                "video_sha256": req["video_sha256"],
                                "session_id": req["session_id"],
                                "match_group": req["match_group"], "purpose": req["purpose"],
                                "protocol_sha256": req["protocol_sha256"],
                                "partition": HELDOUT, "registrant": req["registrant"],
                                "authenticated_by": self.provider_name,
                                "evidence": res["evidence"]})

    def withdraw(self, video_sha256: str, *, actor: str, attestation: Any, reason: str,
                 evidence_reference: str) -> Dict[str, Any]:
        """End a registration (or a not-yet-used approval). Always possible for an authorised,
        authenticated approver, whatever else has changed."""
        if self.log.verify():
            raise RegistrationRefused(["LEDGER_BROKEN"])
        rows = self.entries()
        target = self.registration_for(video_sha256, rows)
        if target is None:
            used = self._used_approvals(rows)
            appr = [e for e in self.active(APPROVE, rows)
                    if (e.get("request") or {}).get("video_sha256") == video_sha256 and
                    e["entry_sha256"] not in used]
            target = appr[-1] if appr else None
        if target is None:
            raise RegistrationRefused(["NOTHING_ACTIVE_TO_WITHDRAW"])
        out = []
        if not isinstance(reason, str) or not reason.strip() or \
                not isinstance(evidence_reference, str) or not evidence_reference.strip():
            out.append("A_WITHDRAWAL_NEEDS_A_REASON_AND_AN_EVIDENCE_REFERENCE")
        ok, why = GV.Governance(self.paths["reviewers"], self.paths["ledger"]).effective(
            actor, APPROVE_PERMISSION)
        if not ok:
            out.append("WITHDRAWER_NOT_AUTHORISED:%s" % why)
        ok, why = self.verifier(actor, statement_sha(target["entry_sha256"], "withdrawer",
                                                     actor, WITHDRAW), attestation)
        if not ok:
            out.append("NOT_AUTHENTICATED:withdrawer:%s" % why)
        if out:
            raise RegistrationRefused(out)
        return self.log.append({"registration_version": SCHEMA, "action": WITHDRAW,
                                "target_entry_sha256": target["entry_sha256"],
                                "video_sha256": video_sha256, "actor": actor,
                                "reason": reason.strip(),
                                "evidence_reference": evidence_reference.strip(),
                                "authenticated_by": self.provider_name})

    # -------------------------------------------------------------- the answer consumers read
    def status(self, video_sha256: str, video_path: Optional[str] = None) -> Dict[str, Any]:
        """The held-out designation of these bytes, re-validated against the current records.
        `partition` is HELDOUT only for a REGISTERED_HELDOUT state; nothing else assigns it."""
        base = {"video_sha256": video_sha256, "partition": None, "evaluation_eligible": False,
                "eligibility_note": ELIGIBILITY_NOTE}
        if self.log.verify():
            return {**base, "state": STATE_BROKEN, "problems": ["LEDGER_BROKEN"]}
        rows = self.entries()
        reg = self.registration_for(video_sha256, rows)
        if reg is None:
            ever = any(e.get("action") == REGISTER and e.get("video_sha256") == video_sha256
                       for e in rows)
            return {**base, "state": STATE_WITHDRAWN if ever else STATE_NONE, "problems": []}
        approval = next((e for e in rows if e["entry_sha256"] == reg["approval_entry_sha256"]),
                        None)
        if approval is None or approval["entry_sha256"] in self._withdrawn(rows):
            return {**base, "state": STATE_INVALIDATED,
                    "problems": ["APPROVAL_MISSING_OR_WITHDRAWN"],
                    "registration_entry_sha256": reg["entry_sha256"]}
        res = self.check(approval["request"], act="STATUS", approver=approval["approver"],
                         video_path=video_path)
        problems = list(res["problems"])
        state = STATE_INVALIDATED if problems else STATE_REGISTERED
        return {**base, "state": state, "problems": problems,
                "partition": HELDOUT if state == STATE_REGISTERED else None,
                "registration_entry_sha256": reg["entry_sha256"],
                "bytes_rechecked": res["bytes_checked"]}

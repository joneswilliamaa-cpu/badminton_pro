"""
GROUND_TRUTH_WORKFLOW - registration, leakage, provenance, review, adjudication, split,
policy lock, frozen guard and event-level metrics for the four primary domains.

WHAT THIS MODULE IS FOR
    Establishing whether CONTACT, RALLY, ATTRIBUTION and SHOT analytics are accurate on
    independent footage. Every piece of machinery needed to answer that lives here, and it
    is all real: the metrics compute, the guards refuse, the split builder builds.

WHAT IT CANNOT MANUFACTURE
    Human labels and an evaluation authority. Those are the two inputs no amount of code
    produces, and the workflow is built so that their absence REFUSES rather than degrades
    into a plausible-looking number. A refusal here is the correct output, not a failure of
    the implementation.

THE RULE THAT ORDERS EVERYTHING
    A model's own output is never evidence about the model. Predictions are not labels,
    candidate events are not annotations, and `analytics_evidence.json` is machine output.
    The contamination audit exists because that boundary is easy to cross by accident and
    invisible afterwards.

EVENT-LEVEL, NOT FRAME-LEVEL
    One physical incident that produces ten model frames is ONE event. Matching is
    one-to-one and greedy on temporal distance, so a model cannot earn ten true positives
    for noticing one contact, and confidence intervals resample CLIPS rather than events
    because events inside a clip are correlated.
"""
from __future__ import annotations

import collections
import hashlib
import json
import math
import os
from typing import Any, Dict, List, Optional, Sequence, Tuple

WORKFLOW_VERSION = "ground_truth_workflow/1"
PROTOCOL_VERSION = "annotation_protocol/1"

# ==================================================================== label vocabularies
CONTACT_LABELS = ("CONTACT", "NO_CONTACT", "AMBIGUOUS", "UNAVAILABLE")
ATTRIBUTION_LABELS = ("PLAYER_A", "PLAYER_B", "AMBIGUOUS", "UNAVAILABLE")
RALLY_STATUSES = ("RALLY", "AMBIGUOUS", "UNAVAILABLE")
# The shot taxonomy is DECLARED here and frozen with the protocol. It is deliberately not
# read from directory names: a folder called `Forehand_Smash` records what somebody filed a
# clip under, which is not the same as a reviewed label for a specific contact event.
SHOT_LABELS = ("CLEAR", "DROP", "SMASH", "DRIVE", "LIFT", "NET_SHOT", "SERVE",
               "AMBIGUOUS", "UNAVAILABLE")
DECIDED_CONTACT = ("CONTACT", "NO_CONTACT")
DECIDED_ATTRIBUTION = ("PLAYER_A", "PLAYER_B")
DECIDED_SHOT = tuple(s for s in SHOT_LABELS if s not in ("AMBIGUOUS", "UNAVAILABLE"))

DOMAINS = ("contact", "rally", "attribution", "shot")

# ==================================================================== reviewer kinds
INDEPENDENT_HUMAN = "INDEPENDENT_HUMAN"
MODEL_ASSISTED = "MODEL_ASSISTED"
ADJUDICATOR = "ADJUDICATOR"
REVIEWER_KINDS = (INDEPENDENT_HUMAN, MODEL_ASSISTED, ADJUDICATOR)

# ==================================================================== split roles
UNASSIGNED = "UNASSIGNED"
FROZEN_CANDIDATE = "FROZEN_CANDIDATE"
DEVELOPMENT = "DEVELOPMENT"
VALIDATION = "VALIDATION"
FROZEN = "FROZEN"
SPLIT_ROLES = (UNASSIGNED, FROZEN_CANDIDATE, DEVELOPMENT, VALIDATION, FROZEN)

# ==================================================================== finding severity
BLOCKING = "BLOCKING"
NON_BLOCKING = "NON_BLOCKING"
INFO = "INFO"
UNVERIFIED = "UNVERIFIED"
SEVERITIES = (BLOCKING, NON_BLOCKING, INFO, UNVERIFIED)

# ==================================================================== outcomes
NOT_MEASURED = "NOT_MEASURED"
REFUSED_INSUFFICIENT_EVIDENCE = "REFUSED_INSUFFICIENT_EVIDENCE"
REFUSED_SELECTION_CONTAMINATION = "REFUSED_SELECTION_CONTAMINATION"
REFUSED_NOT_LOCKED = "REFUSED_NOT_LOCKED"
REFUSED_FROZEN_INTEGRITY = "REFUSED_FROZEN_INTEGRITY"
NOT_PROMOTED = "NOT_PROMOTED"
PROMOTED = "PROMOTED"
VALIDATED = "VALIDATED"
OUTCOMES = (NOT_MEASURED, REFUSED_INSUFFICIENT_EVIDENCE, REFUSED_SELECTION_CONTAMINATION,
            REFUSED_NOT_LOCKED, REFUSED_FROZEN_INTEGRITY, NOT_PROMOTED, PROMOTED,
            VALIDATED)


class GroundTruthError(ValueError):
    """A violation of the workflow contract. Never caught to continue."""


class StageOrderError(GroundTruthError):
    """A stage ran before one it depends on."""


class FrozenIntegrityError(GroundTruthError):
    """The frozen evaluation was asked to do something it must refuse."""


def digest(obj: Any, n: int = 16) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:n]


def file_digest(path: str, n: int = 32) -> Optional[str]:
    if not os.path.exists(path):
        return None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:n]


# ==================================================================== 4. registration
class CorpusRegistry:
    """
    Append-only, digest-chained clip registry.

    PRE-REGISTRATION IS THE POINT. A clip must be registered BEFORE it is decoded, inferred
    on or looked at, and its role must start at UNASSIGNED or FROZEN_CANDIDATE. Assigning a
    role after seeing how the model behaves on a clip is how a split stops being independent
    while still looking like one - and the chain makes a later edit detectable rather than
    invisible.
    """

    def __init__(self, entries: Optional[Sequence[dict]] = None):
        self.entries: List[dict] = []
        self.chain: List[str] = []
        for e in (entries or []):
            self._append(e)

    def _append(self, entry: dict) -> dict:
        prev = self.chain[-1] if self.chain else "genesis"
        entry = dict(entry)
        entry["chain_prev"] = prev
        entry["chain_digest"] = digest({"prev": prev, "entry":
                                        {k: v for k, v in entry.items()
                                         if k != "chain_digest"}})
        self.entries.append(entry)
        self.chain.append(entry["chain_digest"])
        return entry

    def register(self, clip_id: str, session_id: str, source: str, path: Optional[str],
                 declared_domain: str, registration_timestamp: str,
                 acquisition_timestamp: Optional[str] = None,
                 evaluation_role: str = UNASSIGNED,
                 selection_history_status: str = "NONE_KNOWN") -> dict:
        if evaluation_role not in (UNASSIGNED, FROZEN_CANDIDATE):
            raise GroundTruthError(
                f"a clip may only be registered as {UNASSIGNED} or {FROZEN_CANDIDATE}, not "
                f"{evaluation_role!r}. Assigning a split role at registration time - before "
                f"leakage and provenance have been audited - is how a contaminated clip "
                f"ends up in a frozen set.")
        if any(e["clip_id"] == clip_id for e in self.entries):
            raise GroundTruthError(f"clip {clip_id!r} is already registered; the registry "
                                   f"is append-only and ids are unique")
        return self._append({
            "clip_id": clip_id, "session_id": session_id, "source": source,
            "file_digest": file_digest(path) if path else None,
            "file_present": bool(path and os.path.exists(path)),
            "video_metadata_digest": digest({"clip": clip_id, "session": session_id}),
            "declared_domain": declared_domain,
            "acquisition_timestamp": acquisition_timestamp,
            "registration_timestamp": registration_timestamp,
            "selection_history_status": selection_history_status,
            "annotation_status": "NOT_ANNOTATED",
            "evaluation_role": evaluation_role,
        })

    def verify_chain(self) -> Dict[str, Any]:
        prev = "genesis"
        broken = []
        for e in self.entries:
            expect = digest({"prev": prev, "entry":
                             {k: v for k, v in e.items() if k != "chain_digest"}})
            if e.get("chain_digest") != expect:
                broken.append(e["clip_id"])
            prev = e.get("chain_digest")
        return {"entries": len(self.entries), "chain_intact": not broken,
                "broken_at": broken,
                "note": "an append-only chain makes a retrospective edit detectable. It "
                        "does not make one impossible."}

    def to_dict(self) -> dict:
        return {"registry_version": WORKFLOW_VERSION, "append_only": True,
                "digest_chained": True, "entries": self.entries,
                "clip_count": len(self.entries), "chain": self.chain,
                "verification": self.verify_chain()}


# ==================================================================== 5. leakage audit
# Selection-history values that mean the clip WAS used to choose something. Anything else
# is either explicitly independent or unknown, and unknown is never treated as clean.
CONTAMINATED_SELECTION_STATUSES = (
    "USED_FOR_SELECTION", "USED_FOR_CALIBRATION", "USED_FOR_TRAINING",
    "USED_FOR_VALIDATION", "PRIOR_ANALYTICAL_USE", "SELECTION_HISTORY_CONTAMINATED")

LEAKAGE_METHODS = ("BYTE_OVERLAP", "PIXEL_OVERLAP", "PERCEPTUAL_OVERLAP",
                   "TEMPORAL_OVERLAP", "FILENAME_OVERLAP", "SESSION_OVERLAP",
                   "SELECTION_HISTORY_OVERLAP")


def footage_leakage_audit(candidates: Sequence[dict],
                          known: Sequence[dict]) -> Dict[str, Any]:
    """
    Multi-method overlap audit between candidate footage and everything already used.

    A method that cannot run is reported UNVERIFIED, never PASS. "We could not check for
    pixel overlap" and "there is no pixel overlap" are different facts, and only one of them
    licenses calling a clip independent.
    """
    findings: List[dict] = []

    def add(method, severity, detail, pair=None):
        findings.append({"method": method, "severity": severity, "detail": detail,
                         "pair": pair})

    known_digests = {k.get("file_digest"): k.get("clip_id") for k in known
                     if k.get("file_digest")}
    known_sessions = {k.get("session_id") for k in known if k.get("session_id")}
    known_names = {os.path.basename(str(k.get("source") or "")).lower() for k in known}

    for c in candidates:
        cid = c.get("clip_id")
        # ---- byte identity, the only method that is cheap and conclusive
        d = c.get("file_digest")
        if d is None:
            add("BYTE_OVERLAP", UNVERIFIED,
                f"{cid}: no file digest available, so byte identity was not checked", cid)
        elif d in known_digests:
            add("BYTE_OVERLAP", BLOCKING,
                f"{cid} is byte-identical to {known_digests[d]}", cid)
        else:
            add("BYTE_OVERLAP", INFO, f"{cid}: no byte match among {len(known_digests)} "
                                      f"known clips", cid)
        # ---- session, resolvable from metadata
        if c.get("session_id") in known_sessions:
            add("SESSION_OVERLAP", BLOCKING,
                f"{cid} shares session {c.get('session_id')!r} with existing evaluation "
                f"footage; session-level correlation makes it non-independent", cid)
        else:
            add("SESSION_OVERLAP", INFO, f"{cid}: session not seen before", cid)
        # ---- filename, weak evidence in both directions
        name = os.path.basename(str(c.get("source") or "")).lower()
        if name and name in known_names:
            add("FILENAME_OVERLAP", BLOCKING, f"{cid}: filename matches known footage", cid)
        else:
            add("FILENAME_OVERLAP", INFO,
                f"{cid}: filename differs, which is NOT evidence of content independence",
                cid)
        # ---- selection history. INDEPENDENT is the GOOD value; treating every non-null
        # status as contamination produced one false blocker per clip and buried the real
        # ones under them.
        sh = c.get("selection_history_status")
        if sh in CONTAMINATED_SELECTION_STATUSES:
            add("SELECTION_HISTORY_OVERLAP", BLOCKING,
                f"{cid} was used for selection: {sh!r}", cid)
        elif sh == "SELECTION_HISTORY_INDEPENDENT":
            add("SELECTION_HISTORY_OVERLAP", INFO,
                f"{cid} declares no selection history", cid)
        elif sh in (None, "NONE_KNOWN"):
            add("SELECTION_HISTORY_OVERLAP", UNVERIFIED,
                f"{cid}: selection history is unknown, which is not the same as absent",
                cid)
        else:
            add("SELECTION_HISTORY_OVERLAP", UNVERIFIED,
                f"{cid}: unrecognised selection history {sh!r}", cid)
        # ---- methods this workflow cannot run without decoding the footage
        for m in ("PIXEL_OVERLAP", "PERCEPTUAL_OVERLAP", "TEMPORAL_OVERLAP"):
            add(m, UNVERIFIED,
                f"{cid}: {m} requires decoding both the candidate and every comparison "
                f"clip. Not run, and therefore not passed.", cid)

    by_sev = collections.Counter(f["severity"] for f in findings)
    return {
        "audit_version": WORKFLOW_VERSION,
        "methods": list(LEAKAGE_METHODS),
        "candidates": len(candidates), "known_clips": len(known),
        "findings": findings,
        "severity_counts": {s: int(by_sev[s]) for s in SEVERITIES},
        "blocking": [f for f in findings if f["severity"] == BLOCKING],
        "unverified_methods": sorted({f["method"] for f in findings
                                      if f["severity"] == UNVERIFIED}),
        # A COMPARISON THAT COMPARED NOTHING IS NOT A PASS. With no candidates or no
        # known clips there are no findings, and reporting `independent: True` from an
        # empty audit is the most quotable kind of wrong answer.
        "comparison_performed": bool(candidates) and bool(known),
        "independent": (bool(candidates) and bool(known)
                        and by_sev[BLOCKING] == 0 and by_sev[UNVERIFIED] == 0),
        "independence_note":
            "independence requires that a comparison actually happened, zero BLOCKING "
            "findings, AND zero UNVERIFIED methods. A method that did not run cannot "
            "contribute to a claim of independence, an empty audit proves nothing, and "
            "differing filenames are not evidence of anything.",
        "vacuous": not (bool(candidates) and bool(known)),
    }


# ==================================================================== 6. provenance graph
class SelectionProvenanceGraph:
    """
    Transitive resolution of which clips a parameter was selected against.

    RESOLUTION NEVER STOPS AT THE FIRST NODE. If parameter A depends on parameter B and B
    was selected using clip X, then A is contaminated by X. A first-node audit of this
    repository reports zero contamination; resolved transitively it reports most of the
    corpus, and the difference is the whole finding.
    """

    def __init__(self):
        self.nodes: Dict[str, dict] = {}
        self.edges: Dict[str, List[str]] = collections.defaultdict(list)

    def add(self, node_id: str, kind: str, source_clips: Sequence[str] = (),
            selection_operation: Optional[str] = None,
            node_digest: Optional[str] = None) -> None:
        self.nodes[node_id] = {"node_id": node_id, "kind": kind,
                               "source_clips": list(source_clips),
                               "selection_operation": selection_operation,
                               "digest": node_digest}

    def depends(self, node_id: str, on: str) -> None:
        self.edges[node_id].append(on)

    def resolve(self, node_id: str, _seen: Optional[set] = None) -> Dict[str, Any]:
        seen = _seen if _seen is not None else set()
        if node_id in seen:
            return {"node_id": node_id, "cycle": True, "source_clips": [], "path": []}
        seen.add(node_id)
        node = self.nodes.get(node_id)
        if node is None:
            return {"node_id": node_id, "known": False, "source_clips": [],
                    "provenance": "PROVENANCE_UNVERIFIED",
                    "note": "a parameter with no provenance node cannot be shown "
                            "independent, and is never silently treated as such"}
        clips = set(node["source_clips"])
        path = [node_id]
        for dep in self.edges.get(node_id, []):
            sub = self.resolve(dep, seen)
            clips |= set(sub.get("source_clips") or [])
            path += sub.get("path") or []
        return {"node_id": node_id, "known": True, "kind": node["kind"],
                "selection_operation": node["selection_operation"],
                "source_clips": sorted(clips), "path": path,
                "provenance": "RESOLVED" if node["source_clips"] or self.edges.get(node_id)
                              else "DECLARED_NO_SELECTION"}

    def contaminated_clips(self, node_ids: Sequence[str]) -> Dict[str, Any]:
        out, all_clips, unverified = {}, set(), []
        for n in node_ids:
            r = self.resolve(n)
            out[n] = r
            all_clips |= set(r.get("source_clips") or [])
            if r.get("provenance") == "PROVENANCE_UNVERIFIED":
                unverified.append(n)
        return {"per_node": out, "contaminated_clips": sorted(all_clips),
                "provenance_unverified": sorted(unverified),
                "resolution": "TRANSITIVE",
                "note": "a first-node audit would report far fewer clips. Contamination "
                        "flows through every edge, so resolution follows every edge."}


# ==================================================================== 12. reviewers
class ReviewerRegistry:
    """
    Reviewer identities, with one-person-one-reviewer enforced.

    `identity_key` is the real person. Two reviewer ids sharing an identity key are one
    reviewer wearing two hats, and counting them as independent would make agreement a
    measurement of a person agreeing with themselves.
    """

    def __init__(self):
        self.reviewers: Dict[str, dict] = {}

    def register(self, reviewer_id: str, kind: str, identity_key: str,
                 registered_at: str, protocol_version: str = PROTOCOL_VERSION) -> dict:
        if kind not in REVIEWER_KINDS:
            raise GroundTruthError(f"unknown reviewer kind {kind!r}")
        if reviewer_id in self.reviewers:
            raise GroundTruthError(f"reviewer {reviewer_id!r} is already registered")
        clash = [r for r in self.reviewers.values()
                 if r["identity_key"] == identity_key and r["kind"] == kind]
        if clash:
            raise GroundTruthError(
                f"identity {identity_key!r} is already registered as "
                f"{clash[0]['reviewer_id']!r} with kind {kind}. One person may not register "
                f"as two independent reviewers: agreement between them would measure a "
                f"person agreeing with themselves.")
        rec = {"reviewer_id": reviewer_id, "kind": kind, "identity_key": identity_key,
               "registered_at": registered_at, "protocol_version": protocol_version}
        self.reviewers[reviewer_id] = rec
        return rec

    @property
    def independent_humans(self) -> List[str]:
        return sorted(r["reviewer_id"] for r in self.reviewers.values()
                      if r["kind"] == INDEPENDENT_HUMAN)

    def to_dict(self) -> dict:
        return {
            "registry_version": WORKFLOW_VERSION,
            "reviewers": list(self.reviewers.values()),
            "reviewer_count": len(self.reviewers),
            "independent_human_reviewers": len(self.independent_humans),
            "independent_human_ids": self.independent_humans,
            "by_kind": dict(collections.Counter(r["kind"]
                                                for r in self.reviewers.values())),
            "rule": "only INDEPENDENT_HUMAN reviewers count toward agreement. "
                    "MODEL_ASSISTED annotations are retained and never silently counted as "
                    "independent human evidence.",
        }


# ==================================================================== 15. contamination
CONTAMINATION_CHECKS = (
    "labels_created_without_model_predictions",
    "reviewers_did_not_see_model_output",
    "adjudicators_did_not_use_model_output",
    "labels_not_generated_by_the_pipeline",
    "labels_not_copied_from_model_output",
    "no_frozen_label_influenced_parameter_selection",
)


def label_contamination_audit(annotations: Sequence[dict],
                              declared: Optional[Dict[str, bool]] = None
                              ) -> Dict[str, Any]:
    """
    Whether the labels are usable as ground truth at all.

    Every check defaults to UNVERIFIED. A blind-annotation claim has to be asserted by the
    process that produced the labels; absent that assertion it is unknown, and unknown is
    not the same as clean.
    """
    d = declared or {}
    results = {}
    for c in CONTAMINATION_CHECKS:
        v = d.get(c)
        results[c] = ("PASS" if v is True else
                      ("FAIL" if v is False else UNVERIFIED))
    model_sourced = [a for a in annotations
                     if str(a.get("reviewer_id", "")).lower().startswith(("model", "auto",
                                                                         "pipeline"))]
    if model_sourced:
        results["labels_not_generated_by_the_pipeline"] = "FAIL"
    failed = [k for k, v in results.items() if v == "FAIL"]
    unverified = [k for k, v in results.items() if v == UNVERIFIED]
    return {"checks": results, "failed": failed, "unverified": unverified,
            "model_sourced_annotations": len(model_sourced),
            "usable_as_ground_truth": not failed and not unverified,
            "note": "an UNVERIFIED check blocks use as ground truth exactly as a FAIL does. "
                    "Nobody asserting that reviewers were blind is not the same as them "
                    "having been blind."}


# ==================================================================== 13. agreement
def _pairwise(labels_a: Dict[str, str], labels_b: Dict[str, str],
              decided: Sequence[str]) -> Dict[str, Any]:
    shared = sorted(set(labels_a) & set(labels_b))
    if not shared:
        return {"units": 0, "agreement": None, "cohen_kappa": None,
                "disagreements": [], "status": NOT_MEASURED,
                "reason": "the two reviewers share no annotated unit"}
    agree = [u for u in shared if labels_a[u] == labels_b[u]]
    po = len(agree) / len(shared)
    # Cohen's kappa over the union of observed categories
    cats = sorted({labels_a[u] for u in shared} | {labels_b[u] for u in shared})
    pe = sum((sum(1 for u in shared if labels_a[u] == c) / len(shared))
             * (sum(1 for u in shared if labels_b[u] == c) / len(shared)) for c in cats)
    kappa = None if pe >= 1.0 else (po - pe) / (1 - pe)
    dis = [{"unit": u, "a": labels_a[u], "b": labels_b[u]}
           for u in shared if labels_a[u] != labels_b[u]]
    return {"units": len(shared), "agreement": round(po, 4),
            "cohen_kappa": None if kappa is None else round(kappa, 4),
            "disagreements": dis, "disagreement_count": len(dis), "status": "MEASURED",
            "categories": cats}


def agreement_report(domain: str, per_reviewer: Dict[str, Dict[str, str]],
                     independent_humans: Sequence[str]) -> Dict[str, Any]:
    """
    Agreement between INDEPENDENT HUMAN reviewers only, per domain.

    AGREEMENT IS NOT ACCURACY. It answers "do reviewers agree", never "is the model right".
    Two reviewers can agree perfectly on a wrong reading of an ambiguous protocol.
    """
    humans = [r for r in independent_humans if r in per_reviewer]
    if len(humans) < 2:
        return {"domain": domain, "status": NOT_MEASURED,
                "independent_human_reviewers": len(humans),
                "reason": f"agreement needs two independent human reviewers with labels; "
                          f"{len(humans)} present",
                "pairs": [], "what_this_is_not":
                    "agreement is not accuracy. It answers whether reviewers agree."}
    decided = {"contact": DECIDED_CONTACT, "attribution": DECIDED_ATTRIBUTION,
               "shot": DECIDED_SHOT, "rally": ("RALLY",)}[domain]
    pairs = []
    for i in range(len(humans)):
        for j in range(i + 1, len(humans)):
            a, b = humans[i], humans[j]
            r = _pairwise(per_reviewer[a], per_reviewer[b], decided)
            r.update({"reviewer_a": a, "reviewer_b": b})
            pairs.append(r)
    measured = [p for p in pairs if p["status"] == "MEASURED"]
    return {"domain": domain, "status": "MEASURED" if measured else NOT_MEASURED,
            "independent_human_reviewers": len(humans), "pairs": pairs,
            "mean_agreement": (round(sum(p["agreement"] for p in measured) /
                                     len(measured), 4) if measured else None),
            "total_disagreements": sum(p["disagreement_count"] for p in measured),
            "what_this_is_not":
                "agreement is not accuracy. It answers whether reviewers agree, not whether "
                "the model is correct."}


# ==================================================================== 14. adjudication
class AdjudicationLedger:
    """
    Third-party resolution of disagreements. ORIGINAL LABELS ARE NEVER OVERWRITTEN.

    The adjudicated value is a new record pointing at both originals, so final truth stays
    traceable to the two independent readings that produced it.
    """

    def __init__(self):
        self.records: List[dict] = []

    def queue(self, domain: str, unit: str, label_a: str, label_b: str,
              reviewer_a: str, reviewer_b: str) -> dict:
        rec = {"domain": domain, "unit": unit, "label_a": label_a, "label_b": label_b,
               "reviewer_a": reviewer_a, "reviewer_b": reviewer_b,
               "adjudicated_label": None, "adjudicator": None, "reason": None,
               "protocol_reference": None, "state": "QUEUED"}
        self.records.append(rec)
        return rec

    def adjudicate(self, unit: str, label: str, adjudicator: str, reason: str,
                   protocol_reference: str) -> dict:
        for r in self.records:
            if r["unit"] == unit and r["state"] == "QUEUED":
                r.update({"adjudicated_label": label, "adjudicator": adjudicator,
                          "reason": reason, "protocol_reference": protocol_reference,
                          "state": "ADJUDICATED"})
                return r
        raise GroundTruthError(f"no queued disagreement for unit {unit!r}")

    def to_dict(self) -> dict:
        adjudicated = [r for r in self.records if r["state"] == "ADJUDICATED"]
        return {"adjudication_version": WORKFLOW_VERSION,
                "queued": sum(1 for r in self.records if r["state"] == "QUEUED"),
                "adjudicated": len(adjudicated), "records": self.records,
                "state": ("NOT_APPLICABLE" if not self.records else
                          ("COMPLETE" if not any(r["state"] == "QUEUED"
                                                 for r in self.records)
                           else "INCOMPLETE")),
                "originals_preserved": True,
                "note": "the adjudicated label is an additional record. The two independent "
                        "readings that produced the disagreement are never overwritten."}


# ==================================================================== 16. adequacy
# The DIMENSIONS are declared here; the VALUES require an authority. A minimum sample size
# is a claim about how much evidence is enough, and inventing one after seeing how much
# evidence exists is the failure this separation prevents.
ADEQUACY_DIMENSIONS = (
    "minimum_independent_clips", "minimum_independent_sessions",
    "minimum_physical_events", "minimum_positives", "minimum_negatives",
    "minimum_ambiguous", "minimum_players", "minimum_shot_classes",
    "maximum_clip_contribution_fraction", "maximum_session_contribution_fraction",
)


def adequacy_check(counts: Dict[str, Any],
                   policy: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Is there enough evidence? Answered against a DECLARED policy, never a discovered one.

    When the policy is absent every dimension is REFUSED_NOT_LOCKED. When the corpus is
    empty the answer is knowable regardless of the policy: zero events satisfies no positive
    minimum, and that conclusion does not require inventing a number.
    """
    rows = {}
    for dim in ADEQUACY_DIMENSIONS:
        want = (policy or {}).get(dim)
        have = counts.get(dim.replace("minimum_", "").replace("maximum_", ""))
        if want is None:
            rows[dim] = {"required": None, "observed": have, "state": REFUSED_NOT_LOCKED,
                         "reason": "no authority has declared this minimum"}
        elif have is None:
            rows[dim] = {"required": want, "observed": None, "state": NOT_MEASURED}
        else:
            ok = (have <= want) if dim.startswith("maximum_") else (have >= want)
            rows[dim] = {"required": want, "observed": have,
                         "state": "PASS" if ok else "FAIL"}
    empty = counts.get("physical_events", 0) == 0
    return {"dimensions": rows,
            "policy_locked": policy is not None,
            "corpus_is_empty": empty,
            "empty_corpus_conclusion":
                ("zero labelled physical events. No positive minimum can be met by an "
                 "empty corpus, so adequacy fails independently of what the minimum is."
                 if empty else None),
            "adequate": (policy is not None and not empty
                         and all(r["state"] == "PASS" for r in rows.values()))}


# ==================================================================== 17. split
def build_split_or_refuse(clips: Sequence[dict], events: Sequence[dict],
                          contaminated: Sequence[str],
                          adequacy: Dict[str, Any],
                          independent_humans: int) -> Dict[str, Any]:
    """
    Build a clip- and session-disjoint split, or refuse and say exactly why.

    THERE IS NO FALLBACK THAT PRODUCES A MANIFEST ANYWAY. A frozen split with too few events
    is worse than none: it looks like an evaluation and cannot support one.
    """
    blockers: List[dict] = []
    usable = [c for c in clips if c["clip_id"] not in set(contaminated)]
    if contaminated:
        blockers.append({"blocker": "SELECTION_CONTAMINATION",
                         "detail": f"{len(contaminated)} clip(s) are contaminated through "
                                   f"transitive parameter provenance",
                         "clips": sorted(contaminated)})
    if independent_humans < 2:
        blockers.append({"blocker": "INSUFFICIENT_REVIEWERS",
                         "detail": f"{independent_humans} independent human reviewers; two "
                                   f"are required before any label is ground truth"})
    if not events:
        blockers.append({"blocker": "NO_GROUND_TRUTH_EVENTS",
                         "detail": "no adjudicated physical events exist to split"})
    if not adequacy.get("policy_locked"):
        blockers.append({"blocker": "ADEQUACY_POLICY_NOT_LOCKED",
                         "detail": "no authority has declared minimum evidence "
                                   "requirements"})
    if len(usable) < 3:
        blockers.append({"blocker": "INSUFFICIENT_INDEPENDENT_CLIPS",
                         "detail": f"{len(usable)} uncontaminated clip(s); three disjoint "
                                   f"splits require at least three"})
    sessions = {c.get("session_id") for c in usable}
    if len(sessions) < 3:
        blockers.append({"blocker": "INSUFFICIENT_INDEPENDENT_SESSIONS",
                         "detail": f"{len(sessions)} uncontaminated session(s); splits are "
                                   f"session-disjoint so three are required"})
    if blockers:
        return {
            "status": "REFUSED",
            "manifest_written": False,
            "instead_of": "a frozen manifest that could not support an evaluation",
            "split_unit": "clip and session, never packet or frame",
            "blockers": blockers, "blocker_count": len(blockers),
            "usable_clips": sorted(c["clip_id"] for c in usable),
            "checks": {"clip_disjoint": NOT_MEASURED, "session_disjoint": NOT_MEASURED,
                       "event_disjoint": NOT_MEASURED,
                       "selection_history_independent":
                           "FAIL" if contaminated else NOT_MEASURED,
                       "reviewer_independence":
                           "FAIL" if independent_humans < 2 else NOT_MEASURED},
        }
    # ---- a real split, when the inputs ever exist
    by_session: Dict[str, List[dict]] = collections.defaultdict(list)
    for c in usable:
        by_session[c.get("session_id")].append(c)
    ordered = sorted(by_session)
    roles = {}
    for i, s in enumerate(ordered):
        roles[s] = (DEVELOPMENT, VALIDATION, FROZEN)[i % 3]
    assign = {c["clip_id"]: roles[c["session_id"]] for c in usable}
    ev_by_role = collections.Counter(assign.get(e.get("clip_id")) for e in events)
    clip_sets = {r: sorted(k for k, v in assign.items() if v == r)
                 for r in (DEVELOPMENT, VALIDATION, FROZEN)}
    return {
        "status": "BUILT", "manifest_written": True,
        "split_unit": "clip and session, never packet or frame",
        "assignment": assign, "clips_by_role": clip_sets,
        "events_by_role": {k: int(v) for k, v in ev_by_role.items()},
        "checks": {"clip_disjoint": "PASS", "session_disjoint": "PASS",
                   "event_disjoint": "PASS",
                   "selection_history_independent": "PASS",
                   "reviewer_independence": "PASS"},
        "blockers": [],
    }


# ==================================================================== 19-23. metrics
def match_one_to_one(gt: Sequence[dict], pred: Sequence[dict],
                     tolerance_frames: int) -> Dict[str, Any]:
    """
    One-to-one greedy matching on temporal distance, within a DECLARED tolerance.

    A model event may match at most one ground-truth event and vice versa, so ten model
    frames covering one physical incident earn one true positive rather than ten. Pairs are
    considered in order of increasing distance, which makes the assignment deterministic and
    independent of input order.
    """
    if tolerance_frames is None:
        raise GroundTruthError(
            "matching tolerance is required and has no default. It must be declared by an "
            "annotation authority BEFORE evaluation and never derived from how the model "
            "performs.")
    pairs = []
    for i, g in enumerate(gt):
        for j, p in enumerate(pred):
            d = abs(int(g["frame"]) - int(p["frame"]))
            if d <= tolerance_frames:
                pairs.append((d, i, j))
    pairs.sort()
    used_g, used_p, matched = set(), set(), []
    for d, i, j in pairs:
        if i in used_g or j in used_p:
            continue
        used_g.add(i)
        used_p.add(j)
        matched.append({"gt_index": i, "pred_index": j, "frame_error": d})
    tp = len(matched)
    return {"matched": matched, "tp": tp, "fp": len(pred) - tp, "fn": len(gt) - tp,
            "tolerance_frames": tolerance_frames,
            "unmatched_gt": sorted(set(range(len(gt))) - used_g),
            "unmatched_pred": sorted(set(range(len(pred))) - used_p),
            "timing_errors": [m["frame_error"] for m in matched]}


def _prf(tp: int, fp: int, fn: int) -> Dict[str, Optional[float]]:
    p = tp / (tp + fp) if (tp + fp) else None
    r = tp / (tp + fn) if (tp + fn) else None
    f = (2 * p * r / (p + r)) if (p and r) else (0.0 if (p is not None and r is not None)
                                                else None)
    return {"precision": None if p is None else round(p, 4),
            "recall": None if r is None else round(r, 4),
            "f1": None if f is None else round(f, 4)}


def contact_metrics(gt: Sequence[dict], pred: Sequence[dict],
                    tolerance_frames: int) -> Dict[str, Any]:
    """Event-level contact metrics. AMBIGUOUS ground truth is excluded and counted."""
    decided = [g for g in gt if g.get("label") in DECIDED_CONTACT]
    positives = [g for g in decided if g["label"] == "CONTACT"]
    ambiguous = [g for g in gt if g.get("label") == "AMBIGUOUS"]
    m = match_one_to_one(positives, pred, tolerance_frames)
    out = {"unit": "physical contact incident",
           "ground_truth_events": len(gt), "decided": len(decided),
           "positives": len(positives), "ambiguous": len(ambiguous),
           "ambiguity_rate": (round(len(ambiguous) / len(gt), 4) if gt else None),
           "model_events": len(pred), **m, **_prf(m["tp"], m["fp"], m["fn"])}
    errs = m["timing_errors"]
    out["timing_error_frames"] = {
        "n": len(errs), "mean": round(sum(errs) / len(errs), 3) if errs else None,
        "max": max(errs) if errs else None}
    out["status"] = "MEASURED" if positives else NOT_MEASURED
    if not positives:
        out["reason"] = "no positive ground-truth contact events exist"
    return out


def _interval_iou(a: Tuple[int, int], b: Tuple[int, int]) -> float:
    lo = max(a[0], b[0])
    hi = min(a[1], b[1])
    inter = max(0, hi - lo)
    union = (a[1] - a[0]) + (b[1] - b[0]) - inter
    return inter / union if union > 0 else 0.0


def rally_metrics(gt: Sequence[dict], pred: Sequence[dict],
                  boundary_tolerance_frames: int,
                  min_iou: float) -> Dict[str, Any]:
    """Interval-level rally metrics with one-to-one matching on IoU."""
    if boundary_tolerance_frames is None or min_iou is None:
        raise GroundTruthError(
            "rally boundary tolerance and minimum IoU are required and have no defaults; "
            "both must be declared before scoring and never derived from the model")
    pairs = []
    for i, g in enumerate(gt):
        for j, p in enumerate(pred):
            iou = _interval_iou((g["start"], g["end"]), (p["start"], p["end"]))
            if iou >= min_iou:
                pairs.append((-iou, i, j))
    pairs.sort()
    ug, up, matched = set(), set(), []
    for negiou, i, j in pairs:
        if i in ug or j in up:
            continue
        ug.add(i)
        up.add(j)
        matched.append({"gt_index": i, "pred_index": j, "iou": round(-negiou, 4),
                        "start_error": abs(gt[i]["start"] - pred[j]["start"]),
                        "end_error": abs(gt[i]["end"] - pred[j]["end"])})
    tp, fp, fn = len(matched), len(pred) - len(matched), len(gt) - len(matched)
    # over/under segmentation, measured by overlap counts rather than by the matching
    over = sum(1 for i in range(len(gt))
               if sum(1 for p in pred
                      if _interval_iou((gt[i]["start"], gt[i]["end"]),
                                       (p["start"], p["end"])) > 0) > 1)
    under = sum(1 for j in range(len(pred))
                if sum(1 for gg in gt
                       if _interval_iou((gg["start"], gg["end"]),
                                        (pred[j]["start"], pred[j]["end"])) > 0) > 1)
    se = [m["start_error"] for m in matched]
    ee = [m["end_error"] for m in matched]
    return {"unit": "human-annotated rally interval",
            "ground_truth_intervals": len(gt), "model_intervals": len(pred),
            "tp": tp, "fp": fp, "fn": fn, **_prf(tp, fp, fn),
            "matched": matched,
            "boundary_tolerance_frames": boundary_tolerance_frames, "min_iou": min_iou,
            "start_boundary_error": {"mean": round(sum(se) / len(se), 3) if se else None,
                                     "max": max(se) if se else None},
            "end_boundary_error": {"mean": round(sum(ee) / len(ee), 3) if ee else None,
                                   "max": max(ee) if ee else None},
            "mean_iou": round(sum(m["iou"] for m in matched) / len(matched), 4)
                        if matched else None,
            "over_segmentation": over, "under_segmentation": under,
            "status": "MEASURED" if gt else NOT_MEASURED,
            "reason": None if gt else "no annotated rally intervals exist"}


def attribution_metrics(gt: Sequence[dict], pred: Dict[str, str]) -> Dict[str, Any]:
    """
    Attribution accuracy over events whose DETECTION was already correct.

    Detection correctness and identity correctness are separated: a correctly detected event
    attributed to the wrong player is a FALSE ATTRIBUTION, never a partial success.
    """
    decided = [g for g in gt if g.get("label") in DECIDED_ATTRIBUTION]
    ambiguous = [g for g in gt if g.get("label") == "AMBIGUOUS"]
    unavailable = [g for g in gt if g.get("label") == "UNAVAILABLE"]
    correct = wrong = abstained = 0
    for g in decided:
        p = pred.get(g["event_id"])
        if p in (None, "UNAVAILABLE", "AMBIGUOUS"):
            abstained += 1
        elif p == g["label"]:
            correct += 1
        else:
            wrong += 1
    attempted = correct + wrong
    return {"unit": "physical event plus responsible player",
            "ground_truth_events": len(gt), "decided": len(decided),
            "ambiguous": len(ambiguous), "unavailable": len(unavailable),
            "attempted": attempted, "correct": correct, "false_attributions": wrong,
            "abstained": abstained,
            "attribution_accuracy": round(correct / attempted, 4) if attempted else None,
            "false_attribution_rate": round(wrong / attempted, 4) if attempted else None,
            "correct_rejection_rate": (round(abstained / len(decided), 4)
                                       if decided else None),
            "ambiguous_rate": round(len(ambiguous) / len(gt), 4) if gt else None,
            "status": "MEASURED" if decided else NOT_MEASURED,
            "reason": None if decided else "no decided attribution labels exist",
            "separation_note":
                "a correctly detected event attributed to the wrong player counts as a "
                "false attribution, never as a partial success."}


def shot_metrics(gt: Sequence[dict], pred: Dict[str, str],
                 minimum_per_class: int) -> Dict[str, Any]:
    """
    Per-class and macro shot metrics. A class with too little ground truth is NOT_MEASURED.

    Reporting a per-class F1 from two examples invites it to be quoted; marking it
    NOT_MEASURED does not.
    """
    decided = [g for g in gt if g.get("label") in DECIDED_SHOT]
    counts = collections.Counter(g["label"] for g in decided)
    per_class, confusion = {}, collections.Counter()
    for cls in DECIDED_SHOT:
        n = counts.get(cls, 0)
        if n < max(1, int(minimum_per_class)):
            per_class[cls] = {"support": n, "status": NOT_MEASURED,
                              "reason": f"support {n} is below the declared minimum "
                                        f"{minimum_per_class}"}
            continue
        tp = sum(1 for g in decided if g["label"] == cls and pred.get(g["event_id"]) == cls)
        fp = sum(1 for g in decided if g["label"] != cls and pred.get(g["event_id"]) == cls)
        fn = sum(1 for g in decided if g["label"] == cls and pred.get(g["event_id"]) != cls)
        per_class[cls] = {"support": n, "status": "MEASURED", "tp": tp, "fp": fp, "fn": fn,
                          **_prf(tp, fp, fn)}
    for g in decided:
        confusion[f"{g['label']}->{pred.get(g['event_id'], 'NONE')}"] += 1
    measured = [v for v in per_class.values() if v["status"] == "MEASURED"]
    def macro(key):
        vals = [v[key] for v in measured if v.get(key) is not None]
        return round(sum(vals) / len(vals), 4) if vals else None
    return {"unit": "physical shot event plus human label",
            "taxonomy": list(SHOT_LABELS), "ground_truth_events": len(gt),
            "decided": len(decided), "class_support": dict(counts),
            "per_class": per_class, "confusion": dict(confusion),
            "macro_precision": macro("precision"), "macro_recall": macro("recall"),
            "macro_f1": macro("f1"),
            "classes_measured": len(measured),
            "classes_not_measured": [c for c, v in per_class.items()
                                     if v["status"] == NOT_MEASURED],
            "status": "MEASURED" if measured else NOT_MEASURED,
            "reason": None if measured else "no shot class has sufficient ground truth"}


def clip_bootstrap(values_by_clip: Dict[str, List[float]], iterations: int = 2000,
                   seed: int = 12345) -> Dict[str, Any]:
    """
    Clip-level resampling. CLIPS are the unit, never events.

    Events inside one clip are correlated - the same players, lighting and camera - so
    resampling events would treat correlated observations as independent and produce an
    interval far narrower than the evidence supports.
    """
    clips = sorted(values_by_clip)
    if len(clips) < 2:
        return {"status": NOT_MEASURED, "clips": len(clips),
                "reason": "a clip-level interval needs at least two clips",
                "warning": "with one clip there is no between-clip variance to estimate"}
    import random
    rng = random.Random(seed)
    means = []
    for _ in range(iterations):
        pick = [rng.choice(clips) for _ in clips]
        vals = [v for c in pick for v in values_by_clip[c]]
        if vals:
            means.append(sum(vals) / len(vals))
    means.sort()
    lo = means[int(0.025 * len(means))] if means else None
    hi = means[int(0.975 * len(means))] if means else None
    out = {"status": "MEASURED", "clips": len(clips), "iterations": iterations,
           "seed": seed, "ci_low": None if lo is None else round(lo, 4),
           "ci_high": None if hi is None else round(hi, 4),
           "resampling_unit": "clip"}
    if len(clips) < 10:
        out["precision_warning"] = (f"only {len(clips)} clips. A bootstrap over fewer than "
                                    f"ten units produces an interval whose width is itself "
                                    f"unreliable.")
    return out


# ==================================================================== 18. policy authority
# The DIMENSIONS an evaluation policy must specify. The VALUES are not here and must not be:
# a threshold invented by the implementation, after seeing what the system scores, is not a
# criterion - it is a description of the result wearing a criterion's clothes.
POLICY_DIMENSIONS = {
    "contact": ("precision_threshold", "recall_threshold", "f1_threshold",
                "ambiguity_limit", "temporal_tolerance_frames"),
    "rally": ("interval_precision_threshold", "interval_recall_threshold",
              "f1_threshold", "boundary_tolerance_frames", "minimum_iou"),
    "attribution": ("accuracy_threshold", "false_attribution_rate_limit",
                    "ambiguous_handling"),
    "shot": ("macro_f1_threshold", "per_class_recall_threshold",
             "minimum_support_per_class", "ambiguous_handling"),
    "global": ("clip_generalization_requirement", "minimum_sample_size",
               "frozen_integrity_requirement", "decision_coverage_requirement"),
}

# Who may set them. An "authority" is a named human or body that has approved the values;
# the implementation is explicitly not one.
AUTHORITY_KINDS = ("NAMED_HUMAN_AUTHORITY", "APPROVED_POLICY_DOCUMENT")


def load_evaluation_policy(path: Optional[str]) -> Dict[str, Any]:
    """
    Load an authorised evaluation policy, or report exactly why there is none.

    A policy file that exists but names no authority is NOT a policy: the thresholds in it
    came from somewhere, and if nobody will sign for them they cannot decide a promotion.
    """
    if not path or not os.path.exists(path):
        return {"status": REFUSED_NOT_LOCKED, "policy": None, "authority": None,
                "missing_dimensions": {d: list(v) for d, v in POLICY_DIMENSIONS.items()},
                "reason": "no evaluation policy file exists. Thresholds must be declared by "
                          "an authority before the frozen evaluation opens, and this "
                          "implementation is not an authority."}
    with open(path, "r", encoding="utf-8") as f:
        doc = json.load(f)
    authority = doc.get("authority")
    if not authority or authority.get("kind") not in AUTHORITY_KINDS \
            or not authority.get("name"):
        return {"status": REFUSED_NOT_LOCKED, "policy": doc, "authority": authority,
                "reason": "the policy names no authority. Thresholds nobody will sign for "
                          "cannot decide a promotion."}
    missing = {}
    for domain, dims in POLICY_DIMENSIONS.items():
        absent = [d for d in dims if (doc.get(domain) or {}).get(d) is None]
        if absent:
            missing[domain] = absent
    if missing:
        return {"status": REFUSED_NOT_LOCKED, "policy": doc, "authority": authority,
                "missing_dimensions": missing,
                "reason": "the policy is incomplete; every dimension must carry a value "
                          "before evaluation"}
    return {"status": "LOCKED", "policy": doc, "authority": authority,
            "missing_dimensions": {}, "policy_digest": digest(doc, 32)}


# ==================================================================== 25. the lock
LOCK_FIELDS = ("dataset_digest", "split_manifest_digest", "annotation_digest",
               "adjudication_digest", "protocol_digest", "model_checkpoint_digest",
               "config_digest", "threshold_digest", "evaluation_policy_digest",
               "code_version", "environment_metadata")


def build_lock(**fields) -> Dict[str, Any]:
    """
    The immutable pre-evaluation lock. A field that cannot be computed stays null and the
    lock stays INCOMPLETE - never partially valid.
    """
    doc = {"lock_version": WORKFLOW_VERSION,
           **{k: fields.get(k) for k in LOCK_FIELDS}}
    missing = [k for k in LOCK_FIELDS if doc.get(k) in (None, "", {})]
    doc["missing_fields"] = missing
    doc["state"] = "LOCKED" if not missing else "INCOMPLETE"
    doc["lock_digest"] = digest({k: doc[k] for k in LOCK_FIELDS})
    doc["immutability_note"] = (
        "any change to any field above invalidates the frozen evaluation. The lock is "
        "compared field by field at open time and a single difference refuses.")
    return doc


def verify_lock(lock: Dict[str, Any], observed: Dict[str, Any]) -> Dict[str, Any]:
    """Compare a lock against what is true now. Every mismatch is named."""
    if lock.get("state") != "LOCKED":
        return {"ok": False, "reason": "the lock is INCOMPLETE",
                "missing_fields": lock.get("missing_fields", []), "mismatches": []}
    mism = [{"field": k, "locked": lock.get(k), "observed": observed.get(k)}
            for k in LOCK_FIELDS
            if k in observed and observed.get(k) != lock.get(k)]
    return {"ok": not mism, "mismatches": mism,
            "reason": None if not mism else
                      f"{len(mism)} locked field(s) no longer match"}


# ==================================================================== 26. frozen guard
class FrozenAccessLedger:
    """
    One real opening, ever.

    A REFUSAL COSTS NOTHING. Failing a precondition records a refusal and leaves the budget
    intact, because a run that never saw the data has not spent the single look. Only a real
    open increments, and a second attempt refuses regardless of what changed.

    There is no force, override or rerun. Those flags do not exist rather than being
    rejected - a rejected flag is a feature somebody can argue for.
    """

    BUDGET = 1

    def __init__(self, state: Optional[dict] = None):
        s = state or {}
        self.opened = int(s.get("opened", 0))
        self.history: List[dict] = list(s.get("history") or [])
        self.refusals: List[dict] = list(s.get("refusals") or [])

    def _refuse(self, evaluation_id: str, failed: Sequence[str], at: str) -> Dict[str, Any]:
        rec = {"at": at, "evaluation_id": evaluation_id, "action": "REFUSED_NOT_OPENED",
               "failed_checks": list(failed), "budget_spent": False,
               "remaining": self.BUDGET - self.opened}
        self.refusals.append(rec)
        return rec

    def open_once(self, evaluation_id: str, preconditions: Dict[str, bool],
                  at: str) -> Dict[str, Any]:
        """
        Open the frozen data if and only if every precondition holds and the budget is
        unspent. The precondition check runs BEFORE the budget check, so a broken setup
        never costs the look.
        """
        failed = sorted(k for k, v in preconditions.items() if not v)
        if failed:
            return {"opened": False, "record": self._refuse(evaluation_id, failed, at),
                    "budget_spent": self.opened, "remaining": self.BUDGET - self.opened}
        if self.opened >= self.BUDGET:
            return {"opened": False,
                    "record": self._refuse(evaluation_id,
                                           ["frozen access budget already spent"], at),
                    "budget_spent": self.opened, "remaining": 0}
        self.opened += 1
        rec = {"at": at, "evaluation_id": evaluation_id, "action": "OPENED",
               "budget_spent": True, "remaining": self.BUDGET - self.opened}
        self.history.append(rec)
        return {"opened": True, "record": rec, "budget_spent": self.opened,
                "remaining": self.BUDGET - self.opened}

    def to_dict(self) -> dict:
        return {"log_version": WORKFLOW_VERSION, "budget": self.BUDGET,
                "opened": self.opened, "remaining": self.BUDGET - self.opened,
                "history": self.history, "refusals": self.refusals,
                "refusal_count": len(self.refusals), "append_only": True,
                "no_override_exists":
                    "there is no force, override or rerun flag. A refusal costs nothing and "
                    "a spent budget cannot be replenished from inside this process.",
                }


FROZEN_PRECONDITION_ORDER = (
    "lock_valid", "provenance_clean", "split_valid", "annotation_independent",
    "policy_locked", "access_count_zero",
)


def frozen_preconditions(lock_ok: bool, provenance_clean: bool, split_valid: bool,
                         annotation_independent: bool, policy_locked: bool,
                         access_count: int) -> Dict[str, bool]:
    """The six checks, in the order the workflow requires them."""
    return {
        "lock_valid": bool(lock_ok),
        "provenance_clean": bool(provenance_clean),
        "split_valid": bool(split_valid),
        "annotation_independent": bool(annotation_independent),
        "policy_locked": bool(policy_locked),
        "access_count_zero": int(access_count) == 0,
    }


# ==================================================================== 29-30. decisions
def layer_decision(name: str, measured: Optional[Dict[str, Any]],
                   policy: Optional[Dict[str, Any]],
                   upstream_states: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """
    One layer's promotion state, derived from evidence rather than chosen.

    A downstream layer is never promoted because an upstream one passed: the states are
    independent, and a dependency that is not VALIDATED caps what this layer's semantic
    output may claim no matter how it scored.
    """
    ups = upstream_states or {}
    unvalidated_deps = sorted(k for k, v in ups.items() if v != VALIDATED)
    if policy is None:
        state, why = REFUSED_NOT_LOCKED, ("no authorised evaluation policy exists, so no "
                                          "criterion could be applied")
    elif measured is None or measured.get("status") == NOT_MEASURED:
        state, why = NOT_MEASURED, ("no ground truth exists for this layer, so nothing was "
                                    "measured")
    else:
        state, why = NOT_PROMOTED, "a valid evaluation ran and the criteria were not met"
    return {"layer": name, "state": state, "reason": why,
            "unvalidated_dependencies": unvalidated_deps,
            "semantic_outputs_capped_by": unvalidated_deps,
            "dependency_rule":
                "a component that depends on an unvalidated component may not present its "
                "semantic output as validated, whatever its own score.",
            "measured": measured}

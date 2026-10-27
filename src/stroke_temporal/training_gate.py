"""
The deterministic pre-training gate for a nine-class stroke model (`stroke_training_gate/2`).

It REFUSES training unless every mandatory requirement is evidenced, and it can only refuse: it
never imports a model library, never reads footage and never writes weights. Each check is
PASS / BLOCKED (evidence missing) / FAIL (evidence present and wrong) / NOT_APPLICABLE.
READY_FOR_TRAINING only when no check is BLOCKED or FAIL.

Every approval it relies on is an entry in a hash-chained approval log, made by a person who held
the permission in the governance ledger (`governance.py`) - never a free-standing file.

    rights_and_consent        the dataset manifest's videos pass `stroke_data_readiness/1`
                              (declarations, consent, rights-review decisions, licence scope,
                              documentary findings, prior use, near-duplicates, partitions)
    annotation_contract       APPROVED (governance approval log)
    reviewers                 the annotation workflow is staffed: a pass-1 and a pass-2 annotator
                              (different people) and a separate adjudicator, all effective
    requirements_policy       config/stroke_training_requirements.proposed.json APPROVED by a
                              STROKE_REQUIREMENTS_APPROVE holder. No minimum is invented: without
                              an approved policy, the checks that need one are BLOCKED
    dataset_manifest          the manifest's exact bytes APPROVED (same permission), its contract
                              and policy hashes equal to the approved ones (a manifest built
                              under older approvals is STALE)
    labels                    the annotation store: chain intact, hash equal to the manifest's,
                              every event double-annotated and resolved, every contact the
                              manifest lists carrying a resolved label
    label_quality             pass agreement >= the approved minimum, measured on the partition
                              the policy names (`agreement.partition`; all events if none), by
                              the method the policy records (`agreement.method`); a policy
                              naming a method this gate does not implement FAILs
    class_coverage            per-partition counts >= the approved minimums for all nine classes
                              in every partition the policy lists, and at least the approved
                              number of independent sessions (counts only; no prediction is read)
    feature_contract          the training config declares stroke_temporal_features/1, 31 x 104
    heldout_freeze            an approval FREEZING the acceptance criteria and minimums, recorded
                              before any HELDOUT label (`heldout_freeze.py`). Procedural: the
                              approval record is the evidence; store timestamps are checked
                              against it; counts cannot show it
    partitions                TRAIN / DEV / HELDOUT present, groups disjoint
    duplicates_and_leakage    no duplicate bytes, no prior final-test use, near-duplicate check
    baseline_reference        the served 12-class model, by NAME only - never a nine-class
                              baseline (`nine_class_baseline` is NOT_APPLICABLE: none exists)
    training_config           reproducible AND pointing at THIS manifest - no fallback path
"""
from __future__ import annotations

import collections
import hashlib
import json
import os
from typing import Any, Dict, List, Optional

from src.stroke import feature_builder as FB
from src.stroke_temporal import annotation_contract as AC
from src.stroke_temporal import annotation_store as AS
from src.stroke_temporal import data_readiness as DR
from src.stroke_temporal import governance as GV
from src.stroke_temporal import heldout_freeze as HF
from src.stroke_temporal import labels as LB

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
VERSION = "stroke_training_gate/2"
PASS, BLOCKED, FAIL, NA = DR.PASS, DR.BLOCKED, DR.FAIL, DR.NA
MANIFEST_SCHEMA = "stroke_training_dataset_manifest/1"
SUPPORTED_AGREEMENT_METHODS = ("pass_token_equality/1",)

PATHS = {
    "training_config": os.path.join(ROOT, "config", "stroke_training.production.yaml"),
    "dataset_manifest": os.path.join(ROOT, "outputs", "stroke_classification",
                                     "training_dataset_manifest.json"),
    "dataset_approvals": os.path.join(ROOT, "config", "stroke_training_dataset.approvals.jsonl"),
    "requirements": os.path.join(ROOT, "config", "stroke_training_requirements.proposed.json"),
    "requirements_approvals": os.path.join(ROOT, "config",
                                           "stroke_training_requirements.approvals.jsonl"),
    "baseline": os.path.join(ROOT, "outputs", "stroke_classification",
                             "baseline_recorded.json"),
    "reviewers": GV.REGISTRY_PATH,
    "ledger": GV.LEDGER_PATH,
    "contract": AC.CONTRACT_PATH,
    "contract_approvals": AC.APPROVALS_PATH,
    "acceptance_criteria": HF.PATHS["acceptance_criteria"],
    "heldout_freeze": HF.PATHS["heldout_freeze"],
}


def _bytes(path: str) -> Optional[bytes]:
    try:
        with open(path, "rb") as fh:
            return fh.read()
    except OSError:
        return None


def _json(path: str):
    raw = _bytes(path)
    if raw is None:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except ValueError:
        return None


def _yaml(path: str):
    try:
        import yaml
        with open(path, encoding="utf-8") as fh:
            return yaml.safe_load(fh)
    except Exception:                                                  # noqa: BLE001
        return None


def _rel(path: str) -> str:
    """A repository-relative path for the report; anything outside it is withheld."""
    if not path:
        return ""
    absolute = os.path.abspath(path if os.path.isabs(path) else os.path.join(ROOT, path))
    try:
        rel = os.path.relpath(absolute, ROOT)
    except ValueError:                                                  # another drive
        return "<outside the repository>"
    return "<outside the repository>" if rel.startswith("..") else rel.replace("\\", "/")


def _c(name, status, reason=None, **detail):
    out = {"check": name, "status": status}
    if reason:
        out["reason"] = reason
    if detail:
        out["detail"] = detail
    return out


def _listed_events(cands, partition: Optional[str] = None) -> List[str]:
    """The contact events a manifest lists (optionally one partition's), as store event keys."""
    return [AS.event_key({"video_sha256": str(c.get("content_sha256") or "").lower(),
                          "contact_frame": f})
            for c in cands if partition is None or c.get("partition") == partition
            for f in c.get("contact_frames") or []]


def approved_requirements(p: Dict[str, str], gov: GV.Governance):
    """(policy or None, status dict, sha)."""
    raw = _bytes(p["requirements"])
    if raw is None:
        return None, {"status": "NOT_APPROVED", "reasons": ["NO_REQUIREMENTS_POLICY"]}, None
    policy = json.loads(raw.decode("utf-8"))
    sha = hashlib.sha256(raw).hexdigest()
    st = GV.ApprovalLog(p["requirements_approvals"], GV.REQUIREMENTS_APPROVE, gov).status(
        policy.get("policy_version"), sha)
    return (policy if st["status"] == "APPROVED" else None), st, sha


def evaluate(paths: Optional[Dict[str, str]] = None,
             readiness_paths: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    p = {**PATHS, **(paths or {})}
    gov = GV.Governance(p["reviewers"], p["ledger"])
    checks: List[Dict[str, Any]] = []
    man_raw = _bytes(p["dataset_manifest"])
    manifest = _json(p["dataset_manifest"]) if man_raw is not None else None
    cands = (manifest or {}).get("candidates") or []
    contract = None
    try:
        contract = AC.load(p["contract"])
    except (OSError, ValueError):
        pass

    # rights and consent - through the data gate, never assumed
    rep = None
    if not manifest:
        checks.append(_c("rights_and_consent", BLOCKED, "NO_TRAINING_DATASET_MANIFEST"))
    else:
        rp = {**DR.PATHS, "reviewers": p["reviewers"], "ledger": p["ledger"],
              "contract_approvals": p["contract_approvals"], "contract": p["contract"],
              **{k: p[k] for k in ("requirements", "requirements_approvals",
                                   "acceptance_criteria", "heldout_freeze")},
              **(readiness_paths or {})}
        rep = DR.validate_set(cands, DR.load_context(rp),
                              contract and contract.get("contract_version"))
        checks.append(_c("rights_and_consent", PASS if rep["status"] == "READY" else BLOCKED,
                         None if rep["status"] == "READY" else "DATA_READINESS_" + rep["status"],
                         verdicts=rep["verdicts"]))
    # the contract
    cst = AC.approval_status(contract, p["contract_approvals"], p["reviewers"], p["ledger"]) \
        if contract else {"status": "NOT_APPROVED", "reasons": ["NO_CONTRACT"]}
    checks.append(_c("annotation_contract", PASS if cst["status"] == "APPROVED" else BLOCKED,
                     None if cst["status"] == "APPROVED" else
                     cst["status"] + ":" + ",".join(cst.get("reasons") or [])))
    # the people
    gst = gov.status()
    checks.append(_c("reviewers", PASS if gst["annotation_workflow_staffed"] else BLOCKED,
                     None if gst["annotation_workflow_staffed"] else
                     "NEEDS_PASS_1_AND_PASS_2_ANNOTATORS_AND_A_SEPARATE_ADJUDICATOR",
                     holders={k: gst["holders"][k] for k in (GV.PASS_1, GV.PASS_2,
                                                             GV.ADJUDICATE)}))
    # the requirements policy
    policy, pst, policy_sha = approved_requirements(p, gov)
    checks.append(_c("requirements_policy", PASS if policy else BLOCKED,
                     None if policy else pst["status"] + ":" + ",".join(pst.get("reasons") or [])))
    # the dataset manifest: approved, current
    if not manifest:
        checks.append(_c("dataset_manifest", BLOCKED, "NO_TRAINING_DATASET_MANIFEST"))
    else:
        mst = GV.ApprovalLog(p["dataset_approvals"], GV.REQUIREMENTS_APPROVE, gov).status(
            manifest.get("manifest_version"), hashlib.sha256(man_raw).hexdigest())
        stale = []
        if contract and manifest.get("contract_sha256") != contract.get("_sha256"):
            stale.append("CONTRACT_CHANGED_SINCE_MANIFEST")
        if policy_sha and manifest.get("requirements_sha256") != policy_sha:
            stale.append("REQUIREMENTS_CHANGED_SINCE_MANIFEST")
        missing = [k for k in ("schema", "manifest_version", "created_at", "contract_sha256",
                               "requirements_sha256", "annotation_store_sha256")
                   if not manifest.get(k)]
        if manifest.get("schema") != MANIFEST_SCHEMA or missing:
            checks.append(_c("dataset_manifest", FAIL, "MANIFEST_INCOMPLETE",
                             missing=missing))
        elif stale:
            checks.append(_c("dataset_manifest", FAIL, "MANIFEST_STALE:" + ",".join(stale)))
        elif mst["status"] != "APPROVED":
            checks.append(_c("dataset_manifest", BLOCKED,
                             "MANIFEST_" + mst["status"] + ":" + ",".join(mst["reasons"])))
        else:
            checks.append(_c("dataset_manifest", PASS))

    # labels and their quality
    store_rel = (manifest or {}).get("annotation_store")
    store_path = (os.path.join(ROOT, store_rel) if store_rel and not os.path.isabs(store_rel)
                  else store_rel)
    resolved: Dict[str, Any] = {}
    agree: Dict[str, str] = {}
    store = None
    if not store_path or not os.path.exists(store_path) or contract is None:
        checks.append(_c("labels", BLOCKED, "NO_ANNOTATION_STORE"))
    else:
        store = AS.Store(store_path, contract=contract, approvals_path=p["contract_approvals"],
                         registry_path=p["reviewers"], ledger_path=p["ledger"],
                         sandbox=bool(manifest.get("sandbox")))
        if store.verify_chain():
            checks.append(_c("labels", FAIL, "ANNOTATION_HISTORY_CHAIN_BROKEN"))
        elif hashlib.sha256(_bytes(store_path)).hexdigest() != \
                manifest.get("annotation_store_sha256"):
            checks.append(_c("labels", FAIL, "STORE_DIFFERS_FROM_THE_MANIFEST"))
        else:
            agree, resolved = store.agreement(), store.resolved()
            incomplete = [k for k, v in agree.items() if v == "INCOMPLETE"]
            unresolved = [k for k, v in agree.items() if v == "DISAGREED" and k not in resolved]
            unlabelled = [k for k in _listed_events(cands) if k not in resolved]
            if not resolved:
                checks.append(_c("labels", BLOCKED, "NO_RESOLVED_LABELS"))
            elif incomplete or unresolved or unlabelled:
                checks.append(_c("labels", BLOCKED, "EVENTS_NOT_DOUBLE_ANNOTATED_OR_RESOLVED",
                                 incomplete=len(incomplete), unresolved=len(unresolved),
                                 listed_without_a_resolved_label=len(unlabelled)))
            else:
                checks.append(_c("labels", PASS, None, resolved=len(resolved)))
    # agreement, on the partition the approved policy names (all events when it names none)
    on = ((policy or {}).get("agreement") or {}).get("partition")
    scope = set(_listed_events(cands, on)) if on else set(agree)
    states = [v for k, v in agree.items() if k in scope]
    n_two = sum(1 for v in states if v in ("AGREED", "DISAGREED"))
    rate = (sum(1 for v in states if v == "AGREED") / n_two) if n_two else None
    # for information only: the rate over events where BOTH passes named a class
    both_class = []
    if store is not None:
        for k, v in agree.items():
            cur = store._current_passes(k) if k in scope and v != "INCOMPLETE" else {}
            if 1 in cur and 2 in cur and all(
                    cur[x]["record"]["label"].get("class_name") for x in (1, 2)):
                both_class.append(v == "AGREED")
    class_rate = round(sum(both_class) / len(both_class), 4) if both_class else None
    method = ((policy or {}).get("agreement") or {}).get("method")
    if not policy:
        checks.append(_c("label_quality", BLOCKED, "NO_APPROVED_REQUIREMENTS", agreement=rate))
    elif method not in SUPPORTED_AGREEMENT_METHODS:
        checks.append(_c("label_quality", FAIL, "AGREEMENT_METHOD_NOT_IMPLEMENTED:%s" % method,
                         supported=list(SUPPORTED_AGREEMENT_METHODS)))
    elif rate is None:
        checks.append(_c("label_quality", BLOCKED, "NO_DOUBLE_ANNOTATED_EVENTS",
                         partition=on or "ALL"))
    else:
        need = float(policy["agreement"]["minimum_pass_agreement"])
        checks.append(_c("label_quality", PASS if rate >= need else FAIL,
                         None if rate >= need else "AGREEMENT_BELOW_APPROVED_MINIMUM",
                         agreement=round(rate, 4), minimum=need, partition=on or "ALL",
                         method=method, class_decision_agreement=class_rate))
    # class coverage and independent sessions, per partition the approved policy lists. Counts
    # only - no prediction is made or read, so no held-out performance is inspected.
    parts = sorted((policy or {}).get("class_minimums") or ("TRAIN", "DEV", "HELDOUT"))
    counts = {part: collections.Counter() for part in parts}
    for c in cands:
        part = c.get("partition")
        if part not in counts:
            continue
        for f in c.get("contact_frames") or []:
            r = resolved.get(AS.event_key({"video_sha256": str(c.get("content_sha256") or "")
                                           .lower(), "contact_frame": f}))
            if r and r["label"].get("class_name"):
                counts[part][r["label"]["class_name"]] += 1
    sessions = {part: len({c.get("session_id") for c in cands
                           if c.get("partition") == part and c.get("session_id")})
                for part in parts}
    if not policy:
        checks.append(_c("class_coverage", BLOCKED, "NO_APPROVED_REQUIREMENTS",
                         counts={k: dict(v) for k, v in counts.items()}))
    else:
        short = {part: {cl: counts[part].get(cl, 0) for cl in LB.classes()
                        if counts[part].get(cl, 0) < int(policy["class_minimums"][part][cl])}
                 for part in counts}
        short = {k: v for k, v in short.items() if v}
        few = {part: sessions.get(part, 0) for part, need in
               (policy.get("minimum_independent_sessions") or {}).items()
               if sessions.get(part, 0) < int(need)}
        reasons = [r for r, bad in (("CLASSES_BELOW_APPROVED_MINIMUM", short),
                                    ("TOO_FEW_INDEPENDENT_SESSIONS", few)) if bad]
        checks.append(_c("class_coverage", FAIL if reasons else PASS, ",".join(reasons) or None,
                         short=short, sessions_short=few))
    # the held-out freeze: a person's approval record, checked against the store's timestamps
    fst = HF.status(p, gov)
    if fst["status"] == "NOT_APPROVED":
        checks.append(_c("heldout_freeze", BLOCKED, "NO_HELDOUT_FREEZE_APPROVAL"))
    elif fst["status"] != "APPROVED":
        checks.append(_c("heldout_freeze", FAIL,
                         "FREEZE_%s:%s" % (fst["status"], ",".join(fst.get("reasons") or []))))
    else:
        early = HF.labels_before_freeze(store, cands, fst.get("approved_at")) \
            if store is not None else []
        checks.append(_c("heldout_freeze", FAIL if early else PASS,
                         "HELDOUT_LABELLED_BEFORE_FREEZE" if early else None,
                         heldout_events_labelled_early=len(early),
                         approver_authorised_now=fst.get("approver_authorised_now")))

    # the training configuration
    cfg = _yaml(p["training_config"])
    if not isinstance(cfg, dict):
        checks.append(_c("feature_contract", BLOCKED, "NO_TRAINING_CONFIG"))
        checks.append(_c("training_config", BLOCKED, "NO_TRAINING_CONFIG"))
    else:
        m, t = cfg.get("model") or {}, cfg.get("taxonomy") or {}
        bad = [k for k, ok in (("feature_schema", m.get("feature_schema") == FB.SCHEMA_VERSION),
                               ("window_frames", m.get("window_frames") == 31),
                               ("features_per_frame", m.get("features_per_frame")
                                == FB.FEATURE_COUNT),
                               ("window_mode", m.get("window_mode") == FB.MODE_OFFLINE),
                               ("class_count", t.get("class_count") == 9)) if not ok]
        checks.append(_c("feature_contract", FAIL if bad else PASS,
                         "CONTRACT_MISMATCH:" + ",".join(bad) if bad else None))
        rep_cfg, tr, d = (cfg.get("reproducibility") or {}, cfg.get("training") or {},
                          cfg.get("data") or {})
        missing = [k for k, ok in (
            ("random_seed", isinstance(rep_cfg.get("random_seed"), int)),
            ("deterministic_algorithms", rep_cfg.get("deterministic_algorithms") is True),
            ("split_unit_MATCH", d.get("split_unit") == "MATCH"),
            ("never_select_on_test", ((tr.get("checkpoint_policy") or {})
                                      .get("never_select_on_test")) is True)) if not ok]
        points = str(d.get("split_manifest") or "")
        resolved_cfg = os.path.normcase(os.path.abspath(
            points if os.path.isabs(points) else os.path.join(ROOT, points)))
        resolved_man = os.path.normcase(os.path.abspath(p["dataset_manifest"]))
        if missing:
            checks.append(_c("training_config", FAIL, "NOT_REPRODUCIBLE:" + ",".join(missing)))
        elif not points or resolved_cfg != resolved_man:
            checks.append(_c("training_config", FAIL, "CONFIG_POINTS_AT_A_DIFFERENT_DATASET",
                             config_points_at=_rel(points),
                             gate_manifest=_rel(p["dataset_manifest"])))
        else:
            checks.append(_c("training_config", PASS))

    # partitions, duplicates and leakage (from the data gate)
    if rep is None:
        checks.append(_c("partitions", BLOCKED, "NO_TRAINING_DATASET_MANIFEST"))
        checks.append(_c("duplicates_and_leakage", BLOCKED, "NO_TRAINING_DATASET_MANIFEST"))
    else:
        parts = {c.get("partition") for c in cands}
        leak = next(s for s in rep["set_checks"] if s["check"] == "group_partition_leakage")
        if leak["status"] != PASS:
            checks.append(_c("partitions", FAIL, "GROUP_SPANS_PARTITIONS"))
        elif not {"TRAIN", "DEV", "HELDOUT"} <= parts:
            checks.append(_c("partitions", BLOCKED, "TRAIN_DEV_HELDOUT_NOT_ALL_PRESENT"))
        else:
            checks.append(_c("partitions", PASS))
        row_bad = [k for r in rep["rows"] for k in r["checks"]
                   if k["check"] in ("prior_use", "near_duplicate") and k["status"] != PASS]
        bad = [s["check"] for s in rep["set_checks"] if s["status"] != PASS] + sorted({
            k["check"] for k in row_bad})
        # a near-duplicate found, or bytes an earlier final test consumed, is a FAIL - not
        # merely missing evidence
        failed = any(s["status"] == FAIL for s in rep["set_checks"]) or any(
            k["status"] == FAIL for k in row_bad)
        checks.append(_c("duplicates_and_leakage", FAIL if failed else (BLOCKED if bad else PASS),
                         ",".join(bad) or None))

    # baselines
    base = _json(p["baseline"]) or {}
    checks.append(_c("baseline_reference", PASS if "12-class" in str(base.get("kind")) else
                     BLOCKED, None if base else "NO_BASELINE_RECORD",
                     note="the served 12-class model, scored by name only - a reference, "
                          "never a nine-class baseline"))
    checks.append(_c("nine_class_baseline", NA, "NONE_EXISTS_THE_12_CLASS_MODEL_IS_NOT_ONE"))

    statuses = [c["status"] for c in checks]
    verdict = "READY_FOR_TRAINING" if all(s in (PASS, NA) for s in statuses) else "BLOCKED"
    return {"version": VERSION, "verdict": verdict, "checks": checks,
            "failing": [c["check"] for c in checks if c["status"] in (BLOCKED, FAIL)],
            "creates_weights": False,
            "provenance": {"manifest_sha256": hashlib.sha256(man_raw).hexdigest()
                           if man_raw else None,
                           "requirements_sha256": policy_sha,
                           "acceptance_criteria_sha256": fst["subject"].get(
                               "acceptance_criteria_sha256"),
                           "heldout_freeze_entry_sha256": fst.get("entry_sha256"),
                           "contract_sha256": contract and contract.get("_sha256"),
                           "feature_contract": FB.SCHEMA_VERSION,
                           "class_mapping_sha256": hashlib.sha256(json.dumps(
                               LB.classes()).encode()).hexdigest(),
                           "training_config_sha256": hashlib.sha256(
                               _bytes(p["training_config"]) or b"").hexdigest()}}

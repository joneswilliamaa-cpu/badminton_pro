"""
Two-pass annotation readiness per video, and the training-dataset manifest built from it
(`stroke_annotation_readiness/1`). It checks; it never labels.

    video_readiness(candidate, store, ctx)   the ten steps for one eligible video
    build_manifest(...)                      writes the manifest ONLY when every video is ready

THE TEN STEPS (each PASS / BLOCKED / FAIL)
    1 rights_and_consent     the per-video data gate passes for annotation and training
    2 contract               the approved contract version is the one the labels carry
    3 reviewers              the candidate's annotators and adjudicator hold their permissions
    4 first_pass             every listed contact has a pass-1 label
    5 second_pass            every listed contact has an independent pass-2 label
    6 agreement              pass 1 vs pass 2 compared; disagreements identified
    7 adjudication           every disagreement adjudicated by a third person
    8 history_preserved      the history chain is intact and adjudicated events keep both
                             original labels
    9 schema                 every record validates against the contract
   10 hashes                 video, store and contract hashes recorded
   11 heldout_freeze         HELDOUT videos only (NOT_APPLICABLE otherwise): an approval froze the
                             acceptance criteria and minimums BEFORE any of this video's labels
                             were recorded (`heldout_freeze.py`; owner decision 2026-10-12)
The manifest is the input to `training_gate`; it still needs its own approval there.
"""
from __future__ import annotations

import collections
import datetime
import hashlib
import json
import os
from typing import Any, Dict, List, Sequence

from src.stroke_temporal import annotation_contract as AC
from src.stroke_temporal import annotation_store as AS
from src.stroke_temporal import data_readiness as DR
from src.stroke_temporal import heldout_freeze as HF

VERSION = "stroke_annotation_readiness/1"
PASS, BLOCKED, FAIL = DR.PASS, DR.BLOCKED, DR.FAIL


def _c(name, status, reason=None, **detail):
    out = {"check": name, "status": status}
    if reason:
        out["reason"] = reason
    if detail:
        out["detail"] = detail
    return out


def video_readiness(candidate: Dict[str, Any], store: AS.Store, ctx: Dict[str, Any]
                    ) -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []
    cand = dict(candidate)
    cand["intended_uses"] = sorted(set(cand.get("intended_uses") or []) | {"annotation"})
    row = DR.validate_candidate(cand, ctx, store.contract.get("contract_version"))
    checks.append(_c("rights_and_consent", PASS if row["verdict"] == PASS else row["verdict"],
                     None if row["verdict"] == PASS else ",".join(sorted({
                         k.get("reason") or k["check"] for k in row["checks"]
                         if k["status"] in (BLOCKED, FAIL)}))))
    contract_ok = next(k for k in row["checks"] if k["check"] == "annotation_contract")
    checks.append(_c("contract", contract_ok["status"], contract_ok.get("reason")))
    rev = next(k for k in row["checks"] if k["check"] == "reviewer_authorization")
    checks.append(_c("reviewers", rev["status"], rev.get("reason")))

    sha = str(cand.get("content_sha256") or "").lower()
    frames = list(cand.get("contact_frames") or [])
    keys = [AS.event_key({"video_sha256": sha, "contact_frame": f}) for f in frames]
    agree = store.agreement()
    p1 = [k for k in keys if 1 in store._current_passes(k)]
    p2 = [k for k in keys if 2 in store._current_passes(k)]
    if not frames:
        checks.append(_c("first_pass", BLOCKED, "NO_CONTACTS_LISTED_FOR_THIS_VIDEO"))
    else:
        checks.append(_c("first_pass", PASS if len(p1) == len(keys) else BLOCKED,
                         None if len(p1) == len(keys) else "PASS_1_MISSING",
                         done=len(p1), of=len(keys)))
    checks.append(_c("second_pass", PASS if frames and len(p2) == len(keys) else BLOCKED,
                     None if frames and len(p2) == len(keys) else "PASS_2_MISSING",
                     done=len(p2), of=len(keys)))
    states = collections.Counter(agree.get(k, "INCOMPLETE") for k in keys)
    checks.append(_c("agreement", PASS if frames and states.get("INCOMPLETE", 0) == 0
                     else BLOCKED, None if frames and not states.get("INCOMPLETE")
                     else "COMPARISON_NEEDS_BOTH_PASSES", states=dict(states)))
    queue = set(store.adjudication_queue())
    pending = [k for k in keys if k in queue]
    checks.append(_c("adjudication", PASS if not pending else BLOCKED,
                     None if not pending else "DISAGREEMENTS_NOT_ADJUDICATED",
                     pending=len(pending)))
    broken = store.verify_chain()
    lost = [k for k in keys if "ADJUDICATION" in store._current_passes(k)
            and not {1, 2} <= set(store._current_passes(k))]
    checks.append(_c("history_preserved", FAIL if (broken or lost) else PASS,
                     ("HISTORY_CHAIN_BROKEN" if broken else "ORIGINAL_LABELS_MISSING")
                     if (broken or lost) else None))
    bad = [e["entry_sha256"][:12] for k in keys for e in store.history(k)
           if AC.validate_label(e["record"], store.contract)]
    checks.append(_c("schema", FAIL if bad else PASS, "RECORDS_FAIL_THE_CONTRACT" if bad
                     else None, records=bad[:5]))
    raw = open(store.path, "rb").read() if os.path.exists(store.path) else b""
    checks.append(_c("hashes", PASS, None, video_sha256=sha,
                     store_sha256=hashlib.sha256(raw).hexdigest(),
                     contract_sha256=store.contract.get("_sha256")))
    if cand.get("partition") != "HELDOUT":
        checks.append(_c("heldout_freeze", DR.NA))
    else:
        fst = ctx.get("heldout_freeze") or {"status": "NOT_APPROVED"}
        if fst["status"] == "NOT_APPROVED":
            checks.append(_c("heldout_freeze", BLOCKED, "NO_HELDOUT_FREEZE_APPROVAL"))
        elif fst["status"] != "APPROVED":
            checks.append(_c("heldout_freeze", FAIL, "FREEZE_" + fst["status"]))
        else:
            early = HF.labels_before_freeze(store, [cand], fst.get("approved_at"))
            checks.append(_c("heldout_freeze", FAIL if early else PASS,
                             "HELDOUT_LABELLED_BEFORE_FREEZE" if early else None,
                             labelled_early=len(early)))
    statuses = [k["status"] for k in checks]
    verdict = FAIL if FAIL in statuses else BLOCKED if BLOCKED in statuses else PASS
    return {"version": VERSION, "candidate_id": cand.get("candidate_id"),
            "sha256_prefix": sha[:12], "verdict": verdict, "checks": checks}


def build_manifest(candidates: Sequence[Dict[str, Any]], store: AS.Store, ctx: Dict[str, Any],
                   *, manifest_version: str, requirements_sha256: str, out_path: str
                   ) -> Dict[str, Any]:
    """Write the training-dataset manifest, or refuse. Never partial, never with a gap."""
    rows = [video_readiness(c, store, ctx) for c in candidates]
    not_ready = [r["candidate_id"] for r in rows if r["verdict"] != PASS]
    if not candidates:
        raise ValueError("no candidates: a manifest needs videos")
    if not_ready:
        raise ValueError("not every video is ready: %s" % not_ready)
    set_rep = DR.validate_set(candidates, ctx, store.contract.get("contract_version"))
    leaks = [s for s in set_rep["set_checks"] if s["status"] != PASS]
    if leaks:
        raise ValueError("set-level check failed: %s" % [s.get("reason") for s in leaks])
    if not requirements_sha256:
        raise ValueError("the manifest must record the approved requirements policy hash")
    raw = open(store.path, "rb").read()
    doc = {"schema": "stroke_training_dataset_manifest/1", "manifest_version": manifest_version,
           "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
           "contract_version": store.contract.get("contract_version"),
           "contract_sha256": store.contract.get("_sha256"),
           "requirements_sha256": requirements_sha256,
           "annotation_store": store.path, "annotation_store_sha256":
               hashlib.sha256(raw).hexdigest(), "sandbox": store.sandbox,
           "candidates": [dict(c) for c in candidates],
           "video_sha256": sorted(str(c.get("content_sha256")).lower() for c in candidates)}
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1, sort_keys=True)
    return doc

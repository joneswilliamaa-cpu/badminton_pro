"""
Is a fresh contact evaluation allowed to run? (Phase 7.) Read-only; runs nothing.

    python scripts/contact_evaluation_readiness.py   # outputs/contact_stroke/next_eval/readiness.json

Every prerequisite is read from a record, never assumed:
  plan          the pre-registered plan v1 is intact and its acceptance block is the bar
  footage       rights-cleared, consented footage declared (config/footage_rights_declaration.json)
  people        two distinct ACTIVE contact annotators and a third, distinct adjudicator
                (config/reviewer_registry.json scopes contact_annotation / contact_adjudication)
  dataset       a frozen annotation dataset with a fingerprint
                (outputs/contact_stroke/next_eval/dataset/dataset.json + .sha256)
  exclusion     no dataset unit is in the data-usage registry
  separation    every dataset source assigned to exactly one of TRAIN / CALIBRATION / FINAL_TEST
  scoring       tolerance and scoring rules pre-registered (in the plan)
  authorization an owner record authorizing the one-time consumption of the new final test
                (config/contact_evaluation_authorization.json)
READY only when all hold. Nothing here may write any of those records.
"""
from __future__ import annotations

import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.contact_events import data_usage as DU                        # noqa: E402
from src.contact_events import eval_plan as EP                         # noqa: E402

OUT = os.path.join(ROOT, "outputs", "contact_stroke", "next_eval", "readiness.json")
DATASET = os.path.join(ROOT, "outputs", "contact_stroke", "next_eval", "dataset", "dataset.json")
RIGHTS = os.path.join(ROOT, "config", "footage_rights_declaration.json")
REGISTRY = os.path.join(ROOT, "config", "reviewer_registry.json")
AUTH = os.path.join(ROOT, "config", "contact_evaluation_authorization.json")


def _load(p, default=None):
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else default


def check(rights_path=RIGHTS, registry_path=REGISTRY, dataset_path=DATASET, auth_path=AUTH):
    rows = []

    def row(name, ok, evidence, needs):
        rows.append({"prerequisite": name, "met": bool(ok), "evidence": evidence,
                     "needs": None if ok else needs})

    try:
        plan = EP.load()
        EP.check_acceptance(plan)
        row("plan", True, f"plan v1 intact; acceptance = CONTACT_GROUND_TRUTH_FINAL.json bar; "
            f"policy change recorded: {EP.approved_policy_change() is not None}", None)
    except Exception as exc:                                              # noqa: BLE001
        plan = None
        row("plan", False, f"{type(exc).__name__}: {exc}", "restore the registered plan")
    rights = _load(rights_path, {}) or {}
    decl = [d for d in rights.get("declarations") or [] if isinstance(d, dict)]
    cleared = [d for d in decl if d.get("player_consent_obtained") is True
               and d.get("rights_basis") in (rights.get("rights_basis_values") or [])]
    row("footage", bool(cleared), f"{len(decl)} declaration(s), {len(cleared)} with consent "
        f"and an accepted rights basis", "rights-cleared footage with participant consent, "
        "declared by the person who obtained it")
    reg = _load(registry_path, {}) or {}
    active = [r for r in reg.get("reviewers") or [] if r.get("status") == "ACTIVE"]
    ann = {r.get("reviewer_id") for r in active if "contact_annotation" in (r.get("scope") or [])}
    adj = {r.get("reviewer_id") for r in active
           if "contact_adjudication" in (r.get("scope") or [])} - ann
    row("people", len(ann) >= 2 and len(adj) >= 1,
        f"{len(active)} active reviewer(s); {len(ann)} with contact_annotation; {len(adj)} "
        f"distinct with contact_adjudication",
        "two distinct contact annotators and a third, distinct adjudicator, registered by the "
        "owner")
    ds = _load(dataset_path)
    fp_ok = bool(ds) and os.path.exists(dataset_path + ".sha256") and \
        open(dataset_path + ".sha256", encoding="utf-8").read().strip() == EP.sha_file(dataset_path)
    row("dataset", fp_ok, "frozen dataset and fingerprint present" if fp_ok else
        "no frozen annotation dataset", "annotations under protocol v2, adjudicated, frozen with "
        "a fingerprint")
    units = [u.get("unit") for u in (ds or {}).get("units") or []]
    bad = EP.check_dataset(units) if units else []
    row("exclusion", bool(units) and not bad,
        f"{len(units)} unit(s); {len(bad)} already registered" if units else "no dataset units",
        "a dataset whose units appear nowhere in the data-usage registry")
    splits = {}
    for u in (ds or {}).get("units") or []:
        splits.setdefault(u.get("source"), set()).add(u.get("split"))
    sep = bool(splits) and all(len(v) == 1 for v in splits.values())
    row("separation", sep, f"{len(splits)} source(s); "
        f"{sum(1 for v in splits.values() if len(v) > 1)} in more than one split",
        "each source in exactly one of TRAIN / CALIBRATION / FINAL_TEST, fixed at intake")
    row("scoring", bool(plan) and "matching" in plan and "scoring_of_uncertainty" in plan,
        "tolerance 166.7 ms and scoring rules registered in plan v1" if plan else "no plan",
        "a registered plan")
    auth = _load(auth_path, {}) or {}
    ok_auth = bool(auth.get("approved_by") and auth.get("approved_at")
                   and auth.get("dataset_fingerprint"))
    row("authorization", ok_auth, "authorization recorded" if ok_auth else
        "no owner authorization to consume a new final test",
        "the owner's recorded authorization, naming the frozen dataset fingerprint")
    ready = all(r["met"] for r in rows)
    return {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "status": "READY" if ready else "NOT_READY", "prerequisites": rows,
            "registry_entries": len(DU.entries()),
            "rule": "the final evaluation is not run unless status is READY"}


def main():
    doc = check()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1)
    print(doc["status"])
    for r in doc["prerequisites"]:
        print(f"  {'MET    ' if r['met'] else 'MISSING'} {r['prerequisite']:<14} {r['evidence']}")
    return 0 if doc["status"] == "READY" else 1


if __name__ == "__main__":
    raise SystemExit(main())

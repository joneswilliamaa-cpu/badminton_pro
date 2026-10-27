"""
The owner-action checklist for the hybrid identity trial and release, computed from evidence.

    python scripts/hybrid_owner_checklist.py

Every item's status is read from the record that would prove it; nothing here records,
approves or infers a decision. DONE means the evidence exists; OPEN means the owner (or the
people named) must act; WAITING means an earlier item must be DONE first.
Writes outputs/hybrid_identity_trial/owner_checklist.json.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
import time

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

DECISIONS = os.path.join(ROOT, "config", "hybrid_identity_owner_decisions.json")
TRIAL_CFG = os.path.join(ROOT, "config", "hybrid_identity.trial.yaml")
PROD_CFG = os.path.join(ROOT, "config", "hybrid_identity.yaml")
RIGHTS_REGISTRY = os.path.join(ROOT, "config", "stroke_video_rights_registry.json")
RIGHTS = os.path.join(ROOT, "config", "footage_rights_declaration.json")
CONSENT = os.path.join(ROOT, "config", "first_party_recording_consent.json")
MANIFEST = os.path.join(ROOT, "outputs", "hybrid_identity_trial", "trial_manifest.json")
QUEUE = os.path.join(ROOT, "outputs", "hybrid_identity_trial", "gt_queue",
                     "identity-gt-trial-1.manifest.json")
REAL_QUEUE = os.path.join(ROOT, "artifacts", "identity_ground_truth", "manifests",
                          "identity-gt-trial-1", "manifest.json")
TRIALS = os.path.join(ROOT, "outputs", "hybrid_identity", "real_user_trials.json")
READINESS = os.path.join(ROOT, "outputs", "hybrid_identity", "HYBRID_READINESS.json")
INTAKE = os.path.join(ROOT, "outputs", "hybrid_identity", "collection", "intake_status.json")


def _sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _json(p):
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None


def _script(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def decision(kind):
    d = _json(DECISIONS) or {}
    got = [x for x in d.get("decisions") or [] if x.get("type") == kind]
    return got[-1] if got else None


def checklist():
    tcfg = yaml.safe_load(open(TRIAL_CFG, encoding="utf-8"))["persistent_identity"]["trial"]
    pcfg = yaml.safe_load(open(PROD_CFG, encoding="utf-8"))["persistent_identity"]
    items = []

    def item(oid, title, status, evidence, action, who, depends=()):
        items.append({"id": oid, "title": title, "status": status, "evidence": evidence,
                      "action": action, "who": who, "depends_on": list(depends)})

    # O1 consent text
    ctext = os.path.join(ROOT, tcfg["consent_text"])
    csha = _sha(ctext)
    draft = "DRAFT" in open(ctext, encoding="utf-8").read()
    dec = decision("CONSENT_TEXT_APPROVED")
    ok = (not draft and dec is not None and dec.get("consent_text_sha256") == csha and
          dec.get("consent_version") == tcfg["consent_version"] and dec.get("decided_by"))
    item("O1", "approve the trial consent text", "DONE" if ok else "OPEN",
         {"consent_text": tcfg["consent_text"], "sha256": csha, "contains_DRAFT": draft,
          "approval_recorded": bool(dec), "approval_matches_text": bool(
              dec and dec.get("consent_text_sha256") == csha)},
         "edit or accept the text, remove its DRAFT paragraph, then record a "
         "CONSENT_TEXT_APPROVED decision with that file's sha256 in "
         "config/hybrid_identity_owner_decisions.json", "project owner")
    # O2 footage use for the trial (and the GT reviewers who see the same clips)
    man = _json(MANIFEST)
    rr = {(v.get("file") or {}).get("sha256"): v.get("rights_state") or v.get("rights_status")
          for v in (_json(RIGHTS_REGISTRY) or {}).get("videos", [])}
    srcs = {}
    for it in man["items"]:
        s = it["internal"]["source_video_sha256"]
        srcs.setdefault(s, {"items": 0, "rights": rr.get(s, "NO_RIGHTS_RECORD")})
        srcs[s]["items"] += 1
    declared = {d.get("video_sha256") for d in (_json(RIGHTS) or {}).get("declarations") or []}
    for s, v in srcs.items():
        v["rights_declaration"] = s in declared
    conf = tcfg.get("footage_use_confirmed_by")
    item("O2", "decide whether the trial footage may be shown (participants and GT reviewers)",
         "DONE" if conf else "OPEN",
         {"footage_use_confirmed_by": conf, "sources": {k[:12]: v for k, v in srcs.items()},
          "first_party_consent_sessions": len((_json(CONSENT) or {}).get("declarations")
                                              or [])},
         "either confirm (set trial.footage_use_confirmed_by in "
         "config/hybrid_identity.trial.yaml, after the rights and the depicted players' consent "
         "are settled for every source above) or decline and have a new item set built from "
         "footage that has them", "project owner")
    # O3 reviewer team
    team = _script("hybrid_gt_team").team_check()
    item("O3", "register the four-person identity GT team",
         "DONE" if team["team_formable"] else "OPEN",
         {"team_formable": team["team_formable"], "missing": team["missing"]},
         "add four different people to config/reviewer_registry.json "
         "(outputs/hybrid_identity_trial/reviewer_registry_entries.TEMPLATE.json), then run "
         "python scripts/hybrid_gt_team.py check", "project owner")
    # O4 freeze the staged queue (admin)
    pinned = open(QUEUE + ".sha256").read().strip() if os.path.exists(QUEUE + ".sha256") \
        else None
    frozen = os.path.exists(REAL_QUEUE)
    same = False
    if frozen and pinned:
        from src.identity_gt import manifest as MF
        same = MF.manifest_sha256(MF.load_manifest(REAL_QUEUE)) == pinned
    item("O4", "freeze the 154-segment annotation queue into the GT store (admin)",
         "DONE" if same else ("OPEN" if team["team_formable"] and conf else "WAITING"),
         {"staged_sha256": pinned, "frozen_in_store": frozen, "frozen_equals_staged": same},
         "python scripts/hybrid_trial_gt_manifest.py freeze; then init sessions and assign "
         "A/B/adjudicator (reports/HYBRID_IDENTITY_GT_REVIEW_PROTOCOL.md)", "GT admin",
         ("O2", "O3"))
    # O5 trial with real participants, signed off
    tr = _json(TRIALS) or {}
    signed = bool(tr.get("real_users") and tr.get("signed_off_by"))
    item("O5", "run the trial with real participants and sign it off",
         "DONE" if signed else ("OPEN" if ok and conf else "WAITING"),
         {"real_user_trials_record": os.path.exists(TRIALS),
          "real_users": tr.get("real_users"), "signed_off_by": tr.get("signed_off_by")},
         "recruit participants, issue codes (scripts/hybrid_trial.py add-participant), run "
         "sessions, analyse (scripts/hybrid_trial_analyze.py), sign off, record "
         "outputs/hybrid_identity/real_user_trials.json", "project owner, operator",
         ("O1", "O2"))
    # O6 new consented doubles footage
    intake = _json(INTAKE) or {}
    item("O6", "collect consented, source-independent doubles footage",
         "DONE" if intake.get("status") == "COLLECTION_TARGETS_MET_PENDING_ANCHOR_COUNT"
         else "OPEN",
         {"intake_status": intake.get("status", "not run"),
          "progress": intake.get("calibration_progress")},
         "record and declare footage (rights + per-player consent), assign whole sources to "
         "CALIBRATION / FINAL_TEST before analysis, fill "
         "outputs/hybrid_identity/collection/collection_manifest.json, run "
         "python scripts/hybrid_collection_intake.py", "project owner")
    # O7 performance policy
    pdec = decision("PERFORMANCE_POLICY")
    pol = pcfg.get("performance")
    pok = bool(pdec and pdec.get("decided_by") and pdec.get("decision") in
               ("APPROVED", "AMENDED") and pdec.get("policy") == pol)
    item("O7", "approve or amend the PROPOSED performance policy", "DONE" if pok else "OPEN",
         {"policy_in_config": pol, "decision_recorded": bool(pdec),
          "decision_matches_config": pok},
         "record a PERFORMANCE_POLICY decision in config/hybrid_identity_owner_decisions.json "
         "(an amendment is applied to config/hybrid_identity.yaml first, then performance is "
         "re-measured)", "project owner")
    # O8 providers (optional)
    gate = _script("hybrid_provider_eval_gate").evaluate()
    item("O8", "(optional) approve an identification provider for evaluation",
         "NOT_REQUESTED" if not any(p["approval_status"] == "APPROVED"
                                    for p in gate["providers"]) else "DONE",
         {p["provider"]: p["approval_status"] for p in gate["providers"]},
         "only after O3-O6 give independently labelled data; approval goes in the provider's "
         "registry entry", "project owner", ("O3", "O4", "O6"))
    # O9 release
    rd = _json(READINESS) or {}
    item("O9", "decide on a production rollout",
         "NOT_AVAILABLE" if rd.get("status") != "READY_FOR_PRODUCTION" else "OPEN",
         {"readiness": rd.get("status"),
          "gates": {s: sum(1 for g in rd.get("gates", []) if g["status"] == s)
                    for s in ("PASS", "BLOCKED", "FAIL")}},
         "only when all 23 gates pass (python scripts/hybrid_identity.py readiness)",
         "project owner", ("O1", "O2", "O3", "O4", "O5", "O6", "O7"))
    return {"measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "note": "computed from records; nothing here records or approves a decision",
            "items": items,
            "open": [i["id"] for i in items if i["status"] in ("OPEN", "WAITING")]}


def main() -> int:
    res = checklist()
    out = os.path.join(ROOT, "outputs", "hybrid_identity_trial", "owner_checklist.json")
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(res, fh, indent=1)
    for i in res["items"]:
        print(f"{i['id']} {i['status']:13s} {i['title']}")
    print("written", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

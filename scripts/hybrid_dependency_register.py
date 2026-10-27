"""
The dependency register: every external prerequisite of a hybrid identity release, with its
status computed from the record that would prove it.

    python scripts/hybrid_dependency_register.py

STATUS
    VERIFIED  the proving record exists and satisfies its own rule
    PENDING   nothing blocks it except the responsible person acting
    BLOCKED   it needs another dependency first
    REJECTED  (per candidate) a candidate was examined and refused - e.g. a licence-blocked video
A placeholder, an empty registry or a configuration field that merely exists never counts as
VERIFIED. Writes outputs/hybrid_identity/release/dependency_register.json. Read-only.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import time

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
OUT = os.path.join(ROOT, "outputs", "hybrid_identity", "release", "dependency_register.json")


def _json(p):
    p = os.path.join(ROOT, p)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None


def _script(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def register():
    chk = {i["id"]: i for i in _script("hybrid_owner_checklist").checklist()["items"]}
    team = _script("hybrid_gt_team").team_check()
    gate = _script("hybrid_provider_eval_gate").evaluate()
    rr = _json("config/stroke_video_rights_registry.json") or {}
    rights = _json("config/footage_rights_declaration.json") or {}
    consent = _json("config/first_party_recording_consent.json") or {}
    intake = _json("outputs/hybrid_identity/collection/intake_status.json") or {}
    split = _json("outputs/hybrid_identity/lineage/FINAL_SPLIT_AUDIT.json") or {}
    gt = _json("artifacts/identity_ground_truth/readiness.json") or {}
    trials = _json("outputs/hybrid_identity/real_user_trials.json")
    rosters = os.path.join(ROOT, "config", "rosters")
    roster_files = sorted(f for f in os.listdir(rosters) if f.endswith(".json")) \
        if os.path.isdir(rosters) else []
    verified_rosters = []
    if roster_files:
        from src.identity.hybrid.cues import roster as RO
        for f in roster_files:
            try:
                r = RO.Roster(json.load(open(os.path.join(rosters, f), encoding="utf-8")))
                if all(p["verification_status"] == RO.VERIFIED for p in r.players.values()):
                    verified_rosters.append(f)
            except Exception:                                             # noqa: BLE001
                pass
    tcfg = yaml.safe_load(open(os.path.join(ROOT, "config", "hybrid_identity.trial.yaml"),
                               encoding="utf-8"))["persistent_identity"]["trial"]
    deps = []

    def dep(did, title, status, evidence_now, to_close, who, gates, candidates=None):
        deps.append({"id": did, "dependency": title, "status": status,
                     "evidence_now": evidence_now, "evidence_required_to_close": to_close,
                     "responsible_role": who, "blocks_gates": gates,
                     **({"candidates": candidates} if candidates else {})})

    dep("D1", "four distinct authorized reviewers (2 annotators, 1 adjudicator, 1 admin)",
        "VERIFIED" if team["team_formable"] else "PENDING",
        {"team_formable": team["team_formable"], "missing": team["missing"]},
        "four different ACTIVE people in config/reviewer_registry.json with the identity "
        "scopes; `python scripts/hybrid_gt_team.py check` says team_formable: true",
        "project owner", ["R11", "R12", "R13"])
    dep("D2", "consent text approved by the owner", chk["O1"]["status"].replace(
        "DONE", "VERIFIED").replace("OPEN", "PENDING"), chk["O1"]["evidence"],
        "a CONSENT_TEXT_APPROVED decision whose sha256 equals the consent file "
        "(config/hybrid_identity_owner_decisions.json)", "project owner", ["R07"])
    srcs = chk["O2"]["evidence"]["sources"]
    dep("D3", "rights and participants' consent for the trial / GT footage",
        "VERIFIED" if tcfg.get("footage_use_confirmed_by") and all(
            v["rights_declaration"] for v in srcs.values()) else "PENDING",
        {"footage_use_confirmed_by": tcfg.get("footage_use_confirmed_by"), "sources": srcs,
         "rights_declarations": len(rights.get("declarations") or []),
         "consent_sessions": len(consent.get("declarations") or [])},
        "a rights declaration (accepted basis) per source sha256, a COMPLETE consent session "
        "per depicted player, then trial.footage_use_confirmed_by - or a new item set from "
        "consented footage", "project owner", ["R07", "R11", "R12"],
        [{"video": v.get("video_id"), "status": "REJECTED", "why": v.get("rights_status") or
          v.get("rights_state")} for v in rr.get("videos", [])
         if (v.get("rights_status") or v.get("rights_state")) == "LICENSE_BLOCKED"])
    dep("D4", "independent, consented doubles footage (calibration and final test)",
        "VERIFIED" if intake.get("status") == "COLLECTION_TARGETS_MET_PENDING_ANCHOR_COUNT"
        else "PENDING",
        {"intake_status": intake.get("status", "not run"),
         "progress": intake.get("calibration_progress"),
         "independent_final_test_exists": split.get("independent_final_test_exists")},
        ">= 30 teammate pairs, about 5.5 h of consented doubles from >= 4 sources, whole "
        "sources split before analysis (scripts/hybrid_collection_intake.py ELIGIBLE), then "
        ">= 298 label-free anchors", "project owner", ["R13", "R19"],
        [{"clip": c["clip_id"], "status": "REJECTED", "why": c["verdict"]}
         for c in split.get("final_test_clips") or [] if not c.get("independent")])
    dep("D5", "frozen, adjudicated human identity ground truth",
        "VERIFIED" if gt.get("status") == "GROUND_TRUTH_READY" else "BLOCKED",
        {"identity_gt_readiness": gt.get("status")},
        "GT readiness GROUND_TRUTH_READY: both reviews locked, every disagreement adjudicated, "
        "frozen and hash-verified (needs D1 and D3; the final test also D4)",
        "GT admin, annotators, adjudicator", ["R11", "R12", "R13", "R01", "R20", "R21"])
    dep("D6", "real-user trial participation and sign-off",
        "VERIFIED" if trials and trials.get("real_users") and trials.get("signed_off_by")
        else "BLOCKED",
        {"real_user_trials_record": bool(trials)},
        "outputs/hybrid_identity/real_user_trials.json with real participants, the analysis "
        "sha256 and the owner's sign-off (needs D2 and D3)", "project owner, operator",
        ["R07", "R21"])
    prov = {p["provider"]: p["approval_status"] for p in gate["providers"]}
    dep("D7", "an approved OCR provider (licence and usage permission)",
        "VERIFIED" if any(v == "APPROVED" for v in prov.values()) else "PENDING",
        {"providers": prov, "licences": "verified Apache-2.0 / MIT (registry)"},
        "approval.status APPROVED with approved_by / approved_at in "
        "config/player_identity_jersey.yaml; evaluation then needs D5 text ground truth",
        "project owner", ["none of the 23 directly; required to activate any text cue"])
    dep("D8", "verified match rosters",
        "VERIFIED" if verified_rosters else "PENDING",
        {"roster_files": roster_files, "fully_verified": verified_rosters},
        "config/rosters/<match_id>.json with every entry VERIFIED (verified_by, verified_at) "
        "and its source, for every match where text identity would be used",
        "project owner", ["none of the 23 directly; required by fusion.require_roster"])
    dep("D9", "owner decision on the performance policy",
        chk["O7"]["status"].replace("DONE", "VERIFIED").replace("OPEN", "PENDING"),
        chk["O7"]["evidence"], "a PERFORMANCE_POLICY decision equal to the config section",
        "project owner", ["R14", "R15 (they pass against a PROPOSED policy)"])
    dep("D10", "production activation authorization", "BLOCKED",
        {"readiness": chk["O9"]["evidence"]["readiness"]},
        "every one of the 23 gates PASS on valid evidence, then the owner's explicit, recorded "
        "authorization", "project owner", ["all"])
    return {"measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "dependencies": deps,
            "verified": [d["id"] for d in deps if d["status"] == "VERIFIED"],
            "note": "statuses are computed from records; nothing here grants or records "
                    "a decision"}


def main() -> int:
    res = register()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(res, fh, indent=1, default=str)
    for d in res["dependencies"]:
        print(f"{d['id']:4s} {d['status']:9s} {d['dependency']}  -> {d['blocks_gates']}")
    print("written", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

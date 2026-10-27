"""
The four-person identity ground-truth team: readiness check, registry template, rehearsal.

    python scripts/hybrid_gt_team.py check       # read-only: can a valid team be formed now?
    python scripts/hybrid_gt_team.py template    # entries for the OWNER to fill in (not a registration)
    python scripts/hybrid_gt_team.py rehearse    # the whole workflow in a SANDBOX with test principals

The team (reports/HYBRID_IDENTITY_HUMAN_GROUND_TRUTH.md): PRIMARY_A and PRIMARY_B (scope
player_identity_annotation), ADJUDICATOR (player_identity_adjudication) and an ADMIN
(player_identity_gt_admin) - four different people. The service enforces it: one person cannot
hold two of A/B/adjudicator in a session, nobody holding the admin scope can be assigned a
reviewer role, and nobody reviewing an unfinished session can receive an admin token.

`check` never writes the registry. `template` writes a file of placeholders whose status is
not ACTIVE, so an unedited copy authorises nobody. `rehearse` runs in a temporary store with a
temporary registry of TEST principals and synthetic videos (src/tests/identity_gt_fixtures.py);
every label in it is scripted test input, discarded with the sandbox, and never ground truth.
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "src", "tests"))

from src.identity_gt import schema as S                                 # noqa: E402

REGISTRY = os.path.join(ROOT, "config", "reviewer_registry.json")
REAL_GT_ROOT = os.path.join(ROOT, "artifacts", "identity_ground_truth")
OUT = os.path.join(ROOT, "outputs", "hybrid_identity_trial")
ANN, ADJ, ADM = (S.ROLE_SCOPE[S.PRIMARY_A], S.ROLE_SCOPE[S.ADJUDICATOR],
                 S.ROLE_SCOPE[S.ADMIN])


def team_check(registry_path: str = REGISTRY) -> dict:
    doc = json.load(open(registry_path, encoding="utf-8"))
    act = [r for r in doc.get("reviewers", []) if r.get("status") == "ACTIVE"]

    def has(r, sc):
        return sc in (r.get("scope") or [])
    ann = [r["reviewer_id"] for r in act if has(r, ANN) and not has(r, ADM)]
    adj = [r["reviewer_id"] for r in act if has(r, ADJ) and not has(r, ADM)]
    adm = [r["reviewer_id"] for r in act if has(r, ADM)]
    team = None
    for a, b in itertools.combinations(ann, 2):
        c = next((x for x in adj if x not in (a, b)), None)
        d = next((x for x in adm if x not in (a, b, c)), None)
        if c and d:
            team = {"PRIMARY_A": a, "PRIMARY_B": b, "ADJUDICATOR": c, "ADMIN": d}
            break
    need = {"annotators": (2, ann, f"ACTIVE, scope {ANN!r}, no admin scope"),
            "adjudicators": (1, adj, f"ACTIVE, scope {ADJ!r}, no admin scope, not one of "
                                     f"the two annotators"),
            "admins": (1, adm, f"ACTIVE, scope {ADM!r}, none of the other three")}
    missing = [f"{n - len(have)} more {what[:-1] if n - len(have) == 1 else what} ({how})"
               for what, (n, have, how) in need.items() if len(have) < n]
    return {"registry": os.path.relpath(registry_path, ROOT).replace("\\", "/"),
            "registry_state": doc.get("reviewer_registry_state"),
            "active_reviewers": len(act),
            "eligible": {"annotators": ann, "adjudicators": adj, "admins": adm},
            "team_formable": team is not None, "team": team,
            "missing": [] if team else missing or ["four different people with the scopes "
                                                   "above"],
            "written": "nothing (read-only)"}


def template() -> dict:
    def entry(role, scope):
        return {"reviewer_id": f"<FILL: {role} - the person's own email or stable id>",
                "display_name": "<FILL: the person's name>",
                "role": "BADMINTON_DOMAIN_REVIEWER",
                "status": "<FILL: ACTIVE only after the person has agreed to the protocol>",
                "registered_at": "<FILL: ISO time of registration>",
                "scope": [scope],
                "identity_source": "<FILL: how the owner verified who this person is>",
                "scope_changes": [{"scope": scope, "change": "ADDED", "at": "<FILL>",
                                   "authorised_by": "<FILL: the project owner>",
                                   "previous_scope": []}]}
    return {"_read_me": [
        "A TEMPLATE for the project owner. It registers nobody: every status is a placeholder, "
        "and check_reviewer accepts only status ACTIVE.",
        "Four DIFFERENT people. Nobody in this list may also be a trial participant for the same "
        "clips, and the admin may not hold an annotation or adjudication scope.",
        "Add the filled entries to config/reviewer_registry.json 'reviewers', set "
        "reviewer_registry_state accordingly, then run: python scripts/hybrid_gt_team.py check"],
        "entries": [entry("annotator A", ANN), entry("annotator B", ANN),
                    entry("adjudicator", ADJ), entry("GT admin", ADM)]}


def rehearse() -> dict:
    import identity_gt_fixtures as F
    w = F.World()
    checks = []

    def check(name, fn, expect=None, detail=None):
        try:
            got = fn()
            ok = expect is None
            obs = "returned" if expect is None else f"NOT refused (expected {expect.__name__})"
        except Exception as exc:                                          # noqa: BLE001
            got, ok = None, expect is not None and isinstance(exc, expect)
            obs = f"{type(exc).__name__}: {str(exc)[:140]}"
        checks.append({"check": name, "pass": ok, "observed": obs,
                       **({"detail": detail} if detail else {})})
        return got
    try:
        assert os.path.normcase(os.path.abspath(w.root)) != os.path.normcase(REAL_GT_ROOT)
        assert os.path.normcase(os.path.abspath(w.registry)) != os.path.normcase(REGISTRY)
        doc = json.load(open(w.registry, encoding="utf-8"))
        both = "test.admin.annotator@example.invalid"
        doc["reviewers"].append({"reviewer_id": both, "display_name": "TEST ADMIN+ANNOTATOR",
                                 "status": "ACTIVE", "role": "BADMINTON_DOMAIN_REVIEWER",
                                 "scope": [ADM, ANN, ADJ],
                                 "_fixture": "TEST PRINCIPAL - not a person"})
        with open(w.registry, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        s = w.session()                                    # A, B, adjudicator C assigned
        sid, svc, admin = s["sid"], w.svc, w.admin
        # ---- role separation
        check("separation: the same person as A and B", lambda: svc.assign(
            admin, sid, F.A_ID, S.PRIMARY_B), S.Conflict)
        check("separation: a second PRIMARY_A while one is active", lambda: svc.assign(
            admin, sid, F.D_ID, S.PRIMARY_A), S.Conflict)
        s2 = svc.create_session(admin, w.manifest_id, "vid_singles")["session_id"]
        svc.assign(admin, s2, F.E_ID, S.PRIMARY_A)
        check("separation: an annotator as adjudicator of the same session",
              lambda: svc.assign(admin, s2, F.E_ID, S.ADJUDICATOR), S.Conflict)
        check("separation: an admin-scope holder as annotator", lambda: svc.assign(
            admin, s2, both, S.PRIMARY_B), S.Conflict)
        check("separation: an admin-scope holder as adjudicator", lambda: svc.assign(
            admin, s2, both, S.ADJUDICATOR), S.Conflict)
        # ---- authorization
        for rid, why in (("nobody@example.invalid", "unregistered"),
                         (F.INACTIVE_ID, "inactive"), (F.OUTSIDER_ID, "unrelated scope"),
                         (F.C_ID, "adjudicator scope used as annotator")):
            check(f"authorization: {why} reviewer refused", lambda rid=rid: svc.assign(
                admin, s2, rid, S.PRIMARY_B), S.Forbidden)
        for name, fn in (("create a session", lambda: svc.create_session(
                             s["a"], w.manifest_id, "vid_singles")),
                         ("assign", lambda: svc.assign(s["a"], sid, F.D_ID, S.PRIMARY_B)),
                         ("read agreement", lambda: svc.agreement(s["a"], sid)),
                         ("freeze", lambda: svc.freeze(s["a"], sid, "x")),
                         ("export the final GT", lambda: svc.export_final(s["a"], sid))):
            check(f"authorization: an annotator cannot {name}", fn, S.Forbidden)
        item = s["items"][0]
        check("authorization: the adjudicator cannot submit primary labels",
              lambda: svc.submit(s["c"], item["item_id"], F.whole(item, "PLAYER_1")),
              S.Forbidden)
        s3 = svc.create_session(admin, w.manifest_id, "vid_singles")["session_id"]
        d = svc.assign(admin, s3, F.D_ID, S.PRIMARY_A)
        svc.revoke_token(admin, d["token_id"], "rehearsal: revoked token")
        check("authorization: a revoked token is refused", lambda: svc.whoami(d["token"]),
              S.AuthError)
        # ---- blindness and annotation permissions
        blob = F.primary_blob(w, s, s["a"])
        leaks = [m for m in F.MODEL_STRINGS if m in blob]
        checks.append({"check": "blindness: an annotator sees no model output",
                       "pass": not leaks, "observed": f"model strings found: {leaks}"})
        labels_a = {it["item_id"]: F.whole(it, f"PLAYER_{1 + k % 2}")
                    for k, it in enumerate(s["items"])}
        labels_b = dict(labels_a)
        flip = s["items"][-1]
        labels_b[flip["item_id"]] = F.whole(flip, "PLAYER_3")          # one disagreement
        F.answer_all(svc, s["a"], s["items"], labels_a)
        mine_b = svc.export_mine(s["b"])
        checks.append({"check": "blindness: B cannot see A's answers",
                       "pass": "PLAYER_2" not in json.dumps(mine_b, default=str),
                       "observed": "B's export holds only B's own (empty) work"})
        check("permission: disagreements are not shown before both reviews lock",
              lambda: svc.start_adjudication(admin, sid), S.Conflict)
        F.answer_all(svc, s["b"], s["items"], labels_b)
        svc.lock(s["a"], confirm=True)
        check("permission: a locked review cannot be changed", lambda: svc.submit(
            s["a"], item["item_id"], F.whole(item, "PLAYER_4")), S.Conflict)
        svc.lock(s["b"], confirm=True)
        # ---- the workflow
        ag = check("workflow: agreement after both locks", lambda: svc.agreement(admin, sid))
        st = check("workflow: start adjudication", lambda: svc.start_adjudication(admin, sid))
        dis = svc.disagreements(s["c"])["disagreements"]
        checks.append({"check": "workflow: the scripted disagreement reaches the adjudicator",
                       "pass": len(dis) >= 1, "observed": f"{len(dis)} disagreement(s)"})
        F.decide_all(w, s)
        fz = check("workflow: freeze", lambda: svc.freeze(admin, sid, "rehearsal-gt-1"))
        vf = check("workflow: verify reproduces the hash", lambda: svc.verify(admin, sid))
        again = check("workflow: a repeated freeze verifies, never rewrites",
                      lambda: svc.freeze(admin, sid, "rehearsal-gt-1"))
        ex = check("workflow: the admin exports the frozen GT", lambda: svc.export_final(
            admin, sid))
        if fz and again:
            checks.append({"check": "workflow: repeated freeze gives the same hash",
                           "pass": fz.get("ground_truth_hash") == again.get(
                               "ground_truth_hash"), "observed": "compared"})
        summary = {"agreement_keys": sorted(ag)[:8] if isinstance(ag, dict) else None,
                   "adjudication_opened": bool(st), "verify": vf,
                   "exported_records": (ex or {}).get("document", {}).get("record_count")}
    finally:
        w.close()
    return {"measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "what": "REHEARSAL in a temporary store and registry with TEST principals and "
                    "synthetic videos. No label here is ground truth; nothing was written to "
                    "the real store or registry; the sandbox was deleted.",
            "checks": checks, "passed": sum(c["pass"] for c in checks), "of": len(checks),
            "verdict": "PASS" if all(c["pass"] for c in checks) else "FAIL",
            "summary": summary}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("check", "template", "rehearse"))
    args = ap.parse_args(argv)
    os.makedirs(OUT, exist_ok=True)
    if args.cmd == "check":
        res, name = team_check(), "gt_team_check.json"
    elif args.cmd == "template":
        res, name = template(), "reviewer_registry_entries.TEMPLATE.json"
    else:
        res, name = rehearse(), "gt_workflow_rehearsal.json"
    path = os.path.join(OUT, name)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(res, fh, indent=1, default=str)
    print(json.dumps(res, indent=1, default=str)[:4000])
    print("written", path)
    return 0 if args.cmd != "rehearse" or res["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""
Operator commands for the hybrid identity real-user trial (NON-PRODUCTION).

    set HYBRID_IDENTITY_CONFIG=config/hybrid_identity.trial.yaml
    python scripts/hybrid_trial.py add-participant --operator "<your name>" [--test]
    python scripts/hybrid_trial.py withdraw --participant tp_... --operator "<name>" --reason "..."
    python scripts/hybrid_trial.py verify          # hash chains + picture hashes
    python scripts/hybrid_trial.py export          # raw records -> outputs/hybrid_identity_trial/export.json
    python scripts/hybrid_trial.py status

A participant's study code is printed ONCE and is not stored in clear anywhere. `--test` marks a
test principal (used to check the screens and the isolation): test principals may run before the
owner's footage confirmation and are excluded from every analysis. This tool never creates a
participant on its own initiative and never answers on anyone's behalf.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity.hybrid import config as HC                            # noqa: E402
from src.identity.hybrid import service as HS                           # noqa: E402
from src.identity.hybrid import shadow as SH                            # noqa: E402
from src.identity.hybrid import trial as TR                             # noqa: E402


def service():
    cfg = HC.load()
    if cfg["instance"] != "trial":
        raise SystemExit("refused: HYBRID_IDENTITY_CONFIG must name a trial configuration "
                         "(config/hybrid_identity.trial.yaml)")
    return TR.TrialService(cfg, HS.HybridIdentityService(cfg, SH.production_identity_section()))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add-participant")
    a.add_argument("--operator", required=True)
    a.add_argument("--test", action="store_true")
    w = sub.add_parser("withdraw")
    w.add_argument("--participant", required=True)
    w.add_argument("--operator", required=True)
    w.add_argument("--reason", required=True)
    sub.add_parser("verify")
    sub.add_parser("export")
    sub.add_parser("status")
    args = ap.parse_args(argv)
    ts = service()
    if args.cmd == "add-participant":
        r = ts.register_participant(args.operator, is_test=args.test)
        print(f"participant {r['participant_id']}{' (TEST)' if args.test else ''}")
        print(f"study code (shown once): {r['token']}")
        return 0
    if args.cmd == "withdraw":
        ts.withdraw(args.participant, args.operator, args.reason)
        print("withdrawal recorded (append-only; the participant is excluded from analysis)")
        return 0
    if args.cmd == "verify":
        probs = ts.verify_chains()
        bad = [it["item_id"] for it in ts.items.values() if not ts._intact(it)]
        man = TR.file_sha256(TR._abs(ts.cfg["trial"]["manifest"]))
        pinned = open(TR._abs(ts.cfg["trial"]["manifest"]) + ".sha256").read().strip()
        print(json.dumps({"chain_problems": probs, "items_with_changed_pictures": bad,
                          "manifest_sha256": man, "manifest_matches_pinned": man == pinned},
                         indent=1))
        return 0 if not probs and not bad and man == pinned else 1
    if args.cmd == "export":
        out = os.path.join(ts.root, "export.json")
        with open(out, "w", encoding="utf-8") as fh:
            json.dump(ts.export(), fh, indent=1, default=str)
        print("written", out)
        return 0
    ex = ts.export()
    test = {p["participant_id"] for p in ex["participants"] if p["is_test"]}
    real = [p for p in ex["participants"] if not p["is_test"]]
    print(json.dumps({"participants_real": len(real), "participants_test": len(test),
                      "consents": len(ex["consents"]), "sessions": len(ex["sessions"]),
                      "events": len(ex["events"]),
                      "events_real": sum(e["participant_id"] not in test for e in ex["events"]),
                      "withdrawals": len(ex["withdrawals"]),
                      "footage_use_confirmed_by": ts.cfg["trial"]["footage_use_confirmed_by"]},
                     indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

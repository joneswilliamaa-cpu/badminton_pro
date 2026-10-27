"""
Hybrid identity: the operator command line.

    python scripts/hybrid_identity.py status                     the configured / effective rollout
    python scripts/hybrid_identity.py issue-user-token --user-id U --operator NAME
                                                                 a user's sign-in code (shown once)
    python scripts/hybrid_identity.py shadow --session S         shadow-run one stored analysis
                                                                 (outputs/analysis/S.json)
    python scripts/hybrid_identity.py readiness                  reports/HYBRID_IDENTITY_READINESS.md

Rollback is one line in config/hybrid_identity.yaml: `enabled: false`.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity.hybrid import config as HC                             # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    p = sub.add_parser("issue-user-token")
    p.add_argument("--user-id", required=True)
    p.add_argument("--operator", required=True)
    p = sub.add_parser("shadow")
    p.add_argument("--session", required=True)
    sub.add_parser("readiness")
    a = ap.parse_args(argv)
    if a.cmd == "status":
        cfg = HC.load()
        roll, why = HC.effective_rollout(cfg)
        print(json.dumps({"enabled": cfg["enabled"], "configured_rollout": cfg["rollout"],
                          "effective_rollout": roll, "why": why,
                          "readiness": HC.readiness_status(),
                          "config_digest": HC.digest(cfg)}, indent=1))
        return 0
    if a.cmd == "issue-user-token":
        from src.identity.hybrid import service as SV
        out = SV.HybridIdentityService().issue_user_token(a.user_id, a.operator)
        print("Sign-in code (shown once; give it to the user privately):")
        print(json.dumps(out, indent=1))
        return 0
    if a.cmd == "shadow":
        from src.identity.hybrid import shadow as SH
        with open(os.path.join(ROOT, "outputs", "analysis", f"{a.session}.json"),
                  encoding="utf-8") as fh:
            analysis = json.load(fh)
        cfg = HC.load()
        if HC.effective_rollout(cfg)[0] == HC.OFF:
            cfg = HC.load(override={"enabled": True, "rollout": "shadow"})
            print("(configured OFF: running this one shadow pass explicitly)")
        rec = SH.after_identity(analysis, hcfg=cfg)
        print(json.dumps({k: v for k, v in (rec or {}).items() if k != "path"}, indent=1,
                         default=str)[:4000])
        return 0
    if a.cmd == "readiness":
        from src.identity.hybrid import readiness as RD
        res = RD.write()
        print(res["status"])
        for g in res["gates"]:
            print(f"  [{g['status']}] {g['id']} {g['gate']}")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

"""
Authoritative evaluation registration - the command (src/stroke_temporal/evaluation_registration.py).

    python scripts/evaluation_registration.py template
        prints an empty request (writes nothing)
    python scripts/evaluation_registration.py check --request R.json [--video PATH] [--owner-list P]
        read-only: every reason the request could not be registered today. The video file is read
        (hashed) only when the records clear its bytes for the purpose. Exit 0 when none, else 1.
    python scripts/evaluation_registration.py status --sha SHA256 [--video PATH]
        read-only: the held-out designation of those bytes, re-validated now
    python scripts/evaluation_registration.py approve | register | withdraw ...
        REFUSED (exit 2): every act needs authenticated attestations, and the project has no
        authenticated-identity provider. Registration stays impossible until the owner supplies
        one; this command never creates a record without it.

Nothing here creates or edits a rights, consent, permission, reviewer, partition or approval
record, and no video is decoded.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_temporal import evaluation_registration as ER                # noqa: E402

TEMPLATE = {"schema": ER.REQUEST_SCHEMA, "video_sha256": "<64-hex sha256 of the exact file>",
            "video_bytes": 0, "source": "<source family, e.g. FIRST_PARTY_RECORDING>",
            "dataset": "<dataset name>", "session_id": "<consent session id>",
            "match_group": "<match id>", "purpose": sorted(ER.PURPOSES)[0],
            "protocol_sha256": "<the frozen protocol's sha256>", "partition": ER.HELDOUT,
            "reviewers": {"pass_1": "<reviewer id>", "pass_2": "<reviewer id>",
                          "adjudicator": "<reviewer id>"},
            "near_duplicate_check": {"method": "<how>", "result": "NONE_FOUND",
                                     "checked_by": "<reviewer id>", "checked_at": "<ISO time>"},
            "annotation_contract_version": "<approved contract version>",
            "registrant": "<reviewer id>"}
REFUSAL = ("NO_AUTHENTICATION_PROVIDER: approvals, registrations and withdrawals need an "
           "authenticated attestation from every person named, and the project has no "
           "authenticated-identity provider. Nothing was written.")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("act", choices=("template", "check", "status", "approve", "register",
                                    "withdraw"))
    ap.add_argument("--request")
    ap.add_argument("--video")
    ap.add_argument("--owner-list")
    ap.add_argument("--sha")
    a = ap.parse_args(argv)
    if a.act == "template":
        print(json.dumps(TEMPLATE, indent=1))
        return 0
    if a.act in ("approve", "register", "withdraw"):
        print(REFUSAL)
        return 2
    reg = ER.Registrar({"owner_candidates": a.owner_list} if a.owner_list else None)
    if a.act == "status":
        if not a.sha:
            ap.error("status needs --sha")
        print(json.dumps(reg.status(a.sha.lower(), video_path=a.video), indent=1,
                         sort_keys=True))
        return 0
    if not a.request:
        ap.error("check needs --request")
    with open(a.request, encoding="utf-8-sig") as fh:
        req = json.load(fh)
    res = reg.check(req, act="CHECK", video_path=a.video)
    print(json.dumps({"request_sha256": res["request_sha256"], "problems": res["problems"],
                      "bytes_checked": res["bytes_checked"]}, indent=1))
    return 0 if not res["problems"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

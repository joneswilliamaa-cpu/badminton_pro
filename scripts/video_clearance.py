"""
Where does one video stand on the rights records? Read-only: it reads the records, never the video.

    python -X utf8 scripts/video_clearance.py --sha256 HEX [--use product|evaluation|...] [--json]
    python -X utf8 scripts/video_clearance.py --steps [--use ...]

--sha256 is the digest of the exact file to be analysed, computed by the person who holds it, e.g.
    PowerShell:  (Get-FileHash -Algorithm SHA256 "D:\\clips\\session.mp4").Hash.ToLower()
This tool is never given the file, so it cannot read, hash or decode it. A re-encoded or trimmed
copy is a different video with a different digest.

For each check of the project's gate (src/stroke_temporal/data_readiness.validate_candidate, asked
the way the dashboard's upload box asks it: streamlit_app/services/video_eligibility_service.py) it
prints PASS / NA / BLOCKED / FAIL, the reason, and which record settles it. It also prints the
digest of the video's current rights declaration, which a RIGHTS_CLEARED decision must name
(--declaration-sha256). `--steps` prints the owner's checklist for the use, with how many of each
record exist now.

It writes nothing, records nothing and approves nothing. Exit 0 when the records clear the video
for the use, 1 when they do not, 2 on an error.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_temporal import data_readiness as DR                        # noqa: E402
from streamlit_app.services import video_eligibility_service as VE          # noqa: E402

ORDER = {DR.FAIL: 0, DR.BLOCKED: 1, DR.NA: 2, DR.PASS: 3}
# checks whose failure no record can lift: the source family, a licence block, a consumed test
NEVER = ("license_scope", "documentary_finding", "prior_use")

# which record settles each check of the gate; the test pins that every check the gate emits is here
SETTLED_BY = {
    "source_identity": "the candidate entry (config/coach_video_candidates.json): content_sha256",
    "license_scope": "nothing: research-only and broadcast sources are never cleared for this use",
    "documentary_finding": ("a current RIGHTS_CLEARED review decision; a LICENSE_BLOCKED finding "
                            "is never lifted"),
    "rights_review": ("the review decision (config/footage_rights_review_ledger.jsonl), by a "
                      "DATASET_RIGHTS_REVIEW holder, on the current rights declaration"),
    "rights_declaration": "the rights declaration (config/footage_rights_declaration.json)",
    "player_consent": ("the consent declaration (config/first_party_recording_consent.json) and "
                       "the candidate entry's session_id"),
    "collection_context": ("the consent declaration (recording_owner, recording_location, "
                           "recording_date) and the candidate entry's session_id"),
    "storage_permitted": "a valid rights declaration",
    "reviewer_authorization": ("the candidate entry's reviewers {annotators: [two], adjudicator}, "
                               "and their grants in config/stroke_permission_ledger.jsonl"),
    "annotation_contract": ("the contract approval (config/stroke_annotation_contract.approvals."
                            "jsonl) and the candidate entry's annotation_contract_version"),
    "match_grouping": "the candidate entry: group",
    "prior_use": "nothing: these bytes were already consumed as a final test, or are held out",
    "near_duplicate": ("the candidate entry: near_duplicate_check {method, result: NONE_FOUND}, "
                       "recording the check actually made"),
    "partition": "the candidate entry: partition (TRAIN, DEV or HELDOUT)",
}


def _print_check(r) -> None:
    print("video %s for %s use: %s" % (
        (r["sha256"] or "?")[:16], r["use"],
        "the records clear it" if r["cleared_by_records"] else
        "%s (not cleared by the records)" % (r["verdict"] or "not decided")))
    if r.get("error"):
        print("  error: %s (nothing is claimed)" % r["error"])
        return
    never = [k for k in r["checks"] if k["status"] == DR.FAIL and k["check"] in NEVER]
    if never:
        print("  No record can clear these bytes for %s use: %s" % (
            r["use"], ", ".join(k["reason"] or k["check"] for k in never)))
    for k in sorted(r["checks"], key=lambda k: (ORDER.get(k["status"], 0), k["check"])):
        print("  %-14s %-24s %s" % (k["status"], k["check"], k["reason"] or ""))
        if k["status"] in (DR.FAIL, DR.BLOCKED) and not never:
            print("  %-14s %-24s -> %s" % ("", "", SETTLED_BY.get(k["check"], "see the gate")))
    print("candidate entries for these bytes: %d" % r["candidate_entries"])
    if r["declaration_sha256"]:
        print("current rights declaration (for --declaration-sha256): %s"
              % r["declaration_sha256"])
    else:
        print("current rights declaration: none (a review decision needs exactly one declaration "
              "for these bytes)")
    if r["cleared_by_records"]:
        print("The dashboard still hashes the uploaded file and refuses any bytes but these.")


def _print_steps(g) -> None:
    print("To clear one video for %s use, all %d records:" % (g["use"], len(g["steps"])))
    if g.get("error"):
        print("  error: %s (no count is shown)" % g["error"])
    for n, s in enumerate(g["steps"], 1):
        have = "not read" if s["present"] is None else "%d on record" % s["present"]
        print("%d. %s (%s)\n   %s\n   who: %s\n   where: %s" % (
            n, s["step"], have, s["what"], s["who"], s["record"]))
        if s["how"].startswith(VE.GOVERNANCE_CLI):
            for line in s["how"].splitlines():
                print("   $ " + line)
    print(g["never_cleared"])
    print("Videos cleared for %s use now: %s" % (g["use"], g["cleared"]))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Where one video stands on the rights records "
                                             "(read-only; never reads the video).")
    ap.add_argument("--sha256", help="the sha256 of the exact file, computed by its holder")
    ap.add_argument("--use", default=VE.USE, choices=VE.USES)
    ap.add_argument("--steps", action="store_true", help="print the owner's checklist instead")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if a.steps:
        g = VE.clearance_steps(a.use)
        if a.json:
            print(json.dumps(g, indent=1))
        else:
            _print_steps(g)
        return 2 if g.get("error") else 0
    if not a.sha256:
        ap.error("give --sha256 HEX, or --steps")
    r = VE.record_check(a.sha256, a.use)
    if a.json:
        print(json.dumps(r, indent=1))
    else:
        _print_check(r)
    if r.get("error"):
        return 2
    return 0 if r["cleared_by_records"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

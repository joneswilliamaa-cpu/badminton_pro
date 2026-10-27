"""
Mutation check for src/stroke_temporal/evaluation_registration.py, against
tests/test_evaluation_registration.py.

    .venv313\\Scripts\\python.exe -X utf8 tests/evaluation_registration_mutation.py

Each mutant removes ONE safeguard, IN MEMORY: the mutated source is executed into the live module
the tests use, the tests run in this process (stopping at the first failure), and the original is
restored. The file on disk is never changed. Tests 15 and 16 are skipped here: they run the module
from disk in a subprocess, so they cannot see an in-memory mutant. Exit 0 only when every mutant is
killed and nothing was left behind.
"""
from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import test_evaluation_registration as T                                    # noqa: E402
from src.stroke_temporal import evaluation_registration as ER              # noqa: E402

SRC = open(ER.__file__, encoding="utf-8").read()
DISK_TESTS = ("test_15_", "test_16_")
MUTANTS = [
    # the request
    ("request: any partition accepted", '    if req.get("partition") != HELDOUT:', "    if False:"),
    ("request: any purpose accepted", "    if req.get(\"purpose\") not in PURPOSES:",
     "    if False:"),
    ("request: may carry its own evidence",
     '    if extra:\n        out.append("REQUEST_INVALID:UNKNOWN_FIELDS',
     '    if False:\n        out.append("REQUEST_INVALID:UNKNOWN_FIELDS'),
    ("request: any video id accepted", '    if not _is_sha(req.get("video_sha256")):',
     "    if False:"),
    # the protocol
    ("protocol: hash not compared", '        if proto != req["protocol_sha256"]:',
     "        if False:"),
    ("protocol: sidecar not compared",
     '        if not os.path.isfile(side) or open(side, encoding="utf-8").read().strip() != \\',
     "        if False and \\"),
    ("protocol: a final read ignored",
     '            out.append("PROTOCOL_FINAL_READ_ALREADY_HAPPENED")', "            pass"),
    # the project gate and the evidence
    ("gate: failures ignored",
     '               for k in row["checks"] if k["status"] not in (DR.PASS, DR.NA)]',
     '               for k in row["checks"] if False]'),
    ("gate: partition not HELDOUT for the gate", '                "partition": HELDOUT}',
     '                "partition": "DEV"}'),
    ("bytes: read before the records clear them",
     '        ev["rights_cleared_for_purpose"] = bool(',
     '        ev["rights_cleared_for_purpose"] = True or bool('),
    # people
    ("people: one person in two roles", "        if len(set(names)) != len(names):",
     "        if False:"),
    ("people: registrant checks the duplicates",
     '        if checker in (req["registrant"], approver):', "        if False:"),
    ("people: rights reviewer among them",
     "        if rights_reviewer and rights_reviewer in set(names) | {checker}:",
     "        if False:"),
    ("people: unregistered identities", '                out.append("NOT_A_REGISTERED_PERSON:%s" % role)',
     "                pass"),
    ("people: approver permission unchecked", '            if not ok and act != "STATUS":',
     "            if False:"),
    ("people: no approver needed", '            out.append("NO_APPROVER")', "            pass"),
    # the two registries
    ("prior use: content index ignored",
     '            problems.append("PRIOR_USE:CONTENT_INDEX:%s" % ",".join(sorted(a)))',
     "            pass"),
    ("prior use: usage registry ignored",
     '            problems.append("PRIOR_USE:USAGE_REGISTRY:%s" % ",".join(sorted(b)))',
     "            pass"),
    ("prior use: disagreement ignored", "        if a != b:", "        if False:"),
    ("prior use: stale index accepted", '        if idx.get("registry_entries") != len(rows):',
     "        if False:"),
    ("prior use: incomplete index accepted", '        if idx.get("missing_files"):',
     "        if False:"),
    ("prior use: broken registry chain accepted",
     '        if chain:\n            problems.append("USAGE_REGISTRY_CHAIN_BROKEN")',
     '        if False:\n            problems.append("USAGE_REGISTRY_CHAIN_BROKEN")'),
    ("prior use: index from a broken registry accepted", '        if idx.get("chain_problems"):',
     "        if False:"),
    ("prior use: no content join for match-name units",
     "            if video == video_sha256 or hashlib.sha256(video.encode()).hexdigest()[:12] in refs:",
     "            if video == video_sha256:"),
    # holdout
    ("holdout: same bytes registered twice",
     '                if act in (APPROVE, REGISTER):\n                    out.append("ALREADY_REGISTERED")',
     '                if False:\n                    out.append("ALREADY_REGISTERED")'),
    ("holdout: one session, two match groups",
     '            if e.get("session_id") == sess and e.get("match_group") != grp:',
     "            if False:"),
    ("holdout: one match group, two sessions",
     '            if e.get("match_group") == grp and e.get("session_id") != sess:',
     "            if False:"),
    ("holdout: a used sibling video ignored",
     '                        out.append("SESSION_HAS_PRIOR_USE:%s" % other[:12])',
     "                        pass"),
    ("holdout: owner-list group mismatch ignored",
     '                        out.append("SESSION_GROUP_INCONSISTENT_IN_OWNER_LIST")',
     "                        pass"),
    # authentication
    ("auth: not checked", "        if act in (APPROVE, REGISTER):\n            p += self._authentication(",
     "        if False:\n            p += self._authentication("),
    ("auth: failures ignored",
     '            if not ok:\n                out.append("NOT_AUTHENTICATED:%s:%s" % (role, why))',
     '            if False:\n                out.append("NOT_AUTHENTICATED:%s:%s" % (role, why))'),
    ("auth: statement ignores the act", '"role": role, "identity": identity, "act": act})',
     '"role": role, "identity": identity})'),
    ("auth: statement ignores the request",
     'canonical({"schema": SCHEMA, "subject_sha256": subject_sha256,',
     'canonical({"schema": SCHEMA,'),
    ("auth: the default provider accepts", '    return False, "NO_AUTHENTICATION_PROVIDER"',
     '    return True, "OK"'),
    # bytes
    ("bytes: changed bytes accepted", '                if sha != req["video_sha256"]:',
     "                if False:"),
    ("bytes: size not compared", '                if size != req["video_bytes"]:',
     "                if False:"),
    # the acts
    ("approve: refusals ignored",
     '        if res["problems"]:\n            raise RegistrationRefused(res["problems"])\n'
     '        GV.Governance(self.paths["reviewers"], self.paths["ledger"]).assert_registry_sound()\n'
     '        return self.log.append({"registration_version": SCHEMA, "action": APPROVE,',
     '        if False:\n            raise RegistrationRefused(res["problems"])\n'
     '        GV.Governance(self.paths["reviewers"], self.paths["ledger"]).assert_registry_sound()\n'
     '        return self.log.append({"registration_version": SCHEMA, "action": APPROVE,'),
    ("approve: no authorisation reference needed",
     "        if not isinstance(authorisation_reference, str) or not authorisation_reference.strip():",
     "        if False:"),
    ("register: refusals ignored",
     '        if res["problems"]:\n            raise RegistrationRefused(res["problems"])\n'
     '        if not res["bytes_checked"]:',
     '        if False:\n            raise RegistrationRefused(res["problems"])\n'
     '        if not res["bytes_checked"]:'),
    ("register: no approval needed",
     '        if approval is None:\n            raise RegistrationRefused(["NO_APPROVAL_FOR_THIS_REQUEST"])',
     '        if False:\n            raise RegistrationRefused(["NO_APPROVAL_FOR_THIS_REQUEST"])'),
    ("register: an approval is reusable",
     '        return {e.get("approval_entry_sha256") for e in rows if e.get("action") == REGISTER}',
     "        return set()"),
    ("ledger: withdrawals ignored",
     '        return {e.get("target_entry_sha256") for e in rows if e.get("action") == WITHDRAW}',
     "        return set()"),
    ("withdraw: anyone may withdraw",
     '        if not ok:\n            out.append("WITHDRAWER_NOT_AUTHORISED:%s" % why)',
     '        if False:\n            out.append("WITHDRAWER_NOT_AUTHORISED:%s" % why)'),
    ("withdraw: unauthenticated", '            out.append("NOT_AUTHENTICATED:withdrawer:%s" % why)',
     "            pass"),
    ("withdraw: no reason needed",
     '            out.append("A_WITHDRAWAL_NEEDS_A_REASON_AND_AN_EVIDENCE_REFERENCE")',
     "            pass"),
    # the status consumers read
    ("status: partition whatever the state",
     '                "partition": HELDOUT if state == STATE_REGISTERED else None,',
     '                "partition": HELDOUT,'),
    ("status: not re-validated", '        problems = list(res["problems"])', "        problems = []"),
    ("status: broken ledger trusted",
     '        if self.log.verify():\n            return {**base, "state": STATE_BROKEN',
     '        if False:\n            return {**base, "state": STATE_BROKEN'),
    ("status: registration called eligibility",
     '        base = {"video_sha256": video_sha256, "partition": None, "evaluation_eligible": False,',
     '        base = {"video_sha256": video_sha256, "partition": None, "evaluation_eligible": True,'),
]


def apply(src: str) -> None:
    exec(compile(src, ER.__file__, "exec"), ER.__dict__)


def run_tests():
    """The first failing test's name, or None when all in-process tests pass."""
    for name, fn in T._all():
        if name.startswith(DISK_TESTS):
            continue
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                fn()
        except Exception as exc:                                          # noqa: BLE001
            return "%s (%s)" % (name.split("_")[1], type(exc).__name__)
    return None


def leftovers():
    t = tempfile.gettempdir()
    return sorted(n for n in os.listdir(t) if n.startswith("evreg_test_"))


def main() -> int:
    git_before = subprocess.run(["git", "-C", ROOT, "status", "--porcelain", "-uall"],
                                capture_output=True, text=True, encoding="utf-8").stdout
    temp_before = leftovers()
    bad = [m[0] for m in MUTANTS if SRC.count(m[1]) != 1]
    if bad:
        print("BAD MUTANTS (not exactly one match):", bad)
        return 2
    apply(SRC)
    base = run_tests()
    print("unmutated:", "all in-process tests pass" if base is None else "FAILS " + base,
          flush=True)
    if base is not None:
        return 2
    survivors = []
    try:
        for name, old, new in MUTANTS:
            apply(SRC.replace(old, new))
            killer = run_tests()
            apply(SRC)
            print("  %s %-50s %s" % ("KILLED  " if killer else "SURVIVED", name, killer or ""),
                  flush=True)
            if not killer:
                survivors.append(name)
    finally:
        apply(SRC)
    assert open(ER.__file__, encoding="utf-8").read() == SRC        # disk untouched
    git_after = subprocess.run(["git", "-C", ROOT, "status", "--porcelain", "-uall"],
                               capture_output=True, text=True, encoding="utf-8").stdout
    left = sorted(set(leftovers()) - set(temp_before))
    print("\n%d / %d mutants killed" % (len(MUTANTS) - len(survivors), len(MUTANTS)))
    print("survivors:", survivors)
    print("left behind:", (["git status changed"] if git_after != git_before else []) + left
          or "nothing")
    return 0 if not survivors and git_after == git_before and not left else 1


if __name__ == "__main__":
    raise SystemExit(main())

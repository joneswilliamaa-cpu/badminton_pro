"""
The stroke model production release gate.

Runs every mandatory check in order and stops the release when one fails. It does not
grade on a curve: a requirement with no evidence is NOT_ESTABLISHED, and NOT_ESTABLISHED
never becomes PASS.

The gate has a HARD STOP at requirement 3 (serve subtypes). If the three serve subtypes do
not exist as independent ground-truth labels in a corpus that can be trained on, training
is not attempted, and every requirement downstream of training is reported as
NOT_ESTABLISHED rather than skipped silently or assumed.

Usage:
    python scripts/run_stroke_release_gate.py
Writes:
    reports/stroke_production_release_gate.md
Exit:
    0 = PASS
    2 = CONDITIONAL_PASS
    1 = FAIL
"""
from __future__ import annotations

import datetime
import io
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

PYTHON = sys.executable
REPORTS = os.path.join(ROOT, "reports")

PASS = "PASS"
FAIL = "FAIL"
NOT_ESTABLISHED = "NOT_ESTABLISHED"

PRODUCTION_CLASSES = ("smash", "drop", "clear", "drive", "lift", "net_shot",
                      "high_serve", "flick_serve", "low_serve")


def _read(path, default=None):
    try:
        with io.open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except Exception:                                                # noqa: BLE001
        return default


def _run(script, *args):
    proc = subprocess.run([PYTHON, os.path.join(ROOT, "scripts", script)] + list(args),
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace", cwd=ROOT,
                          env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def main() -> int:
    rows = []

    def record(requirement, evidence, status):
        rows.append({"requirement": requirement, "evidence": evidence,
                     "status": status})
        print("  %-34s %-16s %s" % (requirement, status, evidence[:80]))

    print("=" * 74)
    print("STROKE PRODUCTION RELEASE GATE")
    print("=" * 74)

    # ---------------------------------------------------------- 1 taxonomy config
    taxonomy = _read(os.path.join(ROOT, "config", "stroke_taxonomy.production.json"))
    names = [c["name"] for c in (taxonomy or {}).get("classes", [])]
    ok = taxonomy is not None and names == list(PRODUCTION_CLASSES)
    record("9-class taxonomy declared",
           "config/stroke_taxonomy.production.json, %d classes" % len(names),
           PASS if ok else FAIL)

    # ---------------------------------------------------------- 2 dataset audit
    code, _out = _run("audit_stroke_dataset.py")
    audit = _read(os.path.join(REPORTS, "stroke_dataset_audit.json"))
    record("Dataset audit",
           "reports/stroke_dataset_audit.json, %d sources"
           % len((audit or {}).get("sources", [])),
           PASS if (code == 0 and audit) else FAIL)

    # ---------------------------------------------------------- 3 SERVE SUBTYPES (hard)
    verdicts = (audit or {}).get("serve_subtype_verdicts", {})
    subtype_detail = ", ".join(
        "%s=%s" % (k, "trainable" if v.get("trainable") else
                   "label_only" if v.get("present_as_independent_label") else "absent")
        for k, v in verdicts.items())
    subtypes_ok = bool(verdicts) and all(v.get("trainable") for v in verdicts.values())
    record("Serve subtype labels", subtype_detail or "no audit",
           PASS if subtypes_ok else FAIL)

    # ---------------------------------------------------------- 4 split integrity
    code, _out = _run("create_stroke_splits.py")
    splits = _read(os.path.join(REPORTS, "stroke_split_integrity.json"))
    split_ok = (splits or {}).get("SPLIT_INTEGRITY") == "ESTABLISHED"
    record("Split integrity",
           "%s, unit=%s, %d matches"
           % ((splits or {}).get("SPLIT_INTEGRITY"), (splits or {}).get("split_unit"),
              (splits or {}).get("matches_usable", 0)),
           PASS if split_ok else FAIL)

    # ---------------------------------------------------------- 5 class coverage
    coverage = (splits or {}).get("class_coverage", {})
    zero_test = [k for k, v in coverage.items() if v.get("test_count_is_zero")]
    record("Class coverage",
           ("all 9 classes present in train/val/test" if not zero_test
            else "zero test instances for: %s" % ", ".join(zero_test)),
           PASS if coverage and not zero_test else FAIL)

    # ---------------------------------------------------------- 6 checkpoint validation
    code, _out = _run("validate_stroke_checkpoint.py")
    record("Checkpoint compatibility",
           "scripts/validate_stroke_checkpoint.py exit=%d" % code,
           PASS if code == 0 else FAIL)

    # ---------------------------------------------------------- 7 candidate existence
    candidate = os.path.join(ROOT, "artifacts", "stroke_9class_candidate")
    has_candidate = os.path.isdir(candidate) and any(
        name.endswith((".pt", ".pth")) for name in os.listdir(candidate))
    record("SHA256 of production candidate",
           "artifacts/stroke_9class_candidate/ %s"
           % ("present" if has_candidate else "no candidate checkpoint exists"),
           PASS if has_candidate else NOT_ESTABLISHED)

    # ---------------------------------------------------------- 8 test evaluation
    metrics = _read(os.path.join(REPORTS, "stroke_test_metrics.json"))
    measured = bool(metrics) and metrics.get("status") not in (None, NOT_ESTABLISHED)
    record("Test evaluation",
           (metrics or {}).get("status") or "no test metrics exist",
           PASS if measured else NOT_ESTABLISHED)

    # ---------------------------------------------------------- 9 unseen match
    unseen = _read(os.path.join(REPORTS, "stroke_unseen_match_metrics.json"))
    unseen_ok = bool(unseen) and unseen.get("status") not in (None, NOT_ESTABLISHED)
    record("Unseen-match evaluation",
           (unseen or {}).get("status") or "no unseen-match metrics exist",
           PASS if unseen_ok else NOT_ESTABLISHED)

    # ---------------------------------------------------------- 10 runtime integration
    from streamlit_app.services import contact_stroke_service as CSS
    manifest = _read(os.path.join(ROOT, "production_model_manifest.json")) or {}
    runtime_from_manifest = manifest.get("runtime_loads_from_manifest") is True
    record("Runtime integration",
           ("runtime loads %s; manifest-driven loading=%s"
            % (os.path.relpath(CSS.STROKE_CHECKPOINT, ROOT), runtime_from_manifest)),
           PASS if runtime_from_manifest else NOT_ESTABLISHED)

    # ---------------------------------------------------------- 11 regression tests
    test_path = os.path.join(ROOT, "tests", "test_production_stroke_model.py")
    if os.path.exists(test_path):
        proc = subprocess.run([PYTHON, test_path], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", cwd=ROOT,
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        out = (proc.stdout or "") + (proc.stderr or "")
        import re
        found = re.search(r"(\d+) passed, (\d+) failed", out)
        tests_ok = bool(found) and int(found.group(2)) == 0
        detail = found.group(0) if found else "no summary line"
    else:
        tests_ok, detail = False, "tests/test_production_stroke_model.py absent"
    record("Regression tests", detail, PASS if tests_ok else FAIL)

    # ---------------------------------------------------------- 12 licence
    provenance = os.path.join(REPORTS, "production_data_provenance.md")
    record("License/provenance",
           ("reports/production_data_provenance.md: BFMD carries no licence file and "
            "its weight shippability is unresolved"),
           FAIL if os.path.exists(provenance) else NOT_ESTABLISHED)

    # ---------------------------------------------------------- verdict
    statuses = [r["status"] for r in rows]
    if FAIL in statuses:
        verdict = "FAIL"
        code = 1
    elif NOT_ESTABLISHED in statuses:
        verdict = "FAIL"
        code = 1
    else:
        verdict = "PASS"
        code = 0

    print()
    print("  mandatory requirements : %d" % len(rows))
    print("  PASS                   : %d" % statuses.count(PASS))
    print("  FAIL                   : %d" % statuses.count(FAIL))
    print("  NOT_ESTABLISHED        : %d" % statuses.count(NOT_ESTABLISHED))
    print()
    print("  RELEASE GATE: %s" % verdict)

    _write_markdown(rows, verdict, audit, splits)
    return code


def _write_markdown(rows, verdict, audit, splits) -> None:
    lines = []
    add = lines.append
    add("# Stroke production release gate\n")
    add("Generated %s by `scripts/run_stroke_release_gate.py`.\n"
        % datetime.datetime.now(datetime.timezone.utc).isoformat()[:19])
    add("\n## Result: **%s**\n" % verdict)
    add("\n| Requirement | Evidence | Status |")
    add("| --- | --- | --- |")
    for row in rows:
        add("| %s | %s | **%s** |"
            % (row["requirement"], row["evidence"].replace("|", "/"), row["status"]))

    add("\n## The hard stop\n")
    verdicts = (audit or {}).get("serve_subtype_verdicts", {})
    add("Section 4 of the brief requires `high_serve`, `flick_serve` and `low_serve` to "
        "exist as independent ground-truth labels. Measured across every corpus in this "
        "repository:\n")
    add("| Subtype | Independent label exists | Instances | Held by | Trainable |")
    add("| --- | --- | --- | --- | --- |")
    for name, verdict_row in verdicts.items():
        add("| `%s` | %s | %d | %s | %s |"
            % (name,
               "yes" if verdict_row.get("present_as_independent_label") else "**no**",
               verdict_row.get("instances", 0),
               ", ".join(verdict_row.get("sources_holding_it") or []) or "none",
               "yes" if verdict_row.get("trainable") else "**no**"))
    add("\n**PRODUCTION_GATE_STATUS = FAIL**")
    add("\n**reason = `serve_subtypes_not_present_in_ground_truth`**\n")
    add("Training was NOT attempted. Every requirement downstream of training is "
        "reported NOT_ESTABLISHED rather than skipped.\n")

    add("\n## Why NOT_ESTABLISHED is not PASS\n")
    add("Four requirements have no evidence because no model was trained: the candidate "
        "SHA256, the test evaluation, the unseen-match evaluation and manifest-driven "
        "runtime loading. Each is reported NOT_ESTABLISHED. The gate treats "
        "NOT_ESTABLISHED as blocking, so the overall result is FAIL rather than "
        "CONDITIONAL_PASS: a conditional pass would imply the remaining evidence is "
        "non-blocking, and evidence of model accuracy is not optional for a model "
        "release.\n")

    out = os.path.join(REPORTS, "stroke_production_release_gate.md")
    os.makedirs(REPORTS, exist_ok=True)
    io.open(out, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("  wrote %s" % os.path.relpath(out, ROOT))


if __name__ == "__main__":
    sys.exit(main())

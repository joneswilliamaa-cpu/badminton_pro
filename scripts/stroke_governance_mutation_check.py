"""
Safeguard mutation check: disable each critical governance control IN MEMORY, run the test that
should catch it, and require that test to FAIL. A control whose test still passes is untested.

    python scripts/stroke_governance_mutation_check.py [--write]
        -> outputs/stroke_classification/mutation_check.json (with --write); exit 0 when every
           mutant is killed

Isolation: every mutation is a monkeypatch undone in `finally`, inside this process only. No file
is edited, no real configuration or record is touched; the production-manifest guard mutant runs
against a temporary stand-in for data/production/manifest/.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts"), os.path.join(ROOT, "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)
OUT = os.path.join(ROOT, "outputs", "stroke_classification", "mutation_check.json")


def _set(obj, name, value):
    old = getattr(obj, name)
    setattr(obj, name, value)
    return lambda: setattr(obj, name, old)


def mutants():
    import test_stroke_annotation_governance as T
    import test_stroke_production_readiness as P
    from src.stroke_temporal import acceptance_criteria as ACR
    from src.stroke_temporal import annotation_contract as AC
    from src.stroke_temporal import annotation_store as AS
    from src.stroke_temporal import audit_anchor as AA
    from src.stroke_temporal import dataset as DS
    from src.stroke_temporal import governance as GV
    from src.stroke_temporal import heldout_freeze as HF
    from src.stroke_temporal import rights_review as RR
    from streamlit_app.services import stroke_model_training_service as MT

    orig_v, orig_status, orig_eff = AC.validate_label, GV.ApprovalLog.status, \
        GV.Governance.effective
    orig_verify, orig_resolved, orig_check = AA.verify, AS.Store.resolved, DS.check_sample

    def lenient_anchor(paths, folder=None):
        r = orig_verify(paths, folder)
        for v in r.get("logs", {}).values():
            if v["state"] == "REWRITTEN":
                v["state"] = "CONSISTENT"
        if r.get("status") == "FAIL" and r.get("journal_chain") == "OK":
            r["status"] = "OK"
        return r

    def any_approved_by(self, version, sha):
        if any(e.get("approved_by") for e in self.entries()):
            return {"status": "APPROVED", "reasons": []}
        return orig_status(self, version, sha)

    def ignore_revocations(self, rid, permission, at=None):
        ok, why = orig_eff(self, rid, permission, at)
        return (True, "GRANTED") if why == "REVOKED" else (ok, why)

    def single_pass_final(self):
        out = orig_resolved(self)
        for key in {e["event_key"] for e in self.entries()} - set(out):
            cur = self._current_passes(key)
            if 1 in cur:
                out[key] = {"label": cur[1]["record"]["label"], "via": "SINGLE_PASS"}
        return out

    def uncertain_collapsed(rec):
        lab = rec.get("label") or {}
        return ("CLASS", lab["class_name"]) if lab.get("class_name") else ("STATE",)

    return [
        ("blind labelling not enforced", T.test_22_passes_are_blind_and_no_single_pass_is_ever_final,
         lambda: _set(AC, "validate_label", lambda r, c: [
             x for x in orig_v(r, c) if "BLIND" not in x and "SHOWN" not in x])),
        ("review terms not mapped", T.test_21_review_terms_map_onto_the_three_canonical_states_and_none_is_added,
         lambda: _set(AC, "map_review_term", lambda label: label)),
        ("forged ledger grants honoured", T.test_27_project_owner_is_reserved_and_no_permission_can_be_escalated,
         lambda: _set(GV.Governance, "_grant_problem", lambda self, e: None)),
        ("PROJECT_OWNER not reserved", T.test_27_project_owner_is_reserved_and_no_permission_can_be_escalated,
         lambda: _set(GV, "is_reserved_identity", lambda v: False)),
        ("revocations ignored", T.test_04_revoked_and_expired_permissions_stop_counting_and_the_history_stays,
         lambda: _set(GV.Governance, "effective", ignore_revocations)),
        ("plain approved_by entries accepted", P.test_05_a_document_claiming_approval_is_not_an_approval,
         lambda: _set(GV.ApprovalLog, "status", any_approved_by)),
        ("licence blocks lapse under routine review", T.test_26_rights_decisions_stay_auditable_and_reconsideration_is_explicit,
         lambda: _set(RR.RightsReviews, "standing_licence_blocks", lambda self, s: [])),
        ("held-out labels before the freeze ignored", T.test_25_criteria_and_minimums_are_frozen_before_any_heldout_label,
         lambda: _set(HF, "labels_before_freeze", lambda *a, **k: [])),
        ("anchor blind to rewrites", T.test_28_audit_heads_are_anchored_outside_the_working_copy_and_a_rewrite_shows,
         lambda: _set(AA, "verify", lenient_anchor)),
        ("a single pass treated as final", T.test_22_passes_are_blind_and_no_single_pass_is_ever_final,
         lambda: _set(AS.Store, "resolved", single_pass_final)),
        ("single-pass rows eligible for training", T.test_22_passes_are_blind_and_no_single_pass_is_ever_final,
         lambda: _set(DS, "check_sample", lambda row: [
             r for r in orig_check(row) if "single pass" not in r])),
        ("uncertain labels collapsed in agreement", T.test_24_agreement_is_calculated_exactly_as_the_policy_records_it,
         lambda: _set(AS, "_label_token", uncertain_collapsed)),
        ("acceptance criteria not validated", P.test_04_missing_malformed_out_of_range_and_contradictory_criteria_are_rejected,
         lambda: _set(ACR, "validate", lambda doc, requirements=None: [])),
        ("stale-freeze moves not reported", P.test_01_the_split_diagnostic_names_additions_removals_and_moves,
         lambda: _set(MT, "split_changes", lambda a, b: {"added": [], "removed": [], "moved": {},
                                                         "moved_into_test_from_train": []})),
    ]


def manifest_guard_mutant():
    """The production-manifest guard, against a TEMPORARY stand-in for the real folder."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        import test_serve_collection as S
    SI = S.SI
    fake_root = tempfile.mkdtemp(prefix="mutation_manifest_")
    fake = os.path.join(fake_root, "data", "production", "manifest")
    os.makedirs(fake)
    with open(os.path.join(fake, "production_manifest.jsonl"), "w", encoding="utf-8") as fh:
        fh.write('{"stand_in": true}\n')
    saved = (S.REAL_SPLIT_DIR, SI.OUT_DIR, S.integrate_with)

    def leaky(decisions, base=None):                 # the pre-2026-10-12 helper: no redirect
        original = SI.read_jsonl

        def fake_read(path):
            if os.path.abspath(path) == os.path.abspath(SI.SERVE_DECISIONS):
                return decisions
            if base is not None and os.path.abspath(path) == os.path.abspath(SI.BASE_MANIFEST):
                return base
            return original(path)
        SI.read_jsonl = fake_read
        try:
            return SI.integrate(verbose=False)
        finally:
            SI.read_jsonl = original
    S.REAL_SPLIT_DIR, SI.OUT_DIR, S.integrate_with = fake, fake, leaky
    try:
        S._t21()
        killed, how = False, "test passed"
    except AssertionError as exc:
        killed, how = True, "AssertionError: %s" % str(exc)[:80]
    finally:
        S.REAL_SPLIT_DIR, SI.OUT_DIR, S.integrate_with = saved
        shutil.rmtree(fake_root, ignore_errors=True)
    return {"mutant": "production-manifest isolation removed (temporary stand-in folder)",
            "test": "tests/test_serve_collection.py::test_21", "killed": killed, "how": how}


def run() -> dict:
    results = []
    for name, test, apply in mutants():
        undo = apply()
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                test()
            killed, how = False, "test passed"
        except Exception as exc:                                     # noqa: BLE001
            killed, how = True, "%s: %s" % (type(exc).__name__, str(exc)[:80])
        finally:
            undo()
        results.append({"mutant": name, "test": test.__module__ + "::" + test.__name__,
                        "killed": killed, "how": how})
    results.append(manifest_guard_mutant())
    survived = [r["mutant"] for r in results if not r["killed"]]
    return {"schema": "stroke_mutation_check/1", "mutants": len(results),
            "killed": len(results) - len(survived), "survived": survived,
            "results": results,
            "isolation": "in-memory monkeypatches undone in finally; no file or real record was "
                         "edited; the manifest mutant used a temporary stand-in folder"}


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    rep = run()
    print(json.dumps(rep, indent=1))
    if "--write" in argv:
        with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(rep, fh, indent=1)
    return 0 if not rep["survived"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

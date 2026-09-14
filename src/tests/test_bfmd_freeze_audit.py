"""
Phase 19 - freeze readiness, and the twenty-three things that must hold for it to mean
anything.

WHAT A FREEZE PROMISES
    That these records, these features and these fingerprints are reproducible from these
    inputs. The promise is about the FUTURE, which is why determinism and provenance are
    gates rather than nice-to-haves: a snapshot nobody can rebuild is a file, not a freeze.

THE ONE THING THESE TESTS EXIST TO PREVENT
    Reaching FREEZE_READY by removing a gate. Every gate below is checked for its
    presence as well as its result, and the decision is checked against the gates rather
    than asserted on its own.
"""
import ast
import collections
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from streamlit_app.services import bfmd_audit_service as BF              # noqa: E402
from streamlit_app.services import bfmd_bridge_service as BR             # noqa: E402
from streamlit_app.services import bfmd_contact_recall_audit as CA       # noqa: E402
from streamlit_app.services import bfmd_dataset_service as DS            # noqa: E402
from streamlit_app.services import bfmd_freeze_audit as FA               # noqa: E402
from streamlit_app.services import final_dataset_freeze as FF            # noqa: E402
from streamlit_app.services import pose_feature_service as PF            # noqa: E402
from streamlit_app.services import stroke_dataset_service as SDS         # noqa: E402
from streamlit_app.services import stroke_model_training_service as MT   # noqa: E402
from streamlit_app.services import stroke_training_set_service as TS     # noqa: E402

SERVICE = os.path.join(HERE, "streamlit_app", "services", "bfmd_freeze_audit.py")

_PASSED = []
_FAILED = []


def check(name):
    def wrap(fn):
        try:
            fn()
            _PASSED.append(name)
        except AssertionError as exc:
            _FAILED.append(f"  FAIL  {name}: {exc}")
        except Exception as exc:                                  # noqa: BLE001
            _FAILED.append(f"  FAIL  {name}: {type(exc).__name__}: {exc}")
        return fn
    return wrap


def _src():
    with open(SERVICE, encoding="utf-8") as fh:
        return fh.read()


def _code_only(text):
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                             ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and \
                    isinstance(body[0].value, ast.Constant) and \
                    isinstance(body[0].value.value, str):
                node.body = body[1:] or [ast.Pass()]
    return ast.unparse(tree)


def _called(text):
    names = set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Name):
                names.add(fn.id)
            elif isinstance(fn, ast.Attribute):
                names.add(fn.attr)
    return names


GATE = FA.freeze_gate()


# =================================================================== 1-3. no overwrite
@check("test_01_no_rally_overwrites_another")
def _t01():
    dup = FA.duplicate_audit()
    assert dup["colliding_output_files"] == [], dup["colliding_output_files"][:3]
    assert dup["session_collision_fixed"] is True, dup
    assert dup["per_rally_output_files"] > 0, "per-rally outputs must exist"


@check("test_02_no_duplicate_event_frames")
def _t02():
    dup = FA.duplicate_audit()
    assert dup["duplicate_event_frames"] == 0, dup["per_match_events"]
    assert dup["events_clean"] is True, dup


@check("test_03_separate_rallies_remain_separate")
def _t03():
    """Each rally's records must be its own file, keyed by the rally."""
    for match in DS._processed_matches():
        files = glob.glob(os.path.join(DS.BFMD_OUT, match, "*.jsonl"))
        names = {os.path.basename(f) for f in files}
        assert len(names) == len(files), match
        for n in names:
            assert n.startswith("game"), f"{n} is not a per-rally name"


# =================================================================== 4. provenance
@check("test_04_provenance_is_complete_with_no_orphans")
def _t04():
    p = FA.provenance_audit()
    assert p["orphan_records"] == 0, p["missing_field_counts"]
    assert p["events_without_source_provenance"] == 0, p
    assert p["complete"] is True, p


# =================================================================== 5-7. features
@check("test_05_the_production_19_feature_schema_is_unchanged")
def _t05():
    base = TS.feature_schema()
    assert base["feature_schema_version"] == "stroke_feature_schema/1", base
    assert base["feature_count"] == len(SDS.FEATURE_SCHEMA) == 19, base
    f = FA.feature_retention()
    assert f["schema_width"] == 19, f
    assert tuple(f["schema_names"]) == tuple(SDS.FEATURE_SCHEMA), f


@check("test_06_complete_vectors_contain_all_nineteen")
def _t06():
    f = FA.feature_retention()
    assert f["all_complete_use_the_production_schema"] is True, f
    for v in f["complete_vectors_verified"]:
        assert v["feature_count"] == f["schema_width"], v
        assert v["schema_matches"] is True, v
        assert v["feature_fingerprint"], v


@check("test_07_missing_values_remain_missing")
def _t07():
    f = FA.feature_retention()
    assert "never present holding 0" in f["missing_is_never_zero"], f
    for row in DS.feature_records()["rows"]:
        assert row["base_feature_count"] <= 19, row


@check("test_08_pose_features_are_not_concatenated_into_production")
def _t08():
    f = FA.feature_retention()["pose_schema_kept_separate"]
    assert f["concatenated_into_production_vector"] is False, f
    assert f["pose_feature_schema_version"] == PF.POSE_FEATURE_SCHEMA_VERSION, f
    names = tuple(TS.feature_schema()["feature_names"])
    for n in names:
        assert not n.startswith("pose."), n


# =================================================================== 9-11. labels
@check("test_09_source_labels_remain_separate_from_ground_truth")
def _t09():
    s = FA.label_separation()
    assert s["held"] is True, s["violations"]
    assert s["violation_count"] == 0, s


@check("test_10_DEFENCE_remains_not_established")
def _t10():
    inv = FA.source_inventory()
    assert inv["defence"]["state"] == DS.DEFENCE_STATE, inv["defence"]
    assert inv["defence"]["count"] is None, inv["defence"]
    dist = FA.class_distribution()
    assert dist["defence"] == DS.DEFENCE_STATE, dist
    assert dist["block"]["mapped_to_defence"] is False, dist["block"]


@check("test_11_no_forbidden_merge_was_applied")
def _t11():
    inv = FA.source_inventory()
    pairs = {(m["from"], m["to"]) for m in inv["forbidden_merges_not_applied"]}
    for pair in (("block", "DEFENCE"), ("push", "DRIVE"), ("press", "DEFENCE"),
                 ("net_kill", "NET_SHOT")):
        assert pair in pairs, pair
    for m in inv["forbidden_merges_not_applied"]:
        assert m["applied"] is False, m
    # each label keeps its own count
    for label in ("block", "push", "press", "net_kill"):
        if label in inv["other_labels"]:
            assert inv["other_labels"][label]["corpus"] > 0, label


@check("test_12_no_bfmd_label_is_automatically_approved")
def _t12():
    corpus = DS.candidates()
    for row in corpus["rows"][:3000]:
        assert row["approved_target_label"] is None, row
        assert row["mapping_status"] == BF.NOT_AUTHORISED, row


# =================================================================== 12-14. windows
@check("test_13_the_production_matching_window_is_unchanged")
def _t13():
    assert DS.CONTACT_WINDOW_FRAMES == 15, DS.CONTACT_WINDOW_FRAMES
    c = FA.contact_retention()
    assert c["production_window_frames"] == 15, c


@check("test_14_the_diagnostic_window_cannot_create_a_production_match")
def _t14():
    assert CA.DIAGNOSTIC_WINDOW_FRAMES > DS.CONTACT_WINDOW_FRAMES
    table = CA.shot_table()
    for row in table["rows"]:
        d = row["nearest_frame_difference"]
        if d is not None and abs(d) > DS.CONTACT_WINDOW_FRAMES:
            assert row["production_match_status"] not in (
                DS.EXACT_MATCH, DS.WITHIN_ALLOWED_WINDOW), row["shot_id"]


@check("test_15_ambiguous_and_temporal_mismatches_are_not_promoted")
def _t15():
    c = FA.contact_retention()
    table = CA.shot_table()
    for row in table["rows"]:
        if row["final_match_category"] in (CA.PROJECT_EVENT_AMBIGUOUS,
                                            CA.TEMPORAL_MISMATCH):
            assert row["production_match_status"] not in (
                DS.EXACT_MATCH, DS.WITHIN_ALLOWED_WINDOW), row["shot_id"]
    assert c["PROJECT_CONTACT_AMBIGUOUS"] >= 0 and c["TEMPORAL_MISMATCH"] >= 0, c


# =================================================================== 15-17. synthetic
@check("test_16_no_synthetic_records_or_labels")
def _t16():
    raw = {r["raw_label"] for r in BF.raw_shot_labels()["by_label"]}
    corpus = DS.candidates()
    for row in corpus["rows"][:3000]:
        assert row["source_label"] in raw, row["source_label"]
    # Check CALLED NAMES, not the word. `_code_only` strips bare-Expr docstrings but not
    # a string inside a dict literal, and this module necessarily writes "no synthetic
    # generation was applied" in order to commit to it - a word scan finds the promise
    # and calls it the violation.
    called = _called(_code_only(_src()))
    for banned in ("resample", "oversample", "undersample", "smote", "augment",
                   "synthesize", "synthesise", "generate_samples"):
        assert banned not in called, f"{banned}() must not be called here"


@check("test_17_no_feature_value_is_copied_from_bfmd")
def _t17():
    code = _code_only(_src())
    for name in SDS.FEATURE_SCHEMA:
        assert f'"{name}"' not in code, f"{name} must not be assigned here"
    for banned in ("TrackNet", "percent_box", "court_perframe"):
        assert banned not in code, banned


@check("test_18_no_rebalancing_was_applied")
def _t18():
    d = FA.class_distribution()
    note = d["no_rebalancing"].lower()
    for banned in ("smote", "oversampling", "undersampling", "duplication"):
        assert banned in note, banned


# =================================================================== 18-19. split
@check("test_19_the_split_is_match_level_with_no_match_overlap")
def _t19():
    split = DS.proposed_split()
    assert split["split_unit"] == "MATCH", split
    assert split["match_leakage"] is False, split
    assert split["is_a_proposal_not_a_freeze"] is True, split
    plan = split["plan"]
    seen = collections.Counter()
    for matches in plan.values():
        for m in matches:
            seen[m] += 1
    assert all(v == 1 for v in seen.values()), \
        [m for m, v in seen.items() if v > 1]


@check("test_20_player_overlap_is_reported_not_claimed_away")
def _t20():
    split = DS.proposed_split()
    assert "player_overlap" in split, split
    assert "REPORTED, not claimed" in split["player_disjoint_claim"], split


# =================================================================== 19-21. integrity
@check("test_21_the_dataset_fingerprint_is_deterministic")
def _t21():
    f = FA.dataset_fingerprint()
    assert f["stable"] is True, f
    assert f["DATASET_NONDETERMINISM"] is False, f
    again = FA.dataset_fingerprint()
    assert again["dataset_fingerprint"] == f["dataset_fingerprint"], \
        "a third computation must agree too"


@check("test_22_the_project_corpus_remains_isolated")
def _t22():
    iso = DS.isolation_status()
    assert iso["leaked_sessions"] == [], iso["leaked_sessions"]
    assert iso["missing_baseline_files"] == [], iso["missing_baseline_files"]
    assert iso["isolated"] is True, iso


@check("test_23_governance_is_unchanged")
def _t23():
    gate = FF.freeze_gate()
    statuses = {row["gate"]: row["status"] for row in gate["gates"]}
    for name in (FF.G_HUMAN, FF.G_DEFINITIONS, FF.G_QUESTIONS,
                 FF.G_GROUND_TRUTH, FF.G_EVALUATION):
        assert statuses[name] == "BLOCKED", (name, statuses[name])
    assert DS.governance()["modified_by_this_phase"] is False


# =================================================================== 22-23. training
@check("test_24_no_training_occurs")
def _t24():
    called = _called(_code_only(_src()))
    for banned in ("fit", "fit_transform", "partial_fit", "train", "select",
                   "evaluate_test"):
        assert banned not in called, banned
    code = _code_only(_src())
    for banned in ("sklearn", "xgboost", "LogisticRegression", "RandomForest"):
        assert banned not in code, banned


@check("test_25_FIT_CALLS_remains_zero")
def _t25():
    before = MT.fit_calls()
    FA.freeze_gate()
    FA.corpus_completeness()
    FA.checkpoint_integrity()
    FA.duplicate_audit()
    FA.source_inventory()
    FA.contact_retention()
    FA.feature_retention()
    FA.provenance_audit()
    FA.label_separation()
    FA.class_distribution()
    FA.dataset_fingerprint()
    FA.freeze_candidate()
    assert MT.fit_calls() == before == 0, (before, MT.fit_calls())
    assert MT.test_read_count() == 0


@check("test_26_training_eligible_remains_zero")
def _t26():
    corpus = DS.candidates()
    assert corpus["training_eligible"] == 0, corpus
    candidate = FA.freeze_candidate()
    assert candidate["training_eligible"] == 0, candidate
    assert candidate["training_executed"] == "NO", candidate


# =================================================================== the decision
@check("test_27_the_decision_is_one_of_three_words")
def _t27():
    assert GATE["DECISION"] in FA.DECISIONS, GATE["DECISION"]
    assert set(FA.DECISIONS) == {FA.FREEZE_READY, FA.FREEZE_BLOCKED,
                                 FA.CORPUS_INCOMPLETE}


@check("test_28_the_decision_follows_from_the_gates")
def _t28():
    """The decision may not be asserted independently of what the gates say."""
    completeness = FA.corpus_completeness()
    blocked = GATE["blocked"]
    if not completeness["complete"]:
        assert GATE["DECISION"] == FA.CORPUS_INCOMPLETE, GATE["DECISION"]
        assert FA.G_CORPUS in blocked, blocked
    elif blocked:
        assert GATE["DECISION"] == FA.FREEZE_BLOCKED, GATE["DECISION"]
    else:
        assert GATE["DECISION"] == FA.FREEZE_READY, GATE["DECISION"]


@check("test_29_the_first_blocking_gate_is_the_first_in_order")
def _t29():
    blocked = [g["gate"] for g in GATE["gates"] if g["status"] != FA.PASS]
    if blocked:
        assert GATE["first_blocking_gate"] == blocked[0], (
            GATE["first_blocking_gate"], blocked)
        order = list(FA.GATES)
        assert order.index(blocked[0]) == min(order.index(b) for b in blocked)
    else:
        assert GATE["first_blocking_gate"] is None, GATE


@check("test_30_every_declared_gate_is_evaluated")
def _t30():
    """No gate may be quietly dropped to reach a better decision."""
    seen = [g["gate"] for g in GATE["gates"]]
    assert seen == list(FA.GATES), (seen, list(FA.GATES))
    for g in GATE["gates"]:
        assert g["status"] in (FA.PASS, FA.BLOCKED, FA.NOT_CHECKED), g
        assert g["reason"], g


@check("test_31_a_freeze_is_refused_and_the_refusal_recorded")
def _t31():
    candidate = FA.freeze_candidate()
    if GATE["DECISION"] != FA.FREEZE_READY:
        assert candidate["freeze_permitted"] is False, candidate
        assert candidate["refusal_recorded"] is True, candidate
        assert candidate["refusal_reason"], candidate
        assert GATE["first_blocking_gate"] in candidate["refusal_reason"], candidate


@check("test_32_completeness_and_integrity_are_reported_apart")
def _t32():
    # assert what the sentence SAYS, not a word from the key's name
    rule = GATE["completeness_and_integrity_are_separate"].lower()
    assert "can pass while the corpus is unfinished" in rule, rule
    assert "not freezable" in rule, rule
    integrity = GATE["integrity_gates_passed"]
    assert FA.G_CORPUS not in integrity, integrity
    # integrity gates really can pass while the corpus is unfinished
    completeness = FA.corpus_completeness()
    if not completeness["complete"]:
        assert len(integrity) > 0, "integrity findings must still be reported"


@check("test_33_small_samples_are_marked")
def _t33():
    c = FA.contact_retention()
    if c["SOURCE_SHOTS"] < FA.SMALL_SAMPLE_THRESHOLD:
        assert c["small_sample"] is True, c
    assert c["measurement_scope"] in (FA.SAMPLE_MEASUREMENT,
                                      FA.FULL_CORPUS_MEASUREMENT), c
    completeness = FA.corpus_completeness()
    if not completeness["complete"]:
        assert c["measurement_scope"] == FA.SAMPLE_MEASUREMENT, c


@check("test_34_the_purge_incident_count_is_authoritative")
def _t34():
    """
    It must come from the incident record, not from checkpoints the harness rewrites.

    Stored per match, the total decayed 491 -> 433 as processing resumed, because
    `save_checkpoint` writes a fresh dict on every rally.
    """
    audit = DS.checkpoint_audit()
    incident = audit["purged_incident"]
    assert incident["count"] == 491, incident
    # the TOP-LEVEL count must be authoritative too, not just the incident block: the
    # freeze audit reads the top-level key, and it reported 433 until this was fixed
    assert audit["PURGED_NON_MEASUREMENT_CHECKPOINT"] == 491, audit
    assert FA.checkpoint_integrity()["PURGED_NON_MEASUREMENT_CHECKPOINT"] == 491
    assert incident["classification"] == "NON_MEASUREMENT", incident
    assert incident["excluded_from_pipeline_failure_statistics"] is True, incident
    path = os.path.join(DS.BFMD_OUT, "_purge_incident.json")
    assert os.path.exists(path), path


@check("test_35_the_artifacts_exist")
def _t35():
    for name in ("BFMD_DATASET_FREEZE_AUDIT.json", "BFMD_DATASET_FREEZE_AUDIT.md",
                 "BFMD_PROJECT_DATASET_FREEZE_CANDIDATE.json",
                 "BFMD_CLASS_DISTRIBUTION.json", "BFMD_CONTACT_RETENTION.json",
                 "BFMD_FEATURE_RETENTION.json", "BFMD_PROVENANCE_AUDIT.json",
                 "BFMD_DUPLICATE_AUDIT.json", "BFMD_SPLIT_MANIFEST.json",
                 "PHASE19_STATUS.txt"):
        path = os.path.join(HERE, name)
        assert os.path.exists(path), name
        assert os.path.getsize(path) > 200, name


@check("test_36_the_rally_denominator_comes_from_bfmd_metadata")
def _t36():
    """
    The corpus total is a property of BFMD, not of our processing state.

    Read from the checkpoints it decayed: one match's `rallies_total` went missing and
    the denominator silently fell 1058 -> 945, which would have reported a partially
    processed corpus as 4.3% complete instead of 3.9% - and would have kept drifting.
    """
    c = FA.corpus_completeness()
    assert c["rallies_total"] == 1058, c["rallies_total"]
    declared = sum(DS.rallies_declared(m["match_id"]) for m in c["matches"])
    assert declared == 1058, declared
    for m in c["matches"]:
        assert m["rallies_total"] == DS.rallies_declared(m["match_id"]), m["match_id"]
        assert m["rallies_total"] > 0, m["match_id"]


@check("test_37_no_rally_total_is_read_from_a_checkpoint")
def _t37():
    """A rewritable file may not supply a fixed denominator."""
    with open(os.path.join(HERE, "streamlit_app", "services",
                           "bfmd_dataset_service.py"), encoding="utf-8") as fh:
        code = _code_only(fh.read())
    for banned in ('ckpt.get("rallies_total")', 'doc.get("rallies_total")'):
        assert banned not in code, banned


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")

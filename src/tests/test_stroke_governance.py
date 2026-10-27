"""
The stroke-governance pipeline: reviewer registration, taxonomy decisions, duplicate
detection, leakage, splits, feature compatibility, gates and artifacts.

THE TWO FAILURES THESE TESTS EXIST TO CATCH
    A gate that opens by accident lets unapproved data into training. A gate that CANNOT
    be opened by any input is worse: the closed state looks correct forever, so every
    check of today's answer passes while the pipeline is permanently dead. This
    repository has hit the second four times.

    So every gate is driven in BOTH directions - closed on the live state, open against
    an injected fixture. A test that only ever sees the closed side proves nothing about
    the day a reviewer arrives.

AND ONE SILENT-WRONG-ANSWER TRAP
    Content keys are built from identifying fields that are named differently depending
    on where the record was read from. Resolving a missing field to None produces a key
    that looks valid and groups thousands of unrelated strokes. `test_09` is there
    because that bug was live in this package until the field-alias resolver replaced it.
"""
import io
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from stroke_governance import artifacts, canonical, duplicates, features, gates  # noqa: E402
from stroke_governance import leakage as leak                                    # noqa: E402
from streamlit_app.services import domain_review_service as DR                   # noqa: E402
from streamlit_app.services import bfmd_dataset_service as DS                    # noqa: E402
from streamlit_app.services import stroke_model_training_service as MT           # noqa: E402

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


def _stroke(**kw):
    base = {"match": "M1", "set": "set1", "rally": "1", "ball_round": "1",
            "frame_num": "100", "type": "發短球", "player": "A",
            "original_sample_id": "S1", "source_dataset": "ShuttleSet"}
    base.update(kw)
    return base


SCHEMA = [f"f{i}" for i in range(19)]


def _full_vector():
    return {n: 1.0 for n in SCHEMA}


# ==================================================================== 1. reviewers
@check("test_01_reviewer_registration_rejects_missing_and_blank_fields")
def _t01():
    for bad in ({"reviewer_id": ""}, {"name_or_handle": ""},
                {"qualification_basis": ""}, {"qualification_basis": "   "}):
        args = {"reviewer_id": "r1", "name_or_handle": "n",
                "role": DR.BADMINTON_DOMAIN_REVIEWER,
                "qualification_basis": "coach", **bad}
        try:
            DR.register_reviewer(store=[], **args)
        except DR.DomainReviewError:
            continue
        raise AssertionError(f"accepted a blank field: {bad}")


@check("test_02_invalid_role_and_duplicate_id_are_rejected")
def _t02():
    try:
        DR.register_reviewer("r1", "n", "NOT_A_ROLE", "basis", store=[])
        raise AssertionError("accepted an invalid role")
    except DR.DomainReviewError:
        pass
    store = []
    DR.register_reviewer("r1", "n", DR.BADMINTON_DOMAIN_REVIEWER, "basis", store=store)
    try:
        DR.register_reviewer("r1", "other", DR.APPROVING_AUTHORITY, "basis", store=store)
        raise AssertionError("accepted a duplicate reviewer id")
    except DR.DomainReviewError:
        pass


@check("test_03_non_domain_roles_do_not_grant_decision_authority")
def _t03():
    store = []
    for role in ("REPOSITORY_AUTHOR", "SOFTWARE_DEVELOPER", "ANNOTATION_REVIEWER"):
        rec = DR.register_reviewer(f"id_{role}", role, role, "basis", store=store)
        assert rec["may_decide_domain_questions"] is False, role
    assert DR.domain_reviewers(store) == [], "a non-domain role gained authority"
    rec = DR.register_reviewer("dom", "Domain Person", DR.BADMINTON_DOMAIN_REVIEWER,
                               "national coach", store=store)
    assert rec["may_decide_domain_questions"] is True
    assert len(DR.domain_reviewers(store)) == 1


@check("test_04_the_process_cannot_register_itself")
def _t04():
    for banned in ("claude", "chatgpt", "qwen"):
        try:
            DR.register_reviewer(banned, banned, DR.BADMINTON_DOMAIN_REVIEWER,
                                 "basis", store=[])
            raise AssertionError(f"{banned!r} was accepted as a reviewer")
        except DR.DomainReviewError:
            pass


@check("test_05_live_registry_is_empty_and_no_reviewer_was_created")
def _t05():
    assert DR.domain_reviewers() == [], "a domain reviewer exists that nobody registered"
    assert DR.reviewers() == [], "the live registry is not empty"


# ==================================================================== 2. taxonomy
@check("test_06_serve_requires_taxonomy_expansion_not_just_a_mapping")
def _t06():
    """A mapping alone must not open the SERVE gate."""
    mapping_only = gates.evaluate({"serve_mapping_approved": True})
    assert mapping_only["gates"]["serve_taxonomy_approved"] is False
    both = gates.evaluate({"serve_mapping_approved": True,
                           "serve_taxonomy_expansion_approved": True})
    assert both["gates"]["serve_taxonomy_approved"] is True, (
        "the SERVE gate cannot be opened even with both approvals - it is sealed")


@check("test_07_defence_requires_one_named_axis")
def _t07():
    for axis in (None, "", "UNDECIDED", "SITUATION_AND_SHAPE"):
        ev = gates.evaluate({"defence_axis": axis, "defence_definition_approved": True})
        assert ev["gates"]["defence_definition_approved"] is False, axis
    for axis in gates.DEFENCE_AXES:
        ev = gates.evaluate({"defence_axis": axis, "defence_definition_approved": True})
        assert ev["gates"]["defence_definition_approved"] is True, axis


@check("test_08_original_chinese_labels_are_preserved_verbatim")
def _t08():
    path = os.path.join(HERE, "DEFENCE_CANDIDATES.jsonl")
    if not os.path.exists(path):
        raise AssertionError("DEFENCE_CANDIDATES.jsonl is missing")
    seen = set()
    with io.open(path, encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            if rec.get("_header"):
                continue
            seen.add(rec["source_label"])
            assert rec["source_label"] in ("防守回挑", "防守回抽"), rec["source_label"]
            assert rec.get("source_label_english_gloss"), "gloss missing"
            assert rec.get("approved_project_label") is None, "a label was approved"
            assert rec.get("reviewer_decision") is None, "a decision was recorded"
            assert rec.get("split_assignment") is None, "a split was assigned"
    assert seen == {"防守回挑", "防守回抽"}, seen


# ==================================================================== 3. duplicates
@check("test_09_content_field_aliases_resolve_and_a_missing_field_raises")
def _t09():
    """
    The silent-wrong-answer guard. A record whose identifying fields are absent must
    RAISE, not hash to a key built from Nones - that bug grouped 23,610 rows into 21,373
    false duplicate groups before the alias resolver replaced it.
    """
    raw = _stroke()
    manifest = {"match_id": "M1", "set_id": "set1", "rally_id": "1",
                "stroke_event_id": "1", "frame_num": "100", "source_label": "發短球",
                "player_id": "A"}
    assert canonical.content_key(raw) == canonical.content_key(manifest), (
        "the same stroke hashed differently under raw and manifest field names")
    try:
        canonical.content_key({"frame_num": 100})
        raise AssertionError("a record missing every identifying field produced a key")
    except canonical.MissingContentField:
        pass


@check("test_10_numeric_canonicalisation_treats_1_and_1p0_as_equal")
def _t10():
    assert canonical.canonical_number("1.0") == canonical.canonical_number("1") == "1"
    assert canonical.canonical_number("10478.0") == "10478"
    assert canonical.canonical_number(2.5) == "2.5"
    assert canonical.canonical_number("net_shot") is None
    assert canonical.canonical_number(None) is None
    a = _stroke(ball_round="1.0", frame_num="10478.0", original_sample_id="A")
    b = _stroke(ball_round="1", frame_num="10478", original_sample_id="B")
    assert canonical.content_key(a) == canonical.content_key(b), (
        "1.0 and 1 produced different content keys - duplicates would go undetected")


@check("test_11_duplicate_groups_are_stable_and_nothing_is_deleted")
def _t11():
    rows = [_stroke(original_sample_id="A", ball_round="1.0", source_dataset="ShuttleSet"),
            _stroke(original_sample_id="B", ball_round="1", source_dataset="ShuttleSet22"),
            _stroke(original_sample_id="C", rally="2")]
    out = duplicates.build_groups(rows)
    assert out["group_count"] == 2, out["group_count"]
    assert out["duplicate_stroke_count"] == 1, out["duplicate_stroke_count"]
    assert out["groups_spanning_datasets"] == 1
    big = [g for g in out["groups"] if g["size"] == 2][0]
    assert len(big["occurrences"]) == 2, "an occurrence was dropped"
    assert rows[0]["duplicate_group_id"] == rows[1]["duplicate_group_id"]
    again = duplicates.build_groups(
        [_stroke(original_sample_id="A", ball_round="1.0"),
         _stroke(original_sample_id="B", ball_round="1"),
         _stroke(original_sample_id="C", rally="2")])
    assert ({g["duplicate_group_id"] for g in out["groups"]}
            == {g["duplicate_group_id"] for g in again["groups"]}), (
        "duplicate group ids are not stable across runs")


@check("test_12_a_duplicate_group_may_not_cross_partitions")
def _t12():
    rows = [_stroke(original_sample_id="A", ball_round="1.0"),
            _stroke(original_sample_id="B", ball_round="1")]
    duplicates.build_groups(rows)
    bad = duplicates.validate_partitions(rows, {"A": "TRAIN", "B": "TEST"})
    assert bad["passed"] is False, "a group split across TRAIN/TEST was allowed"
    assert bad["violation_count"] == 1
    good = duplicates.validate_partitions(rows, {"A": "TRAIN", "B": "TRAIN"})
    assert good["passed"] is True, "a correctly grouped pair was rejected"


# ==================================================================== 4. leakage
@check("test_13_player_overlap_and_spanning_are_reported")
def _t13():
    existing = {"m1": {"alice", "bob"}, "m2": {"bob", "carol"}}
    external = {"x1": {"carol", "dave"}}
    ov = leak.corpus_overlap(existing, external)
    assert ov["overlap_count"] == 1 and ov["overlapping_players"] == ["carol"]
    spanning = leak.spanning_players({"m1": "TRAIN", "m2": "TEST"}, existing)
    assert "bob" in spanning and spanning["bob"] == ["TEST", "TRAIN"]
    assert leak.generalization_claim(spanning) == leak.NOT_MEASURABLE
    assert leak.generalization_claim({}) != leak.NOT_MEASURABLE, (
        "the measurable branch is unreachable")


@check("test_14_impossible_player_disjoint_split_is_detected")
def _t14():
    chain = {"m1": {"a", "b"}, "m2": {"b", "c"}, "m3": {"c", "d"}}
    out = leak.player_disjoint_possible(chain, partitions=3)
    assert out["possible"] is False and out["components"] == 1, out
    assert "connected component" in out["reason"]
    split = {"m1": {"a", "b"}, "m2": {"c", "d"}, "m3": {"e", "f"}}
    ok = leak.player_disjoint_possible(split, partitions=3)
    assert ok["possible"] is True and ok["components"] == 3


@check("test_15_the_existing_corpus_cannot_be_split_player_disjointly")
def _t15():
    from streamlit_app.services import bfmd_audit_service as BF
    per_match = {}
    for hit in BF._all_hits():
        if hit.get("player_name"):
            per_match.setdefault(hit["match_id"], set()).add(
                leak.normalise_player(hit["player_name"]))
    out = leak.player_disjoint_possible(per_match, partitions=3)
    assert out["possible"] is False, (
        "a player-disjoint split is now possible; the reports saying otherwise must be "
        "revisited deliberately")
    assert out["components"] == 1, out["components"]


# ==================================================================== 5. features
@check("test_16_the_four_states_are_distinguished_and_nothing_is_fabricated")
def _t16():
    annotated = {"source_label": "發短球", "video_reference": None, "features": {}}
    out = features.classify(annotated, SCHEMA)
    assert out[features.ANNOTATION] is True
    assert out[features.VIDEO] is False and out[features.VECTOR] is False
    assert out[features.TRAINABLE] is False
    assert out["retained"] is True, "a row without video was discarded"
    assert "MISSING_VIDEO_REFERENCE" in out["flags"]

    partial = {"source_label": "x", "features": {n: 1.0 for n in SCHEMA[:5]}}
    assert features.classify(partial, SCHEMA)[features.VECTOR] is False

    full = {"source_label": "x", "video_reference": "u", "features": _full_vector(),
            "approved_project_label": "SERVE"}
    done = features.classify(full, SCHEMA, video_present=True)
    assert done[features.VECTOR] is True and done[features.TRAINABLE] is True, (
        "the trainable state is unreachable even with a complete vector and a label")

    unapproved = dict(full, approved_project_label=None)
    assert features.classify(unapproved, SCHEMA,
                             video_present=True)[features.TRAINABLE] is False, (
        "a complete vector alone made a row trainable")


@check("test_17_external_rows_have_no_project_feature_vectors")
def _t17():
    path = os.path.join(HERE, "EXTERNAL_DATA_MANIFEST.jsonl")
    if not os.path.exists(path):
        raise AssertionError("EXTERNAL_DATA_MANIFEST.jsonl is missing")
    checked = 0
    with io.open(path, encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            if rec.get("_header"):
                continue
            assert not rec.get("features"), "an external row carries a feature vector"
            checked += 1
            if checked >= 500:
                break
    assert checked > 0


# ==================================================================== 6. gates
@check("test_18_gates_fail_closed_on_empty_state")
def _t18():
    ev = gates.evaluate({})
    assert ev["all_passed"] is False
    assert ev["passed"] == 0, ev["gates"]
    assert ev["training_dataset_may_be_generated"] is False
    flags = gates.training_flags(ev)
    assert all(v is False for v in flags.values()), flags


@check("test_19_every_gate_can_be_opened_by_supplied_evidence")
def _t19():
    """The OPEN direction. A gate nobody can open is as broken as one that opens itself."""
    ev = gates.evaluate({
        "registered_domain_reviewers": 1,
        "serve_taxonomy_expansion_approved": True, "serve_mapping_approved": True,
        "defence_axis": "SITUATION", "defence_definition_approved": True,
        "defensive_label_decisions": {"防守回挑": "DEFENCE", "防守回抽": "DEFENCE"},
        "related_label_decisions": {"推球": "NEEDS_REVIEW"},
        "missing_video_policy_verified": True,
        "duplicate_validation": {"passed": True},
        "player_overlap_reported": True,
        "split_approval": {"approved": True, "selected_option": "OPTION_3"},
        "feature_verification": {"passed": True}})
    assert ev["all_passed"] is True, f"unreachable gates: {ev['blocked']}"
    assert ev["passed"] == ev["total"] == 10
    flags = gates.training_flags(ev)
    assert all(v is True for v in flags.values()), flags


@check("test_20_a_partial_approval_still_blocks")
def _t20():
    ev = gates.evaluate({
        "registered_domain_reviewers": 1,
        "defensive_label_decisions": {"防守回挑": "DEFENCE", "防守回抽": None}})
    assert ev["gates"]["defensive_label_mappings_approved"] is False, (
        "one undecided defensive label still opened the gate")
    assert ev["all_passed"] is False


@check("test_21_the_live_pipeline_is_blocked_and_reports_two_passing_gates")
def _t21():
    from stroke_governance import pipeline
    result = pipeline.run(write=False)
    ev = result["gates"]
    assert ev["all_passed"] is False
    assert ev["gates"]["duplicate_handling_verified"] is True
    assert ev["gates"]["player_overlap_reported"] is True
    assert ev["gates"]["registered_domain_reviewer_exists"] is False
    assert ev["first_blocking_condition"] == "registered_domain_reviewer_exists"
    assert result["UNSEEN_PLAYER_GENERALIZATION"] == "NOT_MEASURABLE"
    assert result["training_dataset_rows"] == 0
    assert all(v is False for v in result["flags"].values())


# ==================================================================== 7. artifacts
@check("test_22_artifact_writes_are_atomic_and_preserve_history")
def _t22():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "a.json")
        artifacts.write_json(path, {"v": 1})
        first = artifacts.sha256_file(path)
        out = artifacts.write_json(path, {"v": 2})
        assert json.load(io.open(path, encoding="utf-8"))["v"] == 2
        assert out["previous_preserved_as"], "the previous version was destroyed"
        assert artifacts.sha256_file(out["previous_preserved_as"]) == first
        assert not os.path.exists(path + ".tmp"), "a temp file was left behind"
        j = os.path.join(tmp, "b.jsonl")
        res = artifacts.write_jsonl(j, {"k": 1}, [{"r": 1}, {"r": 2}])
        assert res["rows"] == 2
        lines = io.open(j, encoding="utf-8").read().strip().split("\n")
        assert json.loads(lines[0])["_header"] is True and len(lines) == 3


@check("test_23_provenance_carries_timestamp_version_and_hashes")
def _t23():
    p = artifacts.provenance(["TRAINING_DATASET.jsonl"], HERE)
    assert p["generated_at"] and p["pipeline_version"] and p["python"]
    assert "TRAINING_DATASET.jsonl" in p["input_hashes"]


# ==================================================================== 8. production
@check("test_24_training_data_generation_fails_closed")
def _t24():
    path = os.path.join(HERE, "TRAINING_DATASET.jsonl")
    assert os.path.exists(path)
    rows = [json.loads(x) for x in io.open(path, encoding="utf-8")]
    body = [r for r in rows if not r.get("_header")]
    assert body == [], "TRAINING_DATASET.jsonl has rows while gates are blocked"
    assert rows[0]["row_count"] == 0


@check("test_25_production_state_is_unchanged")
def _t25():
    assert DS.CONTACT_WINDOW_FRAMES == 15, DS.CONTACT_WINDOW_FRAMES
    assert DS.DEFENCE_STATE == "NOT_ESTABLISHED"
    assert MT.fit_calls() == 0, MT.fit_calls()
    assert MT.test_read_count() == 0
    assert MT.training_gate().get("training_permitted") is False



# ============================================================ 9. production review pass
#
# test_19 proves every gate CAN open and test_18 proves they all close on an empty state.
# Neither proves each gate is wired to its OWN input: ten gates reading one field would
# satisfy both. test_26 closes that hole by closing each gate alone.

_ALL_OPEN = {
    "registered_domain_reviewers": 1,
    "serve_taxonomy_expansion_approved": True, "serve_mapping_approved": True,
    "defence_axis": "SITUATION", "defence_definition_approved": True,
    "defensive_label_decisions": {"x": "DEFENCE"},
    "related_label_decisions": {"y": "NEEDS_REVIEW"},
    "missing_video_policy_verified": True,
    "duplicate_validation": {"passed": True},
    "player_overlap_reported": True,
    "split_approval": {"approved": True, "selected_option": "OPTION_3"},
    "feature_verification": {"passed": True},
}

# One closer per gate: the single input change that must close that gate and no other.
_CLOSERS = {
    "registered_domain_reviewer_exists": {"registered_domain_reviewers": 0},
    "serve_taxonomy_approved": {"serve_taxonomy_expansion_approved": False},
    "defence_definition_approved": {"defence_axis": "UNDECIDED"},
    "defensive_label_mappings_approved": {"defensive_label_decisions": {"x": None}},
    "related_labels_reviewed": {"related_label_decisions": {}},
    "missing_video_policy_verified": {"missing_video_policy_verified": False},
    "duplicate_handling_verified": {"duplicate_validation": {"passed": False}},
    "player_overlap_reported": {"player_overlap_reported": False},
    "valid_split_approved": {"split_approval": {"approved": True,
                                                "selected_option": None}},
    "feature_vectors_verified": {"feature_verification": {"passed": False}},
}


@check("test_26_each_gate_closes_alone_on_its_own_evidence")
def _t26():
    assert set(_CLOSERS) == set(gates.GATES), (
        set(gates.GATES).symmetric_difference(_CLOSERS))
    assert gates.evaluate(_ALL_OPEN)["all_passed"] is True
    for gate, closer in _CLOSERS.items():
        ev = gates.evaluate({**_ALL_OPEN, **closer})
        closed = [g for g in gates.GATES if not ev["gates"][g]]
        assert closed == [gate], (
            f"closing {gate} also closed {[g for g in closed if g != gate]}"
            if len(closed) > 1 else f"{gate} did not close on its own evidence")


@check("test_27_an_invented_defence_axis_does_not_open_the_gate")
def _t27():
    """The axis must be one of the three named. "decided something" is not a decision."""
    for axis in ("ANYTHING", "TRUE", "yes", "situation", ""):
        ev = gates.evaluate({**_ALL_OPEN, "defence_axis": axis})
        assert ev["gates"]["defence_definition_approved"] is False, axis
    for axis in gates.DEFENCE_AXES:
        ev = gates.evaluate({**_ALL_OPEN, "defence_axis": axis})
        assert ev["gates"]["defence_definition_approved"] is True, axis


def _cli(*args):
    import subprocess
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, "-m", "stroke_governance.pipeline", *args],
                          cwd=HERE, capture_output=True, text=True, env=env)


@check("test_28_the_cli_exits_non_zero_while_a_gate_is_closed")
def _t28():
    """
    The refusal is the product. A CI job acts on the exit code, so an exit of 0 with a
    blocked gate would report approval that nobody gave.
    """
    run = _cli("--gates", "--quiet")
    assert run.returncode == 1, (run.returncode, run.stderr[-400:])
    summary = json.loads(run.stdout)
    assert summary["first_blocking_condition"] == "registered_domain_reviewer_exists"
    assert len(summary["gates"]) == 10
    assert not any(summary["flags"].values()), summary["flags"]
    assert summary["training_dataset_rows"] == 0
    assert summary["UNSEEN_PLAYER_GENERALIZATION"] == "NOT_MEASURABLE"


@check("test_29_the_cli_is_idempotent_and_gates_mode_writes_nothing")
def _t29():
    before = artifacts.sha256_file(
        os.path.join(HERE, "EXTERNAL_DATA_INTEGRATION_GATES.json"))
    first, second = _cli("--gates", "--quiet"), _cli("--gates", "--quiet")
    assert first.stdout == second.stdout, "two identical runs disagreed"
    assert first.returncode == second.returncode == 1
    after = artifacts.sha256_file(
        os.path.join(HERE, "EXTERNAL_DATA_INTEGRATION_GATES.json"))
    assert before == after, "--gates wrote an artifact"


@check("test_30_malformed_and_absent_input_is_handled_without_inventing_rows")
def _t30():
    """
    A truncated manifest must fail loudly. Returning the rows that happened to parse
    would silently shrink the corpus, and every count downstream would be wrong in the
    flattering direction.
    """
    from stroke_governance import pipeline
    with tempfile.TemporaryDirectory() as tmp:
        broken = os.path.join(tmp, "broken.jsonl")
        io.open(broken, "w", encoding="utf-8").write('{"a": 1}\n{"a": \n')
        try:
            rows = pipeline._read_jsonl(broken)
        except ValueError:
            pass
        else:
            raise AssertionError(f"parsed {len(rows)} rows from a truncated file")
        empty = os.path.join(tmp, "empty.jsonl")
        io.open(empty, "w", encoding="utf-8").write("")
        assert pipeline._read_jsonl(empty) == []
        assert pipeline._read_jsonl(os.path.join(tmp, "absent.jsonl")) == []


@check("test_31_an_unknown_flag_is_refused_rather_than_ignored")
def _t31():
    assert _cli("--help").returncode == 0
    bad = _cli("--approve-everything")
    assert bad.returncode != 0, "an unrecognised flag was accepted silently"


@check("test_32_named_artifacts_exist_and_superseded_history_is_retained")
def _t32():
    named = ["EXTERNAL_DATA_MANIFEST.jsonl", "EXTERNAL_DATA_INTEGRATION_GATES.json",
             "SERVE_CANDIDATES.jsonl", "DEFENCE_CANDIDATES.jsonl", "NEEDS_REVIEW.jsonl",
             "DUPLICATE_STROKES_REPORT.json", "PLAYER_OVERLAP_REPORT.json",
             "PROPOSED_LABEL_MAPPING.json", "SPLIT_APPROVAL_RECORD.json",
             "TAXONOMY_APPROVAL_RECORD.json", "VIDEO_REFERENCE_LIMITATION_REPORT.json",
             "SPLIT_OPTIONS_REPORT.json", "TRAINING_DATASET.jsonl"]
    missing = [n for n in named if not os.path.exists(os.path.join(HERE, n))]
    assert not missing, missing
    history = os.path.join(HERE, artifacts.HISTORY_DIR)
    assert os.path.isdir(history), "no history directory: superseded reports were lost"
    assert os.listdir(history), "history directory is empty"



@check("test_33_the_package_docstring_lists_the_modules_that_actually_exist")
def _t33():
    """
    The docstring listed a `splits` module that was never written; split feasibility
    lives in `leakage`. A module list that drifts from the package is a map of a
    building that was never built, and it is read by whoever arrives next.
    """
    import stroke_governance
    package = os.path.dirname(stroke_governance.__file__)
    actual = {f[:-3] for f in os.listdir(package)
              if f.endswith(".py") and not f.startswith("_")}
    doc = stroke_governance.__doc__ or ""
    described = set()
    for line in doc.split("MODULES")[-1].strip().splitlines():
        parts = line.split()
        if parts and parts[0] in actual or (parts and parts[0].isidentifier()):
            described.add(parts[0])
    invented = described - actual
    assert not invented, f"documented but absent: {sorted(invented)}"
    assert actual <= described, f"present but undocumented: {sorted(actual - described)}"


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")

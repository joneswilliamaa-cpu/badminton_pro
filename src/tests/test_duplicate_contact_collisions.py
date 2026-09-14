"""
Phase 24 - duplicate contact collisions, and the things that must stay true about them.

WHAT A COLLISION IS
    One project contact event matched by more than one BFMD annotation. In 662 of the
    711 cases the annotations carry DIFFERENT source labels, and in every one of those
    the colliding annotations are consecutive strokes inside a single rally. One feature
    vector cannot carry two stroke labels, so none of those rows may reach a training
    export.

THE ONE THING THESE TESTS EXIST TO PREVENT
    A collision being resolved quietly. Picking a winner, dropping the loser, merging the
    labels into a multi-label target, or flipping `leakage_checks_passed` to true are all
    the same failure wearing different clothes: a contradiction removed by assertion
    rather than by a decision somebody made and signed.

    So these tests check the SHAPE of the refusal, not merely today's counts. The
    conditional invariants below (`test_16`, `test_17`) hold in BOTH directions: they let
    the numbers legitimately change once the pending engineering decision is resolved,
    and fail if they change while it is still UNRESOLVED.

READ-ONLY
    Nothing here re-matches, re-runs, trains, or writes. Every assertion reads an
    artefact that already exists on disk or a service that only reports.
"""
import collections
import hashlib
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from streamlit_app.services import bfmd_dataset_service as DS            # noqa: E402
from streamlit_app.services import bfmd_freeze_audit as FA               # noqa: E402
from streamlit_app.services import stroke_model_training_service as MT   # noqa: E402

GROUPS = os.path.join(HERE, "DUPLICATE_CONTACT_COLLISION_GROUPS.json")
PAIRS = os.path.join(HERE, "DUPLICATE_LABEL_PAIR_COUNTS.json")
CANDIDATES = os.path.join(HERE, "BFMD_STROKE_CLASSIFICATION_CANDIDATES.jsonl")
READINESS = os.path.join(HERE, "BFMD_STROKE_CLASSIFICATION_READINESS.json")
PENDING = os.path.join(HERE, "PENDING_ENGINEERING_DECISIONS.json")
MANIFEST23 = os.path.join(HERE, "PHASE_23_MANIFEST.json")
MANIFEST24 = os.path.join(HERE, "PHASE_24_MANIFEST.json")

COLLISION_GROUPS = 711
CONTRADICTORY_GROUPS = 662
SAME_LABEL_GROUPS = 49
INVOLVED_ROWS = 1433
CORRESPONDENCE_ROWS = 7468
DECISION_ID = "ENG-001-DUPLICATE-CONTACT-OWNERSHIP"

# Preservation baselines for the Phase 23 artefacts. These live HERE, in code, and NOT in
# a manifest, on purpose: a baseline stored in a file that the same process rewrites is
# not a baseline, and this project has already watched a fixed quantity decay that way
# three times.
PHASE23_SHA256 = {
    "BFMD_STROKE_CLASSIFICATION_CANDIDATES.jsonl":
        "114520a7fb2061d7d839ee1d8ae8435167b69e10ff65cb0e0a4523570022a175",
    "BFMD_STROKE_LABEL_COUNTS.json":
        "917f38acdaf4e2b49708031743b176b7b696484fbf0ead28817f32de2207eba5",
    "BFMD_STROKE_LABEL_COUNTS.csv":
        "28d8268546182c7bb94adecf70a5a6b681fcf002bd62ea052c072765445dd1b4",
    "BFMD_STROKE_CLASSIFICATION_READINESS.json":
        "c2aa8697acb8b2d0bb08c8b84f1657bcab93df4a8d1a7b41c24bd7335ac0f2d4",
    "PHASE_23_MANIFEST.json":
        "2da3c4d1a113e415eea2763f157ed437a244a3e9b8dc0cd06e34c84a0df14c99",
}

DATASET_FINGERPRINT = \
    "40e22e01950a9e4f6dbeec15abbf07df0e11a93f03ada0b645bbdfd2f36f497c"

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


def _json(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _rows():
    out = []
    with io.open(CANDIDATES, encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            if not rec.get("_header"):
                out.append(rec)
    return out


def _groups():
    return _json(GROUPS)["groups"]


def _collisions():
    return [g for g in _groups() if g["annotation_count"] > 1]


def _contradictory():
    return [g for g in _groups()
            if g["collision_category"] == "DUPLICATE_CONTRADICTORY_LABEL"]


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _decision():
    actions = _json(PENDING)["actions"]
    match = [a for a in actions if a["action_id"] == DECISION_ID]
    assert len(match) == 1, f"expected exactly one {DECISION_ID}, got {len(match)}"
    return match[0]


# ==================================================================== 1. completeness
@check("test_01_every_collision_group_is_represented_exactly_once")
def _t01():
    groups = _groups()
    ids = [g["production_event_id"] for g in groups]
    dupes = [k for k, n in collections.Counter(ids).items() if n > 1]
    assert not dupes, f"{len(dupes)} project events appear in more than one group"


@check("test_02_all_711_duplicate_contact_groups_are_accounted_for")
def _t02():
    assert len(_collisions()) == COLLISION_GROUPS, len(_collisions())


@check("test_03_all_662_contradictory_groups_are_accounted_for")
def _t03():
    assert len(_contradictory()) == CONTRADICTORY_GROUPS, len(_contradictory())


@check("test_04_same_label_and_contradictory_groups_sum_to_the_collision_count")
def _t04():
    groups = _groups()
    same = [g for g in groups if g["collision_category"] == "DUPLICATE_SAME_LABEL"]
    assert len(same) == SAME_LABEL_GROUPS, len(same)
    assert len(same) + len(_contradictory()) == COLLISION_GROUPS


@check("test_05_all_1433_involved_rows_are_accounted_for")
def _t05():
    total = sum(g["annotation_count"] for g in _collisions())
    assert total == INVOLVED_ROWS, total


@check("test_06_every_group_carries_exactly_one_category")
def _t06():
    doc = _json(GROUPS)
    allowed = set(doc["categories"])
    for g in doc["groups"]:
        assert g["collision_category"] in allowed, g["collision_category"]
    assert sum(doc["category_counts"].values()) == len(doc["groups"])


@check("test_07_the_group_report_reconciles_against_its_own_expected_counts")
def _t07():
    doc = _json(GROUPS)
    assert doc["reconciles"] is True, doc["discrepancies"]
    assert not doc["discrepancies"], doc["discrepancies"]


# ==================================================================== 2. the refusal
@check("test_08_every_row_inside_a_collision_is_INELIGIBLE_DUPLICATE")
def _t08():
    by_event = collections.defaultdict(list)
    for row in _rows():
        by_event[row["production_event_id"]].append(row)
    involved = [r for group in by_event.values() if len(group) > 1 for r in group]
    assert len(involved) == INVOLVED_ROWS, len(involved)
    bad = [r for r in involved if r["audit_status"] != "INELIGIBLE_DUPLICATE"]
    assert not bad, f"{len(bad)} collision rows are not INELIGIBLE_DUPLICATE"


@check("test_09_no_contradictory_row_enters_the_eligible_review_set")
def _t09():
    contradictory = {g["production_event_id"] for g in _contradictory()}
    leaked = [r for r in _rows()
              if r["production_event_id"] in contradictory
              and r["audit_status"] == "ELIGIBLE_FOR_REVIEW"]
    assert not leaked, f"{len(leaked)} contradictory rows reached ELIGIBLE_FOR_REVIEW"


@check("test_10_no_tie_break_was_applied_and_no_winner_was_selected")
def _t10():
    for g in _groups():
        assert g["tie_break_applied"] is False, g["production_event_id"]
        assert g["winner_selected"] is None, g["production_event_id"]
    doc = _json(GROUPS)
    assert doc["TIE_BREAKS_APPLIED"] == 0
    assert _json(PAIRS)["TIE_BREAKS_APPLIED"] == 0
    assert _json(PAIRS)["no_winner_selected"] is True
    assert _json(MANIFEST24)["tie_breaks_applied"] == 0


@check("test_11_source_labels_are_kept_separate_and_never_merged")
def _t11():
    """
    A label combination must remain a SET of the source labels observed, never a new
    label. If a combination string ever appeared as a row's own source_label, the two
    contradictory labels would have been fused into a target.
    """
    combos = {g["label_combination"] for g in _contradictory()}
    labels = {r["source_label"] for r in _rows()}
    fused = combos & labels
    assert not fused, f"a label combination became a source label: {sorted(fused)}"
    for g in _contradictory():
        assert len(g["distinct_source_labels"]) > 1
        assert g["project_taxonomy_label"] is None, g["production_event_id"]


@check("test_12_no_empty_feature_vector_was_created")
def _t12():
    for r in _rows():
        assert r["feature_completeness"] in ("COMPLETE_19", "PARTIAL", "UNAVAILABLE")
    for g in _groups():
        for value in g["feature_completeness"]:
            assert value in ("COMPLETE_19", "PARTIAL", "UNAVAILABLE"), value


@check("test_13_no_collision_row_is_training_eligible")
def _t13():
    for r in _rows():
        assert r["training_eligibility"] is False, r["candidate_id"]


# ==================================================================== 3. preserved state
@check("test_14_training_state_is_untouched")
def _t14():
    assert MT.fit_calls() == 0, MT.fit_calls()
    assert MT.test_read_count() == 0, MT.test_read_count()
    assert DS.candidates()["training_eligible"] == 0


@check("test_15_dataset_fingerprint_and_purge_count_are_unchanged")
def _t15():
    assert FA.dataset_fingerprint()["dataset_fingerprint"] == DATASET_FINGERPRINT
    assert DS.checkpoint_audit()["PURGED_NON_MEASUREMENT_CHECKPOINT"] == 491


@check("test_16_leakage_stays_failing_while_the_decision_is_unresolved")
def _t16():
    """
    The OPEN direction is testable on purpose.

    This does not assert that the leakage check must fail forever - that would make the
    defect permanent. It asserts the two move TOGETHER: the check may only pass once the
    engineering decision is no longer UNRESOLVED.
    """
    passed = _json(MANIFEST23)["leakage_checks_passed"]
    status = _decision()["resolution_status"]
    if status == "UNRESOLVED":
        assert passed is False, (
            "leakage_checks_passed became true while the duplicate-contact decision is "
            "still UNRESOLVED")
    assert passed is False or status != "UNRESOLVED"


@check("test_17_the_eligible_set_may_only_grow_once_the_decision_is_resolved")
def _t17():
    """The same invariant from the other side: collisions stay excluded until decided."""
    status = _decision()["resolution_status"]
    excluded = all(g["all_rows_ineligible_duplicate"] for g in _collisions())
    if status == "UNRESOLVED":
        assert excluded, "a collision left the duplicate set before the decision was made"


@check("test_18_the_pending_decision_exists_and_is_blocking_and_unowned")
def _t18():
    action = _decision()
    assert action["category"] == "ENGINEERING_DECISION", action["category"]
    assert action["blocking_status"] == "BLOCKING", action["blocking_status"]
    assert action["resolution_status"] == "UNRESOLVED"
    assert action["chosen_option"] is None
    assert action["acceptance_criteria"], "a decision with no acceptance criteria"


@check("test_19_no_reviewer_or_owner_was_invented")
def _t19():
    """
    UNASSIGNED is the correct value until a real owner exists. A fabricated name here
    would make the decision look answered.
    """
    action = _decision()
    assert action["owner"] == "UNASSIGNED", action["owner"]
    assert action["resolved_by"] is None
    banned = ("claude", "chatgpt", "gpt", "qwen", "assistant", "ai ", "copilot",
              "anthropic", "openai")
    blob = json.dumps(action).lower()
    for word in banned:
        assert word not in blob, f"{word!r} appears in the pending decision record"


@check("test_20_phase_23_artefacts_were_not_rewritten")
def _t20():
    for name, expected in PHASE23_SHA256.items():
        path = os.path.join(HERE, name)
        assert os.path.exists(path), f"{name} is missing"
        actual = _sha256(path)
        assert actual == expected, (
            f"{name} changed: expected {expected[:16]}… got {actual[:16]}…")


@check("test_21_governance_is_unchanged_and_defence_is_not_established")
def _t21():
    freeze = {g["gate"]: g["status"] for g in FA.freeze_gate()["gates"]}
    assert freeze["LABEL_MAPPING_APPROVED"] == "BLOCKED"
    assert freeze["GOVERNANCE_PERMITS_TRAINING"] == "BLOCKED"
    assert DS.DEFENCE_STATE == "NOT_ESTABLISHED"


@check("test_22_the_production_matching_window_was_not_altered")
def _t22():
    assert DS.CONTACT_WINDOW_FRAMES == 15, DS.CONTACT_WINDOW_FRAMES
    manifest = _json(MANIFEST24)
    assert manifest["production_matching_changes"] == 0
    assert manifest["rerun_rallies"] == 0
    assert manifest["matching_was_recomputed"] is False


@check("test_23_the_investigation_did_not_map_a_source_label_to_defence")
def _t23():
    """block/push/press/net_kill are the labels a reader is tempted to call DEFENCE."""
    doc = json.dumps(_json(GROUPS)).lower() + json.dumps(_json(PAIRS)).lower()
    for word in ("defence", "defense"):
        assert word not in doc, (
            f"{word!r} appears in a collision artefact; no source label may be "
            f"presented as DEFENCE")


@check("test_24_the_pair_counts_reconcile_with_the_contradictory_groups")
def _t24():
    pairs = _json(PAIRS)
    assert pairs["contradictory_groups"] == CONTRADICTORY_GROUPS
    assert sum(r["collision_groups"] for r in pairs["pairs"]) == CONTRADICTORY_GROUPS
    rows = sum(r["correspondence_rows"] for r in pairs["pairs"])
    observed = sum(g["annotation_count"] for g in _contradictory())
    assert rows == observed, f"{rows} != {observed}"


@check("test_25_the_correspondence_report_was_not_resized")
def _t25():
    assert len(_rows()) == CORRESPONDENCE_ROWS, len(_rows())


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")

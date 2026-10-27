"""
The serve-subtype annotation gate.

WHY HALF OF THESE TESTS REGISTER A FAKE REVIEWER
    The gate is currently BLOCKED, so a suite that only checked "it refuses" would pass
    just as well if `record_decision` raised on everything, including a legitimate
    decision. That is a system which is blocked by accident rather than by design, and
    it would be discovered on the day a real reviewer arrives.

    So the tests that need an approved example install a TEMPORARY registry and policy,
    exercise the real code path, and restore the originals in a `finally`. The fake
    reviewer never touches the real `config/reviewer_registry.json`, and `test_20`
    asserts afterwards that the real registry is still EMPTY.

WHAT THE REFUSAL TESTS GUARD
    Every way an unattributable label could reach the training set: no reviewer, unknown
    reviewer, wrong scope, invalid label, missing media, bad window, still pending,
    uncertain, not-a-serve, duplicate ids.
"""
import io
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from streamlit_app.services import serve_annotation_service as SA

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


TEST_REVIEWER = "test-reviewer-not-a-real-person"


class TemporaryReviewer:
    """
    A registered reviewer and an isolated review root, for the duration of one test.

    Both the registry and the review directory are swapped, so an approved record written
    by a test never lands in the real annotation store and cannot later be mistaken for a
    human decision.
    """

    def __init__(self, scope=("serve_subtype_annotation",)):
        self.scope = list(scope)
        self.registry_backup = None
        self.review_backup = None
        self.temp_root = None

    def __enter__(self):
        payload = json.loads(io.open(SA.REGISTRY_PATH, encoding="utf-8").read())
        payload["reviewers"] = [{
            "reviewer_id": TEST_REVIEWER,
            "display_name": "Automated test fixture - NOT A REAL REVIEWER",
            "role": "BADMINTON_DOMAIN_REVIEWER",
            "status": "ACTIVE",
            "registered_at": "2026-09-22T00:00:00+00:00",
            "scope": self.scope,
        }]
        self.temp_root = tempfile.mkdtemp(prefix="serve_review_test_")
        # The registry is swapped by path, never rewritten in place. Rewriting
        # config/reviewer_registry.json and restoring it afterwards left a fake ACTIVE
        # reviewer in the real file for the length of the test (visible to any running
        # annotation app) and for good if the run was killed before the restore.
        self.registry_backup = SA.REGISTRY_PATH
        SA.REGISTRY_PATH = os.path.join(self.temp_root, "reviewer_registry.json")
        io.open(SA.REGISTRY_PATH, "w", encoding="utf-8").write(
            json.dumps(payload, indent=1))

        self.review_backup = SA.REVIEW_ROOT
        SA.REVIEW_ROOT = self.temp_root
        # AND the audit log. The first version of this fixture swapped only the review
        # root, so every test decision was appended to the REAL
        # reports/serve_annotation_audit.jsonl - six fake-reviewer entries in the
        # production provenance record, which is precisely the contamination this whole
        # gate exists to prevent.
        self.audit_backup = SA.AUDIT_PATH
        SA.AUDIT_PATH = os.path.join(self.temp_root, "audit.jsonl")
        for sub in set(SA.STATUS_DIR.values()):
            os.makedirs(os.path.join(self.temp_root, sub), exist_ok=True)
        return self

    def seed(self, event_id="test:event_0001", media_eligible=True, frame=1000):
        record = {
            "event_id": event_id, "match_id": "TEST-MATCH",
            "source_video": "dataset/BFMD_data/videos/test.mp4",
            "source_video_id": "test", "frame_id": frame,
            "timestamp_seconds": frame / 30.0, "source_fps": 30.0,
            "frame_window": {"start": frame - 15, "end": frame + 15},
            "original_label": "serve", "reviewed_label": None,
            "allowed_labels": list(SA.ALLOWED_LABELS),
            "reviewer_id": None, "review_timestamp": None,
            "secondary_reviewer_id": None, "secondary_reviewed_label": None,
            "agreement_status": "PENDING",
            "status": SA.PENDING if media_eligible else SA.REVIEW_BLOCKED,
            "notes": "" if media_eligible else "media not eligible",
            "media_eligible": media_eligible,
            "policy_version": "stroke_annotation_policy/1",
        }
        folder = SA.STATUS_DIR[record["status"]]
        path = os.path.join(self.temp_root, folder,
                            event_id.replace(":", "__") + ".json")
        io.open(path, "w", encoding="utf-8").write(json.dumps(record, indent=1))
        return event_id

    def __exit__(self, *exc):
        SA.REGISTRY_PATH = self.registry_backup
        SA.REVIEW_ROOT = self.review_backup
        SA.AUDIT_PATH = self.audit_backup
        if self.temp_root:
            shutil.rmtree(self.temp_root, ignore_errors=True)
        return False


class TemporaryEmptyRegistry:
    """
    Empties the registry for one test, then restores it.

    Needed once a REAL reviewer is registered: the empty-registry behaviour is still a
    contract that must hold, and it cannot be tested by reading a registry that now
    legitimately has somebody in it.
    """

    def __enter__(self):
        payload = json.loads(io.open(SA.REGISTRY_PATH, encoding="utf-8").read())
        payload["reviewers"] = []
        # Swapped by path, like TemporaryReviewer: emptying the real file in place would
        # hide every real reviewer from a running app for the length of the test.
        self.temp_root = tempfile.mkdtemp(prefix="serve_registry_test_")
        self.backup = SA.REGISTRY_PATH
        SA.REGISTRY_PATH = os.path.join(self.temp_root, "reviewer_registry.json")
        io.open(SA.REGISTRY_PATH, "w", encoding="utf-8").write(
            json.dumps(payload, indent=1))
        return self

    def __exit__(self, *exc):
        SA.REGISTRY_PATH = self.backup
        shutil.rmtree(self.temp_root, ignore_errors=True)
        return False


def _raises(fn, fragment=""):
    try:
        fn()
    except SA.AnnotationError as error:
        assert fragment.lower() in str(error).lower(), (fragment, str(error))
        return str(error)
    raise AssertionError("expected an AnnotationError, none was raised")


# ------------------------------------------------------------ 1-2 registry
@check("test_01_an_empty_reviewer_registry_blocks_every_decision")
def _t01():
    """
    UPDATED: a real reviewer is now registered, so this can no longer assert that the
    live registry is empty - that was a fact about the project at a moment in time, not
    the contract. The contract is that an EMPTY registry blocks, and that the state is
    derived from the ACTIVE list rather than declared. Both are now driven explicitly.
    """
    with TemporaryEmptyRegistry():
        registry = SA.registry()
        assert registry["reviewer_registry_state"] == "EMPTY", registry
        assert not registry.get("active_reviewers")
        _raises(lambda: SA.record_decision("anything", SA.HIGH_SERVE, "somebody"),
                "not registered")

    # and the other direction: with a real reviewer the state derives to ACTIVE
    live = SA.registry()
    if live.get("active_reviewers"):
        assert live["reviewer_registry_state"] == "ACTIVE", live
    # an unknown reviewer is still refused whatever the registry contains
    _raises(lambda: SA.record_decision("anything", SA.HIGH_SERVE, "nobody-at-all"),
            "not registered")


@check("test_02_an_unknown_reviewer_is_refused_even_when_others_are_registered")
def _t02():
    with TemporaryReviewer() as fixture:
        event = fixture.seed("test:unknown_reviewer")
        _raises(lambda: SA.record_decision(event, SA.HIGH_SERVE, "someone-else"),
                "not registered")
        # and a registered reviewer WITHOUT the right scope is refused too
    with TemporaryReviewer(scope=("some_other_scope",)) as fixture:
        event = fixture.seed("test:wrong_scope")
        _raises(lambda: SA.record_decision(event, SA.HIGH_SERVE, TEST_REVIEWER),
                "not scoped")


# ------------------------------------------------------------ 3-4 media
@check("test_03_missing_media_blocks_the_event")
def _t03():
    with TemporaryReviewer() as fixture:
        event = fixture.seed("test:no_media", media_eligible=False)
        records = SA.load_records()
        assert records[event]["status"] == SA.REVIEW_BLOCKED, records[event]
        _raises(lambda: SA.record_decision(event, SA.HIGH_SERVE, TEST_REVIEWER),
                "review_blocked")


@check("test_04_an_invalid_frame_window_is_reported_not_guessed")
def _t04():
    sys.path.insert(0, os.path.join(HERE, "scripts"))
    import validate_stroke_media as MEDIA
    bad = MEDIA.validate_example({"annotation_id": "x", "match_id": "m",
                                  "source_video": "dataset/nope.mp4", "frame": 10})
    assert bad["training_eligibility"] is False
    assert "media_exists" in bad["failed_checks"], bad
    no_headroom = MEDIA.validate_example(
        {"annotation_id": "y", "match_id": "m",
         "source_video": "dataset/nope.mp4", "frame": 2})
    assert no_headroom["training_eligibility"] is False


# ------------------------------------------------------------ 5 labels
@check("test_05_an_invalid_label_is_refused_and_the_canonical_set_has_no_duplicate")
def _t05():
    assert len(SA.ALLOWED_LABELS) == 5, SA.ALLOWED_LABELS
    assert len(set(SA.ALLOWED_LABELS)) == 5, "a duplicate label is in the canonical set"
    SA.validate_allowed_labels(SA.ALLOWED_LABELS)
    # the brief's own example listed flick_serve twice; that must be an error
    _raises(lambda: SA.validate_allowed_labels(
        ["high_serve", "flick_serve", "low_serve", "flick_serve", "uncertain",
         "not_a_serve"]), "duplicate")
    with TemporaryReviewer() as fixture:
        event = fixture.seed("test:bad_label")
        _raises(lambda: SA.record_decision(event, "smash", TEST_REVIEWER),
                "not an allowed review label")


# ------------------------------------------------------------ 6-8 what is training data
@check("test_06_a_pending_annotation_is_not_training_data")
def _t06():
    with TemporaryReviewer() as fixture:
        fixture.seed("test:still_pending")
        assert SA.trainable_examples() == []
        complete = SA.annotation_complete()
        assert complete["annotation_complete"] is False
        assert complete["pending"] == 1


@check("test_07_uncertain_is_recorded_and_never_becomes_training_data")
def _t07():
    with TemporaryReviewer() as fixture:
        event = fixture.seed("test:uncertain")
        record = SA.record_decision(event, SA.UNCERTAIN, TEST_REVIEWER,
                                    notes="cannot tell from this angle")
        assert record["status"] == SA.UNCERTAIN_STATUS, record["status"]
        assert record["reviewed_label"] == SA.UNCERTAIN
        assert SA.trainable_examples() == [], "uncertain leaked into training data"


@check("test_08_not_a_serve_is_recorded_and_never_becomes_training_data")
def _t08():
    with TemporaryReviewer() as fixture:
        event = fixture.seed("test:not_a_serve")
        record = SA.record_decision(event, SA.NOT_A_SERVE, TEST_REVIEWER)
        assert record["status"] == SA.REJECTED, record["status"]
        assert SA.trainable_examples() == [], "not_a_serve leaked into training data"


# ------------------------------------------------------------ 9-11 the happy path
@check("test_09_an_approved_annotation_carries_its_reviewer")
def _t09():
    """The path that must WORK. A gate that refuses everything is not a gate."""
    with TemporaryReviewer() as fixture:
        event = fixture.seed("test:approved")
        record = SA.record_decision(event, SA.HIGH_SERVE, TEST_REVIEWER,
                                    notes="shuttle high to the back service line")
        assert record["status"] == SA.APPROVED, record["status"]
        assert record["reviewed_label"] == SA.HIGH_SERVE
        assert record["reviewer_id"] == TEST_REVIEWER
        assert record["review_timestamp"], "an approval must carry its timestamp"
        trainable = SA.trainable_examples()
        assert len(trainable) == 1, trainable
        assert trainable[0]["event_id"] == event


@check("test_10_provenance_answers_every_required_question")
def _t10():
    with TemporaryReviewer() as fixture:
        event = fixture.seed("test:provenance")
        SA.record_decision(event, SA.LOW_SERVE, TEST_REVIEWER, notes="low and flat")
        provenance = SA.provenance()
        assert provenance["approved_examples"] == 1
        assert provenance["provenance_incomplete"] == 0, provenance
        assert provenance["every_example_traceable"] is True
        entry = provenance["examples"][0]
        for field in ("reviewer_id", "review_timestamp", "source_video", "match_id",
                      "original_label", "reviewed_label", "frame_id",
                      "timestamp_seconds", "policy_version"):
            assert entry.get(field) not in (None, ""), field


@check("test_11_the_audit_log_is_append_only_and_keeps_changed_minds")
def _t11():
    """High Serve -> Uncertain must leave BOTH decisions behind."""
    with TemporaryReviewer() as fixture:
        event = fixture.seed("test:changed_mind")
        SA.record_decision(event, SA.HIGH_SERVE, TEST_REVIEWER, notes="first call")
        SA.record_decision(event, SA.UNCERTAIN, TEST_REVIEWER, notes="on reflection")
        entries = SA.audit_entries()
    assert len(entries) == 2, entries
    mine = [e for e in entries if e.get("event_id") == "test:changed_mind"]
    assert len(mine) == 2, mine
    assert mine[0]["new_label"] == SA.HIGH_SERVE
    assert mine[1]["old_label"] == SA.HIGH_SERVE, "the previous label was not preserved"
    assert mine[1]["new_label"] == SA.UNCERTAIN
    for entry in mine:
        for field in ("event_id", "reviewer_id", "old_status", "new_status",
                      "old_label", "new_label", "timestamp", "reason"):
            assert field in entry, field


@check("test_12_duplicate_event_ids_are_rejected")
def _t12():
    with TemporaryReviewer() as fixture:
        fixture.seed("test:dupe")
        # the same id written into a second status directory
        record = json.loads(io.open(os.path.join(
            fixture.temp_root, "pending", "test__dupe.json"), encoding="utf-8").read())
        io.open(os.path.join(fixture.temp_root, "approved", "test__dupe.json"), "w",
                encoding="utf-8").write(json.dumps(record))
        _raises(SA.load_records, "duplicate event_id")


# ------------------------------------------------------------ 13-14 splits
@check("test_13_the_split_unit_is_match_and_sources_do_not_cross")
def _t13():
    path = os.path.join(HERE, "reports", "stroke_split_integrity.json")
    assert os.path.exists(path), "run scripts/create_stroke_splits.py"
    split = json.load(io.open(path, encoding="utf-8"))
    assert split["split_unit"] == "MATCH", split["split_unit"]
    assert split["SPLIT_INTEGRITY"] == "ESTABLISHED"


@check("test_14_train_val_test_source_overlap_is_zero")
def _t14():
    split = json.load(io.open(os.path.join(
        HERE, "reports", "stroke_split_integrity.json"), encoding="utf-8"))
    for pair, shared in split["overlaps"].items():
        assert not shared, (pair, shared)
    sets = {name: set(block["matches"])
            for name, block in split["per_split"].items()}
    assert not (sets["train"] & sets["val"])
    assert not (sets["train"] & sets["test"])
    assert not (sets["val"] & sets["test"])


# ------------------------------------------------------------ 15-17 subtype coverage
@check("test_15_high_serve_coverage_is_reported_honestly")
def _t15():
    distribution = SA.distribution()
    row = distribution["labels"][SA.HIGH_SERVE]
    status = json.load(io.open(os.path.join(
        HERE, "reports", "serve_subtype_dataset_status.json"), encoding="utf-8"))
    if row["count"] == 0:
        assert status["DATA_STATUS"] == "DATA_BLOCKED", status["DATA_STATUS"]
        assert status["classes"]["high_serve"]["trainable"] is False


@check("test_16_low_serve_coverage_is_reported_honestly")
def _t16():
    row = SA.distribution()["labels"][SA.LOW_SERVE]
    status = json.load(io.open(os.path.join(
        HERE, "reports", "serve_subtype_dataset_status.json"), encoding="utf-8"))
    if row["count"] == 0:
        assert status["classes"]["low_serve"]["trainable"] is False
        assert status["CLASS_COVERAGE"] == "EVALUATION_LIMITED"


@check("test_17_flick_serve_existing_labels_are_not_auto_approved")
def _t17():
    """85 human labels with media, and the policy still decides whether they count."""
    policy = SA.policy()
    assert policy["existing_bfmd_flick_serve_policy"] in (
        "REVIEW_REQUIRED", "ACCEPT_AS_SOURCE_GROUND_TRUTH")
    if policy["existing_bfmd_flick_serve_policy"] == "REVIEW_REQUIRED":
        approved = [r for r in SA.load_records().values()
                    if r.get("original_label") == "flick_serve"
                    and r.get("status") == SA.APPROVED]
        assert not approved, (
            "%d existing flick_serve events were approved without review while the "
            "policy is REVIEW_REQUIRED" % len(approved))


# ------------------------------------------------------------ 18-20 governance
@check("test_18_no_invented_label_exists_anywhere_in_the_store")
def _t18():
    for record in SA.load_records().values():
        label = record.get("reviewed_label")
        assert label is None or label in SA.ALLOWED_LABELS, (record["event_id"], label)
        if record.get("allowed_labels"):
            SA.validate_allowed_labels(record["allowed_labels"])


@check("test_19_shuttleset22_labels_remain_unapproved_and_unused")
def _t19():
    mappings = json.load(io.open(os.path.join(
        HERE, "reports", "shuttleset22_mapping_candidates.json"), encoding="utf-8"))
    assert mappings["approved_mappings"] == 0
    for candidate in mappings["candidates"]:
        assert candidate["status"] == "UNAPPROVED", candidate
        assert candidate["usable_as_training_example"] is False
    # and nothing from that corpus is in the review pool
    for record in SA.load_records().values():
        assert "shuttleset" not in str(record.get("source_video") or "").lower()


@check("test_20_the_legacy_checkpoint_and_real_registry_are_untouched")
def _t20():
    import hashlib
    legacy = json.load(io.open(os.path.join(
        HERE, "artifacts", "legacy_stroke_checkpoint_manifest.json"), encoding="utf-8"))
    path = os.path.join(HERE, legacy["checkpoint_path"])
    digest = hashlib.sha256()
    with io.open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    assert digest.hexdigest() == legacy["checkpoint_sha256"], "checkpoint changed"
    assert legacy["production_status"] == "REJECTED"

    # The fake reviewer used above must not have survived into the real registry.
    # This asserts exactly that, and NOT that the registry is empty: a real reviewer is
    # now registered, and "no test identity leaked" is the invariant that actually
    # matters. The stronger assertion was over-asserting and would have to be deleted
    # every time a legitimate reviewer joined.
    registry = json.load(io.open(SA.REGISTRY_PATH, encoding="utf-8"))
    ids = [r.get("reviewer_id") for r in registry.get("reviewers") or []]
    assert TEST_REVIEWER not in ids, (
        "the test fixture's reviewer leaked into the real registry: %s" % ids)
    for row in registry.get("reviewers") or []:
        assert "NOT A REAL REVIEWER" not in str(row.get("display_name", "")), row

    # and no test decision reached the real audit log
    for entry in SA.audit_entries():
        assert not str(entry.get("event_id", "")).startswith("test:"), (
            "a test decision is in the production audit log: %s" % entry)
        assert entry.get("reviewer_id") != TEST_REVIEWER, entry


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")

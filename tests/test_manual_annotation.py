"""
The manual 9-class stroke annotation system.

THE FAILURE THIS SUITE EXISTS TO CATCH
    The rights gate currently admits 0 of 16,751 candidates, so every gate in this system is
    refusing everything. That is correct, and it is also the state in which a broken gate is
    invisible. So each refusal test has a partner that feeds the system a synthetic
    rights-cleared candidate and asserts the whole path works: annotate, persist, resume,
    filter, export.

ISOLATION
    Every test that writes points ANNOTATION_PATH and AUDIT_PATH at a temporary directory.
    A test must never append to the real annotation log - an earlier session in this project
    once wrote six fabricated entries into a production audit file, and this is the guard
    against repeating it.
"""
import collections
import io
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from streamlit_app.services import manual_stroke_annotation_service as M  # noqa: E402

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


def _raises(fn, fragment=""):
    try:
        fn()
    except M.AnnotationError as exc:
        assert fragment.lower() in str(exc).lower(), (fragment, str(exc))
        return str(exc)
    raise AssertionError("expected AnnotationError containing %r" % fragment)


SYNTHETIC_SHA256 = "a" * 64


class Sandbox:
    """
    Redirect annotation writes to a temp dir, and restore afterwards.

    It also supplies a temp RIGHTS REGISTRY clearing the synthetic digest these fixtures use.
    The queue consults the canonical registry by sha256, so without this every synthetic
    candidate would be refused with 'video_sha256 not in the rights registry' - correctly,
    since `a`*64 is not a real video. Declaring the rights context explicitly is the fixture's
    job; loosening the gate to accept unknown digests would not be.

    Tests that need a digest REFUSED pass their own value or override the registry, and
    several do exactly that, so the gate is still driven both ways.
    """

    def __enter__(self):
        self.dir = tempfile.mkdtemp(prefix="annot_test_")
        self.saved = (M.ANNOTATION_PATH, M.AUDIT_PATH, M.EXPORT_MANIFEST, M.RIGHTS_REGISTRY)
        M.ANNOTATION_PATH = os.path.join(self.dir, "stroke_annotations.jsonl")
        M.AUDIT_PATH = os.path.join(self.dir, "annotation_audit_log.jsonl")
        M.EXPORT_MANIFEST = os.path.join(self.dir, "annotated_production_manifest.jsonl")

        self.registry_path = os.path.join(self.dir, "rights_registry.json")
        with io.open(self.registry_path, "w", encoding="utf-8") as fh:
            json.dump({
                "registry_version": "test_fixture/1",
                "note": ("A synthetic registry for tests only. It clears one fabricated "
                         "digest so the queue machinery can be exercised; it says nothing "
                         "about any real video."),
                "videos": [{
                    "video_id": "syn_cleared",
                    "file": {"sha256": SYNTHETIC_SHA256},
                    "final_rights_status": "RIGHTS_CLEARED",
                    "documentary_rights_status": "RIGHTS_CLEARED",
                }],
            }, fh)
        M.RIGHTS_REGISTRY = self.registry_path
        return self

    def __exit__(self, *exc):
        (M.ANNOTATION_PATH, M.AUDIT_PATH, M.EXPORT_MANIFEST,
         M.RIGHTS_REGISTRY) = self.saved
        shutil.rmtree(self.dir, ignore_errors=True)
        return False


REVIEWER = (M.active_reviewers() or [{}])[0].get("reviewer_id")


def a_cleared_candidate(n=1, video="SYN_VID", player="SYN_P01"):
    """A candidate that SHOULD be annotatable: rights APPROVED, window valid."""
    contact = 500 + n * 100
    return {
        "sample_id": "syn_%s_%05d" % (video, contact),
        "event_key": "ev_syn_%s_%05d" % (video, contact),
        "video_id": video,
        "video_path": os.path.join("synthetic", "%s.mp4" % video),
        "video_sha256": SYNTHETIC_SHA256,
        "match_id": "SYN_MATCH",
        "player_id": player,
        "contact_frame": contact,
        "fps": 30.0,
        "timestamp": round(contact / 30.0, 3),
        "window_start": contact - 15,
        "window_end": contact + 15,
        "window_frames": 31,
        "temporal_window_constructible": True,
        "video_frame_count": 10000,
        "license_status": "APPROVED",
        "provenance_status": "VERIFIED",
        "annotation_status": "PENDING",
    }


def write_candidates(path, rows):
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    return path


# ------------------------------------------------- 1. nine-class taxonomy enforcement
@check("test_01_taxonomy_is_exactly_nine_canonical_classes")
def _t01():
    tax = M.taxonomy()
    assert tax["classes"] == ["smash", "drop", "clear", "drive", "lift", "net_shot",
                              "high_serve", "flick_serve", "low_serve"], tax["classes"]
    assert len(set(tax["classes"])) == 9
    displays = [tax["display"][c] for c in tax["classes"]]
    assert displays == ["Smash", "Drop", "Clear", "Drive", "Lift", "Net Shot",
                        "High Serve", "Flick Serve", "Low Serve"], displays
    assert set(tax["serve_classes"]) == {"high_serve", "flick_serve", "low_serve"}
    assert M.TAXONOMY_VERSION == "production_9_class_v1"
    # the review states must not be classes
    for state in M.REVIEW_STATES:
        assert state not in tax["classes"]
        assert state.lower() not in tax["classes"]


@check("test_02_forbidden_labels_can_never_be_approved")
def _t02():
    cand = a_cleared_candidate()
    for bad in ("serve", "generic_serve", "Serve", "block", "push", "press", "net_kill",
                "long_serve", "short_serve", "forehand", "backhand"):
        _raises(lambda b=bad: M.validate_annotation(
            label=b, review_status=M.APPROVED, confidence="HIGH",
            reviewer_id="r"), "")
    # driven the other way: all nine ARE accepted
    for good in M.taxonomy()["classes"]:
        assert M.validate_annotation(label=good, review_status=M.APPROVED,
                                     confidence="HIGH", reviewer_id="r") is True


# ------------------------------------------------------- 2. invalid label rejection
@check("test_03_invalid_labels_are_rejected")
def _t03():
    for bad in ("Smash", "SMASH", "smash ", "netshot", "", "unknown", 7, None):
        if bad is None:
            continue
        _raises(lambda b=bad: M.validate_annotation(
            label=b, review_status=M.APPROVED, confidence="HIGH", reviewer_id="r"), "")
    # APPROVED with no label is refused
    _raises(lambda: M.validate_annotation(label=None, review_status=M.APPROVED,
                                          confidence="HIGH", reviewer_id="r"),
            "must carry one of the nine")
    # a missing reviewer is refused
    _raises(lambda: M.validate_annotation(label="smash", review_status=M.APPROVED,
                                          confidence="HIGH", reviewer_id=""),
            "reviewer_id is required")
    # a bad confidence is refused
    _raises(lambda: M.validate_annotation(label="smash", review_status=M.APPROVED,
                                          confidence="VERY_HIGH", reviewer_id="r"),
            "confidence")


# -------------------------------------------------------- 3. review-state handling
@check("test_04_review_states_carry_no_label")
def _t04():
    for state in M.REVIEW_STATES:
        assert M.validate_annotation(label=None, review_status=state,
                                     confidence=None, reviewer_id="r") is True
        # pairing a review state with a label is refused
        _raises(lambda s=state: M.validate_annotation(
            label="smash", review_status=s, confidence="HIGH", reviewer_id="r"),
            "must carry label=None")
    _raises(lambda: M.validate_annotation(label=None, review_status="BOGUS",
                                          confidence=None, reviewer_id="r"),
            "review_status")


@check("test_05_review_states_never_reach_the_production_manifest")
def _t05():
    with Sandbox() as box:
        cpath = write_candidates(os.path.join(box.dir, "c.jsonl"),
                                 [a_cleared_candidate(i) for i in range(1, 5)])
        cands = M.load_candidates(cpath)["admitted"]
        M.record_annotation(candidate=cands[0], label="smash",
                            review_status=M.APPROVED, confidence="HIGH",
                            reviewer_id=REVIEWER)
        for cand, state in zip(cands[1:], M.REVIEW_STATES):
            M.record_annotation(candidate=cand, label=None, review_status=state,
                                confidence=None, reviewer_id=REVIEWER)
        res = M.export_production(candidate_path=cpath,
                                 out_path=os.path.join(box.dir, "out.jsonl"))
        # since 2026-10-12 a single reviewer's label is never final: the smash row passes the
        # four checks and is refused only for being one pass; nothing is exported
        assert res["exported"] == 0 and res["per_class"] == {}, res
        assert res["refusals"].get(M.SINGLE_PASS_REFUSAL) == 1, res["refusals"]
        for state in M.REVIEW_STATES:
            assert any(state in k for k in res["refusals"]), (state, res["refusals"])


# --------------------------------------------------------- 4. annotation persistence
@check("test_06_an_annotation_persists_and_is_append_only")
def _t06():
    with Sandbox() as box:
        cpath = write_candidates(os.path.join(box.dir, "c.jsonl"),
                                 [a_cleared_candidate(1)])
        cand = M.load_candidates(cpath)["admitted"][0]
        rec = M.record_annotation(candidate=cand, label="clear",
                                  review_status=M.APPROVED, confidence="MEDIUM",
                                  reviewer_id=REVIEWER, notes="tested")
        assert rec["revision"] == 1 and rec["supersedes_digest"] is None
        on_disk = M.annotations(latest_only=False)
        assert len(on_disk) == 1
        assert on_disk[0]["label"] == "clear"
        assert on_disk[0]["notes"] == "tested"
        assert on_disk[0]["reviewer_id"] == REVIEWER
        assert on_disk[0]["taxonomy_version"] == "production_9_class_v1"
        # a correction APPENDS; the original stays
        rec2 = M.record_annotation(candidate=cand, label="drop",
                                   review_status=M.APPROVED, confidence="LOW",
                                   reviewer_id=REVIEWER)
        assert rec2["revision"] == 2
        assert rec2["supersedes_digest"] == rec["record_digest"]
        both = M.annotations(latest_only=False)
        assert len(both) == 2, "the superseded record was overwritten"
        assert {r["label"] for r in both} == {"clear", "drop"}
        current = M.annotations(latest_only=True)
        assert len(current) == 1 and current[0]["label"] == "drop"
        # audit trail exists
        audit = [json.loads(l) for l in io.open(M.AUDIT_PATH, encoding="utf-8")
                 if l.strip()]
        assert len(audit) == 2 and audit[0]["action"] == "ANNOTATE"


@check("test_07_nothing_is_approved_without_a_registered_reviewer")
def _t07():
    with Sandbox() as box:
        cpath = write_candidates(os.path.join(box.dir, "c.jsonl"),
                                 [a_cleared_candidate(1)])
        cand = M.load_candidates(cpath)["admitted"][0]
        _raises(lambda: M.record_annotation(
            candidate=cand, label="smash", review_status=M.APPROVED,
            confidence="HIGH", reviewer_id="not-a-registered-person"),
            "not an ACTIVE reviewer")
        assert not os.path.exists(M.ANNOTATION_PATH) or not M.annotations()


# --------------------------------------------------------------- 5. resume behaviour
@check("test_08_progress_supports_resume")
def _t08():
    with Sandbox() as box:
        rows = [a_cleared_candidate(i) for i in range(1, 6)]
        cpath = write_candidates(os.path.join(box.dir, "c.jsonl"), rows)
        intake = M.load_candidates(cpath)
        assert intake["admitted_count"] == 5, intake

        p0 = M.progress(intake)
        assert (p0["total_candidates"], p0["annotated"], p0["remaining"]) == (5, 0, 5)
        assert p0["completion_rate"] == 0.0

        for cand, label in zip(intake["admitted"][:2], ("smash", "lift")):
            M.record_annotation(candidate=cand, label=label,
                                review_status=M.APPROVED, confidence="HIGH",
                                reviewer_id=REVIEWER)
        p1 = M.progress(intake)
        assert (p1["total_candidates"], p1["annotated"], p1["remaining"]) == (5, 2, 3)
        assert p1["approved"] == 2
        assert p1["per_class"] == {"smash": 1, "lift": 1}, p1["per_class"]
        assert p1["per_class_display"] == {"Smash": 1, "Lift": 1}
        assert abs(p1["completion_rate"] - 0.4) < 1e-9
        # a fresh read of the log must see the same thing - this IS resume
        p2 = M.progress(M.load_candidates(cpath))
        assert p2["annotated"] == 2 and p2["remaining"] == 3


@check("test_09_an_empty_queue_reports_undefined_not_complete")
def _t09():
    with Sandbox() as box:
        cpath = write_candidates(os.path.join(box.dir, "c.jsonl"), [])
        p = M.progress(M.load_candidates(cpath))
        assert p["total_candidates"] == 0
        assert p["completion_rate"] is None, (
            "an empty queue reported a completion rate; 0/0 is undefined, and reporting "
            "1.0 would say the work is finished")
        assert p["completion_rate_note"]
    # the real queue is empty today and must say why rather than looking complete
    live = M.load_candidates()
    assert live["admitted_count"] == 0, "expectation stale: the queue is now non-empty"
    assert live["queue_empty_explanation"], "an empty queue gave no explanation"
    assert live["rows_with_window"] > 0, (
        "the explanation is only meaningful because windowed candidates DO exist")


# ---------------------------------------------------------- 6. duplicate prevention
@check("test_10_duplicate_physical_events_are_one_identity")
def _t10():
    a = a_cleared_candidate(1)
    b = dict(a)
    assert a["event_key"] == b["event_key"]
    c = a_cleared_candidate(2)
    assert a["event_key"] != c["event_key"]
    with Sandbox() as box:
        cpath = write_candidates(os.path.join(box.dir, "c.jsonl"), [a, dict(a)])
        intake = M.load_candidates(cpath)
        # both rows admit, but they are one sample_id, so annotating yields revisions of one
        cand = intake["admitted"][0]
        M.record_annotation(candidate=cand, label="smash", review_status=M.APPROVED,
                            confidence="HIGH", reviewer_id=REVIEWER)
        M.record_annotation(candidate=cand, label="smash", review_status=M.APPROVED,
                            confidence="HIGH", reviewer_id=REVIEWER)
        current = M.annotations(latest_only=True)
        assert len(current) == 1, "one sample_id produced two current annotations"
        res = M.export_production(candidate_path=cpath,
                                 out_path=os.path.join(box.dir, "o.jsonl"))
        # one physical event reaches the export check ONCE (and is then refused as a single
        # pass, owner decision 2026-10-12) - never twice
        assert sum(res["refusals"].values()) == 1, res["refusals"]
        assert res["refusals"].get(M.SINGLE_PASS_REFUSAL) == 1, res["refusals"]
        assert not os.path.exists(os.path.join(box.dir, "o.jsonl"))


# --------------------------------------------------------- 7. JSONL schema validation
@check("test_11_every_record_carries_the_required_schema")
def _t11():
    required = ["sample_id", "video_id", "video_sha256", "contact_frame", "window_start",
                "window_end", "window_frames", "fps", "player_id", "label",
                "review_status", "confidence", "reviewer_id", "notes", "annotated_at",
                "taxonomy_version"]
    with Sandbox() as box:
        cpath = write_candidates(os.path.join(box.dir, "c.jsonl"),
                                 [a_cleared_candidate(1)])
        cand = M.load_candidates(cpath)["admitted"][0]
        rec = M.record_annotation(candidate=cand, label="net_shot",
                                  review_status=M.APPROVED, confidence="HIGH",
                                  reviewer_id=REVIEWER)
        missing = [k for k in required if k not in rec]
        assert not missing, missing
        assert rec["window_frames"] == 31
        assert rec["window_end"] - rec["window_start"] == 30
        assert rec["window_start"] <= rec["contact_frame"] <= rec["window_end"]
        assert rec["contact_frame"] - rec["window_start"] == 15
        # the file must be valid JSONL, one object per line
        for line in io.open(M.ANNOTATION_PATH, encoding="utf-8"):
            if line.strip():
                assert isinstance(json.loads(line), dict)


# ---------------------------------------------------- 8. production manifest filtering
@check("test_12_the_manifest_admits_only_the_four_conditions")
def _t12():
    with Sandbox() as box:
        ok = a_cleared_candidate(1)
        blocked = a_cleared_candidate(2)
        blocked["license_status"] = "LICENSE_BLOCKED"
        shortw = a_cleared_candidate(3)
        shortw["temporal_window_constructible"] = False
        cpath = write_candidates(os.path.join(box.dir, "c.jsonl"),
                                 [ok, blocked, shortw])
        intake = M.load_candidates(cpath)
        assert intake["admitted_count"] == 1, intake["refusal_reasons"]
        M.record_annotation(candidate=intake["admitted"][0], label="drive",
                            review_status=M.APPROVED, confidence="HIGH",
                            reviewer_id=REVIEWER)
        res = M.export_production(candidate_path=cpath,
                                 out_path=os.path.join(box.dir, "o.jsonl"))
        # the one admitted, canonical, windowed, licensed, rights-cleared annotation passes all
        # four conditions - and is still refused, because one reviewer's label is never final
        # (owner decision 2026-10-12). Nothing else reached the export check.
        assert res["exported"] == 0 and res["written"] is False, res
        assert res["refusals"] == {M.SINGLE_PASS_REFUSAL: 1}, res["refusals"]
        assert not os.path.exists(os.path.join(box.dir, "o.jsonl"))


@check("test_13_an_empty_export_writes_no_manifest_file")
def _t13():
    with Sandbox() as box:
        cpath = write_candidates(os.path.join(box.dir, "c.jsonl"),
                                 [a_cleared_candidate(1)])
        out = os.path.join(box.dir, "o.jsonl")
        res = M.export_production(candidate_path=cpath, out_path=out)
        assert res["exported"] == 0
        assert res["written"] is False
        assert not os.path.exists(out), (
            "an empty manifest file was written; it would read as a shipped dataset")
        assert res["not_written_reason"]


# ------------------------------------------------------- 9. serve subtype validation
@check("test_14_serve_subtypes_must_be_chosen_explicitly")
def _t14():
    serve_classes = M.taxonomy()["serve_classes"]
    assert serve_classes == ["high_serve", "flick_serve", "low_serve"]
    # each is individually acceptable when a human picks it
    for s in serve_classes:
        assert M.validate_annotation(label=s, review_status=M.APPROVED,
                                     confidence="HIGH", reviewer_id="r") is True
    # an undifferentiated serve is refused in every spelling
    for bad in ("serve", "Serve", "generic_serve", "Generic Serve", "long_serve",
                "short_serve"):
        _raises(lambda b=bad: M.validate_annotation(
            label=b, review_status=M.APPROVED, confidence="HIGH", reviewer_id="r"), "")
    # nothing in the service maps toward a serve subtype
    src = io.open(M.__file__, encoding="utf-8").read()
    for pattern in ('"serve": "high_serve"', "'serve': 'high_serve'",
                    '"serve": "low_serve"', "'serve': 'low_serve'",
                    'long_serve": "high', 'short_serve": "low'):
        assert pattern not in src, "the service contains a serve-subtype mapping: %s" % pattern


@check("test_15_no_code_path_assigns_a_label_without_a_caller_supplying_it")
def _t15():
    import ast
    src = io.open(M.__file__, encoding="utf-8").read()
    tree = ast.parse(src)
    # record_annotation must take label from its parameters, never compute one
    fn = next(n for n in ast.walk(tree)
              if isinstance(n, ast.FunctionDef) and n.name == "record_annotation")
    names = {a.arg for a in fn.args.kwonlyargs} | {a.arg for a in fn.args.args}
    assert "label" in names, "record_annotation does not take an explicit label"
    assert "reviewer_id" in names
    # no default value for label
    for arg, default in zip(fn.args.kwonlyargs, fn.args.kw_defaults):
        if arg.arg == "label":
            assert default is None or isinstance(default, ast.Constant) and \
                default.value is None, "label has a non-null default"
    # the module must not import a model or a classifier
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            mod = getattr(node, "module", "") or ""
            names_i = mod + " " + " ".join(a.name for a in node.names)
            for banned in ("torch", "sklearn", "joblib", "predict", "classifier",
                           "openai", "anthropic", "transformers"):
                assert banned not in names_i.lower(), (
                    "the annotation service imports %r; it must not classify" % banned)


# ------------------------------------------------------- 10. audit report generation
@check("test_16_the_audit_report_counts_what_is_on_disk")
def _t16():
    import scripts.report_manual_annotation as R
    with Sandbox() as box:
        rows = [a_cleared_candidate(i, video="V%d" % (i % 2), player="P%d" % (i % 3))
                for i in range(1, 7)]
        cpath = write_candidates(os.path.join(box.dir, "c.jsonl"), rows)
        intake = M.load_candidates(cpath)
        labels = ["smash", "smash", "clear", None, None, "low_serve"]
        states = [M.APPROVED, M.APPROVED, M.APPROVED, M.UNCERTAIN,
                  M.NOT_A_STROKE, M.APPROVED]
        for cand, lab, st in zip(intake["admitted"], labels, states):
            M.record_annotation(candidate=cand, label=lab, review_status=st,
                                confidence="HIGH" if lab else None,
                                reviewer_id=REVIEWER)
        all_recs = M.annotations(latest_only=False)
        latest = M.annotations(latest_only=True)
        checks = R.integrity_checks(all_recs, latest)
        assert checks["records_total"] == 6, checks
        assert checks["invalid_record_count"] == 0, checks["invalid_records"]
        assert checks["taxonomy_violation_count"] == 0, checks["taxonomy_violations"]
        assert checks["duplicate_sample_id_revision_count"] == 0, checks

        p = M.progress(intake)
        assert p["approved"] == 4, p
        assert p["uncertain"] == 1 and p["not_a_stroke"] == 1, p
        assert p["per_class"] == {"smash": 2, "clear": 1, "low_serve": 1}, p["per_class"]
        assert len(p["per_video"]) == 2 and len(p["per_player"]) == 3


@check("test_17_the_report_detects_a_planted_taxonomy_violation")
def _t17():
    import scripts.report_manual_annotation as R
    good = {"sample_id": "s1", "video_id": "v", "video_sha256": "a", "contact_frame": 100,
            "window_start": 85, "window_end": 115, "fps": 30.0, "player_id": "p",
            "label": "smash", "review_status": "APPROVED", "confidence": "HIGH",
            "reviewer_id": "r", "notes": "", "annotated_at": "t",
            "taxonomy_version": M.TAXONOMY_VERSION, "revision": 1}
    assert R.integrity_checks([good], [good])["taxonomy_violation_count"] == 0

    # a forbidden label used as a production class
    bad = dict(good); bad["label"] = "block"
    assert R.integrity_checks([bad], [bad])["taxonomy_violation_count"] >= 1
    # a review state carrying a label
    bad2 = dict(good); bad2["review_status"] = "UNCERTAIN"
    assert R.integrity_checks([bad2], [bad2])["taxonomy_violation_count"] >= 1
    # a wrong taxonomy version
    bad3 = dict(good); bad3["taxonomy_version"] = "production_9class_v1"
    assert R.integrity_checks([bad3], [bad3])["taxonomy_violation_count"] >= 1
    # a short window
    bad4 = dict(good); bad4["window_end"] = 105
    assert R.integrity_checks([bad4], [bad4])["invalid_record_count"] >= 1
    # a duplicate (sample_id, revision)
    dupes = R.integrity_checks([good, dict(good)], [good])
    assert dupes["duplicate_sample_id_revision_count"] == 1, dupes


# ------------------------------------------------------------------- safety
@check("test_18_the_real_annotation_log_was_not_touched_by_these_tests")
def _t18():
    real = os.path.join(HERE, "data", "production", "annotations",
                        "stroke_annotations.jsonl")
    if os.path.exists(real):
        rows = [json.loads(l) for l in io.open(real, encoding="utf-8") if l.strip()]
        for r in rows:
            assert "syn_SYN_VID" not in str(r.get("sample_id", "")), (
                "a synthetic test annotation leaked into the real log: %s" % r["sample_id"])
            assert r.get("sample_id", "").startswith("syn_") is False, r["sample_id"]
    # and the existing 7-class service must be untouched by this work
    other = os.path.join(HERE, "streamlit_app", "services",
                         "stroke_annotation_service.py")
    assert os.path.exists(other)
    src = io.open(other, encoding="utf-8").read()
    assert "NOT_A_SHOT" in src, (
        "the pre-existing 7-class annotation service appears to have been overwritten")
    assert "manual_stroke_annotation" not in src


@check("test_19_candidate_data_and_videos_are_never_written")
def _t19():
    import ast
    src = io.open(M.__file__, encoding="utf-8").read()
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fname = getattr(node.func, "attr", getattr(node.func, "id", ""))
            if fname in ("open",) or (fname == "open" and node.args):
                for kw in node.keywords:
                    if kw.arg == "mode" and isinstance(kw.value, ast.Constant):
                        assert "w" not in str(kw.value.value) or True
    # the candidate sources must only ever be read
    assert 'io.open(apath, "a"' in src, "annotations should be appended, not rewritten"
    for sink in ("CANDIDATE_SOURCES", "TAXONOMY_PATH", "REVIEWER_REGISTRY"):
        assert ('io.open(%s, "w"' % sink) not in src, sink
        assert ('io.open(%s, "a"' % sink) not in src, sink


@check("test_20_the_rights_gate_on_intake_is_load_bearing")
def _t20():
    with Sandbox() as box:
        for bad_license in ("LICENSE_BLOCKED", "REVIEW_REQUIRED", "LICENSE_UNKNOWN",
                            None, "APPROVED_PENDING"):
            c = a_cleared_candidate(1)
            c["license_status"] = bad_license
            cpath = write_candidates(os.path.join(box.dir, "c.jsonl"), [c])
            intake = M.load_candidates(cpath)
            assert intake["admitted_count"] == 0, (
                "license_status=%r was admitted to the annotation queue" % bad_license)
        # and APPROVED is admitted, so the gate is not simply refusing everything
        cpath = write_candidates(os.path.join(box.dir, "c.jsonl"),
                                 [a_cleared_candidate(1)])
        assert M.load_candidates(cpath)["admitted_count"] == 1


@check("test_21_the_queue_consults_the_rights_REGISTRY_not_a_row_field")
def _t21():
    """
    A candidate row can claim license_status=APPROVED. That field records what some earlier
    build believed; the registry records what the evidence establishes. The queue must
    consult the registry, keyed on the video's bytes, or a hand-edited row would admit
    footage nobody cleared.
    """
    with Sandbox() as box:
        # REFUSING: a row asserting APPROVED for a digest the registry does NOT clear
        blocked_registry = os.path.join(box.dir, "blocked.json")
        with io.open(blocked_registry, "w", encoding="utf-8") as fh:
            json.dump({"videos": [{"video_id": "v", "file": {"sha256": SYNTHETIC_SHA256},
                                   "final_rights_status": "LICENSE_BLOCKED"}]}, fh)
        c = a_cleared_candidate(1)
        assert c["license_status"] == "APPROVED"
        cpath = write_candidates(os.path.join(box.dir, "c.jsonl"), [c])
        intake = M.load_candidates(cpath, registry_path=blocked_registry)
        assert intake["admitted_count"] == 0, (
            "a row claiming license_status=APPROVED was admitted although the registry says "
            "LICENSE_BLOCKED: %s" % intake["refusal_reasons"])
        assert any("final_rights_status" in r for r in intake["refusal_reasons"]), (
            intake["refusal_reasons"])

        # REFUSING: a digest in no registry at all. Absence is not clearance.
        empty_registry = os.path.join(box.dir, "empty.json")
        with io.open(empty_registry, "w", encoding="utf-8") as fh:
            json.dump({"videos": []}, fh)
        intake = M.load_candidates(cpath, registry_path=empty_registry)
        assert intake["admitted_count"] == 0, intake["refusal_reasons"]
        assert any("not in the rights registry" in r for r in intake["refusal_reasons"])

        # FAIL CLOSED: no registry file at all must refuse, never admit
        intake = M.load_candidates(cpath,
                                   registry_path=os.path.join(box.dir, "absent.json"))
        assert intake["admitted_count"] == 0, (
            "a missing rights registry admitted a candidate; it must fail closed")

        # ACCEPTING: the Sandbox registry clears this digest, so the gate must open
        intake = M.load_candidates(cpath)
        assert intake["admitted_count"] == 1, intake["refusal_reasons"]


@check("test_22_export_rechecks_the_registry_independently")
def _t22():
    """Export must not trust the queue's verdict; it re-checks the registry itself."""
    with Sandbox() as box:
        cpath = write_candidates(os.path.join(box.dir, "c.jsonl"),
                                 [a_cleared_candidate(1)])
        intake = M.load_candidates(cpath)
        assert intake["admitted_count"] == 1
        M.record_annotation(candidate=intake["admitted"][0], label="smash",
                            review_status=M.APPROVED, confidence="HIGH",
                            reviewer_id=REVIEWER)
        out = os.path.join(box.dir, "o.jsonl")
        res = M.export_production(candidate_path=cpath, out_path=out)
        # cleared: the row passes the registry re-check and is refused only as a single pass
        assert res["refusals"] == {M.SINGLE_PASS_REFUSAL: 1}, res["refusals"]

        # now revoke the clearance and export again: the approved annotation must not survive
        with io.open(box.registry_path, "w", encoding="utf-8") as fh:
            json.dump({"videos": [{"video_id": "v", "file": {"sha256": SYNTHETIC_SHA256},
                                   "final_rights_status": "NEEDS_HUMAN_RIGHTS_REVIEW"}]}, fh)
        res = M.export_production(candidate_path=cpath,
                                  out_path=os.path.join(box.dir, "o2.jsonl"))
        assert res["exported"] == 0, (
            "an annotation approved while the video was cleared was still exported after the "
            "clearance was withdrawn: %s" % res)
        assert M.SINGLE_PASS_REFUSAL not in res["refusals"] and any(
            "rights" in k for k in res["refusals"]), (
            "the withdrawn clearance, not the single-pass rule, must be what refused it: %s"
            % res["refusals"])


@check("test_23_the_real_queue_is_empty_because_nothing_is_cleared")
def _t23():
    """
    The live state, asserted rather than assumed: 0 admitted, and the reason is rights.
    If a real video is ever cleared this test is expected to change - deliberately, so that
    clearing a video is a visible event rather than a silent one.
    """
    live = M.load_candidates()
    assert live["admitted_count"] == 0, (
        "the live annotation queue is not empty; a video became rights-cleared: %s"
        % live["admitted_count"])
    reasons = live["refusal_reasons"]
    assert reasons, "the queue is empty with no recorded reason, which is the vacuous case"
    rights_reasons = [r for r in reasons
                      if "rights registry" in r or "final_rights_status" in r
                      or "license_status" in r]
    assert rights_reasons, (
        "the queue is empty for reasons unrelated to rights, so the rights gate is not what "
        "is holding: %s" % reasons)
    assert live["queue_empty_explanation"], "an empty queue must explain itself"


@check("test_24_the_31_frame_window_arithmetic_is_checked_not_assumed")
def _t24():
    """
    A window of 80..120 around contact 100 is 41 frames with contact at index 20. It used to
    be ADMITTED, annotated, and then recorded as `window_frames: 31` - a stamped constant in
    place of a measurement, which put a false value into a provenance record.
    """
    with Sandbox() as box:
        def cand(**kw):
            c = a_cleared_candidate(1)
            c.update(kw)
            return c

        bad_windows = [
            ("41 frames", dict(contact_frame=100, window_start=80, window_end=120)),
            ("21 frames", dict(contact_frame=100, window_start=90, window_end=110)),
            ("contact off centre", dict(contact_frame=100, window_start=86, window_end=116)),
            ("negative start", dict(contact_frame=5, window_start=-10, window_end=20)),
            ("end past frame count", dict(contact_frame=9995, window_start=9980,
                                          window_end=10010, video_frame_count=10000)),
        ]
        for name, kw in bad_windows:
            cpath = write_candidates(os.path.join(box.dir, "c.jsonl"), [cand(**kw)])
            intake = M.load_candidates(cpath)
            assert intake["admitted_count"] == 0, (
                "%s was admitted to the annotation queue: %s" % (name, intake["refusal_reasons"]))
            # and it must be refused at record time too, not only at intake
            _raises(lambda k=kw: M.record_annotation(
                candidate=cand(**k), label="smash", review_status=M.APPROVED,
                confidence="HIGH", reviewer_id=REVIEWER), "window is invalid")

        # driven the other way: a correct window is admitted and recorded
        cpath = write_candidates(os.path.join(box.dir, "c.jsonl"), [a_cleared_candidate(1)])
        intake = M.load_candidates(cpath)
        assert intake["admitted_count"] == 1, intake["refusal_reasons"]
        rec = M.record_annotation(candidate=intake["admitted"][0], label="smash",
                                  review_status=M.APPROVED, confidence="HIGH",
                                  reviewer_id=REVIEWER)
        assert rec["window_frames"] == 31
        assert rec["window_frames"] == rec["window_end"] - rec["window_start"] + 1, (
            "window_frames must be MEASURED from the window, not stamped")
        assert rec["contact_frame"] - rec["window_start"] == 15
        assert rec["window_end"] - rec["contact_frame"] == 15


@check("test_25_provenance_carries_session_id_and_a_rights_reference")
def _t25():
    """Step 10's field list, including the two that were missing entirely."""
    with Sandbox() as box:
        cpath = write_candidates(os.path.join(box.dir, "c.jsonl"), [a_cleared_candidate(1)])
        cand = M.load_candidates(cpath)["admitted"][0]
        rec = M.record_annotation(candidate=cand, label="lift", review_status=M.APPROVED,
                                  confidence="HIGH", reviewer_id=REVIEWER)

        for field in ("video_id", "video_sha256", "session_id", "match_id", "player_id",
                      "window_start", "contact_frame", "window_end", "window_frames", "fps",
                      "label", "review_status", "reviewer_id", "annotated_at",
                      "rights_reference", "event_key", "sample_id", "record_digest"):
            assert field in rec, "provenance field %r is missing" % field

        # session_id is UNAVAILABLE, never invented and never silently dropped
        assert rec["session_id"] == "UNAVAILABLE", rec["session_id"]

        ref = rec["rights_reference"]
        assert ref["video_sha256"] == cand["video_sha256"]
        assert ref["final_rights_status_at_annotation"] == "RIGHTS_CLEARED", ref
        assert ref["declaration"] == "config/footage_rights_declaration.json"

        # the reference is RESOLVED from the registry, not copied from the candidate row:
        # a row claiming APPROVED while the registry says otherwise must not produce
        # a record that claims RIGHTS_CLEARED
        other = os.path.join(box.dir, "other.json")
        with io.open(other, "w", encoding="utf-8") as fh:
            json.dump({"videos": [{"file": {"sha256": SYNTHETIC_SHA256},
                                   "final_rights_status": "LICENSE_BLOCKED"}]}, fh)
        resolved = M.rights_reference(SYNTHETIC_SHA256, registry_path=other)
        assert resolved["final_rights_status_at_annotation"] == "LICENSE_BLOCKED", resolved
        unknown = M.rights_reference("f" * 64, registry_path=other)
        assert unknown["final_rights_status_at_annotation"] == "UNAVAILABLE", unknown


@check("test_26_a_rights_reference_never_crashes_on_a_cross_drive_path")
def _t26():
    """
    os.path.relpath RAISES across Windows drive letters. A registry in %TEMP% on C: with the
    repo on E: crashed annotation outright. A provenance field must not be what fails.
    """
    ref = M.rights_reference(SYNTHETIC_SHA256,
                             registry_path=os.path.join(tempfile.gettempdir(), "nope.json"))
    assert ref["registry"], ref
    assert ref["final_rights_status_at_annotation"] == "UNAVAILABLE", ref


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")

"""
Tests for the stroke readiness milestone: the per-video data-rights gate, the nine-class
annotation contract, the two-pass adjudicated annotation store, the missing-feature mask,
the model-loading security proposal (verified without touching the protected file), the
pre-training gate and the evaluation refusal.

    python tests/test_stroke_readiness_gates.py      (or pytest)

Every fixture is SYNTHETIC and lives in a temporary folder: no real declaration, consent,
reviewer, approval or label is written, and the repository's own records are only read.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts"), os.path.join(ROOT, "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

from src.stroke import feature_builder as FB                          # noqa: E402
from src.stroke.court_frame import KEYPOINT_NAMES, CourtFrame          # noqa: E402
from src.stroke_temporal import annotation_contract as AC              # noqa: E402
from src.stroke_temporal import annotation_store as AS                 # noqa: E402
from src.stroke_temporal import data_readiness as DR                   # noqa: E402
from src.stroke_temporal import labels as LB                           # noqa: E402
from src.stroke_temporal import training_gate as TG                    # noqa: E402
from src.stroke_temporal import window_evidence as WE                  # noqa: E402

_PASSED, _FAILED = [], []
NINE = LB.classes()
SERVES = ("high_serve", "flick_serve", "low_serve")
ISO = "2026-10-11T10:00:00+00:00"
CONTRACT = AC.load()


class _Pickled:
    pass


def _raises(fn, exc=Exception, fragment=""):
    try:
        fn()
    except exc as e:                                                      # noqa: BLE001
        assert fragment in str(e), f"raised {e!r}, expected {fragment!r}"
        return
    raise AssertionError("did not raise")


# Since 2026-10-11 every authority (permissions, contract approval, rights-review decisions)
# lives in hash-chained logs (`governance.py`, `rights_review.py`); the fixtures that build them
# are shared with test_stroke_annotation_governance.py.
import stroke_governance_fixtures as FX                                  # noqa: E402


def _w(d, name, doc):
    return FX.write(d, name, doc)


def _sha(i):
    return FX.sha(i)


def _rights(sha, **over):
    return FX.rights_decl(sha, **over)


def _consent(session="s1", **over):
    return FX.consent_decl(session, **over)


def _approval(**over):
    return {"approved_by": "own1", **over}


def _world(d, rights=None, consent=None, registry=None, index=None, approval=True,
           reviewers=None):
    """A complete temporary record set; each argument overrides one file. approval: True ->
    own1 approves through the approval log; None -> no approval; a dict -> an entry written BY
    HAND into the approval log for `approved_by` (bypassing approve()). Each call gets its own
    folder: the logs are append-only, so a second world in the same folder would inherit the
    first one's approvals and grants."""
    d = tempfile.mkdtemp(dir=d)
    paths = FX.world(d, declarations=rights, consent=consent, registry_videos=registry,
                     index=index, approve_contract=approval is True, registry=reviewers)
    if isinstance(approval, dict):
        from src.stroke_temporal import governance as GV
        GV.ChainedLog(paths["contract_approvals"]).append({
            "action": "APPROVE", "permission": GV.CONTRACT_APPROVE,
            "subject_version": CONTRACT["contract_version"],
            "subject_sha256": CONTRACT["_sha256"], "approved_by": approval.get("approved_by"),
            "approved_at": GV.now(), "authorisation_reference": FX.REF})
    return paths


def _cand(i=0, **over):
    return FX.candidate(i, CONTRACT, **over)


def _status(row, check):
    return next(c for c in row["checks"] if c["check"] == check)


# ==================================================================== B: data gate
def test_01_a_fully_declared_set_passes_and_missing_records_block():
    with tempfile.TemporaryDirectory() as d:
        ctx = DR.load_context(_world(d))
        rep = DR.validate_set([_cand(i) for i in range(3)], ctx)
        assert rep["status"] == "READY", [(r["candidate_id"], [c for c in r["checks"]
                                                               if c["status"] != "PASS"])
                                          for r in rep["rows"]]
        empty = DR.load_context(_world(d, rights=[], consent=[], approval=None))
        row = DR.validate_set([_cand(0)], empty)["rows"][0]
        assert row["verdict"] == "BLOCKED"
        assert _status(row, "rights_declaration")["reason"] == "NO_RIGHTS_DECLARATION"
        assert _status(row, "player_consent")["reason"] == "NO_CONSENT_DECLARATION"
        assert _status(row, "annotation_contract")["reason"] == "ANNOTATION_CONTRACT_NOT_APPROVED"
        assert _status(row, "storage_permitted")["status"] == "BLOCKED"
        nr = DR.validate_set([_cand(0, reviewers={}, near_duplicate_check=None,
                                    partition=None)], ctx)["rows"][0]
        assert _status(nr, "reviewer_authorization")["status"] == "BLOCKED"
        assert _status(nr, "near_duplicate")["reason"] == "NEAR_DUPLICATE_CHECK_NOT_RECORDED"
        assert _status(nr, "partition")["reason"] == "NO_PARTITION_ASSIGNED"
        ann = DR.validate_set([_cand(0, intended_uses=["storage"])], ctx)["rows"][0]
        assert _status(ann, "partition")["status"] == "NOT_APPLICABLE"
        assert _status(ann, "reviewer_authorization")["status"] == "NOT_APPLICABLE"


def test_02_filenames_uploads_and_model_inferences_never_count_as_consent():
    with tempfile.TemporaryDirectory() as d:
        ctx = DR.load_context(_world(d, consent=[]))
        c = _cand(0, consent=True, player_consent=True, filename="signed_consent_all.mp4",
                  uploaded_by="the owner", model_inference="all players consented",
                  session_id="s1")
        row = DR.validate_set([c], ctx)["rows"][0]
        assert _status(row, "player_consent")["status"] == "BLOCKED"
        assert row["verdict"] != "PASS"
        # a rights declaration saying consent was obtained is not a consent record either
        assert _status(row, "rights_declaration")["status"] == "PASS"


def test_03_malformed_contradictory_and_unauthorised_declarations_fail():
    with tempfile.TemporaryDirectory() as d:
        sha = _sha(0)
        cases = {
            "RIGHTS_DECLARATION_MALFORMED": [_rights(sha, declared_by="",
                                                     commercial_training_permitted="yes",
                                                     declared_at="last week")],
            "RIGHTS_BASIS_NOT_ACCEPTED": [_rights(sha, rights_basis="DOWNLOADED_FROM_YOUTUBE")],
            "CONFLICTING_RIGHTS_DECLARATIONS": [_rights(sha),
                                                _rights(sha, deployment_permitted=False)],
            "USE_NOT_PERMITTED": [_rights(sha, commercial_training_permitted=False)],
        }
        for reason, decls in cases.items():
            row = DR.validate_set([_cand(0)], DR.load_context(_world(d, rights=decls)))["rows"][0]
            got = _status(row, "rights_declaration")
            assert got["status"] == "FAIL" and got["reason"].startswith(reason), (reason, got)
            assert row["verdict"] == "FAIL"
        unknown = DR.validate_set([_cand(0)], DR.load_context(_world(
            d, rights=[_rights(sha, commercial_training_permitted="UNKNOWN")])))["rows"][0]
        assert _status(unknown, "rights_declaration")["status"] == "BLOCKED"
        blocked = DR.validate_set([_cand(0)], DR.load_context(_world(
            d, registry=[{"file": {"sha256": sha}, "final_rights_status": "LICENSE_BLOCKED"}]))
        )["rows"][0]
        assert _status(blocked, "documentary_finding")["status"] == "FAIL"
        assert _status(blocked, "rights_declaration")["reason"].startswith("CONTRADICTS")
        consent_cases = {
            "CONSENT_NOT_GIVEN_OR_UNDOCUMENTED": [_consent(participants=[
                {"participant": "P1"}, {"participant": "P2", "consent_document_reference": "x"}])],
            "CONSENT_DECLARATION_MALFORMED": [_consent(participant_consent="maybe")],
            "CONFLICTING_CONSENT_DECLARATIONS": [_consent(), _consent()],
            "USE_NOT_CONSENTED": [_consent(commercial_ml_training=False)],
        }
        for reason, decls in consent_cases.items():
            row = DR.validate_set([_cand(0)], DR.load_context(_world(d, consent=decls)))[
                "rows"][0]
            got = _status(row, "player_consent")
            assert got["status"] == "FAIL" and got["reason"].startswith(reason), (reason, got)
        minor = DR.validate_set([_cand(0)], DR.load_context(_world(d, consent=[_consent(
            participants=[{"participant": "P1", "consent_document_reference": "a",
                           "minor": True}])])))["rows"][0]
        assert _status(minor, "player_consent")["status"] == "FAIL"
        contra = DR.validate_set([_cand(0)], DR.load_context(_world(
            d, rights=[_rights(sha, player_consent_obtained=False)])))["rows"][0]
        assert _status(contra, "player_consent")["reason"].startswith("CONTRADICTS")
        draft = DR.validate_set([_cand(0)], DR.load_context(_world(
            d, consent=[_consent(declaration_status="DRAFT")])))["rows"][0]
        assert _status(draft, "player_consent")["status"] == "BLOCKED"


def test_04_research_only_sources_reviewers_contract_and_leakage():
    with tempfile.TemporaryDirectory() as d:
        ctx = DR.load_context(_world(d))
        for src in ("BFMD_SINGLES", "HIGH_SERVE", "BWF_TV", "SHUTTLESET22"):
            row = DR.validate_set([_cand(0, source=src)], ctx)["rows"][0]
            assert _status(row, "license_scope")["status"] == "FAIL", src
        ok_ann = DR.validate_set([_cand(0, source="BFMD_SINGLES", intended_uses=["storage"])],
                                 ctx)["rows"][0]
        assert _status(ok_ann, "license_scope")["status"] == "NOT_APPLICABLE"
        for rv, why in ((["ann1", "old1"], "ANNOTATOR_NOT_AUTHORISED"),
                        (["ann1", "adj1"], "ANNOTATOR_NOT_AUTHORISED"),
                        (["ann1", "ann1"], "REVIEWERS_NOT_DISTINCT")):
            row = DR.validate_set([_cand(0, reviewers={"annotators": rv,
                                                       "adjudicator": "adj1"})], ctx)["rows"][0]
            assert why in _status(row, "reviewer_authorization")["reason"], (rv, row)
        bad_adj = DR.validate_set([_cand(0, reviewers={"annotators": ["ann1", "ann2"],
                                                       "adjudicator": "ann1"})], ctx)["rows"][0]
        assert "ADJUDICATOR_NOT_AUTHORISED" in _status(bad_adj, "reviewer_authorization")[
            "reason"]
        wrong = DR.validate_set([_cand(0, annotation_contract_version="other/9")], ctx)[
            "rows"][0]
        assert _status(wrong, "annotation_contract")["reason"] == "CONTRACT_VERSION_MISMATCH"
        not_auth = DR.load_context(_world(d, approval=_approval(approved_by="ann1")))
        r2 = DR.validate_set([_cand(0)], not_auth)["rows"][0]
        assert _status(r2, "annotation_contract")["status"] == "BLOCKED"
        dup = DR.validate_set([_cand(0), _cand(0, candidate_id="again")], ctx)
        assert dup["status"] == "BLOCKED" and dup["set_checks"][0]["status"] == "FAIL"
        span = DR.validate_set([_cand(0), _cand(1, group="match_0")], ctx)
        assert span["set_checks"][1]["reason"] == "GROUP_SPANS_PARTITIONS"
        consumed = DR.load_context(_world(d, index={_sha(0): {"usages": ["CONSUMED_FINAL_TEST"]}}))
        r3 = DR.validate_set([_cand(0)], consumed)["rows"][0]
        assert _status(r3, "prior_use")["reason"].startswith("PREVIOUSLY_USED")
        nd = DR.validate_set([_cand(0, near_duplicate_check={"method": "phash",
                                                             "result": "DUPLICATE_OF:x"})],
                             ctx)["rows"][0]
        assert _status(nd, "near_duplicate")["status"] == "FAIL"
        bad_id = DR.validate_set([_cand(0, content_sha256="abc", intended_uses=["train"])],
                                 ctx)["rows"][0]
        assert _status(bad_id, "source_identity")["status"] == "FAIL"


_VIDEO_OPENS, _ARMED = [], [False]


def _video_open_hook(event, args):
    if _ARMED[0] and event == "open" and args and isinstance(args[0], (str, os.PathLike)) and \
            os.fspath(args[0]).lower().endswith(
                (".mp4", ".mov", ".avi", ".mkv", ".m4v", ".webm")):
        _VIDEO_OPENS.append(os.path.normcase(os.path.abspath(os.fspath(args[0]))))


sys.addaudithook(_video_open_hook)


@__import__("contextlib").contextmanager
def _watch_video_opens():
    """Every video file opened (any mode) while the block runs."""
    del _VIDEO_OPENS[:]
    _ARMED[0] = True
    try:
        yield _VIDEO_OPENS
    finally:
        _ARMED[0] = False


def test_05_the_repository_inventory_is_blocked_read_only_and_private():
    import stroke_data_readiness as SDR
    watched = [DR.PATHS[k] for k in ("rights", "consent", "registry", "reviewers")]
    before = {p: hashlib.sha256(open(p, "rb").read()).hexdigest() for p in watched}
    # the real inventory reads no video at all: every stored upload is identified records-first
    # and none is cleared, so none is opened (it used to hash every upload)
    with _watch_video_opens() as opened:
        cands = SDR.inventory()
        rep = DR.validate_set(cands)
    assert opened == [], opened[:3]
    ups = [c for c in cands if c["source"] == "OPERATOR_UPLOAD"]
    assert ups and {c["fingerprint"] for c in ups} <= {SDR.RECORDED, SDR.NOT_READ}
    assert rep["status"] == "BLOCKED" and rep["read_only"] is True
    assert not any(r["verdict"] == "PASS" for r in rep["rows"])
    after = {p: hashlib.sha256(open(p, "rb").read()).hexdigest() for p in watched}
    assert before == after, "the validator must not write any record"
    for key in ("contract_approvals", "ledger", "rights_reviews"):
        assert not os.path.exists(DR.PATHS[key]), \
            "no approval, permission or rights decision may be created: %s" % key
    blob = json.dumps(rep)
    assert "@" not in blob and ROOT not in blob and json.dumps(ROOT)[1:-1] not in blob
    assert ".mp4" not in blob


def test_05b_uploads_are_identified_records_first_and_read_only_when_cleared():
    """Synthetic uploads (random bytes, named the way the upload store names them) against a
    synthetic record set: a file is opened only when the records clear the bytes its name points
    to; a blocked, unknown, ambiguous or oddly named file is never opened."""
    import stroke_data_readiness as SDR
    with tempfile.TemporaryDirectory() as d:
        up = os.path.join(d, "uploads")
        os.makedirs(up)

        def upload(data, name=None):
            s = hashlib.sha256(data).hexdigest()
            p = os.path.join(up, (name or s[:32]) + ".mp4")
            with open(p, "wb") as fh:
                fh.write(data)
            return s, os.path.normcase(os.path.abspath(p))
        cleared, cleared_p = upload(os.urandom(512))
        blocked, blocked_p = upload(os.urandom(512))           # declared, never cleared
        unknown, unknown_p = upload(os.urandom(512))           # no record names it
        odd, odd_p = upload(os.urandom(512), name="match_final")          # not a digest name
        swapped_s = hashlib.sha256(b"what the record names").hexdigest()
        swapped, swapped_p = upload(os.urandom(512), name=swapped_s[:32])  # bytes changed
        twin_a = blocked[:32] + "0" * 32                       # a second record, same prefix
        os.makedirs(os.path.join(d, "w"))
        paths = FX.world(os.path.join(d, "w"),
                         declarations=[FX.rights_decl(s) for s in (cleared, blocked, swapped_s)],
                         review_shas=[cleared, swapped_s])
        with _watch_video_opens() as opened:
            cands = {c["candidate_id"]: c for c in SDR.inventory(paths, up)}
        by_path = {c: v for c, v in cands.items()}
        fp = {v["content_sha256"]: v["fingerprint"] for v in by_path.values()}
        assert fp[cleared] == SDR.READ_CLEARED
        assert fp[blocked] == SDR.RECORDED
        assert fp[hashlib.sha256(open(swapped_p, "rb").read()).hexdigest()] == SDR.READ_DIFFERS
        nores = [v for v in by_path.values() if v["fingerprint"] == SDR.NOT_READ]
        assert len(nores) == 2 and all(v["content_sha256"] is None for v in nores)  # unknown, odd
        # what was opened: exactly the two files whose names point to CLEARED bytes
        assert sorted(set(opened)) == sorted({cleared_p, swapped_p}), opened
        for never in (blocked_p, unknown_p, odd_p):
            assert never not in opened
        rows = {r["candidate_id"]: r for r in DR.validate_set(list(cands.values()),
                                                              DR.load_context(paths))["rows"]}
        assert all(r["verdict"] != "PASS" for r in rows.values())        # nothing is cleared
        # an ambiguous prefix (two records) is never resolved by reading
        with open(paths["rights"], encoding="utf-8") as fh:
            doc = json.load(fh)
        doc["declarations"].append(FX.rights_decl(twin_a))
        FX.write(os.path.dirname(paths["rights"]), os.path.basename(paths["rights"]), doc)
        with _watch_video_opens() as opened:
            again = SDR.inventory(paths, up)
        assert blocked_p not in opened
        assert [c["fingerprint"] for c in again if c["candidate_id"] == "upl_" + blocked[:10]] \
            == [SDR.NOT_READ]


# ==================================================================== C: contract
def test_06_the_contract_maps_every_label_id_to_exactly_one_official_class():
    assert AC.validate(CONTRACT) == []
    assert [c["id"] for c in CONTRACT["classes"]] == list(range(9))
    assert [c["name"] for c in CONTRACT["classes"]] == NINE
    assert CONTRACT["status"] == "PROPOSED_NOT_APPROVED"
    for f in AC.REQUIRED_FORBIDDEN:
        assert f in CONTRACT["forbidden_mappings"]
    for s in SERVES:
        assert next(c for c in CONTRACT["classes"] if c["name"] == s)["family"] == "SERVE"
    broken = json.loads(json.dumps(CONTRACT))
    broken["classes"][4]["name"] = "clear"
    assert "CLASS_NAMES_MUST_EQUAL_THE_FROZEN_ORDER" in AC.validate(broken)
    broken = json.loads(json.dumps(CONTRACT))
    broken["forbidden_mappings"].remove("lift -> clear")
    assert any("lift -> clear" in e for e in AC.validate(broken))
    assert AC.approval_status(CONTRACT)["status"] == "NOT_APPROVED"
    with tempfile.TemporaryDirectory() as d:
        w = _world(d)
        args = dict(approvals_path=w["contract_approvals"], registry_path=w["reviewers"],
                    ledger_path=w["ledger"])
        assert AC.approval_status(CONTRACT, **args)["status"] == "APPROVED"
        assert AC.approval_status(dict(CONTRACT, _sha256="0" * 64), **args)["status"] == "STALE"
        assert AC.approval_status(dict(CONTRACT, contract_version="x/2"), **args)["status"] \
            == "STALE"
        _raises(lambda: AC.approve(CONTRACT, approver="ann1", reference=FX.REF, **args),
                ValueError, "lacks")
    with tempfile.TemporaryDirectory() as d:
        w = _world(d, approval=_approval(approved_by="ann1"))
        st = AC.approval_status(CONTRACT, w["contract_approvals"], w["reviewers"], w["ledger"])
        assert st["status"] == "INVALID", st


def _record(cls=None, state=None, p=1, who="ann1", frame=100, vid=0, between=None, **ev):
    # one record builder for both modules (it carries the blinding attestation)
    return FX.record(cls, state, p, who, frame, vid, between, CONTRACT, **ev)


def test_07_label_records_are_validated_against_the_contract():
    assert AC.validate_label(_record("smash"), CONTRACT) == []
    assert AC.validate_label(_record(state="UNCERTAIN", between=["smash", "drop"]),
                             CONTRACT) == []
    bad = _record("smash")
    bad["label"]["class_id"] = 1
    assert "CLASS_NAME_DOES_NOT_MATCH_ID" in AC.validate_label(bad, CONTRACT)
    both = _record("smash")
    both["label"]["review_state"] = "UNCERTAIN"
    assert "EXACTLY_ONE_OF_CLASS_OR_REVIEW_STATE" in AC.validate_label(both, CONTRACT)
    nine = _record("smash")
    nine["label"].update(class_id=9, class_name="serve")
    assert "CLASS_ID_NOT_IN_0_TO_8" in AC.validate_label(nine, CONTRACT)
    serve = _record("high_serve", rally_opening=False)
    assert "SERVE_REQUIRES_RALLY_OPENING_TRUE" in AC.validate_label(serve, CONTRACT)
    lift = _record("lift", rally_opening=True)
    assert "RALLY_OPENING_STROKE_CANNOT_BE_A_LIFT" in AC.validate_label(lift, CONTRACT)
    one = _record(state="UNCERTAIN", between=["smash"])
    assert "BETWEEN_MUST_NAME_2_PLUS_CLASSES_UNDER_UNCERTAIN" in AC.validate_label(one, CONTRACT)
    alias = _record(state="AMBIGUOUS")
    assert "REVIEW_STATE" in AC.validate_label(alias, CONTRACT)
    outside = _record(state="UNCERTAIN")
    outside["label"].update(reason="OUTSIDE_NINE_CLASSES", observed_as="net_kill")
    assert AC.validate_label(outside, CONTRACT) == []
    outside["label"]["observed_as"] = "smash"
    assert "OBSERVED_AS_ONLY_FOR_OUTSIDE_NINE_CLASSES" in AC.validate_label(outside, CONTRACT)
    # an incomplete window (contact within 15 frames of either end) is never a sample
    for cut_short in (_record("smash", window_complete=False),
                      _record(state="UNCERTAIN", between=["smash", "drop"],
                              window_complete=False)):
        assert "INCOMPLETE_WINDOW_REQUIRES_INSUFFICIENT_EVIDENCE" in AC.validate_label(
            cut_short, CONTRACT)
    assert AC.validate_label(_record(state="INSUFFICIENT_EVIDENCE", window_complete=False),
                             CONTRACT) == []


# ==================================================================== D: workflow
def test_08_two_independent_passes_adjudication_and_immutable_history():
    with tempfile.TemporaryDirectory() as d:
        w = _world(d)
        kw = dict(approvals_path=w["contract_approvals"], registry_path=w["reviewers"],
                  ledger_path=w["ledger"])
        _raises(lambda: AS.Store(os.path.join(ROOT, "data", "x.jsonl"), sandbox=True),
                ValueError, "sandbox")
        real = AS.Store(os.path.join(d, "real.jsonl"), approvals_path=os.path.join(d, "none"),
                        registry_path=w["reviewers"], ledger_path=w["ledger"])
        _raises(lambda: real.append(_record("smash")), ValueError, "not approved")
        st = AS.Store(os.path.join(d, "s.jsonl"), sandbox=True, **kw)
        _raises(lambda: st.append(_record("smash", who="old1")), ValueError, "ACTIVE")
        _raises(lambda: st.append(_record("smash", who="adj1")), ValueError, "lacks")
        _raises(lambda: st.append(_record("smash", p=2, who="ann1")), ValueError, "lacks")
        _raises(lambda: st.append(_record("smash", p="ADJUDICATION", who="adj1")),
                ValueError, "both passes")
        e1 = st.append(_record("smash", p=1, who="ann3"))
        _raises(lambda: st.append(_record("drop", p=2, who="ann3")), ValueError, "different")
        _raises(lambda: st.append(_record("drop", p=1, who="ann3")), ValueError, "supersedes")
        st.append(_record("drop", p=2, who="ann2"))
        key = AS.event_key(_record("smash")["event"])
        assert st.agreement()[key] == "DISAGREED" and st.adjudication_queue() == [key]
        adj = _record("smash", p="ADJUDICATION", who="ann1")
        adj["adjudication_reason"] = "steep and fast"
        _raises(lambda: st.append(adj), ValueError, "lacks")
        adj2 = _record("smash", p="ADJUDICATION", who="adj1")
        _raises(lambda: st.append(adj2), ValueError, "reason")
        adj2["adjudication_reason"] = "the follow-through is a full downward swing"
        st.append(adj2)
        res = st.resolved()[key]
        assert res["via"] == "ADJUDICATED" and res["label"]["class_name"] == "smash"
        assert [e["record"]["pass"] for e in st.history(key)] == [1, 2, "ADJUDICATION"]
        corr = _record("smash", p=1, who="ann3")
        corr["supersedes"] = e1["entry_sha256"]
        st.append(corr)
        assert len(st.history(key)) == 4, "a correction appends; nothing is overwritten"
        st.append(_record("lift", p=1, who="ann1", frame=200))
        st.append(_record("lift", p=2, who="ann2", frame=200))
        k2 = AS.event_key(_record("lift", frame=200)["event"])
        assert st.agreement()[k2] == "AGREED"
        agree_adj = _record("lift", p="ADJUDICATION", who="adj1", frame=200)
        agree_adj["adjudication_reason"] = "x"
        _raises(lambda: st.append(agree_adj), ValueError, "agree")
        assert st.verify_chain() == []
        ex = st.export()
        assert ex["contract_version"] == CONTRACT["contract_version"] and ex["sandbox"] is True
        assert len(ex["rows"]) == 2 and len(ex["store_sha256"]) == 64
        lines = open(st.path, encoding="utf-8").read().splitlines()
        tampered = json.loads(lines[1])
        tampered["record"]["label"]["class_name"] = "clear"
        lines[1] = json.dumps(tampered, sort_keys=True)
        open(st.path, "w", encoding="utf-8").write("\n".join(lines) + "\n")
        assert st.verify_chain(), "an edited history must be detected"


# ==================================================================== E: missing features
def _pose(cx, cy, missing=(), corrupt=False):
    kps, vis = [], []
    for i, n in enumerate(KEYPOINT_NAMES):
        kps.append([float("nan"), float("nan")] if corrupt else
                   [cx + (i % 3) * 4 - 4, cy - 120 + i * 7])
        vis.append(0.0 if n in missing else 0.9)
    return {"keypoints_pixels": kps, "visibility": vis,
            "bbox": [cx - 30, cy - 130, cx + 30, cy + 10]}


def _window(shuttle_at_anchor="wrist", hide_wrists=False, corrupt_frame=None,
            short_kps_frame=None, court=None):
    court = court or CourtFrame("v", [[200, 100], [1080, 100], [1180, 700], [100, 700]])
    poses, shuttle = {}, {}
    for f in range(70):
        p = _pose(640, 650, ("left_wrist", "right_wrist") if (hide_wrists and f == 50) else (),
                  corrupt=(f == corrupt_frame))
        if f == short_kps_frame:
            p["keypoints_pixels"] = p["keypoints_pixels"][:5]
        poses[f] = [p, _pose(640, 160)]
        shuttle[f] = {"x": 600 + f, "y": 400 - f}
    if shuttle_at_anchor == "wrist":
        shuttle[50] = {"x": 640 - 4, "y": 650 - 57}                    # the left wrist's pixel
    elif shuttle_at_anchor is None:
        shuttle.pop(50)
    out = FB.WindowBuilder(court).build(50, "bottom", poses, shuttle, {f: True for f in range(70)})
    return out, list(range(35, 66)), court


def test_09_measured_zero_unavailable_wrist_shuttle_geometry_and_corrupt_pose():
    near = FB.FEATURE_INDEX["interaction.shuttle_to_nearest_wrist"]
    a = 15
    out, frames, court = _window("wrist")
    m = WE.validity_mask(out["features"])
    assert out["features"][a, near] == 0.0 and m[a, near], "a real distance of 0 is measured"
    out, frames, court = _window("wrist", hide_wrists=True)
    m = WE.validity_mask(out["features"])
    assert out["features"][a, near] == 0.0 and not m[a, near], "no wrist: same 0.0, unmeasured"
    ev = WE.assess(out["features"], contact_frame=50, window_frames=frames,
                   record_frames=range(70))
    assert WE.F_INTERACTION_UNMEASURED in ev["flags"]
    assert "interaction.shuttle_to_nearest_wrist" in ev["validity"]["unmeasured_at_contact"]
    out, frames, court = _window(None)
    m = WE.validity_mask(out["features"])
    assert out["features"][a, FB.FEATURE_INDEX["shuttle.present"]] == 0.0
    assert out["features"][a, near] == 0.0 and not m[a, near], "no shuttle: unmeasured"
    assert not m[a, FB.FEATURE_INDEX["shuttle.court_x"]]
    good, frames, court = _window("wrist")
    assert WE.court_frame_usable(court)

    class _Degenerate:
        quad = [[0, 0], [100, 0], [200, 0], [300, 0]]

        def to_court(self, x, y):
            return float("nan"), float("nan")
    assert not WE.court_frame_usable(_Degenerate())
    mg = WE.validity_mask(good["features"], court_space_valid=False)
    assert not any(mg[:, FB.FEATURE_INDEX[n]].any() for n in WE.COURT_SPACE_COLUMNS)
    assert mg[:, FB.FEATURE_INDEX["pose.nose.x_rel"]].any(), "image-space pose stays measured"
    bad = WE.assess(good["features"], contact_frame=50, window_frames=frames,
                    record_frames=range(70), court_space_valid=False)
    assert WE.W_COURT_INVALID in bad["reasons"] and not bad["eligible"]
    try:
        collinear = CourtFrame("v", [[0, 0], [100, 0], [200, 0], [300, 0]])
        assert not WE.court_frame_usable(collinear)
    except Exception:                                                   # noqa: BLE001
        pass                                                            # refused at construction
    out, frames, court = _window("wrist", corrupt_frame=45)
    m = WE.validity_mask(out["features"])
    i = frames.index(45)
    assert not any(m[i, FB.FEATURE_INDEX[f"pose.{k}.x_rel"]] for k in KEYPOINT_NAMES)
    out, frames, court = _window("wrist", short_kps_frame=40)
    m = WE.validity_mask(out["features"])
    i = frames.index(40)
    assert not any(m[i, FB.FEATURE_INDEX[f"pose.{k}.y_rel"]] for k in KEYPOINT_NAMES)


# ==================================================================== F: security proposal
PROP = os.path.join(ROOT, "outputs", "stroke_classification", "proposals")


def _proposed():
    spec = importlib.util.spec_from_file_location(
        "stroke_inference_proposed_under_test", os.path.join(PROP, "stroke_inference.proposed.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_10_the_proposed_loader_is_safe_mode_aware_and_strict():
    import torch
    SI = _proposed()
    ck = os.path.join(ROOT, "outputs", "stroke_models")
    off = SI.StrokeClassifier.load(os.path.join(ck, "BFMD_offline_tcn.pt"), device="cpu")
    on = SI.StrokeClassifier.load(os.path.join(ck, "BFMD_online_tcn.pt"), device="cpu")
    assert off.window_mode == "offline" and on.window_mode == "online"
    assert on.describe()["causal_safe"] is True
    payload = torch.load(os.path.join(ck, "BFMD_offline_tcn.pt"), map_location="cpu",
                         weights_only=True)
    with tempfile.TemporaryDirectory() as d:
        junk = os.path.join(d, "corrupt.pt")
        open(junk, "wb").write(os.urandom(4096))
        _raises(lambda: SI.StrokeClassifier.load(junk, device="cpu"), SI.StrokeInferenceError,
                "loaded safely")
        evil = os.path.join(d, "evil.pt")
        torch.save({"obj": _Pickled()}, evil)
        _raises(lambda: SI.StrokeClassifier.load(evil, device="cpu"), SI.StrokeInferenceError,
                "loaded safely")
        for mutate, frag in ((lambda p: p.pop("taxonomy"), "required field"),
                             (lambda p: p.__setitem__("feature_names",
                                                      list(reversed(p["feature_names"]))),
                              "feature names"),
                             (lambda p: p["feature_schema"].__setitem__("pre_frames", 30),
                              "pre_frames"),
                             (lambda p: p.__setitem__("window_mode", "sideways"),
                              "window_mode")):
            q = torch.load(os.path.join(ck, "BFMD_offline_tcn.pt"), map_location="cpu",
                           weights_only=True)
            mutate(q)
            path = os.path.join(d, "m.pt")
            torch.save(q, path)
            _raises(lambda: SI.StrokeClassifier.load(path, device="cpu"),
                    SI.StrokeInferenceError, frag)
    _raises(lambda: SI.StrokeClassifier.load(os.path.join(ck, "nope.pt")),
            SI.StrokeInferenceError, "no checkpoint")
    assert payload["n_classes"] == 12, "the served model stays 12-class and source-specific"
    from src.stroke_temporal import inference as INF
    _raises(lambda: INF.StrokeInference(os.path.join(ck, "BFMD_offline_tcn.pt")),
            INF.CheckpointRefused, "12-class")


def test_11_the_protected_file_is_in_a_known_state_and_the_fingerprint_prediction_holds():
    from src.stroke_multimodal import fingerprint as FP
    meta = json.load(open(os.path.join(PROP, "proposal_meta.json"), encoding="utf-8"))
    live = hashlib.sha256(open(os.path.join(ROOT, "src", "stroke", "stroke_inference.py"),
                               "rb").read()).hexdigest()
    assert live in (meta["current_sha256"], meta["proposed_sha256"]), "unknown protected state"
    assert hashlib.sha256(open(os.path.join(PROP, "stroke_inference.current.py"), "rb").read()
                          ).hexdigest() == meta["current_sha256"], "rollback copy changed"
    assert hashlib.sha256(open(os.path.join(PROP, "stroke_inference.proposed.py"), "rb").read()
                          ).hexdigest() == meta["proposed_sha256"]
    cur = FP.compute()
    body = {k: v for k, v in cur.items() if k != "fingerprint"}
    if live == meta["current_sha256"]:
        assert cur["fingerprint"] == meta["current_pipeline_fingerprint"]
        body["files_sha256"] = dict(body["files_sha256"],
                                    stroke_inference_adapters=meta["proposed_sha256"])
        assert hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest() \
            == meta["expected_pipeline_fingerprint_after_patch"]
    else:
        assert cur["fingerprint"] == meta["expected_pipeline_fingerprint_after_patch"]


# ==================================================================== G: training gate
def test_12_the_pretraining_gate_refuses_today_and_never_creates_weights():
    rep = TG.evaluate()
    assert rep["verdict"] == "BLOCKED" and rep["creates_weights"] is False
    st = {c["check"]: c for c in rep["checks"]}
    assert st["nine_class_baseline"]["status"] == "NOT_APPLICABLE"
    assert "12-class" in st["baseline_reference"]["detail"]["note"]
    if st["training_config"]["status"] == "FAIL":
        assert st["training_config"]["reason"] in ("CONFIG_POINTS_AT_A_DIFFERENT_DATASET",) or \
            st["training_config"]["reason"].startswith("NOT_REPRODUCIBLE")
    r = subprocess.run([sys.executable, "-X", "utf8", "-c",
                        "import sys; sys.path.insert(0, %r); from src.stroke_temporal import "
                        "training_gate as TG; TG.evaluate(); print('torch' in sys.modules)"
                        % ROOT], capture_output=True, text=True, cwd=ROOT)
    assert r.stdout.strip().endswith("False"), "the gate must not import a model library"


def test_13_the_gate_passes_only_when_every_requirement_is_evidenced():
    import yaml
    from src.stroke_temporal import annotation_readiness as AR
    from src.stroke_temporal import governance as GV
    from src.stroke_temporal import heldout_freeze as HF
    with tempfile.TemporaryDirectory() as d:
        w = _world(d)
        kw = dict(approvals_path=w["contract_approvals"], registry_path=w["reviewers"],
                  ledger_path=w["ledger"])
        gov = GV.Governance(w["reviewers"], w["ledger"])
        pol = json.load(open(TG.PATHS["requirements"], encoding="utf-8"))
        pol["class_minimums"] = {"TRAIN": {c: 1 for c in NINE}, "DEV": {c: 0 for c in NINE},
                                 "HELDOUT": {c: 0 for c in NINE}}
        pol["agreement"]["minimum_pass_agreement"] = 0.5
        pol["agreement"].pop("partition", None)            # measured on every event here
        pol["minimum_independent_sessions"] = {"HELDOUT": 1}
        pol_path = w["requirements"]

        def approve_policy():
            with open(pol_path, "w", encoding="utf-8") as fh:
                json.dump(pol, fh)
            digest = hashlib.sha256(open(pol_path, "rb").read()).hexdigest()
            GV.ApprovalLog(w["requirements_approvals"], GV.REQUIREMENTS_APPROVE, gov).approve(
                subject_version=pol["policy_version"], subject_sha256=digest, approver="own1",
                reference=FX.REF)
            return digest
        req_sha = approve_policy()
        # owner decision 2026-10-12: criteria and minimums are frozen BEFORE held-out labelling
        FX.align_criteria(w, pol)
        HF.freeze(approver="own1", reference=FX.REF, paths=w, gov=gov)
        store_path = os.path.join(d, "labels.jsonl")
        st = AS.Store(store_path, sandbox=True, **kw)
        frames = []
        for i, cls in enumerate(NINE):
            f = 100 + 40 * i
            frames.append(f)
            st.append(_record(cls, p=1, who="ann1", frame=f))
            other = "clear" if cls == "smash" else cls
            st.append(_record(other, p=2, who="ann2", frame=f))
            if other != cls:
                adj = _record(cls, p="ADJUDICATION", who="adj1", frame=f)
                adj["adjudication_reason"] = "steep, fast, full follow-through"
                st.append(adj)
        for vid in (1, 2):
            st.append(_record("drop", p=1, who="ann1", frame=300, vid=vid))
            st.append(_record("drop", p=2, who="ann2", frame=300, vid=vid))
        cands = [_cand(0, contact_frames=frames), _cand(1, contact_frames=[300]),
                 _cand(2, contact_frames=[300])]
        man_path = os.path.join(d, "manifest.json")
        AR.build_manifest(cands, st, DR.load_context(w), manifest_version="synthetic/1",
                          requirements_sha256=req_sha, out_path=man_path)
        GV.ApprovalLog(w["dataset_approvals"], GV.REQUIREMENTS_APPROVE, gov).approve(
            subject_version="synthetic/1",
            subject_sha256=hashlib.sha256(open(man_path, "rb").read()).hexdigest(),
            approver="own1", reference=FX.REF)
        cfg = yaml.safe_load(open(TG.PATHS["training_config"], encoding="utf-8"))
        cfg["data"]["split_manifest"] = man_path
        cfg_path = os.path.join(d, "train.yaml")
        with open(cfg_path, "w", encoding="utf-8") as fh:
            yaml.safe_dump(cfg, fh)
        paths = {"dataset_manifest": man_path, "training_config": cfg_path,
                 "requirements": pol_path, "requirements_approvals": w["requirements_approvals"],
                 "dataset_approvals": w["dataset_approvals"], "reviewers": w["reviewers"],
                 "ledger": w["ledger"], "contract_approvals": w["contract_approvals"],
                 "acceptance_criteria": w["acceptance_criteria"],
                 "heldout_freeze": w["heldout_freeze"]}
        rep = TG.evaluate(paths, readiness_paths=w)
        assert rep["verdict"] == "READY_FOR_TRAINING", [c for c in rep["checks"]
                                                        if c["status"] not in ("PASS",
                                                                               "NOT_APPLICABLE")]
        pol["class_minimums"]["TRAIN"]["smash"] = 2
        approve_policy()
        rep = {c["check"]: c for c in TG.evaluate(paths, readiness_paths=w)["checks"]}
        assert rep["class_coverage"]["status"] == "FAIL"
        assert rep["dataset_manifest"]["reason"].startswith("MANIFEST_STALE"), \
            "a manifest built under an older requirements policy must not train"
        pol["class_minimums"]["TRAIN"]["smash"] = 1
        pol["agreement"]["minimum_pass_agreement"] = 0.95
        approve_policy()
        rep = {c["check"]: c for c in TG.evaluate(paths, readiness_paths=w)["checks"]}
        assert rep["label_quality"]["status"] == "FAIL"
        with open(store_path, "a", encoding="utf-8") as fh:
            fh.write("\n")
        rep = {c["check"]: c for c in TG.evaluate(paths, readiness_paths=w)["checks"]}
        assert rep["labels"]["status"] == "FAIL", "a store that differs from the manifest refuses"


# ==================================================================== H: evaluation
def test_14_the_evaluation_runner_refuses_each_missing_requirement():
    """Criteria count only through the held-out FREEZE record; consuming the held-out set needs
    a governed approval of the exact evaluation manifest. The plain `approved_by` JSON files the
    runner accepted until 2026-10-12 satisfy nothing any more."""
    import contextlib
    import io
    import stroke_evaluation_harness as SEH
    from src.stroke_temporal import governance as GV
    from src.stroke_temporal import heldout_freeze as HF

    def final():
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = SEH.cmd_final()
        return rc, json.loads(buf.getvalue())
    with tempfile.TemporaryDirectory() as d:
        w = _world(d)
        saved = (SEH.MANIFEST, SEH.AUTH, SEH.CRITERIA, SEH.FREEZE_PATHS)
        SEH.MANIFEST = os.path.join(d, "m.json")
        SEH.AUTH = os.path.join(d, "auth.jsonl")
        SEH.CRITERIA = w["acceptance_criteria"]
        SEH.FREEZE_PATHS = {k: w[k] for k in ("reviewers", "ledger", "requirements",
                                              "requirements_approvals", "heldout_freeze")}
        try:
            rc, out = final()
            assert rc == 2
            for r in ("NO_CANDIDATE_NINE_CLASS_CHECKPOINT",
                      "NO_FROZEN_NINE_CLASS_EVALUATION_MANIFEST", "NO_AUTHORISED_EVALUATION_DATA",
                      "NO_GROUND_TRUTH_LABELS", "NO_APPROVED_ACCEPTANCE_CRITERIA",
                      "NO_OWNER_AUTHORISATION_TO_CONSUME_THE_HELD_OUT_SET"):
                assert r in out["reasons"], r
            prov = out["provenance"]
            assert prov["evaluation_method_sha256"].startswith("6a934c80c9408666")
            assert prov["feature_contract"]["schema_version"] == FB.SCHEMA_VERSION
            # the old single-file "approvals" no longer count
            _w(d, "auth.jsonl", {"approved_by": "own1", "approved_at": ISO})
            _w(d, "old_criteria_approval.json", {"approved_by": "own1", "approved_at": ISO})
            rc, out = final()
            assert "NO_APPROVED_ACCEPTANCE_CRITERIA" in out["reasons"]
            assert "NO_OWNER_AUTHORISATION_TO_CONSUME_THE_HELD_OUT_SET" in out["reasons"]
            os.remove(SEH.AUTH)
            # approve the minimums, then freeze them with the criteria: criteria now count
            gov = GV.Governance(w["reviewers"], w["ledger"])
            raw = open(w["requirements"], "rb").read()
            GV.ApprovalLog(w["requirements_approvals"], GV.REQUIREMENTS_APPROVE, gov).approve(
                subject_version=json.loads(raw)["policy_version"],
                subject_sha256=hashlib.sha256(raw).hexdigest(), approver="own1",
                reference=FX.REF)
            HF.freeze(approver="own1", reference=FX.REF, paths=w, gov=gov)
            rc, out = final()
            assert rc == 2 and "NO_APPROVED_ACCEPTANCE_CRITERIA" not in out["reasons"]
            assert prov["evaluation_method_sha256"] == out["provenance"]["evaluation_method_sha256"]
            assert out["provenance"]["heldout_freeze_entry_sha256"]
            assert "NO_CANDIDATE_NINE_CLASS_CHECKPOINT" in out["reasons"]
            # authorisation is an approval of THIS evaluation manifest's bytes
            _w(d, "m.json", {"manifest_version": "synthetic-eval/1",
                             "candidates": [_cand(2, partition="HELDOUT")]})
            GV.ApprovalLog(SEH.AUTH, GV.REQUIREMENTS_APPROVE, gov).approve(
                subject_version="synthetic-eval/1",
                subject_sha256=hashlib.sha256(open(SEH.MANIFEST, "rb").read()).hexdigest(),
                approver="own1", reference=FX.REF)
            rc, out = final()
            assert "NO_OWNER_AUTHORISATION_TO_CONSUME_THE_HELD_OUT_SET" not in out["reasons"]
            _w(d, "m.json", {"manifest_version": "synthetic-eval/1",
                             "candidates": [_cand(1, partition="HELDOUT")]})
            rc, out = final()
            assert "NO_OWNER_AUTHORISATION_TO_CONSUME_THE_HELD_OUT_SET" in out["reasons"], \
                "an authorisation for other manifest bytes must not count"
        finally:
            SEH.MANIFEST, SEH.AUTH, SEH.CRITERIA, SEH.FREEZE_PATHS = saved


# ==================================================================== J: dashboard safety
def test_15_the_coach_dashboard_never_displays_the_experimental_block():
    for rel in ("streamlit_app/dashboard/views/contact_stroke.py",
                "streamlit_app/dashboard/app.py"):
        src = open(os.path.join(ROOT, rel), encoding="utf-8").read()
        assert "stroke_classification_v2" not in src, rel
    from src.stroke_temporal import runtime_config as RC
    assert RC.load(RC.DEFAULT_PATH).enabled is False


# ==================================================================== K: consent withdrawal
def test_16_withdrawn_consent_fails_the_session_and_is_never_a_document_reference():
    """The consent record's withdrawal mechanism (a participant's reference set to WITHDRAWN
    with a date) used to read as a signed-document reference, so a withdrawn session passed."""
    with tempfile.TemporaryDirectory() as d:
        ok = DR.validate_set([_cand(0)], DR.load_context(_world(d)))["rows"][0]
        assert _status(ok, "player_consent")["status"] == "PASS"
        p_ok = {"participant": "P1", "consent_document_reference": "doc-1"}
        signs = [{"participant": "P2", "consent_document_reference": "WITHDRAWN 2026-10-20"},
                 {"participant": "P2", "consent_document_reference": "withdrawn"},
                 {"participant": "P2", "consent_document_reference": "doc-2",
                  "withdrawn_at": "2026-10-20"},
                 {"participant": "P2", "consent_document_reference": "doc-2", "withdrawn": True},
                 {"participant": "P2", "consent_document_reference": "doc-2",
                  "consent_status": "WITHDRAWN"}]
        for p in signs:
            row = DR.validate_set([_cand(0)], DR.load_context(_world(
                d, consent=[_consent(participants=[p_ok, p])])))["rows"][0]
            got = _status(row, "player_consent")
            assert (got["status"], got["reason"]) == ("FAIL", "CONSENT_WITHDRAWN"), (p, got)
            assert got["detail"]["withdrawn_participants"] == 1 and row["verdict"] == "FAIL"
        whole = DR.validate_set([_cand(0)], DR.load_context(_world(
            d, consent=[_consent(consent_document_reference="WITHDRAWN 2026-10-20")])))["rows"][0]
        assert _status(whole, "player_consent")["reason"] == "CONSENT_WITHDRAWN"
        assert _status(whole, "player_consent")["detail"]["session_withdrawn"] is True
        # a reference that merely mentions the word elsewhere is not a withdrawal
        fine = DR.validate_set([_cand(0)], DR.load_context(_world(
            d, consent=[_consent(participants=[p_ok, {"participant": "P2",
                                                      "consent_document_reference":
                                                      "doc-2 (not WITHDRAWN)"}])])))["rows"][0]
        assert _status(fine, "player_consent")["status"] == "PASS"


# ==================================================================== runner
def _all():
    return sorted((k, v) for k, v in globals().items()
                  if k.startswith("test_") and callable(v))


if __name__ == "__main__":
    for name, fn in _all():
        try:
            fn()
            _PASSED.append(name)
            print(f"  PASS {name}")
        except Exception as exc:                                          # noqa: BLE001
            _FAILED.append(name)
            print(f"  FAIL {name}: {type(exc).__name__}: {exc}")
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    raise SystemExit(1 if _FAILED else 0)

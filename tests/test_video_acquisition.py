"""
The 20 acquisition-rights cases from the brief's section 22.

WHAT THIS GUARDS
    That a licence audit cannot promote a video to RIGHTS_CLEARED without all five criteria
    passing, that silence in a licence is never read as permission, and that the existing
    rights gate still refuses everything it refused before.

DRIVEN BOTH WAYS
    Each refusal case has a partner that constructs the passing variant, so a checker that
    always refused would fail this suite. Case 4 (CC0 potentially eligible) exists precisely
    to prove the licence table can produce a PASS.
"""
from __future__ import annotations

import collections
import importlib.util
import io
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


A = _load("audit_video_source_licenses", "scripts/audit_video_source_licenses.py")
RS = _load("resolve_stroke_video_rights", "scripts/resolve_stroke_video_rights.py")
from streamlit_app.services import manual_stroke_annotation_service as M  # noqa: E402

PASSED, FAILED = [], []


def check(name, cond):
    (PASSED if cond else FAILED).append(name)
    print(("  ok    " if cond else "  FAIL  ") + name)


def candidate(license_name, **kw):
    """A minimal candidate; only the licence and the named overrides vary."""
    base = {
        "video_id": "probe", "filename": "probe.webm", "title": "probe",
        "creator": "probe", "platform": "probe", "license_name": license_name,
        "duration_s": 60.0, "width": 1920, "height": 1080, "mime": "video/webm",
        "origin": "probe", "license_evidence": "probe", "license_review": "OWN_WORK_CC0",
        "content_note": "probe", "identifiable_players": True,
        "participant_consent_evidence": None,
        "coverage": {c: A.POSSIBLE for c in A.NINE_CLASSES},
    }
    base.update(kw)
    return base


def status_of(license_name, **kw):
    return A.evaluate(candidate(license_name, **kw))[1]


def criteria_of(license_name, **kw):
    return A.evaluate(candidate(license_name, **kw))[0]


# ------------------------------------------------------- 1-8: licence and criteria rules
def test_licence_rules():
    check("1  unknown licence -> blocked", status_of("UNKNOWN") == A.LICENSE_BLOCKED)
    check("2  CC BY-NC -> blocked", status_of("CC BY-NC 4.0") == A.LICENSE_BLOCKED)
    check("3  CC BY-NC-ND -> blocked", status_of("CC BY-NC-ND 4.0") == A.LICENSE_BLOCKED)

    # 4. CC0 is POTENTIALLY eligible: the copyright axis passes outright...
    cc0 = criteria_of("CC0 1.0")
    check("4a CC0 passes the copyright criteria",
          cc0["rights_owner_or_rights_basis"] == A.PASS
          and cc0["commercial_ml_training"] == A.PASS
          and cc0["commercial_deployment"] == A.PASS)
    # ...and with nobody identifiable, all five criteria pass, which proves the derivation
    # CAN produce a full PASS and is not simply refusing everything.
    #
    # This check previously asserted RIGHTS_CLEARED outright. Phase 3 added a further
    # requirement - a named reviewer must sign off, because the criteria are a checklist and
    # a checklist is not an authority - so criteria passing now yields ELIGIBLE, and clearance
    # needs the sign-off too. The expectation is updated to the stricter behaviour, not
    # relaxed: it now asserts both halves.
    nobody = candidate("CC0 1.0", identifiable_players=False)
    crit_nobody, status_nobody, _rule, detail_nobody = A.evaluate(nobody)
    check("4b CC0 with no identifiable person passes all five criteria",
          all(crit_nobody[k] == A.PASS for k in
              ("rights_owner_or_rights_basis", "commercial_ml_training",
               "commercial_deployment", "third_party_upload_or_annotation_permission",
               "participant_consent")))
    check("4b and is therefore eligible for clearance",
          detail_nobody["eligible_for_clearance"] is True)
    check("4b but is not cleared without a named sign-off",
          status_nobody == A.NEEDS_REVIEW)
    check("4b and IS cleared once a named reviewer signs off",
          A.evaluate(candidate("CC0 1.0", identifiable_players=False,
                               human_rights_signoff={"reviewer_id": "a.person@example.org",
                                                     "at": "2026-09-26"}))[1]
          == A.RIGHTS_CLEARED)
    # but with identifiable players it cannot, because no licence conveys personality rights
    check("4c CC0 with identifiable players -> human review",
          status_of("CC0 1.0") == A.NEEDS_REVIEW)

    check("5  commercial permission absent -> blocked",
          A.LICENSE_RULES["CC BY-NC 4.0"]["commercial_use"] is False
          and status_of("CC BY-NC 4.0") == A.LICENSE_BLOCKED)

    # 6/7. silence in a licence is UNKNOWN, never PASS -> human review
    for name in ("Pixabay Content License", "Pexels License"):
        crit = criteria_of(name)
        check("6  %s: ML permission unknown -> review" % name,
              crit["commercial_ml_training"] == A.UNKNOWN
              and status_of(name) == A.NEEDS_REVIEW)
        check("7  %s: deployment unknown -> review" % name,
              crit["commercial_deployment"] == A.UNKNOWN)

    # an explicit prohibition is different from silence, and must FAIL not review
    coverr = criteria_of("Coverr License")
    check("6b an explicit AI-training prohibition FAILS rather than reviews",
          coverr["commercial_ml_training"] == A.FAIL
          and status_of("Coverr License") == A.LICENSE_BLOCKED)

    check("8  participant rights unknown -> human review",
          criteria_of("CC BY 3.0")["participant_consent"] == A.UNKNOWN
          and status_of("CC BY 3.0") == A.NEEDS_REVIEW)

    # share-alike leaves DEPLOYMENT unsettled rather than claiming either answer
    for sa in ("CC BY-SA 3.0", "CC BY-SA 3.0 nl", "CC BY-SA 4.0"):
        check("8b %s deployment recorded UNKNOWN, not PASS" % sa,
              criteria_of(sa)["commercial_deployment"] == A.UNKNOWN)

    # an unverified third-party licence tag is not a rights basis
    check("8c unverified CC tag -> basis UNKNOWN",
          criteria_of("CC BY 3.0",
                      license_review="LICENSE_REVIEW_NEEDED")[
              "rights_owner_or_rights_basis"] == A.UNKNOWN)
    check("8d host-disclaimed uploader assertion -> basis UNKNOWN",
          criteria_of("CC BY 3.0",
                      license_review="UPLOADER_ASSERTED_NOT_VERIFIED")[
              "rights_owner_or_rights_basis"] == A.UNKNOWN)

    # unsuitable content can never be production eligible, however clean the licence
    check("8e clean licence over the wrong sport cannot clear",
          status_of("CC0 1.0", identifiable_players=False,
                    content_defect="DIFFERENT_SPORT_NOT_BADMINTON") == A.NEEDS_REVIEW)


# ------------------------------------------------------- 9-10: provenance and decode
def test_sha_and_corruption():
    doc = A.build()[0]
    check("9a no candidate carries a fabricated sha256",
          all(r["sha256"] is None for r in doc["candidates"]))
    check("9b nothing was downloaded, so no sha could exist",
          doc["summary"]["downloaded"] == 0)
    check("9c every undownloaded record says why",
          all(r["not_downloaded_because"] for r in doc["candidates"]
              if r["final_status"] != A.RIGHTS_CLEARED))

    # 9. a digest that matches no registry record must resolve UNKNOWN, never cleared
    probe = os.path.join(tempfile.gettempdir(), "_acq_sha_probe.bin")
    io.open(probe, "wb").write(b"not a registered video")
    try:
        r = RS.resolve_path(probe)
        check("9d sha mismatch -> RIGHTS_UNKNOWN, not cleared",
              r["rights_status"] == RS.RIGHTS_UNKNOWN
              and r["may_enter_annotation_pipeline"] is False)
    finally:
        os.remove(probe)

    # 10. a corrupted/unreadable file cannot be cleared either
    bad = os.path.join(tempfile.gettempdir(), "_acq_corrupt.mp4")
    io.open(bad, "wb").write(b"\x00\x01\x02 not a decodable video")
    try:
        r = RS.resolve_path(bad)
        check("10 corrupted video -> not cleared",
              r["rights_status"] != RS.RIGHTS_CLEARED)
    finally:
        os.remove(bad)
    check("10b a missing file is not cleared",
          RS.resolve_path(os.path.join(tempfile.gettempdir(), "_absent.mp4"))[
              "rights_status"] != RS.RIGHTS_CLEARED)


# ------------------------------------------------------- 11-14: the 31-frame window
def test_temporal_window():
    def win(start, end, contact, total=10000):
        return M.window_problems({"window_start": start, "window_end": end,
                                  "contact_frame": contact, "video_frame_count": total})

    check("11 incomplete window (end past the video) -> rejected",
          bool(win(9990, 10020, 10005)))
    check("12 30-frame window -> rejected", bool(win(85, 114, 100)))
    check("13 32-frame window -> rejected", bool(win(85, 116, 100)))
    check("14 valid 31-frame window -> accepted", win(85, 115, 100) == [])
    check("14b contact must be centred", bool(win(85, 115, 101)))
    check("14c negative start -> rejected", bool(win(-5, 25, 10)))
    check("11b window length is measured, not assumed",
          M.WINDOW_FRAMES == 31 and M.PRE == 15 and M.POST == 15)


# ------------------------------------------------------- 15-17: taxonomy
def test_taxonomy():
    tax = M.taxonomy()
    check("16 all nine classes present in the taxonomy",
          tax["classes"] == ["smash", "drop", "clear", "drive", "lift", "net_shot",
                             "high_serve", "flick_serve", "low_serve"])
    check("16b the audit's class list matches the production taxonomy",
          [c.lower().replace(" ", "_") for c in A.NINE_CLASSES] == tax["classes"])

    # 15. a generic Serve must be refused, and so must every other unsupported label
    for bad in ("serve", "Serve", "generic_serve", "block", "push", "press", "net_kill",
                "Ambiguous", "ambiguous", "unlabeled", "unknown", "REVIEW_REQUIRED"):
        raised = False
        try:
            M.validate_annotation(label=bad, review_status=M.APPROVED,
                                  confidence="HIGH", reviewer_id="r")
        except M.AnnotationError:
            raised = True
        check("15 %r refused from the production taxonomy" % bad, raised)

    # 17. and the nine ARE accepted, so the refusal is discriminating
    for good in tax["classes"]:
        check("17 %s is accepted" % good,
              M.validate_annotation(label=good, review_status=M.APPROVED,
                                    confidence="HIGH", reviewer_id="r") is True)

    check("17b review states are not classes",
          all(s not in tax["classes"] for s in M.REVIEW_STATES))
    check("17c AMBIGUOUS is not an annotation state",
          "AMBIGUOUS" not in M.ALL_STATES)


# ------------------------------------------------------- 18-20: the gate still holds
def test_gate_and_provenance():
    reg = RS.build()
    check("18a the local registry still clears 0", reg["summary"]["rights_cleared"] == 0)
    check("18b no video may enter the annotation pipeline",
          reg["summary"]["may_enter_annotation_pipeline"] == [])
    check("18c BWF footage is still LICENSE_BLOCKED",
          all(v["final_rights_status"] == "LICENSE_BLOCKED"
              for v in reg["videos"]
              if v["video_id"] in ("video_1_kff_singapore", "video_2_yonex_us_open")))

    web = reg["web_acquisition_candidates"]
    check("18d web candidates are integrated into the registry", web["count"] >= 20)
    check("18e no web candidate is cleared", web["rights_cleared"] == 0)
    check("18f no web candidate may be annotated",
          not any(r["may_enter_annotation_pipeline"] for r in web["records"]))
    check("18g web candidates carry no digest, so none is reachable by the queue",
          all(r["sha256"] is None for r in web["records"]))

    # 18. a blocked registry entry cannot enter the annotation queue
    with _Sandbox() as box:
        blocked = os.path.join(box, "blocked.json")
        io.open(blocked, "w", encoding="utf-8").write(json.dumps(
            {"videos": [{"file": {"sha256": "b" * 64},
                         "final_rights_status": "LICENSE_BLOCKED"}]}))
        row = {"sample_id": "s1", "video_id": "v", "video_sha256": "b" * 64,
               "contact_frame": 100, "window_start": 85, "window_end": 115,
               "window_frames": 31, "temporal_window_constructible": True,
               "license_status": "APPROVED", "fps": 30.0, "video_frame_count": 10000}
        cpath = os.path.join(box, "c.jsonl")
        io.open(cpath, "w", encoding="utf-8").write(json.dumps(row) + "\n")
        intake = M.load_candidates(cpath, registry_path=blocked)
        check("18 a blocked registry entry cannot enter the annotation queue",
              intake["admitted_count"] == 0)

        # 19/20. the cleared path, then withdrawal
        cleared = os.path.join(box, "cleared.json")
        io.open(cleared, "w", encoding="utf-8").write(json.dumps(
            {"videos": [{"file": {"sha256": "b" * 64},
                         "final_rights_status": "RIGHTS_CLEARED"}]}))
        saved = M.RIGHTS_REGISTRY
        try:
            M.RIGHTS_REGISTRY = cleared
            intake = M.load_candidates(cpath)
            check("19a a cleared entry DOES enter the queue", intake["admitted_count"] == 1)
            ref = M.rights_reference("b" * 64, registry_path=cleared)
            check("20 provenance fields are preserved",
                  ref["video_sha256"] == "b" * 64
                  and ref["final_rights_status_at_annotation"] == "RIGHTS_CLEARED"
                  and ref["declaration"] == "config/footage_rights_declaration.json")
            withdrawn = M.rights_reference("b" * 64, registry_path=blocked)
            check("19b withdrawn rights are reflected in the reference",
                  withdrawn["final_rights_status_at_annotation"] == "LICENSE_BLOCKED")
        finally:
            M.RIGHTS_REGISTRY = saved


SCOPES = list(A.AUTHORIZATION_SCOPES)


def auth(**blocks):
    return candidate("CC BY 3.0", authorizations=blocks)


# ------------------------------------------- PHASE 3: the participant-rights gap
def test_no_licence_implies_participant_consent():
    """
    Cases 1-3. The central finding of the acquisition audit, as executable checks. A copyright
    licence is not a consent form, and the most permissive licence in existence is no closer to
    participant consent than the most restrictive.
    """
    for lic in ("CC0 1.0", "Public Domain Mark 1.0", "CC BY 3.0", "CC BY 4.0",
                "CC BY-SA 3.0", "CC BY-SA 3.0 nl", "CC BY-SA 4.0"):
        crit = criteria_of(lic)
        check("%s does not imply participant consent" % lic,
              crit["participant_consent"] == A.UNKNOWN)
        check("%s -> NEEDS_HUMAN_RIGHTS_REVIEW, never cleared" % lic,
              status_of(lic) == A.NEEDS_REVIEW)
        if lic not in ("CC BY-SA 3.0", "CC BY-SA 3.0 nl", "CC BY-SA 4.0"):
            # the copyright side really does pass, so the refusal is isolated to criterion 5
            check("%s passes the copyright criteria, so only consent is missing" % lic,
                  crit["rights_owner_or_rights_basis"] == A.PASS
                  and crit["commercial_ml_training"] == A.PASS
                  and crit["commercial_deployment"] == A.PASS)


def test_uploader_permission_does_not_reach_participant_rights():
    """Case 4. The uploader may grant EVERY copyright permission and move this not at all."""
    c = auth(uploader_permission={"granted": True, "scope": SCOPES,
                                  "evidence_reference": "email 2026-09-26"})
    crit, status, _rule, detail = A.evaluate(c)
    check("4 uploader granting every scope leaves consent UNKNOWN",
          crit["participant_consent"] == A.UNKNOWN)
    check("4 the basis names why", "COPYRIGHT_GRANT" in detail["participant_consent_basis"])
    check("4 status stays NEEDS_HUMAN_RIGHTS_REVIEW", status == A.NEEDS_REVIEW)
    check("4 not eligible for clearance", detail["eligible_for_clearance"] is False)


def test_organizer_permission_needs_documented_authority():
    """Case 5. An organizer's yes counts only where it documents authority over the players."""
    bare = auth(organizer_permission={"granted": True, "scope": SCOPES})
    crit, status, _r, detail = A.evaluate(bare)
    check("5 organizer permission alone leaves consent UNKNOWN",
          crit["participant_consent"] == A.UNKNOWN)
    check("5 the basis names the missing authority",
          "WITHOUT_DOCUMENTED_AUTHORITY" in detail["participant_consent_basis"])
    check("5 status stays NEEDS_HUMAN_RIGHTS_REVIEW", status == A.NEEDS_REVIEW)

    claimed = auth(organizer_permission={"granted": True, "scope": SCOPES,
                                         "authority_to_bind_participants": True})
    check("5 claimed authority with no evidence is refused",
          A.evaluate(claimed)[0]["participant_consent"] == A.UNKNOWN)

    documented = auth(organizer_permission={
        "granted": True, "scope": SCOPES, "authority_to_bind_participants": True,
        "authority_evidence": "league participation waiver, clause 7"})
    crit2, _s, _r2, detail2 = A.evaluate(documented)
    check("5 documented authority to bind participants -> PASS",
          crit2["participant_consent"] == A.PASS)
    check("5 and that makes it eligible", detail2["eligible_for_clearance"] is True)


def test_unknown_participant_rights_means_review():
    """Case 6."""
    check("6 nothing on file -> UNKNOWN",
          criteria_of("CC BY 3.0")["participant_consent"] == A.UNKNOWN)
    check("6 nothing on file -> NEEDS_HUMAN_RIGHTS_REVIEW",
          status_of("CC BY 3.0") == A.NEEDS_REVIEW)
    check("6 and never LICENSE_BLOCKED, because nothing forbids it either",
          status_of("CC BY 3.0") != A.LICENSE_BLOCKED)


def test_documented_consent_makes_a_candidate_eligible():
    """
    Case 7. The accepting path. Without it this suite would pass on a function that always
    refused, which is the one way a rights gate looks perfect and is useless.
    """
    full = auth(participant_consent_document={
        "granted": True, "scope": SCOPES, "evidence_reference": "signed form fp-001"})
    crit, status, _r, detail = A.evaluate(full)
    check("7 documented participant consent -> PASS",
          crit["participant_consent"] == A.PASS)
    check("7 all five criteria pass", all(
        crit[k] == A.PASS for k in ("rights_owner_or_rights_basis", "commercial_ml_training",
                                    "commercial_deployment",
                                    "third_party_upload_or_annotation_permission",
                                    "participant_consent")))
    check("7 eligible for clearance", detail["eligible_for_clearance"] is True)
    check("7 but NOT auto-cleared: a named reviewer must sign off", status == A.NEEDS_REVIEW)
    check("7 and the record says what it is waiting for",
          "sign-off" in str(detail["awaiting"]))

    partial = auth(participant_consent_document={
        "granted": True, "scope": SCOPES[:2], "evidence_reference": "form fp-002"})
    crit_p, _s, _r, detail_p = A.evaluate(partial)
    check("7 partial scope -> UNKNOWN", crit_p["participant_consent"] == A.UNKNOWN)
    check("7 and the uncovered scopes are named",
          "DOES_NOT_COVER" in detail_p["participant_consent_basis"])

    unref = auth(participant_consent_document={"granted": True, "scope": SCOPES})
    check("7 consent claimed with no evidence reference is refused",
          A.evaluate(unref)[0]["participant_consent"] == A.UNKNOWN)

    signed = candidate("CC BY 3.0", authorizations={"participant_consent_document": {
        "granted": True, "scope": SCOPES, "evidence_reference": "form fp-001"}},
        human_rights_signoff={"reviewer_id": "a.person@example.org", "at": "2026-09-26"})
    check("7 consent + named sign-off -> RIGHTS_CLEARED",
          A.evaluate(signed)[1] == A.RIGHTS_CLEARED)
    anon = candidate("CC BY 3.0", authorizations={"participant_consent_document": {
        "granted": True, "scope": SCOPES, "evidence_reference": "form fp-001"}},
        human_rights_signoff={"at": "2026-09-26"})
    check("7 a sign-off with no reviewer_id does not clear",
          A.evaluate(anon)[1] == A.NEEDS_REVIEW)


def test_content_suitability_stays_independent():
    """Case 8. Rights and content are orthogonal, and both must block."""
    signoff = {"reviewer_id": "a.person@example.org", "at": "2026-09-26"}
    consent = {"participant_consent_document": {
        "granted": True, "scope": SCOPES, "evidence_reference": "form"}}

    rights_ok = candidate("CC0 1.0", authorizations=consent, human_rights_signoff=signoff,
                          content_defect="DIFFERENT_SPORT_NOT_BADMINTON")
    crit, status, _r, detail = A.evaluate(rights_ok)
    check("8 rights cleared + content unsuitable is still blocked",
          status != A.RIGHTS_CLEARED)
    check("8 content_suitability is the field that says so",
          crit["content_suitability"] == A.FAIL)
    check("8 eligible_for_clearance is False on unsuitable content",
          detail["eligible_for_clearance"] is False)

    content_ok = candidate("CC BY-NC 4.0")
    crit2, status2, _r2, _d2 = A.evaluate(content_ok)
    check("8 content suitable + rights blocked is blocked", status2 == A.LICENSE_BLOCKED)
    check("8 content_suitability is PASS there, so the two are independent",
          crit2["content_suitability"] == A.PASS)

    rich = candidate("CC BY 3.0", coverage={c: A.LIKELY for c in A.NINE_CLASSES})
    poor = candidate("CC BY 3.0", coverage={c: A.NOT_OBSERVED for c in A.NINE_CLASSES})
    check("8 stroke coverage does not change rights status",
          A.evaluate(rich)[1] == A.evaluate(poor)[1])


def test_rights_are_not_derived_from_a_name_or_url():
    """Case 9. Filename, title, creator and URL must not move any criterion."""
    base = candidate("CC BY 3.0")
    disguised = candidate(
        "CC BY 3.0", filename="OFFICIAL_PUBLIC_DOMAIN_cleared_consent_signed.mp4",
        title="Public Domain badminton, all rights cleared, participants consented",
        creator="Public Domain Archive", origin="https://example.org/public-domain/cc0/free",
        platform="public-domain-repository")
    b_crit, b_status, _r, _d = A.evaluate(base)
    d_crit, d_status, _r2, _d2 = A.evaluate(disguised)
    check("9 a suggestive filename changes nothing", b_crit == d_crit)
    check("9 a suggestive title and URL change no status", b_status == d_status)
    check("9 the disguised candidate is still not cleared", d_status != A.RIGHTS_CLEARED)


def test_existing_blocks_remain():
    """Case 10, plus the section 14 invariants."""
    reg = RS.build()
    for vid in ("video_1_kff_singapore", "video_2_yonex_us_open"):
        check("10 %s remains LICENSE_BLOCKED" % vid,
              [v for v in reg["videos"] if v["video_id"] == vid
               ][0]["final_rights_status"] == "LICENSE_BLOCKED")
    check("10 the local registry still clears 0", reg["summary"]["rights_cleared"] == 0)

    decl = json.load(io.open(os.path.join(ROOT, "config",
                                          "footage_rights_declaration.json"),
                             encoding="utf-8"))
    check("14 declarations remains empty", decl["declarations"] == [])
    check("14 participant consent is still recorded false",
          decl["human_responses"]["responses"][0]["answers"]
          ["player_consent_obtained_in_writing"]["recorded_as"] is False)

    fp = json.load(io.open(os.path.join(ROOT, "config",
                                        "first_party_recording_consent.json"),
                           encoding="utf-8"))
    check("4 the first-party consent file exists and is EMPTY",
          fp["declarations"] == [] and fp["declaration_status"] == "EMPTY")
    check("4 it refuses to derive consent from a licence",
          any("Creative Commons" in x
              for x in fp["participant_consent_cannot_be_derived_from"]))
    check("4 it supports withdrawal", fp["withdrawal"]["must_be_supported"] is True)

    check("14 no data/raw/licensed directory was created",
          not os.path.isdir(os.path.join(ROOT, "data", "raw", "licensed")))

    web = reg["web_acquisition_candidates"]
    check("1 web_0001..0003 remain NEEDS_HUMAN_RIGHTS_REVIEW",
          all(r["final_rights_status"] == "NEEDS_HUMAN_RIGHTS_REVIEW"
              for r in web["records"]
              if r["video_id"] in ("web_0001", "web_0002", "web_0003")))
    check("1 and none of them is annotatable",
          not any(r["may_enter_annotation_pipeline"] for r in web["records"]))


def test_coverage_comes_from_the_audit_not_from_estimation():
    """Section 9: the machine-readable audit is the source of truth for coverage."""
    doc = A.build()[0]
    counts = collections.Counter()
    for r in doc["candidates"]:
        for cls, v in r["potential_strokes"].items():
            counts[(cls, v)] += 1
    check("9 Smash is 4 LIKELY / 12 POSSIBLE, as the corrected audit records",
          counts[("Smash", A.LIKELY)] == 4 and counts[("Smash", A.POSSIBLE)] == 12)
    check("9 Flick Serve is potentially present in 7 of 23",
          counts[("Flick Serve", A.LIKELY)] + counts[("Flick Serve", A.POSSIBLE)] == 7)
    check("9 every candidate reports all nine classes",
          all(set(r["potential_strokes"]) == set(A.NINE_CLASSES)
              for r in doc["candidates"]))
    check("9 coverage values are only the three hint states",
          all(v in (A.LIKELY, A.POSSIBLE, A.NOT_OBSERVED)
              for r in doc["candidates"] for v in r["potential_strokes"].values()))
    check("13 share-alike deployment stays UNKNOWN for legal review",
          all(A.LICENSE_RULES[k]["commercial_deployment"] == A.UNKNOWN
              for k in ("CC BY-SA 3.0", "CC BY-SA 3.0 nl", "CC BY-SA 4.0")))


class _Sandbox:
    def __enter__(self):
        self.dir = tempfile.mkdtemp(prefix="acq_test_")
        return self.dir

    def __exit__(self, *exc):
        import shutil
        shutil.rmtree(self.dir, ignore_errors=True)
        return False


def main():
    print("=" * 78)
    print("VIDEO ACQUISITION RIGHTS")
    print("=" * 78)
    for fn in (test_licence_rules, test_sha_and_corruption, test_temporal_window,
               test_taxonomy, test_gate_and_provenance,
               test_no_licence_implies_participant_consent,
               test_uploader_permission_does_not_reach_participant_rights,
               test_organizer_permission_needs_documented_authority,
               test_unknown_participant_rights_means_review,
               test_documented_consent_makes_a_candidate_eligible,
               test_content_suitability_stays_independent,
               test_rights_are_not_derived_from_a_name_or_url,
               test_existing_blocks_remain,
               test_coverage_comes_from_the_audit_not_from_estimation):
        print("\n" + fn.__name__)
        fn()
    print()
    print("%d passed, %d failed" % (len(PASSED), len(FAILED)))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())

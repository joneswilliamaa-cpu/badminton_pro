"""
Ownership, licence and attribution: the records, the About page and the PDF reports.

The records are config/project_licensing.json, config/third_party_components.json and
config/dataset_attributions.json. These tests hold three things:
  - the records are complete and nothing unverified is presented as verified;
  - the About page and every PDF read them (footer on every page, nothing clipped);
  - nothing claims an owner, an approval or a clearance that has not been established.

Run: .venv313\\Scripts\\python.exe -m pytest tests/test_licensing.py -q
"""
from __future__ import annotations

import base64
import copy
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zlib

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import event_report_service as ERS            # noqa: E402
from streamlit_app.services import legal_attribution_service as LAS        # noqa: E402
from streamlit_app.services import match_report_service as MR              # noqa: E402
from streamlit_app.services import stroke_display_taxonomy as TAX          # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "validate_licensing_under_test", os.path.join(ROOT, "scripts", "validate_licensing.py"))
VL = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(VL)

APP = os.path.join(ROOT, "streamlit_app", "dashboard", "app.py")


def _json(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


PROJECT = _json(LAS.PROJECT_FILE)
INVENTORY = _json(LAS.COMPONENTS_FILE)
DATASETS = _json(LAS.DATASETS_FILE)
COMPONENTS = INVENTORY["components"]


def _check(result, key):
    return next(c for c in result["checks"] if c["key"] == key)


def _tmp_copy(data, name):
    folder = tempfile.mkdtemp(prefix="licensing_test_")
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    return path


def _pdf_text(pdf: bytes) -> str:
    """The text operators of every content stream, compressed or not."""
    chunks = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\n?endstream", pdf, re.S):
        raw = m.group(1).strip()
        if raw.endswith(b"~>"):                       # reportlab: ASCII85 over Flate
            try:
                raw = base64.a85decode(raw[:-2])
            except ValueError:
                continue
        try:
            raw = zlib.decompress(raw)
        except zlib.error:
            pass
        chunks.append(raw.decode("latin-1"))
    text = " ".join(chunks)
    return " ".join(re.findall(r"\(((?:\\.|[^\\)])*)\)\s*Tj", text))


def _report_result(n_rallies=1):
    """A synthetic canonical result (no footage) for the match report."""
    events = []
    for i in range(6):
        frame = 30 * (i + 1)
        events.append({
            "frame_id": frame, "clock": "00:%02d.000" % i, "timestamp_seconds": frame / 30.0,
            "player_id": "PLAYER_01" if i % 2 == 0 else "PLAYER_02",
            "side": "top" if i % 2 == 0 else "bottom", "contact": True,
            "contact_confidence": 0.8, "rally_id": "RALLY_01", "stroke_label": "drop",
            "stroke": TAX.display_for("drop"), "stroke_confidence": 0.9,
            "stroke_status": "CLASSIFIED",
            "classification": TAX.classification(
                {"status": "CLASSIFIED", "stroke_label": "drop", "confidence": 0.9,
                 "top_k": [{"stroke_label": "drop", "confidence": 0.9}]}, 0.5, "x.pt")})
    rallies = [{"rally_ref": "RALLY_%03d" % k, "number": k + 1, "start_seconds": k * 10.0,
                "end_seconds": k * 10.0 + 5.0, "duration_seconds": 5.0}
               for k in range(n_rallies)]
    return {"video_id": "synthetic", "events": events,
            "contact": {"state": "OK", "events": []}, "stroke": {"state": "OK"},
            "rally": {"available": True, "rallies": rallies},
            "models": {"stroke_available": True, "stroke_model": {"model_version": "m"},
                       "contact_model": {"model_version": "c"}, "stroke_labels": ["drop"]}}


@pytest.fixture
def footer_pages(monkeypatch):
    """Records the page number of every footer drawn."""
    pages = []
    real = LAS.draw_footer

    def counting(canvas, doc, footer, **kw):
        pages.append(canvas.getPageNumber())
        return real(canvas, doc, footer, **kw)

    monkeypatch.setattr(LAS, "draw_footer", counting)
    return pages


def _page_count(pdf: bytes) -> int:
    return len(re.findall(rb"/Type /Page\b", pdf))


# ==================================================================== 1-4 the records
def test_01_license_exists_and_is_a_marked_unapproved_draft():
    with open(os.path.join(ROOT, "LICENSE"), encoding="utf-8") as handle:
        text = handle.read()
    assert text.startswith("DRAFT - NOT APPROVED - THIS FILE GRANTS NO RIGHTS")
    assert PROJECT["licence"]["license_file_status"] == "DRAFT_NOT_APPROVED"
    assert PROJECT["licence"]["model"] == "PENDING_OWNER_DECISION"
    assert PROJECT["licence"]["approved_by"] is None and PROJECT["licence"]["approved_on"] is None
    # it disclaims third-party material rather than claiming it
    for phrase in ("third-party libraries", "pretrained checkpoints", "external datasets",
                   "remains under its original licence"):
        assert phrase in text, phrase
    check = _check(VL.run_checks(render_pdf=False), "license_file")
    assert check["passed"] and check["status"] == "PENDING", check


def test_02_notice_is_generated_from_the_records_and_complete():
    with open(os.path.join(ROOT, "NOTICE"), encoding="utf-8") as handle:
        notice = handle.read()
    assert notice == VL.render_notice(PROJECT, COMPONENTS, DATASETS), "NOTICE is stale"
    for row in COMPONENTS:
        if row["in_product_path"] or row["category"] == "adapted_code":
            assert row["name"] in notice, row["id"]
    for row in DATASETS["datasets"]:
        assert row["source_url"] in notice and row["attribution_text"] in notice, row["id"]
    # the adapted MIT code carries its full notice, both copyright lines and the permission text
    assert "Copyright (c) 2026 Jayden Lim" in notice
    assert "Copyright (c) 2025 Jing-Yuan Chang" in notice
    assert notice.count("Permission is hereby granted") == 2
    # the brief names these; each is present with its real status, used or not
    for name in ("RF-DETR", "ByteTrack", "RTMPose", "Ultralytics YOLO", "opencv", "torch",
                 "streamlit", "easyocr", "COURTSIDE"):
        assert name.lower() in notice.lower(), name


def test_03_the_inventory_parses_with_every_field_and_unique_ids():
    assert INVENTORY["schema"] == "third_party_components/1"
    ids = [row["id"] for row in COMPONENTS]
    assert len(ids) == len(set(ids))
    for row in COMPONENTS:
        for field in VL.COMPONENT_FIELDS:
            assert field in row, (row["id"], field)
        assert row["licence_status"] in LAS.STATUSES, row["id"]
    records = LAS.load()
    assert records["problems"] == []
    assert len(records["components"]) == len(COMPONENTS)
    # the pose model in this project is ViTPose; RTMPose and YOLO are recorded as not used
    by_id = {row["id"]: row for row in COMPONENTS}
    assert by_id["model:vitpose-base-simple"]["in_product_path"] is True
    assert by_id["not-used:rtmpose"]["licence_status"] == "NOT_APPLICABLE"
    assert by_id["not-used:ultralytics-yolo"]["in_product_path"] is False
    check = _check(VL.run_checks(render_pdf=False), "inventory")
    assert check["passed"], check["errors"]


def test_04_the_four_dataset_records_are_complete():
    rows = DATASETS["datasets"]
    assert len(rows) == 4
    assert {r["id"] for r in rows} == {
        "roboflow:badminton-crsqf", "roboflow:shuttle-4sodm", "roboflow:shuttle-a3n01",
        "roboflow:badminton-pose-estimation-keypoints"}
    for row in rows:
        for field in VL.DATASET_FIELDS:
            assert row.get(field), (row["id"], field)
        text = row["attribution_text"]
        assert row["source_url"] in text and "creativecommons.org/licenses/by/4.0" in text
        assert "Modified by this project" in text and row["modifications"]
        assert os.path.isdir(os.path.join(ROOT, row["local_folder"])), row["local_folder"]
        with open(os.path.join(ROOT, row["local_folder"], "README.dataset.txt"),
                  encoding="utf-8") as handle:
            readme = handle.read()
        assert "License: CC BY 4.0" in readme and row["source_url"] in readme
        if row["licence_status"] == "VERIFIED":
            assert row["licence_evidence"]["current_page"].startswith("CONFIRMED")
        # the dataset licence never upgrades the content inside it
        assert row["third_party_content_status"] != "VERIFIED", row["id"]
    court = next(r for r in rows if r["id"] == "roboflow:shuttle-a3n01")
    assert court["third_party_content_status"] == "BLOCKED" and "BWF-TV" in \
        court["third_party_content_note"]
    assert _check(VL.run_checks(render_pdf=False), "datasets")["passed"]


# ==================================================================== 5 the About page
def test_05_the_about_page_renders_every_attribution_from_the_records():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(APP, default_timeout=900)
    at.session_state["bd_section"] = "about"
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    labels = [e.label for e in at.expander]
    for wanted in ("Software ownership", "Open-source dependencies", "AI models",
                   "Training datasets", "External repositories", "Licence information"):
        assert any(label.startswith(wanted) for label in labels), (wanted, labels)
    text = " ".join(m.value for m in at.markdown if isinstance(m.value, str))
    plain = text.replace("\\", "")
    assert "approved by the project owner on 2026-11-10" in plain
    assert "legal ownership has not been verified" in plain
    assert "Legal ownership: NOT_VERIFIED" in plain
    assert "Badminton AI Coach" in plain and "not assigned" in plain
    for row in DATASETS["datasets"]:
        assert row["attribution_text"] in plain, row["id"]
    for row in COMPONENTS:
        assert row["name"] in plain, row["id"]
    # no copyright holder is shown for the project, and no legal contact was provided
    assert "Legal contact" not in plain
    project_lines = [m.value for m in at.markdown if isinstance(m.value, str)
                     and "Software ownership" in m.value]
    assert project_lines and not any("Copyright (c)" in v for v in project_lines)


def test_05b_every_page_links_to_about_and_the_link_routes_there():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(APP, default_timeout=900)
    at.run()
    assert not at.exception
    links = [b for b in at.button if b.key == "bd_footer_about"]
    assert len(links) == 1
    links[0].click().run()
    assert at.session_state["bd_section"] == "about"
    assert not at.exception


# ==================================================================== 6-7 PDFs
def test_06_the_match_pdf_has_the_legal_sections_and_a_footer_on_every_page(footer_pages):
    if not MR.pdf_available():
        pytest.skip("reportlab not installed")
    report = MR.build(_report_result())
    pdf = MR.pdf_bytes(report)
    assert pdf[:4] == b"%PDF"
    pages = _page_count(pdf)
    assert footer_pages == list(range(1, pages + 1)), (footer_pages, pages)
    text = _pdf_text(pdf)
    for heading in ("Legal attribution", "Dataset acknowledgements",
                    "Third-party software and model acknowledgements"):
        assert heading in text, heading
    assert "approved by the project owner" in text
    assert "legal ownership has not been verified" in text
    assert "badminton-crsqf" in text and "shuttle-a3n01" in text
    # the report's own analysis metadata is still there, not replaced
    assert "Analysis metadata" in text and "Match overview" in text


def test_07_a_multi_page_report_keeps_the_footer_and_wraps_it(footer_pages):
    if not MR.pdf_available():
        pytest.skip("reportlab not installed")
    pdf = MR.pdf_bytes(MR.build(_report_result(n_rallies=150)))
    pages = _page_count(pdf)
    assert pages >= 5
    assert footer_pages == list(range(1, pages + 1))
    # the event report (Contact & Stroke page) gets the same footer and sections
    footer_pages.clear()
    rendered = ERS.render(ERS.build(_report_result()))
    assert rendered["format"] == "pdf"
    epages = _page_count(rendered["data"])
    assert footer_pages == list(range(1, epages + 1))
    assert "Legal attribution" in _pdf_text(rendered["data"])

    # a long footer wraps inside the frame and stays above the page edge
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase.pdfmetrics import stringWidth

    class Canvas:
        def __init__(self):
            self.lines = []

        def getPageNumber(self):
            return 3

        def saveState(self):
            pass

        def restoreState(self):
            pass

        def setFont(self, *a):
            pass

        def setFillGray(self, *a):
            pass

        def drawString(self, x, y, s):
            self.lines.append((x, y, s))

    class Doc:
        width = A4[0] - 100
        leftMargin = 50

    long_footer = " · ".join(["a long attribution clause number %d" % i for i in range(30)])
    Doc.bottomMargin = LAS.footer_height(long_footer, Doc.width)
    canvas = Canvas()
    LAS.draw_footer(canvas, Doc, long_footer)
    assert len(canvas.lines) > 3 and canvas.lines[-1][2] == "Page 3"
    for x, y, s in canvas.lines:
        assert stringWidth(s, "Helvetica", 7.0) <= Doc.width + 0.01, s
        assert 0 <= y < Doc.bottomMargin, (y, s)
    joined = " ".join(s for _x, _y, s in canvas.lines[:-1])
    assert joined.split() == long_footer.split(), "footer text was lost in wrapping"


# ==================================================================== 8-9 missing and unknown
def test_08_missing_records_are_reported_never_raised(monkeypatch):
    gone = os.path.join(tempfile.mkdtemp(), "absent.json")
    records = LAS.load(gone, gone, gone)
    assert len(records["problems"]) == 3
    own = LAS.ownership(records)
    assert own["licence_status"] == LAS.MISSING and own["copyright_line"] is None
    legal = LAS.pdf_attribution(records)
    blob = json.dumps(legal)
    assert "MISSING" in blob and "Attribution record problem" in blob
    about = LAS.about(records)
    assert about["problems"] and about["datasets"] == []
    # a PDF still builds, and says what is missing
    monkeypatch.setattr(LAS, "load", lambda *a, **k: records)
    if MR.pdf_available():
        pdf = MR.pdf_bytes(MR.build(_report_result()))
        assert pdf[:4] == b"%PDF" and "MISSING" in _pdf_text(pdf)
    # the validator fails on a missing NOTICE and a missing dataset record
    monkeypatch.setattr(VL, "NOTICE_FILE", gone)
    monkeypatch.setattr(VL, "DATASETS_FILE", gone)
    result = VL.run_checks(render_pdf=False)
    assert not _check(result, "notice")["passed"]
    assert not _check(result, "datasets")["passed"]
    assert result["passed"] is False


def test_09_an_unknown_licence_cannot_be_presented_as_verified(monkeypatch):
    bad = copy.deepcopy(INVENTORY)
    row = next(r for r in bad["components"] if r["id"] == "model:easyocr-weights")
    assert row["licence"] is None and row["licence_status"] == "NEEDS_REVIEW"
    row["licence_status"] = "VERIFIED"
    monkeypatch.setattr(VL, "COMPONENTS_FILE", _tmp_copy(bad, "inv.json"))
    errors = _check(VL.run_checks(render_pdf=False), "inventory")["errors"]
    assert any("model:easyocr-weights is VERIFIED with no licence" in e for e in errors), errors
    # a package with no licence text may not be VERIFIED either
    bad2 = copy.deepcopy(INVENTORY)
    pkg = next(r for r in bad2["components"] if r["id"] == "pkg:streamlit")
    assert pkg["licence_status"] == "NEEDS_REVIEW"
    pkg["licence_status"] = "VERIFIED"
    monkeypatch.setattr(VL, "COMPONENTS_FILE", _tmp_copy(bad2, "inv2.json"))
    errors = _check(VL.run_checks(render_pdf=False), "inventory")["errors"]
    assert any("pkg:streamlit is VERIFIED but the installed package ships no licence text"
               in e for e in errors), errors
    # and a status outside the five is refused by both the service and the validator
    bad3 = copy.deepcopy(INVENTORY)
    bad3["components"][0]["licence_status"] = "PROBABLY_FINE"
    path = _tmp_copy(bad3, "inv3.json")
    assert LAS.load(components_file=path)["problems"]
    assert LAS.status_of(bad3["components"][0]) == "NEEDS_REVIEW"
    monkeypatch.setattr(VL, "COMPONENTS_FILE", path)
    assert not _check(VL.run_checks(render_pdf=False), "inventory")["passed"]


# ==================================================================== 10-12 ownership and claims
def test_10_every_git_contributor_is_tracked_and_pending(monkeypatch):
    authors = VL.git_authors()
    assert "techops@captainx.ai" in authors and "joneswilliam1011@gmail.com" in authors
    with open(VL.REGISTER_FILE, encoding="utf-8") as handle:
        register = handle.read()
    for email in authors:
        assert email in register.lower(), email
    assert "PENDING" in register and "a14e1da" in register
    assert "not merged" in register.lower()
    assert PROJECT["ownership"]["status"] == "OWNER_APPROVED"
    assert PROJECT["ownership"]["legal_verification"]["status"] == "NOT_VERIFIED"
    check = _check(VL.run_checks(render_pdf=False), "contributors")
    assert check["passed"] and check["status"] == "PENDING"
    # a contributor dropped from the register is a defect
    folder = tempfile.mkdtemp()
    trimmed = os.path.join(folder, "REGISTER.md")
    with open(trimmed, "w", encoding="utf-8") as handle:
        handle.write(register.replace("techops@captainx.ai", "someone"))
    monkeypatch.setattr(VL, "REGISTER_FILE", trimmed)
    errors = _check(VL.run_checks(render_pdf=False), "contributors")["errors"]
    assert any("techops@captainx.ai" in e for e in errors), errors


def test_11_no_copyright_holder_is_fabricated(monkeypatch):
    assert PROJECT["ownership"]["copyright_holder"] is None
    own = LAS.ownership(LAS.load())
    assert own["owner_verified"] is False and own["copyright_line"] is None
    assert "not been verified" in LAS.pdf_attribution()["footer"]
    with open(os.path.join(ROOT, "NOTICE"), encoding="utf-8") as handle:
        notice = handle.read()
    assert "Software ownership: OWNER APPROVED" in notice
    assert "legal ownership NOT VERIFIED" in notice and "Copyright (c)" not in notice.split("---")[0]
    # ownership marked VERIFIED without a holder, or a holder without verification, is refused
    bad = copy.deepcopy(PROJECT)
    bad["ownership"]["copyright_holder"] = "Somebody"
    monkeypatch.setattr(VL, "PROJECT_FILE", _tmp_copy(bad, "p.json"))
    assert not _check(VL.run_checks(render_pdf=False), "ownership")["passed"]
    # a named holder in an unapproved LICENSE is refused
    folder = tempfile.mkdtemp()
    fake = os.path.join(folder, "LICENSE")
    with open(os.path.join(ROOT, "LICENSE"), encoding="utf-8") as handle:
        text = handle.read()
    with open(fake, "w", encoding="utf-8") as handle:
        handle.write(text.replace("[COPYRIGHT HOLDER - NOT VERIFIED]", "Jones William"))
    monkeypatch.setattr(VL, "PROJECT_FILE", LAS.PROJECT_FILE)
    monkeypatch.setattr(VL, "LICENSE_FILE", fake)
    errors = _check(VL.run_checks(render_pdf=False), "license_file")["errors"]
    assert any("not verified" in e for e in errors), errors
    # an approval needs an approver and a date
    bad2 = copy.deepcopy(PROJECT)
    bad2["licence"]["license_file_status"] = "APPROVED"
    monkeypatch.setattr(VL, "PROJECT_FILE", _tmp_copy(bad2, "p2.json"))
    monkeypatch.setattr(VL, "LICENSE_FILE", os.path.join(ROOT, "LICENSE"))
    assert not _check(VL.run_checks(render_pdf=False), "ownership")["passed"]


def test_12_no_false_commercial_or_redistribution_claims(monkeypatch):
    assert PROJECT["commercial_clearance"] == "NOT_CLEARED"
    by_id = {row["id"]: row for row in COMPONENTS}
    # the two served models trained on BFMD, and the non-commercial dataset, are BLOCKED
    for cid in ("checkpoint:contact-detector", "checkpoint:stroke-classifier",
                "dataset:bfmd", "dataset:fine-badminton", "dataset:s2-doubles"):
        assert by_id[cid]["licence_status"] == "BLOCKED", cid
    for row in COMPONENTS:
        if row["licence_status"] in ("BLOCKED", "NEEDS_REVIEW") and \
                row["category"] in ("model_checkpoint", "dataset_other"):
            assert not str(row["commercial_use"]).startswith("Permitted"), row["id"]
            assert not str(row["redistribution"]).startswith("Permitted"), row["id"]
    # the product's own surfaces say NOT_CLEARED
    assert "NOT_CLEARED" in json.dumps(LAS.pdf_attribution()["sections"])
    # a document claiming clearance is caught; an honest denial is not
    folder = tempfile.mkdtemp()
    doc = os.path.join(folder, "LICENSE")
    with open(os.path.join(ROOT, "LICENSE"), encoding="utf-8") as handle:
        text = handle.read()
    with open(doc, "w", encoding="utf-8") as handle:
        handle.write(text + "\nThis product is commercially cleared.\n"
                     "It is not legally compliant yet.\n")
    monkeypatch.setattr(VL, "LICENSE_FILE", doc)
    errors = _check(VL.run_checks(render_pdf=False), "claims")["errors"]
    assert len(errors) == 1 and "commercially cleared" in errors[0], errors
    # a clearance claimed in the record while ownership is unverified is refused
    bad = copy.deepcopy(PROJECT)
    bad["commercial_clearance"] = "CLEARED"
    monkeypatch.setattr(VL, "PROJECT_FILE", _tmp_copy(bad, "p.json"))
    assert not _check(VL.run_checks(render_pdf=False), "ownership")["passed"]


# ==================================================================== 13-14 the whole check
def test_13_the_validator_passes_on_the_real_records_without_claiming_compliance():
    result = VL.run_checks()
    assert result["passed"], [c["errors"] for c in result["checks"] if c["errors"]]
    report = VL.render_report(result)
    assert report.splitlines()[2].startswith("**A passing run does not mean the project is "
                                             "legally compliant")
    statuses = {c["key"]: c["status"] for c in result["checks"]}
    assert statuses["ownership"] == "PENDING" and statuses["contributors"] == "PENDING"
    assert statuses["inventory"] == "BLOCKED"          # the BFMD-trained models


def test_14_the_records_name_no_isolated_package_token():
    """The COURTSIDE overlay test allows one production file to name that package; the
    records and the validator refer to it without its import name."""
    token = re.compile(r"\bcourtside" + r"_viz\b")
    for path in (LAS.PROJECT_FILE, LAS.COMPONENTS_FILE, LAS.DATASETS_FILE,
                 os.path.join(ROOT, "scripts", "validate_licensing.py"),
                 os.path.join(ROOT, "streamlit_app", "services", "legal_attribution_service.py"),
                 os.path.join(ROOT, "streamlit_app", "dashboard", "views", "about.py")):
        with open(path, encoding="utf-8") as handle:
            assert not token.search(handle.read()), path


# ==================================================================== 15 contribution ownership
def _ownership_errors(monkeypatch, project, name):
    monkeypatch.setattr(VL, "PROJECT_FILE", _tmp_copy(project, name))
    return _check(VL.run_checks(render_pdf=False), "ownership")["errors"]


def test_15_employment_based_ownership_stays_pending_until_documents_and_legal_review(
        monkeypatch):
    rows = {r["id"]: r for r in PROJECT["ownership"]["contributions"]}
    c1, c2 = rows["C1-main"], rows["C2-sooraj-pipeline"]
    # each contribution is classified on its own; nobody is presumed an employee
    assert c2["status"] == "EMPLOYMENT_BASED_PENDING_VERIFICATION"
    assert c2["on_main"] is False and c2["in_product"] is False
    assert c1["status"] == "OWNER_APPROVED" and c1["employment_status"] == "NOT_DETERMINED"
    for row in rows.values():
        assert row["assumed_employee"] is False
        assert row["copyright_owner"] is None and row["documents_reviewed"] == []
        assert row["legal_review"]["reviewed_by"] is None
    assert "17" in c2["applicable_provision"] and c2["assignment"] == "NOT_REQUESTED"
    with open(VL.REGISTER_FILE, encoding="utf-8") as handle:
        register = handle.read()
    assert "EMPLOYMENT_BASED_PENDING_VERIFICATION" in register
    assert "Not assumed to be an employee" in register
    assert _ownership_errors(monkeypatch, PROJECT, "ok.json") == []

    def variant(**changes):
        bad = copy.deepcopy(PROJECT)
        bad_row = next(r for r in bad["ownership"]["contributions"]
                       if r["id"] == "C2-sooraj-pipeline")
        for key, value in changes.items():
            bad_row[key] = value
        return bad

    entity = "Example Employer Private Limited"
    reviewed = {"required": True, "reviewed_by": "Counsel", "reviewed_on": "2026-12-01"}
    docs = ["employment agreement"]
    # an owner named before verification is refused
    assert _ownership_errors(monkeypatch, variant(copyright_owner=entity), "a.json")
    # VERIFIED without documents, or without a legal review, is refused
    errors = _ownership_errors(monkeypatch, variant(
        status="VERIFIED", ownership_basis="EMPLOYMENT", employer_legal_entity=entity,
        copyright_owner=entity, legal_review=reviewed), "b.json")
    assert any("no documents reviewed" in e for e in errors), errors
    errors = _ownership_errors(monkeypatch, variant(
        status="VERIFIED", ownership_basis="EMPLOYMENT", employer_legal_entity=entity,
        copyright_owner=entity, documents_reviewed=docs), "c.json")
    assert any("legal review" in e for e in errors), errors
    # employment-based ownership must name the employing entity, not a domain or a person
    errors = _ownership_errors(monkeypatch, variant(
        status="VERIFIED", ownership_basis="EMPLOYMENT", employer_legal_entity="captainx.ai",
        copyright_owner="captainx.ai", documents_reviewed=docs, legal_review=reviewed),
        "d.json")
    assert any("domain" in e for e in errors), errors
    errors = _ownership_errors(monkeypatch, variant(
        status="VERIFIED", ownership_basis="EMPLOYMENT", employer_legal_entity=entity,
        copyright_owner="soorajvt", documents_reviewed=docs, legal_review=reviewed), "e.json")
    assert any("not the employing entity" in e for e in errors), errors
    # a presumed employee, or employment stated without documents, is refused
    assert _ownership_errors(monkeypatch, variant(assumed_employee=True), "f.json")
    assert _ownership_errors(monkeypatch, variant(employment_status="EMPLOYEE"), "g.json")
    # the fully evidenced case is accepted
    assert _ownership_errors(monkeypatch, variant(
        status="VERIFIED", ownership_basis="EMPLOYMENT", employment_status="EMPLOYEE",
        employer_legal_entity=entity, copyright_owner=entity, documents_reviewed=docs,
        legal_review=reviewed), "h.json") == []
    # whole-project ownership cannot be VERIFIED while C1 (in the product) is not
    bad = copy.deepcopy(PROJECT)
    bad["ownership"].update(status="VERIFIED", copyright_holder=entity, legal_review=reviewed)
    errors = _ownership_errors(monkeypatch, bad, "i.json")
    assert any("C1-main" in e for e in errors), errors
    # a git author with no contribution record is refused
    bad = copy.deepcopy(PROJECT)
    bad["ownership"]["contributions"] = [c1]
    errors = _ownership_errors(monkeypatch, bad, "j.json")
    assert any("techops@captainx.ai" in e for e in errors), errors


# ==================================================================== 16 owner approval vs legal ownership
def test_16_owner_approval_is_recorded_apart_from_verified_legal_ownership(monkeypatch):
    own = PROJECT["ownership"]
    decision, legal = own["owner_decision"], own["legal_verification"]
    # the owner's approval is recorded with its words, approver and date
    assert own["status"] == decision["status"] == "OWNER_APPROVED"
    assert decision["approved_on"] == "2026-11-10" and decision["approved_by"]
    assert "Blocker 3" in decision["approval_text"] and decision["engineering_blocker"] is False
    # ... but it names no holder and verifies nothing
    assert decision["named_copyright_holder"] is None and own["copyright_holder"] is None
    assert legal["status"] == "NOT_VERIFIED" and legal["documents_reviewed"] == []
    assert legal["reviewed_by"] is None
    with open(VL.DECISION_REGISTER_FILE, encoding="utf-8") as handle:
        register = handle.read()
    assert "D-OWN-1" in register and "OWNER_APPROVED" in register and "2026-11-10" in register
    # no signature or completed assignment exists anywhere in the records
    for row in own["contributions"]:
        assert row["signed_documents"] == []
        assert not VL.COMPLETED_ASSIGNMENT.search(str(row["assignment"]))
    c2 = next(r for r in own["contributions"] if r["id"] == "C2-sooraj-pipeline")
    assert c2["status"] == "EMPLOYMENT_BASED_PENDING_VERIFICATION"     # outside the decision
    # the product says owner-approved and not legally verified, never "Copyright (c)"
    shown = LAS.ownership(LAS.load())
    assert shown["owner_approved"] is True and shown["owner_verified"] is False
    assert shown["legal_ownership_status"] == "NOT_VERIFIED" and shown["copyright_line"] is None
    # commercial clearance stays NOT_CLEARED and the model/dataset blockers stay separate
    reasons = PROJECT["commercial_clearance_reasons"]
    assert PROJECT["commercial_clearance"] == "NOT_CLEARED"
    assert any(r.startswith("[Model restriction - BLOCKED]") and "BFMD" in r for r in reasons)
    assert any(r.startswith("[Dataset restriction - BLOCKED]") and "shuttle.v1i" in r
               for r in reasons)
    assert any(r.startswith("[Ownership - OWNER_APPROVED") for r in reasons)
    assert _ownership_errors(monkeypatch, PROJECT, "ok.json") == []

    def variant(edit):
        bad = copy.deepcopy(PROJECT)
        edit(bad["ownership"], bad)
        return _ownership_errors(monkeypatch, bad, "v.json")

    # owner approval presented as legal verification is refused
    assert variant(lambda o, p: o.update(status="VERIFIED", copyright_holder="Someone"))
    assert variant(lambda o, p: o["legal_verification"].update(status="VERIFIED"))
    # an approval with no approver, date or words is refused
    assert variant(lambda o, p: o["owner_decision"].update(approved_by=None))
    assert variant(lambda o, p: o["owner_decision"].update(approval_text=""))
    # a copyright holder under owner approval goes in named_copyright_holder, not the notice field
    assert variant(lambda o, p: o.update(copyright_holder="Someone"))
    # an approval missing from the decision register is refused
    monkeypatch.setattr(VL, "DECISION_REGISTER_FILE", os.path.join(tempfile.mkdtemp(), "x.md"))
    assert any("OWNERSHIP_DECISION_REGISTER" in e
               for e in _ownership_errors(monkeypatch, PROJECT, "r.json"))
    monkeypatch.undo()
    # a completed assignment with no signed document on record is refused
    errors = variant(lambda o, p: o["contributions"][1].update(assignment="COMPLETED"))
    assert any("no signed document" in e for e in errors), errors
    errors = variant(lambda o, p: o["contributions"][1].update(
        signed_documents=[{"date": "2026-11-10"}]))
    assert any("where it is held" in e for e in errors), errors
    # owner approval does not clear the project commercially
    errors = variant(lambda o, p: p.update(commercial_clearance="CLEARED"))
    assert any("OWNER_APPROVED" in e for e in errors) and any("BLOCKED" in e for e in errors)

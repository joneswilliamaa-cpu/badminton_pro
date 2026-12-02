#!/usr/bin/env python
"""
Licence validation: are the ownership, licence and attribution records complete and honest?

    python scripts/validate_licensing.py                 check, print a summary
    python scripts/validate_licensing.py --write-report  also write reports/LICENSING_VALIDATION_REPORT.md
    python scripts/validate_licensing.py --write-notice  regenerate NOTICE from the records

WHAT A PASS MEANS
    That the records are internally consistent, that nothing unverified is presented as
    verified, and that the About page and the PDF reports read the records. It does NOT mean
    the project is legally compliant or commercially cleared: those depend on decisions and
    signatures this script cannot see, and the report says so on its first line.

Statuses: VERIFIED, PENDING, NEEDS_REVIEW, BLOCKED, NOT_APPLICABLE. A check FAILS only for a
defect in the records themselves (a missing field, a false VERIFIED, a stale NOTICE); open
legal questions are reported, never failed and never resolved here.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import subprocess
import sys
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

LICENSE_FILE = os.path.join(ROOT, "LICENSE")
NOTICE_FILE = os.path.join(ROOT, "NOTICE")
PROJECT_FILE = os.path.join(ROOT, "config", "project_licensing.json")
COMPONENTS_FILE = os.path.join(ROOT, "config", "third_party_components.json")
DATASETS_FILE = os.path.join(ROOT, "config", "dataset_attributions.json")
REGISTER_FILE = os.path.join(ROOT, "docs", "legal", "CONTRIBUTOR_IP_REGISTER.md")
REPORT_FILE = os.path.join(ROOT, "reports", "LICENSING_VALIDATION_REPORT.md")
ABOUT_VIEW = os.path.join(ROOT, "streamlit_app", "dashboard", "views", "about.py")
DASHBOARD_APP = os.path.join(ROOT, "streamlit_app", "dashboard", "app.py")
PDF_SERVICES = (os.path.join(ROOT, "streamlit_app", "services", "match_report_service.py"),
                os.path.join(ROOT, "streamlit_app", "services", "event_report_service.py"))

STATUSES = ("VERIFIED", "PENDING", "NEEDS_REVIEW", "BLOCKED", "NOT_APPLICABLE")
COMPONENT_FIELDS = ("id", "name", "category", "version", "author_or_organisation",
                    "copyright_notice", "source_url", "licence", "licence_evidence",
                    "required_attribution", "redistribution", "commercial_use", "modification",
                    "source_disclosure", "patents", "licence_status", "in_product_path")
DATASET_FIELDS = ("id", "local_folder", "exact_name", "version", "creator_or_publisher",
                  "source_url", "licence", "licence_evidence", "licence_status",
                  "still_same_licence", "modifications", "attribution_text",
                  "third_party_content_status")
NEEDS_SOURCE = ("python_package", "ai_model", "adapted_code", "dataset_other")
COPYLEFT = re.compile(r"\b(A?GPL|LGPL|MPL|EPL|CDDL|SSPL)\b|General Public|Lesser General|"
                      r"Mozilla Public", re.I)
# A sentence claiming clearance; a negator in the same clause makes it an honest denial.
CLEARANCE_CLAIM = re.compile(r"(legally compliant|commercially cleared|legally cleared|"
                             r"fully licen[cs]ed|approved for commercial)", re.I)
NEGATORS = re.compile(r"\b(not|no|never|nothing|until|without|cannot|unless|before)\b", re.I)
SKIP_DIRS = {".git", ".venv313", ".venv-bench", ".venv-gui", "outputs", "dataset",
             "dataset_clean", "badminton_dataset", "rfdetr_data", "runs", "__pycache__",
             "_superseded", "node_modules", ".playwright-mcp"}
MIT_PERMISSION_START = "Permission is hereby granted"


# ------------------------------------------------------------------ helpers
def _read_text(path: str) -> Optional[str]:
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except OSError:
        return None


def _read_json(path: str):
    text = _read_text(path)
    if text is None:
        return None, "%s is missing" % _rel(path)
    try:
        return json.loads(text), None
    except ValueError as exc:
        return None, "%s is not valid JSON (%s)" % (_rel(path), exc)


def _rel(path: str) -> str:
    try:
        return os.path.relpath(path, ROOT).replace(os.sep, "/")
    except ValueError:                       # another drive (a test's temporary copy)
        return path.replace(os.sep, "/")


def find_file(name: str) -> Optional[str]:
    """A licence file by its name anywhere in the source tree (data folders skipped)."""
    for dp, dn, fn in os.walk(ROOT):
        dn[:] = [d for d in dn if d not in SKIP_DIRS]
        if name in fn:
            return os.path.join(dp, name)
    return None


def git_authors() -> List[str]:
    """Every author e-mail in the repository's history, all branches. Empty if git fails."""
    try:
        out = subprocess.run(["git", "-C", ROOT, "log", "--all", "--format=%ae"],
                             capture_output=True, text=True, timeout=60, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return sorted({line.strip().lower() for line in out.splitlines() if line.strip()})


class Check:
    def __init__(self, key: str, title: str):
        self.key, self.title = key, title
        self.errors: List[str] = []       # defects in the records: the check fails
        self.findings: List[str] = []     # open questions: reported, never failed
        self.status = "VERIFIED"

    def error(self, text: str) -> None:
        self.errors.append(text)

    def finding(self, text: str, status: str = "NEEDS_REVIEW") -> None:
        self.findings.append(text)
        order = {s: i for i, s in enumerate(("VERIFIED", "NOT_APPLICABLE", "PENDING",
                                             "NEEDS_REVIEW", "BLOCKED"))}
        if order[status] > order[self.status]:
            self.status = status

    @property
    def passed(self) -> bool:
        return not self.errors

    def as_dict(self) -> Dict[str, Any]:
        return {"key": self.key, "title": self.title, "passed": self.passed,
                "status": "BLOCKED" if self.errors else self.status,
                "errors": self.errors, "findings": self.findings}


# ------------------------------------------------------------------ contribution ownership
# OWNER_APPROVED is the project owner's decision; VERIFIED is legal ownership established from
# documents by a legal review. The first never implies the second.
OWNERSHIP_STATUSES = ("NOT_VERIFIED", "OWNER_APPROVED", "VERIFIED")
CONTRIBUTION_STATUSES = ("NOT_VERIFIED", "OWNER_APPROVED", "EMPLOYMENT_BASED_PENDING_VERIFICATION",
                         "ASSIGNMENT_PENDING", "VERIFIED")
COMPLETED_ASSIGNMENT = re.compile(r"\b(COMPLETED|SIGNED|EXECUTED)\b", re.I)
BARE_DOMAIN = re.compile(r"^[\w-]+(\.[\w-]+)*\.[a-z]{2,}$", re.I)
DECISION_REGISTER_FILE = os.path.join(ROOT, "docs", "legal", "OWNERSHIP_DECISION_REGISTER.md")


def _reviewed(review) -> bool:
    """True only when a legal review names who reviewed and when."""
    return isinstance(review, dict) and bool(review.get("reviewed_by")) \
        and bool(review.get("reviewed_on"))


def _owner_approved(own: dict) -> bool:
    decision = own.get("owner_decision") or {}
    return decision.get("status") == "OWNER_APPROVED" and all(
        decision.get(k) for k in ("approved_by", "approved_on", "approval_text"))


def _check_ownership_status(c: "Check", own: dict) -> None:
    """Whole-project ownership: owner approval and legal verification are recorded apart."""
    status = own.get("status")
    legal = own.get("legal_verification") or {}
    decision = own.get("owner_decision") or {}
    if status not in OWNERSHIP_STATUSES:
        c.error("unknown ownership status %r" % status)
        return
    if legal.get("status") == "VERIFIED" or status == "VERIFIED":
        if not (legal.get("status") == "VERIFIED" and legal.get("documents_reviewed")
                and _reviewed(legal)):
            c.error("legal ownership is VERIFIED without reviewed documents and a recorded "
                    "legal review")
        if status != "VERIFIED":
            c.error("legal_verification is VERIFIED but ownership.status is %s" % status)
    if status == "VERIFIED":
        if not own.get("copyright_holder"):
            c.error("ownership is VERIFIED but names no copyright holder")
        return
    if own.get("copyright_holder"):
        c.error("a copyright holder is named while legal ownership is not verified (%s); an "
                "owner-named holder belongs in owner_decision.named_copyright_holder" % status)
    if status == "OWNER_APPROVED":
        if not _owner_approved(own):
            c.error("ownership is OWNER_APPROVED without the owner's decision text, approver "
                    "and date")
        register = _read_text(DECISION_REGISTER_FILE) or ""
        if "OWNER_APPROVED" not in register or str(decision.get("approved_on")) not in register:
            c.error("the owner's approval is not entered in "
                    "docs/legal/OWNERSHIP_DECISION_REGISTER.md")
        c.finding("ownership OWNER_APPROVED by the project owner on %s (not an engineering "
                  "blocker); legal ownership %s" % (decision.get("approved_on"),
                                                     legal.get("status") or "NOT_VERIFIED"),
                  "PENDING")
    else:
        if decision.get("status") == "OWNER_APPROVED":
            c.error("an owner approval is recorded but ownership.status is %s" % status)
        c.finding("software ownership is %s" % status, "PENDING")


def _check_contributions(c: "Check", own: dict) -> None:
    """Each contribution's ownership is classified on its own; none is VERIFIED without
    reviewed documents and a legal review, no owner is named before that, and nobody is
    presumed to be an employee."""
    rows = own.get("contributions")
    if not isinstance(rows, list) or not rows:
        c.error("ownership.contributions is missing: each contribution must be classified")
        return
    for row in rows:
        cid, status = row.get("id", "?"), row.get("status")
        if status not in CONTRIBUTION_STATUSES:
            c.error("%s: unknown contribution status %r" % (cid, status))
            continue
        if row.get("assumed_employee"):
            c.error("%s: a contributor is recorded as an assumed employee" % cid)
        if row.get("employment_status") == "EMPLOYEE" and not row.get("documents_reviewed"):
            c.error("%s: employment is stated without any reviewed document" % cid)
        owner = row.get("copyright_owner")
        if status == "VERIFIED":
            if not row.get("documents_reviewed"):
                c.error("%s: VERIFIED with no documents reviewed" % cid)
            if not _reviewed(row.get("legal_review")):
                c.error("%s: VERIFIED without a recorded legal review" % cid)
            if not owner:
                c.error("%s: VERIFIED but names no copyright owner" % cid)
            if row.get("ownership_basis") == "EMPLOYMENT":
                entity = row.get("employer_legal_entity")
                if not entity:
                    c.error("%s: employment-based ownership with no employing legal entity"
                            % cid)
                elif owner != entity:
                    c.error("%s: employment-based, but the copyright owner is not the "
                            "employing entity" % cid)
        else:
            if owner:
                c.error("%s: a copyright owner is named while the contribution is %s"
                        % (cid, status))
            if status == "OWNER_APPROVED" and not _owner_approved(own):
                c.error("%s: OWNER_APPROVED with no recorded owner decision" % cid)
            c.finding("%s: %s" % (cid, status), "PENDING")
        if own.get("status") == "OWNER_APPROVED" and row.get("in_product") and \
                status == "NOT_VERIFIED":
            c.error("ownership is OWNER_APPROVED while %s, which is in the product, is outside "
                    "the decision" % cid)
        # an assignment is complete only with a signed document on record
        signed = row.get("signed_documents") or []
        for doc in signed:
            if not all(isinstance(doc, dict) and doc.get(k)
                       for k in ("date", "parties", "held_at")):
                c.error("%s: a signed document is recorded without its date, parties and "
                        "where it is held" % cid)
        if COMPLETED_ASSIGNMENT.search(str(row.get("assignment") or "")) and not signed:
            c.error("%s: the assignment is recorded as %r but no signed document is on record"
                    % (cid, row.get("assignment")))
        for name in (owner, row.get("employer_legal_entity")):
            if name and BARE_DOMAIN.match(str(name).strip()):
                c.error("%s: %r is a domain, not a legal entity" % (cid, name))
        if own.get("status") == "VERIFIED" and row.get("in_product") and status != "VERIFIED":
            c.error("ownership is VERIFIED while %s, which is in the product, is %s"
                    % (cid, status))
    identities = " ".join(str(r.get("git_identity", "")) for r in rows).lower()
    for email in git_authors():
        if email not in identities:
            c.error("git author %s has no ownership.contributions record" % email)


# ------------------------------------------------------------------ NOTICE generation
def _notice_ownership_line(own: dict) -> str:
    if own.get("status") == "OWNER_APPROVED" and _owner_approved(own):
        decision = own.get("owner_decision") or {}
        named = decision.get("named_copyright_holder")
        return ("Software ownership: OWNER APPROVED by the project owner on %s; legal ownership "
                "NOT VERIFIED. %s (docs/legal/OWNERSHIP_DECISION_REGISTER.md)."
                % (decision.get("approved_on"),
                   ("Copyright holder named by the project owner, not independently verified: "
                    "%s" % named) if named else
                   "No copyright holder is named for the original code"))
    return ("Software ownership: NOT VERIFIED. No copyright holder is named for the original "
            "code until ownership is verified (docs/legal/CONTRIBUTOR_IP_REGISTER.md).")


def render_notice(project: dict, components: List[dict], datasets: dict) -> str:
    """NOTICE, generated from the records so it cannot disagree with the About page or PDFs."""
    own = (project or {}).get("ownership") or {}
    lic = (project or {}).get("licence") or {}
    holder = own.get("copyright_holder") if own.get("status") == "VERIFIED" else None
    lines = [
        "NOTICE",
        "======",
        "",
        "Badminton AI Coach",
        "",
        ("Copyright (c) %s." % holder) if holder else _notice_ownership_line(own),
        "Project licence: %s (LICENSE is %s)." % (lic.get("model") or "not recorded",
                                                 lic.get("license_file_status") or "absent"),
        "",
        "This file lists third-party software, models, adapted code and datasets used by this "
        "project, with the notices their licences require. Nothing here claims ownership of "
        "third-party material. Each entry's status says how far its licence was verified; "
        "VERIFIED means the licence was read from an artefact, not that it was legally "
        "reviewed. Generated by scripts/validate_licensing.py --write-notice from "
        "config/third_party_components.json and config/dataset_attributions.json; edit those "
        "records, not this file.",
        "",
    ]

    def block(title, rows):
        lines.extend([title, "-" * len(title), ""])
        for row in rows:
            lines.append("* %s" % row.get("name"))
            for label, key in (("Version", "version"), ("Author/organisation",
                                                        "author_or_organisation"),
                               ("Source", "source_url"), ("Licence", "licence"),
                               ("Copyright notice", "copyright_notice"),
                               ("Required attribution", "required_attribution"),
                               ("Modifications", "modifications"),
                               ("Status", "licence_status")):
                if row.get(key):
                    lines.append("    %s: %s" % (label, row[key]))
            lines.append("")

    by = lambda *cats: [c for c in components if c.get("category") in cats]  # noqa: E731
    block("1. Adapted third-party code", by("adapted_code"))
    block("2. AI models and model checkpoints", by("ai_model", "model_checkpoint"))
    block("3. Python packages", by("python_package"))

    title = "4. Datasets (CC BY 4.0, Roboflow Universe)"
    lines.extend([title, "-" * len(title), ""])
    ref = (datasets or {}).get("licence_reference") or {}
    for row in (datasets or {}).get("datasets") or []:
        lines.append("* %s" % row.get("attribution_text"))
        lines.append("    Licence status: %s; third-party content: %s" % (
            row.get("licence_status"), row.get("third_party_content_status")))
        if row.get("third_party_content_note"):
            lines.append("    Content note: %s" % row["third_party_content_note"])
        lines.append("")
    if ref.get("url"):
        lines.extend(["    CC BY 4.0: %s" % ref["url"], ""])
    block("5. Other datasets (research; not cleared)", by("dataset_other"))
    block("6. Algorithms, assets and components named but not used",
          by("algorithm_reference", "asset", "not_used"))

    title = "7. Licence texts required by adapted code"
    lines.extend([title, "-" * len(title), ""])
    for row in by("adapted_code"):
        name = ((row.get("licence_evidence") or {}).get("local_licence_file_name"))
        path = find_file(name) if name else None
        text = _read_text(path) if path else None
        if text:
            start = text.find("MIT License")
            lines.extend(["--- %s (%s) ---" % (row.get("name"), name), "",
                          text[start if start >= 0 else 0:].strip(), ""])
    return "\n".join(lines).rstrip() + "\n"


# ------------------------------------------------------------------ checks
def run_checks(render_pdf: bool = True) -> Dict[str, Any]:
    checks: List[Check] = []
    project, p_err = _read_json(PROJECT_FILE)
    inventory, c_err = _read_json(COMPONENTS_FILE)
    datasets, d_err = _read_json(DATASETS_FILE)
    components = (inventory or {}).get("components") or []

    # 1. ownership record
    c = Check("ownership", "Ownership and licence-model record")
    checks.append(c)
    if p_err:
        c.error(p_err)
    else:
        own = project.get("ownership") or {}
        lic = project.get("licence") or {}
        _check_ownership_status(c, own)
        if lic.get("license_file_status") == "APPROVED":
            if not (lic.get("approved_by") and lic.get("approved_on")):
                c.error("the licence is APPROVED without an approver and a date")
        else:
            if lic.get("approved_by") or lic.get("approved_on"):
                c.error("an approver is recorded but the licence is not APPROVED")
            c.finding("licence model %s; LICENSE is %s" % (lic.get("model"),
                                                           lic.get("license_file_status")),
                      "PENDING")
        _check_contributions(c, own)
        if project.get("legal_contact") is None:
            c.finding("no legal contact provided", "PENDING")
        if project.get("commercial_clearance") != "NOT_CLEARED":
            if own.get("status") != "VERIFIED":
                # owner approval is not verified legal ownership
                c.error("commercial clearance is claimed while legal ownership is %s"
                        % own.get("status"))
            if any("BLOCKED" in str(r) for r in project.get("commercial_clearance_reasons") or []):
                c.error("commercial clearance is claimed while a BLOCKED restriction remains")

    # 2. LICENSE
    c = Check("license_file", "Root LICENSE file")
    checks.append(c)
    text = _read_text(LICENSE_FILE)
    if text is None:
        c.error("LICENSE is missing")
    else:
        approved = ((project or {}).get("licence") or {}).get("license_file_status") == "APPROVED"
        if not approved:
            head = text[:600].upper()
            if "DRAFT" not in head or "NOT APPROVED" not in head:
                c.error("LICENSE is not approved but its opening does not say DRAFT and NOT "
                        "APPROVED")
            c.finding("LICENSE is a draft awaiting the owner's decision", "PENDING")
        verified_holder = ((project or {}).get("ownership") or {}).get("copyright_holder") \
            if ((project or {}).get("ownership") or {}).get("status") == "VERIFIED" else None
        for line in text.splitlines():
            m = re.match(r"\s*Copyright\s*(\(c\)|©)\s*(.+)", line, re.I)
            # whatever is left after the [PLACEHOLDERS], years and "All rights reserved"
            named = re.sub(r"\[[^\]]*\]", "", m.group(2)) if m else ""
            named = re.sub(r"(?i)all rights reserved|\d{4}|[^a-z]", "", named)
            if m and named and (not verified_holder or verified_holder not in m.group(2)):
                c.error("LICENSE names a copyright holder that is not verified: %r"
                        % line.strip())

    # 3. inventory structure and honesty
    c = Check("inventory", "Third-party inventory (config/third_party_components.json)")
    checks.append(c)
    if c_err:
        c.error(c_err)
    else:
        if inventory.get("schema") != "third_party_components/1":
            c.error("unexpected schema %r" % inventory.get("schema"))
        ids = [row.get("id") for row in components]
        for dup in sorted({i for i in ids if ids.count(i) > 1}):
            c.error("duplicate component id %s" % dup)
        for row in components:
            missing = [f for f in COMPONENT_FIELDS if f not in row]
            if missing:
                c.error("%s lacks %s" % (row.get("id"), ", ".join(missing)))
            status = row.get("licence_status")
            if status not in STATUSES:
                c.error("%s has unknown status %r" % (row.get("id"), status))
                continue
            evidence = row.get("licence_evidence") or {}
            if status == "VERIFIED":
                if not row.get("licence") or str(row.get("licence")).upper().startswith(
                        ("UNKNOWN", "NONE", "UNRESOLVED", "BLOCKED", "CONFLICT")):
                    c.error("%s is VERIFIED with no licence" % row.get("id"))
                if evidence.get("kind") in (None, "NOT_VERIFIED", "NOT_INSTALLED"):
                    c.error("%s is VERIFIED without evidence" % row.get("id"))
                if row.get("category") == "python_package" and not evidence.get("licence_files"):
                    c.error("%s is VERIFIED but the installed package ships no licence text"
                            % row.get("id"))
                if row.get("licence_family") == "UNKNOWN":
                    c.error("%s is VERIFIED with an unknown licence family" % row.get("id"))
            if row.get("licence") in (None, "") and status not in ("NEEDS_REVIEW", "BLOCKED",
                                                                  "NOT_APPLICABLE"):
                c.error("%s has an unknown licence but status %s" % (row.get("id"), status))
            if row.get("category") in NEEDS_SOURCE and not row.get("source_url"):
                c.finding("%s has no source URL" % row.get("id"))
            if status in ("NEEDS_REVIEW", "BLOCKED"):
                c.finding("%s: %s (%s)" % (row.get("id"), status,
                                           "; ".join(row.get("review_reasons") or [])
                                           or "no reason recorded"), status)
            if status == "PENDING":
                c.finding("%s: PENDING" % row.get("id"), "PENDING")

    # 4. adapted code carries its licence text
    c = Check("adapted_code", "Adapted third-party code keeps its notices")
    checks.append(c)
    adapted = [r for r in components if r.get("category") == "adapted_code"]
    if not adapted and not c_err:
        c.finding("no adapted code recorded", "NOT_APPLICABLE")
    for row in adapted:
        name = (row.get("licence_evidence") or {}).get("local_licence_file_name")
        if row.get("licence_family") == "MIT":
            path = find_file(name) if name else None
            text = _read_text(path) if path else None
            if not text:
                c.error("%s: licence file %s not found" % (row.get("id"), name))
            elif row.get("copyright_notice") and row["copyright_notice"] not in text:
                c.error("%s: %s does not contain %r" % (row.get("id"), name,
                                                       row["copyright_notice"]))
            elif MIT_PERMISSION_START not in text:
                c.error("%s: %s lacks the MIT permission notice" % (row.get("id"), name))

    # 5. datasets
    c = Check("datasets", "Dataset attribution records (config/dataset_attributions.json)")
    checks.append(c)
    if d_err:
        c.error(d_err)
    else:
        rows = datasets.get("datasets") or []
        if len(rows) != 4:
            c.error("expected the four Roboflow datasets, found %d" % len(rows))
        for row in rows:
            missing = [f for f in DATASET_FIELDS if not row.get(f)]
            if missing:
                c.error("%s lacks %s" % (row.get("id"), ", ".join(missing)))
                continue
            text = row["attribution_text"]
            if row["source_url"] not in text:
                c.error("%s: attribution text omits the source URL" % row["id"])
            if "creativecommons.org/licenses/by/4.0" not in text:
                c.error("%s: attribution text omits the licence link" % row["id"])
            if row.get("modifications") and "Modified" not in text:
                c.error("%s: attribution text does not disclose the modifications" % row["id"])
            if not os.path.isdir(os.path.join(ROOT, row["local_folder"])):
                c.finding("%s: local folder %s not present" % (row["id"], row["local_folder"]))
            current = str((row.get("licence_evidence") or {}).get("current_page") or "")
            if row["licence_status"] == "VERIFIED" and not current.startswith("CONFIRMED"):
                c.error("%s is VERIFIED but the current page was not confirmed" % row["id"])
            if row["licence_status"] != "VERIFIED":
                c.finding("%s: licence %s (%s)" % (row["id"], row["licence_status"], current),
                          row["licence_status"])
            if row["third_party_content_status"] != "VERIFIED":
                c.finding("%s: third-party content %s" % (row["id"],
                                                          row["third_party_content_status"]),
                          row["third_party_content_status"])

    # 6. NOTICE
    c = Check("notice", "NOTICE file matches the records")
    checks.append(c)
    notice = _read_text(NOTICE_FILE)
    if notice is None:
        c.error("NOTICE is missing")
    elif not (p_err or c_err or d_err):
        expected = render_notice(project, components, datasets)
        if notice.replace("\r\n", "\n") != expected:
            c.error("NOTICE is stale: run scripts/validate_licensing.py --write-notice")
        for row in adapted:
            if row.get("copyright_notice") and row["copyright_notice"] not in notice:
                c.error("NOTICE lacks %r" % row["copyright_notice"])

    # 7. contributors
    c = Check("contributors", "Contributor ownership is tracked")
    checks.append(c)
    register = _read_text(REGISTER_FILE)
    if register is None:
        c.error("docs/legal/CONTRIBUTOR_IP_REGISTER.md is missing")
    else:
        authors = git_authors()
        if not authors:
            c.finding("git history could not be read; contributor coverage not checked")
        for email in authors:
            if email not in register.lower():
                c.error("contributor %s is not in the register" % email)
        if re.search(r"\bSIGNED\b", register) and "PENDING" not in register:
            c.error("the register reports signatures but no pending items")
        if "PENDING" in register:
            c.finding("contributor IP assignments are PENDING", "PENDING")

    # 8. About page and PDFs read the records
    c = Check("integration", "About page and PDF reports read the records")
    checks.append(c)
    about = _read_text(ABOUT_VIEW) or ""
    app = _read_text(DASHBOARD_APP) or ""
    if "legal_attribution_service" not in about:
        c.error("the About view does not read legal_attribution_service")
    if '"about"' not in app:
        c.error("the dashboard does not route the About page")
    for path in PDF_SERVICES:
        src = _read_text(path) or ""
        if "pdf_attribution" not in src or "draw_footer" not in src:
            c.error("%s does not add the legal sections and footer" % _rel(path))
    try:
        from streamlit_app.services import legal_attribution_service as LAS
        records = LAS.load()
        for problem in records["problems"]:
            c.error("attribution service: %s" % problem)
        if render_pdf:
            from streamlit_app.services import match_report_service as MR
            if MR.pdf_available():
                legal = LAS.pdf_attribution(records)
                if not legal["sections"] or not legal["footer"]:
                    c.error("the PDF attribution is empty")
            else:
                c.finding("reportlab is not installed; PDF rendering not checked",
                          "NOT_APPLICABLE")
    except Exception as exc:                                              # noqa: BLE001
        c.error("the attribution service failed to load: %s" % exc)

    # 9. no false claims
    c = Check("claims", "No document claims clearance it does not have")
    checks.append(c)
    for path in (LICENSE_FILE, NOTICE_FILE, REGISTER_FILE,
                 os.path.join(ROOT, "docs", "legal", "DATASET_ATTRIBUTION.md")):
        text = _read_text(path)
        if not text:
            continue
        for m in CLEARANCE_CLAIM.finditer(text):
            clause = text[max(0, m.start() - 120):m.start()]
            clause = re.split(r"[.!?\n]\s", clause)[-1]
            if not NEGATORS.search(clause):
                c.error("%s claims %r" % (_rel(path), m.group(0)))

    # 10. installed environment (copyleft and drift)
    c = Check("environment", "Installed environment: copyleft and version drift")
    checks.append(c)
    env = ((inventory or {}).get("installed_environment") or {}).get("distributions") or []
    for row in env:
        lic = row.get("declared_licence") or ""
        if COPYLEFT.search(lic):
            c.finding("%s %s declares %s" % (row.get("distribution"), row.get("version"), lic))
        elif not lic:
            c.finding("%s %s declares no licence" % (row.get("distribution"),
                                                     row.get("version")))
    try:
        from importlib import metadata as md
        for row in components:
            if row.get("category") != "python_package" or not row.get("version"):
                continue
            try:
                live = md.version(row["name"])
            except md.PackageNotFoundError:
                continue
            if live != row["version"]:
                c.finding("%s: inventory %s, installed %s" % (row["name"], row["version"],
                                                              live))
    except ImportError:
        pass

    return {"checked": datetime.datetime.now().isoformat(timespec="seconds"),
            "checks": [k.as_dict() for k in checks],
            "passed": all(k.passed for k in checks)}


# ------------------------------------------------------------------ report
def render_report(result: Dict[str, Any]) -> str:
    lines = [
        "# Licensing validation report",
        "",
        "**A passing run does not mean the project is legally compliant or commercially "
        "cleared.** It means the records are consistent and nothing unverified is presented "
        "as verified. Ownership, the licence choice and contributor assignments are decisions "
        "this script cannot make.",
        "",
        "Generated by `scripts/validate_licensing.py --write-report` at %s." % result["checked"],
        "",
        "Overall: **%s** (record defects: %d)." % (
            "RECORDS CONSISTENT" if result["passed"] else "RECORD DEFECTS FOUND",
            sum(len(c["errors"]) for c in result["checks"])),
        "",
        "| Check | Result | Status | Defects | Open items |",
        "| --- | --- | --- | --- | --- |",
    ]
    for c in result["checks"]:
        lines.append("| %s | %s | %s | %d | %d |" % (
            c["title"], "pass" if c["passed"] else "FAIL", c["status"], len(c["errors"]),
            len(c["findings"])))
    for c in result["checks"]:
        lines.extend(["", "## %s" % c["title"], "",
                      "Result: %s. Status: %s." % ("pass" if c["passed"] else "FAIL",
                                                   c["status"]), ""])
        for e in c["errors"]:
            lines.append("- DEFECT: %s" % e)
        for f in c["findings"]:
            lines.append("- %s" % f)
        if not c["errors"] and not c["findings"]:
            lines.append("- nothing to report")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--write-report", action="store_true")
    ap.add_argument("--write-notice", action="store_true")
    ap.add_argument("--no-pdf", action="store_true",
                    help="skip rendering a sample PDF (CI without the PDF stack)")
    args = ap.parse_args(argv)
    if args.write_notice:
        project, _ = _read_json(PROJECT_FILE)
        inventory, _ = _read_json(COMPONENTS_FILE)
        datasets, _ = _read_json(DATASETS_FILE)
        with open(NOTICE_FILE, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(render_notice(project, (inventory or {}).get("components") or [],
                                       datasets))
        print("wrote", _rel(NOTICE_FILE))
    result = run_checks(render_pdf=not args.no_pdf)
    for c in result["checks"]:
        print("%-4s %-13s %-62s defects=%d open=%d" % (
            "ok" if c["passed"] else "FAIL", c["status"], c["title"], len(c["errors"]),
            len(c["findings"])))
        for e in c["errors"]:
            print("      DEFECT:", e)
    if args.write_report:
        with open(REPORT_FILE, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(render_report(result))
        print("wrote", _rel(REPORT_FILE))
    print("A pass is not a statement of legal compliance.")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())

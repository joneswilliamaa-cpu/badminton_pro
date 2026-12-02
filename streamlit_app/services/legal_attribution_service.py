"""
Legal attribution: the one reader of the project's ownership, licence and attribution records.

    config/project_licensing.json        who owns the software, its licence, legal contact
    config/third_party_components.json   third-party packages, models, adapted code, assets
    config/dataset_attributions.json     the four Roboflow training datasets (CC BY 4.0)

The About page and every PDF report take their text from here, so an attribution is written
once, in the records, and cannot drift between surfaces.

WHAT THIS MODULE MAY NOT DO
    Fill a gap. An owner that is not verified is shown as not verified, a licence that is a
    draft is shown as a draft, and a missing record is reported as missing. Nothing here
    turns NEEDS_REVIEW into VERIFIED, and nothing here says the product is legally cleared.

    A record that cannot be read is never an exception: the page and the PDF still render,
    and say which record is missing.
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CONFIG = os.path.join(ROOT, "config")
PROJECT_FILE = os.path.join(CONFIG, "project_licensing.json")
COMPONENTS_FILE = os.path.join(CONFIG, "third_party_components.json")
DATASETS_FILE = os.path.join(CONFIG, "dataset_attributions.json")

STATUSES = ("VERIFIED", "PENDING", "NEEDS_REVIEW", "BLOCKED", "NOT_APPLICABLE")
STATUS_MEANING = {
    "VERIFIED": "licence read from an artefact; not a legal review",
    "PENDING": "waiting on a decision or a signature",
    "NEEDS_REVIEW": "evidence incomplete; needs a person to check",
    "BLOCKED": "not cleared for distribution or commercial use",
    "NOT_APPLICABLE": "no licence obligation arises",
}
MISSING = "MISSING"
CC_BY_URL = "https://creativecommons.org/licenses/by/4.0/"

# How the inventory's categories are grouped for a reader.
GROUPS = (
    ("dependencies", "Open-source dependencies", ("python_package",)),
    ("models", "AI models", ("ai_model", "model_checkpoint")),
    ("repositories", "External repositories and adapted code",
     ("adapted_code", "algorithm_reference", "not_used")),
    ("other_datasets", "Other datasets", ("dataset_other",)),
    ("assets", "Fonts and icons", ("asset",)),
)


def _name(path: str) -> str:
    try:
        return os.path.relpath(path, ROOT).replace(os.sep, "/")
    except ValueError:                       # a path on another drive
        return path.replace(os.sep, "/")


def _read(path: str):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle), None
    except FileNotFoundError:
        return None, "%s is missing" % _name(path)
    except (OSError, ValueError) as exc:
        return None, "%s could not be read (%s)" % (_name(path), type(exc).__name__)


def load(project_file: str = PROJECT_FILE, components_file: str = COMPONENTS_FILE,
         datasets_file: str = DATASETS_FILE) -> Dict[str, Any]:
    """All three records, with a list of what could not be read. Never raises."""
    project, p1 = _read(project_file)
    components, p2 = _read(components_file)
    datasets, p3 = _read(datasets_file)
    problems = [p for p in (p1, p2, p3) if p]
    comps = components.get("components") if isinstance(components, dict) else None
    sets = datasets.get("datasets") if isinstance(datasets, dict) else None
    if components is not None and not isinstance(comps, list):
        problems.append("config/third_party_components.json has no 'components' list")
        comps = None
    if datasets is not None and not isinstance(sets, list):
        problems.append("config/dataset_attributions.json has no 'datasets' list")
        sets = None
    for row in comps or []:
        if row.get("licence_status") not in STATUSES:
            problems.append("component %s has an unknown status %r"
                            % (row.get("id"), row.get("licence_status")))
    return {"project": project if isinstance(project, dict) else None,
            "components": comps or [], "datasets": sets or [],
            "licence_reference": (datasets or {}).get("licence_reference") or {},
            "problems": problems}


def status_of(row: Optional[Dict[str, Any]]) -> str:
    """A row's status, or NEEDS_REVIEW for anything that is not one of the five."""
    value = (row or {}).get("licence_status")
    return value if value in STATUSES else "NEEDS_REVIEW"


# ------------------------------------------------------------------ ownership and licence
def ownership(records: Dict[str, Any]) -> Dict[str, Any]:
    """What may be said about the software itself."""
    project = records.get("project")
    if not project:
        return {"product": "Badminton AI Coach", "version": "not recorded",
                "owner_verified": False, "copyright_line": None,
                "owner_line": "Software ownership record missing",
                "licence_line": "Software licence record missing",
                "licence_status": MISSING, "legal_contact": None,
                "analysis_output_statement": None, "commercial_clearance": MISSING,
                "commercial_clearance_reasons": []}
    own = project.get("ownership") or {}
    lic = project.get("licence") or {}
    holder = own.get("copyright_holder")
    verified = bool(holder) and own.get("status") == "VERIFIED"
    decision = own.get("owner_decision") or {}
    owner_approved = (not verified and own.get("status") == "OWNER_APPROVED"
                      and decision.get("status") == "OWNER_APPROVED"
                      and bool(decision.get("approved_by")) and bool(decision.get("approved_on")))
    if verified:
        owner_line = "Copyright (c) %s" % holder
    elif owner_approved:
        named = decision.get("named_copyright_holder")
        owner_line = ("Software ownership approved by the project owner on %s%s; legal ownership "
                      "has not been verified" % (
                          decision.get("approved_on"),
                          " (holder named by the owner: %s)" % named if named else ""))
    else:
        owner_line = "Software ownership has not been verified"
    approved = lic.get("license_file_status") == "APPROVED" and bool(lic.get("approved_by"))
    if approved:
        licence_line = "%s (LICENSE, approved by %s on %s)" % (
            lic.get("model"), lic.get("approved_by"), lic.get("approved_on") or "date not recorded")
    else:
        licence_line = ("Not yet chosen: the LICENSE file is a draft and has NOT been approved "
                        "(licence model %s)" % (lic.get("model") or "not recorded"))
    return {
        "product": project.get("product_name") or "Badminton AI Coach",
        "version": project.get("software_version") or "not assigned (pre-release)",
        "owner_verified": verified,
        "owner_approved": owner_approved or (verified and
                                             decision.get("status") == "OWNER_APPROVED"),
        "owner_approved_on": decision.get("approved_on") if decision.get("status") == "OWNER_APPROVED"
        else None,
        "legal_ownership_status": (own.get("legal_verification") or {}).get("status")
        or ("VERIFIED" if verified else "NOT_VERIFIED"),
        "copyright_line": ("Copyright (c) %s" % holder) if verified else None,
        "owner_line": owner_line,
        "licence_line": licence_line,
        "licence_status": "VERIFIED" if approved else "PENDING",
        "legal_contact": project.get("legal_contact") or None,
        "analysis_output_statement": project.get("analysis_output_statement"),
        "commercial_clearance": project.get("commercial_clearance") or "NOT_CLEARED",
        "commercial_clearance_reasons": list(project.get("commercial_clearance_reasons") or []),
    }


# ------------------------------------------------------------------ rows
def component_line(row: Dict[str, Any]) -> str:
    """One attribution line: name, version, author, licence, notice, source, status."""
    parts = [str(row.get("name") or row.get("id"))]
    if row.get("version"):
        parts.append(str(row["version"]))
    if row.get("author_or_organisation"):
        parts.append(str(row["author_or_organisation"]))
    parts.append("Licence: %s" % (row.get("licence") or "UNKNOWN"))
    if row.get("copyright_notice"):
        parts.append(str(row["copyright_notice"]))
    if row.get("source_url"):
        parts.append(str(row["source_url"]))
    parts.append("Status: %s" % status_of(row))
    return " · ".join(parts)


def dataset_line(row: Dict[str, Any]) -> str:
    """The dataset's own attribution text, falling back to a stated gap."""
    text = row.get("attribution_text")
    if text:
        return "%s Licence status: %s; third-party content: %s." % (
            text, status_of(row), row.get("third_party_content_status") or "NEEDS_REVIEW")
    return "%s: attribution text MISSING (status %s)" % (
        row.get("exact_name") or row.get("id"), status_of(row))


def grouped(records: Dict[str, Any], product_only: bool = False) -> List[Dict[str, Any]]:
    """The inventory in reader groups. `product_only` keeps the product path's rows."""
    out = []
    for key, title, categories in GROUPS:
        rows = [r for r in records.get("components") or []
                if r.get("category") in categories
                and (not product_only or r.get("in_product_path"))]
        out.append({"key": key, "title": title, "rows": rows})
    return out


def status_counts(rows: List[Dict[str, Any]]) -> Dict[str, int]:
    counts = {s: 0 for s in STATUSES}
    for row in rows:
        counts[status_of(row)] += 1
    return counts


# ------------------------------------------------------------------ the About page
def about(records: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Everything the About page shows, already worded; the view only lays it out."""
    records = records if records is not None else load()
    own = ownership(records)
    return {
        "ownership": own,
        "groups": grouped(records),
        "datasets": records.get("datasets") or [],
        "licence_reference": records.get("licence_reference") or {},
        "status_meaning": STATUS_MEANING,
        "problems": list(records.get("problems") or []),
    }


# ------------------------------------------------------------------ PDF reports
def pdf_attribution(records: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The footer line and the legal sections every PDF report appends."""
    records = records if records is not None else load()
    own = ownership(records)
    footer = " · ".join([
        "%s %s" % (own["product"], own["version"]),
        own["owner_line"],
        "Licence: " + ("draft, not approved" if own["licence_status"] != "VERIFIED"
                       else own["licence_line"]),
        "Dataset and third-party attributions: see 'Legal attribution'",
    ])
    sections: List[Dict[str, Any]] = []
    legal = [own["owner_line"] + ".", own["licence_line"] + ".",
             "Commercial clearance: %s." % own["commercial_clearance"]]
    if own.get("analysis_output_statement"):
        legal.append(own["analysis_output_statement"])
    if own.get("legal_contact"):
        legal.append("Legal contact: %s" % own["legal_contact"])
    legal.append("Licence statuses below mean the licence was read from an artefact; they are "
                 "not a legal review. Full records: NOTICE, config/third_party_components.json, "
                 "config/dataset_attributions.json.")
    for problem in records.get("problems") or []:
        legal.append("Attribution record problem: %s." % problem)
    sections.append({"title": "Legal attribution", "paragraphs": legal})

    datasets = [dataset_line(row) for row in records.get("datasets") or []]
    if not datasets:
        datasets = ["Dataset attribution records MISSING (config/dataset_attributions.json)."]
    reference = records.get("licence_reference") or {}
    datasets.append("CC BY 4.0 licence: %s" % (reference.get("url") or CC_BY_URL))
    sections.append({"title": "Dataset acknowledgements", "paragraphs": datasets})

    software = []
    for group in grouped(records, product_only=True):
        if group["key"] in ("other_datasets", "assets"):
            continue
        for row in group["rows"]:
            software.append(component_line(row))
    if not software:
        software = ["Third-party inventory MISSING (config/third_party_components.json)."]
    sections.append({"title": "Third-party software and model acknowledgements",
                     "paragraphs": software})
    return {"footer": footer, "sections": sections, "ownership": own}


def draw_footer(canvas, doc, footer: str, font: str = "Helvetica", size: float = 7.0) -> None:
    """
    The legal footer on one PDF page: wrapped to the frame width, never clipped.

    The page number goes on its own line so a long footer cannot push it off the page.
    """
    from reportlab.lib.utils import simpleSplit
    width = doc.width
    lines = simpleSplit(footer, font, size, width) + ["Page %d" % canvas.getPageNumber()]
    canvas.saveState()
    canvas.setFont(font, size)
    canvas.setFillGray(0.35)
    y = doc.bottomMargin - 4 - size
    for line in lines:
        canvas.drawString(doc.leftMargin, y, line)
        y -= size + 1.5
    canvas.restoreState()


def footer_height(footer: str, width: float, font: str = "Helvetica",
                  size: float = 7.0) -> float:
    """Points needed below the frame for `draw_footer` (lines plus the page number)."""
    from reportlab.lib.utils import simpleSplit
    lines = len(simpleSplit(footer, font, size, width)) + 1
    return lines * (size + 1.5) + 10

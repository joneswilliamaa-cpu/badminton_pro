"""
About & Legal Information: ownership, licence and every acknowledgement, from the records.

All text comes from `legal_attribution_service.about()`, which reads
config/project_licensing.json, config/third_party_components.json and
config/dataset_attributions.json. Nothing is typed here, so the page cannot fall out of step
with the NOTICE file or the PDF reports.

An unverified owner is shown as unverified, a draft licence as a draft, and a missing record
as missing. The page never says the product is legally cleared.
"""
from __future__ import annotations

import streamlit as st

from streamlit_app.services import legal_attribution_service as LAS

_BADGE = {"VERIFIED": "🟢", "PENDING": "🟡", "NEEDS_REVIEW": "🟠", "BLOCKED": "🔴",
          "NOT_APPLICABLE": "⚪"}


def _escape(text) -> str:
    """Plain text in Markdown: no accidental emphasis, links or tables."""
    out = str(text if text is not None else "")
    for ch in ("\\", "*", "_", "`", "[", "]", "|", "<", ">", "#"):
        out = out.replace(ch, "\\" + ch)
    return out


def _status(row) -> str:
    status = LAS.status_of(row)
    return "%s %s" % (_BADGE.get(status, ""), status)


def _component(row) -> None:
    lines = ["**%s** — %s" % (_escape(row.get("name")), _status(row))]
    facts = (("Version", row.get("version")),
             ("Author or organisation", row.get("author_or_organisation")),
             ("Licence", row.get("licence") or "UNKNOWN"),
             ("Copyright notice", row.get("copyright_notice")),
             ("Source", row.get("source_url")),
             ("Used in", row.get("used_in")),
             ("Modifications", row.get("modifications")))
    for label, value in facts:
        if value:
            lines.append("- %s: %s" % (label, _escape(value)))
    for reason in row.get("review_reasons") or []:
        lines.append("- Review note: %s" % _escape(reason))
    st.markdown("\n".join(lines))


def _dataset(row) -> None:
    lines = ["**%s** (%s) — licence %s · third-party content %s" % (
        _escape(row.get("exact_name")), _escape(row.get("version")), _status(row),
        _escape(row.get("third_party_content_status") or "NEEDS_REVIEW"))]
    for label, key in (("Creator or publisher", "creator_or_publisher"),
                       ("Source", "source_url"), ("Licence", "licence"),
                       ("Attribution", "attribution_text"),
                       ("Content note", "third_party_content_note")):
        if row.get(key):
            lines.append("- %s: %s" % (label, _escape(row[key])))
    for change in row.get("modifications") or []:
        lines.append("- Modified: %s" % _escape(change))
    st.markdown("\n".join(lines))


def _runtime_models() -> None:
    """Which model roles this deployment may run, from the packaging policy
    (config/runtime_model_registry.json). Opens no model file."""
    try:
        from src.asset_governance import model_policy as MP
        avail = MP.ModelPackagingPolicy().runtime_availability()
    except Exception as exc:                                              # noqa: BLE001
        st.warning("Runtime model policy unavailable: %s" % _escape(type(exc).__name__))
        return
    core = [r for r in avail["models"] if r["tier"] == MP.CORE_TIER]
    with st.expander("Runtime models (%d of %d core roles permitted)"
                     % (avail["core_roles_allowed"], avail["core_roles"]),
                     expanded=not avail["inference_available"]):
        line = "Deployment mode: %s. %s." % (_escape(avail["mode"]), _escape(avail["summary"]))
        if avail["inference_available"]:
            st.markdown(line)
        else:
            st.warning(line + " Analysis that needs a refused model reports it as unavailable; "
                       "no other model is substituted.")
        st.markdown("\n".join("- %s: %s (%s)" % (_escape(r["role"]), _escape(r["packaging_decision"]),
                                                 "permitted" if r["allowed"] else "refused")
                              for r in core))
        st.caption("A packaging decision is not a licence. Decisions and their evidence: "
                   "config/runtime\\_model\\_registry.json and reports/RUNTIME\\_MODEL\\_PACKAGING\\_"
                   "DECISIONS.md.")


def render(ctx=None) -> None:
    data = LAS.about()
    own = data["ownership"]

    for problem in data["problems"]:
        st.warning("⚠️ Attribution record problem: %s" % problem)

    st.markdown("### %s" % _escape(own["product"]))
    st.markdown("\n".join([
        "- Software version: %s" % _escape(own["version"]),
        "- Software ownership: %s" % _escape(own["owner_line"]),
        "- Software licence: %s" % _escape(own["licence_line"]),
        "- Commercial clearance: %s" % _escape(own["commercial_clearance"]),
    ] + (["- Legal contact: %s" % _escape(own["legal_contact"])]
         if own.get("legal_contact") else [])))
    if own.get("analysis_output_statement"):
        st.caption(own["analysis_output_statement"])

    with st.expander("Software ownership", expanded=True):
        st.markdown(_escape(own["owner_line"]) + ".")
        st.markdown("\n".join([
            "- Owner decision: %s" % ("OWNER\\_APPROVED on %s" % _escape(own["owner_approved_on"])
                                      if own.get("owner_approved") else "none recorded"),
            "- Legal ownership: %s" % _escape(own.get("legal_ownership_status") or "NOT_VERIFIED"),
        ]))
        if not own["owner_verified"]:
            st.markdown("Owner approval is not verified legal ownership, so no copyright holder "
                        "is shown. The decision register is docs/legal/OWNERSHIP\\_DECISION\\_"
                        "REGISTER.md; the contributor register is docs/legal/CONTRIBUTOR\\_IP\\_"
                        "REGISTER.md.")
        for reason in own["commercial_clearance_reasons"]:
            st.markdown("- %s" % _escape(reason))

    titles = {"dependencies": "Open-source dependencies", "models": "AI models",
              "repositories": "External repositories"}
    by_key = {group["key"]: group for group in data["groups"]}
    for key in ("dependencies", "models"):
        group = by_key[key]
        with st.expander("%s (%d)" % (titles[key], len(group["rows"]))):
            for row in group["rows"]:
                _component(row)

    with st.expander("Training datasets (%d)" % len(data["datasets"])):
        reference = data["licence_reference"]
        if reference.get("url"):
            st.markdown("Licence: %s — %s" % (_escape(reference.get("name")),
                                               _escape(reference["url"])))
        for row in data["datasets"]:
            _dataset(row)
        for row in by_key["other_datasets"]["rows"]:
            _component(row)
        if not data["datasets"]:
            st.markdown("Dataset attribution records are missing.")

    group = by_key["repositories"]
    with st.expander("%s (%d)" % (titles["repositories"], len(group["rows"]))):
        for row in group["rows"]:
            _component(row)

    _runtime_models()

    with st.expander("Licence information"):
        st.markdown(_escape(own["licence_line"]) + ".")
        st.markdown("\n".join("- %s %s: %s" % (_BADGE.get(k, ""), k, _escape(v))
                              for k, v in data["status_meaning"].items()))
        for row in by_key["assets"]["rows"]:
            _component(row)
        st.caption("Full texts: LICENSE (draft), NOTICE, and the records in config/.")

"""
Dashboard output encoding (defect O10, BADMINTON-PRODUCTION-HARDENING-002).

Three layers:
  1. the encoder itself (`streamlit_app/services/output_safety.py`) against known payloads;
  2. every shared HTML builder, fed hostile values the way a stored display name, an uploaded
     file name or a stored analysis field would reach it;
  3. a static audit of every HTML-rendering call in the dashboards: an interpolated value
     that is neither encoded, nor built by an encoding builder, nor individually reviewed
     fails the test.

A passing run means these sinks encode. It is not a browser test and not a security audit.
"""
from __future__ import annotations

import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import output_safety as SAFE                 # noqa: E402

PAYLOADS = (
    "<script>alert(1)</script>",
    "<img src=x onerror=alert(1)>",
    "<svg onload=alert(1)>",
    "<iframe src='https://example.invalid'></iframe>",
    "'><img src=x onerror=alert(1)>",
    "\"><svg/onload=alert(1)>",
    "x' onmouseover='alert(1)",
    "</div><script>alert(1)</script>",
    "<a href=\"javascript:alert(1)\">x</a>",
    "<style>*{background:url(javascript:alert(1))}</style>",
    "<math><mtext><script>alert(1)</script></mtext></math>",
)
# Any tag opening that a browser would parse, and any attribute break-out.
LIVE_TAG = re.compile(r"<\s*(script|img|svg|iframe|a|style|math|object|embed|link|meta|form)\b",
                      re.I)


def _harmless(rendered: str, where: str) -> None:
    assert not LIVE_TAG.search(rendered), "%s: live tag in %r" % (where, rendered)


def _attribute_values(rendered: str):
    """Yield (name, value) for every quoted attribute, as a browser would split them."""
    for match in re.finditer(r"<[a-zA-Z][^<>]*>", rendered):
        tag = match.group(0)
        for name, _q, value in re.findall(r"([a-zA-Z\-]+)\s*=\s*(['\"])(.*?)\2", tag):
            yield name.lower(), value


def _no_event_handlers(rendered: str, where: str) -> None:
    for name, _value in _attribute_values(rendered):
        assert not name.startswith("on"), "%s: event handler %s in %r" % (where, name, rendered)


# ------------------------------------------------------------------ 1. the encoder
def test_01_text_encodes_every_payload_as_text():
    for payload in PAYLOADS:
        out = SAFE.text(payload)
        assert "<" not in out and ">" not in out, out
        _harmless(out, "text")
    assert SAFE.text(None) == ""
    assert SAFE.text("Lin & Dan") == "Lin &amp; Dan"
    assert SAFE.text("O'Brien") == "O'Brien", "apostrophes stay readable between tags"


def test_02_attr_cannot_break_out_of_either_quote_style():
    for payload in PAYLOADS:
        out = SAFE.attr(payload)
        assert "'" not in out and '"' not in out and "<" not in out and "`" not in out, out
        for template in ("<span title='%s'>x</span>", '<span title="%s">x</span>'):
            rendered = template % out
            _no_event_handlers(rendered, "attr")
            assert len(list(_attribute_values(rendered))) == 1, rendered


def test_03_url_allows_only_http_https_and_relative():
    refused = ("javascript:alert(1)", "JaVaScRiPt:alert(1)", "java\tscript:alert(1)",
               " javascript:alert(1)", "data:text/html,<script>alert(1)</script>",
               "vbscript:msgbox(1)", "file:///etc/passwd", "//evil.example/x",
               "java\nscript:alert(1)")
    for value in refused:
        assert SAFE.url(value) == "", value
    assert SAFE.url("https://example.org/a?b=1&c=2") == "https://example.org/a?b=1&amp;c=2"
    assert SAFE.url("/reports/1") == "/reports/1"
    assert SAFE.url("?section=players") == "?section=players"
    assert '"' not in SAFE.url('https://example.org/"onmouseover="x')
    assert SAFE.url(None) == ""


def test_04_css_token_cannot_carry_markup():
    assert SAFE.css("ok") == "ok"
    out = SAFE.css("ok' onload='alert(1)")
    assert "'" not in out and "=" not in out and "(" not in out


def test_05_markdown_text_cannot_open_links_images_or_tags():
    out = SAFE.md("[click](javascript:alert(1)) ![p](http://tracker.invalid/p.png) <b>x</b>")
    assert "](" not in out.replace("\\]\\(", "") and "\\[" in out and "\\!" in out
    assert "\\<b\\>" in out


def test_06_fragment_keeps_own_markup_and_neutralises_the_rest():
    badge = '<span class="sbadge" style="background:#1a7f37">🟢 MEASURED</span>'
    kept = SAFE.fragment(badge)
    assert kept == "<span class='sbadge' style='background:#1a7f37'>🟢 MEASURED</span>", kept
    assert SAFE.fragment("<b>Court</b><br>ok") == "<b>Court</b><br>ok"
    for payload in PAYLOADS:
        out = SAFE.fragment(payload)
        _harmless(out, "fragment")
        _no_event_handlers(out, "fragment")
    assert "onclick" not in SAFE.fragment("<b onclick='alert(1)'>x</b>")
    assert "url" not in SAFE.fragment("<div style='background:url(javascript:alert(1))'>x</div>")
    assert "expression" not in SAFE.fragment("<span style='width:expression(alert(1))'>x</span>")
    assert SAFE.fragment("3 < 4 & 5 > 2") == "3 &lt; 4 &amp; 5 &gt; 2"


# ------------------------------------------------------------------ 2. the builders
def test_07_metric_card_encodes_label_value_caption_and_icon():
    from streamlit_app.dashboard.components import metric_card as MC
    for payload in PAYLOADS:
        out = MC.html(payload, payload, payload, True, None, payload)
        _harmless(out, "metric_card")
        _no_event_handlers(out, "metric_card")
    plain = MC.html("Distance", "151.27 m", "🏃", True, None, "measured")
    assert "<div class='k'>🏃 Distance</div>" in plain and "151.27 m" in plain


def test_08_player_card_encodes_a_stored_display_name():
    from streamlit_app.dashboard.components import player_card as PC
    bundle = {"name": {"track_id": "S1"}, "cells": {}}
    for payload in PAYLOADS:
        out = PC.html(bundle, None, None, payload)
        _harmless(out, "player_card")
        _no_event_handlers(out, "player_card")
        assert SAFE.text(payload) in out


def test_09_player_card_encodes_a_stored_appearance_colour():
    from streamlit_app.dashboard.components import player_card as PC
    hostile = "<img src=x onerror=alert(1)>"
    index = {"S1": {"source": "APPEARANCE", "color": hostile, "display": "A"}}
    described = PC.descriptor("S1", index, None)
    out = PC.html({"name": {"track_id": "S1"}, "cells": {}}, index, None, "A")
    if hostile.title() in described:
        assert hostile.title() not in out, "a stored colour reached the card as markup"
    _harmless(out, "player_card descriptor")


def test_10_quality_badge_comparison_insight_and_empty_state_encode():
    from streamlit_app.dashboard.components import comparison_card as CC
    from streamlit_app.dashboard.components import insight_card as IN
    from streamlit_app.dashboard.components import quality_badge as QB
    for payload in PAYLOADS:
        for out, where in (
                (QB.html(payload), "quality_badge"),
                (IN.card(payload, payload, [payload, payload], payload, payload), "insight_card"),
                (CC._bar(payload, {"available": True, "raw_value": 1.0,
                                   "display_value": payload}, 2.0, payload), "bar"),
                (CC._bar(payload, {"available": False, "status": payload}, None, ""),
                 "bar-absent")):
            _harmless(out, where)
            _no_event_handlers(out, where)


def test_11_legacy_badge_dot_and_table_cells_encode():
    from streamlit_app.ui import status_badges as SB
    for payload in PAYLOADS:
        for out, where in ((SB.badge(payload), "badge"), (SB.dot(payload), "dot")):
            _harmless(out, where)
            _no_event_handlers(out, where)
    # a real badge survives the table's allow-list filter and stays a badge
    kept = SAFE.fragment(SB.badge("MEASURED"))
    assert kept.startswith("<span class='sbadge' style='background:") and "MEASURED" in kept


# ------------------------------------------------------------------ 3. rendered pages
def _render(function, **environment):
    from streamlit.testing.v1 import AppTest
    os.environ["HARDEN_ROOT"] = ROOT
    for key, value in environment.items():
        os.environ[key] = value
    at = AppTest.from_function(function, default_timeout=120)
    at.run()
    assert not at.exception, at.exception
    return "\n".join(m.value for m in at.markdown)


def _stored_name_app():
    """A stored display name reaching the cards a second viewer would open (stored XSS)."""
    import os
    import sys
    sys.path.insert(0, os.environ["HARDEN_ROOT"])
    from streamlit_app.dashboard.components import comparison_card as CC
    from streamlit_app.dashboard.components import empty_state as ES
    from streamlit_app.dashboard.components import metric_card as MC
    from streamlit_app.dashboard.components import player_card as PC
    from streamlit_app.dashboard.pillars import pillar_layout as PL
    name = os.environ["HARDEN_NAME"]
    PC.render({"name": {"track_id": "S1"}, "cells": {}}, None, None, name=name)
    MC.fact("Player", name, "👤", caption=name)
    CC.versus(name, "A", name, name, "B", name)
    PL.header(name, name, "👤")
    PL.visual_heading(name)
    PL.note(name)
    ES.block("🏸", name, name)


def _reflected_question_app():
    """A question typed into the coach pillar, echoed back on the same render (reflected)."""
    import os
    import sys
    sys.path.insert(0, os.environ["HARDEN_ROOT"])
    import streamlit as st
    from streamlit_app.services import output_safety as SAFE
    question = os.environ["HARDEN_NAME"]
    # the exact statement coach_dashboard.py renders for the live question
    st.markdown(f"<div class='bd-msg user'><div class='who'>👤</div>"
                f"<div class='body'>{SAFE.text(question)}</div></div>", unsafe_allow_html=True)


def test_12_a_stored_hostile_display_name_renders_as_text_on_every_shared_component():
    for payload in PAYLOADS:
        page = _render(_stored_name_app, HARDEN_NAME=payload)
        _harmless(page, "stored")
        _no_event_handlers(page, "stored")
        assert SAFE.text(payload) in page


def test_13_the_live_coach_question_is_encoded_in_the_pillar_source():
    source = open(os.path.join(ROOT, "streamlit_app", "dashboard", "pillars",
                               "coach_dashboard.py"), encoding="utf-8").read()
    assert "<div class='body'>{SAFE.text(question)}</div>" in source
    assert "<div class='body'>{question}</div>" not in source
    page = _render(_reflected_question_app, HARDEN_NAME=PAYLOADS[1])
    _harmless(page, "reflected")


# ------------------------------------------------------------------ 4. the static audit
def test_14_no_unreviewed_html_sink_in_any_editable_dashboard_file():
    from evaluation.security import html_sink_audit as AUDIT
    rows = AUDIT.scan()
    still_open = [r for r in rows if r["verdict"] == "OPEN"]
    assert not still_open, "unencoded HTML sinks:\n" + "\n".join(
        "%s:%d %s" % (r["file"], r["line"], r["expression"]) for r in still_open)
    assert len({r["file"] for r in rows}) >= 54, "the audit must still see every dashboard file"


def test_15_every_reviewed_entry_still_matches_a_real_sink():
    """A reviewed exemption that no longer matches code is stale and must be removed."""
    from evaluation.security import html_sink_audit as AUDIT
    rows = AUDIT.scan()
    used = {(r["file"], r["expression"]) for r in rows if r["verdict"] in ("REVIEWED",
                                                                         "OWNER_HELD")}
    review = json.load(open(os.path.join(ROOT, "evaluation", "security",
                                         "html_sink_review.json"), encoding="utf-8"))
    for table in ("reviewed", "owner_held"):
        for file_name, expressions in review[table].items():
            for expression in expressions:
                assert (file_name, expression) in used, "stale review entry: %s %s" % (
                    file_name, expression)


def test_16_owner_held_sinks_are_only_in_files_with_the_owners_uncommitted_changes():
    """Nothing may be parked as owner-held unless the file really was the owner's to change."""
    review = json.load(open(os.path.join(ROOT, "evaluation", "security",
                                         "html_sink_review.json"), encoding="utf-8"))
    allowed = {"streamlit_app/dashboard/components/navigation.py",
               "streamlit_app/dashboard/views/players.py"}
    assert set(review["owner_held"]) <= allowed, set(review["owner_held"]) - allowed

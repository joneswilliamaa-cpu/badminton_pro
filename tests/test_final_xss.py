"""
The last dashboard injection points (BADMINTON-PRODUCTION-READINESS-003, phase A1).

Three values in two owner-held files (the player page title and descriptor, the sidebar file
name in a title attribute and in text) plus one found in this round (the compact player card
on the Comparison page, which the static audit had trusted as an encoding builder).

The page tests render the REAL dashboard entry script on the synthetic singles analysis, with a
hostile display name written to a temporary name store and a hostile stored file name. They
check the HTML string Streamlit is handed; no browser is driven.
"""
from __future__ import annotations

import copy
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import output_safety as SAFE                 # noqa: E402

# Every name is at most 48 characters: the name store keeps no more than that.
NAMES = (
    "<script>alert(1)</script>",
    "<img src=x onerror=alert(1)>",
    "<svg onload=alert(1)>",
    "'><img src=x onerror=alert(1)>",
    "\"><svg/onload=alert(1)>",
    "x' onmouseover='alert(1)",
    "</h1><script>alert(1)</script>",
    "<a href=\"javascript:alert(1)\">x</a>",
)
ENCODED = (
    "&lt;script&gt;alert(1)&lt;/script&gt;",            # already encoded once
    "&amp;lt;script&amp;gt;alert(1)",                    # encoded twice
    "%3Cscript%3Ealert(1)%3C/script%3E",                 # percent-encoded
    "%253Cscript%253Ealert(1)",                          # percent-encoded twice
    "&#60;img src=x onerror=alert(1)&#62;",              # numeric references
    "&#x3C;svg onload=alert(1)&#x3E;",
)
UNUSUAL = (
    "<scr\tipt>alert(1)</scr\tipt>",
    "<​script>alert(1)</script>",                   # zero-width space
    "＜script＞alert(1)",                        # full-width brackets
    "<img src=x onerror=alert(1)>",            # no-break spaces
    "<img\nsrc=x\nonerror=alert(1)>",
    "‮<script>alert(1)</script>",                   # right-to-left override
    "<SCRIPT>alert(1)</SCRIPT>",
)
LIVE_TAG = re.compile(r"<\s*(script|img|svg|iframe|a|style|math|object|embed|link|meta|form|h1)\b"
                      r"[^>]*(alert|onerror|onload|javascript)", re.I | re.S)


def _tags(rendered):
    return re.findall(r"<[a-zA-Z][^<>]*>", rendered)


def _harmless(rendered, where):
    assert not LIVE_TAG.search(rendered), "%s: live markup in %r" % (where, rendered[:400])
    for tag in _tags(rendered):
        for name, _q, value in re.findall(r"([a-zA-Z\-:]+)\s*=\s*(['\"])(.*?)\2", tag):
            assert not name.lower().startswith("on"), "%s: event handler in %r" % (where, tag)
            if name.lower() in ("href", "src", "action", "formaction", "xlink:href"):
                assert "script:" not in value.lower(), "%s: script URL in %r" % (where, tag)


# ------------------------------------------------------------------ the encoder, wider inputs
def test_01_encoded_and_double_encoded_payloads_are_never_decoded():
    for payload in ENCODED:
        text, attr = SAFE.text(payload), SAFE.attr(payload)
        assert "<" not in text and "<" not in attr
        # the ampersand of an existing reference is itself encoded, so a browser shows the
        # reference as typed instead of turning it back into markup
        if "&" in payload:
            assert "&amp;" in text and "&amp;" in attr, payload
        assert SAFE.text(text) != text or "&" not in text


def test_02_unusual_whitespace_and_unicode_cannot_form_a_tag():
    for payload in UNUSUAL + NAMES:
        for out, where in ((SAFE.text(payload), "text"), (SAFE.attr(payload), "attr")):
            assert "<" not in out and ">" not in out, (where, payload)
        fragment = SAFE.fragment("<b>%s</b>" % payload)
        _harmless(fragment, "fragment")


def test_03_an_attribute_value_cannot_break_out_of_either_quote():
    for payload in NAMES + UNUSUAL:
        value = SAFE.attr(payload)
        assert "'" not in value and '"' not in value and "`" not in value, payload
        for quote in ("'", '"'):
            tag = "<div title=%s%s%s>x</div>" % (quote, value, quote)
            assert len(_tags(tag)) == 1, tag
            _harmless(tag, "attribute")


def test_04_url_scheme_injection_is_refused():
    for hostile in ("javascript:alert(1)", " JaVaScRiPt:alert(1)", "java\tscript:alert(1)",
                    "data:text/html,<script>alert(1)</script>", "vbscript:msgbox(1)",
                    "\u0001javascript:alert(1)", "//evil.invalid/x", "file:///etc/passwd"):
        out = SAFE.url(hostile)
        assert "script:" not in out.lower() and not out.lower().startswith(("data:", "file:", "//")), \
            (hostile, out)
    assert SAFE.url("https://example.invalid/a?b=1").startswith("https://")


# ------------------------------------------------------------------ the builders
def test_05_the_compact_player_card_encodes_name_descriptor_and_value():
    from streamlit_app.dashboard.components import player_card as PC
    for payload in NAMES + UNUSUAL + ENCODED:
        index = {"by_track": {"S1": {"source": "APPEARANCE", "color": payload, "display": "A"}}}
        bundle = {"name": {"track_id": "S1"},
                  "cells": {PC.PRIMARY: {"display_value": payload, "value": 1.0,
                                         "evidence_status": payload}}}
        out = PC.select_card(bundle, index, None, payload)
        _harmless(out, "select_card")
        assert payload not in out or "<" not in payload, "the raw payload reached the card"
        assert SAFE.text(payload) in out


def test_06_the_stat_row_encodes_stored_measurement_text():
    from streamlit_app.dashboard.pillars import player_analytics as PA
    for payload in NAMES:
        cells = {key: {"display_value": payload, "value": payload, "unit": payload,
                       "evidence_status": payload, "absence": payload, "reason": payload}
                 for key, _icon in PA.HEADLINE}
        _harmless(PA.stat_row({"cells": cells}), "stat_row")


def test_07_every_builder_the_audit_trusts_is_exercised_with_a_payload():
    """The audit accepts a call to a listed builder without reading it. Each must be proven."""
    from evaluation.security import html_sink_audit as AUDIT
    from streamlit_app.dashboard.components import comparison_card as CC
    from streamlit_app.dashboard.components import insight_card as IN
    from streamlit_app.dashboard.components import metric_card as MC
    from streamlit_app.dashboard.components import player_card as PC
    from streamlit_app.dashboard.components import quality_badge as QB
    from streamlit_app.dashboard.pillars import player_analytics as PA
    from streamlit_app.ui import status_badges as SB
    p = NAMES[1]
    bundle = {"name": {"track_id": "S1"}, "cells": {}}
    proven = {
        "MC.html(": MC.html(p, p, p, caption=p), "html(": MC.html(p, p, p, caption=p),
        "QB.html(": QB.html(p), "PC.html(": PC.html(bundle, None, None, p),
        "PC.select_card(": PC.select_card(bundle, None, None, p),
        "SB.badge(": SB.badge(p), "SB.dot(": SB.dot(p),
        "IN.card(": IN.card(p, p, [p], p, p), "card(": IN.card(p, p, [p], p, p),
        "stat_row(": PA.stat_row({"cells": {}}),
        "_bar(": CC._bar(p, {"available": True, "raw_value": 1.0, "display_value": p}, 2.0, p),
    }
    assert set(AUDIT.BUILDERS) == set(proven), "a trusted builder has no behavioural proof: %s" % (
        set(AUDIT.BUILDERS) ^ set(proven))
    for name, out in proven.items():
        _harmless(out, name)


# ------------------------------------------------------------------ the two owner files, source
def test_08_the_vulnerable_statements_are_gone_from_both_files():
    players = open(os.path.join(ROOT, "streamlit_app", "dashboard", "views", "players.py"),
                   encoding="utf-8").read()
    app = open(os.path.join(ROOT, "streamlit_app", "dashboard", "app.py"), encoding="utf-8").read()
    assert "{label}</h1>" not in players and "{SAFE.text(label)}</h1>" in players
    assert "f\"{PC.descriptor(track" not in players
    assert "SAFE.text(PC.descriptor(track, ctx['index'], ST.position_for(ctx, track)))" in players
    assert "title='{os.path.basename(" not in app and "f\"{name}</div>\"" not in app
    assert "title='{SAFE.attr(os.path.basename(str(analysis.get('video') or '')))}'" in app
    assert "{SAFE.text(name)}</div>" in app


def test_09_the_static_audit_holds_no_exploitable_owner_entry():
    import json
    review = json.load(open(os.path.join(ROOT, "evaluation", "security", "html_sink_review.json"),
                            encoding="utf-8"))
    assert "streamlit_app/dashboard/views/players.py" not in review["owner_held"]
    for file_name, entries in review["owner_held"].items():
        for expression, why in entries.items():
            assert not why.startswith("EXPLOITABLE"), (file_name, expression)
    from evaluation.security import html_sink_audit as AUDIT
    assert not [r for r in AUDIT.scan() if r["verdict"] == "OPEN"]


# ------------------------------------------------------------------ the real pages
_STATE = {}


def _setup():
    if _STATE:
        return _STATE
    from evaluation.benchmarks import ai_coach as ACB
    from streamlit_app.services import player_display_service as PDS
    folder = tempfile.mkdtemp(prefix="final_xss_")
    analysis, _truth, ctx = ACB._setup(folder)
    _STATE.update(analysis=analysis, ctx=ctx, real_store=PDS.STORE,
                  store=os.path.join(folder, "player_names.json"))
    return _STATE


def _render(key, analysis, name=None, select=None):
    """The real entry script, with the name store redirected to a temporary file."""
    from streamlit.testing.v1 import AppTest
    from evaluation.benchmarks import dashboard_views as DV
    from streamlit_app.dashboard.components import navigation as NAV
    from streamlit_app.services import dashboard_state as DSTATE
    from streamlit_app.services import player_display_service as PDS
    state = _setup()
    PDS.STORE = state["store"]
    try:
        if os.path.exists(state["store"]):
            os.remove(state["store"])
        if name is not None:
            saved = PDS.assign_name(analysis, "S1", name)
            assert saved["saved"] and saved["name"], saved
            assert PDS.assigned_names(analysis).get("S1") == saved["name"], "not read back"
        at = AppTest.from_file(DV.APP, default_timeout=600)
        at.session_state[NAV.STATE_KEY] = key
        at.session_state["analysis"] = analysis
        if select:
            DSTATE.set_value(at.session_state, "bd_player", select, analysis)
        at.run()
        assert not at.exception, [str(e.value)[:300] for e in at.exception]
        # Only elements Streamlit is told to treat as HTML. Plain Markdown, captions and
        # info boxes show a tag as text, so a raw name there is not an injection.
        return "\n".join(str(e.value) for e in at.markdown
                         if getattr(getattr(e, "proto", None), "allow_html", False))
    finally:
        PDS.STORE = state["real_store"]


def test_10_a_stored_hostile_name_is_text_in_the_player_page_title():
    analysis = _setup()["analysis"]
    for payload in (NAMES[0], NAMES[1], NAMES[3], NAMES[6]):
        page = _render("players", analysis, name=payload, select="S1")
        assert "<h1 class='bd-title'>" in page, "the player detail screen was not rendered"
        title = re.search(r"<h1 class='bd-title'>(.*?)</h1>", page, re.S).group(1)
        assert SAFE.text(payload) in title, (payload, title)
        assert "<" not in title, title
        _harmless(page, "players page")


def test_11_a_stored_hostile_name_is_text_on_the_comparison_and_roster_pages():
    analysis = _setup()["analysis"]
    payload = NAMES[1]
    for key in ("compare", "players", "overview", "performance"):
        page = _render(key, analysis, name=payload)
        assert page, "%s rendered no HTML block" % key
        assert payload not in page, "%s hands the raw payload to an HTML sink" % key
        _harmless(page, key)


def test_12_a_hostile_stored_file_name_cannot_leave_the_sidebar_title_attribute():
    state = _setup()
    for hostile in ("x' onmouseover='alert(1) y.mp4", "a'><img src=x onerror=alert(1)>.mp4",
                    "<script>alert(1)</script>.mp4", "&lt;svg onload=alert(1)&gt;.mp4"):
        analysis = copy.deepcopy(state["analysis"])
        analysis["video"] = os.path.join(os.path.dirname(str(analysis.get("video") or "x")), hostile)
        page = _render("overview", analysis)
        assert "Analysis ready" in page
        block = re.search(r"Analysis ready</div>(<div class='bd-dim'.*?</div>)", page, re.S)
        assert block, "the sidebar status was not rendered"
        tags = _tags(block.group(1))
        assert len(tags) == 1, "the file name opened a tag: %r" % block.group(1)
        # the page shows the base name, so a "/" inside the payload shortens it
        assert SAFE.attr(os.path.basename(analysis["video"])) in tags[0]
        _harmless(block.group(1), "sidebar")


def test_13_the_real_name_store_was_not_written():
    import json
    state = _setup()
    real = state["real_store"]
    if os.path.exists(real):
        stored = json.dumps(json.load(open(real, encoding="utf-8")))
        for payload in NAMES:
            assert payload not in stored

"""
Round 004 (A1/A2): does any hostile stored value reach an EXECUTABLE HTML context on any of the
25 dashboard pages?

Extends `stored_name_probe.py` (one payload) to the brief's payload classes. Each run stores two
payloads as the two players' display names (the user-controlled values the pages render most),
renders the real entry script for every page on the synthetic analysis, and inspects every
element. An element whose proto has allow_html = True is an HTML sink; Markdown, captions and
info boxes render a tag as text.

A payload is an INJECTION when, inside an HTML sink:
    markup payloads     the raw payload appears where it can execute: anywhere, if it carries
                        '<'; inside an open attribute, if it relies on a quote (a quote in
                        element text is only a character)
    URL payloads        a `href=` / `src=` / `action=` attribute holds `javascript:`
Raw text in non-HTML elements is recorded separately (it is shown as text, not executed).

    python evaluation/security/hostile_value_probe.py [--out FILE]
"""
import json
import os
import re
import sys
import tempfile
import time

sys.path.insert(0, os.getcwd())
from streamlit.testing.v1 import AppTest                                 # noqa: E402
from evaluation.benchmarks import ai_coach as ACB, dashboard_views as DV  # noqa: E402
from streamlit_app.dashboard.components import navigation as NAV         # noqa: E402
from streamlit_app.services import dashboard_state as DSTATE, player_display_service as PDS  # noqa

PAYLOADS = [
    ("script_tag", "<script>alert(1)</script>", "markup"),
    ("attribute_break_double", '"><img src=x onerror=alert(2)>', "markup"),
    ("attribute_break_single", "' onmouseover='alert(3)' x='", "markup"),
    ("javascript_url", "javascript:alert(4)", "url"),
    ("anchor_javascript", '<a href="javascript:alert(5)">x</a>', "markup"),
    ("unicode_controls", "‮<b>rtl</b>​\U0001F600", "markup"),
    ("long_string", "<b>" * 300, "markup"),
    ("empty", "", "empty"),
]
URL_ATTR = re.compile(r"(?:href|src|action|formaction)\s*=\s*[\"']?\s*javascript:", re.I)
KINDS = ("markdown", "caption", "title", "header", "subheader", "info", "warning", "error",
         "success", "text", "code")


def _executable(value, payload):
    """
    Is a raw occurrence of the payload executable here? A payload carrying '<' can open a tag
    wherever it lands. A quote-only payload can only matter inside an attribute that is open
    at that point (an odd number of quotes since the last '<' with no '>' after it); in
    element text a quote is just a character.
    """
    start = 0
    while True:
        i = value.find(payload, start)
        if i < 0:
            return False
        if "<" in payload:
            return True
        before = value[:i]
        tag = before[before.rfind("<"):] if "<" in before else ""
        if tag and ">" not in tag and (tag.count("'") % 2 == 1 or tag.count('"') % 2 == 1):
            return True
        start = i + 1


def _render(key, analysis, select):
    at = AppTest.from_file(DV.APP, default_timeout=600)
    at.session_state[NAV.STATE_KEY] = key
    at.session_state["analysis"] = analysis
    if select:
        DSTATE.set_value(at.session_state, "bd_player", select, analysis)
    at.run()
    return at


def run(out_path):
    folder = tempfile.mkdtemp(prefix="probe004_")
    analysis, _t, _ctx = ACB._setup(folder)
    real = PDS.STORE
    PDS.STORE = os.path.join(folder, "names.json")
    rows, stored = [], {}
    try:
        pairs = [PAYLOADS[i:i + 2] for i in range(0, len(PAYLOADS), 2)]
        for pair in pairs:
            if os.path.exists(PDS.STORE):
                os.remove(PDS.STORE)
            active = []
            for (name, payload, kind), track in zip(pair, ("S1", "S2")):
                result = PDS.assign_name(analysis, track, payload)
                stored[name] = {"saved": bool(result.get("saved")),
                                "refused": result.get("refused"),
                                "stored_as": result.get("name")}
                if result.get("saved") and payload:
                    active.append((name, payload, kind))
            for key in NAV.KEYS:
                for select in ((None, "S1") if key == "players" else (None,)):
                    at = _render(key, analysis, select)
                    for name, payload, kind in active:
                        injected, raw_text = 0, 0
                        for element_kind in KINDS:
                            for element in getattr(at, element_kind):
                                value = str(element.value)
                                sink = getattr(getattr(element, "proto", None),
                                               "allow_html", None) is True
                                if kind == "markup" and payload in value:
                                    if sink and _executable(value, payload):
                                        injected += 1
                                    else:
                                        raw_text += 1
                                if kind == "url" and sink and URL_ATTR.search(value):
                                    injected += 1
                        rows.append({"page": key, "selected": select, "payload": name,
                                     "exceptions": len(at.exception),
                                     "injected_in_html_sink": injected,
                                     "raw_in_text_elements": raw_text})
                    print(key, select, [(r["payload"], r["injected_in_html_sink"])
                                        for r in rows[-len(active):]], flush=True)
    finally:
        PDS.STORE = real
    result = {"probe": "hostile_value_probe", "data_kind": "SYNTHETIC",
              "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
              "pages": len(NAV.KEYS), "payloads": [p[0] for p in PAYLOADS],
              "stored": stored, "renders": len(rows),
              "injections_in_html_sinks": sum(r["injected_in_html_sink"] for r in rows),
              "pages_with_exceptions": sorted({r["page"] for r in rows if r["exceptions"]}),
              "rows": rows}
    json.dump(result, open(out_path, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    return result


if __name__ == "__main__":
    out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else \
        os.path.join("evaluation", "results", "hostile_value_probe.json")
    r = run(out)
    print(json.dumps({k: v for k, v in r.items() if k != "rows"}, indent=1, ensure_ascii=False))

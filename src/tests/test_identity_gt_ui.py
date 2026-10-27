"""
Identity ground truth - the review screen (brief sections 9-10, 26: browser reload leakage).

Runs identity_gt_app/app.py through Streamlit's AppTest against a sandbox store (fake TEST
principals, scripted answers). Everything the screen renders is scanned from the element tree,
so "absent" means absent from what a reviewer's browser would receive, not merely hidden.
"""
from __future__ import annotations

import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import identity_gt_fixtures as F                                         # noqa: E402
from _runner import main                                                 # noqa: E402
from src.identity_gt import schema as S                                  # noqa: E402

APP = os.path.join(ROOT, "identity_gt_app", "app.py")
_W = {}


def world():
    if "w" not in _W:
        w = F.World()
        s = w.session()
        it = s["items"][0]
        seg = F.whole(it, "PLAYER_2")
        seg[0]["note"] = "A-PRIVATE-NOTE"
        w.svc.submit(s["a"], it["item_id"], seg)
        os.environ["IDENTITY_GT_ROOT"] = w.root
        os.environ["IDENTITY_GT_REGISTRY"] = w.registry
        _W.update(w=w, s=s)
    return _W["w"], _W["s"]


def run(token=None, query=None, item=None):
    import streamlit as st
    from streamlit.testing.v1 import AppTest
    world()
    st.cache_resource.clear()
    at = AppTest.from_file(APP, default_timeout=180)
    for k, v in (query or {}).items():
        at.query_params[k] = v
    if token:
        at.session_state["igt_token"] = token
    if item:
        at.session_state["igt_item"] = item
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def dump(at) -> str:
    """Every element the page rendered, as protobuf text."""
    out = []

    def walk(node):
        proto = getattr(node, "proto", None)
        if proto is not None:
            out.append(str(proto))
        for ch in (getattr(node, "children", None) or {}).values():
            walk(ch)

    walk(at._tree)
    return "\n".join(out)


def test_u01_isolation_sign_in_required():
    w, s = world()
    at = run()
    text = dump(at)
    assert "Access token" in text and "Sign in" in text
    for leak in ("Tracker segment", s["items"][0]["track_segment_id"], "A-PRIVATE-NOTE",
                 "PLAYER_2"):
        assert leak not in text, leak


def test_u02_isolation_query_params_ignored():
    w, s = world()
    at = run(query={"token": s["b"], "reviewer_id": F.A_ID, "assignment_id": s["a_asg"],
                    "role": "ADMIN", "session_id": s["sid"]})
    text = dump(at)
    assert "Access token" in text and "Tracker segment" not in text
    assert "A-PRIVATE-NOTE" not in text


def test_u03_model_output_absent_from_primary_screen():
    w, s = world()
    at = run(token=s["a"])
    text = dump(at)
    assert "Tracker segment" in text and "You are creating human ground truth" in text
    for leak in F.MODEL_STRINGS + ("V6P", "purity", "PURITY", "ReID", "reid", "OCR",
                                   "player_identity_confidence", "global_player_id"):
        assert leak not in text, leak
    for word in ("PLAYER_1", "UNKNOWN", "OFF_COURT", "TRANSITION", "LOCK REVIEW"):
        assert word in text, word


def test_u04_isolation_browser_reload_and_second_reviewer():
    w, s = world()
    first = s["items"][0]["item_id"]
    at_a = run(token=s["a"], item=first)
    assert "A-PRIVATE-NOTE" in dump(at_a)                         # A sees their own note
    reload = run()                                                # same browser, reloaded
    assert "Access token" in dump(reload) and "A-PRIVATE-NOTE" not in dump(reload)
    w.svc.start(s["b"])
    at_b = run(token=s["b"], item=first)                          # B, same item
    tb = dump(at_b)
    assert "Tracker segment" in tb
    assert "A-PRIVATE-NOTE" not in tb and F.A_ID not in tb and s["a_asg"] not in tb


def test_u05_adjudicator_waits_without_seeing_anything():
    w, s = world()
    at = run(token=s["c"])
    text = dump(at)
    assert "Nothing to adjudicate yet" in text
    for leak in ("A-PRIVATE-NOTE", "Reviewer A:", "PLAYER_2", s["a_asg"]):
        assert leak not in text, leak


def test_u06_isolation_app_is_outside_streamlit_app_and_single_page():
    app_dir = os.path.dirname(APP)
    assert os.path.basename(app_dir) == "identity_gt_app"
    assert not os.path.exists(os.path.join(app_dir, "pages"))
    src = open(APP, encoding="utf-8").read()
    assert 'position="hidden"' in src and "query_params" not in src
    mods = set()
    for n in ast.walk(ast.parse(src)):
        if isinstance(n, ast.ImportFrom) and n.module:
            mods.add(n.module)
        elif isinstance(n, ast.Import):
            mods |= {a.name for a in n.names}
    assert not [m for m in mods if m.startswith(("streamlit_app", "src.identity.",
                                                 "src.components"))], mods


def test_u07_wrong_token_refused():
    w, s = world()
    at = run()
    at.text_input[0].set_value("igt_" + "1" * 16 + "." + "x" * 43)
    at.button[0].click()
    at.run()
    text = dump(at)
    assert "Sign-in failed" in text and "Tracker segment" not in text


def test_u08_model_output_absent_from_adjudication_screen():
    w = F.World()
    try:
        import streamlit as st
        from streamlit.testing.v1 import AppTest
        s = w.session()
        F.locked(w, s, {it["item_id"]: F.whole(it, "PLAYER_1") for it in s["items"]},
                 {it["item_id"]: F.whole(it, "PLAYER_2") for it in s["items"]})
        w.svc.start_adjudication(w.admin, s["sid"])
        old = os.environ.get("IDENTITY_GT_ROOT"), os.environ.get("IDENTITY_GT_REGISTRY")
        os.environ["IDENTITY_GT_ROOT"], os.environ["IDENTITY_GT_REGISTRY"] = w.root, w.registry
        try:
            st.cache_resource.clear()
            at = AppTest.from_file(APP, default_timeout=180)
            at.session_state["igt_token"] = s["c"]
            at.run()
            assert not at.exception
            text = dump(at)
        finally:
            os.environ["IDENTITY_GT_ROOT"], os.environ["IDENTITY_GT_REGISTRY"] = old
            st.cache_resource.clear()
        assert "Reviewer A:" in text and "Reviewer B:" in text and "Rationale" in text
        for leak in F.MODEL_STRINGS + ("V6P", "PURITY", "reid", "OCR"):
            assert leak not in text, leak
    finally:
        w.close()


if __name__ == "__main__":
    try:
        main(globals(), "identity_gt_ui")
    finally:
        if "w" in _W:
            _W["w"].close()

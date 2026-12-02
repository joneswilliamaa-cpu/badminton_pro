"""
Regression test: the coach chat never renders the user's question or the coach's sentences as
HTML (defect D3, BADMINTON-FULL-VALIDATION-001).

Both chat renderers build HTML with st.markdown(unsafe_allow_html=True). Streamlit renders that
markdown through rehype-raw WITHOUT DOMPurify (only st.html sanitises), so an unescaped question
such as `<img src=x onerror=...>` or `<iframe ...>` reached the page as markup. The question is
typed by whoever uses the dashboard, which the Docker image serves on 0.0.0.0.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit.testing.v1 import AppTest                                 # noqa: E402

HOSTILE = "<img src=x onerror=alert(1)><iframe src='https://example.invalid'></iframe>"


def _view_app():
    import os
    import sys
    sys.path.insert(0, os.environ["FULLVAL_ROOT"])
    from streamlit_app.dashboard.views import ai_coach as V
    V._render_turn({}, {"id": 1, "question": os.environ["FULLVAL_Q"],
                        "sentences": ["<b>bold?</b> & 3 < 4"]})


def _pillar_app():
    import os
    import sys
    sys.path.insert(0, os.environ["FULLVAL_ROOT"])
    from streamlit_app.dashboard import state as ST
    from streamlit_app.dashboard.pillars import coach_dashboard as CD
    from streamlit_app.services import coach_conversation_service as CC
    ST.set_value(CC.HISTORY_KEY, [{"question": os.environ["FULLVAL_Q"],
                                   "sentences": ["<b>bold?</b> & 3 < 4"], "model_used": False}],
                 None)
    CD._chat_history({"analysis": None})


def _bodies(app):
    os.environ["FULLVAL_ROOT"] = ROOT
    os.environ["FULLVAL_Q"] = HOSTILE
    at = AppTest.from_function(app, default_timeout=120)
    at.run()
    assert not at.exception, at.exception
    return [m.value for m in at.markdown]


def _check(bodies):
    joined = "\n".join(bodies)
    assert "<img" not in joined and "<iframe" not in joined, joined
    assert "&lt;img src=x onerror=alert(1)&gt;" in joined
    assert "<b>bold?</b>" not in joined and "&lt;b&gt;bold?&lt;/b&gt; &amp; 3 &lt; 4" in joined


def test_01_the_ai_coach_view_escapes_question_and_sentences():
    _check(_bodies(_view_app))


def test_02_the_coach_pillar_history_escapes_question_and_sentences():
    _check(_bodies(_pillar_app))

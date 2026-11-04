"""
courtside_viz - COURTSIDE-style visualization over THIS project's models and events.

An isolated package. It ports drawing ideas from COURTSIDE (jayclim/BadmintonAI, commit
5c356f05, MIT; notice in LICENSE_COURTSIDE.txt) and feeds them only from this project's own
perception records, contact/stroke results and diagnostics. It replaces no model, adds no
dependency, imports no Ultralytics/YOLO code, and enables nothing.

    court.py         the two court frames, the court gate, the mini-court
    adapter.py       records + events -> one view model (missing = UNAVAILABLE)
    render.py        pose skeleton, shuttle trail, contact marker, mini-court inset, replay
    orchestrator.py  permitted video -> the project's pipeline -> view -> annotated video
    app.py           a small viewer (Streamlit, port 8537)
"""
PACKAGE_VERSION = "courtside_viz/1"
COURTSIDE_SOURCE = {"repository": "https://github.com/jayclim/BadmintonAI",
                    "commit": "5c356f05cde0ed90c75316c133e0aba495e5232b",
                    "license": "MIT", "copyright": "Copyright (c) 2026 Jayden Lim"}

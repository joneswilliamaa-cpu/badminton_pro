"""
A stroke classifier for stable single-camera doubles, trained on the project's own footage.

    dataset.py    independently annotated events -> examples; the split by whole matches
    training.py   the gate, then the fit. Refused today; no data is read before the gate passes
    inference.py  the stroke of the ATTRIBUTED hitter, from that track's rows only
    features.py   that hitter's window, plus where the partner and both opponents stand
    rule_features.py, rules.py
                  an explainable RULE-BASED classifier of the same attributed hitter: declared
                  rules over measured evidence, no training, its own switch and its own output
                  block, kept apart from the model's so the two can be compared
    footage_evaluation.py
                  the real-footage evaluation of either, on the same events: gated by the
                  project's records, frozen before scoring, and blocked today

No checkpoint exists. See config/doubles_stroke_model.proposed.json for what was selected and why.
"""

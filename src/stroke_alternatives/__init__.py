"""
Alternative stroke classifiers (random forest, XGBoost, SVM, k-NN, prototype, few-shot, VLM track)
benchmarked against the existing neural models on the SAME canonical corpus, the SAME grouped
split, the SAME frozen 9-class mapping and the SAME metrics. Nothing here replaces the existing
pipeline; every classifier consumes the canonical corpus built by
src/stroke_multimodal/input_adapter.py from the unchanged [31, 104] feature builder.
"""

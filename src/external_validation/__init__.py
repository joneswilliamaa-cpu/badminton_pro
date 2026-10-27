"""
EXTERNAL BLIND VALIDATION of an already-trained, FROZEN stroke classifier.

Nothing in this package trains, fine-tunes, re-normalises, re-thresholds or re-selects a model.
External footage is temporary, kept under validation_external/, and never enters any training,
normalisation, calibration or selection artifact. Ground truth comes only from a human reviewer
and is kept in a file the inference step never opens.
"""

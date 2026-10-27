"""
BST (Badminton Stroke-type Transformer) as an isolated, DISABLED stroke-classification component.

    model.py           BST_CG_AP, vendored from the official repository (MIT, see LICENSE_BST.txt)
    labels.py          BST's own label spaces; never mapped onto production_9_class_v1
    preprocessing.py   exact ports of the upstream normalisation + this project's records
    segmentation.py    hit-anchored windows from existing contact events (upstream clip rules)
    classifier.py      BSTStrokeClassifier: config, checkpoint validation, inference, results

Nothing in the perception pipeline, the router or a dashboard imports this package.
config/bst_stroke_classifier.json ships `enabled: false` and no checkpoint.
"""

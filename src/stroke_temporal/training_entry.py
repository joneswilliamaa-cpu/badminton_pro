"""
The only sanctioned entry to nine-class stroke training (`stroke_training_entry/1`).

    guarded_training(train_fn)   runs `training_gate.evaluate()` FIRST. If the verdict is not
                                 READY_FOR_TRAINING, `train_fn` is never called - so no video,
                                 no label and no manifest content is loaded, and no weights can
                                 be written. When READY, `train_fn(provenance)` receives the
                                 dataset, contract, requirements, class-mapping, feature-contract
                                 and configuration hashes it must record with any checkpoint.

Data loading belongs INSIDE `train_fn`, after the gate. The legacy trainer `src/stroke/train.py`
trains the 12-class BFMD model from BFMD files and is NOT a nine-class entry point; nothing here
calls it.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Optional

from src.stroke_temporal import training_gate as TG

VERSION = "stroke_training_entry/1"


def guarded_training(train_fn: Callable[[Dict[str, Any]], Any], *,
                     paths: Optional[Dict[str, str]] = None,
                     readiness_paths: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    gate = TG.evaluate(paths, readiness_paths)
    if gate["verdict"] != "READY_FOR_TRAINING":
        return {"version": VERSION, "trained": False, "refused": True,
                "failing": gate["failing"], "gate": gate,
                "note": "refused before any data was loaded; no weights were created"}
    provenance = dict(gate["provenance"])
    result = train_fn(provenance)
    return {"version": VERSION, "trained": True, "refused": False,
            "provenance": provenance, "result": result}

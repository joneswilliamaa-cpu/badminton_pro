"""
Versioned input representations for the non-neural classifiers. All are DETERMINISTIC functions
of one canonical window (nothing is fitted here, so nothing can leak across partitions), and all
read only the 31 labelled frames.

    RAW_ENGINEERED/1        the [31, 104] window flattened to 3,224 values, named t-15..t+15
    TEMPORAL_STATISTICS/1   per feature: mean, std, min, max, first, last, pre-contact mean,
                            contact value, post-contact mean, slope, range (MEASURED frames only)
                            + the measured fraction (11 x 104 + 104 = 1,248)
    MULTIMODAL_SUMMARY/1    TEMPORAL_STATISTICS + the same statistics over the adapter's channels
                            that are NOT in the 104 (racket box x5, shuttle detector confidence).
                            A DIFFERENT MODALITY CONDITION: it sees the racket stream, which the
                            other two representations do not.

MISSING EVIDENCE: an entry the canonical mask marks as not measured is NaN here - "no
measurement". It is never replaced by a number in this module; each model family's encoding of
NaN is explicit and documented in classical.py.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import warnings
from typing import Dict, List, Tuple

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_multimodal import config as C                           # noqa: E402
from src.stroke_multimodal import input_adapter as IA                   # noqa: E402

RAW = "RAW_ENGINEERED/1"
STATS = "TEMPORAL_STATISTICS/1"
MULTI = "MULTIMODAL_SUMMARY/1"
REPRESENTATIONS = (RAW, STATS, MULTI)
MODALITY_CONDITION = {RAW: "ENGINEERED_104", STATS: "ENGINEERED_104",
                      MULTI: "ENGINEERED_104+RACKET+SHUTTLE_DETECTOR_CONFIDENCE"}
STAT_NAMES = ("mean", "std", "min", "max", "first", "last", "pre_mean", "contact", "post_mean",
              "slope", "range")
T = C.WINDOW
OFFSETS = np.arange(T) - C.PRE                                           # -15 .. +15


def _masked(X: np.ndarray, M: np.ndarray) -> np.ndarray:
    return np.where(M.astype(bool), X.astype(np.float64), np.nan)


def temporal_stats(X: np.ndarray, M: np.ndarray) -> np.ndarray:
    """X, M: [N, 31, F] -> [N, F, 11] over measured frames only (NaN when undefined)."""
    Z = _masked(X, M)
    Mb = M.astype(bool)
    N, _, F = Z.shape
    out = np.full((N, F, len(STAT_NAMES)), np.nan)
    n = Mb.sum(1)                                                       # [N, F]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        out[..., 0] = np.nanmean(Z, 1)
        sd = np.nanstd(Z, 1)
        out[..., 1] = np.where(n >= 2, sd, np.nan)
        out[..., 2] = np.nanmin(Z, 1)
        out[..., 3] = np.nanmax(Z, 1)
        first = np.argmax(Mb, 1)
        last = T - 1 - np.argmax(Mb[:, ::-1], 1)
        ii = np.arange(N)[:, None]
        jj = np.arange(F)[None, :]
        out[..., 4] = np.where(n > 0, Z[ii, first, jj], np.nan)
        out[..., 5] = np.where(n > 0, Z[ii, last, jj], np.nan)
        out[..., 6] = np.nanmean(Z[:, :C.PRE], 1)
        out[..., 7] = Z[:, C.PRE]
        out[..., 8] = np.nanmean(Z[:, C.PRE + 1:], 1)
        t = OFFSETS[None, :, None].astype(np.float64)
        tm = np.where(Mb, t, np.nan)
        tbar = np.nanmean(tm, 1, keepdims=True)
        zbar = np.nanmean(Z, 1, keepdims=True)
        num = np.nansum((tm - tbar) * (Z - zbar), 1)
        den = np.nansum((tm - tbar) ** 2, 1)
        out[..., 9] = np.where((n >= 2) & (den > 0), num / np.where(den > 0, den, 1), np.nan)
        out[..., 10] = out[..., 3] - out[..., 2]
    return out


def names(kind: str) -> List[str]:
    fn = C.feature_schema()["names"]
    if kind == RAW:
        return ["t%+03d:%s" % (o, f) for o in OFFSETS for f in fn]
    stats = ["%s:%s" % (f, s) for f in fn for s in STAT_NAMES] + \
        ["%s:measured_fraction" % f for f in fn]
    if kind == STATS:
        return stats
    if kind == MULTI:
        extra = IA.RACKET_COLS + IA.SHUTTLE_EXTRA
        return stats + ["%s:%s" % (f, s) for f in extra for s in STAT_NAMES] + \
            ["%s:measured_fraction" % f for f in extra]
    raise ValueError("unknown representation %r" % kind)


def build(arrays: Dict[str, np.ndarray], kind: str) -> np.ndarray:
    """`arrays`: canonical corpus arrays (or a batch of them). Returns float32 [N, D], NaN = missing."""
    X = arrays["engineered_features"]
    M = arrays["engineered_mask"].astype(bool)
    if kind == RAW:
        return _masked(X, M).reshape(len(X), -1).astype(np.float32)
    st = temporal_stats(X, M).reshape(len(X), -1)
    frac = M.mean(1)
    parts = [st, frac]
    if kind == MULTI:
        n_sh = len(IA.SHUTTLE_COLS)
        E = np.concatenate([arrays["racket"], arrays["shuttle"][:, :, n_sh:]], -1)
        EM = np.concatenate([arrays["racket_mask"], arrays["shuttle_mask"][:, :, n_sh:]], -1)
        parts += [temporal_stats(E, EM).reshape(len(X), -1), EM.astype(bool).mean(1)]
    elif kind != STATS:
        raise ValueError("unknown representation %r" % kind)
    return np.concatenate(parts, 1).astype(np.float32)


def fingerprint(kind: str) -> str:
    """Identity of a representation: its version and its exact column names, in order."""
    return hashlib.sha256(json.dumps([kind, names(kind)]).encode()).hexdigest()


def sample_arrays(sample) -> Dict[str, np.ndarray]:
    """One canonical StrokeSample -> a batch of one, in the corpus array layout."""
    keys = ("engineered_features", "engineered_mask", "pose", "pose_mask", "shuttle",
            "shuttle_mask", "racket", "racket_mask", "context", "context_mask")
    return {k: np.asarray(getattr(sample, k))[None] for k in keys}

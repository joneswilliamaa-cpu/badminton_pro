"""
BST label spaces, exactly as the upstream code orders them (commit fb9b310), with an English
gloss. They are BST's OWN taxonomies: nothing here maps them onto the project's
`production_9_class_v1`, and `to_production_taxonomy` refuses.

WHY NO MAPPING
    The production taxonomy forbids renaming, merging or mapping any outside label into its
    nine classes (config/stroke_taxonomy.production.json, mapping_prohibition). BST's classes
    include block, push, net kill and cross-court net shot (outside the nine), serves only as
    short / long (ShuttleSet) or generic (BadmintonDB) - never high / flick / low - and every
    class carries the HITTER'S SIDE. Any correspondence would be a new label policy, which is an
    owner decision, not an adapter detail.

ORDER (verified against upstream; tests/fixtures/bst_upstream_golden.json)
    shuttleset_merged_25   index 0 = unknown, then 12 Top_*, then 12 Bottom_*
    shuttleset_35          17 Top_*, then 17 Bottom_*, then unknown LAST (index 34)
    badmintondb_18         Bottom-* 0..8, then Top-* 9..17; no unknown class
"""
from __future__ import annotations

from typing import Dict, List, Optional

UNKNOWN_SOURCE = "未知球種"

# ShuttleSet merged (12 types), upstream get_merged_stroke_types()
_MERGED_TYPES = ["放小球", "擋小球", "殺球", "挑球", "長球", "平球", "切球", "推球", "撲球", "勾球",
                 "發短球", "發長球"]
# ShuttleSet (17 types), upstream get_stroke_types()
_TYPES_17 = ["放小球", "擋小球", "殺球", "點扣", "挑球", "防守回挑", "長球", "平球", "後場抽平球", "切球",
             "過渡切球", "推球", "撲球", "防守回抽", "勾球", "發短球", "發長球"]
GLOSS = {
    "未知球種": "unknown",
    "放小球": "net_shot", "擋小球": "block", "殺球": "smash", "點扣": "wrist_smash",
    "挑球": "lift", "防守回挑": "defensive_lift", "長球": "clear", "平球": "drive",
    "後場抽平球": "rear_court_drive", "切球": "drop", "過渡切球": "transitional_drop",
    "推球": "push", "撲球": "net_kill", "防守回抽": "defensive_drive", "勾球": "cross_court_net_shot",
    "發短球": "short_serve", "發長球": "long_serve",
}

SHUTTLESET_MERGED_25: List[str] = [UNKNOWN_SOURCE] + ["Top_" + s for s in _MERGED_TYPES] + \
    ["Bottom_" + s for s in _MERGED_TYPES]
SHUTTLESET_35: List[str] = ["Top_" + s for s in _TYPES_17] + ["Bottom_" + s for s in _TYPES_17] + \
    [UNKNOWN_SOURCE]
BADMINTONDB_18: List[str] = [
    "Bottom-Block", "Bottom-Clear", "Bottom-Drive", "Bottom-Dropshot", "Bottom-Net-Kill",
    "Bottom-Net-Lift", "Bottom-Net-Shot", "Bottom-Serve", "Bottom-Smash",
    "Top-Block", "Top-Clear", "Top-Drive", "Top-Dropshot", "Top-Net-Kill", "Top-Net-Lift",
    "Top-Net-Shot", "Top-Serve", "Top-Smash"]

TAXONOMIES: Dict[str, List[str]] = {
    "bst_shuttleset_merged_25": SHUTTLESET_MERGED_25,
    "bst_shuttleset_35": SHUTTLESET_35,
    "bst_badmintondb_18": BADMINTONDB_18,
}
N_CLASSES = {k: len(v) for k, v in TAXONOMIES.items()}


class MappingRefused(ValueError):
    pass


def describe(taxonomy: str, class_id: int) -> Dict[str, Optional[str]]:
    """The class's source string, English gloss, hitter side and whether it is BST's unknown."""
    labels = TAXONOMIES[taxonomy]
    if not isinstance(class_id, int) or isinstance(class_id, bool) or \
            not 0 <= class_id < len(labels):
        raise ValueError("class id %r outside %s (0..%d)" % (class_id, taxonomy, len(labels) - 1))
    src = labels[class_id]
    if src == UNKNOWN_SOURCE:
        return {"source_label": src, "label": "unknown", "hitter_side": None, "unknown": True}
    if taxonomy == "bst_badmintondb_18":
        side, _, name = src.partition("-")
        return {"source_label": src, "label": name.lower().replace("-", "_"),
                "hitter_side": side.upper(), "unknown": False}
    side, _, name = src.partition("_")
    return {"source_label": src, "label": GLOSS[name], "hitter_side": side.upper(),
            "unknown": False}


def to_production_taxonomy(*_args, **_kwargs):
    raise MappingRefused("BST labels are never mapped onto production_9_class_v1: the "
                         "production taxonomy forbids mapping outside labels in, and BST's "
                         "serve, block, push and net-kill classes have no nine-class "
                         "counterpart. A correspondence would be an owner-approved label "
                         "policy, which does not exist.")

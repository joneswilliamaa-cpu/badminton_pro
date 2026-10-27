"""
Numeric canonicalisation and deterministic content keys.

WHY THIS MODULE EXISTS
    ShuttleSet writes `ball_round` as "1.0" and `frame_num` as "10478.0"; ShuttleSet22
    writes "1" and "18300". The values are identical and the strings are not. A content
    key over the raw strings finds ZERO duplicates across the eight shared matches, and a
    split keyed on dataset:match would then place one copy in TRAIN and the other in
    TEST - the prefix creating the leakage it was meant to prevent.

    So canonicalisation is not tidying. It is the difference between finding 2,122
    duplicate strokes and finding none.
"""
from __future__ import annotations

import hashlib
from typing import Any, Iterable, Optional

CONTENT_KEY_VERSION = "content_key/1"

# The fields that identify a stroke. Ordered, because the key is a join.
CONTENT_FIELDS = ("match", "set", "rally", "ball_round", "frame_num", "type", "player")

# The same stroke is described by different column names depending on where it is read
# from: raw ShuttleSet CSVs use `match`/`rally`/`type`, the extracted manifest uses
# `match_id`/`rally_id`/`source_label`. Resolving a field by its aliases keeps ONE key
# definition for both. Without this, a manifest row resolves every name to None and the
# key collapses onto whatever field happens to match - which silently groups thousands of
# unrelated strokes together and reports them as duplicates.
FIELD_ALIASES = {
    "match": ("match", "match_id"),
    "set": ("set", "set_id"),
    "rally": ("rally", "rally_id"),
    "ball_round": ("ball_round", "stroke_event_id"),
    "frame_num": ("frame_num",),
    "type": ("type", "source_label"),
    "player": ("player", "player_id"),
}


class MissingContentField(KeyError):
    """Raised when a record carries none of a field's known aliases."""


def resolve_field(record: dict, name: str) -> object:
    """
    Read `name` from `record` under any of its known aliases.

    Raises rather than returning None when no alias is present: a silently absent
    identifying field produces a key that looks valid and groups unrelated strokes.
    """
    aliases = FIELD_ALIASES.get(name, (name,))
    for alias in aliases:
        if alias in record:
            return record[alias]
    raise MissingContentField(
        f"record carries none of the aliases {aliases!r} for content field {name!r}; "
        f"a content key built from it would be meaningless")


def canonical_number(value: Any) -> Optional[str]:
    """
    "1.0" -> "1", "10478.0" -> "10478", "1" -> "1", 2.5 -> "2.5".

    Returns None for anything that is not a number, so a caller can tell "not numeric"
    from "numeric zero" - conflating those is how a missing value becomes a measurement.
    """
    if value is None:
        return None
    if isinstance(value, bool):          # bool is an int subclass; not a stroke number
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number in (float("inf"), float("-inf")):   # NaN / inf
        return None
    return "%g" % number


def canonical_field(value: Any) -> str:
    """Canonical string for a field: numbers normalised, everything else verbatim."""
    number = canonical_number(value)
    if number is not None:
        return number
    return "" if value is None else str(value)


def content_key(record: dict, fields: Iterable[str] = CONTENT_FIELDS) -> str:
    """
    A deterministic key over the canonicalised identifying fields.

    Deterministic across processes and runs: no dict ordering, no hash randomisation,
    no timestamps.
    """
    joined = "|".join(canonical_field(resolve_field(record, name)) for name in fields)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def duplicate_group_id(key: str) -> str:
    """A stable, readable group id derived from the content key."""
    return "DG-" + key[:16]

"""Search outcome vocabulary. Each outcome needs a different response from the user."""
from __future__ import annotations

FOUND_ONE = "FOUND_ONE"
FOUND_MANY = "FOUND_MANY"
NO_MATCH = "NO_MATCH"
AMBIGUOUS_QUERY = "AMBIGUOUS_QUERY"
ATTRIBUTE_UNAVAILABLE = "ATTRIBUTE_UNAVAILABLE"
NO_APPEARANCE_DATA = "NO_APPEARANCE_DATA"

SEARCH_STATUSES = (FOUND_ONE, FOUND_MANY, NO_MATCH, AMBIGUOUS_QUERY,
                   ATTRIBUTE_UNAVAILABLE, NO_APPEARANCE_DATA)

APPEARANCE_DISCLAIMER = ("These results describe visible clothing attributes only and "
                         "do not establish personal identity.")

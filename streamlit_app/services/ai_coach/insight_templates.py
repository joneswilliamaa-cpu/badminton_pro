"""
Sentence templates for deterministic facts.

EVERY TEMPLATE IS A RESTATEMENT OF A MEASUREMENT
    There is no template here that expresses a judgement, and none that can be filled in
    to produce one. That is the safety property: not that evaluative output is filtered
    afterwards, but that the generator has no way to produce it.

THE VERBS ARE CHOSEN, NOT INCIDENTAL
    "recorded", "measured", "observed" describe what the system did. "showed", "displayed"
    and "achieved" describe what a player did, and the difference survives paraphrase.
"""
from __future__ import annotations

from typing import Dict

# Verbs the coach may use about a measurement.
MEASUREMENT_VERBS = ("recorded", "measured", "observed", "captured")

# Comparative phrasings permitted when BOTH values are measured and comparable.
COMPARATIVE = {
    "movement_distance": "recorded a larger measured movement distance",
    "average_speed": "recorded a higher measured average court speed",
    "maximum_speed": "recorded a higher measured maximum speed",
    "court_coverage": "covered a larger measured area of the court",
    "tracking_duration": "was tracked for a longer measured duration",
    "visibility": "was visible for a larger measured share of its tracked period",
    "frames_observed": "was observed in more frames",
}

SINGLE_METRIC: Dict[str, str] = {
    "movement_distance": "{player} recorded {value} of measured movement distance.",
    "average_speed": "Its average measured court speed was {value}.",
    "maximum_speed": "The highest measured court speed was {value}.",
    "court_coverage": "Measured court coverage was {value}.",
    "tracking_duration": "{player} was tracked for {value}.",
    "visibility": "{player} was visible for {value} of its tracked period.",
    "frames_observed": "{player} was observed in {value}.",
}

# First mention uses the player's name; later ones may use "its". Kept explicit so a
# sentence never loses track of whose measurement it describes.
SINGLE_METRIC_NAMED: Dict[str, str] = {
    "average_speed": "{player}'s average measured court speed was {value}.",
    "maximum_speed": "{player}'s highest measured court speed was {value}.",
    "court_coverage": "{player}'s measured court coverage was {value}.",
}

UNAVAILABLE: Dict[str, str] = {
    "MISSING": "{metric} could not be calculated for {player}.",
    "UNAVAILABLE": ("{metric} is not currently available from the pipeline for "
                    "{player}."),
    "NOT_MEASURED": "{metric} was not measured for {player}.",
    "AMBIGUOUS": "The available evidence cannot resolve {metric} for {player}.",
    "CONFLICTED": "Conflicting evidence means no {metric} is reported for {player}.",
}

COMPARISON_BOTH = ("{player_a} recorded {value_a} of measured {metric}, while "
                   "{player_b} recorded {value_b}.")
COMPARISON_DIFFERENCE = "The measured difference was {difference}."
COMPARISON_EQUAL = ("Both tracks recorded the same measured {metric} of {value} in "
                    "this video.")
COMPARISON_ONE_SIDED = ("{known} recorded {value} of measured {metric}. The same "
                        "measurement is unavailable for {unknown}, so a complete "
                        "comparison could not be made.")
COMPARISON_NEITHER = ("{metric} is not available for either {player_a} or {player_b} "
                      "in this video.")

# Court-position observations. Descriptive only: where movement was recorded, never why.
COURT_POSITION = ("Most of the recorded movement occurred in the {region}.")
COURT_SPREAD = ("Movement measurements show recorded activity across multiple court "
                "areas.")
COURT_UNAVAILABLE = ("Court position measurements are not available for {player}.")
# Coverage (the measured area) and the position breakdown (where in the court the samples lie)
# are separate measurements; one can exist without the other (finding O20).
COURT_BREAKDOWN_UNAVAILABLE = ("The breakdown of where {player}'s movement occurred is not "
                               "available; the court coverage figure below is a separate "
                               "measurement of the area covered.")

SHORT_TRACK = ("Movement data is limited because {player} was observed for only "
               "{duration}.")

# Attached to every answer. Not optional, and not shortened.
CLOSING = ("These measurements describe movement captured in this footage and should "
           "not be interpreted as an assessment of playing skill, fitness, tactics or "
           "overall ability.")

QUALITY_NOTES: Dict[str, str] = {
    "DIAGNOSTIC_ONLY": ("Reliability diagnostics are available, but no approved quality "
                        "thresholds have been locked."),
    "POLICY_NOT_LOCKED": ("The measurements are available, but the system does not have "
                          "an approved policy for judging whether the measurement "
                          "conditions are comparable."),
    "NOT_COMPARABLE": ("A direct comparison cannot be made from the available "
                       "measurements."),
    "LIMITED_COMPARABILITY": ("The measurements can be compared, but the comparison has "
                              "limitations."),
}

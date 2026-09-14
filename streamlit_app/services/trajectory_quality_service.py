"""
Shuttle tracking quality, read from the frames and computed nowhere.

WHY THIS EXISTS AS ITS OWN PANEL
    "Stroke classification unavailable" is a conclusion. This is the evidence for it, and
    a reader who can see that the shuttle was detected on 115 frames and carried temporal
    support on none can tell a thin detection from a broken feature contract.

    Without it, an unavailable capability looks like a fault in the dashboard rather than
    a property of the footage.

EVERY NUMBER HERE IS A COUNT OF FRAMES
    Not a rate, not a score, not a quality band. `analysis_capability` reads the frames;
    this arranges what it read into the panel the brief specifies. No metric is derived,
    because a derived tracking-quality score would be a new measurement standing in for
    the several real ones it summarises.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import analysis_capability as CAP               # noqa: E402
from streamlit_app.services import shot_event_service as SE                 # noqa: E402

SERVICE_VERSION = "trajectory_quality_service/1"

CONTINUOUS_UNAVAILABLE = (
    "No contact event in this analysis has shuttle motion measured on both sides of its "
    "contact frame, so no continuous trajectory exists to report.")

TEMPORAL_SUPPORT_NOTE = (
    "`shuttle.temporal_support` is written only by the shuttle temporal filter, which "
    "ships disabled on measured evidence — enabling it cost recall and removed no false "
    "positives on the frozen test split. A 0 here means the filter is off, not that no "
    "shuttle path was measured.")

NO_DERIVED_SCORE = (
    "Every row is a count of frames. No tracking-quality score is derived: a single "
    "number summarising these would stand in for the several real ones it replaced.")


def panel(records: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    The shuttle-quality rows, in the order the brief lists them.

    `continuous` is reported as unavailable rather than as zero: a continuous trajectory
    is not a quantity that happens to be nil here, it is a thing this analysis does not
    produce at all.
    """
    parts = CAP.inputs(records)
    contact = CAP.contact_capability(records)
    stroke = CAP.stroke_capability(records)
    total = parts["shuttle"]["frames_total"]
    chain = SE.chain(records)
    # AVAILABLE only when every event has it; LIMITED when some do. Neither is a share
    # computed by division — both are comparisons of two counts.
    traj_state = (CAP.UNAVAILABLE if not chain["trajectory_available"]
                  else CAP.AVAILABLE
                  if chain["trajectory_available"] == chain["events"]
                  else CAP.LIMITED)

    rows: List[Dict[str, Any]] = [
        {"name": "Shuttle Detection", "state": parts["shuttle"]["state"],
         "glyph": parts["shuttle"]["glyph"],
         "value": f"{parts['shuttle']['frames_with']} / {total}"
                  if parts["shuttle"]["countable"] else "Not available",
         "countable": parts["shuttle"]["countable"]},
        # THE TRAJECTORY ROW THE CLASSIFIER ACTUALLY DEPENDS ON: per contact event, was
        # shuttle motion measured before and after the contact frame? Read from
        # `shot_features.motion`, which is what the feature contract consumes.
        {"name": "Event Trajectory", "state": traj_state, "glyph": CAP.GLYPH[traj_state],
         "value": (f"{chain['trajectory_available']} / {chain['events']} events"
                   if chain["events"] else "No contact events"),
         "countable": bool(chain["events"])},
        {"name": "Trajectory Support (temporal filter)",
         "state": parts["trajectory"]["state"],
         "glyph": parts["trajectory"]["glyph"],
         "value": f"{parts['trajectory']['frames_with']} / {total}" if total
                  else "Not available",
         "countable": bool(total)},
        {"name": "Continuous Trajectory",
         "state": traj_state,
         "glyph": CAP.GLYPH[traj_state],
         "value": ("Unavailable" if not chain["trajectory_available"]
                   else f"{chain['trajectory_available']} of {chain['events']} events"),
         "countable": bool(chain["trajectory_available"])},
        {"name": "Contact Events", "state": contact["state"], "glyph": contact["glyph"],
         "value": (f"{contact['candidates']} candidates"
                   if contact["countable"] else "Not available"),
         "countable": contact["countable"]},
        {"name": "Stroke Features", "state": stroke["state"], "glyph": stroke["glyph"],
         "value": (f"{stroke['frames_with_features']} / {stroke['frames_total']}"
                   if stroke["frames_total"] else "Not available"),
         "countable": bool(stroke["frames_total"])},
    ]

    return {
        "service_version": SERVICE_VERSION,
        "rows": rows,
        "frames_total": total,
        "continuous_available": bool(chain["trajectory_available"]),
        "continuous_note": ("" if chain["trajectory_available"]
                            else CONTINUOUS_UNAVAILABLE),
        "temporal_support_note": TEMPORAL_SUPPORT_NOTE,
        "no_derived_score": NO_DERIVED_SCORE,
        "events": chain["events"],
        "trajectory_available": chain["trajectory_available"],
        "trajectory_states": chain["trajectory"],
        # Strokes are blocked by the LABEL POLICY, not by the trajectory. Saying
        # otherwise pointed a reader at footage quality for a decision taken in a
        # taxonomy file.
        "blocks_strokes": False,
    }


def why_strokes_unavailable(records: Optional[Sequence[dict]] = None) -> List[str]:
    """
    The specific inputs that are missing, named.

    "Insufficient data" sends a reader looking for a fault. Naming the input tells them
    what would have to change, and whether it is something this footage could ever
    provide.
    """
    parts = CAP.inputs(records)
    missing = [entry["name"] for entry in parts.values()
               if entry["state"] in (CAP.MISSING, CAP.UNAVAILABLE)]
    thin = [entry["name"] for entry in parts.values() if entry["state"] == CAP.LIMITED]

    lines = []
    # THE REASON, FIRST AND UNCONDITIONALLY. Every named stroke in the taxonomy is
    # INACTIVE and the classifier's own ACTIVE_LABELS tuple contains one entry. Listing
    # thin inputs first implied the footage was the blocker, so a reader could believe
    # better video would produce smash counts. It would not: the block is a policy
    # decision recorded in a file, and the classifier has no decision rule for any
    # stroke name to activate.
    lines.append("No stroke label is active: the shot taxonomy declares every stroke "
                 "name INACTIVE, and the classifier implements a decision rule for none "
                 "of them.")
    if missing:
        lines.append(f"{', '.join(missing)} "
                     f"{'is' if len(missing) == 1 else 'are'} unavailable for this "
                     f"analysis.")
    if thin:
        lines.append(f"{', '.join(thin)} "
                     f"{'is' if len(thin) == 1 else 'are'} present on a minority of "
                     f"frames.")
    lines.append("Activating one would require a decision rule, an activation policy "
                 "and an independent ground-truth evaluation. None of the three exists.")
    return lines

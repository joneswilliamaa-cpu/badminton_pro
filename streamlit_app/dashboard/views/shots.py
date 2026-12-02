"""
🏸 Shot & Serve Classification — the taxonomy, its states, and no invented counts.

WHAT A READER MUST LEAVE THIS PAGE KNOWING
    Three different things, which a single "unavailable" would blur into one:

      INACTIVE      the label is in the taxonomy and is not activated
      NOT_DECLARED  the label is not in the taxonomy at all
      SHOT_CANDIDATE  events exist, and they are not strokes

    The full state list is not written down here. It is read from `stroke_service`, so a
    state cannot be added or split without this page showing it.

    A dash in the count column means no count exists. It never means zero: zero would say
    the classifier looked and found none, and no classifier has looked.

THE PAGE CLASSIFIES NOTHING
    Every row and every state comes from `stroke_service`, which reads the taxonomy file
    and the pipeline's own records. There is no mapping here from a candidate to a stroke
    name, and a test asserts there is none.
"""
from __future__ import annotations

import csv
import io
import json
import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import analysis_capability as CAP              # noqa: E402
from streamlit_app.services import pipeline_service as PS                 # noqa: E402
from streamlit_app.services import video_analysis_service as VA           # noqa: E402
from streamlit_app.services import shot_audit_service as AUD              # noqa: E402
from streamlit_app.services import domain_review_service as DRV           # noqa: E402
from streamlit_app.services import shuttleset_service as SSET             # noqa: E402
from streamlit_app.services import source_video_service as SV            # noqa: E402
from streamlit_app.services import stroke_training_set_service as TSS    # noqa: E402
from streamlit_app.services import stroke_model_training_service as MTS  # noqa: E402
from streamlit_app.services import project_annotation_service as PAS     # noqa: E402
from streamlit_app.services import stroke_annotation_service as ANN       # noqa: E402
from streamlit_app.services import shot_event_service as SE                # noqa: E402
from streamlit_app.services import stroke_dataset_service as DS            # noqa: E402
from streamlit_app.services import stroke_service as STK                   # noqa: E402
from streamlit_app.services import video_eligibility_service as VE                    # noqa: E402
from streamlit_app.services import trajectory_quality_service as TQ        # noqa: E402
from streamlit_app.dashboard.components import capability_panel as CP      # noqa: E402
from streamlit_app.dashboard.components import empty_state as ES           # noqa: E402
from streamlit_app.dashboard.components import metric_card as MC           # noqa: E402
from streamlit_app.dashboard.pillars import pillar_layout as PLR           # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402

def _state_meanings():
    """
    The legend, read from the service that produces the states.

    Written out here it drifted: the page carried a hand-copied list naming an
    INPUT_UNAVAILABLE state the service had already split into three, so the legend
    described a state no row could show and omitted the three that could. Deriving it
    means a gate cannot be added, split or renamed without the legend following.
    """
    return [(gate, STK.GATE_REASON[gate].replace("{label}", "The category")
                                        .replace("{lower}", "category")
             or "Declared, active and usable.")
            for gate in STK.GATES]


def _table(title: str, rows, key: str) -> None:
    """
    One label per row: name, count, state.

    Rendered as a table rather than a chart because every count is absent. A bar chart of
    absences is an empty chart, and an empty chart reads as "none happened".
    """
    st.markdown(f"<div class='bd-sub-head'>{SAFE.text(title)}</div>", unsafe_allow_html=True)
    header = st.columns([3, 1, 2, 4])
    for column, label in zip(header, ("Shot Type", "Count", "State", "Why")):
        column.markdown(f"**{label}**")
    for row in rows:
        line = st.columns([3, 1, 2, 4])
        line[0].markdown(row["display"])
        # A dash, never a zero. Zero would say the classifier looked.
        line[1].markdown(row["count_display"])
        # The GATE, not the taxonomy status: they differ for an active category that is
        # blocked by inputs or attribution, and that difference is the whole point.
        line[2].caption(row["gate"])
        line[3].caption(row["reason"])


def _status(ctx) -> None:
    """
    What this analysis supports right now, category by category.

    Every glyph is derived from the current frames and the current taxonomy, so two
    analyses produce two different headers. A fixed row of ticks would look like a status
    and be a decoration.
    """
    st.markdown("<div class='bd-sub-head'>Current analysis status</div>",
                unsafe_allow_html=True)
    glyph = {STK.DECLARED_ACTIVE: "🟢", STK.PLAYER_ATTRIBUTION_UNAVAILABLE: "◐",
             STK.DECLARED_INACTIVE: "◐", STK.NOT_DECLARED_STATE: "⚪",
             STK.TRAJECTORY_UNAVAILABLE: "⚪", STK.CONTACT_UNAVAILABLE: "⚪",
             STK.FEATURE_UNAVAILABLE: "⚪", STK.NOT_VALIDATED_GATE: "◐"}

    # The active label, one declared-inactive stroke and one undeclared name — chosen
    # from the taxonomy at render time, not written down here.
    shown = [STK.SHOT_CANDIDATE]
    strokes = list(STK.SHOT_LABELS)
    if strokes:
        shown.append(strokes[0])
    if STK.UNDECLARED_SERVE_SUBTYPES:
        shown.append(STK.UNDECLARED_SERVE_SUBTYPES[0])

    for category in shown:
        gate = STK.evaluate_category(None, category, STK.MATCH, ctx["frames"])
        line = st.columns([3, 3, 6])
        line[0].markdown(f"**{gate['display']}**")
        line[1].markdown(f"{glyph.get(gate['gate'], '⚪')} {gate['gate']}")
        line[2].caption(gate["reason"] or "Declared, active and usable.")


def _states() -> None:
    with st.expander("ℹ️ What these states mean", expanded=False):
        for state, meaning in _state_meanings():
            line = st.columns([2, 6])
            line[0].markdown(f"**{state}**")
            line[1].caption(meaning)


def _candidates(ctx) -> None:
    """
    Shot candidates, which are events and not strokes.

    Shown in their own section so nothing about them sits under a stroke heading. When
    attribution is unavailable the per-player table is replaced by the refusal, because
    naming a player here is the exact claim the attribution layer cannot support.
    """
    st.markdown("<div class='bd-section'>🎯 Shot event detection</div>",
                unsafe_allow_html=True)
    result = STK.candidates_by_player(ctx["frames"], ctx["labels"])

    # THREE STATES. A measured 0 is a result; MISSING and UNAVAILABLE are not.
    if result["detection"] == "UNAVAILABLE":
        st.info("Shot candidate detection is not available for this analysis.")
    elif result["detection"] == "MISSING":
        st.info("Shot candidate detection produced no events for this analysis.")
    elif result["total"] == 0:
        st.markdown("**0** shot candidates were detected in this analysis.")
        st.caption("The detector ran and found none. That is a measurement.")
    else:
        st.markdown(f"**{result['total']}** shot candidate"
                    f"{'' if result['total'] == 1 else 's'} were detected.")
    st.caption(result["is_not_a_stroke"])

    if not result["attributed"]:
        st.info(result["message"])
        # The match count above SURVIVES this. The events happened; only the question of
        # whose they were is unanswerable, and hiding the count would lose a real
        # measurement to a limitation of a different layer.
        breakdown = result["attribution"].get("breakdown") or {}
        if breakdown:
            st.caption("Attribution across frames: "
                       + " · ".join(f"{count} {state.lower()}"
                                    for state, count in sorted(breakdown.items())))
        st.caption(result["attribution"]["never_named"])
        st.caption(result["attribution"]["not_validated"])
        return

    header = st.columns([4, 2])
    header[0].markdown("**Player**")
    header[1].markdown("**Candidates**")
    for row in result["rows"]:
        line = st.columns([4, 2])
        # A track with no resolved name shows the absence, never the raw id. `track_9`
        # on a coach's screen is an internal identifier presented as a person.
        line[0].markdown(f"👤 {row['player']}" if row["player"]
                         else "👤 _Unnamed player track_")
        line[1].markdown(str(row["candidates"]))

    # What was NOT counted for anybody. An ambiguous event is a real event that belongs
    # to the match and to no player; leaving it out silently would make these rows look
    # like the whole picture.
    excluded = result.get("excluded_rows") or []
    if excluded:
        st.caption("Not counted for any player: "
                   + " · ".join(f"{row['count']} {row['display']}"
                                for row in excluded)
                   + ". An event nobody can be given is still a match event.")


def _timeline(ctx) -> None:
    """
    Every classified event in time order, with the player where one is attributable.

    An event whose attribution is AMBIGUOUS keeps its place and shows the refusal instead
    of a name. Dropping it would make the match look shorter than it was; naming a player
    on it would be the guess the whole chain exists to prevent.
    """
    st.markdown("<div class='bd-section'>🕒 Shot event timeline</div>",
                unsafe_allow_html=True)
    rows = SE.timeline(ctx["frames"], ctx["labels"])
    if not rows:
        st.info("No classified shot event was produced for this analysis.")
        return
    for row in rows:
        line = st.columns([2, 4, 4])
        line[0].markdown(f"**{row['clock']}**")
        line[1].markdown(f"🏸 {str(row['label']).replace('_', ' ').title()}")
        if row["player"]:
            line[2].markdown(f"👤 {row['player']}")
        else:
            line[2].caption(f"No player: attribution {row['attribution_status']}")
    st.caption("Every row is an event the classifier emitted. The label is the engine's "
               "own, and it is not a badminton stroke name.")


def _chain(ctx) -> None:
    """
    Where the classification chain stops on this analysis, link by link.

    One "unavailable" could mean any of five different things. The counts say which link
    thins out, so a reader can tell footage problems from policy decisions.
    """
    st.markdown("<div class='bd-section'>🔗 Classification chain</div>",
                unsafe_allow_html=True)
    chain = SE.chain(ctx["frames"])
    links = [("Contact events", chain["events"], ""),
             ("Trajectory measured", chain["trajectory_available"],
              " of these events carry shuttle motion on both sides of contact"),
             ("Attributed to a player", chain["attributed"],
              " of these events name a track"),
             ("Labelled by the classifier", chain["labelled"],
              " of these events reached a label")]
    for name, value, note in links:
        line = st.columns([3, 1, 6])
        line[0].markdown(f"**{name}**")
        line[1].markdown(str(value))
        line[2].caption(note)
    for title, states in (("Trajectory", chain["trajectory"]),
                          ("Attribution", chain["attribution"])):
        if states:
            st.caption(f"{title}: "
                       + " · ".join(f"{v} {k.replace('_', ' ').lower()}"
                                    for k, v in sorted(states.items())))


def _scope_split(ctx) -> None:
    """
    Match events, player-attributed events and unassigned ones — as a PARTITION.

    Never as an addition. On this footage the per-player rows total 5 while the match
    holds 7, and a layout that puts them in one column invites the reader to add the
    first two and get the third. They are shown as three separate figures with the
    relationship stated.
    """
    split = AUD.match_vs_player(ctx["frames"], ctx["labels"])
    if not split["match_events"]:
        return
    st.markdown("<div class='bd-sub-head'>Match-level versus player-attributed</div>",
                unsafe_allow_html=True)
    row = st.columns(3)
    row[0].metric("Match events", split["match_events"])
    row[1].metric("Player-attributed", split["player_attributed"])
    row[2].metric("Unassigned", split["unassigned"])
    if split["unassigned_breakdown"]:
        st.caption("Unassigned: "
                   + " · ".join(f"{r['count']} {r['display']}"
                                for r in split["unassigned_breakdown"]) + ".")
    st.caption(split["relationship"])


def _audit(ctx) -> None:
    """
    The evidence behind one event, from the four layers that produced it.

    Inside an expander because it is an audit surface, not a coaching one: a reader who
    wants to know why a number is what it is opens it, and a reader who does not is not
    made to read evidence levels. Track ids appear here and nowhere else on the page.
    """
    rows = AUD.audit(ctx["frames"], ctx["analysis"].get("session_id"), ctx["labels"])
    with st.expander("🔍 Evidence & Decision Audit", expanded=False):
        if not rows:
            st.caption("This analysis produced no contact event, so there is nothing "
                       "to audit.")
            return

        summary = AUD.audit_summary(ctx["frames"],
                                    ctx["analysis"].get("session_id"), ctx["labels"])
        st.caption(f"{summary['events']} event"
                   f"{'' if summary['events'] == 1 else 's'} in this analysis. "
                   f"Blocking gate: "
                   + " · ".join(f"{v} {k.replace('_', ' ').lower()}"
                                for k, v in summary["blocking_gates"].items()) + ".")

        chosen = st.selectbox(
            "Event", rows, key="sh_audit_event",
            format_func=lambda r: (f"{r['event_id'][:14]} · "
                                   f"{r['label'] or 'no label'} · "
                                   f"{r['attribution_status']}"))
        _audit_rows(chosen)
        st.caption(chosen["not_validated"])


def _audit_pair(label: str, value, note: str = "") -> None:
    """One audit line. A missing value renders as an em dash, never as 0."""
    line = st.columns([3, 3, 5])
    line[0].markdown(f"**{label}**")
    line[1].markdown("—" if value is None or value == "" else f"`{value}`")
    if note:
        line[2].caption(note)


def _audit_rows(row) -> None:
    st.markdown("**Event**")
    _audit_pair("Event id", row["event_id"])
    _audit_pair("Analysis", row["analysis_id"], "Audit rows are scoped to this analysis.")
    _audit_pair("Video digest", row["video_id"])
    _audit_pair("Frames", f"{row['start_frame']}-{row['end_frame']}")
    _audit_pair("Peak frame", row["peak_frame"])
    _audit_pair("Duration (frames)", row["duration_frames"])
    _audit_pair("Support count", row["support_count"],
                "Observations supporting this contact event.")

    st.markdown("**Contact evidence**")
    _audit_pair("Contact status", row["contact_status"])
    _audit_pair("Contact evidence", row["contact_evidence_status"],
                "MEASURED means the distance was measured, not that a contact occurred.")

    st.markdown("**Attribution**")
    _audit_pair("State", row["attribution_status"],
                "The attribution layer's own word, unchanged.")
    _audit_pair("Player", row["player"])
    _audit_pair("Evidence level", row["attribution_evidence_level"])
    _audit_pair("Case", row["attribution_case"])
    _audit_pair("Runner-up track", row["runner_up_track_id"],
                "A competing candidate, where one existed.")
    for code in row["attribution_reason_codes"]:
        st.caption(f"- {code}")

    st.markdown("**Trajectory evidence**")
    _audit_pair("State", row["trajectory_status"], row["trajectory_reason"])
    _audit_pair("Court", row["court_status"])

    st.markdown("**Features**")
    _audit_pair("Feature status", row["feature_status"])
    _audit_pair("Completeness ratio", row["feature_completeness_ratio"],
                "The feature layer's own value, copied - not recomputed.")
    _audit_pair("Features measured", row["features_measured"])
    _audit_pair("Required features",
                (f"{row['required_features_measured']} of "
                 f"{row['required_features_total']}")
                if row["required_features_total"] is not None else None)
    _audit_pair("Contract", row["feature_contract_status"])
    for name, entry in row["features"].items():
        line = st.columns([3, 3, 5])
        line[0].caption(name)
        line[1].caption(str(entry.get("value")))
        line[2].caption(f"{entry.get('unit')} - {entry.get('state')}")

    st.markdown("**Classification**")
    _audit_pair("Label", row["label"])
    _audit_pair("Status", row["classification_status"])
    _audit_pair("Decision", row["decision"])
    _audit_pair("Score", row["score"],
                f"{row['score_kind']} - not a probability and not calibrated."
                if row["score_kind"] else "")
    _audit_pair("Validation", row["validation_state"])
    _audit_pair("Model state", row["model_state"])
    if row["decision_rule"]:
        for key, value in row["decision_rule"].items():
            _audit_pair(key.replace("_", " ").title(), value)
    else:
        st.caption(row["decision_rule_note"])
    if row["refused_labels"]:
        st.caption("Labels this layer refuses to emit: "
                   + ", ".join(row["refused_labels"]) + ".")

    st.markdown("**Outcome**")
    _audit_pair("Blocking gate", row["blocking_gate"]["gate"],
                row["blocking_gate"]["reason"])
    _audit_pair("Gate source", row["blocking_gate"]["source"])
    _audit_pair("Scope", row["scope"], row["scope_reason"])
    for code in row["error_codes"]:
        st.caption(f"- {code}")


def _activation(ctx) -> None:
    """
    Why no stroke label is active, per label, and what would have to change.

    Every value is read: the taxonomy status from the taxonomy, the corpus state from the
    corpus file, the policy state from the policy file. Nothing here is a plan or an
    estimate — a "coming soon" would be a promise this page cannot keep.
    """
    report = DS.activation_report()
    with st.expander("🔐 Stroke activation status", expanded=False):
        head = st.columns(3)
        head[0].metric("Stroke labels governed", report["stroke_labels_governed"])
        head[1].metric("Activatable today", report["stroke_labels_activatable"])
        # Read, never `or 0`. The corpus states 0 with a reason; a fallback zero here
        # would look identical while meaning "we could not tell".
        head[2].metric("Annotated events", DS.annotated_event_count())
        st.caption(f"Threshold policy: {report['policy_state']}. "
                   f"First unmet requirement across the stroke labels: "
                   + ", ".join(report["first_blocker"]) + ".")

        header = st.columns([3, 2, 3, 4])
        for column, title in zip(header, ("Label", "Taxonomy", "State",
                                          "First unmet requirement")):
            column.markdown(f"**{title}**")
        for row in report["rows"]:
            line = st.columns([3, 2, 3, 4])
            line[0].markdown(row["label"].replace("_", " ").title())
            line[1].caption(row["taxonomy_status"])
            line[2].caption(row["state"])
            line[3].caption(row["blocked_by"] or "—")

        st.caption("A label becomes active only after independent ground truth, a real "
                   "decision rule, a held-out evaluation and an approved threshold "
                   "policy. None of the four exists yet, so every stroke name stays "
                   "inactive.")


def _dataset(ctx) -> None:
    """
    What a human annotator would have to label before any of this could move.

    Shown as an inventory rather than a progress bar: a bar implies a denominator
    somebody has agreed to, and nobody has.
    """
    analysis_id = ctx["analysis"].get("session_id")
    summary = DS.queue_summary(ctx["frames"], analysis_id, ctx["labels"])
    rows = summary["rows"]
    if not rows:
        return
    with st.expander("📋 Annotation queue for this analysis", expanded=False):
        head = st.columns(3)
        head[0].metric("Events", summary["events"])
        head[1].metric("With a feature vector", summary["with_features"])
        head[2].metric("Human-labelled", summary["annotated"])
        st.caption(summary["independence"])

        header = st.columns([4, 2, 2, 3, 3])
        for column, title in zip(header, ("Event", "Features", "Complete",
                                          "Attribution", "Human label")):
            column.markdown(f"**{title}**")
        for row in rows:
            line = st.columns([4, 2, 2, 3, 3])
            line[0].caption(row["event_id"][:16])
            line[1].caption(str(row["feature_count"]))
            # A dash where nothing was measured. Never a 0.
            line[2].caption("—" if row["feature_completeness_ratio"] is None
                            else str(row["feature_completeness_ratio"]))
            line[3].caption(str(row["attribution_status"]))
            line[4].caption(row["ground_truth_label"] or "— not annotated")


def _training_dataset() -> None:
    """
    The external dataset's state, and the five stages it has not reached.

    Minimum information only, inside an expander: this is a build-status surface, not a
    coaching one. No stroke count appears here, because none exists.
    """
    ready = SSET.readiness()
    with st.expander("🧪 Stroke classifier — dataset and training status",
                     expanded=False):
        head = st.columns(len(SSET.STAGES))
        for column, stage in zip(head, SSET.STAGES):
            column.metric(stage.replace("_", " ").title(),
                          "yes" if ready["stages"][stage] else "no")

        st.caption("These five are separate claims and none of them holds. "
                   + ready["not_interchangeable"])

        header = st.columns([3, 7])
        header[0].markdown("**Blocker**")
        header[1].markdown("**What it means**")
        for blocker in ready["blockers"]:
            line = st.columns([3, 7])
            line[0].caption(blocker)
            line[1].caption(_blocker_note(blocker, ready))

        totals = ready["mapping_totals"] or {}
        if totals:
            st.caption(
                f"Label mapping: {totals.get('mapped')} exact, "
                f"{totals.get('requires_review')} require review, "
                f"{totals.get('excluded')} excluded, across "
                f"{totals.get('source_labels')} source labels and "
                f"{totals.get('strokes_total')} annotated strokes.")
        if ready["targets_with_no_mapped_source"]:
            st.caption("Target labels with no unambiguous source label: "
                       + ", ".join(ready["targets_with_no_mapped_source"]) + ".")


def _blocker_note(blocker: str, ready: dict) -> str:
    """One sentence per blocker, read from the thing that produced it."""
    if blocker == SSET.ALIGNMENT_TOLERANCE_NOT_CONFIGURED:
        return ready["alignment"]["reason"]
    if blocker == SSET.FEATURE_EXTRACTION_SOURCE_UNAVAILABLE:
        return ready["source_video"]["reason"]
    if blocker == SSET.MAPPING_NOT_APPROVED:
        return ("The label mapping is a proposal. No authority has approved it, and "
                "every merge decision is left open.")
    return ("No approved evaluation policy exists, so no threshold decides whether a "
            "label may activate.")


def _annotation(ctx) -> None:
    """
    The annotation review surface: one event, the machine's answer, and the human menu.

    IT IS NOT A PROTOCOL-COMPLIANT ANNOTATION STATION, and it says so. The repository's
    own `SHOT_ANNOTATION_PROTOCOL.md` §7 requires reviewers to work alone, to be
    registered with a person_key, to see packets in a randomised order, and never to see
    a model output. A panel inside the coach dashboard satisfies none of those — the
    classifier's label is on the same screen by design, because this surface exists to
    let somebody INSPECT the pairing, not to produce ground truth.

    So the buttons record a session-local draft and nothing is written to the corpus.
    """
    rows = SE.shot_events(ctx["frames"], ctx["labels"])
    if not rows:
        return
    analysis_id = ctx["analysis"].get("session_id")

    with st.expander("✍️ Stroke annotation review", expanded=False):
        st.caption(
            "Draft surface only. SHOT_ANNOTATION_PROTOCOL.md §7 requires a registered "
            "reviewer, a randomised packet order and no visible model output; this panel "
            "provides none of those, so nothing here is written to the ground-truth "
            "corpus.")

        pending = ANN.pending_definitions()
        if pending:
            st.warning(f"{len(pending)} of {len(ANN.stroke_labels())} label definitions "
                       f"are DEFINITION_PENDING_DOMAIN_APPROVAL. Annotating before the "
                       f"definitions are approved produces disagreement that looks like "
                       f"reviewer noise and is a specification defect.")

        chosen = st.selectbox(
            "Event", rows, key="sh_annot_event",
            format_func=lambda r: (f"{r['event_id'][:14]} · "
                                   f"{r['label'] or 'no label'} · "
                                   f"{r['attribution_status']}"))
        packet = ANN.review_packet(chosen, analysis_id, ctx["labels"])
        eligible = ANN.stroke_labels_permitted(chosen)

        columns = st.columns(2)
        columns[0].markdown("**CURRENT CLASSIFIER**")
        columns[0].markdown(f"`{packet['classifier']['label'] or '—'}`")
        columns[0].caption(str(packet["classifier"]["state"] or "—"))
        columns[1].markdown("**GROUND TRUTH**")
        columns[1].markdown(f"`{packet['ground_truth']['state']}`")
        columns[1].caption("No human has annotated this event.")
        st.caption(packet["separation_note"])

        detail = st.columns([2, 2, 2, 2])
        detail[0].caption(f"frame {packet['frame']} · peak {packet['peak_frame']}")
        detail[1].caption(f"player {packet['player'] or '—'}")
        detail[2].caption(f"attribution {packet['attribution_state']} · "
                          f"{packet['evidence_level'] or '—'}")
        # A dash where nothing was measured, never a zero.
        detail[3].caption(
            f"features {packet['feature_count'] if packet['feature_count'] is not None else '—'}"
            f" · completeness "
            f"{packet['feature_completeness_ratio'] if packet['feature_completeness_ratio'] is not None else '—'}")

        if not eligible["eligible"]:
            st.info(eligible["reason"])

        st.markdown("**Independent annotation**")
        # Rows come from the service already laid out, so this loop holds no index
        # arithmetic. Nothing is preselected, and no button carries the classifier's
        # label as a default: every one is an equal, explicit action.
        for row in ANN.menu_rows(eligible["available_labels"]):
            buttons = st.columns(len(row))
            for column, label in zip(buttons, row):
                column.button(label.replace("_", " ").title(),
                              key=f"sh_annot_{label}", disabled=True)
        st.caption("Buttons are inert here. An annotation requires a registered reviewer "
                   "and a blind packet; see the protocol.")

        for label in ANN.NON_STROKE_LABELS:
            line = st.columns([2, 8])
            line[0].markdown(f"**{label}**")
            line[1].caption(ANN.LABEL_MEANING[label])


def _domain_review(ctx) -> None:
    """
    The twelve domain questions, their state, and who may answer them.

    NO CLASSIFIER OUTPUT APPEARS HERE. A model prediction is not evidence about what a
    stroke IS, and putting one beside an open definitional question would invite a
    reviewer to treat it as a suggestion. The panel shows the question, its provenance,
    and the blocker.
    """
    status = DRV.get_review_status()
    gate = DRV.get_definition_approval_status()
    with st.expander("⚖️ Domain review & taxonomy approval", expanded=False):
        head = st.columns(4)
        head[0].metric("Domain questions", status["questions"])
        head[1].metric("Unresolved", len(status["unresolved"]))
        head[2].metric("Registered reviewers", gate["registered_reviewers"])
        head[3].metric("Definition approved",
                       "yes" if gate["definition_approved"] else "no")

        defence = gate["defence"]
        if not defence["resolved"]:
            # Both sentences come from the service. A stroke label written into a view
            # string is a hardcoded label wherever it appears, headline included.
            st.error(defence["headline"] + " " + defence["why_it_blocks"])

        st.markdown("**Questions**")
        header = st.columns([1, 5, 3, 3])
        for column, title in zip(header, ("ID", "Question", "Affects", "Status")):
            column.markdown(f"**{title}**")
        for row in DRV.questions():
            line = st.columns([1, 5, 3, 3])
            line[0].caption(row["question_id"])
            line[1].caption(row["question"])
            line[2].caption(", ".join(row["affected_labels"]) or "—")
            if row["status"] == DRV.OPEN:
                line[3].caption("DOMAIN DECISION REQUIRED")
            else:
                line[3].caption(f"{row['status']} · {row['reviewer_id'] or '—'}")

        st.markdown("**Definitions**")
        header = st.columns([2, 5, 3])
        for column, title in zip(header, ("Label", "Repository wording (provenance)",
                                          "Approval")):
            column.markdown(f"**{title}**")
        for row in DRV.definition_states():
            line = st.columns([2, 5, 3])
            line[0].markdown(row["label"].replace("_", " ").title())
            line[1].caption(row["repository_definition"] or "—")
            # PENDING is never rendered as though it were approved: the approved wording
            # is shown only when an approval record exists.
            if row["approval_status"] == DRV.APPROVED:
                line[2].caption(f"APPROVED by {row['approving_reviewer']}")
            else:
                line[2].caption("PENDING — not an approved definition")
        st.caption("Repository wording is provenance quoted from its source file. It is "
                   "not an approved definition until a domain reviewer adopts it.")

        st.markdown("**Blockers**")
        for blocker in gate["blockers"]:
            st.caption(f"- {blocker}")


def _source_video(ctx) -> None:
    """
    The seven gates between a public annotation and a training row.

    Every figure is read from the service; this view computes nothing. A blocked row is
    never shown as training-ready, and no classifier output appears here — a prediction
    is not evidence that a video is the right one.
    """
    chain = SV.gate_chain()
    figures = chain["counts"]
    with st.expander("🎞️ Source video & annotation alignment", expanded=False):
        head = st.columns(4)
        head[0].metric("Annotated matches", figures["matches"])
        head[1].metric("Video references", figures["video_references_present"])
        head[2].metric("Resolve as public", figures["videos_accessible"])
        head[3].metric("Present locally", figures["local_videos_matched"])

        st.caption(SV.ACQUISITION_NOTE)

        st.markdown("**The seven gates**")
        header = st.columns([3, 1, 6])
        for column, title in zip(header, ("Gate", "State", "Why")):
            column.markdown(f"**{title}**")
        for gate in SV.GATES:
            line = st.columns([3, 1, 6])
            line[0].markdown(gate.replace("_", " ").title())
            line[1].caption("yes" if chain["gates"][gate] else "no")
            line[2].caption(chain["reasons"][gate])

        manifest = SV.manifest()
        duplicates = manifest.get("cross_dataset_duplicates") or {}
        if duplicates.get("matches"):
            st.warning(
                f"{duplicates['matches']} matches appear in both ShuttleSet and "
                f"ShuttleSet22 with identical per-stroke content "
                f"({duplicates['strokes']} strokes). "
                + duplicates["why_it_matters"])

        st.markdown("**Per dataset**")
        header = st.columns([3, 2, 2, 2, 2, 2])
        for column, title in zip(header, ("Dataset", "Matches", "Refs", "Accessible",
                                          "Exact identity", "Training eligible")):
            column.markdown(f"**{title}**")
        for name, bucket in (figures["by_dataset"] or {}).items():
            line = st.columns([3, 2, 2, 2, 2, 2])
            line[0].markdown(name)
            line[1].caption(str(bucket["matches"]))
            line[2].caption(str(bucket["video_references"]))
            line[3].caption(str(bucket["videos_accessible"]))
            line[4].caption(str(bucket["exact_video_identities"]))
            line[5].caption(str(bucket["training_eligible"]))

        st.caption(chain["domain_approval_is_separate"])


def _final_dataset() -> None:
    """
    The frozen training dataset: what is eligible, and the single reason for each block.

    Read entirely from the frozen artefacts through the service. This view performs no
    counting, no percentage and no comparison of measurements — a page that recomputed a
    figure could disagree with the manifest the training phase will consume.
    """
    document = TSS.published()
    with st.expander("🧊 Final stroke training dataset (frozen)", expanded=False):
        if document["state"] != "PUBLISHED":
            st.info("The frozen dataset has not been written. Missing: "
                    + ", ".join(document["missing_artefacts"]))
            return

        dataset = document["dataset"]
        figures = dataset["counts"]
        freeze = document["freeze"]

        head = st.columns(4)
        head[0].metric("Source annotations", figures["source_annotations"])
        head[1].metric("Training eligible", figures["training_eligible"])
        head[2].metric("Blocked", figures["blocked"])
        head[3].metric("Matrix rows", dataset["matrix"]["row_count"])

        readiness = dataset["readiness"]
        st.caption(("DATASET_READY: yes" if readiness["dataset_ready"]
                    else "DATASET_READY: no — " + str(readiness["first_blocker"])))

        # The two breakdowns are rendered as separate lists, NOT as paired rows. Zipping
        # them side by side implied that primary[i] and terminal[i] describe the same
        # candidates, which the two orderings do not guarantee — it happens to hold here
        # and would silently mislead the first time either list gained an entry.
        for title, breakdown in (("Where each candidate stops",
                                  figures["primary_blockers"]),
                                 ("What no decision could clear",
                                  figures["terminal_blockers"])):
            st.markdown(f"**{title}**")
            header = st.columns([6, 2])
            for column, heading in zip(header, ("Blocker", "Strokes")):
                column.markdown(f"**{heading}**")
            for blocker, count in breakdown.items():
                line = st.columns([6, 2])
                line[0].caption(blocker)
                line[1].caption(str(count))
        st.caption(document["blockers"]["primary_versus_terminal"])

        st.markdown("**The two candidate sources**")
        for name, shortfall in (dataset["candidate_sources"] or {}).items():
            st.caption(f"{name}: {shortfall}")
        project = figures["project_event_blockers"]
        if isinstance(project, dict):
            header = st.columns([6, 2])
            for column, title in zip(header, ("Project event blocker", "Events")):
                column.markdown(f"**{title}**")
            for blocker, count in project.items():
                line = st.columns([6, 2])
                line[0].caption(blocker)
                line[1].caption(str(count))

        st.markdown("**Per target class**")
        header = st.columns([3, 2, 2, 3])
        for column, title in zip(header, ("Target class", "Candidates", "Eligible",
                                          "State")):
            column.markdown(f"**{title}**")
        for label, row in (dataset["class_distribution"]["per_class"] or {}).items():
            if not row["candidate_strokes"]:
                continue
            line = st.columns([3, 2, 2, 3])
            line[0].markdown(label)
            line[1].caption(str(row["candidate_strokes"]))
            line[2].caption(str(row["total"]))
            line[3].caption(row["state"])
        st.caption(dataset["class_distribution"]["zero_is_not_missing"])

        st.markdown("**The frozen split**")
        split = dataset["split"]
        line = st.columns(4)
        line[0].caption(f"unit: {split['split_unit']}")
        line[1].caption(f"train groups: {split['train_count']}")
        line[2].caption(f"validation groups: {split['validation_count']}")
        line[3].caption(f"test groups: {split['test_count']}")
        st.caption(split["split_unit_note"])
        st.caption(f"method {split['split_method']} · seed {split['random_seed']} · "
                   f"leakage free {split['leakage_free']}")

        st.caption(f"freeze {freeze['dataset_manifest_version']} · digest "
                   f"{freeze['reproducibility_digest']} · training permitted "
                   f"{freeze['training_permitted']}")
        st.caption(dataset["feature_schema"][
            "features_measured_is_not_the_schema_size"])


def _model_training() -> None:
    """
    Classifier training and benchmarking: what ran, what did not, and why.

    Read from the written evaluation artefacts through the service. This view fits
    nothing, computes no metric and never renders an absent metric as a number — a 0.0
    beside a model that was never fitted would rank it against one that was.
    """
    document = MTS.published()
    with st.expander("🧪 Stroke classifier training & benchmark", expanded=False):
        if document["state"] != "PUBLISHED":
            st.info("No training run has been recorded. Missing: "
                    + ", ".join(document["missing_artefacts"]))
            return

        evaluation = document["evaluation"]
        gate = evaluation["training_gate"]
        counts = gate["counts"]

        head = st.columns(4)
        head[0].metric("Training eligible", counts["training_eligible"])
        head[1].metric("Train rows", counts["train_rows"])
        head[2].metric("Validation rows", counts["validation_rows"])
        head[3].metric("Test rows", counts["test_rows"])

        st.caption("TRAINING_PERMITTED: "
                   + ("yes" if gate["training_permitted"] else
                      "no — " + str(gate["first_blocker"])))
        st.caption(gate["why_a_shut_gate_is_a_result"])

        st.markdown("**Estimators**")
        header = st.columns([3, 2, 3, 4])
        for column, title in zip(header, ("Model", "State", "Package", "Blocker")):
            column.markdown(f"**{title}**")
        for name, record in (evaluation["estimator_results"] or {}).items():
            line = st.columns([3, 2, 3, 4])
            line[0].markdown(name.replace("_", " ").title())
            line[1].caption(record["state"])
            line[2].caption(f"{record['package']} {record['package_version'] or '—'}")
            line[3].caption(str(record.get("blocker") or "—"))

        st.markdown("**Comparison**")
        comparison = document["comparison"]
        header = st.columns([3, 2, 2, 2, 2])
        for column, title in zip(header, ("Model", "Val macro-F1", "Val weighted-F1",
                                          "Test macro-F1", "Accuracy")):
            column.markdown(f"**{title}**")
        for row in comparison["rows"]:
            line = st.columns([3, 2, 2, 2, 2])
            line[0].markdown(row["model"].replace("_", " ").title())
            line[1].caption(str(row["validation_macro_f1"]))
            line[2].caption(str(row["validation_weighted_f1"]))
            line[3].caption(str(row["test_macro_f1"]))
            line[4].caption(str(row["accuracy"]))
        st.caption(comparison["never_zero"])

        st.markdown("**The training gate**")
        header = st.columns([4, 1, 5])
        for column, title in zip(header, ("Requirement", "Met", "Needs")):
            column.markdown(f"**{title}**")
        for requirement in gate["requirements"]:
            line = st.columns([4, 1, 5])
            line[0].markdown(requirement["requirement"].replace("_", " ").title())
            line[1].caption("yes" if requirement["met"] else "no")
            line[2].caption(requirement["needs"])

        st.markdown("**Pipeline gates**")
        readiness = evaluation["activation_readiness"]
        line = st.columns(len(readiness["states"]))
        for column, (name, met) in zip(line, readiness["states"].items()):
            column.caption(f"{name}: {'yes' if met else 'no'}")
        st.caption(readiness["training_does_not_activate"])

        artifact = document["artifact"]
        st.caption(f"registry {artifact['registry_status']} · freeze digest "
                   f"{artifact['dataset_freeze_digest']} · seed "
                   f"{artifact['random_seed']} · fits {artifact['fit_calls']}")
        st.caption(evaluation["augmentation_note"])


def _project_annotation() -> None:
    """
    Human annotation of this project's own events: who may label, and what is labelled.

    Read from the written status artefact through the service. **No classifier output
    appears in this panel** — not a label, not a score, not a confidence. A reviewer
    shown the machine's answer is being shown the answer, and the packet contents are
    governed by the annotation protocol rather than by what fits on screen.
    """
    document = PAS.published()
    with st.expander("🧑‍⚖️ Project event annotation & ground truth", expanded=False):
        if document["state"] != "PUBLISHED":
            st.info("No annotation status has been recorded. Missing: "
                    + ", ".join(document["missing_artefacts"]))
            return

        status = document["status"]
        figures = status["counts"]
        gate = status["reviewer_gate"]
        readiness = status["readiness"]

        head = st.columns(4)
        head[0].metric("Events with features", figures["project_events_with_features"])
        head[1].metric("Annotated", figures["annotated"])
        head[2].metric("Approved ground truth", figures["approved_ground_truth"])
        head[3].metric("Training candidates", figures["training_candidates"])

        st.caption("ANNOTATION_AVAILABLE: "
                   + ("yes" if readiness["annotation_available"] else "no")
                   + " · DATASET_READY: "
                   + ("yes" if readiness["dataset_ready"] else "no"))
        st.caption(readiness["availability_is_not_readiness"])

        st.markdown("**Who may create ground truth**")
        line = st.columns([3, 3, 2])
        line[0].caption("eligible roles: " + ", ".join(gate["eligible_roles"]))
        line[1].caption("refused: " + ", ".join(gate["refused_roles"]))
        line[2].caption(f"registered: {gate['registered_reviewers']} · eligible: "
                        f"{gate['eligible_reviewers']}")
        st.caption(gate["qualification_is_never_inferred"])

        st.markdown("**Annotation states**")
        header = st.columns([3, 2, 5])
        for column, title in zip(header, ("State", "Events", "Meaning")):
            column.markdown(f"**{title}**")
        for state, meaning in (status["quality_control"]["state_meaning"] or {}).items():
            row = st.columns([3, 2, 5])
            row[0].markdown(state)
            row[1].caption(str(status["quality_control"]["by_state"].get(state, "—")))
            row[2].caption(meaning)

        st.markdown("**Blockers**")
        for blocker in readiness["blockers"]:
            st.caption(blocker)
        st.caption(readiness["small_dataset_note"])

        queue = document["queue"]
        st.caption(f"queue {queue['annotation_packet_version']} · "
                   f"{queue['packet_count']} blind packets · seed "
                   f"{queue['randomization_seed']} · sampling {queue['sampling']}")
        st.caption("packet order excludes: "
                   + ", ".join(queue["ordering_excludes"]))
        verification = queue["packet_verification"]
        st.caption(f"packets checked {verification['packets_checked']} · all free of "
                   f"model output: {verification['all_safe']}")
        st.caption(status["the_two_are_different"])


def _inputs(ctx) -> None:
    st.markdown("<div class='bd-section'>📡 Classification inputs</div>",
                unsafe_allow_html=True)
    panel = TQ.panel(ctx["frames"])
    for row in panel["rows"]:
        line = st.columns([3, 1, 3])
        line[0].markdown(f"**{row['name']}**")
        line[1].markdown(row["glyph"])
        line[2].caption(row["value"])
    st.caption("Shot naming requires more than pose detection: it requires validated "
               "trajectory, contact and attribution evidence, and an approved label "
               "policy.")
    for line in TQ.why_strokes_unavailable(ctx["frames"]):
        st.markdown(f"- {line}")


def _measured_distribution(ctx) -> None:
    """
    The distribution of events the classifier ACTUALLY emitted, per label and per player.

    Separate from the taxonomy table below, which lists every declared stroke name and
    reports that none is active. Merging the two would put real counts and permanent
    dashes in one column and invite the reader to compare them.
    """
    st.markdown("<div class='bd-section'>📐 Measured event distribution</div>",
                unsafe_allow_html=True)
    match = SE.match_shot_counts(ctx["frames"])
    from streamlit_app.services import player_identity_service as PIDS
    player = PIDS.player_shot_counts(ctx["frames"], ctx["labels"])
    if not match["counts"]:
        st.info("No classified event was produced for this analysis, so there is no "
                "measured distribution to show.")
        return

    people = sorted({row["track_id"] for row in player["rows"]})
    header = st.columns([3] + [2] * len(people) + [2])
    header[0].markdown("**Label**")
    for column, track in zip(header[1:], people):
        column.markdown(f"**{ctx['labels'].get(track) or 'Unnamed'}**")
    header[-1].markdown("**Match**")

    for label in match["labels"]:
        line = st.columns([3] + [2] * len(people) + [2])
        line[0].markdown(label.replace("_", " ").title())
        for column, track in zip(line[1:], people):
            value = (player["counts"].get(track) or {}).get(label)
            # A dash, never a 0: this player has no ATTRIBUTED event with this label,
            # which is a statement about attribution and not about how much they played.
            column.markdown(str(value) if value is not None else "—")
        line[-1].markdown(str(match["counts"][label]))

    st.caption("The match column is read from the events themselves, not summed from "
               "the player columns — most events are attributable to nobody, and a sum "
               "would silently drop them.")
    if player["excluded_rows"]:
        st.caption("Attributable to nobody: "
                   + " · ".join(f"{row['count']} {row['display']}"
                                for row in player["excluded_rows"]) + ".")


def _match(ctx) -> None:
    st.markdown("<div class='bd-section'>🏸 Match shot distribution</div>",
                unsafe_allow_html=True)
    distribution = STK.match_distribution(ctx["frames"], ctx["labels"])
    players = distribution["players"][:2]
    header = st.columns([3] + [2] * len(players) + [2])
    header[0].markdown("**Shot Type**")
    for column, player in zip(header[1:], players):
        column.markdown(f"**{player}**")
    header[-1].markdown("**Total**")
    for row in distribution["rows"]:
        line = st.columns([3] + [2] * len(players) + [2])
        line[0].markdown(row["display"])
        for column, player in zip(line[1:], players):
            column.markdown(row["players"][player]["display"])
        line[-1].markdown(row["total_display"])
    st.caption(distribution["total_message"])

    st.markdown("<div class='bd-section'>🎯 Match serve distribution</div>",
                unsafe_allow_html=True)
    serves = STK.match_distribution(ctx["frames"], ctx["labels"],
                                    labels=STK.SERVE_LABELS)
    for row in serves["rows"]:
        line = st.columns([3] + [2] * len(players))
        line[0].markdown(row["display"])
        for column, player in zip(line[1:], players):
            column.markdown(row["players"][player]["display"])
    st.caption(serves["total_message"])


def _comparison(ctx, labels) -> None:
    """
    Two players on one category, or the reason there is nothing to compare.

    The category gate is checked before either count is looked up. Comparing an inactive
    category would render "0 versus 0", which reads as two players who never smashed
    rather than as a category nobody can count.
    """
    st.markdown("<div class='bd-section'>📊 Shot & serve comparison</div>",
                unsafe_allow_html=True)
    if len(labels) < 2:
        st.info("Two tracked players are needed for a comparison.")
        return
    row = st.columns(3)
    first = row[0].selectbox("Player A", labels, key="sh_cmp_a")
    second = row[1].selectbox("Player B", labels, index=1, key="sh_cmp_b")
    category = row[2].selectbox("Category",
                                list(STK.SHOT_LABELS) + list(STK.SERVE_LABELS),
                                key="sh_cmp_cat",
                                format_func=lambda c: c.replace("_", " ").title())
    result = STK.compare_category(category, first, second, ctx["frames"])
    for sentence in result["sentences"]:
        st.markdown(sentence)
    st.caption(result["no_ranking_unasked"])



# ==================================================================== video workflow
def _stem(payload) -> str:
    """The export filename stem. Falls back in the service-shaped way, not with `or`."""
    name = (payload.get("session_metadata") or {}).get("session_id")
    if name:
        return str(name)
    return "session"


def _open_previous() -> None:
    """
    Open a stored run without re-running anything.

    Reads through `pipeline_service`, the same loader the Overview screen uses, so a run
    opened here and the same run opened there are the same object.
    """
    previous = PS.list_analyses()
    if not previous:
        return
    st.markdown("<div class='bd-section'>Open a previous analysis</div>",
                unsafe_allow_html=True)
    labels = {f"{row['session_id']} \u00b7 {row['players']} players": row["session_id"]
              for row in previous}
    columns = st.columns([4, 1])
    choice = columns[0].selectbox("Previous runs", list(labels), key="sh_prev",
                                  label_visibility="collapsed")
    if columns[1].button("Open", key="sh_open", width="stretch", type="primary"):
        loaded = PS.load_analysis(labels[choice])
        if loaded is not None:
            st.session_state["analysis"] = loaded
            st.rerun()
    st.caption("Reads the stored result. No inference is re-run.")


def _facts_row(facts) -> None:
    """The metadata strip. A missing value says so; it never prints as zero."""
    columns = st.columns(len(facts))
    for column, fact in zip(columns, facts):
        value = fact["value"]
        column.markdown(
            MC.html(fact["label"],
                    str(value) if value is not None else "Not available",
                    fact["icon"], available=value is not None),
            unsafe_allow_html=True)


def _status_banner(state) -> None:
    """
    Analysis state, and the one limitation that changes how the results read.

    THE RESEARCH BANNER THAT USED TO BE HERE IS GONE. It printed the retired
    ShuttleSet22 classifier's three governance tokens - its research-only marker, its
    ship verdict and its readiness flag - which described that model's standing rather
    than anything about the video in front of the reader. The current chain is a trained
    contact detector feeding a trained stroke classifier, and that framing is obsolete.
    The tokens are not spelled out here: the guard on them is a verbatim substring ban
    over this whole file, and naming them would be the thing it forbids.

    What replaces it is the limitation that is still true and still matters: the labels
    are model output, and this video carries no human annotation, so their accuracy here
    cannot be measured. Dropping that too would have been scrubbing rather than tidying.
    The sentence itself is a constant in the service, because this view's own guard bans
    a substring that the honest wording contains.
    """
    st.info(f"**Analysis state \u2014 `{state['state']}`**"
            f"\n\n{state['detail']}")
    st.caption(VA.EVENTS_ARE_MODEL_OUTPUT)
    live = VA.live_classification()
    if not live["available"]:
        st.warning(f"**Stroke classification**\n\n{live['notice']}"
                   f"\n\n{live['reason']}")


def _upload(ctx) -> None:
    """
    Upload, validate and start, through the service the Overview screen already uses.

    Nothing is duplicated: `pipeline_service` owns storing, validating and running the
    perception stack, and this page is one more caller of it.
    """
    st.markdown("<div class='bd-section'>1 \u00b7 Upload and analysis controls</div>",
                unsafe_allow_html=True)
    limit = PS.streamlit_upload_limit_mb()
    # While no video is cleared the box is shut: not one byte arrives, so nothing can be hashed.
    eligibility = VE.processing_status()
    attesting = eligibility["state"] != VE.OPEN and VE.attestation_allowed()
    blocked = eligibility["state"] != VE.OPEN and not attesting
    if blocked:
        st.warning(VE.blocked_text(eligibility))
    from streamlit_app.dashboard.views import overview as OV
    authorised_by = OV.attestation_controls("sh") if attesting else None
    inputs_off = blocked or (attesting and not authorised_by)
    columns = st.columns([3, 2])
    uploaded = columns[0].file_uploader(
        f"Match video (up to {limit} MB)" if limit else "Match video",
        type=["mp4", "mov", "avi", "mkv"], key="sh_upload", disabled=inputs_off)
    typed = columns[1].text_input("\u2026or a path already on this machine", "",
                                  key="sh_path", disabled=inputs_off)
    columns[0].caption("Supported formats: MP4, MOV, AVI, MKV.")

    stored = None
    if uploaded is not None:
        size = getattr(uploaded, "size", None)
        fingerprint = (uploaded.name, int(size) if size else None)
        if st.session_state.get("_sh_fingerprint") != fingerprint:
            try:
                with st.spinner(f"Storing {uploaded.name}\u2026"):
                    stored = PS.store_upload_stream(uploaded)
                    if authorised_by:
                        OV.attest_quietly(stored["path"], authorised_by)
                    stored = PS.require_eligible_upload(stored)
                st.session_state["_sh_fingerprint"] = fingerprint
            except PS.PipelineError as exc:
                st.error(f"{exc.code}: {exc.detail}")
    elif typed.strip():
        try:
            if authorised_by:
                OV.attest_quietly(typed, authorised_by)
            stored = PS.adopt_local_path(typed)
        except PS.PipelineError as exc:
            st.error(f"{exc.code}: {exc.detail}")
    if stored:
        st.session_state["uploaded_video"] = stored
        st.session_state["video_id"] = stored["video_id"]

    video = st.session_state.get("uploaded_video")
    metadata = None
    if video:
        st.markdown(f"**{video['display_name']}**")
        OV.licence_notes(video)
        metadata = PS.validate_video(video["path"])
        st.session_state["video_metadata"] = metadata
        _facts_row(VA.video_facts(metadata, video))
        if not metadata.get("valid"):
            code = metadata.get("error_code", "VIDEO_INVALID")
            st.error(f"{code}: {metadata.get('reason')}")
            st.caption("Nothing downstream runs on a file that cannot be decoded.")

    state = VA.analysis_state(video, metadata, False, ctx.get("analysis"))
    st.markdown("<div class='bd-section'>2 \u00b7 Analysis status</div>",
                unsafe_allow_html=True)
    _status_banner(state)
    if not video:
        st.caption("Nothing is analysed until you press Start. Uploading a file runs "
                   "no inference.")
        return
    if not (metadata or {}).get("valid"):
        return

    controls = st.columns([2, 3, 2, 2])
    domain = controls[0].selectbox("Declared content",
                                   [c[0] for c in PS.DOMAIN_CHOICES], key="sh_sport")
    sport, declared = PS.domain_selection(domain)
    seconds = controls[1].slider("Seconds to analyse", 2.0, 120.0, 10.0, 1.0,
                                 key="sh_secs")
    start_at = controls[2].number_input("Start at (s)", 0.0, 1e5, 0.0, 10.0,
                                        key="sh_start")
    annotate = controls[3].checkbox("Annotated video", value=False, key="sh_annot")
    st.caption("The content is declared by you. Court validity failed as a sport "
               "discriminator, so the system cannot tell and does not guess.")

    if st.button("\u25b6 Start analysis", type="primary", key="sh_go"):
        try:
            run = PS.start_analysis(video["video_id"], video["path"], seconds,
                                    start_at, sport, declared, annotate, {})
        except PS.PipelineError as exc:
            st.error("%s: %s" % (exc.code, exc.detail))
            return
        bar = st.progress(0.0, text="starting\u2026")

        def on_progress(progress_state):
            shown = VA.progress(progress_state)
            bar.progress(shown["fraction"], text=shown["text"])

        with st.spinner("Running the pipeline\u2026"):
            out = run.run(on_progress, timeout_seconds=3600.0)
        bar.empty()
        if not out.get("ok"):
            error = out.get("error") or {}
            code = error.get("code", "PIPELINE_FAILED")
            if failure_shown_to_server_only(code, error, out):
                return
            st.error(f"{code}: {error.get('detail')}")
            if out.get("log_tail"):
                with st.expander("Last lines the analysis printed"):
                    st.code("\n".join(out["log_tail"])[-4000:])
            return
        st.session_state["analysis"] = out["result"]
        st.rerun()


def failure_shown_to_server_only(code, error, out) -> bool:
    """
    In an enforced (production or multi-user) process, a failed analysis shows the user its
    code, the plain sentence for it and a reference, and writes the detail and the last log
    lines to the server's own log instead. Those lines can carry stack traces, server paths
    and library versions (round 005, information disclosure, LOW). In local development
    nothing changes: the operator still sees the detail and the log on the page.
    """
    from streamlit_app.security import boundary as _boundary
    if _boundary.status().get("mode") != _boundary.ENFORCED:
        return False
    import hashlib
    import time as _time
    reference = hashlib.sha256(("%r|%r" % (_time.time(), code)).encode("utf-8")).hexdigest()[:12]
    sys.stderr.write(json.dumps({"event": "ANALYSIS_FAILED", "reference": reference,
                                 "code": code, "detail": error.get("detail"),
                                 "log_tail": list(out.get("log_tail") or [])[-25:]},
                                default=str) + "\n")
    sentence = PS.ERROR_MESSAGES.get(code, "The analysis did not complete.")
    sentence = sentence.replace(" Technical details are below.", "")
    st.error(f"{code}: {sentence} Reference {reference}: give it to your administrator, "
             f"who can find the details in the server log.")
    return True


def _preview(ctx) -> None:
    """The video, with event and rally markers offered as seek points."""
    st.markdown("<div class='bd-section'>3 \u00b7 Video preview</div>",
                unsafe_allow_html=True)
    analysis = ctx.get("analysis") or {}
    source = analysis.get("annotated_video") or (
        st.session_state.get("uploaded_video") or {}).get("path")
    if not source or not os.path.exists(str(source)):
        st.caption("No video file is available for playback in this session.")
        return
    if analysis.get("annotated_video"):
        st.caption("Showing the annotated render produced by this analysis.")
    options = {"Start of video": 0}
    for row in VA.stroke_event_rows(ctx["frames"], ctx.get("labels")):
        if row.get("timestamp_seconds") is not None:
            stamp = row["timestamp_seconds"]
            options[f"Event {row['event_id']} \u00b7 {stamp}s"] = stamp
    _canonical_rallies(ctx)
    for row in VA.rally_rows(ctx["frames"])["rallies"]:
        if row.get("start_seconds") is not None:
            begin = row["start_seconds"]
            options[f"Rally {row['rally_ref']} \u00b7 {begin}s"] = begin
    seek = 0
    if len(options) > 1:
        chosen = st.selectbox("Jump to", list(options), key="sh_seek")
        seek = VA.seek_seconds(options[chosen])
    else:
        st.caption("No event or rally marker was produced for this analysis, so the "
                   "only seek point is the start.")
    if VE.check(analysis)["state"] != VE.CLEARED:
        st.caption("The rights records do not clear this video, so it is not played here.")
        return
    st.video(str(source), start_time=seek)


def _events_table(ctx) -> None:
    st.markdown("<div class='bd-section'>4 \u00b7 Stroke events</div>",
                unsafe_allow_html=True)
    rows = VA.stroke_event_rows(ctx["frames"], ctx.get("labels"))
    if not rows:
        st.info("No stroke-event candidate was produced for this analysis. The contact "
                "layer ran and emitted none \u2014 that is a detection outcome, not a "
                "result being withheld.")
        return
    st.dataframe(rows, width="stretch")
    st.caption("The label and confidence columns are empty on every row by "
               "design. The state column carries the reason.")


def _rally_table(ctx) -> None:
    st.markdown("<div class='bd-section'>5 \u00b7 Rally analysis</div>",
                unsafe_allow_html=True)
    _canonical_rallies(ctx)
    rallies = VA.rally_rows(ctx["frames"])
    if not rallies["available"]:
        st.info(rallies["message"])
        return
    st.dataframe(rallies["rallies"], width="stretch")
    st.caption(f"An unsupported serve appears as `{VA.UNREPRESENTABLE_SERVE}` "
               f"and is never replaced with a guessed label.")


def _canonical_rallies(ctx) -> None:
    """Publish the one rally record set for this analysis before a section reads it."""
    from streamlit_app.dashboard.views import contact_stroke as CS
    CS.canonical_rallies(ctx)


def _analytics_panel(ctx) -> None:
    st.markdown("<div class='bd-section'>6 \u00b7 Match analytics</div>",
                unsafe_allow_html=True)
    st.warning("**RESEARCH ANALYTICS \u2014 not production-certified performance.**")
    _canonical_rallies(ctx)
    report = VA.match_analytics(ctx["frames"], ctx.get("labels"))
    cards = st.columns(4)
    for column, (title, key) in zip(cards, (("Total rallies", "total_rallies"),
                                            ("Events per rally", "events_per_rally"),
                                            ("Longest rally (s)",
                                             "longest_rally_seconds"),
                                            ("Stroke events", "total_events"))):
        value = report.get(key)
        column.markdown(
            MC.html(title, str(value) if value is not None else "Not available",
                    "\U0001f4ca", available=value is not None),
            unsafe_allow_html=True)
    st.write({"player_event_count": report["player_event_count"],
              "classified_events": report["classified_events"],
              "unclassified_events": report["unclassified_events"],
              "unsupported_serves": report["unsupported_serves"],
              "low_confidence_events": report["low_confidence_events"]})
    st.caption(report["zero_note"])
    left, right = st.columns(2)
    left.markdown("**Player movement**")
    left.write(report["player_movement"] or "No measured court position.")
    right.markdown("**Shuttle tracking**")
    right.write(report["shuttle_tracking"])


def _perception_panel(ctx) -> None:
    detection = VA.detection_summary(ctx["frames"])
    tracking = VA.tracking_summary(ctx["frames"])
    left, right = st.columns(2)
    left.markdown("<div class='bd-section'>Player detection</div>",
                  unsafe_allow_html=True)
    left.write({k: detection[k] for k in
                ("frames", "player_detections", "confirmed_detections",
                 "distinct_tracks", "racket_detections", "provenance")})
    right.markdown("<div class='bd-section'>Shuttle tracking</div>",
                   unsafe_allow_html=True)
    right.write({k: tracking[k] for k in
                 ("frames_with_shuttle", "frames_without_shuttle", "coverage",
                  "shuttle_provenance", "mean_confidence")})
    right.caption(tracking["coverage_note"])
    found = VA.warnings(ctx["frames"])
    if found:
        st.markdown("**Warnings**")
        st.dataframe(found, width="stretch")


def _exports(ctx) -> None:
    st.markdown("<div class='bd-section'>7 \u00b7 Export</div>",
                unsafe_allow_html=True)
    payload = VA.session_payload(ctx.get("analysis"), ctx["frames"],
                                 st.session_state.get("video_metadata"),
                                 st.session_state.get("uploaded_video"),
                                 ctx.get("labels"))
    st.download_button("Download analysis (JSON)",
                       json.dumps(payload, indent=1, ensure_ascii=False, default=str),
                       file_name=f"{_stem(payload)}_video_analysis.json",
                       mime="application/json", key="sh_dl_json")
    rows = payload["stroke_events"]
    if rows:
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=list(rows[0]))
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
        st.download_button("Download stroke events (CSV)", buffer.getvalue(),
                           file_name="stroke_events.csv", mime="text/csv",
                           key="sh_dl_csv")
    st.caption("Original pipeline output only. Manual corrections are stored "
               "separately by the review service and are never merged into this file.")


def render(ctx) -> None:
    """
    The primary video-analysis page.

    ORDER MATTERS HERE. The upload control comes first because the question a user
    arrives with is "analyse my match", and a page that opens on a taxonomy table reads
    as a reference document rather than a tool. The taxonomy, activation, dataset and
    audit sections are all still here, below, where somebody looking for them will find
    them - none of it was deleted.

    THE PAGE STILL COMPUTES NOTHING. Every figure above comes from
    `video_analysis_service`; every figure below comes from the services that were
    already behind this page. That is enforced, not merely intended: test_23, test_24
    and test_25 read this file and reject a name, a sum or a pipeline import.
    """
    _upload(ctx)

    if ctx["analysis"] is None:
        st.divider()
        st.info("No video analysis is available yet.\n\n"
                "Upload and process a video above to see stroke events, rallies and "
                "match analytics.")
        _open_previous()
        return

    st.divider()
    _preview(ctx)
    st.divider()
    _perception_panel(ctx)
    st.divider()
    _events_table(ctx)
    st.divider()
    _rally_table(ctx)
    st.divider()
    _analytics_panel(ctx)
    st.divider()
    _exports(ctx)

    st.divider()
    with st.expander("Shot & serve taxonomy, activation and audit (research detail)"):
        _research(ctx)


def _research(ctx) -> None:
    """
    Everything this page carried before the video workflow was added.

    Kept whole rather than trimmed. Each section answers a question somebody asked in a
    previous brief, and the states it distinguishes - INACTIVE against NOT_DECLARED
    against SHOT_CANDIDATE - are exactly the distinctions a summary would collapse.
    """
    if not ctx["bundles"]:
        ES.no_players()
        return

    capability = CAP.stroke_capability(ctx["frames"])
    CP.engine_vs_data("Shot classification", capability["engine"], capability["state"],
                      capability["why_no_named_strokes"])
    _status(ctx)

    labels = list(ctx["tracks"])
    chosen = st.selectbox("Player", labels, key="sh_player")
    st.markdown(f"<div class='bd-section'>\U0001f3f8 Shot classification "
                f"\u2014 {SAFE.text(chosen)}</div>", unsafe_allow_html=True)

    rows = STK.shot_rows(ctx["frames"], per_player=True)
    if all(row["count"] is None for row in rows):
        st.info("Shot classification counts are not available because the current "
                "stroke categories are not active.")
    _table("Shot types", rows, "sh_shots")

    st.markdown("<div class='bd-section'>\U0001f3af Serve analysis</div>",
                unsafe_allow_html=True)
    _table("Serve types", STK.serve_rows(ctx["frames"], per_player=True),
           "sh_serves")
    st.caption("Serve labels are kept separate from rally strokes. The taxonomy declares "
               "one serve label; high, low and flick serve are not declared at all.")

    st.divider()
    _comparison(ctx, labels)
    st.divider()
    _candidates(ctx)
    st.divider()
    _timeline(ctx)
    st.divider()
    _chain(ctx)
    st.divider()
    _scope_split(ctx)
    _measured_distribution(ctx)
    st.divider()
    _match(ctx)
    st.divider()
    _inputs(ctx)

    st.markdown("<div class='bd-section'>\u26a0\ufe0f Classification limitations</div>",
                unsafe_allow_html=True)
    st.markdown("The current analysis does not have active validated stroke "
                "classification for these shot categories.")
    st.caption(STK.NOT_VALIDATED)
    _states()

    _activation(ctx)
    _training_dataset()
    _source_video(ctx)
    _final_dataset()
    _model_training()
    _project_annotation()
    _annotation(ctx)
    _domain_review(ctx)
    _dataset(ctx)
    _audit(ctx)

    CP.panel(ctx["frames"], key="shots_cap")
    PLR.advanced_details(ctx["bundles"], key="shots_adv", names=ctx["labels"],
                         player_labels=ctx["player_labels"])

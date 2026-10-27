"""
Mutation check for the four-player annotation app.

    .venv313\\Scripts\\python.exe -X utf8 four_player_annotation/tests/mutation_check.py
    .venv313\\Scripts\\python.exe -X utf8 four_player_annotation/tests/mutation_check.py --hitter

(--hitter: the blind hitter ground-truth workflow's mutants, against its own tests.
 --test15: the guards only test 15 checks, against its known failure; see TEST15_MUTANTS.)

Each mutant removes ONE safeguard in a COPY of the app (in a temporary folder), and the app's
tests must then fail. The repository is never modified. The run stops if a test run leaves
anything behind: a change in `git status`, a file in the app's git-ignored data folder, or a
change in the user's audit-anchor folder. Takes several minutes (one run of the suite per
mutant, 4 at a time). Exit 0 only when every mutant is killed and nothing was left behind.
"""
import concurrent.futures as cf
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(APP)
PY = sys.executable
REPO_DATA = os.path.join(APP, "data")
REAL_ANCHORS = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser(
    os.path.join("~", ".local", "state")), "badminton_pro", "audit_anchors")


def git_status():
    r = subprocess.run(["git", "-C", REPO, "status", "--porcelain", "--untracked-files=all"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.stdout.splitlines()


def anchor_state():
    if not os.path.isdir(REAL_ANCHORS):
        return None
    out = {}
    for n in sorted(os.listdir(REAL_ANCHORS)):
        p = os.path.join(REAL_ANCHORS, n)
        if os.path.isfile(p):
            with open(p, "rb") as fh:
                out[n] = hashlib.sha256(fh.read()).hexdigest()
    return out


def temp_folders():
    t = tempfile.gettempdir()
    return {n for n in os.listdir(t) if n.startswith("fpa_") and os.path.isdir(os.path.join(t, n))}


GIT_BEFORE, ANCHORS_BEFORE, TEMP_BEFORE = git_status(), anchor_state(), temp_folders()


def side_effects():
    """Anything a run must never leave behind in the repository or the real anchor journal."""
    out = []
    if anchor_state() != ANCHORS_BEFORE:
        out.append("THE USER'S AUDIT-ANCHOR FOLDER CHANGED")
    extra = sorted(set(os.listdir(REPO_DATA)) - {".gitignore"}) if os.path.isdir(REPO_DATA) \
        else []
    if extra:
        out.append("APP DATA FOLDER HAS %s" % extra)
    left = sorted(temp_folders() - TEMP_BEFORE)
    if left:
        out.append("TEMP FOLDERS LEFT: %s" % left[:5])
    now = git_status()
    if now != GIT_BEFORE:
        out.append("GIT STATUS CHANGED: %s" % sorted(set(now) ^ set(GIT_BEFORE))[:10])
    return out


MUTANTS = [
    ("video: no gate check", "video.py",
     '        if not isinstance(gate, dict) or gate.get("verdict") != R.PASS or \\',
     "        if False and \\"),
    ("video: bytes not compared", "video.py", '        if sha != gate.get("sha256"):',
     "        if False:"),
    ("service: gate not re-checked", "annotation.py", '        if g["verdict"] != R.PASS:',
     "        if False:"),
    ("service: annotator role ignored", "annotation.py", '        if not roles["annotate"]:',
     "        if False:"),
    ("service: reviewer role ignored", "annotation.py", '        if not roles["review"]:',
     "        if False:"),
    ("service: own annotation reviewable", "annotation.py",
     '        if self.actor == rec.get("annotator_id") or self.actor in (',
     "        if False and self.actor in ("),
    ("service: no confirmation needed", "annotation.py",
     "        if not (confirm_hitter is True and confirm_stroke is True):", "        if False:"),
    ("service: unresolved hitter submittable", "annotation.py",
     "        if rec[\"hitter\"] == SC.HITTER_UNRESOLVED:", "        if False:"),
    ("service: unresolved stroke submittable", "annotation.py",
     "        if rec[\"stroke_status\"] == SC.UNRESOLVED:", "        if False:"),
    ("service: edit keeps confirmations", "annotation.py",
     '            new["hitter_confirmed_by"] = None\n            new["stroke_confirmed_by"] = None\n'
     '            if rec["status"]',
     '            pass\n            if rec["status"]'),
    ("service: edited verified stays verified", "annotation.py",
     "            if rec[\"status\"] in (SC.PENDING, SC.VERIFIED, SC.NEEDS_REVIEW, SC.REJECTED):",
     "            if rec[\"status\"] in (SC.PENDING, SC.NEEDS_REVIEW, SC.REJECTED):"),
    ("service: exact duplicate accepted", "annotation.py",
     '            if e["contact_frame"] == frame:\n                raise',
     '            if False:\n                raise'),
    ("service: frame range unchecked", "annotation.py",
     "        if not isinstance(frame, int) or isinstance(frame, bool) or not \\",
     "        if False and \\"),
    ("service: anyone deletes", "annotation.py",
     '        if rec["annotator_id"] != self.actor:', "        if False:"),
    ("service: approve without submission", "annotation.py",
     "            if rec[\"status\"] != SC.PENDING:\n                raise ActionRefused(\"ONLY_A_SUBMITTED",
     "            if False:\n                raise ActionRefused(\"ONLY_A_SUBMITTED"),
    ("service: review-rejected reopenable", "annotation.py",
     '        if rec["status"] == SC.REJECTED and rec["review_status"] == "REJECTED":',
     "        if False:"),
    ("schema: AI/new events pre-filled", "schema.py",
     '        "hitter": HITTER_UNRESOLVED,', '        "hitter": "A",'),
    ("schema: confirmation not validated", "schema.py",
     '        if rec.get("hitter") == HITTER_UNRESOLVED or not rec.get("hitter_confirmed_by"):',
     "        if False:"),
    ("schema: reviewer may be annotator", "schema.py",
     '        elif rec.get("reviewer_id") == rec.get("annotator_id"):', "        elif False:"),
    ("schema: any label accepted", "schema.py",
     '        elif taxonomy is not None and lab not in taxonomy["labels"]:', "        elif False:"),
    ("export: policy reason dropped", "export.py", "    out.append(NO_POLICY)\n", "    pass\n"),
    ("export: taxonomy approval ignored", "export.py",
     '    if taxonomy["status"] != "APPROVED" or rec.get("taxonomy_status") != "APPROVED":',
     "    if False:"),
    ("export: footage training gate ignored", "export.py",
     '    if training_gate.get("verdict") != R.PASS:', "    if False:"),
    ("export: synthetic eligible", "export.py", '    if rec["synthetic"]:', "    if False:"),
    ("export: AI visibility ignored", "export.py", '    if rec["ai_suggestions_shown"]:',
     "    if False:"),
    ("export: training-ready never refused", "export.py",
     "        if reasons:\n            raise ExportRefused", "        if False:\n            raise ExportRefused"),
    ("export: empty export written", "export.py", "    if not rows:\n        # an empty",
     "    if False:\n        # an empty"),
    ("export: partial folder left", "export.py", "        shutil.rmtree(tmp, ignore_errors=True)\n",
     "        pass\n"),
    ("store: real and synthetic mixable", "store.py",
     '            elif rows.get("mode") != mode:', "            elif False:"),
    ("store: audit editable", "store.py",
     "    BEGIN SELECT RAISE(ABORT, 'audit history is append-only'); END;\nCREATE TRIGGER IF NOT EXISTS audit_no_delete",
     "    BEGIN SELECT 1; END;\nCREATE TRIGGER IF NOT EXISTS audit_no_delete"),
    ("store: stale revision accepted", "store.py",
     "            if row[0] != expected_revision:\n                raise ConflictError(\"EVENT_",
     "            if False:\n                raise ConflictError(\"EVENT_"),
    ("store: stale review-record revision accepted", "store.py",
     "            if row[0] != expected_revision:\n                raise ConflictError(\"RECORD_",
     "            if False:\n                raise ConflictError(\"RECORD_"),
    ("store: tampering undetected", "store.py",
     "            if _entry_sha(p, at, actor, action, eid, vsha, detail) != e:", "            if False:"),
    ("taxonomy: owner problems ignored", "taxonomy.py", "    if problems:\n        return _draft(",
     "    if False:\n        return _draft("),
    ("taxonomy: 'unknown' as a class", "taxonomy.py",
     '    if "unknown" in [x.lower() for x in labels]:', "    if False:"),
    ("rights: error passes", "rights.py",
     '            return {"verdict": BLOCKED, "uses": list(uses), "sha256": sha,',
     '            return {"verdict": PASS, "uses": list(uses), "sha256": sha,'),
    ("rights: owner list re-labels footage", "rights.py",
     '            if facts["known_from"] == "NO_PROJECT_RECORD":', "            if True:"),
    ("rights: assignment ignored", "rights.py",
     '        assigned_ann = rid in (rv.get("annotators") or [])', "        assigned_ann = True"),
    ("ai: invalid boxes kept", "ai_outputs.py",
     "        box = _box(p.get(\"bbox\"))\n        if box is None:",
     "        box = p.get(\"bbox\")\n        if box is None:"),
    ("ai: duplicate frames overwrite", "ai_outputs.py",
     '                if clean["frame_index"] in self.by_frame:', "                if False:"),
    ("ai: drift not flagged", "ai_outputs.py",
     "        if max_drift is not None and max_drift > 0.5 / fps:\n            reasons",
     "        if False:\n            reasons"),
    ("ai: id jumps not flagged", "ai_outputs.py", "                if h > 0 and step / h / (b - a) > 0.5:",
     "                if False:"),
    ("demo: builds inside the repository", "demo.py",
     "    if _inside_repository(base):", "    if False:"),
    ("ui: stroke label pre-selected", "app.py",
     'if e["stroke_label"] in tax["labels"] else None,',
     'if e["stroke_label"] in tax["labels"] else 0,'),
    ("ui: native player always on", "app.py",
     'st.toggle("Show the native player (play / pause / seek)", value=False,',
     'st.toggle("Show the native player (play / pause / seek)", value=True,'),
    ("ui: submit skips saving what is shown", "app.py",
     "            if changes:\n                cur = svc.edit(",
     "            if changes and not submitted:\n                cur = svc.edit("),
    ("settings: BOM config rejected", "settings.py",
     '    with open(path, encoding="utf-8-sig") as fh:',
     '    with open(path, encoding="utf-8") as fh:'),
    ("taxonomy: BOM file rejected", "taxonomy.py",
     'json.loads(raw.decode("utf-8-sig"))', 'json.loads(raw.decode("utf-8"))'),
    ("rights: BOM owner list unreadable", "rights.py",
     '        with open(path, encoding="utf-8-sig") as fh:',
     '        with open(path, encoding="utf-8") as fh:'),
    # practice mode (synthetic demo)
    ("demo: gate not scoped to the demo asset", "demo.py",
     "        if sha != self.demo_sha256:", "        if False:"),
    ("demo: anchor-journal definition ignored", "demo.py",
     "    return AA.inside_repository(path) or \\", "    return False or \\"),
    ("ui: other file offered in practice mode", "app.py",
     '([] if env["synthetic"] else [OTHER_FILE])', "[OTHER_FILE]"),
    ("ui: practice banner text changed", "app.py",
     'PRACTICE_BANNER = "SYNTHETIC DEMO — PRACTICE ONLY"', 'PRACTICE_BANNER = "Demo"'),
    ("ui: main practice banner missing", "app.py",
     '    if env["synthetic"]:\n        st.warning("### %s',
     '    if False:\n        st.warning("### %s'),
    ("ui: no practice hint on a refusal", "app.py",
     '        if not env["synthetic"]:\n            st.info("To practise',
     '        if False:\n            st.info("To practise'),
    ("export: practice export not named", "export.py",
     'PRACTICE_PREFIX if synthetic else "export"', '"export"'),
    ("export: practice purpose missing", "export.py",
     "PURPOSE_PRACTICE if synthetic else PURPOSE_ANNOTATION", "PURPOSE_ANNOTATION"),
    # correctness-first review workflow
    ("schema: guessed slot stored as the hitter", "schema.py",
     '    if isinstance(hu, dict) and rec.get("hitter") in SLOTS:', "    if False:"),
    ("schema: labelled stroke may carry an uncertainty", "schema.py",
     '    if isinstance(su, dict) and st == LABELLED and su.get("reason") not in '
     'LABELLED_MAY_CARRY:', "    if False:"),
    ("schema: unknown hitter valid without reason", "schema.py",
     '        if rec.get("hitter") == HITTER_UNKNOWN and not isinstance(hu, dict):',
     "        if False:"),
    ("schema: unknown stroke valid without reason", "schema.py",
     "        if st == UNKNOWN and not isinstance(su, dict):", "        if False:"),
    ("schema: status words accepted as labels", "schema.py",
     "        elif lab.strip().lower() in NOT_CLASSES:", "        elif False:"),
    ("schema: uncertainty candidates unchecked", "schema.py",
     "    elif allowed is not None and any(c not in allowed for c in cands):",
     "    elif False:"),
    ("schema: one candidate is 'between'", "schema.py",
     '    elif reason == "BETWEEN_CANDIDATES" and len(cands) < 2:', "    elif False:"),
    ("schema: required note not required", "schema.py",
     "    elif reason in NOTE_REQUIRED and not note.strip():", "    elif False:"),
    ("service: unknown hitter submitted without reason", "annotation.py",
     '        if rec["hitter"] == SC.HITTER_UNKNOWN and not rec.get("hitter_uncertainty"):',
     "        if False:"),
    ("service: unknown stroke submitted without reason", "annotation.py",
     '        if rec["stroke_status"] == SC.UNKNOWN and not rec.get("stroke_uncertainty"):',
     "        if False:"),
    ("service: reading accepted with APPROVE", "annotation.py",
     '        if decision not in ("RETURN", "REJECT"):', "        if False:"),
    ("service: reviewer reading overwrites the label", "annotation.py",
     '            detail["suggestion"] = sugg\n',
     '            new.update(sugg)\n            detail["suggestion"] = sugg\n'),
    ("service: suggested label unchecked", "annotation.py",
     '                                lab not in self.taxonomy["labels"]):',
     "                                False):"),
    ("service: guidance version not recorded", "annotation.py",
     '        self.guidance_ref = (guidance or {}).get("ref")', "        self.guidance_ref = None"),
    ("export: taxonomy-review reason dropped", "export.py",
     '    if su and su.get("reason") in SC.TAXONOMY_REVIEW_REASONS:', "    if False:"),
    ("guidance: approved guidance accepted", "guidance.py",
     "    if doc.get(\"status\") != DRAFT:", "    if False:"),
    ("guidance: label set unchecked", "guidance.py",
     '    if not isinstance(labels, dict) or sorted(labels) != sorted(taxonomy["labels"]) or \\',
     "    if not isinstance(labels, dict) or \\"),
    ("guidance: shown for another taxonomy", "guidance.py",
     '    if (target.get("id"), target.get("version")) != (taxonomy["id"], taxonomy["version"]):',
     "    if False:"),
    ("summary: practice not marked as practice", "summary.py",
     '"evidence_status": PRACTICE if store.mode == ST.SYNTHETIC else OBSERVED,',
     '"evidence_status": OBSERVED,'),
    ("summary: disagreements lost", "summary.py",
     '        if h["action"] in ("REVIEW_RETURN", "REVIEW_REJECT") and d.get("suggestion") and \\',
     "        if False and \\"),
    ("ui: guidance panel missing", "app.py",
     "        _guidance_panel(gdn)\n        _annotate_tab", "        _annotate_tab"),
    ("ui: evidence without a reason dropped silently", "app.py",
     "        if (not h_reason and (h_cands or h_note.strip())) or \\", "        if False and \\"),
    ("ui: reviewer reading not passed on", "app.py",
     "                       suggestion=sugg or None)", "                       suggestion=None)"),
    # blind two-pass protocol
    ("blind: pass view reads the other pass", "blind.py",
     '            rec = self.store.get_record(PASS, pass_key(sample_id, it["item_id"], n))',
     '            rec = self.store.get_record(PASS, pass_key(sample_id, it["item_id"], 3 - n))'),
    ("blind: another holder's content shown", "blind.py",
     '                rec = {"status": "TAKEN_BY_ANOTHER_ANNOTATOR"}       # no content',
     "                pass"),
    ("blind: adjudicator sees a single pass", "blind.py",
     "            if len(subs) == 2:\n                a, b = subs[1][\"reading\"], subs[2][\"reading\"]\n"
     "                row.update(",
     "            if subs:\n                a, b = subs[1][\"reading\"], subs[2][\"reading\"]\n"
     "                row.update("),
    ("blind: submitted pass editable", "blind.py",
     '            if cur["status"] == SUBMITTED:', "            if False:"),
    ("blind: another annotator's pass writable", "blind.py",
     '            if cur["annotator_id"] != self.actor:', "            if False:"),
    ("blind: submit without confirmation", "blind.py",
     "        if submit and confirm is not True:", "        if False:"),
    ("blind: submit rules skipped", "blind.py",
     "        problems = reading_problems(reading, self.taxonomy, submitted=submit)",
     "        problems = reading_problems(reading, self.taxonomy, submitted=False)"),
    ("blind: pass annotator adjudicates", "blind.py",
     '        if self.actor in (p[1]["annotator_id"], p[2]["annotator_id"]):', "        if False:"),
    ("blind: disagreement confirmed", "blind.py", "            if not same:", "            if False:"),
    ("blind: rationale optional", "blind.py",
     '        if not (rationale or "").strip():', "        if False:"),
    ("blind: adjudication before both passes", "blind.py",
     '        if not all(p[k] and p[k]["status"] == SUBMITTED for k in PASSES):',
     "        if False:"),
    ("blind: labelled event enters a sample", "blind.py",
     '            if e["hitter"] != SC.HITTER_UNRESOLVED or e["stroke_status"] != SC.UNRESOLVED or \\',
     "            if False and \\"),
    ("blind: anyone fixes a sample", "blind.py",
     "        self._require_adjudicator(video)\n        ids = list(event_ids or [])",
     "        ids = list(event_ids or [])"),
    ("blind: summary open to pass annotators", "blind.py",
     "        self._require_adjudicator(video)\n        ev = self.gate.check",
     "        ev = self.gate.check"),
    ("blind: comparison open to pass annotators", "blind.py",
     "        self._require_adjudicator(video)\n        s = self._sample(video, sample_id)\n"
     "        rows = []",
     "        s = self._sample(video, sample_id)\n        rows = []"),
    ("blind: assignment ignored", "blind.py",
     '        if self.actor not in (rv.get("annotators") or []):', "        if False:"),
    ("blind: both pass permissions allowed", "blind.py", "        if p1 and p2:",
     "        if False:"),
    ("blind: empty metric is a number", "blind.py", "    if den <= 0:", "    if False:"),
    ("blind: definition-unclear not excluded", "blind.py",
     "    if unclear and not re_reviewed:", "    if False:"),
    ("blind: practice not marked", "blind.py",
     '"scope": PRACTICE_SCOPE if synthetic else REAL_SCOPE,', '"scope": REAL_SCOPE,'),
    ("blind: history not redacted", "blind.py",
     '        if h["action"].startswith("BLIND_PASS") or "ADJUDICATE" in h["action"]:',
     "        if False:"),
    ("service: sampled event editable single-pass", "annotation.py",
     "        if set(changes) & set(BLIND_LOCKED) and \\", "        if False and \\"),
    ("service: sampled event submittable single-pass", "annotation.py",
     "        if event_id in BL.events_in_samples(self.store, video.sha256):\n"
     "            raise ActionRefused(\"EVENT_IN_A_BLIND_SAMPLE: submit",
     "        if False:\n            raise ActionRefused(\"EVENT_IN_A_BLIND_SAMPLE: submit"),
    ("ui: history shown unredacted", "app.py",
     "    rows = BL.redact_history(store.history(eid) if eid else store.history()[-50:])",
     "    rows = store.history(eid) if eid else store.history()[-50:]"),
    ("ui: pass annotator given the adjudicator view", "app.py",
     '    if roles["review"]:\n        _blind_adjudicator', "    if True:\n        _blind_adjudicator"),
    # video preparation: navigation and candidate moments
    ("nav: candidate shown as already an event", "navigation.py",
     "            row.update(status=UNCONFIRMED, event_id=None, event_status=None)",
     "            row.update(status=IMPORTED, event_id=None, event_status=None)"),
    ("nav: candidate rows carry every AI field", "navigation.py",
     "        row = {k: c.get(k) for k in CANDIDATE_FIELDS}", "        row = dict(c)"),
    ("nav: rejected event hides a candidate", "navigation.py",
     '    active = [e for e in events if e["status"] != SC.REJECTED and not e.get("deleted")]',
     "    active = list(events)"),
    ("nav: frames around a moment not clamped", "navigation.py",
     "    return sorted({max(0, min(n_frames - 1, frame + d))", "    return sorted({(frame + d)"),
    ("nav: the moment itself may be skipped", "navigation.py",
     "for d in range(-radius, radius + 1, step)} | {frame})",
     "for d in range(-radius, radius + 1, step)})"),
    ("nav: previous candidate is the first one", "navigation.py",
     "    return earlier[-1] if earlier else None", "    return earlier[0] if earlier else None"),
    ("nav: heuristic speed floor removed", "navigation.py",
     "abs(v1[i]) >= min_speed_px and\n                     abs(v2[i]) >= min_speed_px",
     "True and\n                     True"),
    ("nav: heuristic bridges gaps in the track", "navigation.py",
     "        if b - a > max_hole or c - b > max_hole:", "        if False:"),
    ("nav: heuristic proposals not merged", "navigation.py",
     "        if turned and (not out or b - out[-1] >= min_gap):", "        if turned:"),
    ("ui: candidate imported as soon as it is inspected", "app.py",
     '    if st.button("Create a draft event from this candidate',
     '    if True or st.button("Create a draft event from this candidate'),
    ("ui: candidate creation open to non-annotators", "app.py",
     'key="cand_create",\n                 disabled=not roles["annotate"]):',
     'key="cand_create",\n                 disabled=False):'),
    ("ui: heuristic on by default", "app.py",
     '    st.toggle("Also propose shuttle direction changes (heuristic, UNVALIDATED)", value=False,',
     '    st.toggle("Also propose shuttle direction changes (heuristic, UNVALIDATED)", value=True,'),
    ("ui: candidates shown in blind mode", "app.py",
     '    if an is None or not show_ai:\n        st.caption("No candidates',
     '    if an is None:\n        st.caption("No candidates'),
    ("ui: choosing a candidate does not go to it", "app.py",
     '    if r is not None:\n        ss["frame"] = r["frame"]', "    if r is not None:\n        pass"),
    ("ui: timeline does not move the frame", "app.py",
     'key="timeline", on_change=_from_timeline)', 'key="timeline")'),
    ("ui: timeline not synced to the frame", "app.py",
     '        ss["timeline"] = f\n', ""),
    ("ui: playback leaves the position behind", "app.py",
     '        ss["frame"] = ss["play_pos"] = g', '        ss["play_pos"] = g'),
    ("ui: pause loses the frame reached", "app.py",
     '    st.session_state["frame"] = _position()', "    pass"),
    ("ui: steps ignore the frame playback reached", "app.py",
     '    st.session_state["frame"] = max(0, min(n - 1, _position() + delta))',
     '    st.session_state["frame"] = max(0, min(n - 1, int(st.session_state.get("frame", 0)) '
     '+ delta))'),
    ("ui: candidate jumps ignore the frame playback reached", "app.py",
     "    g = NV.step_candidate(rows, _position(), direction)",
     '    g = NV.step_candidate(rows, int(ss.get("frame", 0)), direction)'),
    ("ui: stale playback position kept", "app.py",
     '    ss.pop("play_pos", None)         # the callbacks', "    # the callbacks"),
    # rights authorization: the gate's inputs and additions, and the read-only checklist
    ("rights: storage not an intended use", "rights.py",
     'ANNOTATION_USES = ("storage", "annotation")', 'ANNOTATION_USES = ("annotation",)'),
    ("rights: rights reviewer may annotate", "rights.py",
     "        elif any(GV._norm_identity(reviewer) == GV._norm_identity(rid) for _, rid in "
     "assigned):", "        elif False:"),
    ("rights: added check cannot block", "rights.py",
     '        verdict = FAIL if FAIL in statuses or row["verdict"] == FAIL else \\',
     '        verdict = row["verdict"] if True else \\'),
    ("rights: explicit check trusts the cached hash", "rights.py",
     "        if not fresh and key in _FP_CACHE:", "        if key in _FP_CACHE:"),
    ("video: opened on the cached hash", "video.py",
     "        sha = R.fingerprint(path, fresh=True)", "        sha = R.fingerprint(path)"),
    ("ui: check button trusts the cached hash", "app.py",
     "            sha = R.fingerprint(path, fresh=clicked)", "            sha = R.fingerprint(path)"),
    ("ui: refused video gets no checklist", "app.py",
     '        _authorization_panel(gate, path)\n        if not env["synthetic"]:',
     '        pass\n        if not env["synthetic"]:'),
    ("authz: every check shown approved", "authorization.py",
     '    if status == "PASS":\n        return APPROVED', "    if True:\n        return APPROVED"),
    ("authz: unreviewed declaration shown approved", "authorization.py",
     '    if name == "rights_declaration" and status == "PASS" and not review_ok:',
     "    if False:"),
    ("authz: storage approved without the review", "authorization.py",
     '        if not review_ok:\n            return state(by_check["rights_review"]',
     '        if False:\n            return state(by_check["rights_review"]'),
    ("authz: expired permission shown as blocked", "authorization.py",
     "        return _people_state(evidence) or BLOCKED", "        return BLOCKED"),
    ("authz: withdrawn consent not rejected", "authorization.py",
     '               "CONSENT_WITHDRAWN", "NEAR_DUPLICATE_FOUND",',
     '               "NEAR_DUPLICATE_FOUND",'),
    ("authz: stale contract approval shown as missing", "authorization.py",
     '        return {"NOT_APPROVED": MISSING, "STALE": PENDING}.get(st, BLOCKED)',
     "        return MISSING"),
    ("authz: procedure lacks this video's sha256", "authorization.py",
     '    fill = {"sha": sha, ', '    fill = {"sha": "<SHA256>", '),
    # dataset references: alignment, the source readers, the decisions, export, the panel
    ("refs: other bytes accepted", "references.py",
     '    if not _SHA.match(sha) or sha != str(video_sha256 or "").lower():',
     "    if not _SHA.match(sha):"),
    ("refs: frame outside the video accepted", "references.py",
     "    if not isinstance(f, int) or isinstance(f, bool) or not 0 <= f < int(frame_count):",
     "    if False:"),
    ("refs: singles feed four-player suggestions", "references.py",
     '    if ev.get("format") != DOUBLES:', "    if False:"),
    ("refs: untraceable reference shown", "references.py",
     "    if not traceable(ev):", "    if False:"),
    ("refs: singles or invalid slot kept as a hitter", "references.py",
     "    slot = hitter_slot if (format == DOUBLES and hitter_slot in SLOTS) else None",
     "    slot = hitter_slot"),
    ("refs: loose stroke-name matching", "references.py",
     "        if _norm(lab) == n:", "        if _norm(lab)[:3] == n[:3]:"),
    ("refs: ambiguous frame gets a stroke", "references.py",
     "            unique = per_frame[fr] == 1 and len(ch) == 1", "            unique = bool(ch)"),
    ("refs: ambiguous hash-index binding used", "references.py",
     "            if len(shas) == 1 and named else None", "            if shas and named else None"),
    ("service: reference accepted without looking", "annotation.py",
     "            if verified is not True:", "            if False:"),
    ("service: reference correction changes nothing", "annotation.py",
     "                if new == values:", "                if False:"),
    ("service: reference rejected without a note", "annotation.py",
     "        elif decision in (REF_REJECT, REF_UNKNOWN) and not note:", "        elif False:"),
    ("service: accepted reference re-decided", "annotation.py",
     "        if self.linked_event_active(prev):\n            raise ActionRefused(\"REFERENCE_",
     "        if False:\n            raise ActionRefused(\"REFERENCE_"),
    ("service: original reference not kept in the decision", "annotation.py",
     '               "reference": copy.deepcopy(sug), "decision": decision,',
     '               "reference": None, "decision": decision,'),
    ("service: original reference label not kept on the event", "annotation.py",
     '                          "reference_label": {k: sug[k] for k in (',
     '                          "reference_label_dropped": {k: sug[k] for k in ('),
    ("service: reference decided without the gate", "annotation.py",
     "        self._require_annotator(video)\n        if decision not in REF_DECISIONS:",
     "        if decision not in REF_DECISIONS:"),
    ("export: reference-derived event not marked", "export.py",
     "    out += reference_reasons(rec)\n    out.append(NO_POLICY)",
     "    out.append(NO_POLICY)"),
    ("ui: references shown in blind mode", "app.py",
     '    if not show_ai:\n        st.caption("Hidden in blind mode (AI outputs off): a reference',
     '    if False:\n        st.caption("Hidden in blind mode (AI outputs off): a reference'),
    ("ui: verification box ignored", "app.py",
     "            r = svc.decide_reference(ctx, index, sel, dec, verified=ver, note=note,",
     "            r = svc.decide_reference(ctx, index, sel, dec, verified=True, note=note,"),
    # reference audit (2026-10-22): the defects found, each pinned
    ("schema: reference events not validated", "schema.py",
     "        out += _reference_problems(rec)", "        pass"),
    ("schema: reference origin without its source", "schema.py",
     "    if len(refs) != 1:\n        return [\"REFERENCE_EVENT_WITHOUT_EXACTLY_ONE",
     "    if len(refs) > 1:\n        return [\"REFERENCE_EVENT_WITHOUT_EXACTLY_ONE"),
    ("schema: reference source on another origin", "schema.py",
     '        return ["REFERENCE_SOURCE_ON_A_NON_REFERENCE_EVENT"] if refs else []',
     "        return []"),
    ("schema: reference marked verified", "schema.py",
     '    if r.get("verified") is not False:', "    if False:"),
    ("schema: reference event without suggestions shown", "schema.py",
     '    if rec.get("ai_suggestions_shown") is not True:', "    if False:"),
    ("export: reference rule needs a source entry", "export.py",
     '    if rec.get("origin") != SC.REFERENCE_SUGGESTED and not refs:', "    if not refs:"),
    ("export: reading trusts the file's eligibility", "export.py",
     '        if never and (j.get("training_eligible") is not False or not set(',
     '        if False and (j.get("training_eligible") is not False or not set('),
    ("service: reference event says no suggestions shown", "annotation.py",
     "            ai_suggestions_shown=True, synthetic=self.synthetic,\n"
     "            guidance_version=self.guidance_ref)\n        rec.update(hitter=values",
     "            ai_suggestions_shown=False, synthetic=self.synthetic,\n"
     "            guidance_version=self.guidance_ref)\n        rec.update(hitter=values"),
    ("service: deleted event still blocks its reference", "annotation.py",
     '        return bool(e) and not e.get("deleted") and e.get("status") != SC.REJECTED',
     "        return bool(e)"),
    ("service: a new attempt reuses the event id", "annotation.py",
     '            attempt = (prev["_revision"] + 1) if prev else 1', "            attempt = 1"),
    ("service: changed reference not recognised", "annotation.py",
     "    return any(old.get(k) != sug.get(k) for k in REF_COMPARED) or \\",
     "    return False or \\"),
    ("blind: reference-derived event sampled", "blind.py",
     '            if e.get("origin") == SC.REFERENCE_SUGGESTED or SC.reference_refs(e):',
     "            if False:"),
    ("refs: serve candidate on any hit", "references.py",
     '            if lab == "serve" and rally_position not in (None, 0):', "            if False:"),
    ("refs: export need not name the bound file", "references.py",
     "            if len(shas) == 1 and named else None", "            if len(shas) == 1 else None"),
    ("refs: rally positions not computed", "references.py",
     "                position.update({fr: i for i, fr in enumerate(inside)})",
     "                position.update({fr: 0 for fr in inside})"),
]


# The blind hitter ground-truth workflow (hitter_truth.py / hitter_truth_app.py), checked against
# its own tests:  mutation_check.py --hitter
HT, HA = "hitter_truth.py", "hitter_truth_app.py"
HITTER_MUTANTS = [
    # opening a video
    ("ht open: refused gate still opens", HT,
     "    why = purpose_refusal(g, purpose)\n    if why:\n        raise HitterRefused(why)\n"
     "    return V.Video",
     "    why = purpose_refusal(g, purpose)\n    if False:\n        raise HitterRefused(why)\n"
     "    return V.Video"),
    ("ht open: demo gate may clear ground truth", HT,
     '    if purpose == GROUND_TRUTH and hasattr(gate, "demo_sha256"):',
     "    if False:"),
    ("ht open: cached hash before the gate", HT,
     "    sha = R.fingerprint(path, fresh=True)", "    sha = R.fingerprint(path)"),
    ("ht purpose: synthetic footage as ground truth", HT,
     '    if purpose == GROUND_TRUTH and "SYNTHETIC" in', '    if False and "SYNTHETIC" in'),
    # boxes, frames, readings
    ("ht box: outside the frame accepted", HT, '        out.append("BOX_OUTSIDE_THE_FRAME")',
     "        pass"),
    ("ht box: corner order unchecked", HT, '        out.append("BOX_CORNERS_NOT_ORDERED")',
     "        pass"),
    ("ht box: no minimum size", HT,
     "    if x2 - x1 < MIN_BOX_PX or y2 - y1 < MIN_BOX_PX:", "    if False:"),
    ("ht box: fractional pixels accepted", HT, "len(box) == 4 and all(_int(v) for v in box)",
     "len(box) == 4 and all(isinstance(v, (int, float)) for v in box)"),
    ("ht drag: not cut at the frame edge", HT, "    return out, out != box",
     "    return box, out != box"),
    ("ht frame: outside the video accepted", HT,
     "    if not _int(f) or not 0 <= f < (frame_count or 0):", "    if not _int(f):"),
    ("ht box: confirmation not required", HT,
     '        if r.get("box_confirmed") is not True:\n'
     '            out.append("CONFIRM_THE_BOX_COVERS_THE_INTENDED_PLAYER")\n        if slot',
     '        if False:\n'
     '            out.append("CONFIRM_THE_BOX_COVERS_THE_INTENDED_PLAYER")\n        if slot'),
    ("ht box: non-human source accepted", HT,
     '        if r.get("box_source") not in BOX_SOURCES:', "        if False:"),
    ("ht slot: UNKNOWN needs no reason", HT,
     '            out.append("UNKNOWN_SLOT_NEEDS_UNCERTAIN_HITTER_AND_A_REASON")',
     "            pass"),
    ("ht reasons: vocabulary unchecked", HT, "            any(x not in REASONS for x in reasons):",
     "            False:"),
    ("ht contact: uncertain without its reason", HT,
     '    if cc == UNCERTAIN and "CONTACT_FRAME_UNCERTAIN" not in reasons:', "    if False:"),
    # stores, purposes, the gate on every call
    ("ht service: practice in a real store", HT,
     "        if purpose == PRACTICE and store.mode != ST.SYNTHETIC:", "        if False:"),
    ("ht service: ground truth via the demo", HT,
     '        if purpose == GROUND_TRUTH and (store.mode != ST.REAL or hasattr(gate, '
     '"demo_sha256")):', "        if False:"),
    ("ht service: any store file", HT,
     "        if os.path.basename(store.path) not in (STORE_FILE, PRACTICE_STORE_FILE):",
     "        if False:"),
    ("ht gate: changed bytes not noticed", HT,
     "        if R.fingerprint(video.path, fresh=fresh) != video.sha256:", "        if False:"),
    ("ht gate: writes trust the cached hash", HT,
     '        audit history."""\n        g = self._gate(video, fresh=True)',
     '        audit history."""\n        g = self._gate(video, fresh=False)'),
    ("ht gate: verdict not re-checked per call", HT,
     "        why = purpose_refusal(g, self.purpose)\n        if why:",
     "        why = purpose_refusal(g, self.purpose)\n        if False:"),
    # who may do what
    ("ht role: adjudicator also an annotator", HT,
     '            if self.actor in (rv.get("annotators") or []):', "            if False:"),
    ("ht role: adjudication permission unchecked", HT,
     "            if not ok:\n                raise HitterRefused(\"NO_ADJUDICATION_PERMISSION",
     "            if False:\n                raise HitterRefused(\"NO_ADJUDICATION_PERMISSION"),
    ("ht role: unassigned annotator accepted", HT,
     '        if self.actor not in (rv.get("annotators") or []):', "        if False:"),
    ("ht role: both pass permissions accepted", HT, "        if p1 and p2:", "        if False:"),
    ("ht role: no pass permission accepted", HT, "        if not (p1 or p2):",
     "        if False:"),
    ("ht pass: ownership not enforced", HT,
     '        if sub is not None and sub["annotator_id"] != self.actor:', "        if False:"),
    ("ht pass: the other pass is visible", HT,
     'if r["pass"] == p and r["annotator_id"] == self.actor and', "if True and"),
    ("ht pass: submitted pass still editable", HT,
     '        if sub is not None and sub["status"] == SUBMITTED:\n'
     '            raise HitterRefused("PASS_ALREADY_SUBMITTED: a submitted pass is final")',
     '        if False:\n'
     '            raise HitterRefused("PASS_ALREADY_SUBMITTED: a submitted pass is final")'),
    ("ht legend: not required before a pass", HT,
     '        if not sess["match_group"] or self.store.get_record(',
     "        if False and self.store.get_record("),
    ("ht legend: not locked once a pass starts", HT, "        if started:", "        if False:"),
    ("ht legend: anyone may set it", HT,
     "        if self.role(video, g) != ADJUDICATOR:\n"
     '            raise HitterRefused("ONLY_THE_ADJUDICATOR_SETS',
     "        if False:\n"
     '            raise HitterRefused("ONLY_THE_ADJUDICATOR_SETS'),
    # timing, duplicates, corrections
    ("ht time: a supplied timestamp is trusted", HT,
     "abs(float(timestamp_s) - ts) > TIME_EPS):", "False):"),
    ("ht time: recorded from the caller", HT, '"status": DRAFT, "reading": r, "timestamp_s": ts,',
     '"status": DRAFT, "reading": r, "timestamp_s": timestamp_s,'),
    ("ht provenance: missing references accepted", HT,
     '            if missing:\n                raise HitterRefused("PROVENANCE_MISSING',
     '            if False:\n                raise HitterRefused("PROVENANCE_MISSING'),
    ("ht pass: duplicate contact frame", HT,
     '        if any(a["reading"]["frame_index"] == r["frame_index"] for a in live):',
     "        if False:"),
    ("ht fix: a non-draft record corrected", HT,
     '        if cur["status"] != DRAFT:\n'
     '            raise HitterRefused("ONLY_A_DRAFT_ANNOTATION_CAN_BE_CORRECTED")',
     '        if False:\n'
     '            raise HitterRefused("ONLY_A_DRAFT_ANNOTATION_CAN_BE_CORRECTED")'),
    ("ht fix: stale revision accepted", HT,
     '            raise HitterRefused("RECORD_CHANGED_SINCE_IT_WAS_READ")\n'
     '        new = {k: v for k, v in cur.items() if k != "_revision"}\n'
     '        new.update({"reading": r',
     '            pass\n'
     '        new = {k: v for k, v in cur.items() if k != "_revision"}\n'
     '        new.update({"reading": r'),
    ("ht withdraw: no note needed", HT,
     '        if not isinstance(note, str) or not note.strip():', "        if False:"),
    ("ht submit: confirmation not required", HT, "        if confirm is not True:",
     "        if False:"),
    # adjudication
    ("ht adjudicate: before both passes", HT,
     '        if not all(s and s["status"] == SUBMITTED for s in subs.values()):',
     "        if False:"),
    ("ht adjudicate: open to the annotators", HT,
     "        if self.role(video, g) != ADJUDICATOR:\n"
     '            raise HitterRefused("ONLY_THE_ADJUDICATOR_COMPARES',
     "        if False:\n"
     '            raise HitterRefused("ONLY_THE_ADJUDICATOR_COMPARES'),
    ("ht adjudicate: agreement over a disagreement", HT,
     '            if item["disagreements"]:', "            if False:"),
    ("ht adjudicate: agreement without a choice", HT,
     "            if chosen is None or final is not None:", "            if False:"),
    ("ht adjudicate: resolution with both or neither", HT,
     "            if (chosen is None) == (final is None):", "            if False:"),
    ("ht adjudicate: no rationale needed", HT,
     "        if not isinstance(rationale, str) or not rationale.strip() or \\",
     "        if False and \\"),
    ("ht adjudicate: final reading unvalidated", HT,
     "                if probs:\n                    raise HitterRefused(\"INVALID_FINAL_READING",
     "                if False:\n                    raise HitterRefused(\"INVALID_FINAL_READING"),
    ("ht adjudicate: extra fields ignored", HT,
     "                if extra:", "                if False:"),
    ("ht adjudicate: two contacts on one frame", HT,
     '            raise HitterRefused("ANOTHER_ADJUDICATED_CONTACT_ALREADY_HAS_THIS_FRAME")',
     "            pass"),
    ("ht adjudicate: a reading with no outcome for one", HT,
     "        elif chosen is not None or final is not None:", "        elif False:"),
    ("ht compare: frame gap not a disagreement", HT, "        if df != 0:", "        if False:"),
    ("ht compare: box overlap threshold gone", HT, "ov < BOX_IOU_AGREE):", "ov < 0.0):"),
    ("ht compare: slot disagreement unflagged", HT,
     '        if ra["player_slot"] != rb["player_slot"]:', "        if False:"),
    ("ht compare: pairing ignores the tolerance", HT, "                        <= tol))",
     "                        <= 10 ** 6))"),
    # the document, readiness, history
    ("ht document: unresolved names a hitter", HT,
     '                hitter = {"kind": UNSURE}\n            else:',
     '                hitter = {"kind": both[0]["hitter_outcome"]}\n            else:'),
    ("ht document: slotless box names a hitter", HT,
     "                    hitter = {\"kind\": UNSURE}  # a box without an identified slot",
     "                    pass  # a box without an identified slot"),
    ("ht document: NOT_A_CONTACT exported", HT,
     '            if adj["outcome"] == "NOT_A_CONTACT":\n                continue',
     '            if False:\n                continue'),
    ("ht document: marked evaluation-ready", HT,
     '        return {"document": doc, "evaluation_ready": False,',
     '        return {"document": doc, "evaluation_ready": True,'),
    ("ht readiness: identity reason dropped", HT,
     '        reasons.append("IDENTITY_NOT_AUTHENTICATED:',
     '        ("IDENTITY_NOT_AUTHENTICATED:'),
    ("ht readiness: practice reason dropped", HT,
     '            reasons.append("SYNTHETIC_PRACTICE_NEVER_GROUND_TRUTH")', "            pass"),
    ("ht history: the other pass visible", HT,
     '            return [h for h in rows if h["actor"] == self.actor]', "            return rows"),
    ("ht history: pass details shown early", HT,
     "        except HitterRefused:\n            return [h if not",
     "        except HitterRefused:\n            return rows\n            return [h if not"),
    # the page
    ("ha page: inputs survive a change of identity", HA,
     '    if ss.get("ht_scope") != scope:', "    if False:"),
    ("ha page: refusal not shown before opening", HA,
     "        if why:\n            st.error(\"REFUSED before decoding",
     "        if False:\n            st.error(\"REFUSED before decoding"),
    ("ha page: a reset forgets instead of emptying", HA, "        if k in DEFAULTS:",
     "        if False:"),
    ("ha page: the chart keeps its drag selection", HA,
     '    st.session_state["ht_gen"] = int(st.session_state.get("ht_gen", 0)) + 1',
     "    pass"),
    ("ha page: a frame change keeps the chart", HA,
     "        _clear(*BOX_KEYS, *DRAG_KEYS)\n        _new_chart()",
     "        _clear(*BOX_KEYS, *DRAG_KEYS)"),
    ("ha page: a box outlives its frame", HA,
     '    if ss.get("ht_box_frame") is not None and ss["ht_box_frame"] != f:', "    if False:"),
]
# The guards that only the app's test 15 checks, after its external-reference assertion was
# moved last (2026-10-25):  mutation_check.py --test15
# That assertion still fails (references from other components; see
# reports/GOVERNANCE_READINESS_REPORT.md), so this set runs test 15 alone and compares against
# that known failure: a mutant is killed when test 15's outcome differs from the unmutated copy's.
TEST15_MUTANTS = [
    ("t15 demo: world built inside the repository", "demo.py",
     '    if _inside_repository(base):\n'
     '        raise ValueError("the synthetic world must live outside the repository")',
     '    if False:\n'
     '        raise ValueError("the synthetic world must live outside the repository")'),
    ("t15 demo: the guard ignores the anchor rule", "demo.py",
     "    return AA.inside_repository(path) or \\", "    return False or \\"),
    ("t15 rally: a rally label inside the app", "config/labeling_guidance.draft.json",
     '"id": "four_player_doubles_guidance_draft",',
     '"id": "four_player_doubles_guidance_draft", "rally_id": 1,'),
    ("t15 import: a network module in the app", "overlays.py",
     "from typing import Any, Dict, Optional",
     "import socket\nfrom typing import Any, Dict, Optional"),
    ("t15 import: stroke code loaded at run time", "overlays.py",
     "from typing import Any, Dict, Optional",
     'from typing import Any, Dict, Optional\n_STROKE = __import__("src.stroke.labels")'),
]
SUITES = {"app": ("test_four_player_annotation.py", MUTANTS, ()),
          "hitter": ("test_hitter_ground_truth.py", HITTER_MUTANTS, ()),
          "test15": ("test_four_player_annotation.py", TEST15_MUTANTS, ("test_15",))}
TEST_FILE, TEST_ARGS = SUITES["app"][0], ()
BASELINE = None        # --test15: the unmutated copy's FAIL lines, which a mutant must change


def run(copy_root, failfast=False):
    """(summary line, failed test names, FAIL lines) of one run of TEST_FILE in a copy."""
    # The test process gets its own temp folder, deleted after it exits: a mutant that makes a
    # test fail midway can leave a store open, and its folder behind, otherwise. (Not inside
    # the copy: the demo builder refuses folders inside the app's own root.)
    tmp = tempfile.mkdtemp(prefix="fpa_mut_tmp_")
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1",
           "FPA_REPO_ROOT": REPO, "PYTHONPATH": copy_root,
           "TEMP": tmp, "TMP": tmp, "TMPDIR": tmp}
    if failfast:
        env["FPA_FAILFAST"] = "1"
    try:
        r = subprocess.run([PY, "-X", "utf8",
                            os.path.join(copy_root, "four_player_annotation", "tests",
                                         TEST_FILE)] + list(TEST_ARGS),
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env=env, timeout=1500, cwd=copy_root)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    last = [l for l in r.stdout.splitlines() if "passed," in l]
    lines = [l for l in r.stdout.splitlines() if l.startswith("  FAIL")]
    failed = [l.split()[1].rstrip(":") for l in lines]
    return (last[-1] if last else "NO SUMMARY: " + r.stderr[-300:]), failed, lines


def _copy():
    d = tempfile.mkdtemp(prefix="fpa_mut_")
    shutil.copytree(APP, os.path.join(d, "four_player_annotation"),
                    ignore=shutil.ignore_patterns("__pycache__", "data", "exports"))
    # the draft taxonomy is a shared project file since 2026-10-25 (config/), and a copy of the
    # app resolves its config paths against the copy's root: the copy needs it beside the app
    os.makedirs(os.path.join(d, "config"))
    shutil.copyfile(os.path.join(REPO, "config", "doubles_stroke_taxonomy.draft.json"),
                    os.path.join(d, "config", "doubles_stroke_taxonomy.draft.json"))
    return d


def one(m):
    name, fname, old, new = m
    d = _copy()
    try:
        p = os.path.join(d, "four_player_annotation", fname)
        with open(p, encoding="utf-8") as fh:
            src = fh.read()
        if src.count(old) != 1:
            return name, "BAD MUTANT (%d matches)" % src.count(old), [], []
        with open(p, "w", encoding="utf-8", newline="") as fh:
            fh.write(src.replace(old, new))
        summary, failed, lines = run(d, failfast=TEST_FILE != SUITES["app"][0])
        return name, summary, failed, lines
    finally:
        shutil.rmtree(d, ignore_errors=True)


def main() -> int:
    global TEST_FILE, MUTANTS, TEST_ARGS, BASELINE
    suite = "hitter" if "--hitter" in sys.argv[1:] else \
        "test15" if "--test15" in sys.argv[1:] else "app"
    TEST_FILE, MUTANTS, TEST_ARGS = SUITES[suite]
    d = _copy()
    try:
        base, failed, lines = run(d)
    finally:
        shutil.rmtree(d, ignore_errors=True)
    print("unmutated copy:", base, failed, flush=True)
    left = side_effects()
    if left:
        print("STOPPED: the unmutated run left something behind:", left)
        return 2
    if suite == "test15":
        # the one known failure, at test 15's LAST assertion (references from outside the app)
        if failed != ["test_15_production_flags_protected_files_and_isolation"] or \
                "AssertionError: ['" not in lines[0]:
            print("STOPPED: the unmutated copy does not fail exactly as known:", lines)
            return 2
        BASELINE = lines
        print("known failure (the baseline every mutant must change):", lines[0][:160])
    elif failed or " 0 failed" not in base:
        print("STOPPED: the unmutated copy does not pass")
        return 2
    killed, bad, survivors = 0, 0, []
    with cf.ThreadPoolExecutor(max_workers=4) as ex:
        for name, summary, failed, lines in ex.map(one, MUTANTS):
            if summary.startswith("BAD MUTANT"):
                bad += 1
                print("  %s: %s" % (summary, name), flush=True)
                continue
            ok = summary.startswith("NO SUMMARY") or (
                lines != BASELINE if BASELINE is not None else bool(failed))
            killed += ok
            if not ok:
                survivors.append(name)
            print("  %s %-44s %s" % ("KILLED  " if ok else "SURVIVED", name,
                                     ",".join(f.split("_")[1] for f in failed) or summary[:60]),
                  flush=True)
    left = side_effects()
    print("\n%d / %d mutants killed (%d could not be applied)" % (killed, len(MUTANTS), bad))
    print("survivors:", survivors)
    print("left behind:", left or "nothing")
    return 0 if killed == len(MUTANTS) and not left else 1


if __name__ == "__main__":
    sys.exit(main())

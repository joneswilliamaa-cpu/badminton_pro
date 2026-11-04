# Hybrid identity: operations and rollback

**Production runs the legacy identity.** `config/player_identity.yaml`: `mode: legacy`. `config/hybrid_identity.yaml`: `enabled: false`, `rollout: off`, and `instance: production` by default (the file does not set the key).

The hybrid layer exists in production only as code that returns at once. The real-user trial runs as a separate, non-production instance.

## 1. The two instances

| | production (shipped) | trial (non-production) |
|---|---|---|
| configuration | `config/hybrid_identity.yaml` (default) | `config/hybrid_identity.trial.yaml`, chosen per process by `HYBRID_IDENTITY_CONFIG` |
| store | `outputs/hybrid_identity/` (no store database exists: never enabled) | `outputs/hybrid_identity_trial/` (`store/`, `trial/`, `items/`) |
| asks people? | no (`off`); `hybrid` is turned into shadow until READY_FOR_PRODUCTION | yes, only the frozen trial items, only after consent and the owner's footage confirmation |
| hooks analyses? | only if enabled (shadow writes `outputs/hybrid_identity/shadow/` and never changes the result) | **never** (`shadow.after_identity` returns None on a trial instance) |
| refused at load | `trial.enabled` on a production instance | a store equal to production or without "trial" in its name; `rollout: production` |
| refused at runtime | — | a store root resolving to production via `HYBRID_IDENTITY_ROOT`; a `TrialService` whose root is the production store |

## 2. Running the trial

```
# start (port 8502, the documented entry point)
HYBRID_IDENTITY_CONFIG=config/hybrid_identity.trial.yaml python run_coach_dashboard.py
# participants (code printed once)
HYBRID_IDENTITY_CONFIG=config/hybrid_identity.trial.yaml python scripts/hybrid_trial.py add-participant --operator "<name>"
# integrity, status, export, analysis
HYBRID_IDENTITY_CONFIG=config/hybrid_identity.trial.yaml python scripts/hybrid_trial.py verify
HYBRID_IDENTITY_CONFIG=config/hybrid_identity.trial.yaml python scripts/hybrid_trial.py status
HYBRID_IDENTITY_CONFIG=config/hybrid_identity.trial.yaml python scripts/hybrid_trial_analyze.py
# withdrawal (append-only; excluded from analysis)
HYBRID_IDENTITY_CONFIG=config/hybrid_identity.trial.yaml python scripts/hybrid_trial.py withdraw --participant tp_… --operator "<name>" --reason "…"
```

Participants open `http://<host>:8502/?section=whoami`. The screen shows a build caption with:

- the instance;
- `hybrid_trial/1`;
- the item-set sha256 prefix;
- the resolver version;
- the code fingerprint.

The operator checks this caption against `trial_manifest.json.sha256` and `scripts/hybrid_trial.py verify` before each session day.

## 3. Rollback

**Trial → production behaviour (tested 2026-10-09, process level):**

1. Identify the 8502 tree: the `run_coach_dashboard.py` parent and its streamlit children. Check the command line before ending anything.
2. Stop that tree only. Port 8502 must be free afterwards.
3. Start `python run_coach_dashboard.py` with no `HYBRID_IDENTITY_CONFIG`.
4. Open `?section=whoami`. Expected: "Player identification help is off." with no study screen.
5. Run `python scripts/hybrid_trial_isolation_check.py compare --before <snapshot>`. Expected: 0 protected files changed.

Observed: all five held (`HYBRID_IDENTITY_REAL_USER_TRIAL.md` §5).

**Rehearsed again in the release round (2026-10-09, 22:40–22:43) [MEASURED]:**

1. **The 8502 tree was identified.** Every member started at 21:03:03:
   - `run_coach_dashboard.py` (16052);
   - the uv python (29584);
   - `streamlit.exe` (29404);
   - the streamlit children (9500, 24064).

   The tree belonged to this session's trial launch. It was stopped, port 8502 was free, and all five processes were gone.
2. **Production instance.** It started with no `HYBRID_IDENTITY_CONFIG`. `?section=whoami` showed "Player identification help is off." `?section=identity_diagnostics` was searched for the raw names present in the diagnostics data (NAVEEN, SINGH, VISHWANATHAN, VISWANATHAN, SUNIL): 0 hits in the page text and 252 grid cells. Names appear only as tokens (`player_name#fd10b3`).
3. **That instance was stopped.** It had been started through Git's `env -u HYBRID_IDENTITY_CONFIG …`, and stopping the launching shell **did not** stop its python and streamlit children: 8502 stayed bound. The four PIDs were checked first: start time 22:40:58, the same second as the rehearsal log, and the `env.exe` command line. Then they were ended by PID.
   **Lesson:** after stopping a launcher, always confirm the port is free, and never assume the tree went with it.
4. **The trial instance was restarted** (`HYBRID_IDENTITY_CONFIG=config/hybrid_identity.trial.yaml python run_coach_dashboard.py`, log `outputs/dashboard_8502_trial_release.log`). Its caption reads `code dc140503`, which equals `code_fingerprint()` on disk (`dc1405034c38`). The running trial therefore serves the current, name-masking code.
5. **Isolation and stores:**
   - the isolation selftest ran just before the rehearsal: PASS, 419 protected files, RB1–RB5;
   - the identity GT store was unchanged (last written 2026-10-08);
   - `outputs/hybrid_identity/` still has no store database.

**A gap the isolation check cannot see, found and fixed:**

- **What the check misses:** the selftest compares file **content**, so a test that rewrites a protected file and restores it is invisible to it.
- **How the gap was found:** the file mtimes show `config/reviewer_registry.json` was rewritten at 22:34, during the GT suite, with identical content.
- **The cause:** `tests/test_serve_annotation_gate.py` swapped a fake ACTIVE reviewer into the real registry for each test and restored it afterwards. During that window, any running annotation app could read the fake reviewer, and a killed run would have left it there.
- **The fix:** the test now redirects the service's registry path to a temporary file (20/20 before and after), and the real file is no longer touched.
- **Check after any suite run:** list `config/` files newer than the run's start; content checks alone are not enough.

**Trial data on rollback:**

- it is kept in `outputs/hybrid_identity_trial/` and nothing deletes it;
- withdrawals are new records;
- production never reads it.

**Production layer rollback** (if hybrid were ever enabled): set `rollout: off` in `config/hybrid_identity.yaml`. That is one line, and it deletes nothing (tests 21 and 22, gate R16).

**Isolation check before any session day:** `python scripts/hybrid_trial_isolation_check.py selftest`. It must say PASS. It writes `outputs/hybrid_identity_trial/isolation_check.json`.

## 4. Monitoring and failure handling

- **Telemetry.** Logger `identity.hybrid`, with anonymised ids and no personal data (test 64). Counters include `event.crossing_model_invalid` and `shadow_failed`.
- **Trial integrity:**
  - `verify` checks every participant's hash chain, every picture's sha256, and the manifest against its pinned hash;
  - a changed picture is never shown (EVIDENCE_CHANGED).
- **Sessions:**
  - idle for more than 60 minutes means TIMED_OUT, which counts as abandoned unless finished;
  - a page reload resumes the latest OPEN session.
- **Stores** are append-only SQLite with UPDATE and DELETE triggers. Writes are single transactions, so an interrupted write leaves no partial record (test 60).
- **Providers** are never called at analysis time; an unavailable provider is an unmeasured channel (test 73).
- **Logs:** `outputs/dashboard_8502_trial*.log`, plus `outputs/dashboard_8502.log` (the pre-trial instance), kept.

## 5. Change control

- **The item set is frozen.**
  - `scripts/hybrid_trial_build.py` refuses to overwrite `trial_manifest.json`.
  - A new item set is a new file and a new name, recorded in each session as `manifest_sha256`.
- **Consent is versioned.** A changed consent text has a new sha256, and earlier consent no longer counts.
- **Readiness.** `python scripts/hybrid_identity.py readiness` writes `outputs/hybrid_identity/HYBRID_READINESS.json`. The production rollout guard reads its `status`.

## 6. Multi-cue evidence (jersey number, printed name, shoes)

The design is in `HYBRID_IDENTITY_MULTI_CUE_DESIGN.md`. **State: off everywhere.**

- **Production and trial configurations:** `multi_cue.enabled` false; every cue off; `fusion.apply_to_crossings` false.

**Switches.** Each is independent, and all live under `persistent_identity.multi_cue`:

- `enabled`: the master switch;
- `jersey_number.enabled`, `player_name.enabled`, `shoes.enabled`: one per cue;
- `text_provider`: `none`, or an owner-APPROVED, local provider;
- `fusion.apply_to_crossings`: refused at load without a human-labelled calibration record.

**Rollback:** set the switch back to false. The analysis hook reads the configuration at every analysis; a running dashboard service keeps the configuration it was started with, so restart it to be certain. Cue indexes, diagnostics and the benchmark OCR read cache are outputs only, and nothing reads them back into identity.

**Monitoring.** In each resolution, `hybrid.multi_cue` records:

- `status`: OK / STALE_INDEX / FAILED / REPORT_FAILED;
- the provider status;
- the timing (`decode_s`, `provider_s`, `shoes_s`, `total_s`) and provider stats (calls, cache hits, states);
- the applied proposals;
- the possible false merges.

Alert on:

- any `applied` entry outside a benchmark run;
- a `FAILED` status;
- `provider_s` approaching `budget.max_seconds_per_video`.

**Reproducible commands:**

```
python src/tests/test_hybrid_multi_cue.py                                   # 18 tests
python scripts/hybrid_multicue_baseline.py                                  # baseline record
python scripts/hybrid_multicue_eval.py extract  --provider qwen|easyocr     # benchmark purpose only
python scripts/hybrid_multicue_eval.py evaluate --provider qwen|easyocr
python scripts/hybrid_multicue_diagnose.py --clip <clip> --provider <p>     # engineering page data
```

The engineering page is `?section=identity_diagnostics` on the coach dashboard; it is read-only.

## 7. Release verification

Run these, in this order, before any release decision. The suites go first, then the selftest, so that the processes do not contend:

```
python scripts/hybrid_identity_tests.py                 # 0 new failures required
python scripts/identity_gt_tests.py                     # 0 new failures required
python scripts/hybrid_identity.py readiness             # writes HYBRID_READINESS.json
python scripts/hybrid_trial_isolation_check.py selftest # PASS required
python scripts/hybrid_dependency_register.py            # D1-D10 from records
python scripts/hybrid_gate_failure_audit.py             # reproduces every FAIL
python scripts/hybrid_release_report.py                 # RELEASE_GATE_RESULTS.json + .md
```

**Activation** needs every one of the 23 gates PASS on valid evidence, and then the owner's explicit, recorded authorization (dependency D10). No script grants it.

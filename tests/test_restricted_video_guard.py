"""
Tests for the restricted-video guard (scripts/regression_guard/sitecustomize.py) and its runner
wrapper (scripts/guarded_regression.py).

    .venv313\\Scripts\\python.exe -X utf8 tests/test_restricted_video_guard.py

Every test runs child Python processes with the guard on, over a TEMPORARY "restricted" root
holding synthetic bytes named like videos. No real video is involved.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import guarded_regression as GR                                             # noqa: E402

_PASSED, _FAILED = [], []
SECRET = "Firstname_Lastname_final"          # a file name that must never reach the log


class Box:
    """A temporary restricted root with synthetic 'videos', plus an unrestricted temp clip."""

    def __init__(self):
        self.base = tempfile.mkdtemp(prefix="rvg_test_")
        self.root = os.path.join(self.base, "repo")
        os.makedirs(os.path.join(self.root, "outputs", "uploads"))
        self.video = os.path.join(self.root, "outputs", "uploads", SECRET + ".mp4")
        self.missing = os.path.join(self.root, "dataset", "absent.mp4")
        self.text = os.path.join(self.root, "notes.txt")
        self.free = os.path.join(self.base, "synthetic_clip.mp4")      # outside the root
        for p in (self.video, self.free):
            with open(p, "wb") as fh:
                fh.write(os.urandom(256))
        with open(self.text, "w", encoding="utf-8") as fh:
            fh.write("plain text")
        self.log = os.path.join(self.base, "guard.jsonl")

    def env(self, mode="deny"):
        e = GR.guard_env(self.log, mode)
        e["RESTRICTED_VIDEO_GUARD_ROOTS"] = self.root
        return e

    def run(self, code, mode="deny", env=None):
        r = subprocess.run([sys.executable, "-X", "utf8", "-c", code],
                           env=env or self.env(mode), capture_output=True, text=True,
                           encoding="utf-8", timeout=300)
        assert r.returncode == 0, (r.returncode, r.stdout[-400:], r.stderr[-800:])
        return json.loads(r.stdout.strip().splitlines()[-1])

    def log_rows(self):
        if not os.path.isfile(self.log):
            return []
        return [json.loads(l) for l in open(self.log, encoding="utf-8") if l.strip()]

    def close(self):
        shutil.rmtree(self.base, ignore_errors=True)


ATTEMPTS = r'''
import json, os, subprocess, sys
V, MISSING, TEXT, FREE = %r, %r, %r, %r
out = {}
def attempt(name, fn):
    try:
        fn()
        out[name] = "OK"
    except PermissionError as exc:
        out[name] = "REFUSED" if "RESTRICTED_VIDEO_GUARD" in str(exc) else "PERMISSION:" + str(exc)
    except Exception as exc:
        out[name] = type(exc).__name__
attempt("open_rb", lambda: open(V, "rb").read(1))
attempt("open_write", lambda: open(V, "ab"))
attempt("os_open", lambda: os.close(os.open(V, os.O_RDONLY)))
attempt("open_missing", lambda: open(MISSING, "rb"))
attempt("open_text_in_root", lambda: open(TEXT, encoding="utf-8").read())
attempt("open_free_clip", lambda: open(FREE, "rb").read(1))
attempt("subprocess_arg", lambda: subprocess.run([sys.executable, "-c", "pass", V]))
# os.system on purpose: the guard must also stop a shell command naming the file. The command is
# a fixed echo to NUL of a temporary synthetic path - nothing external reaches the shell.
attempt("os_system", lambda: os.system('echo "%%s" > NUL' %% V))
# a grandchild that gets the path from its environment, not its command line: only the guard
# inherited by the grandchild itself can stop it
attempt("grandchild_open", lambda: subprocess.run(
    [sys.executable, "-c", "import os; open(os.environ['RVG_TARGET'], 'rb')"], check=True,
    capture_output=True, env={**os.environ, "RVG_TARGET": V}))
try:
    import cv2
    attempt("cv2_ctor", lambda: cv2.VideoCapture(V))
    attempt("cv2_open", lambda: cv2.VideoCapture().open(V))
    attempt("cv2_free", lambda: cv2.VideoCapture(FREE).release())
    out["cv2_isinstance"] = isinstance(cv2.VideoCapture(), cv2.VideoCapture)
except ImportError:
    out["cv2"] = "ABSENT"
try:
    import av
    attempt("av_open", lambda: av.open(V))
except ImportError:
    out["av"] = "ABSENT"
print(json.dumps(out))
sys.stdout.flush()
os._exit(0)          # OpenCV and PyAV each bundle FFmpeg; their teardown together can crash
'''


def _attempts(b):
    return ATTEMPTS % (b.video, b.missing, b.text, b.free)


# ==================================================================== tests
def test_01_every_access_route_is_refused_before_access():
    b = Box()
    try:
        out = b.run(_attempts(b))
        for k in ("open_rb", "open_write", "os_open", "open_missing", "subprocess_arg",
                  "os_system"):
            assert out[k] == "REFUSED", (k, out[k])
        # a missing restricted file is refused, not "not found": the refusal comes first
        assert out["open_missing"] == "REFUSED"
        # the guard reaches a grandchild started with the inherited environment
        assert out["grandchild_open"] == "CalledProcessError", out["grandchild_open"]
        if out.get("cv2") != "ABSENT":
            assert out["cv2_ctor"] == "REFUSED" and out["cv2_open"] == "REFUSED", out
            assert out["cv2_free"] == "OK" and out["cv2_isinstance"] is True, out
        if out.get("av") != "ABSENT":
            assert out["av_open"] == "REFUSED", out
        with open(b.video, "rb") as fh:            # (this test process is unguarded)
            assert len(fh.read()) == 256           # the file was never touched
    finally:
        b.close()


def test_02_what_is_not_restricted_still_works():
    b = Box()
    try:
        out = b.run(_attempts(b))
        assert out["open_text_in_root"] == "OK"          # not a video
        assert out["open_free_clip"] == "OK"             # a synthetic clip outside the roots
    finally:
        b.close()


def test_03_the_log_records_every_refusal_and_never_a_name():
    b = Box()
    try:
        b.run(_attempts(b))
        rows = b.log_rows()
        active = [r for r in rows if r["event"] == "GUARD_ACTIVE"]
        events = [r for r in rows if r["event"] == "RESTRICTED_VIDEO_ACCESS"]
        # the child and the grandchild (the refused subprocess never started; os.system's child
        # is a shell, not Python)
        assert len(active) == 2, len(active)
        kinds = {r["kind"] for r in events}
        assert {"open", "subprocess.Popen", "os.system"} <= kinds, kinds
        assert {r["area"] for r in events} >= {"outputs/uploads"}
        text = open(b.log, encoding="utf-8").read()
        assert SECRET not in text and "uploads" + os.sep not in text
        assert all(len(r["path_sha256"]) == 64 for r in events)
        s = GR.summarise(b.log)
        assert s["restricted_access_attempts"] == len(events) > 0
        assert s["guarded_processes"] == len(active)
    finally:
        b.close()


def test_04_log_mode_logs_without_refusing_and_the_guard_is_inert_unless_set():
    b = Box()
    try:
        out = b.run(_attempts(b), mode="log")
        assert out["open_rb"] == "OK" and any(
            r["event"] == "RESTRICTED_VIDEO_ACCESS" for r in b.log_rows())
        env = b.env()
        env.pop("RESTRICTED_VIDEO_GUARD")
        os.remove(b.log)
        out = b.run(_attempts(b), env=env)
        assert out["open_rb"] == "OK" and b.log_rows() == []
    finally:
        b.close()


def test_05_the_wrapper_reports_attempts_and_refuses_an_existing_log():
    b = Box()
    try:
        assert GR.summarise(b.log) == {"guarded_processes": 0,
                                       "restricted_access_attempts": 0,
                                       "by_area_and_kind": {}}
        with open(b.log, "w", encoding="utf-8") as fh:
            fh.write("")
        assert GR.main(["--log", b.log, "list"]) == 2       # an old log is never reused
        env = GR.guard_env(b.log)
        assert env["PYTHONPATH"].split(os.pathsep)[0] == GR.GUARD_DIR
        assert env["RESTRICTED_VIDEO_GUARD"] == "deny"
        assert ROOT in env["RESTRICTED_VIDEO_GUARD_ROOTS"].split(os.pathsep)
    finally:
        b.close()


CAPTURES = r'''
import gc, importlib, json, sys
cv2 = importlib.import_module("cv2")       # not an `import cv2` statement: still guarded (cv2
V = %r                                     # imports itself while it initialises)
cls = cv2.VideoCapture
out = {"native_class": cls.__bases__ == (object,) and not cls.__flags__ & (1 << 14),
       "patched": getattr(cls, "_restricted_video_guard", False), "refused": 0}
for i in range(2000):                      # unopened captures, freed in bulk
    cls()
    if i %% 100 == 0:
        gc.collect()
for i in range(300):                       # refused captures, freed one by one
    try:
        cls(V) if i %% 2 else cls(filename=V)
    except PermissionError:
        out["refused"] += 1
    gc.collect()
for kw in (False, True):
    try:
        cls().open(filename=V) if kw else cls().open(V)
    except PermissionError:
        out["refused"] += 1
gc.collect()
class StandIn:                             # a test's stand-in is left alone, never patched
    pass
cv2.VideoCapture = StandIn
import cv2
out["stand_in_untouched"] = cv2.VideoCapture is StandIn and "_restricted_video_guard" not in \
    vars(StandIn)
cv2.VideoCapture = cls
print(json.dumps(out))
'''


def test_06_cv2_is_guarded_in_place_and_every_capture_frees_cleanly():
    # until 2026-10-25 the guard replaced cv2.VideoCapture with a Python subclass. Instances of
    # such a subclass crash the process when freed (0xC0000005; the subclass gains a garbage-
    # collector header the native deallocator ignores), intermittently in a short run and every
    # time over 2000 captures. The class stays OpenCV's own; the exit code is asserted by run()
    b = Box()
    try:
        out = b.run(CAPTURES % b.video)
        assert out == {"native_class": True, "patched": True, "refused": 302,
                       "stand_in_untouched": True}, out
        rows = [r for r in b.log_rows() if r["event"] == "RESTRICTED_VIDEO_ACCESS"]
        assert {r["kind"] for r in rows} == {"cv2.VideoCapture", "cv2.VideoCapture.open"}
        assert len(rows) == 302
    finally:
        b.close()


RUNNER_CHILD = r'''
import json, os, sys
sys.path.insert(0, os.path.join(%r, "scripts"))
import contact_stroke_tests as T
d = %r
T.BASELINE, T.OUT, T.OUT_DIR = os.path.join(d, "baseline.json"), os.path.join(d, "out.json"), d
json.dump({"measured_at": "TEST", "modules": {}}, open(T.BASELINE, "w"))
T.NEW = [os.path.join(d, "probe_ok.py"), os.path.join(d, "probe_reads_upload.py")]
rc = T.cmd_run(False)
res = json.load(open(T.OUT, encoding="utf-8"))
print(json.dumps({"rc": rc, "guard": res["restricted_video_guard"],
                  "mode": os.environ.get("RESTRICTED_VIDEO_GUARD"),
                  "modules": {os.path.basename(k): v["exit"] for k, v in res["modules"].items()}}))
'''
PROBE = r'''
import os, sys
try:
    open(%r, "rb")
    print("  FAIL test_probe: opened")
except PermissionError as e:
    print("  PASS test_probe" if "RESTRICTED_VIDEO_GUARD" in str(e) else "  FAIL test_probe: " + str(e))
except OSError:
    print("  FAIL test_probe: the guard did not refuse first")
print("1 passed, 0 failed")
'''


def test_07_the_regression_runner_guards_itself_and_fails_on_any_attempt():
    # since 2026-10-25 scripts/contact_stroke_tests.py run turns the guard on (deny) for every
    # module even when started WITHOUT scripts/guarded_regression.py, and a refused attempt fails
    # the run. The probe names an upload path that does not exist: refused before any lookup
    d = tempfile.mkdtemp(prefix="rvg_runner_")
    try:
        target = os.path.join(ROOT, "outputs", "uploads", "no_such_upload_for_guard_test.mp4")
        assert not os.path.exists(target)
        with open(os.path.join(d, "probe_ok.py"), "w", encoding="utf-8") as fh:
            fh.write('print("  PASS test_probe")\nprint("1 passed, 0 failed")\n')
        with open(os.path.join(d, "probe_reads_upload.py"), "w", encoding="utf-8") as fh:
            fh.write(PROBE % target)
        # a clean child: no guard (the runner must turn it on itself) and no module-log folder
        # (inside a real regression run that would be the run's own log folder)
        env = {k: v for k, v in os.environ.items() if not k.startswith("RESTRICTED_VIDEO_GUARD")
               and k != "CONTACT_REGRESSION_LOG_DIR"}
        env["PYTHONPATH"] = os.pathsep.join(p for p in env.get("PYTHONPATH", "").split(os.pathsep)
                                            if p and os.path.normcase(p) !=
                                            os.path.normcase(GR.GUARD_DIR))
        r = subprocess.run([sys.executable, "-X", "utf8", "-c", RUNNER_CHILD % (ROOT, d)],
                           capture_output=True, text=True, encoding="utf-8", env=env, timeout=300)
        assert r.returncode == 0, (r.stdout[-400:], r.stderr[-800:])
        out = json.loads(r.stdout.strip().splitlines()[-1])
        assert out["mode"] == "deny", out
        assert out["guard"]["restricted_access_attempts"] == 1, out
        assert out["guard"]["guarded_processes"] == 2, out
        assert out["rc"] == 1, "a refused access must fail the regression run"
    finally:
        shutil.rmtree(d, ignore_errors=True)


OUTSIDE = r'''
import json, os
out = {}
# the paths come from the environment, not the command line: inside a guarded regression the
# parent's own guard would refuse a child whose arguments name a restricted video
for name, p in (("home", os.environ["RVG_HOME"]), ("temp_free", os.environ["RVG_FREE"])):
    try:
        open(p, "rb")
        out[name] = "OK"
    except PermissionError as e:
        out[name] = "REFUSED" if "RESTRICTED_VIDEO_GUARD" in str(e) else "PERM"
    except OSError as e:
        out[name] = type(e).__name__
print(json.dumps(out))
'''


def test_08_a_video_outside_the_roots_and_outside_temp_is_restricted_too():
    # stored analyses name videos elsewhere on the machine (2026-10-25: two in a user folder,
    # read through a baseline fixture while the guard covered only the repository). Any video
    # path outside the temp folder is refused; the log names only the area "outside_roots"
    b = Box()
    try:
        home = os.path.join(os.path.expanduser("~"), "no_such_folder_rvg", SECRET + ".mp4")
        assert not os.path.exists(home)
        out = b.run(OUTSIDE, env={**b.env(), "RVG_HOME": home, "RVG_FREE": b.free})
        assert out == {"home": "REFUSED", "temp_free": "OK"}, out
        rows = [r for r in b.log_rows() if r["event"] == "RESTRICTED_VIDEO_ACCESS"]
        assert [r["area"] for r in rows] == ["outside_roots"], rows
        assert SECRET not in open(b.log, encoding="utf-8").read()
    finally:
        b.close()


# ==================================================================== runner
def _all():
    return sorted((k, v) for k, v in globals().items()
                  if k.startswith("test_") and callable(v))


if __name__ == "__main__":
    for name, fn in _all():
        try:
            fn()
            _PASSED.append(name)
            print(f"  PASS {name}", flush=True)
        except Exception as exc:                                          # noqa: BLE001
            _FAILED.append(name)
            print(f"  FAIL {name}: {type(exc).__name__}: {exc}", flush=True)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    raise SystemExit(1 if _FAILED else 0)

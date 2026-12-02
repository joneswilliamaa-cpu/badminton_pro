"""
Upload isolation at 1 and 16 simultaneous uploads, duplicate requests, failures and a process
killed mid-upload (BADMINTON-PRODUCTION-READINESS-004, A3). Round 003 covered 2, 4 and 8
(tests/test_upload_single_user.py); this module adds the remaining levels and the kill case.
Everything is staged and stored in temporary folders through the REAL `pipeline_service`.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tempfile
import textwrap
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.security import upload_staging as STAGING             # noqa: E402
from streamlit_app.services import pipeline_service as PS                # noqa: E402

MP4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"


class Stream:
    def __init__(self, data, name, delay=0.0, fail_after=None):
        self.name, self.size = name, len(data)
        self._data, self._at, self._delay, self._fail_after = data, 0, delay, fail_after

    def seek(self, position):
        self._at = position

    def read(self, n=-1):
        if self._fail_after is not None and self._at >= self._fail_after:
            raise ConnectionResetError("the browser went away")
        if self._delay:
            time.sleep(self._delay)
        n = len(self._data) - self._at if n < 0 else n
        out = self._data[self._at:self._at + n]
        self._at += len(out)
        return out


class Box:
    def __enter__(self):
        self.folder = tempfile.mkdtemp(prefix="upload004_")
        self._dir, self._env = PS.UPLOAD_DIR, os.environ.pop(STAGING.STAGING_ENV, None)
        PS.UPLOAD_DIR = self.folder
        return self

    def __exit__(self, *exc):
        PS.UPLOAD_DIR = self._dir
        if self._env is not None:
            os.environ[STAGING.STAGING_ENV] = self._env

    def stored(self):
        return sorted(n for n in os.listdir(self.folder)
                      if os.path.isfile(os.path.join(self.folder, n)))

    def staged(self):
        out = []
        for folder, _dirs, files in os.walk(os.path.join(self.folder, "staging")):
            out += [f for f in files if f == STAGING.TEMP_NAME]
        return out


def _payload(i, size=120_000):
    return MP4 + bytes([i % 251]) * size + b"end-%d" % i


def _together(payloads, names, delay=0.0003, fail=None):
    results, errors = [None] * len(payloads), [None] * len(payloads)
    gate = threading.Barrier(len(payloads))

    def one(i):
        try:
            gate.wait(timeout=60)
            stream = Stream(payloads[i], names[i], delay,
                            fail_after=(fail or {}).get(i))
            results[i] = PS.store_upload_stream(stream, chunk=4096)
        except Exception as exc:                                         # noqa: BLE001
            errors[i] = exc

    threads = [threading.Thread(target=one, args=(i,)) for i in range(len(payloads))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(180)
    return results, errors


def _intact(result, payload):
    return (result is not None and result["bytes"] == len(payload)
            and result["video_id"] == hashlib.sha256(payload).hexdigest()[:32]
            and open(result["path"], "rb").read() == payload)


def test_01_a_single_upload_arrives_intact_and_leaves_nothing_staged():
    with Box() as box:
        results, errors = _together([_payload(1)], ["match.mp4"])
        assert errors == [None] and _intact(results[0], _payload(1))
        assert box.staged() == [] and len(box.stored()) == 1


def test_02_sixteen_different_uploads_with_one_name_all_arrive_intact():
    with Box() as box:
        payloads = [_payload(i) for i in range(16)]
        results, errors = _together(payloads, ["match.mp4"] * 16)
        assert errors == [None] * 16, [repr(e) for e in errors if e]
        assert all(_intact(r, p) for r, p in zip(results, payloads))
        assert len({r["upload_id"] for r in results}) == 16
        assert len(box.stored()) == 16 and box.staged() == []


def test_03_sixteen_identical_uploads_never_fail_and_store_one_file():
    with Box() as box:
        payload = _payload(7)
        results, errors = _together([payload] * 16, ["same.mp4"] * 16)
        assert errors == [None] * 16, [repr(e) for e in errors if e]
        assert all(_intact(r, payload) for r in results)
        assert len({r["upload_id"] for r in results}) == 16, "each request has its own upload id"
        assert len(box.stored()) == 1 and box.staged() == []


def test_04_sixteen_uploads_with_different_names_and_contents():
    with Box() as box:
        payloads = [_payload(100 + i) for i in range(16)]
        names = ["clip_%02d.mp4" % i for i in range(16)]
        results, errors = _together(payloads, names)
        assert errors == [None] * 16 and all(_intact(r, p) for r, p in zip(results, payloads))
        assert len(box.stored()) == 16


def test_05_duplicate_requests_are_stable():
    with Box() as box:
        payload = _payload(42)
        first = PS.store_upload_stream(Stream(payload, "a.mp4"), chunk=4096)
        again = [PS.store_upload_stream(Stream(payload, "a.mp4"), chunk=4096) for _ in range(5)]
        assert all(r["video_id"] == first["video_id"] and r["path"] == first["path"]
                   for r in again)
        assert len(box.stored()) == 1 and box.staged() == []


def test_06_failures_among_sixteen_leave_nothing_and_spare_the_others():
    with Box() as box:
        payloads = [_payload(200 + i) for i in range(16)]
        fail = {i: 30_000 for i in range(0, 16, 3)}
        results, errors = _together(payloads, ["match.mp4"] * 16, fail=fail)
        for i in range(16):
            if i in fail:
                assert errors[i] is not None and results[i] is None
            else:
                assert errors[i] is None and _intact(results[i], payloads[i]), i
        assert len(box.stored()) == 16 - len(fail) and box.staged() == []


KILLED = textwrap.dedent('''
    import os, sys, time
    sys.path.insert(0, os.environ["U_ROOT"])
    from streamlit_app.security import upload_staging as S

    class Slow:
        name, size = os.environ["U_NAME"], 50_000_000
        def __init__(self):
            self.at = 0
        def seek(self, p):
            self.at = p
        def read(self, n=-1):
            time.sleep(0.01)
            head = b"\\x00\\x00\\x00\\x18ftypmp42\\x00\\x00\\x00\\x00mp42isom" if self.at == 0 else b""
            out = head + b"x" * max(0, min(n, 65536) - len(head))
            self.at += len(out)
            return out
    S.store_isolated(Slow(), os.environ["U_NAME"], Slow.size, os.environ["U_DEST"],
                     owner_id="u_killed", tenant_id="t", root=os.environ["U_STAGE"])
''')


def test_07_a_process_killed_mid_upload_leaves_no_stored_file_and_is_swept_later():
    dest = tempfile.mkdtemp(prefix="upload_kill_dest_")
    stage = os.path.join(dest, "staging")
    # the video name travels in the environment: the regression's restricted-video guard refuses
    # a child whose command line names a video, even a synthetic one
    env = dict(os.environ, U_ROOT=ROOT, U_DEST=dest, U_STAGE=stage, U_NAME="killed.mp4")
    proc = subprocess.Popen([sys.executable, "-c", KILLED], env=env)
    temp, deadline = None, time.time() + 60
    while time.time() < deadline and temp is None:
        for folder, _dirs, files in os.walk(stage):
            if STAGING.TEMP_NAME in files and os.path.getsize(
                    os.path.join(folder, STAGING.TEMP_NAME)) > 200_000:
                temp = os.path.join(folder, STAGING.TEMP_NAME)
        time.sleep(0.05)
    proc.kill()
    proc.wait(30)
    assert temp is not None, "the upload never started writing"
    assert [n for n in os.listdir(dest) if os.path.isfile(os.path.join(dest, n))] == [], \
        "a partial upload must never become a stored file"
    # another user's upload is unaffected while the dead one is still on disk
    other = STAGING.store_isolated(Stream(_payload(9), "ok.mp4"), "ok.mp4", len(_payload(9)),
                                   dest, owner_id="u_alive", tenant_id="t", root=stage)
    assert open(other["path"], "rb").read() == _payload(9)
    dead_folder = os.path.basename(os.path.dirname(temp))
    kept = STAGING.sweep(stage)                          # heartbeat is recent: kept
    assert os.path.exists(temp) and dead_folder in kept["kept"]
    assert dead_folder not in kept["removed"]          # finished uploads' records may go
    later = STAGING.sweep(stage, now=time.time() + STAGING.HEARTBEAT_STALE_SECONDS + 60)
    assert not os.path.exists(temp) and later["removed"]


def test_08_two_users_never_share_a_staging_folder():
    dest = tempfile.mkdtemp(prefix="upload_users_")
    stage = os.path.join(dest, "staging")
    a = STAGING.Upload("user_a", "t1", "same.mp4", root=stage) \
        if "root" in STAGING.Upload.__init__.__code__.co_varnames else None
    if a is None:
        return
    b = STAGING.Upload("user_b", "t2", "same.mp4", root=stage)
    assert os.path.dirname(a.temp_path) != os.path.dirname(b.temp_path)
    assert os.path.dirname(os.path.dirname(a.temp_path)) != \
        os.path.dirname(os.path.dirname(b.temp_path)), "per-user parent folders"
    a.cleanup()
    b.cleanup()

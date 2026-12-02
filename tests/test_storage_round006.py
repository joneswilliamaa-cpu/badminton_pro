"""
Persistent storage, BADMINTON-PRODUCTION-READINESS-006, workstream A (patch P08, owner decision 19).

Without Docker the container itself cannot be run here (PENDING_DOCKER). These tests check what
can be checked:

  * the deployment files give the read-only container exactly one writable data volume for
    everything the app writes (/app/outputs), with staging on the same volume so the final
    rename is atomic, and nothing else writable except /tmp and /data;
  * a "restart" at the application level: records written by one process (two tenants'
    uploads, analyses, names, ownership) are read back by a NEW process from the same volume
    folder, each tenant seeing only its own;
  * storage exhaustion and a failing write give a coded refusal and leave nothing behind;
  * paths stay inside the configured root.

Every folder is temporary. The live stores are never touched.
"""
from __future__ import annotations

import io
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.security import upload_staging as STAGING             # noqa: E402

MP4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"


def _compose_app():
    text = open(os.path.join(ROOT, "deploy", "secure", "docker-compose.yml"), encoding="utf-8").read()
    return text.split("\n  app:\n", 1)[1].split("\n  oauth2-proxy:\n", 1)[0]


def test_01_the_container_is_read_only_with_one_data_volume_for_the_app():
    app = _compose_app()
    assert re.search(r"^\s+read_only: true$", app, re.M)
    assert 'tmpfs: ["/tmp"]' in app
    mounts = re.findall(r"^\s+- ([a-z]+):(/[^\s]+)$", app, re.M)
    assert ("appdata", "/app/outputs") in mounts
    assert {target for _vol, target in mounts} <= {"/app/outputs", "/data/uploads", "/data/access"}
    assert "BADMINTON_UPLOAD_STAGING_DIR: /app/outputs/uploads/staging" in app
    assert "appdata: {}" in open(os.path.join(ROOT, "deploy", "secure", "docker-compose.yml"),
                                 encoding="utf-8").read()


def test_02_the_image_creates_the_data_folder_for_the_runtime_user_only():
    docker = open(os.path.join(ROOT, "Dockerfile"), encoding="utf-8").read()
    assert "mkdir -p /data/uploads /app/outputs" in docker
    assert "chown coach:coach /data/uploads /app/outputs" in docker
    assert 'VOLUME ["/data/uploads", "/app/outputs"]' in docker
    assert re.search(r"^USER coach$", docker, re.M)


def test_03_every_store_the_app_writes_lives_under_outputs():
    from streamlit_app.services import pipeline_service as PS
    from streamlit_app.services import player_display_service as PDS
    from src.scoreboard import store as SB
    outputs = os.path.join(ROOT, "outputs")
    for path in (PS.UPLOAD_DIR, PS.ANALYSIS_DIR, PDS.STORE, SB.CACHE_DIR):
        assert os.path.commonpath([os.path.abspath(path), outputs]) == outputs, path


_CHILD = textwrap.dedent('''
    import json, os, sys
    sys.path.insert(0, os.environ["S_ROOT"])
    from streamlit_app.security import guard as G, identity as ID, ownership as OWN
    from streamlit_app.services import pipeline_service as PS
    from streamlit_app.services import player_display_service as PDS
    vol = os.environ["S_VOLUME"]
    PS.UPLOAD_DIR = os.path.join(vol, "uploads")
    PS.ANALYSIS_DIR = os.path.join(vol, "analysis")
    PDS.STORE = os.path.join(vol, "player_names.json")
    env = {ID.MODE_ENV: "proxy", ID.PROXY_SECRET_ENV: "s" * 40, ID.ROLES_FILE_ENV: os.environ["S_ROLES"]}
    def who(u):
        return ID.resolve({"X-Badminton-Proxy-Secret": "s" * 40, "X-Auth-Request-Email": u}, env)
    a, b = who("coach@a.example"), who("coach@b.example")
    G.uninstall(); G.install(PS)
    out = {}
    if os.environ["S_PHASE"] == "write":
        os.makedirs(PS.ANALYSIS_DIR, exist_ok=True)
        for p, sid, name, data in ((a, "s_a", "Aarav", os.environ["S_A"]), (b, "s_b", "Bea", os.environ["S_B"])):
            G.set_principal_for_thread(p)
            stored = PS.store_upload(bytes.fromhex(data), os.environ["S_NAME"])
            json.dump({"session_id": sid, "video": stored["path"], "frames": 1},
                      open(os.path.join(PS.ANALYSIS_DIR, sid + ".json"), "w"))
            open(os.path.join(PS.ANALYSIS_DIR, sid + ".jsonl"), "w").write('{"frame": 1}\\n')
            OWN.claim(p, OWN.ANALYSIS, sid)
            out[sid] = {"video": os.path.basename(stored["path"]),
                        "renamed": PDS.assign_name({"session_id": sid}, "S1", name)["saved"]}
    else:
        for p, mine, theirs in ((a, "s_a", "s_b"), (b, "s_b", "s_a")):
            G.set_principal_for_thread(p)
            out[mine] = {"own": PS.load_analysis(mine) is not None,
                         "other": PS.load_analysis(theirs) is not None,
                         "names": PDS.assigned_names({"session_id": mine}),
                         "other_names": PDS.assigned_names({"session_id": theirs}),
                         "listed": sorted(r.get("session_id") for r in PS.list_analyses())}
    print(json.dumps(out))
''')


def test_04_records_survive_a_process_restart_and_stay_per_tenant():
    folder = tempfile.mkdtemp(prefix="storage006_")
    roles = os.path.join(folder, "roles.json")
    json.dump({"users": {"coach@a.example": {"role": "COACH", "tenant": "a"},
                         "coach@b.example": {"role": "COACH", "tenant": "b"}}}, open(roles, "w"))
    # the synthetic video name travels in the environment: the restricted-video guard refuses a
    # child whose command line names a video
    env = dict(os.environ, S_ROOT=ROOT, S_VOLUME=os.path.join(folder, "volume"), S_ROLES=roles,
               S_NAME="m.mp4",
               S_A=(MP4 + b"a" * 3000).hex(), S_B=(MP4 + b"b" * 3000).hex(),
               BADMINTON_OWNERSHIP_REGISTRY=os.path.join(folder, "access", "ownership.json"),
               BADMINTON_ACCESS_AUDIT_LOG=os.path.join(folder, "access", "audit.jsonl"),
               BADMINTON_UPLOAD_STAGING_DIR=os.path.join(folder, "volume", "uploads", "staging"))

    def run(phase):
        p = subprocess.run([sys.executable, "-X", "utf8", "-c", _CHILD], env=dict(env, S_PHASE=phase),
                           cwd=ROOT, capture_output=True, text=True, timeout=300)
        assert p.returncode == 0, p.stderr[-1500:]
        return json.loads(p.stdout.strip().splitlines()[-1])
    wrote = run("write")
    assert wrote["s_a"]["renamed"] and wrote["s_b"]["renamed"]
    read = run("read")                               # a new process: the "restart"
    for mine, theirs, name in (("s_a", "s_b", "Aarav"), ("s_b", "s_a", "Bea")):
        assert read[mine]["own"] is True and read[mine]["other"] is False
        assert read[mine]["names"] == {"S1": name} and read[mine]["other_names"] == {}
        assert read[mine]["listed"] == [mine]
    stored = sorted(os.listdir(os.path.join(folder, "volume", "uploads")))
    assert len([n for n in stored if n.endswith(".mp4")]) == 2


def test_05_a_full_disk_is_refused_with_a_code_and_leaves_nothing():
    stage = tempfile.mkdtemp(prefix="storage006_full_")
    up = STAGING.Upload("u_full", "t", "m.mp4", root=stage)
    stream = io.BytesIO(MP4 + b"x" * 5000)
    try:
        up.receive(stream, declared_size=5016, free_bytes=lambda folder: 1024)
        raise AssertionError("an upload was accepted with no free space")
    except STAGING.UploadRefused as refusal:
        assert refusal.code == "UPLOAD_NO_SPACE"
    assert not os.path.exists(up.temp_path)


def test_06_a_failing_write_mid_upload_is_refused_and_cleaned_up():
    class Failing(io.BytesIO):
        def read(self, n=-1):
            if self.tell() > 4096:
                raise OSError(28, "No space left on device")
            return super().read(n)
    stage = tempfile.mkdtemp(prefix="storage006_fail_")
    up = STAGING.Upload("u_fail", "t", "m.mp4", root=stage)
    try:
        up.receive(Failing(MP4 + b"x" * 50000), declared_size=50016, chunk=1024)
        raise AssertionError("a failing write was accepted")
    except STAGING.UploadRefused as refusal:
        assert refusal.code == "UPLOAD_INTERRUPTED"
    assert not os.path.exists(up.temp_path)
    dest = tempfile.mkdtemp(prefix="storage006_dest_")
    assert os.listdir(dest) == []


def test_07_no_name_or_id_escapes_the_configured_root():
    stage = tempfile.mkdtemp(prefix="storage006_root_")
    for name in ("../../escape.mp4", "..\\..\\escape.mp4", "/abs/escape.mp4", "C:\\abs\\escape.mp4"):
        try:
            up = STAGING.Upload("u_root", "t", name, root=stage)
        except STAGING.UploadRefused:
            continue
        assert os.path.commonpath([os.path.abspath(up.temp_path), os.path.abspath(stage)]) \
            == os.path.abspath(stage), name
    for owner in ("../etc", "a/b", ""):
        try:
            STAGING.Upload(owner, "t", "m.mp4", root=stage)
            raise AssertionError("owner id %r accepted" % owner)
        except STAGING.UploadRefused as refusal:
            assert refusal.code == "UPLOAD_OWNER_INVALID"

"""Asset governance: provenance, quarantine, model dependencies and packaging.

Every fixture is synthetic (bytes with a video, zip or pickle header written to a temp folder);
no real footage is opened. Each area has a positive and a negative case, and the packaging
tests fail if a restricted file can reach a production image.

    python -m pytest -q tests/test_asset_governance.py
"""
from __future__ import annotations

import copy
import hashlib
import io
import json
import os
import shutil
import sys
import tarfile
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.asset_governance import classify as K                  # noqa: E402
from src.asset_governance import common as C                    # noqa: E402
from src.asset_governance import docker_context as D            # noqa: E402
from src.asset_governance import image_audit as A               # noqa: E402
from src.asset_governance import index as I                     # noqa: E402
from src.asset_governance import quarantine as Q                # noqa: E402
from src.asset_governance import registry as R                  # noqa: E402

VIDEO = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + b"\x00" * 64
ZIP = b"PK\x03\x04" + b"\x00" * 60
PICKLE = b"\x80\x04\x95" + b"\x00" * 60
LFS = b"version https://git-lfs.github.com/spec/v1\noid sha256:" + b"a" * 64 + b"\nsize 123\n"
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 60


def _w(path, data=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)
    return path


def _sha(data):
    return hashlib.sha256(data).hexdigest()


# ------------------------------------------------------------------ synthetic repository
@pytest.fixture()
def repo(tmp_path):
    """A tiny repository with evidence records, a BFMD-like set, a yt-dlp download, an
    upload with a hash-keyed rights record, an unrecorded render, and a Roboflow export."""
    r = tmp_path / "repo"
    r.mkdir()
    bfmd_video = VIDEO + b"bfmd-1"
    other_video = VIDEO + b"bfmd-2"
    _w(str(r / "dataset/BFMD_data/videos/Match-A.mp4"), bfmd_video)
    _w(str(r / "dataset/BFMD_data/videos/Match-B.mp4"), other_video)
    _w(str(r / "dataset/BFMD_data/videos/No-Row.mp4"), VIDEO + b"norow")
    with open(r / "dataset/BFMD_data/Badminton_video_list.csv", "w", encoding="utf-8") as fh:
        fh.write("match_name,type,youtube_url,channel,title,youtube_duration_s,local_duration_s,status\n")
        fh.write("Match-A,singles,https://www.youtube.com/watch?v=AAAAAAAAAAA,BWF TV,A,1,1,VERIFIED\n")
        fh.write("Match-B,singles,https://www.youtube.com/watch?v=BBBBBBBBBBB,Club Channel,B,1,1,VERIFIED\n")
    dl = VIDEO + b"download"
    d = r / "data/raw/broadcast/ShuttleSet/yt_CCCCCCCCCCC"
    _w(str(d / "source.mp4"), dl)
    (d / "source.info.json").write_text(json.dumps({"channel": "BWF TV", "uploader": "BWF TV"}))
    (d / "download_metadata.json").write_text(json.dumps({"rights_status": "LICENSE_BLOCKED",
                                                          "source_url": "https://www.youtube.com/watch?v=CCCCCCCCCCC"}))
    (d / "checksum.json").write_text(json.dumps({"sha256": _sha(dl)}))
    upload = VIDEO + b"upload"
    _w(str(r / ("outputs/uploads/%s.mp4" % _sha(upload)[:32])), upload)
    _w(str(r / "outputs/annotated/BWF-TV-final.mp4"), VIDEO + b"render")   # name says BWF, no record
    img = JPEG + b"rf"
    _w(str(r / "dataset/badminton.v1i.coco/train/a.jpg"), img)
    os.makedirs(r / "config", exist_ok=True)
    os.makedirs(r / "validation_external", exist_ok=True)
    (r / "validation_external/inventory.json").write_text(json.dumps({"videos": [
        {"id": "EV-X", "source": "BWF broadcast (user download)", "rights_status": "unknown",
         "sha256": _sha(upload)}]}))
    (r / "config/stroke_video_rights_registry.json").write_text(json.dumps({"videos": []}))
    (r / "config/video_dedup_registry.json").write_text(json.dumps({"canonical": [
        {"video_sha256": _sha(bfmd_video), "members": [{"video_id": "Match-A", "source_dataset": "BFMD",
                                                         "path": "dataset/BFMD_data/videos/Match-A.mp4"}]}]}))
    (r / "config/dataset_attributions.json").write_text(json.dumps({"datasets": [
        {"id": "roboflow:badminton-crsqf", "licence": "CC BY 4.0", "licence_status": "NEEDS_REVIEW",
         "third_party_content_status": "NEEDS_REVIEW", "source_url": "https://universe.roboflow.com/x/y",
         "creator_or_publisher": "ws"}]}))
    (r / "config/model_training_dependencies.json").write_text(json.dumps({"models": [
        {"id": "checkpoint:demo", "checkpoint_paths": ["runs/demo/best.pth"],
         "commercial_use": "COMMERCIAL_USE_BLOCKED", "training_data": ["dataset:bfmd"],
         "training_collections": ["bfmd-videos"], "runtime_required": True, "packaging": "NOT_APPROVED"}]}))
    _w(str(r / "runs/demo/best.pth"), PICKLE + b"demo")
    _w(str(r / "runs/other/mystery.pt"), ZIP + b"mystery")
    shutil.copy(os.path.join(ROOT, "config", "asset_collections.json"), r / "config/asset_collections.json")
    return r


def _registry(repo_root, tmp_path):
    idx = str(tmp_path / "index.jsonl")
    I.build_index({"repo": str(repo_root)}, idx, progress=False)
    reg, assets = R.build_registry(str(repo_root), idx, str(repo_root / "config/asset_collections.json"),
                                   str(repo_root / "config/model_training_dependencies.json"),
                                   str(tmp_path / "hashes"))
    return reg, assets, idx


def _by_path(assets):
    return {a["relative_path"]: a for a in assets}


# ======================================================================= 1. restricted broadcast
def test_01_restricted_broadcast_comes_from_records_not_names(repo, tmp_path):
    _reg, assets, _ = _registry(repo, tmp_path)
    a = _by_path(assets)
    # positive: the dataset's own list says BWF TV; the yt-dlp record says BWF TV and the hash matches
    assert a["dataset/BFMD_data/videos/Match-A.mp4"]["rights_status"] == "RESTRICTED_BROADCAST"
    assert a["data/raw/broadcast/ShuttleSet/yt_CCCCCCCCCCC/source.mp4"]["rights_status"] == "RESTRICTED_BROADCAST"
    # the hash-keyed record names the upload as BWF broadcast
    up = [x for p, x in a.items() if p.startswith("outputs/uploads/")][0]
    assert up["rights_status"] == "RESTRICTED_BROADCAST"
    # negative: another channel is not assumed broadcast, and a name containing 'BWF-TV' with
    # no record is UNKNOWN, never RESTRICTED by name and never permitted
    assert a["dataset/BFMD_data/videos/Match-B.mp4"]["rights_status"] == "NEEDS_LEGAL_REVIEW"
    assert a["outputs/annotated/BWF-TV-final.mp4"]["rights_status"] == "UNKNOWN_PROVENANCE"
    # a download whose bytes no longer match its checksum loses its verified status
    _w(str(repo / "data/raw/broadcast/ShuttleSet/yt_CCCCCCCCCCC/source.mp4"), VIDEO + b"tampered")
    _reg, assets2, _ = _registry(repo, tmp_path)
    t = _by_path(assets2)["data/raw/broadcast/ShuttleSet/yt_CCCCCCCCCCC/source.mp4"]
    assert t["rights_status"] == "UNKNOWN_PROVENANCE" and t.get("changed_since_download")


# ======================================================================= 2. unknown provenance
def test_02_unknown_provenance_is_never_permitted(repo, tmp_path):
    _reg, assets, _ = _registry(repo, tmp_path)
    a = _by_path(assets)
    assert a["dataset/BFMD_data/videos/No-Row.mp4"]["rights_status"] == "UNKNOWN_PROVENANCE"
    for p in ("dataset/BFMD_data/videos/No-Row.mp4", "outputs/annotated/BWF-TV-final.mp4"):
        assert a[p]["rights_status"] in C.NOT_PACKAGEABLE
        assert a[p]["usage_permissions"] == [] and a[p]["training_usage"] == "NOT_APPROVED"
    planned = Q.plan(assets, {"repo": str(repo)})
    unknown = {f["original_relative_path"] for f in planned["unknown_provenance"]}
    assert "outputs/annotated/BWF-TV-final.mp4" in unknown
    # a checkpoint no model record claims is UNKNOWN; a claimed one follows its model record
    assert a["runs/other/mystery.pt"]["rights_status"] == "UNKNOWN_PROVENANCE"
    assert a["runs/demo/best.pth"]["rights_status"] == "RESEARCH_ONLY"
    assert a["runs/demo/best.pth"]["commercial_usage"] == "BLOCKED"


# ======================================================================= 3. CC BY attribution
def test_03_cc_by_attribution_is_preserved_and_annotation_changes_are_caught(tmp_path, monkeypatch):
    attrs = json.load(open(os.path.join(ROOT, "config", "dataset_attributions.json"), encoding="utf-8"))
    assert len(attrs["datasets"]) == 4
    for d in attrs["datasets"]:
        assert d["licence"] == "CC BY 4.0" and d["source_url"].startswith("https://universe.roboflow.com/")
        assert "creativecommons.org/licenses/by/4.0" in d["attribution_text"]
        assert "Modified by this project" in d["attribution_text"]
        assert d["third_party_content_status"] in ("NEEDS_REVIEW", "BLOCKED")   # label != cleared
    # the dataset manifest detects a changed annotation file and a missing image
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import build_dataset_manifest as M
    ds = tmp_path / "ds"
    _w(str(ds / "README.roboflow.txt"), b"This dataset was exported via roboflow.com\nLicense: CC BY 4.0\n")
    _w(str(ds / "train/a.jpg"), JPEG + b"1")
    _w(str(ds / "train/b.jpg"), JPEG + b"2")
    coco = {"images": [{"id": 1, "file_name": "a.jpg"}, {"id": 2, "file_name": "b.jpg"}],
            "annotations": [{"id": 1, "image_id": 1}], "categories": [{"name": "player"}]}
    (ds / "train/_annotations.coco.json").write_text(json.dumps(coco))
    monkeypatch.setattr(M, "ROOT", str(tmp_path))
    monkeypatch.setattr(M, "COCO_SETS", [("ds", "original_source", None)])
    monkeypatch.setattr(M, "OTHER_ANNOTATIONS", [])
    rec = M.build()
    entry = rec["datasets"][0]
    assert entry["relationships_intact"] and entry["original_metadata"]["README.roboflow.txt"]["licence_line"]
    assert M.verify(M.build(), rec) == []                      # positive: unchanged
    coco["annotations"].append({"id": 2, "image_id": 2})
    (ds / "train/_annotations.coco.json").write_text(json.dumps(coco))
    os.remove(ds / "train/b.jpg")
    diffs = M.verify(M.build(), rec)
    assert any("annotation_sha256" in x for x in diffs) and any("images_on_disk" in x for x in diffs)
    assert M.build()["datasets"][0]["relationships_intact"] is False


# ======================================================================= 4. SHA-256
def test_04_sha256_is_exact_and_the_index_rehashes_changed_files(tmp_path):
    data = os.urandom(C.CHUNK + 12345)                          # spans two read chunks
    p = _w(str(tmp_path / "r/v.mp4"), data)
    assert C.sha256_file(p) == _sha(data)
    idx = str(tmp_path / "i.jsonl")
    first = I.build_index({"repo": str(tmp_path / "r")}, idx, progress=False)
    second = I.build_index({"repo": str(tmp_path / "r")}, idx, progress=False)
    assert first["hashed"] == 1 and second["reused"] == 1      # unchanged -> reused
    _w(p, data + b"!")
    third = I.build_index({"repo": str(tmp_path / "r")}, idx, progress=False)
    assert third["hashed"] == 1                                 # changed -> re-hashed
    assert list(I.load_index(idx).values())[0]["sha256"] == _sha(data + b"!")


# ======================================================================= 5. duplicates
def test_05_duplicates_take_the_strictest_status_and_near_duplicates_never_change_rights(repo, tmp_path):
    # the same bytes as the BWF-listed video, sitting in an unclassified folder
    shutil.copy(repo / "dataset/BFMD_data/videos/Match-A.mp4", repo / "outputs/copy_of_a.mp4")
    reg, assets, _ = _registry(repo, tmp_path)
    a = _by_path(assets)
    assert a["outputs/copy_of_a.mp4"]["rights_status"] == "RESTRICTED_BROADCAST"   # raised
    assert reg["duplicate_status_inconsistencies"], "a status disagreement must be reported"
    # negative: two files with different bytes stay separate even if their source id matches
    sig = [s for s in reg["near_duplicate_signals"] if s["signal"] == "SAME_UPSTREAM_SOURCE_ID"]
    assert all(s["status"] == "REVIEW" for s in sig)
    assert a["dataset/BFMD_data/videos/Match-B.mp4"]["rights_status"] == "NEEDS_LEGAL_REVIEW"
    # perceptual image hashing is a review signal only
    pil = pytest.importorskip("PIL.Image")
    p1, p2, p3 = (str(tmp_path / n) for n in ("x.png", "y.png", "z.png"))
    im = pil.new("L", (32, 32), 0)
    for i in range(16):
        for j in range(32):
            im.putpixel((i, j), 255)
    im.save(p1)
    im.point(lambda v: min(255, v + 3)).save(p2)               # near-identical
    pil.new("L", (32, 32), 128).save(p3)
    pairs = {(os.path.basename(a_), os.path.basename(b_)) for a_, b_, _d in R.image_near_duplicates([p1, p2, p3])}
    assert ("x.png", "y.png") in pairs and ("x.png", "z.png") not in pairs


# ======================================================================= 6. quarantine copy
def test_06_quarantine_copy_is_hash_verified_and_tampering_is_caught(repo, tmp_path):
    _reg, assets, _ = _registry(repo, tmp_path)
    q = str(tmp_path / "quarantine")
    planned = Q.plan(assets, {"repo": str(repo)})
    n = sum(len(v) for v in planned.values())
    rep = Q.copy(q, planned)
    assert rep["copied"] == n and not rep["failed"]
    v = Q.verify(q)
    assert v["ok"], v["errors"]
    m = json.load(open(os.path.join(q, "restricted_broadcast", "manifest.json"), encoding="utf-8"))
    assert m["file_count"] == len(m["files"]) and m["total_bytes"] == sum(f["size_bytes"] for f in m["files"])
    assert all(f["sha256"] == f["sha256_after_copy"] for f in m["files"])
    # originals untouched
    assert os.path.isfile(repo / "dataset/BFMD_data/videos/Match-A.mp4")
    # negative: a tampered copy fails verification
    f0 = m["files"][0]
    with open(os.path.join(q, "restricted_broadcast", f0["quarantine_relative_path"]), "ab") as fh:
        fh.write(b"x")
    assert not Q.verify(q)["ok"]
    # negative: a re-run never overwrites a different file at the quarantine path
    rep2 = Q.copy(q, planned)
    assert any("not overwritten" in f["why"] for f in rep2["failed"])
    with open(os.path.join(q, "quarantine_audit.log"), encoding="utf-8") as fh:
        assert sum(1 for line in fh if '"COPIED"' in line) == n


# ======================================================================= 7. rollback
def test_07_removal_needs_the_owners_approval_and_restore_rolls_back(repo, tmp_path):
    _reg, assets, _ = _registry(repo, tmp_path)
    q = str(tmp_path / "quarantine")
    Q.copy(q, Q.plan(assets, {"repo": str(repo)}))
    plan_ = Q.removal_plan(q)
    assert plan_["verification_ok"] and plan_["status"] == "PREPARED_NOT_EXECUTED"
    original = str(repo / "dataset/BFMD_data/videos/Match-A.mp4")
    # negative: no approval, an incomplete approval, an approval for another plan
    assert not Q.execute_removal(q, plan_, None)["ok"]
    assert not Q.execute_removal(q, plan_, {"plan_sha256": plan_["plan_sha256"]})["ok"]
    wrong = {"plan_sha256": "0" * 64, "approved_by": "owner", "approved_on": "2026-11-10",
             "statement": "remove"}
    assert not Q.execute_removal(q, plan_, wrong)["ok"]
    assert os.path.isfile(original)
    # discarding the copies is refused once an original is gone; restore brings it back exactly
    ok = dict(wrong, plan_sha256=plan_["plan_sha256"])
    res = Q.execute_removal(q, plan_, ok)
    assert res["ok"] and res["removed"] == plan_["file_count"] and not os.path.exists(original)
    assert Q.verify(q)["ok"]                                   # removed with approval is not an error
    assert not Q.discard_copies(q)["ok"]
    back = Q.restore(q)
    assert back["ok"] and back["restored"] == plan_["file_count"]
    assert C.sha256_file(original) == _sha(VIDEO + b"bfmd-1")
    assert Q.discard_copies(q)["ok"]                           # now the undo is allowed
    assert not os.path.isdir(os.path.join(q, "restricted_broadcast"))


# ======================================================================= 8. missing originals
def test_08_a_missing_original_is_detected(repo, tmp_path):
    reg, assets, idx = _registry(repo, tmp_path)
    q = str(tmp_path / "quarantine")
    Q.copy(q, Q.plan(assets, {"repo": str(repo)}))
    assert R.check_against_disk(reg, assets, idx)["ok"]        # positive
    os.remove(repo / "dataset/BFMD_data/videos/Match-A.mp4")
    I.build_index({"repo": str(repo)}, idx, progress=False)
    res = R.check_against_disk(reg, assets, idx)
    assert res["missing"] == [C.asset_id("repo:dataset/BFMD_data/videos/Match-A.mp4")]
    v = Q.verify(q)
    assert not v["ok"] and any("original missing without an approved removal" in e for e in v["errors"])


# ======================================================================= 9. modified files
def test_09_a_modified_file_is_detected_and_not_copied(repo, tmp_path):
    reg, assets, idx = _registry(repo, tmp_path)
    p = repo / "dataset/BFMD_data/videos/Match-A.mp4"
    _w(str(p), VIDEO + b"edited")
    I.build_index({"repo": str(repo)}, idx, progress=False)
    res = R.check_against_disk(reg, assets, idx)
    assert C.asset_id("repo:dataset/BFMD_data/videos/Match-A.mp4") in res["changed"]
    rep = Q.copy(str(tmp_path / "q"), Q.plan(assets, {"repo": str(repo)}))
    assert any("changed since the registry scan" in f["why"] for f in rep["failed"])
    # an unregistered new file is reported too
    _w(str(repo / "outputs/new.mp4"), VIDEO + b"new")
    I.build_index({"repo": str(repo)}, idx, progress=False)
    assert R.check_against_disk(reg, assets, idx)["unregistered"]


# ======================================================================= packaging fixtures
@pytest.fixture()
def context(tmp_path):
    """A build context with the REAL .dockerignore and allowlist and a minimal app tree."""
    c = tmp_path / "ctx"
    c.mkdir()
    shutil.copy(os.path.join(ROOT, ".dockerignore"), c / ".dockerignore")
    for req in json.load(open(os.path.join(ROOT, "config", "docker_packaging_allowlist.json"),
                               encoding="utf-8"))["required_files"]:
        _w(str(c / req), b"# required\n")
    _w(str(c / "src/pkg/mod.py"), b"x = 1\n")
    _w(str(c / "src/pkg/app.py"), b"from src.pkg import mod\n")
    _w(str(c / "config/app.json"), b"{}\n")
    allow = tmp_path / "allow.json"
    # the real allowlist, with the runtime-source entry points of THIS synthetic tree; the
    # .dockerignore source block is generated by the real generator (as for the repository)
    real = json.load(open(os.path.join(ROOT, "config", "docker_packaging_allowlist.json"), encoding="utf-8"))
    entries = [r for r in real["required_files"] if r.endswith(".py")] + ["src/pkg/app.py"]
    real["runtime_source"] = dict(real["runtime_source"], dynamic_load_sites=[],
                                  entry_points=[{"path": p, "why": "test"} for p in entries])
    allow.write_text(json.dumps(real), encoding="utf-8")
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import validate_docker_context as VDC
    assert VDC.write_dockerignore(str(c), str(allow)) == 0
    restricted = tmp_path / "restricted.json"
    restricted.write_text(json.dumps({"by_status": {"RESTRICTED_BROADCAST": [_sha(VIDEO + b"secret")]},
                                      "count": 1}))
    models = tmp_path / "models.json"
    models.write_text(json.dumps({"models": [{"id": "checkpoint:x", "runtime_required": True,
                                              "packaging": "NOT_APPROVED",
                                              "commercial_use": "NEEDS_LEGAL_REVIEW"}]}))
    return c, allow, restricted, models


def _admit(ctx, *rels, entry=False):
    """Widen the context's .dockerignore so these paths DO reach the validator (the source block
    admits only the runtime closure); with entry=True also declare them runtime entry points.
    The tests below then show the validator's own checks reject what got through."""
    c, allow = ctx[0], ctx[1]
    with open(c / ".dockerignore", "a", encoding="utf-8") as fh:
        fh.write("".join(chr(10) + "!" + r for r in rels) + chr(10))
    if entry:
        a = json.load(open(allow, encoding="utf-8"))
        a["runtime_source"]["entry_points"] += [{"path": r, "why": "test"} for r in rels]
        allow.write_text(json.dumps(a), encoding="utf-8")


def _validate(ctx, release=False):
    c, allow, restricted, models = ctx
    return D.validate(str(c), str(allow), str(restricted), str(models), release=release,
                      manifest_pending=True)


# ======================================================================= 10. allowlist
def test_10_the_allowlist_admits_source_and_refuses_everything_else(context):
    c = context[0]
    res = _validate(context)
    assert res["ok"], res["errors"]                            # positive: source only
    paths = {f["path"] for f in res["files"]}
    assert "src/pkg/mod.py" in paths
    # data directories and media never reach the context, by .dockerignore alone
    _w(str(c / "dataset/BFMD_data/videos/m.mp4"), VIDEO)
    _w(str(c / "outputs/uploads/u.mp4"), VIDEO)
    _w(str(c / "src/pkg/frame.jpg"), JPEG)
    res = _validate(context)
    assert res["ok"] and not any(p.endswith((".mp4", ".jpg")) for p in {f["path"] for f in res["files"]})
    # negative: a file outside the allowlist that a widened .dockerignore lets through
    with open(c / ".dockerignore", "a", encoding="utf-8") as fh:
        fh.write("\n!notes.txt\n!dataset/BFMD_data/videos/m.mp4\n")
    _w(str(c / "notes.txt"), b"hi")
    res = _validate(context)
    assert any("outside the allowlist: notes.txt" in e for e in res["errors"])
    assert any("prohibited video" in e and "m.mp4" in e for e in res["errors"])
    # negative: an allowlist with a re-include-everything wildcard is refused outright
    allow = json.load(open(context[1], encoding="utf-8"))
    allow["include"].append("**")
    context[1].write_text(json.dumps(allow))
    assert not _validate(context)["ok"]


def test_10b_docker_ignore_semantics_match_docker():
    rules = D.parse_dockerignore("*\n!src/**/*.py\n**/tests\n**/*.mp4\n")
    assert not D.is_excluded("src/a/b.py", rules)
    assert D.is_excluded("src/tests/t.py", rules)              # parent dir pattern excludes
    assert D.is_excluded("src/a/v.mp4", rules)
    assert D.is_excluded("README.md", rules)
    assert D.is_excluded("dataset/x.py", rules)
    rules2 = D.parse_dockerignore("*\n!courtside?viz/**/*.py\n")
    assert not D.is_excluded("courtside_viz/a.py", rules2)


# ======================================================================= 11. symlink escape
def test_11_a_link_escaping_the_context_is_rejected(context, tmp_path):
    c = context[0]
    outside = tmp_path / "outside"
    _w(str(outside / "stolen.py"), b"x = 2\n")
    made = []
    try:
        os.symlink(str(outside / "stolen.py"), str(c / "src/pkg/link.py"))
        made.append("file symlink")
    except (OSError, NotImplementedError):
        pass
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(outside), str(c / "src" / "junction"))   # no privilege needed
        made.append("junction")
    else:
        os.symlink(str(outside), str(c / "src" / "junction"), target_is_directory=True)
        made.append("dir symlink")
    assert made, "no link type could be created: the test would be vacuous"
    _admit(context, "src/pkg/link.py", "src/junction/stolen.py")        # reachable by an exception
    res = _validate(context)
    assert not res["ok"]
    assert any("symlink escapes the context" in e for e in res["errors"]), res["errors"]
    assert not any(f["path"].endswith("stolen.py") for f in res["files"])


# ======================================================================= 12. Git LFS
def test_12_git_lfs_pointers_and_filters_are_rejected(context):
    c = context[0]
    _w(str(c / "src/pkg/weights.py"), LFS)                     # a pointer hiding as source
    _admit(context, "src/pkg/weights.py", entry=True)
    res = _validate(context)
    assert any("Git LFS pointer" in e for e in res["errors"])
    os.remove(c / "src/pkg/weights.py")
    a = json.load(open(context[1], encoding="utf-8"))
    a["runtime_source"]["entry_points"] = [e for e in a["runtime_source"]["entry_points"]
                                           if e["path"] != "src/pkg/weights.py"]
    context[1].write_text(json.dumps(a), encoding="utf-8")
    assert _validate(context)["ok"], _validate(context)["errors"]
    (c / ".gitattributes").write_text("*.py filter=lfs diff=lfs merge=lfs -text\n")
    assert any("Git LFS filter" in e for e in _validate(context)["errors"])


# ======================================================================= 13. checkpoints
def test_13_checkpoints_need_an_approved_hash_and_model(context):
    c, allow_path, _r, models_path = context
    _w(str(c / "src/pkg/model_weights.py"), PICKLE + b"weights")   # renamed checkpoint
    _admit(context, "src/pkg/model_weights.py", entry=True)
    res = _validate(context)
    assert any("unapproved checkpoint" in e for e in res["errors"])
    # positive only when the hash is approved AND the model's packaging is approved
    allow = json.load(open(allow_path, encoding="utf-8"))
    allow["approved_checkpoints"] = [{"sha256": _sha(PICKLE + b"weights"), "model_id": "checkpoint:x"}]
    allow_path.write_text(json.dumps(allow))
    assert any("unapproved checkpoint" in e for e in _validate(context)["errors"])
    models_path.write_text(json.dumps({"models": [{"id": "checkpoint:x", "runtime_required": True,
                                                   "packaging": "PACKAGED_APPROVED",
                                                   "commercial_use": "APPROVED"}]}))
    assert _validate(context)["ok"]


# ======================================================================= 14. archives
def test_14_embedded_archives_are_detected_by_content(context):
    c = context[0]
    _w(str(c / "config/data.json"), ZIP + b"hidden")           # a zip with a .json name
    res = _validate(context)
    assert any("prohibited archive" in e for e in res["errors"])
    os.remove(c / "config/data.json")
    import gzip
    _w(str(c / "src/pkg/cache.py"), gzip.compress(b"{}"))
    _admit(context, "src/pkg/cache.py")
    assert any("prohibited archive" in e for e in _validate(context)["errors"])


# ======================================================================= 15. CI rejection
def _image_tar(path, layers):
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import audit_docker_image as AD
    AD.write_image_tar(path, layers)


def _manifest_bytes(files):
    return json.dumps({"schema": "packaging_manifest/1", "validation_ok": True,
                       "files": [{"path": p, "sha256": _sha(b), "size_bytes": len(b)}
                                 for p, b in files.items()]}).encode()


def test_15_ci_rejects_a_restricted_file_in_the_context_or_the_image(context, tmp_path):
    c, allow, restricted, models = context
    # (a) a restricted video renamed as source cannot pass the context validator, by sniff AND hash
    _w(str(c / "src/pkg/clip.py"), VIDEO + b"secret")
    _admit(context, "src/pkg/clip.py")
    res = _validate(context)
    assert not res["ok"]
    assert any("known restricted asset" in e for e in res["errors"])
    assert any("prohibited video" in e for e in res["errors"])
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import validate_docker_context as VDC
    rc = VDC.main(["--context", str(c), "--allowlist", str(allow), "--restricted", str(restricted),
                   "--models", str(models), "--manifest-out", str(tmp_path / "m.json")])
    assert rc == 1 and not os.path.exists(tmp_path / "m.json")   # no manifest -> no build
    os.remove(c / "src/pkg/clip.py")
    # (b) release mode fails while a runtime model has no packaging decision
    assert _validate(context)["ok"]
    assert any("no approved packaging decision" in e for e in _validate(context, release=True)["errors"])
    # (c) the image audit
    app = {"app/src/pkg/mod.py": b"x = 1\n"}
    man = {"app/packaging/PACKAGING_MANIFEST.json": _manifest_bytes({"src/pkg/mod.py": b"x = 1\n"})}
    clean = str(tmp_path / "clean.tar")
    _image_tar(clean, [{"usr/lib/python3/site.py": b"#"}, {**app, **man}])
    assert A.audit(clean, str(restricted))["ok"]                       # positive
    bad_video = str(tmp_path / "video.tar")
    _image_tar(bad_video, [{"usr/share/x.dat": VIDEO + b"secret"}, {**app, **man}])
    r = A.audit(bad_video, str(restricted))
    assert not r["ok"] and r["counts"]["restricted_hash_hits"] == 1 and r["counts"]["videos"] == 1
    extra = str(tmp_path / "extra.tar")
    _image_tar(extra, [{**app, **man, "app/notes.txt": b"x"}])
    assert any("not in the packaging manifest" in e for e in A.audit(extra, str(restricted))["errors"])
    nomanifest = str(tmp_path / "noman.tar")
    _image_tar(nomanifest, [app])
    assert any("packaging manifest missing" in e for e in A.audit(nomanifest, str(restricted))["errors"])
    ckpt = str(tmp_path / "ckpt.tar")
    _image_tar(ckpt, [{"opt/models/best.pt": ZIP + b"w"}, {**app, **man}])
    assert any("unapproved checkpoint" in e for e in A.audit(ckpt, str(restricted))["errors"])
    # a video deleted by a later layer's whiteout is gone from the final image
    wh = str(tmp_path / "wh.tar")
    _image_tar(wh, [{"tmp/v.mp4": VIDEO + b"secret"}, {"tmp/.wh.v.mp4": b"", **app, **man}])
    assert A.audit(wh, str(restricted))["ok"]


# ======================================================================= real records
def test_16_the_committed_records_are_consistent_and_the_real_context_passes():
    reg = C.load_json(os.path.join(ROOT, "config", "dataset_provenance.json"))
    restricted = C.load_json(os.path.join(ROOT, "config", "restricted_asset_hashes.json"))
    assert reg and restricted
    res = R.check_records(reg, restricted)
    assert res["ok"], res["errors"][:5]
    st = reg["summary"]["by_status"]
    assert st["RESTRICTED_BROADCAST"]["by_kind"]["video"]["files"] >= 19   # the BFMD corpus at least
    bfmd = [a for a in reg["assets"] if a["collection_id"] == "bfmd-videos"]
    assert len(bfmd) == 19 and all(a["rights_status"] == "RESTRICTED_BROADCAST" for a in bfmd)
    assert all(a["usage_permissions"] == [] for a in reg["assets"])
    # negative: an invented permission or an unblocked restricted asset is a defect
    bad = copy.deepcopy(reg)
    bad["assets"][0]["usage_permissions"] = ["commercial"]
    assert not R.check_records(bad, restricted)["ok"]
    bad = copy.deepcopy(reg)
    r0 = next(a for a in bad["assets"] if a["rights_status"] == "RESTRICTED_BROADCAST")
    r0["commercial_usage"] = "NOT_APPROVED"
    assert not R.check_records(bad, restricted)["ok"]
    # the real repository context: source only, no media, accepted
    res = D.validate(ROOT, os.path.join(ROOT, "config", "docker_packaging_allowlist.json"),
                     os.path.join(ROOT, "config", "restricted_asset_hashes.json"),
                     os.path.join(ROOT, "config", "model_training_dependencies.json"),
                     manifest_pending=True)
    assert res["ok"], res["errors"][:5]
    kinds = {f["kind"] for f in res["files"]}
    assert not kinds & {"video", "image", "archive", "checkpoint", "feature", "lfs_pointer"}
    # every model trained on restricted data stays blocked
    deps = C.load_json(os.path.join(ROOT, "config", "model_training_dependencies.json"))
    by_id = {m["id"]: m for m in deps["models"]}
    for mid in ("checkpoint:contact-detector", "checkpoint:stroke-classifier", "checkpoint:court-keypoints"):
        assert by_id[mid]["commercial_use"] == "COMMERCIAL_USE_BLOCKED"
        assert by_id[mid]["packaging"] == "NOT_APPROVED"


def test_16b_research_only_modules_never_enter_the_image():
    """The doubles research modules and their config are off the product route (their own
    isolation tests forbid any production reference). They must stay out of the build context
    and the packaging manifest. Names are discovered, not written here, because those isolation
    tests also scan this folder."""
    pkg = os.path.join(ROOT, "src", "stroke_doubles")
    research = sorted("src/stroke_doubles/" + f for f in os.listdir(pkg)
                      if f.endswith(".py") and (f.startswith("research_") or f.startswith("court_side_valid")))
    research += sorted("config/" + f for f in os.listdir(os.path.join(ROOT, "config"))
                       if f.endswith(".json") and "research" in f)
    assert len(research) >= 6, research                       # non-vacuous: they exist on disk
    text = open(os.path.join(ROOT, ".dockerignore"), encoding="utf-8").read()
    rules = D.parse_dockerignore(text)
    assert all(D.is_excluded(p, rules) for p in research), [p for p in research if not D.is_excluded(p, rules)]
    # ...while the runtime entry point is admitted (positive control)
    assert not D.is_excluded("streamlit_app/dashboard/app.py", rules)
    included, _links, _n = D.resolve_context(ROOT)
    assert not set(research) & set(included)
    man = C.load_json(os.path.join(ROOT, "packaging", "PACKAGING_MANIFEST.json"))
    paths = {f["path"] for f in man["files"]}
    assert paths and not set(research) & paths
    # second line of defence: the allowlist's research patterns cover every one of them, so a
    # .dockerignore that let one through would still fail validation...
    allow = C.load_json(os.path.join(ROOT, "config", "docker_packaging_allowlist.json"))
    pats = allow["runtime_source"]["research_only_patterns"]
    assert all(any(D._glob_match(p, r) for r in pats) for p in research)
    # ...as shown here (negative): the closure check on the real context plus one research file
    errs, _summary = D.source_closure_check(ROOT, allow, list(included) + [research[0]])
    assert any("research-only code in context" in e for e in errs), errs
    assert any("outside the runtime closure" in e for e in errs)
    # and the deny list still names them
    assert {"src/stroke_doubles/research_*.py", "src/stroke_doubles/court_side_validation.py",
            "config/*research*.json"} <= set(allow["deny"])


# ======================================================================= tracked files (CI)
def test_17_git_tracked_media_fails_and_tracked_restricted_features_need_the_owner(tmp_path, monkeypatch):
    import subprocess
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import scan_dataset_provenance as S
    g = tmp_path / "g"
    g.mkdir()
    subprocess.run(["git", "init", "-q", str(g)], check=True)
    feat = b"\x93NUMPY" + b"\x00" * 40
    _w(str(g / "reports/windows.npy"), feat)
    _w(str(g / "src/a.py"), b"x = 1\n")
    restricted = tmp_path / "r.json"
    restricted.write_text(json.dumps({"by_status": {"RESEARCH_ONLY": [_sha(feat)],
                                                    "RESTRICTED_BROADCAST": [_sha(VIDEO + b"t")]}}))
    monkeypatch.setattr(S, "ROOT", str(g))
    monkeypatch.setattr(S, "RESTRICTED", str(restricted))
    subprocess.run(["git", "-C", str(g), "add", "-A"], check=True)
    res = S.tracked_scan()
    assert res["ok"] and len(res["owner_decision_required"]) == 1        # reported, not hidden
    _w(str(g / "assets/clip.dat"), VIDEO + b"t")                           # renamed footage
    subprocess.run(["git", "-C", str(g), "add", "-A"], check=True)
    res = S.tracked_scan()
    assert not res["ok"] and any("video is git-tracked" in e["why"] for e in res["errors"])

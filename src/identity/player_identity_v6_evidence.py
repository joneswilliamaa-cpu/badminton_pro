"""
V6 identity evidence: person-ReID / identity-embedding providers and jersey-text providers
(reports/PLAYER_IDENTITY_V6_ARCHITECTURE.md, brief sections 6-11).

Both are SUPPORTING evidence, never ground truth, and both degrade to UNAVAILABLE without ever
raising into the identity pipeline: a missing model, a failed load, a refused hash, a dead
Ollama server, an invalid or low-quality crop, an empty answer - each is a state, not a zero.

    ReID     PersonReIDProviderV6: available(), model_info(), health_check(),
             extract_embedding(crop), compare(a, b), batch_compare(q, G)
    Jersey   JerseyIdentityProvider: available(), model_info(), health_check(), detect(crop),
             recognize_name(crop), recognize_number(crop), confidence(read), quality(crop),
             evidence(reads) - the multi-read consensus
    Registry config/player_identity_reid.yaml, config/player_identity_jersey.yaml: a model is
             used for IDENTITY only when approved by the owner and its hashes match; a
             LICENCE_VERIFIED_NOT_APPROVED model may be used only with purpose "benchmark".
"""
from __future__ import annotations

import base64
import difflib
import hashlib
import json
import os
import re
import time
from collections import Counter
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
REID_REGISTRY = os.path.join(ROOT, "config", "player_identity_reid.yaml")
JERSEY_REGISTRY = os.path.join(ROOT, "config", "player_identity_jersey.yaml")
OCR_CACHE = os.path.join(ROOT, "outputs", "player_identity_benchmark", "jersey_ocr_cache")

MEASURED, MISSING, UNAVAILABLE, AMBIGUOUS, NOT_VALIDATED = (
    "MEASURED", "MISSING", "UNAVAILABLE", "AMBIGUOUS", "NOT_VALIDATED")
NOT_VISIBLE, NOT_DETECTED, LOW_QUALITY = "NOT_VISIBLE", "NOT_DETECTED", "LOW_QUALITY"
APPROVED, CANDIDATE = "APPROVED", "LICENCE_VERIFIED_NOT_APPROVED"
PURPOSES = ("identity", "benchmark")


def sha256_file(path: str) -> Optional[str]:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for block in iter(lambda: fh.read(1 << 20), b""):
                h.update(block)
        return h.hexdigest()
    except OSError:
        return None


def load_registry(path: str) -> dict:
    """The registry, or {"_error": why} - a missing or malformed registry never raises; every
    provider it should have described is then UNAVAILABLE with that reason."""
    try:
        import yaml
        with open(path, encoding="utf-8") as fh:
            d = yaml.safe_load(fh) or {}
        return d if isinstance(d, dict) else {"_error": "registry is not a mapping"}
    except Exception as exc:                                             # noqa: BLE001
        return {"_error": f"registry unreadable: {type(exc).__name__}: {exc}"[:200]}


def _entry(registry: dict, key: str, name: str) -> Optional[dict]:
    return next((e for e in registry.get(key) or [] if isinstance(e, dict)
                 and e.get("name") == name), None)


def usable(entry: dict, purpose: str) -> Tuple[bool, str]:
    """May this registry entry be loaded for `purpose`?"""
    st = ((entry or {}).get("approval") or {}).get("status")
    if purpose not in PURPOSES:
        return False, f"unknown purpose {purpose!r}"
    if st == APPROVED and (entry["approval"].get("approved_by") and
                           entry["approval"].get("approved_at")):
        return True, APPROVED
    if st == APPROVED:
        return False, "APPROVED without approved_by / approved_at is not an approval"
    if st == CANDIDATE and purpose == "benchmark":
        return True, CANDIDATE
    return False, f"approval status {st!r}: not usable for {purpose}"


def valid_crop(crop, min_h: int = 48, min_w: int = 16) -> Tuple[bool, str]:
    if crop is None:
        return False, "INVALID_CROP_NONE"
    a = np.asarray(crop)
    if a.ndim != 3 or a.shape[2] != 3:
        return False, "INVALID_CROP_SHAPE"
    if not np.isfinite(a.astype(np.float64)).all():
        return False, "INVALID_CROP_NONFINITE"
    if a.shape[0] < min_h or a.shape[1] < min_w:
        return False, "LOW_QUALITY_TOO_SMALL"
    if float(a.astype(np.float64).std()) < 2.0:
        return False, "LOW_QUALITY_FLAT"
    return True, "OK"


# ======================================================================= ReID
class PersonReIDProviderV6:
    """The V6 ReID interface. Subclasses implement `_embed_batch(list of BGR crops)`."""
    name = "none"

    def __init__(self, status: str = UNAVAILABLE, reason: Optional[str] = None,
                 info: Optional[dict] = None):
        self.status, self.reason, self.info = status, reason, dict(info or {})
        self.rejected = Counter()
        self.latency_s = 0.0
        self.calls = 0

    def available(self) -> bool:
        return self.status in (APPROVED, CANDIDATE)

    def model_info(self) -> dict:
        return dict(self.info, name=self.name, status=self.status, reason=self.reason,
                    is_reid_trained=bool(self.info.get("kind") == "PERSON_REID"))

    def health_check(self) -> dict:
        if not self.available():
            return {"ok": False, "status": self.status, "reason": self.reason}
        rng = np.random.default_rng(0)
        crop = rng.integers(0, 255, (256, 128, 3)).astype(np.uint8)
        t = time.perf_counter()
        e = self.extract_embedding(crop)
        return {"ok": e is not None, "status": self.status, "dim": None if e is None else
                int(e.shape[0]), "latency_s": round(time.perf_counter() - t, 4)}

    def extract_embedding(self, crop) -> Optional[np.ndarray]:
        return self.extract_batch([crop])[0]

    def extract_batch(self, crops: Sequence) -> List[Optional[np.ndarray]]:
        out: List[Optional[np.ndarray]] = [None] * len(crops)
        if not self.available():
            return out
        ok_ix = []
        for i, c in enumerate(crops):
            good, why = valid_crop(c)
            if good:
                ok_ix.append(i)
            else:
                self.rejected[why] += 1
        if not ok_ix:
            return out
        t = time.perf_counter()
        try:
            embs = self._embed_batch([crops[i] for i in ok_ix])
        except Exception as exc:                                         # noqa: BLE001
            self.rejected["INFERENCE_FAILED"] += len(ok_ix)
            self.reason = f"inference failed: {type(exc).__name__}: {exc}"[:200]
            return out
        finally:
            self.latency_s += time.perf_counter() - t
            self.calls += 1
        for i, e in zip(ok_ix, embs):
            if e is None:
                continue
            e = np.asarray(e, np.float64)
            n = float(np.linalg.norm(e))
            if np.isfinite(e).all() and n > 1e-9:
                out[i] = e / n
        return out

    def _embed_batch(self, crops: List) -> List[Optional[np.ndarray]]:
        return [None] * len(crops)

    @staticmethod
    def compare(a, b) -> Optional[float]:
        """Cosine mapped to [0, 1]; None when either side is missing."""
        if a is None or b is None:
            return None
        a, b = np.asarray(a, np.float64), np.asarray(b, np.float64)
        na, nb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
        if na < 1e-9 or nb < 1e-9:
            return None
        return float(np.clip((float(np.dot(a, b)) / (na * nb) + 1.0) / 2.0, 0.0, 1.0))

    def batch_compare(self, query, gallery: Sequence) -> List[Optional[float]]:
        return [self.compare(query, g) for g in gallery]


class DisabledReIDV6(PersonReIDProviderV6):
    name = "none"

    def __init__(self, reason: str = "ReID disabled (v6.reid.enabled false)"):
        super().__init__(UNAVAILABLE, reason)


class DetectorBackboneEmbedding(PersonReIDProviderV6):
    """The DINOv2 encoder of the project's own RF-DETR person detector, mean-pooled. A
    GENERAL appearance embedding (no identity training) - a candidate for the benchmark."""
    name = "person_detector_dinov2_backbone"
    MEAN = np.array([0.485, 0.456, 0.406])
    STD = np.array([0.229, 0.224, 0.225])

    def __init__(self, entry: dict, status: str):
        super().__init__(status, None, {k: entry.get(k) for k in (
            "kind", "architecture", "source", "training_data", "checkpoint", "sha256",
            "license", "license_compatibility", "input_size", "embedding_dim", "device")})
        path = entry.get("checkpoint") or ""
        path = path if os.path.isabs(path) else os.path.join(ROOT, path)
        if not os.path.exists(path):
            self.status, self.reason = UNAVAILABLE, f"checkpoint not found: {path}"
            return
        if sha256_file(path) != entry.get("sha256"):
            self.status, self.reason = UNAVAILABLE, "checkpoint sha256 does not match the registry"
            return
        try:
            import torch
            from rfdetr import RFDETRMedium
            m = RFDETRMedium(pretrain_weights=path, resolution=768, num_queries=30,
                             num_classes=1, trust_checkpoint=True)
            self.encoder = m.model.model.backbone[0].encoder.eval()
            self.device = next(self.encoder.parameters()).device
            self.torch = torch
            self.h, self.w = [int(v) for v in (entry.get("input_size") or (256, 128))]
            self.info["device"] = str(self.device)
        except Exception as exc:                                         # noqa: BLE001
            self.status = UNAVAILABLE
            self.reason = f"model loading failure: {type(exc).__name__}: {exc}"[:200]

    def _embed_batch(self, crops: List) -> List[Optional[np.ndarray]]:
        import cv2
        torch = self.torch
        xs = []
        for c in crops:
            rgb = cv2.cvtColor(cv2.resize(np.asarray(c, np.uint8), (self.w, self.h),
                                          interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
            xs.append(((rgb / 255.0 - self.MEAN) / self.STD).transpose(2, 0, 1))
        x = torch.tensor(np.stack(xs), dtype=torch.float32, device=self.device)
        with torch.inference_mode():
            feats = self.encoder(x)[-1]                               # B x 384 x h x w
            emb = feats.mean(dim=(2, 3)).float().cpu().numpy()
        return [e for e in emb]


def make_reid_v6(name: Optional[str], purpose: str = "identity",
                 registry_path: str = REID_REGISTRY) -> PersonReIDProviderV6:
    """Never raises; never downloads."""
    if not name or name == "none":
        return DisabledReIDV6()
    reg = load_registry(registry_path)
    if reg.get("_error"):
        return DisabledReIDV6(reg["_error"])
    entry = _entry(reg, "models", name)
    if entry is None:
        return DisabledReIDV6(f"{name!r} is not in {os.path.basename(registry_path)}")
    ok, status = usable(entry, purpose)
    if not ok:
        return DisabledReIDV6(f"{name!r}: {status}")
    if name == DetectorBackboneEmbedding.name:
        return DetectorBackboneEmbedding(entry, status)
    return DisabledReIDV6(f"{name!r}: no implementation for this registry entry")


# ======================================================================= jersey text
NAME_MIN_LEN = 3


# Shirt text that is never a person's name: national-team country names / codes and kit
# sponsors. Declared from the domain (badminton team kit prints the country and the maker),
# not fitted: a read that is ONLY one of these carries no name.
NON_NAME_WORDS = frozenset((
    "INDIA", "CHINA", "JAPAN", "KOREA", "MALAYSIA", "INDONESIA", "DENMARK", "THAILAND",
    "ENGLAND", "SCOTLAND", "TAIPEI", "CHINESETAIPEI", "SINGAPORE", "HONGKONG", "FRANCE",
    "GERMANY", "SPAIN", "CANADA", "USA", "NETHERLANDS", "VIETNAM", "PHILIPPINES",
    "IND", "CHN", "JPN", "KOR", "MAS", "INA", "DEN", "THA", "ENG", "TPE", "SGP", "HKG",
    "YONEX", "LINING", "VICTOR", "MIZUNO", "BWF", "TEAM"))
MIN_BLOCK = 4        # a common run shorter than this is not a partial read of a name


def normalize_name(s: Optional[str]) -> Optional[str]:
    if not s or not isinstance(s, str):
        return None
    t = re.sub(r"[^A-Z]", "", s.upper())
    if t in ("", "NULL", "NONE", "NA", "NAN") or t in NON_NAME_WORDS:
        return None
    return t if len(t) >= NAME_MIN_LEN else None


def normalize_number(s: Any) -> Optional[str]:
    if s is None:
        return None
    t = re.sub(r"[^0-9]", "", str(s))
    return t if 1 <= len(t) <= 3 else None


def name_similarity(a: Optional[str], b: Optional[str]) -> Optional[float]:
    """Fuzzy similarity of two normalised names: the larger of the sequence ratio and the
    longest common block over the shorter name (a partial read "KSWANATHAN" of
    "VISHWANATHAN", a run-on "LINDCHINA" of "LIND"). The block counts only from MIN_BLOCK
    letters: "IND" shared by "INDIA" and "LIND" is not a partial read."""
    if not a or not b:
        return None
    sm = difflib.SequenceMatcher(None, a, b)
    blk = sm.find_longest_match(0, len(a), 0, len(b)).size
    part = blk / max(1, min(len(a), len(b))) if blk >= MIN_BLOCK else 0.0
    return float(max(sm.ratio(), part))


class JerseyIdentityProvider:
    """The V6 jersey interface. Subclasses implement `_read(crop) -> dict`."""
    name = "none"

    def __init__(self, status: str = UNAVAILABLE, reason: Optional[str] = None,
                 info: Optional[dict] = None, cache_dir: Optional[str] = OCR_CACHE):
        self.status, self.reason, self.info = status, reason, dict(info or {})
        self.cache_dir = cache_dir
        self.stats = Counter()
        self.latency_s = 0.0

    def available(self) -> bool:
        return self.status in (APPROVED, CANDIDATE)

    def model_info(self) -> dict:
        return dict(self.info, name=self.name, status=self.status, reason=self.reason)

    def health_check(self) -> dict:
        return {"ok": self.available(), "status": self.status, "reason": self.reason}

    @staticmethod
    def quality(crop) -> dict:
        import cv2
        ok, why = valid_crop(crop, min_h=64, min_w=24)
        if not ok:
            return {"ok": False, "why": why}
        g = cv2.cvtColor(np.asarray(crop, np.uint8), cv2.COLOR_BGR2GRAY)
        return {"ok": True, "h": int(g.shape[0]), "w": int(g.shape[1]),
                "sharpness": round(float(cv2.Laplacian(g, cv2.CV_64F).var()), 1)}

    def _key(self, jpeg: bytes) -> str:
        return hashlib.sha256(jpeg + self.name.encode() + self._prompt_id().encode()).hexdigest()

    def _prompt_id(self) -> str:
        return ""

    def read_jpeg(self, jpeg: bytes) -> dict:
        """One crop (JPEG bytes) -> {"state", "name", "number", "confidence", "raw"}. Cached on
        disk by content hash; never raises."""
        if not self.available():
            return {"state": UNAVAILABLE, "name": None, "number": None, "confidence": None,
                    "raw": self.reason}
        key = self._key(jpeg)
        path = os.path.join(self.cache_dir, self.name, key[:2], key + ".json") \
            if self.cache_dir else None
        if path and os.path.exists(path):
            try:
                r = json.load(open(path, encoding="utf-8"))
                self.stats["cache_hits"] += 1
                return self._finish(r)
            except (OSError, ValueError):
                pass
        import cv2
        crop = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
        q = self.quality(crop)
        if not q["ok"]:
            r = {"state": LOW_QUALITY, "name": None, "number": None, "confidence": None,
                 "raw": q["why"]}
        else:
            t = time.perf_counter()
            try:
                r = self._read(crop)
            except Exception as exc:                                     # noqa: BLE001
                r = {"state": NOT_DETECTED, "name": None, "number": None, "confidence": None,
                     "raw": f"inference failed: {type(exc).__name__}: {exc}"[:200]}
            self.latency_s += time.perf_counter() - t
            self.stats["calls"] += 1
        if path:
            try:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                json.dump(r, open(path, "w", encoding="utf-8"))
            except OSError:
                pass
        return self._finish(r)

    def _finish(self, r: dict) -> dict:
        """The same normalisation for a fresh and a cached read (the cache keeps the raw
        answer, so a normalisation change applies to old reads too)."""
        r = dict(r)
        r["name"] = normalize_name(r.get("name"))
        r["number"] = normalize_number(r.get("number"))
        if r.get("state") == MEASURED and not r["name"] and not r["number"]:
            r["state"] = NOT_DETECTED
        self.stats[r["state"]] += 1
        return r

    def detect(self, crop) -> dict:
        import cv2
        ok, buf = cv2.imencode(".jpg", np.asarray(crop, np.uint8),
                               [cv2.IMWRITE_JPEG_QUALITY, 92])
        return self.read_jpeg(buf.tobytes()) if ok else {"state": LOW_QUALITY, "name": None,
                                                         "number": None, "confidence": None}

    def recognize_name(self, crop) -> Tuple[Optional[str], Optional[float]]:
        r = self.detect(crop)
        return r.get("name"), r.get("confidence")

    def recognize_number(self, crop) -> Tuple[Optional[str], Optional[float]]:
        r = self.detect(crop)
        return r.get("number"), r.get("confidence")

    @staticmethod
    def confidence(read: dict) -> Optional[float]:
        return read.get("confidence")

    def _read(self, crop) -> dict:
        return {"state": NOT_DETECTED, "name": None, "number": None, "confidence": None}

    @staticmethod
    def evidence(reads: List[dict], cfg: dict) -> dict:
        return jersey_consensus(reads, cfg)


class DisabledJersey(JerseyIdentityProvider):
    def __init__(self, reason: str = "jersey OCR disabled (v6.jersey.enabled false)"):
        super().__init__(UNAVAILABLE, reason, cache_dir=None)


class OllamaVLMJersey(JerseyIdentityProvider):
    """Qwen3-VL through a LOCAL Ollama server. The model must already be present (never
    pulled) and its blob digest must match the registry.

    The installed model is Qwen3-VL-8B-THINKING (Ollama renderer `qwen3-vl-thinking`): it
    ignores `think: false` and, on a hard crop, reasons past any token cap without answering
    (measured: 15 of 72 reads empty at 512 tokens, still empty at 2048). So the request is a raw
    prompt in the model's own chat format - `[img-0]` gives exactly the token count of the chat
    endpoint - with the reasoning block pre-filled EMPTY: the model answers directly (~20
    tokens). The template is valid only for that renderer, which health_check() verifies."""
    name = "qwen3_vl_8b_ollama"
    RENDERER = "qwen3-vl-thinking"
    TEMPLATE = ("<|im_start|>user\n[img-0]{prompt}<|im_end|>\n"
                "<|im_start|>assistant\n<think>\n\n</think>\n\n")
    PROMPT = ("This image is a crop of one badminton player from a TV broadcast. Is any name or "
              "number printed on the player's shirt readable? Reply with ONLY a JSON object: "
              '{"name": "<the printed name in capitals, or null>", "number": "<digits or '
              'null>", "readable": true or false}. Do not guess: if the text is not clearly '
              "readable use null.")

    def __init__(self, entry: dict, status: str, cache_dir: Optional[str] = OCR_CACHE,
                 timeout_s: float = 120.0, num_predict: int = 96):
        super().__init__(status, None, {k: entry.get(k) for k in (
            "kind", "model", "runtime", "url", "source", "model_blob_sha256", "license",
            "license_compatibility", "training_data", "device")}, cache_dir)
        self.url = (entry.get("url") or "http://127.0.0.1:11434").rstrip("/")
        self.model = "qwen3-vl:8b"
        self.timeout_s, self.num_predict = float(timeout_s), int(num_predict)
        hc = self.health_check()
        if not hc["ok"]:
            self.status, self.reason = UNAVAILABLE, hc["reason"]

    def _prompt_id(self) -> str:
        return hashlib.sha256((self.TEMPLATE + self.PROMPT + str(self.num_predict) +
                               "json").encode()).hexdigest()[:16]

    def health_check(self) -> dict:
        import urllib.request
        try:
            tags = json.loads(urllib.request.urlopen(self.url + "/api/tags", timeout=5).read())
        except Exception as exc:                                         # noqa: BLE001
            return {"ok": False, "reason": f"Ollama server not reachable: {type(exc).__name__}"}
        m = next((x for x in tags.get("models") or [] if x.get("name") == self.model), None)
        if m is None:
            return {"ok": False, "reason": f"{self.model} is not present (it is never pulled)"}
        want = (self.info.get("model_blob_sha256") or "").lower()
        manifest = os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")),
                                ".ollama", "models", "manifests", "registry.ollama.ai",
                                "library", "qwen3-vl", "8b")
        try:
            man = json.load(open(manifest, encoding="utf-8"))
            blob = next(l["digest"] for l in man["layers"] if l["mediaType"].endswith(".model"))
            conf = os.path.join(manifest.split(os.sep + "manifests" + os.sep)[0], "blobs",
                                man["config"]["digest"].replace(":", "-"))
            renderer = json.load(open(conf, encoding="utf-8")).get("renderer")
        except (OSError, ValueError, StopIteration, KeyError):
            return {"ok": False, "reason": "Ollama manifest unreadable: cannot verify the model"}
        if blob.split(":")[-1] != want:
            return {"ok": False, "reason": "model blob digest does not match the registry"}
        if renderer != self.RENDERER:
            return {"ok": False, "reason": f"renderer {renderer!r} is not {self.RENDERER!r}: "
                                           "the raw prompt template would be wrong"}
        return {"ok": True, "status": self.status, "model_digest": blob, "renderer": renderer}

    def _read(self, crop) -> dict:
        import cv2
        import urllib.request
        c = np.asarray(crop, np.uint8)
        if c.shape[0] < 256:
            f = 256.0 / c.shape[0]
            c = cv2.resize(c, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC)
        _, buf = cv2.imencode(".jpg", c, [cv2.IMWRITE_JPEG_QUALITY, 92])
        body = {"model": self.model, "raw": True, "stream": False, "format": "json",
                "prompt": self.TEMPLATE.format(prompt=self.PROMPT),
                "images": [base64.b64encode(buf.tobytes()).decode()],
                "options": {"temperature": 0, "num_predict": self.num_predict, "num_ctx": 4096,
                            "seed": 0}}
        req = urllib.request.Request(self.url + "/api/generate", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        r = json.loads(urllib.request.urlopen(req, timeout=self.timeout_s).read())
        content = (r.get("response") or "").strip()
        if not content or r.get("done_reason") == "length":
            # a truncated or empty answer is no read (NOT_DETECTED), never a guess
            return {"state": NOT_DETECTED, "name": None, "number": None, "confidence": None,
                    "raw": "TRUNCATED" if content else "EMPTY_RESPONSE"}
        m = re.search(r"\{.*\}", content, re.S)
        try:
            j = json.loads(m.group(0)) if m else {}
        except ValueError:
            j = {}
        readable = bool(j.get("readable"))
        name, number = j.get("name"), j.get("number")
        return {"state": MEASURED if readable else NOT_DETECTED, "name": name, "number": number,
                "confidence": None, "raw": content[:200]}


class EasyOCRJersey(JerseyIdentityProvider):
    name = "easyocr_en"

    def __init__(self, entry: dict, status: str, cache_dir: Optional[str] = OCR_CACHE):
        super().__init__(status, None, {k: entry.get(k) for k in (
            "kind", "model", "runtime", "source", "license", "license_compatibility",
            "weights_sha256", "device")}, cache_dir)
        d = os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")), ".EasyOCR",
                         "model")
        for f, h in (entry.get("weights_sha256") or {}).items():
            if sha256_file(os.path.join(d, f)) != h:
                self.status, self.reason = UNAVAILABLE, f"{f}: missing or sha256 mismatch"
                return
        try:
            import easyocr
            import torch
            self.reader = easyocr.Reader(["en"], gpu=torch.cuda.is_available(),
                                         model_storage_directory=d, download_enabled=False,
                                         verbose=False)
        except Exception as exc:                                         # noqa: BLE001
            self.status = UNAVAILABLE
            self.reason = f"model loading failure: {type(exc).__name__}: {exc}"[:200]

    def _read(self, crop) -> dict:
        import cv2
        c = np.asarray(crop, np.uint8)
        if c.shape[0] < 256:
            f = 256.0 / c.shape[0]
            c = cv2.resize(c, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC)
        res = self.reader.readtext(c, detail=1, paragraph=False)
        names = [(normalize_name(t), float(p)) for _, t, p in res if normalize_name(t)]
        nums = [(normalize_number(t), float(p)) for _, t, p in res
                if normalize_number(t) and not re.search(r"[A-Za-z]", t)]
        name = max(names, key=lambda x: x[1]) if names else (None, None)
        num = max(nums, key=lambda x: x[1]) if nums else (None, None)
        conf = max([x for x in (name[1], num[1]) if x is not None], default=None)
        return {"state": MEASURED if (name[0] or num[0]) else NOT_DETECTED, "name": name[0],
                "number": num[0], "confidence": conf, "raw": [t for _, t, _ in res][:8]}


def make_jersey(name: Optional[str], purpose: str = "identity",
                registry_path: str = JERSEY_REGISTRY, cache_dir: Optional[str] = "default"
                ) -> JerseyIdentityProvider:
    """Never raises; never downloads. The on-disk read cache (keyed by crop content) is the
    benchmark's: a production read (purpose "identity") is never written there."""
    if cache_dir == "default":
        cache_dir = OCR_CACHE if purpose == "benchmark" else None
    if not name or name == "none":
        return DisabledJersey()
    reg = load_registry(registry_path)
    if reg.get("_error"):
        return DisabledJersey(reg["_error"])
    entry = _entry(reg, "providers", name)
    if entry is None:
        return DisabledJersey(f"{name!r} is not in {os.path.basename(registry_path)}")
    ok, status = usable(entry, purpose)
    if not ok:
        return DisabledJersey(f"{name!r}: {status}")
    if name == OllamaVLMJersey.name:
        return OllamaVLMJersey(entry, status, cache_dir)
    if name == EasyOCRJersey.name:
        return EasyOCRJersey(entry, status, cache_dir)
    return DisabledJersey(f"{name!r}: no implementation for this registry entry")


# ======================================================================= consensus
def jersey_consensus(reads: List[dict], cfg: dict) -> dict:
    """
    Many reads of one chain -> one piece of evidence (brief section 11). Names are clustered by
    fuzzy similarity (>= cfg["cluster_similarity"]); the best cluster is the evidence when it has
    >= cfg["min_reads"] reads AND >= cfg["min_agreement"] of all name reads - else AMBIGUOUS. A
    weak contradicting read cannot flip a strong consensus. No crop: NOT_VISIBLE; crops but no
    text: NOT_DETECTED. Numbers: exact-match vote, same rule.
    """
    tried = [r for r in reads if r.get("state") not in (UNAVAILABLE,)]
    if not tried:
        return {"state": NOT_VISIBLE, "name": None, "number": None, "support": 0, "reads": 0}
    names = [r["name"] for r in tried if r.get("state") == MEASURED and r.get("name")]
    out: Dict[str, Any] = {"reads": len(tried), "name_reads": len(names)}
    clusters: List[List[str]] = []
    for n in names:
        for cl in clusters:
            if (name_similarity(n, cl[0]) or 0.0) >= float(cfg["cluster_similarity"]):
                cl.append(n)
                break
        else:
            clusters.append([n])
    if clusters:
        best = max(clusters, key=len)
        rep = max(Counter(best).items(), key=lambda kv: (kv[1], len(kv[0])))[0]
        support, agreement = len(best), len(best) / len(names)
        out.update(name=rep, support=support, agreement=round(agreement, 3),
                   alternatives=[cl[0] for cl in clusters if cl is not best])
        out["state"] = (MEASURED if support >= int(cfg["min_reads"]) and
                        agreement >= float(cfg["min_agreement"]) - 1e-9 else AMBIGUOUS)
    else:
        out.update(name=None, support=0,
                   state=NOT_DETECTED if all(r.get("state") != LOW_QUALITY for r in tried)
                   else LOW_QUALITY)
    nums = [r["number"] for r in tried if r.get("state") == MEASURED and r.get("number")]
    if nums:
        num, c = Counter(nums).most_common(1)[0]
        out["number"] = num if (c >= int(cfg["min_reads"]) and
                                c / len(nums) >= float(cfg["min_agreement"]) - 1e-9) else None
        out["number_state"] = MEASURED if out["number"] else AMBIGUOUS
    else:
        out["number"], out["number_state"] = None, (NOT_DETECTED if tried else NOT_VISIBLE)
    return out

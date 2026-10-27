"""
Restricted-video guard for test runs. Python imports this file automatically (`sitecustomize`)
in every process whose PYTHONPATH includes this folder - so a test runner and every child it
starts are covered. It does NOTHING unless RESTRICTED_VIDEO_GUARD is set:

    RESTRICTED_VIDEO_GUARD        "deny" (refuse and log) or "log" (log only)
    RESTRICTED_VIDEO_GUARD_ROOTS  folders whose video files are restricted (os.pathsep-separated):
                                  the repository and the external-dataset folder. Synthetic clips
                                  that tests write to the temp folder are outside them.
    RESTRICTED_VIDEO_GUARD_LOG    a JSON-lines log (one line per guarded process, one per event)

WHAT IS STOPPED, BEFORE ANY ACCESS (the audit event fires before the operation; a raising hook
aborts it - so in deny mode not one byte is read)
    open(...) / io.open / os.open of a restricted video, for any mode
    cv2.VideoCapture(path) and VideoCapture.open(path)        (decoders open files natively, out
    av.open(path) / av.container.open(path)                    of reach of the open audit event)
    a subprocess (or os.system / spawn / exec) naming a restricted video in its arguments
Directory listings and os.stat are not file reads and are not stopped.

PRIVACY: the log never holds a path or file name (dataset file names can name people) - only the
area (the first two folders under the root), the extension and a sha256 of the path.
"""
import os
import sys

_MODE = os.environ.get("RESTRICTED_VIDEO_GUARD", "")

if _MODE in ("deny", "log"):
    import builtins
    import hashlib
    import json
    import time

    _EXT = (".mp4", ".mov", ".avi", ".mkv", ".m4v", ".webm", ".mts", ".mpg", ".mpeg", ".wmv",
            ".flv", ".ts")
    _ROOTS = [os.path.normcase(os.path.abspath(r)) for r in
              os.environ.get("RESTRICTED_VIDEO_GUARD_ROOTS", "").split(os.pathsep) if r]
    _LOG = os.environ.get("RESTRICTED_VIDEO_GUARD_LOG")

    import tempfile
    _TEMP = os.path.normcase(os.path.abspath(tempfile.gettempdir()))
    _OUTSIDE = "OUTSIDE_ROOTS"

    def _root_of(path):
        try:
            p = os.path.normcase(os.path.abspath(os.fsdecode(path)))
        except Exception:                                                 # noqa: BLE001
            return None, None
        if not p.lower().endswith(_EXT):
            return None, None
        for r in _ROOTS:
            if p.startswith(r.rstrip(os.sep) + os.sep):
                return r, p
        # every OTHER video outside the temp folder is real footage too: stored analyses name
        # videos elsewhere on the machine (2026-10-25: two on the user's Desktop, read by the
        # served timeline through a baseline fixture). Only the temp folder - where tests write
        # their synthetic clips - is free.
        if not p.startswith(_TEMP.rstrip(os.sep) + os.sep):
            return _OUTSIDE, p
        return None, None

    def restricted(path):
        return _root_of(path)[0] is not None

    def _log(record):
        if not _LOG:
            return
        try:
            with open(_LOG, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, sort_keys=True) + "\n")
        except OSError:
            pass

    def _event(kind, path):
        root, p = _root_of(path)
        rel = (["outside_roots"] if root == _OUTSIDE else
               os.path.relpath(p, root).replace(os.sep, "/").split("/"))
        _log({"event": "RESTRICTED_VIDEO_ACCESS", "kind": kind, "mode": _MODE,
              "area": "/".join(rel[:2]) if len(rel) > 2 else rel[0],
              "ext": os.path.splitext(p)[1],
              "path_sha256": hashlib.sha256(p.encode("utf-8")).hexdigest(),
              "pid": os.getpid(), "script": os.path.basename(sys.argv[0]) if sys.argv else "",
              "time": time.time()})
        if _MODE == "deny":
            raise PermissionError("RESTRICTED_VIDEO_GUARD: %s of a restricted video was refused "
                                  "before access" % kind)

    def _tokens(obj):
        if isinstance(obj, (str, bytes, os.PathLike)):
            s = os.fsdecode(obj)
            yield s
            for part in s.replace('"', " ").replace("'", " ").split():
                yield part
        elif isinstance(obj, (list, tuple)):
            for x in obj:
                yield from _tokens(x)

    _CHILD_EVENTS = ("subprocess.Popen", "os.system", "os.posix_spawn", "os.spawn", "os.exec",
                     "os.startfile")

    def _hook(event, args):
        if event == "open":
            if args and isinstance(args[0], (str, bytes, os.PathLike)) and restricted(args[0]):
                _event("open", args[0])
        elif event in _CHILD_EVENTS:
            for t in _tokens(list(args[:2])):
                if restricted(t):
                    _event(event, t)

    sys.addaudithook(_hook)

    def _source(a, k):
        src = a[0] if a else k.get("filename")
        return src if isinstance(src, (str, bytes, os.PathLike)) else None

    def _patch_cv2(mod):
        cls = getattr(mod, "VideoCapture", None)
        if not isinstance(cls, type) or getattr(cls, "__module__", None) != "cv2" or \
                getattr(cls, "_restricted_video_guard", False):
            return                      # absent, already guarded, or a test's stand-in
        # patched IN PLACE, never subclassed: instances of a Python subclass of an OpenCV type
        # crash the process when freed (0xC0000005; the subclass gains a garbage-collector header
        # the native deallocator does not know about)
        init, opener = cls.__init__, cls.open

        def __init__(self, *a, **k):
            src = _source(a, k)
            if src is not None and restricted(src):
                _event("cv2.VideoCapture", src)
            init(self, *a, **k)

        def open(self, *a, **k):
            src = _source(a, k)
            if src is not None and restricted(src):
                _event("cv2.VideoCapture.open", src)
            return opener(self, *a, **k)
        cls.__init__, cls.open = __init__, open
        cls._restricted_video_guard = True

    def _guard_open(orig, kind):
        if getattr(orig, "_restricted_video_guard", False):
            return orig

        def opener(file, *a, **k):
            if isinstance(file, (str, bytes, os.PathLike)) and restricted(file):
                _event(kind, file)
            return orig(file, *a, **k)
        opener._restricted_video_guard = True
        return opener

    def _patch_av(mod):
        if hasattr(mod, "open"):
            mod.open = _guard_open(mod.open, "av.open")
        cont = getattr(mod, "container", None)
        if cont is not None and hasattr(cont, "open"):
            cont.open = _guard_open(cont.open, "av.container.open")

    _PATCHES = {"cv2": _patch_cv2, "av": _patch_av}
    _real_import = builtins.__import__

    def _import(name, globals=None, locals=None, fromlist=(), level=0):
        module = _real_import(name, globals, locals, fromlist, level)
        top = name.split(".")[0] if not level else None
        if top in _PATCHES and top in sys.modules:
            _PATCHES[top](sys.modules[top])
        return module

    builtins.__import__ = _import
    _log({"event": "GUARD_ACTIVE", "mode": _MODE, "pid": os.getpid(),
          "script": os.path.basename(sys.argv[0]) if sys.argv else "", "time": time.time()})

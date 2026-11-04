"""
The ONE frame timeline.

Every component in the unified pipeline receives `frame_index` and `timestamp_seconds`
from here as arguments. No component owns a counter, and no component reopens the video.
That is the whole point of this class: the two pipelines being merged had five
independent frame loops between them, and any drift between them is invisible in the
output but fatal to "which player hit the shuttle".

frame_index is the SOURCE video frame number - `start_sec * fps + offset` - not a counter
of frames this run happened to process. With `stride > 1` a strided run and a full run
therefore place identical detections on identical indices, which is what makes a strided
run comparable to a full one rather than merely faster.

It is also the last door before the models: a video the project's rights records do not clear is
refused here, before it is opened (streamlit_app/services/video_eligibility_service.py).
"""
from __future__ import annotations

import dataclasses
from typing import Iterator, Optional

import cv2
import numpy as np


@dataclasses.dataclass
class Frame:
    index: int          # SOURCE video frame number
    timestamp: float    # seconds into the source video
    image: np.ndarray   # BGR, source resolution


class VideoReader:
    def __init__(self, path: str, start_sec: float = 0.0, seconds: float = 0.0,
                 stride: int = 1):
        from streamlit_app.services import video_eligibility_service as VE
        VE.require(path)
        self.path = path
        self.cap = cv2.VideoCapture(path)
        if not self.cap.isOpened():
            raise SystemExit(f"cannot open {path}")
        self.fps = float(self.cap.get(cv2.CAP_PROP_FPS) or 30.0)
        self.width = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.height = int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        self.total_frames = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT))
        self.stride = max(1, int(stride))
        self.start_sec = float(start_sec)
        self.seconds = float(seconds)
        self._offset = int(self.start_sec * self.fps)
        if self._offset:
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, self._offset)
        self._want = (int(self.seconds * self.fps) if self.seconds > 0
                      else self.total_frames)
        self.frames_read = 0
        self.frames_yielded = 0

    @property
    def effective_fps(self) -> float:
        """Frame rate of the YIELDED stream. Motion models must use this, not self.fps."""
        return self.fps / self.stride

    def __iter__(self) -> Iterator[Frame]:
        read = 0
        while read < self._want:
            ok, img = self.cap.read()
            if not ok:
                break
            i = read
            read += 1
            self.frames_read = read
            if self.stride > 1 and (i % self.stride):
                continue
            idx = self._offset + i
            self.frames_yielded += 1
            yield Frame(index=idx, timestamp=idx / self.fps, image=img)

    def chunks(self, size: int):
        """Yield lists of Frame of at most `size`, preserving decode order."""
        buf = []
        for f in self:
            buf.append(f)
            if len(buf) >= size:
                yield buf
                buf = []
        if buf:
            yield buf

    def release(self):
        if self.cap is not None:
            self.cap.release()
            self.cap = None

    def meta(self) -> dict:
        return {"video": self.path, "fps": self.fps,
                "effective_fps": round(self.effective_fps, 4),
                "width": self.width, "height": self.height,
                "total_frames_in_video": self.total_frames,
                "start_sec": self.start_sec, "seconds": self.seconds,
                "stride": self.stride,
                "frames_decoded": self.frames_read,
                "frames_processed": self.frames_yielded}

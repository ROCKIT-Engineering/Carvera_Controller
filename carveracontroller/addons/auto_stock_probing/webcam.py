"""
Find webcams connected to this computer, connect to one and take photos.

Needs OpenCV, which is not an app dependency: ``pip install opencv-python-headless``.
It is imported on first use, so importing this module works without it.

    for info in find_webcams():
        print(info)

    with Webcam(index) as camera:  # an index from find_webcams()
        photo = camera.take_photo()  # RGB array, shape (height, width, 3)

All calls block, connecting for up to a few seconds. Keep them off the Kivy main thread.
"""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass

import numpy as np

# OpenCV cannot list cameras, so indices 0 to MAX_CAMERAS - 1 are tried in turn.
MAX_CAMERAS = 5
# The first frames after connecting are often dark while auto exposure settles.
WARMUP_FRAMES = 15
# Drivers queue a few frames; dropping them makes a photo show the current scene.
STALE_FRAMES = 4

logger = logging.getLogger(__name__)


class WebcamError(Exception):
    """OpenCV is missing, or the camera could not be opened or read."""


@dataclass(frozen=True)
class WebcamInfo:
    index: int
    width: int
    height: int


def _load_cv2():
    try:
        import cv2
    except ImportError as error:
        raise WebcamError("Webcam support needs OpenCV: pip install opencv-python-headless") from error
    return cv2


def find_webcams(max_cameras: int = MAX_CAMERAS) -> list[WebcamInfo]:
    """Return the webcams that deliver an image.

    Opens each camera briefly, so its light may flash. A camera in use by
    another program may be missing from the result.
    """
    # Raised here so a missing OpenCV is not mistaken for "no webcams".
    _load_cv2()
    found = []
    for index in range(max_cameras):
        try:
            with Webcam(index, warmup_frames=0) as camera:
                height, width = camera.take_photo().shape[:2]
        except WebcamError as error:
            logger.debug("No webcam at index %d: %s", index, error)
            continue
        found.append(WebcamInfo(index, width, height))
    return found


class Webcam:
    """One webcam. Use it as a context manager, or call connect() and disconnect()."""

    def __init__(self, index: int, resolution: tuple[int, int] | None = None, warmup_frames: int = WARMUP_FRAMES):
        """``resolution`` is a (width, height) request; the camera may pick another."""
        self.index = index
        self.resolution = resolution
        self.warmup_frames = warmup_frames
        self._capture = None

    @property
    def connected(self) -> bool:
        return self._capture is not None

    def connect(self) -> None:
        """Open the camera. Does nothing when already connected."""
        if self.connected:
            return
        cv2 = _load_cv2()
        # The default Windows backend can take many seconds to open a camera.
        backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
        capture = cv2.VideoCapture(self.index, backend)
        if not capture.isOpened():
            capture.release()
            raise WebcamError(f"Could not open webcam {self.index}")
        if self.resolution is not None:
            width, height = self.resolution
            capture.set(cv2.CAP_PROP_FRAME_WIDTH, width)
            capture.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        for _ in range(self.warmup_frames):
            capture.read()
        self._capture = capture

    def disconnect(self) -> None:
        if self._capture is not None:
            self._capture.release()
            self._capture = None

    def take_photo(self) -> np.ndarray:
        """Return the current image as an RGB uint8 array of shape (height, width, 3).

        OpenCV functions expect BGR; convert with ``photo[..., ::-1]``.
        """
        if self._capture is None:
            raise WebcamError(f"Webcam {self.index} is not connected")
        cv2 = _load_cv2()
        for _ in range(STALE_FRAMES):
            self._capture.grab()
        ok, frame = self._capture.read()
        if not ok or frame is None:
            raise WebcamError(f"Webcam {self.index} returned no image")
        return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

    def __enter__(self) -> Webcam:
        self.connect()
        return self

    def __exit__(self, *_exc) -> None:
        self.disconnect()

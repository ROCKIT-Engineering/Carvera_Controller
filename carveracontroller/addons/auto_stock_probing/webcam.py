"""
List the webcams connected to this computer, connect to one and take photos.

    index = find_webcam_index("Innomaker-U20CAM-1080p-S1")
    with Webcam(index) as camera:
        photo = camera.take_photo()  # RGB array, shape (height, width, 3)

An index only holds until cameras are plugged in or removed, so save the name.

Connecting blocks for up to a few seconds. Keep it off the Kivy main thread.
OpenCV is imported on first use, because Android and iOS builds do not include it.
"""

from __future__ import annotations

import sys
import time
from collections import Counter
from dataclasses import dataclass

import numpy as np

# The first frames after connecting are often dark while auto exposure settles.
WARMUP_FRAMES = 15
# Some virtual cameras deliver only about one frame per second.
WARMUP_SECONDS = 1.0
# Drivers queue a few frames; dropping them makes a photo show the current scene.
STALE_FRAMES = 4
# A new exposure takes a few frames to show. 8 was enough on an Innomaker U20CAM.
EXPOSURE_SETTLE_FRAMES = 8
# DirectShow values for CAP_PROP_AUTO_EXPOSURE.
_MANUAL_EXPOSURE = 0.25
_AUTO_EXPOSURE = 0.75


class WebcamError(Exception):
    """Webcams are not supported here, or the camera was not found, opened or read."""


@dataclass(frozen=True)
class WebcamInfo:
    index: int
    name: str


def _load_cv2():
    try:
        import cv2
    except ImportError as error:
        raise WebcamError("Webcam support needs the opencv-python-headless package") from error
    return cv2


def _backend(cv2) -> int:
    """Return the OpenCV backend. An index only means the same camera within one backend."""
    if sys.platform == "win32":
        return cv2.CAP_DSHOW  # the default one can take many seconds to open a camera
    if sys.platform == "darwin":
        return cv2.CAP_AVFOUNDATION
    return cv2.CAP_V4L2


def _enumerate_cameras():
    cv2 = _load_cv2()
    try:
        from cv2_enumerate_cameras import enumerate_cameras
    except ImportError as error:
        raise WebcamError("Webcam support needs the cv2-enumerate-cameras package") from error
    return enumerate_cameras(_backend(cv2))


def find_webcams() -> list[WebcamInfo]:
    """Return the connected webcams, virtual ones included, without opening them.

    Cameras that share a name get " #1", " #2" and so on added to it.
    """
    cameras = list(_enumerate_cameras())
    totals = Counter(camera.name for camera in cameras)
    seen: Counter[str] = Counter()
    found = []
    for camera in cameras:
        name = camera.name
        if totals[name] > 1:
            seen[name] += 1
            name = f"{name} #{seen[name]}"
        found.append(WebcamInfo(camera.index, name))
    return found


def find_webcam_index(name: str) -> int:
    """Return the current index of the webcam that find_webcams() lists under ``name``."""
    for camera in find_webcams():
        if camera.name == name:
            return camera.index
    raise WebcamError(f"Webcam '{name}' is not connected")


class Webcam:
    """One webcam. Use it as a context manager, or call connect() and disconnect()."""

    def __init__(self, index: int, resolution: tuple[int, int] | None = None, warmup_frames: int = WARMUP_FRAMES):
        """``resolution`` is a (width, height) request; the camera may pick another."""
        self.index = index
        self.resolution = resolution
        self.warmup_frames = warmup_frames
        self._capture = None
        self._exposure_set = False

    @property
    def connected(self) -> bool:
        return self._capture is not None

    def connect(self) -> None:
        """Open the camera. Does nothing when already connected."""
        if self.connected:
            return
        cv2 = _load_cv2()
        capture = cv2.VideoCapture(self.index, _backend(cv2))
        if not capture.isOpened():
            capture.release()
            raise WebcamError(f"Could not open webcam {self.index}")
        if self.resolution is not None:
            width, height = self.resolution
            capture.set(cv2.CAP_PROP_FRAME_WIDTH, width)
            capture.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        deadline = time.monotonic() + WARMUP_SECONDS
        for _ in range(self.warmup_frames):
            capture.read()
            if time.monotonic() > deadline:
                break
        self._capture = capture

    def disconnect(self) -> None:
        if self._capture is not None:
            if self._exposure_set:
                # The camera may keep a manual exposure, which would affect other programs.
                self._capture.set(_load_cv2().CAP_PROP_AUTO_EXPOSURE, _AUTO_EXPOSURE)
                self._exposure_set = False
            self._capture.release()
            self._capture = None

    def set_exposure(self, exposure: int) -> None:
        """Fix the exposure time at 2**exposure seconds, until disconnect().

        Windows only, because the other backends use different units.
        """
        if self._capture is None:
            raise WebcamError(f"Webcam {self.index} is not connected")
        if sys.platform != "win32":
            raise WebcamError("Setting the exposure is only supported on Windows")
        cv2 = _load_cv2()
        self._exposure_set = True
        self._capture.set(cv2.CAP_PROP_AUTO_EXPOSURE, _MANUAL_EXPOSURE)
        accepted = self._capture.set(cv2.CAP_PROP_EXPOSURE, exposure)
        if not accepted or self._capture.get(cv2.CAP_PROP_EXPOSURE) != exposure:
            raise WebcamError(f"Webcam {self.index} does not accept exposure {exposure}")
        for _ in range(EXPOSURE_SETTLE_FRAMES):
            self._capture.grab()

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

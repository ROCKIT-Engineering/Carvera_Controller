"""Tests for the automatic webcam exposure, with a simulated camera driver."""

import sys
from types import SimpleNamespace

import numpy as np
import pytest

from carveracontroller.addons.auto_stock_probing import selected_webcam, webcam
from carveracontroller.addons.auto_stock_probing.exposure import blown_out_share, lock_exposure
from carveracontroller.addons.auto_stock_probing.webcam import Webcam, WebcamError

EXPOSURE, AUTO = "exposure", "auto"


class FakeCapture:
    """Blows out ``shares[exposure]`` of the image. A change shows after ``delay`` frames."""

    def __init__(self, shares, delay=6, has_exposure=True):
        self.shares = shares
        self.delay = delay
        self.has_exposure = has_exposure
        self.props = {EXPOSURE: -6, AUTO: 0.75}
        self.visible = [-6] * delay
        self.released = False

    def set(self, prop, value):
        if not self.has_exposure:
            return False
        self.props[prop] = value
        return True

    def get(self, prop):
        return self.props[prop]

    def grab(self):
        self.visible = [*self.visible, self.props[EXPOSURE]][-self.delay :]
        return True

    def read(self):
        self.grab()
        frame = np.full((10, 100, 3), 100, np.uint8)
        frame[:, : round(100 * self.shares[self.visible[0]])] = 255
        return True, frame

    def release(self):
        self.released = True


@pytest.fixture
def camera(monkeypatch):
    cv2 = SimpleNamespace(
        CAP_PROP_EXPOSURE=EXPOSURE, CAP_PROP_AUTO_EXPOSURE=AUTO, COLOR_BGR2RGB=0, cvtColor=lambda frame, _code: frame
    )
    monkeypatch.setattr(webcam, "_load_cv2", lambda: cv2)
    monkeypatch.setattr(sys, "platform", "win32")

    def build(shares, **kwargs):
        camera = Webcam(0)
        camera._capture = FakeCapture(dict(zip(range(-5, -11, -1), shares)), **kwargs)
        return camera

    return build


@pytest.mark.parametrize(
    "shares,expected",
    [
        ((0.35, 0.15, 0.07, 0.04, 0.02, 0.01), -7),  # as measured on the machine bed
        ((0.20, 0.08, 0.03, 0.02, 0.01, 0.00), -6),
        ((0.00, 0.00, 0.00, 0.00, 0.00, 0.00), -5),
        ((0.60, 0.50, 0.40, 0.20, 0.05, 0.01), -9),
        ((0.90, 0.80, 0.70, 0.60, 0.50, 0.40), -10),
    ],
)
def test_brightest_usable_exposure_is_locked(camera, shares, expected):
    cam = camera(shares)
    capture = cam._capture

    assert lock_exposure(cam) == expected
    assert capture.props == {EXPOSURE: expected, AUTO: 0.25}
    assert blown_out_share(cam.take_photo()) == pytest.approx(capture.shares[expected])


def test_disconnect_returns_the_camera_to_auto_exposure(camera):
    cam = camera((0, 0, 0, 0, 0, 0))
    capture = cam._capture
    lock_exposure(cam)
    cam.disconnect()

    assert capture.props[AUTO] == 0.75
    assert capture.released


def test_exposure_is_refused_on_other_platforms(camera, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    with pytest.raises(WebcamError, match="only supported on Windows"):
        lock_exposure(camera((0, 0, 0, 0, 0, 0)))


def test_selected_camera_without_exposure_control_still_opens(camera, monkeypatch):
    cam = camera((0, 0, 0, 0, 0, 0), has_exposure=False)
    monkeypatch.setattr(selected_webcam, "Config", SimpleNamespace(getdefault=lambda *_args: "USB Cam"))
    monkeypatch.setattr(selected_webcam, "find_webcam_index", lambda _name: 0)
    monkeypatch.setattr(selected_webcam, "Webcam", lambda *_args: cam)

    assert selected_webcam.open_selected_webcam().connected

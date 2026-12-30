"""Tests for webcam lookup by name and the camera picker, with simulated cameras."""

from types import SimpleNamespace

import numpy as np
import pytest
from kivy.uix.image import Image

from carveracontroller.addons.auto_stock_probing import camera_picker, webcam
from carveracontroller.addons.auto_stock_probing.camera_picker import CameraPickerPopup
from carveracontroller.addons.auto_stock_probing.webcam import (
    WebcamError,
    WebcamInfo,
    find_webcam_index,
    find_webcams,
)


@pytest.fixture
def connected(monkeypatch):
    """Set the names of the connected cameras, in index order."""

    def connect(*names):
        cameras = [SimpleNamespace(index=index, name=name) for index, name in enumerate(names)]
        monkeypatch.setattr(webcam, "_enumerate_cameras", lambda: cameras)

    return connect


@pytest.fixture
def picker(monkeypatch):
    """A picker whose scan runs directly. "Busy" cannot be opened."""

    class FakeWebcam:
        def __init__(self, index):
            self.index = index

        def __enter__(self):
            if self.index == 1:
                raise WebcamError("busy")
            return self

        def __exit__(self, *_exc):
            pass

        def take_photo(self):
            return np.zeros((48, 64, 3), np.uint8)

    monkeypatch.setattr(camera_picker, "Webcam", FakeWebcam)
    monkeypatch.setattr(camera_picker.Clock, "schedule_once", lambda callback, _delay=0: callback(0))
    chosen = []
    popup = CameraPickerPopup(on_select=chosen.append, selected="USB Cam")
    popup.chosen = chosen
    return popup


def _photos(card):
    return [
        widget for widget in card.walk(restrict=True) if isinstance(widget, Image) and widget.texture.size == (64, 48)
    ]


def test_index_follows_the_name_when_the_order_changes(connected):
    connected("Laptop", "USB Cam")
    assert find_webcam_index("USB Cam") == 1
    connected("USB Cam", "Laptop")
    assert find_webcam_index("USB Cam") == 0


def test_missing_camera_is_an_error_instead_of_another_camera(connected):
    connected("Laptop")
    with pytest.raises(WebcamError, match="USB Cam"):
        find_webcam_index("USB Cam")


def test_cameras_sharing_a_name_are_numbered(connected):
    connected("USB Cam", "Laptop", "USB Cam")
    assert find_webcams() == [WebcamInfo(0, "USB Cam #1"), WebcamInfo(1, "Laptop"), WebcamInfo(2, "USB Cam #2")]


def test_picker_shows_every_camera_even_when_one_fails(connected, picker):
    connected("Laptop", "Busy", "USB Cam")
    picker._run_scan(picker._scan)

    assert list(picker.cards) == ["Laptop", "Busy", "USB Cam"]
    assert [len(_photos(card)) for card in picker.cards.values()] == [1, 0, 1]


def test_tapping_a_card_reports_its_name(connected, picker):
    connected("Laptop", "Busy", "USB Cam")
    picker._run_scan(picker._scan)
    picker.cards["USB Cam"].dispatch("on_release")

    assert picker.chosen == ["USB Cam"]


def test_outdated_scan_is_dropped(connected, picker):
    connected("Laptop")
    picker._run_scan(picker._scan - 1)

    assert picker.cards == {}


def test_missing_package_is_shown_in_the_picker(monkeypatch, picker):
    def fail():
        raise WebcamError("needs a package")

    monkeypatch.setattr(webcam, "_enumerate_cameras", fail)
    picker._run_scan(picker._scan)

    assert picker._status.text == "needs a package"

"""Tests for opening the webcam that was selected in the settings."""

from types import SimpleNamespace

import pytest
from kivy.config import ConfigParser

from carveracontroller.addons.auto_stock_probing import selected_webcam, webcam
from carveracontroller.addons.auto_stock_probing.selected_webcam import open_selected_webcam
from carveracontroller.addons.auto_stock_probing.webcam import WebcamError


@pytest.fixture
def opened(monkeypatch):
    """Two connected cameras; returns the indices that were opened."""
    cameras = [SimpleNamespace(index=0, name="Laptop"), SimpleNamespace(index=1, name="USB Cam")]
    monkeypatch.setattr(webcam, "_enumerate_cameras", lambda: cameras)
    indices = []
    monkeypatch.setattr(webcam.Webcam, "connect", lambda self: indices.append(self.index))
    monkeypatch.setattr(selected_webcam, "lock_exposure", lambda _camera: None)
    return indices


@pytest.fixture
def select(monkeypatch):
    config = ConfigParser()
    monkeypatch.setattr(selected_webcam, "Config", config)

    def select(name):
        config.add_section("carvera")
        config.set("carvera", "auto_stock_camera_name", name)

    return select


def test_opens_the_selected_camera(opened, select):
    select("USB Cam")
    assert open_selected_webcam().index == 1
    assert opened == [1]


def test_nothing_is_opened_before_a_camera_is_selected(opened, select):
    with pytest.raises(WebcamError, match="No camera is selected"):
        open_selected_webcam()
    select("")
    with pytest.raises(WebcamError, match="No camera is selected"):
        open_selected_webcam()
    assert opened == []


def test_no_other_camera_replaces_a_missing_one(opened, select):
    select("Unplugged Cam")
    with pytest.raises(WebcamError, match="Unplugged Cam"):
        open_selected_webcam()
    assert opened == []

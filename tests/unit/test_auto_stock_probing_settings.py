"""Tests for the auto stock probing page in the settings panel."""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from kivy.config import ConfigParser

from carveracontroller.config_store import config_write_one
from carveracontroller.main import MachineSession

KEY = "auto_stock_camera_index"


@pytest.fixture
def config(tmp_path, monkeypatch):
    config = ConfigParser()
    config.read(str(tmp_path / "config.ini"))
    config.add_section("carvera")
    monkeypatch.setattr("carveracontroller.main.Config", config)
    monkeypatch.setattr("carveracontroller.main.kivy_platform", "win")
    return config


def _load():
    panel = MagicMock()
    MachineSession.load_auto_stock_probing_config(SimpleNamespace(config_popup=SimpleNamespace(settings_panel=panel)))
    return panel.add_json_panel


def test_camera_index_is_unset_by_default(config):
    add_json_panel = _load()

    assert config.get("carvera", KEY) == "-1"
    assert [setting["key"] for setting in json.loads(add_json_panel.call_args.kwargs["data"])] == [KEY]


def test_saved_camera_index_survives_a_restart(config, monkeypatch):
    _load()
    assert config_write_one("carvera", KEY, "2", config=config)

    restarted = ConfigParser()
    restarted.read(config.filename)
    monkeypatch.setattr("carveracontroller.main.Config", restarted)
    _load()

    assert restarted.get("carvera", KEY) == "2"


@pytest.mark.parametrize("platform", ["android", "ios"])
def test_page_is_hidden_on_mobile(config, monkeypatch, platform):
    monkeypatch.setattr("carveracontroller.main.kivy_platform", platform)

    _load().assert_not_called()

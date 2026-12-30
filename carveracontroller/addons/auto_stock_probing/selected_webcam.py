"""Open the webcam that was selected on the settings screen."""

from __future__ import annotations

from kivy.config import Config

from carveracontroller.addons.auto_stock_probing.webcam import Webcam, WebcamError, find_webcam_index


def open_selected_webcam(resolution: tuple[int, int] | None = None) -> Webcam:
    """Connect to the webcam selected in the settings and return it.

        with open_selected_webcam() as camera:
            photo = camera.take_photo()

    Raises WebcamError when none is selected or the selected one is not connected.
    Blocks while connecting, so keep it off the Kivy main thread.
    """
    name = Config.getdefault("carvera", "auto_stock_camera_name", "")
    if not name:
        raise WebcamError("No camera is selected in the auto stock probing settings")
    camera = Webcam(find_webcam_index(name), resolution)
    camera.connect()
    return camera

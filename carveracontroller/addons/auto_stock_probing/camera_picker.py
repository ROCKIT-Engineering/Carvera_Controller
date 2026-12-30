"""Settings row and popup for choosing a webcam from a photo taken by each one."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

from kivy.clock import Clock
from kivy.graphics import Color, Rectangle
from kivy.graphics.texture import Texture
from kivy.metrics import dp
from kivy.uix.anchorlayout import AnchorLayout
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.gridlayout import GridLayout
from kivy.uix.image import Image
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView
from kivy.uix.settings import SettingItem

from carveracontroller.addons.auto_stock_probing.webcam import Webcam, WebcamError, find_webcams
from carveracontroller.translation import tr
from carveracontroller.ui.theme import get_theme

logger = logging.getLogger(__name__)

# Only one scan may use the cameras; a refresh waits until the previous scan has let go.
_scan_lock = threading.Lock()


def _photo_texture(photo) -> Texture:
    height, width = photo.shape[:2]
    texture = Texture.create(size=(width, height), colorfmt="rgb")
    texture.flip_vertical()
    texture.blit_buffer(photo.tobytes(), colorfmt="rgb", bufferfmt="ubyte")
    return texture


def _wrapped_label(**kwargs) -> Label:
    label = Label(halign="center", valign="middle", **kwargs)
    label.bind(size=label.setter("text_size"))
    return label


class CameraCard(ButtonBehavior, BoxLayout):
    """Photo and name of one camera. Can be chosen before its photo has arrived."""

    def __init__(self, name: str, selected: bool, **kwargs):
        super().__init__(orientation="vertical", padding=dp(8), spacing=dp(6), **kwargs)
        theme = get_theme()
        with self.canvas.before:
            Color(*(theme.accent if selected else theme.control))
            self._background = Rectangle()
        self.bind(pos=self._sync_background, size=self._sync_background)
        self._photo_area = AnchorLayout()
        self.add_widget(self._photo_area)
        self.show_message(tr._("Taking photo..."))
        self.add_widget(_wrapped_label(text=name, size_hint_y=None, height=dp(40), color=theme.text))

    def _sync_background(self, *_args) -> None:
        self._background.pos = self.pos
        self._background.size = self.size

    def show_message(self, text: str) -> None:
        self._photo_area.clear_widgets()
        self._photo_area.add_widget(_wrapped_label(text=text, color=get_theme().text))

    def show_photo(self, photo) -> None:
        self._photo_area.clear_widgets()
        self._photo_area.add_widget(Image(texture=_photo_texture(photo), fit_mode="contain"))


class CameraPickerPopup(Popup):
    """Takes a photo with every connected webcam and reports the name of the chosen one."""

    def __init__(self, on_select: Callable[[str], None], selected: str = "", **kwargs):
        kwargs.setdefault("title", tr._("Select camera"))
        kwargs.setdefault("size_hint", (0.9, 0.9))
        kwargs.setdefault("auto_dismiss", False)
        super().__init__(**kwargs)
        self._on_select = on_select
        self._selected = selected
        self._scan = 0  # number of the current scan; results of older ones are dropped
        self.cards: dict[str, CameraCard] = {}

        self._status = _wrapped_label(size_hint_y=None, height=dp(40), color=get_theme().text)
        self._grid = GridLayout(cols=2, spacing=dp(10), size_hint_y=None, row_default_height=dp(240))
        self._grid.bind(minimum_height=self._grid.setter("height"))
        scroll = ScrollView()
        scroll.add_widget(self._grid)

        cancel_btn = Button(text=tr._("Cancel"))
        cancel_btn.bind(on_release=lambda *_: self.dismiss())
        refresh_btn = Button(text=tr._("Refresh"))
        refresh_btn.bind(on_release=lambda *_: self.refresh())
        buttons = BoxLayout(size_hint_y=None, height=dp(44), spacing=dp(10))
        buttons.add_widget(cancel_btn)
        buttons.add_widget(refresh_btn)

        root = BoxLayout(orientation="vertical", spacing=dp(8), padding=dp(10))
        root.add_widget(self._status)
        root.add_widget(scroll)
        root.add_widget(buttons)
        self.content = root

    def on_open(self) -> None:
        self.refresh()

    def on_dismiss(self) -> None:
        self._scan += 1

    def refresh(self) -> None:
        self._scan += 1
        self.cards = {}
        self._grid.clear_widgets()
        self._status.text = tr._("Looking for cameras...")
        threading.Thread(target=self._run_scan, args=(self._scan,), daemon=True).start()

    def _run_scan(self, scan: int) -> None:
        """Worker thread. Cameras go one at a time, as several can exceed the USB bandwidth."""
        with _scan_lock:
            if scan != self._scan:
                return
            try:
                cameras = find_webcams()
            except Exception as error:
                logger.exception("Could not list the webcams")
                self._post(scan, self._show_error, str(error))
                return
            self._post(scan, self._show_cameras, [camera.name for camera in cameras])
            for camera in cameras:
                if scan != self._scan:
                    return
                try:
                    with Webcam(camera.index) as webcam:
                        photo = webcam.take_photo()
                except WebcamError as error:
                    logger.warning(f"No photo from {camera.name}: {error}")
                    photo = None
                except Exception:
                    logger.exception(f"No photo from {camera.name}")
                    photo = None
                self._post(scan, self._show_result, camera.name, photo)

    def _post(self, scan: int, show: Callable, *args) -> None:
        """Run ``show`` on the Kivy thread, unless the scan is outdated by then."""
        Clock.schedule_once(lambda _dt: show(*args) if scan == self._scan else None, 0)

    def _show_error(self, message: str) -> None:
        self._status.text = message

    def _show_cameras(self, names: list[str]) -> None:
        self._status.text = tr._("Tap the camera that sees the machine.") if names else tr._("No cameras found.")
        for name in names:
            card = CameraCard(name, selected=name == self._selected)
            card.bind(on_release=lambda _card, chosen=name: self._choose(chosen))
            self.cards[name] = card
            self._grid.add_widget(card)

    def _show_result(self, name: str, photo) -> None:
        if photo is None:
            self.cards[name].show_message(tr._("No image. The camera may be in use by another program."))
        else:
            self.cards[name].show_photo(photo)

    def _choose(self, name: str) -> None:
        self._on_select(name)
        self.dismiss()


class SettingCamera(SettingItem):
    """Shows the saved camera name and opens the picker. The value is the name, or "" when not set."""

    def __init__(self, **kwargs):
        self._name_label = _wrapped_label(color=get_theme().text)
        super().__init__(**kwargs)
        self._show_name(self.value)
        button = Button(text=tr._("Select camera"), size_hint=(None, None), size=(dp(130), dp(40)))
        button.bind(on_release=self._open_picker)
        button_area = AnchorLayout(size_hint_x=None, width=dp(130))
        button_area.add_widget(button)
        row = BoxLayout(spacing=dp(10))
        row.add_widget(self._name_label)
        row.add_widget(button_area)
        self.add_widget(row)

    def _show_name(self, value) -> None:
        self._name_label.text = value or tr._("Not set")

    def _open_picker(self, *_args) -> None:
        CameraPickerPopup(on_select=self._select, selected=self.value).open()

    def _select(self, name: str) -> None:
        self.value = name

    def on_value(self, instance, value) -> None:
        super().on_value(instance, value)
        self._show_name(value)

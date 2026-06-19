"""Screen capture and input control for the macOS host.

This module translates the abstract actions Claude's computer-use tool emits
(left_click, type, scroll, ...) into real mouse/keyboard events on the Mac,
and handles the coordinate scaling between the screenshot Claude sees and the
machine's logical screen coordinates.
"""

from __future__ import annotations

import base64
import io
import subprocess
import tempfile
import time
from dataclasses import dataclass
from typing import Any

import pyautogui
from PIL import Image

# Move the mouse to a screen corner to abort instantly.
pyautogui.FAILSAFE = True
# Small delay after each pyautogui call keeps the UI in sync.
pyautogui.PAUSE = 0.1

# Claude works best when the screenshot is no larger than ~WXGA. Larger images
# hurt click accuracy and cost more tokens, so we downscale to fit this box.
MAX_WIDTH = 1280
MAX_HEIGHT = 800

# Maps xdotool-style key names (what the tool emits) to pyautogui key names.
KEY_MAP = {
    "return": "enter",
    "enter": "enter",
    "escape": "esc",
    "esc": "esc",
    "ctrl": "ctrl",
    "control": "ctrl",
    "alt": "option",
    "option": "option",
    "meta": "command",
    "super": "command",
    "cmd": "command",
    "command": "command",
    "win": "command",
    "shift": "shift",
    "tab": "tab",
    "space": "space",
    "backspace": "backspace",
    "delete": "delete",
    "page_down": "pagedown",
    "pagedown": "pagedown",
    "page_up": "pageup",
    "pageup": "pageup",
    "up": "up",
    "down": "down",
    "left": "left",
    "right": "right",
    "home": "home",
    "end": "end",
}


@dataclass
class ActionResult:
    """Outcome of an action; either text or an image (base64 PNG) goes back to Claude."""

    text: str | None = None
    image_b64: str | None = None
    is_error: bool = False


def _translate_key(token: str) -> str:
    return KEY_MAP.get(token.strip().lower(), token.strip().lower())


def _parse_combo(text: str) -> list[str]:
    """Turn 'ctrl+s' or 'cmd+shift+t' into ['ctrl', 's'] (pyautogui names)."""
    return [_translate_key(part) for part in text.split("+") if part]


class Computer:
    def __init__(self) -> None:
        self.logical_w, self.logical_h = pyautogui.size()
        ratio = min(MAX_WIDTH / self.logical_w, MAX_HEIGHT / self.logical_h, 1.0)
        self.target_w = round(self.logical_w * ratio)
        self.target_h = round(self.logical_h * ratio)
        self._last_full: Image.Image | None = None

    # -- coordinate scaling -------------------------------------------------
    def _to_logical(self, coordinate: list[int]) -> tuple[int, int]:
        x, y = coordinate
        lx = round(x / self.target_w * self.logical_w)
        ly = round(y / self.target_h * self.logical_h)
        return lx, ly

    # -- screenshots --------------------------------------------------------
    def _grab_full(self) -> Image.Image:
        """Capture the main display using macOS `screencapture` (reliable, retina-aware)."""
        with tempfile.NamedTemporaryFile(suffix=".png", delete=True) as tmp:
            subprocess.run(["screencapture", "-x", "-t", "png", tmp.name], check=True)
            img = Image.open(tmp.name).convert("RGB")
            img.load()
        self._last_full = img
        return img

    def screenshot(self) -> str:
        """Return a base64 PNG of the display, downscaled to the target size."""
        img = self._grab_full()
        resized = img.resize((self.target_w, self.target_h), Image.LANCZOS)
        return self._encode(resized)

    @staticmethod
    def _encode(img: Image.Image) -> str:
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode("ascii")

    # -- action dispatch ----------------------------------------------------
    def execute(self, action: str, params: dict[str, Any]) -> ActionResult:
        try:
            handler = getattr(self, f"_do_{action}", None)
            if handler is None:
                return ActionResult(text=f"Unsupported action: {action}", is_error=True)
            return handler(params)
        except pyautogui.FailSafeException:
            return ActionResult(text="Aborted by user fail-safe (mouse in corner).", is_error=True)
        except Exception as exc:  # noqa: BLE001 - surface any failure back to the model
            return ActionResult(text=f"Action {action!r} failed: {exc}", is_error=True)

    def _with_modifiers(self, params: dict[str, Any], fn) -> None:
        """Hold any modifier keys named in params['text'] while running fn()."""
        mods = _parse_combo(params["text"]) if params.get("text") else []
        for m in mods:
            pyautogui.keyDown(m)
        try:
            fn()
        finally:
            for m in reversed(mods):
                pyautogui.keyUp(m)

    # -- individual actions -------------------------------------------------
    def _do_screenshot(self, params: dict[str, Any]) -> ActionResult:
        return ActionResult(image_b64=self.screenshot())

    def _do_cursor_position(self, params: dict[str, Any]) -> ActionResult:
        x, y = pyautogui.position()
        # Report back in the coordinate space Claude understands.
        tx = round(x / self.logical_w * self.target_w)
        ty = round(y / self.logical_h * self.target_h)
        return ActionResult(text=f"cursor at ({tx}, {ty})")

    def _do_mouse_move(self, params: dict[str, Any]) -> ActionResult:
        pyautogui.moveTo(*self._to_logical(params["coordinate"]))
        return ActionResult(image_b64=self.screenshot())

    def _click(self, params: dict[str, Any], button: str, clicks: int) -> ActionResult:
        if params.get("coordinate"):
            pyautogui.moveTo(*self._to_logical(params["coordinate"]))
        self._with_modifiers(params, lambda: pyautogui.click(button=button, clicks=clicks))
        return ActionResult(image_b64=self.screenshot())

    def _do_left_click(self, params): return self._click(params, "left", 1)
    def _do_right_click(self, params): return self._click(params, "right", 1)
    def _do_middle_click(self, params): return self._click(params, "middle", 1)
    def _do_double_click(self, params): return self._click(params, "left", 2)
    def _do_triple_click(self, params): return self._click(params, "left", 3)

    def _do_left_click_drag(self, params: dict[str, Any]) -> ActionResult:
        if params.get("start_coordinate"):
            pyautogui.moveTo(*self._to_logical(params["start_coordinate"]))
        dest = self._to_logical(params["coordinate"])
        self._with_modifiers(params, lambda: pyautogui.dragTo(*dest, duration=0.4, button="left"))
        return ActionResult(image_b64=self.screenshot())

    def _do_type(self, params: dict[str, Any]) -> ActionResult:
        pyautogui.write(params["text"], interval=0.01)
        return ActionResult(image_b64=self.screenshot())

    def _do_key(self, params: dict[str, Any]) -> ActionResult:
        pyautogui.hotkey(*_parse_combo(params["text"]))
        return ActionResult(image_b64=self.screenshot())

    def _do_hold_key(self, params: dict[str, Any]) -> ActionResult:
        keys = _parse_combo(params["text"])
        duration = float(params.get("duration", 1.0))
        for k in keys:
            pyautogui.keyDown(k)
        time.sleep(duration)
        for k in reversed(keys):
            pyautogui.keyUp(k)
        return ActionResult(image_b64=self.screenshot())

    def _do_scroll(self, params: dict[str, Any]) -> ActionResult:
        if params.get("coordinate"):
            pyautogui.moveTo(*self._to_logical(params["coordinate"]))
        direction = params.get("scroll_direction", "down")
        amount = int(params.get("scroll_amount", 3)) * 100  # scale "clicks" to pixels
        def do_scroll():
            if direction in ("up", "down"):
                pyautogui.scroll(amount if direction == "up" else -amount)
            else:
                pyautogui.hscroll(amount if direction == "right" else -amount)
        self._with_modifiers(params, do_scroll)
        return ActionResult(image_b64=self.screenshot())

    def _do_wait(self, params: dict[str, Any]) -> ActionResult:
        time.sleep(float(params.get("duration", 1.0)))
        return ActionResult(image_b64=self.screenshot())

    def _do_zoom(self, params: dict[str, Any]) -> ActionResult:
        region = params["region"]  # [x1, y1, x2, y2] in target/screenshot space
        full = self._last_full or self._grab_full()
        sx = full.width / self.target_w
        sy = full.height / self.target_h
        x1, y1, x2, y2 = region
        box = (round(x1 * sx), round(y1 * sy), round(x2 * sx), round(y2 * sy))
        crop = full.crop(box)
        return ActionResult(image_b64=self._encode(crop))

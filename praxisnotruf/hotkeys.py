"""F1+F10: Windows-Hotkey-Registrierung mit Polling als Rückfallebene."""
from __future__ import annotations

import os
from typing import Callable

DEFAULT_HOTKEY = "f1+f10"
VK = {"f1": 0x70, "f10": 0x79}


class HotkeyMonitor:
    def __init__(self, callback: Callable[[], None], combo: str = DEFAULT_HOTKEY):
        self.callback = callback
        self.combo = combo
        self.registered = False
        self._was_down = False
        self._user32 = None
        if os.name == "nt":
            import ctypes

            self._user32 = ctypes.windll.user32
            try:
                # MOD_NOREPEAT | F1 as modifier is not valid; register F10 with F1 checked by poll if needed.
                # Zwei-Tasten-Kombination: Registrierung von F10, F1 muss zusätzlich gedrückt sein.
                if self._user32.RegisterHotKey(None, 1, 0x4000, VK["f10"]):
                    self.registered = True
            except Exception:
                self.registered = False

    def poll(self) -> None:
        if os.name != "nt" or self._user32 is None:
            return
        f1 = bool(self._user32.GetAsyncKeyState(VK["f1"]) & 0x8000)
        f10 = bool(self._user32.GetAsyncKeyState(VK["f10"]) & 0x8000)
        down = f1 and f10
        if down and not self._was_down:
            self.callback()
        self._was_down = down

    def close(self) -> None:
        if self.registered and self._user32 is not None:
            try:
                self._user32.UnregisterHotKey(None, 1)
            except Exception:
                pass
            self.registered = False

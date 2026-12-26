"""F1+F10: Windows-Registrierung, sonst Tastaturabfrage."""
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
        self._x11 = None
        self._display = None
        self._f1_code = 0
        self._f10_code = 0
        if os.name == "nt":
            import ctypes

            self._user32 = ctypes.windll.user32
            try:
                if self._user32.RegisterHotKey(None, 1, 0x4000, VK["f10"]):
                    self.registered = True
            except Exception:
                self.registered = False
        else:
            self._open_x11()

    def _open_x11(self) -> None:
        try:
            import ctypes
            import ctypes.util

            lib = ctypes.util.find_library("X11")
            if not lib:
                return
            x11 = ctypes.cdll.LoadLibrary(lib)
            x11.XOpenDisplay.restype = ctypes.c_void_p
            display = x11.XOpenDisplay(None)
            if not display:
                return
            x11.XStringToKeysym.restype = ctypes.c_ulong
            x11.XKeysymToKeycode.restype = ctypes.c_ubyte
            f1 = x11.XKeysymToKeycode(display, x11.XStringToKeysym(b"F1"))
            f10 = x11.XKeysymToKeycode(display, x11.XStringToKeysym(b"F10"))
            if not f1 or not f10:
                x11.XCloseDisplay(display)
                return
            self._x11 = x11
            self._display = display
            self._f1_code = int(f1)
            self._f10_code = int(f10)
            self.registered = True
        except Exception:
            self._x11 = None
            self._display = None

    def poll(self) -> None:
        down = False
        if os.name == "nt" and self._user32 is not None:
            f1 = bool(self._user32.GetAsyncKeyState(VK["f1"]) & 0x8000)
            f10 = bool(self._user32.GetAsyncKeyState(VK["f10"]) & 0x8000)
            down = f1 and f10
        elif self._x11 is not None and self._display is not None:
            down = self._x11_down(self._f1_code) and self._x11_down(self._f10_code)
        if down and not self._was_down:
            self.callback()
        self._was_down = down

    def _x11_down(self, keycode: int) -> bool:
        import ctypes

        keymap = (ctypes.c_char * 32)()
        self._x11.XQueryKeymap(self._display, keymap)
        return bool(keymap[keycode // 8] & (1 << (keycode % 8)))

    def close(self) -> None:
        if os.name == "nt" and self.registered and self._user32 is not None:
            try:
                self._user32.UnregisterHotKey(None, 1)
            except Exception:
                pass
        if self._x11 is not None and self._display is not None:
            try:
                self._x11.XCloseDisplay(self._display)
            except Exception:
                pass
        self.registered = False
        self._display = None

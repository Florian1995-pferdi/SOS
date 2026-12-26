"""Konfigurierbare Alarm-Tastenkombination, auch bei minimiertem Fenster."""
from __future__ import annotations

import os
import struct
import threading
from typing import Callable

DEFAULT_HOTKEY = "F1+F10"

VK = {
    "ctrl": 0x11,
    "alt": 0x12,
    "shift": 0x10,
    **{f"f{n}": 0x6F + n for n in range(1, 13)},
    **{chr(ord("a") + n): 0x41 + n for n in range(26)},
    **{str(n): 0x30 + n for n in range(10)},
}

KEYSYM = {
    "ctrl": ("Control_L", "Control_R"),
    "alt": ("Alt_L", "Alt_R"),
    "shift": ("Shift_L", "Shift_R"),
    **{f"f{n}": (f"F{n}",) for n in range(1, 13)},
    **{chr(ord("a") + n): (chr(ord("a") + n),) for n in range(26)},
    **{str(n): (str(n),) for n in range(10)},
}

# Linux input-event codes, damit die Kombination auch unter Wayland im Hintergrund ankommt.
EVDEV = {
    "ctrl": (29, 97),
    "alt": (56, 100),
    "shift": (42, 54),
    "f1": (59,),
    "f2": (60,),
    "f3": (61,),
    "f4": (62,),
    "f5": (63,),
    "f6": (64,),
    "f7": (65,),
    "f8": (66,),
    "f9": (67,),
    "f10": (68,),
    "f11": (87,),
    "f12": (88,),
    **{str(n): (1 + n if n else 11,) for n in range(10)},
    "q": (16,), "w": (17,), "e": (18,), "r": (19,), "t": (20,), "y": (21,), "u": (22,), "i": (23,), "o": (24,), "p": (25,),
    "a": (30,), "s": (31,), "d": (32,), "f": (33,), "g": (34,), "h": (35,), "j": (36,), "k": (37,), "l": (38,),
    "z": (44,), "x": (45,), "c": (46,), "v": (47,), "b": (48,), "n": (49,), "m": (50,),
}

LABEL = {"ctrl": "Strg", "alt": "Alt", "shift": "Umschalt"}


def parse_hotkey(value: str | None) -> list[str]:
    raw = (value or DEFAULT_HOTKEY).replace(" ", "")
    parts = [part.strip().lower() for part in raw.split("+") if part.strip()]
    aliases = {"control": "ctrl", "strg": "ctrl", "umschalt": "shift"}
    cleaned: list[str] = []
    for part in parts:
        part = aliases.get(part, part)
        if part not in VK:
            raise ValueError("Unbekannte Taste: " + part)
        if part not in cleaned:
            cleaned.append(part)
    if len(cleaned) < 2:
        raise ValueError("Mindestens zwei Tasten nötig")
    return cleaned


def normalize_hotkey(value: str | None) -> str:
    parts = parse_hotkey(value or DEFAULT_HOTKEY)
    shown = []
    for part in parts:
        if part in LABEL:
            shown.append(LABEL[part])
        elif part.startswith("f") and part[1:].isdigit():
            shown.append(part.upper())
        else:
            shown.append(part.upper())
    return "+".join(shown)


class HotkeyMonitor:
    def __init__(self, callback: Callable[[], None], combo: str = DEFAULT_HOTKEY):
        self.callback = callback
        self.combo = DEFAULT_HOTKEY
        self.keys = parse_hotkey(DEFAULT_HOTKEY)
        self.registered = False
        self._was_down = False
        self._user32 = None
        self._x11 = None
        self._display = None
        self._codes: dict[str, tuple[int, ...]] = {}
        self._evdev_fds: list[int] = []
        self._evdev_down: set[int] = set()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        if os.name == "nt":
            import ctypes

            self._user32 = ctypes.windll.user32
        else:
            self._open_x11()
            self._open_evdev()
        self.set_combo(combo)
        self._thread = threading.Thread(target=self._loop, name="hotkey", daemon=True)
        self._thread.start()

    def set_combo(self, combo: str) -> str:
        keys = parse_hotkey(combo)
        with self._lock:
            self.keys = keys
            self.combo = normalize_hotkey(combo)
            self._was_down = False
            if os.name != "nt":
                self._map_x11_keys()
            self.registered = bool(self._user32 or self._x11 or self._evdev_fds)
        return self.combo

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
            self._x11 = x11
            self._display = display
        except Exception:
            self._x11 = None
            self._display = None

    def _map_x11_keys(self) -> None:
        self._codes = {}
        if self._x11 is None or self._display is None:
            return
        codes: dict[str, tuple[int, ...]] = {}
        for key in self.keys:
            found = []
            for name in KEYSYM[key]:
                code = int(self._x11.XKeysymToKeycode(self._display, self._x11.XStringToKeysym(name.encode("ascii"))))
                if code:
                    found.append(code)
            if not found:
                self._codes = {}
                return
            codes[key] = tuple(found)
        self._codes = codes

    def _open_evdev(self) -> None:
        folder = "/dev/input"
        if not os.path.isdir(folder):
            return
        for name in sorted(os.listdir(folder)):
            if not name.startswith("event"):
                continue
            path = os.path.join(folder, name)
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            except OSError:
                continue
            self._evdev_fds.append(fd)

    def _loop(self) -> None:
        while not self._stop.wait(0.04):
            try:
                self.poll()
            except Exception:
                self._stop.wait(0.2)

    def poll(self) -> None:
        down = self._combo_down()
        fire = False
        with self._lock:
            if down and not self._was_down:
                fire = True
            self._was_down = down
        if fire:
            self.callback()

    def _combo_down(self) -> bool:
        with self._lock:
            keys = list(self.keys)
            codes = dict(self._codes)
        if os.name == "nt" and self._user32 is not None:
            return all(bool(self._user32.GetAsyncKeyState(VK[key]) & 0x8000) for key in keys)
        self._drain_evdev()
        x11_ok = bool(self._x11 and self._display and codes and len(codes) == len(keys))
        evdev_ok = bool(self._evdev_fds)
        if x11_ok and all(any(self._x11_down(code) for code in codes[key]) for key in keys):
            return True
        if evdev_ok and all(any(code in self._evdev_down for code in EVDEV[key]) for key in keys):
            return True
        return False

    def _drain_evdev(self) -> None:
        if not self._evdev_fds:
            return
        # struct input_event on 64-bit Linux: timeval (16) + type, code, value
        event_size = struct.calcsize("llHHi")
        for fd in list(self._evdev_fds):
            while True:
                try:
                    data = os.read(fd, event_size)
                except BlockingIOError:
                    break
                except OSError:
                    break
                if len(data) < event_size:
                    break
                _sec, _usec, etype, code, value = struct.unpack("llHHi", data)
                if etype != 1:
                    continue
                if value:
                    self._evdev_down.add(code)
                else:
                    self._evdev_down.discard(code)

    def _x11_down(self, keycode: int) -> bool:
        import ctypes

        keymap = (ctypes.c_char * 32)()
        self._x11.XQueryKeymap(self._display, keymap)
        return bool(keymap[keycode // 8] & (1 << (keycode % 8)))

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1)
        for fd in self._evdev_fds:
            try:
                os.close(fd)
            except OSError:
                pass
        self._evdev_fds = []
        if self._x11 is not None and self._display is not None:
            try:
                self._x11.XCloseDisplay(self._display)
            except Exception:
                pass
        self.registered = False
        self._display = None

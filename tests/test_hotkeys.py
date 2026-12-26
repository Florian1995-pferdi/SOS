"""Alarm-Tastenkombination."""
from __future__ import annotations

import unittest

from praxisnotruf.client_net import default_settings, load_settings
from praxisnotruf.hotkeys import DEFAULT_HOTKEY, normalize_hotkey, parse_hotkey


class HotkeyParseTests(unittest.TestCase):
    def test_default_is_f1_f10(self):
        self.assertEqual(DEFAULT_HOTKEY, "F1+F10")
        self.assertEqual(parse_hotkey(None), ["f1", "f10"])
        self.assertEqual(normalize_hotkey("f1 + f10"), "F1+F10")
        self.assertEqual(default_settings()["hotkey"], "F1+F10")

    def test_german_modifier_and_reject_single_key(self):
        self.assertEqual(normalize_hotkey("Strg+F12"), "Strg+F12")
        self.assertEqual(parse_hotkey("ctrl+f12"), ["ctrl", "f12"])
        with self.assertRaises(ValueError):
            parse_hotkey("F1")
        with self.assertRaises(ValueError):
            parse_hotkey("F1+Unbekannt")

    def test_saved_settings_keep_default_hotkey(self):
        from pathlib import Path
        import tempfile

        path = Path(tempfile.mkdtemp()) / "client_settings.json"
        loaded = load_settings(path)
        self.assertEqual(loaded["hotkey"], "F1+F10")

"""Eigene WAV-Töne, unabhängig vom Windows-Soundschema."""
from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

RATE = 22050


def _frames(samples: list[float]) -> bytes:
    out = bytearray()
    for sample in samples:
        value = max(-1.0, min(1.0, sample))
        out.extend(struct.pack("<h", int(value * 30000)))
    return bytes(out)


def tone(freqs: list[tuple[float, float]], volume: float = 0.45) -> bytes:
    samples: list[float] = []
    for freq, duration in freqs:
        count = int(RATE * duration)
        for i in range(count):
            env = 1.0
            attack = int(RATE * 0.01)
            release = int(RATE * 0.03)
            if i < attack:
                env = i / max(1, attack)
            elif i > count - release:
                env = max(0.0, (count - i) / max(1, release))
            samples.append(volume * env * math.sin(2 * math.pi * freq * (i / RATE)))
        samples.extend([0.0] * int(RATE * 0.03))
    return _frames(samples)


def write_wav(path: Path, pcm: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "w") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(RATE)
        handle.writeframes(pcm)


def ensure_tones(folder: Path) -> dict[str, Path]:
    folder = Path(folder)
    specs = {
        "alarm": [(880.0, 0.18), (1174.0, 0.22)],
        "fault": [(220.0, 0.35)],
        "fail": [(196.0, 0.2), (196.0, 0.2), (147.0, 0.35)],
        "ack": [(523.0, 0.12), (659.0, 0.16)],
    }
    paths = {}
    for name, freqs in specs.items():
        path = folder / f"{name}.wav"
        if not path.exists():
            write_wav(path, tone(freqs))
        paths[name] = path
    return paths


class TonePlayer:
    def __init__(self, folder: Path):
        self.paths = ensure_tones(folder)
        self._winsound = None
        try:
            import winsound  # type: ignore

            self._winsound = winsound
        except ImportError:
            self._winsound = None

    def play(self, name: str, loop: bool = False) -> None:
        path = self.paths.get(name)
        if path is None:
            return
        if self._winsound is not None:
            flags = self._winsound.SND_FILENAME | self._winsound.SND_ASYNC
            if loop:
                flags |= self._winsound.SND_LOOP
            try:
                self._winsound.PlaySound(str(path), flags)
                return
            except RuntimeError:
                pass
        try:
            import subprocess
            import sys

            if sys.platform.startswith("linux"):
                subprocess.Popen(["aplay", "-q", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass

    def stop(self) -> None:
        if self._winsound is not None:
            try:
                self._winsound.PlaySound(None, self._winsound.SND_PURGE)
            except RuntimeError:
                pass

    def audio_ready(self) -> bool:
        return all(path.exists() and path.stat().st_size > 44 for path in self.paths.values())

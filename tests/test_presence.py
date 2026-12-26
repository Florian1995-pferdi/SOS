import os
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path

from tests.helpers import ServiceFixture


def roster_presence(snapshot, room):
    return next(item["presence"] for item in snapshot["roster"] if item["room"] == room)


class PresenceTests(unittest.TestCase):
    def setUp(self):
        self.fx = ServiceFixture(stale_after=0.4, missing_after=0.9)

    def tearDown(self):
        self.fx.cleanup()

    def test_unpaired_required_room_blocks_bereit(self):
        snap = self.fx.service.snapshot()
        self.assertEqual(roster_presence(snap, "Empfang"), "UNPAIRED")
        self.assertEqual(roster_presence(snap, "Behandlung 1"), "UNPAIRED")
        self.assertEqual(roster_presence(snap, "Labor"), "OPTIONAL_OFF")
        self.assertEqual(snap["system_state"], "GESTÖRT")
        self.fx.pair("Empfang")
        self.fx.pair("Behandlung 1")
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            snap = self.fx.service.snapshot()
            if snap["system_state"] == "BEREIT":
                break
            time.sleep(0.05)
        self.assertEqual(self.fx.service.snapshot()["system_state"], "BEREIT")
        self.assertEqual(roster_presence(self.fx.service.snapshot(), "Labor"), "OPTIONAL_OFF")

    def test_optional_room_does_not_block_bereit(self):
        self.fx.pair("Empfang")
        self.fx.pair("Behandlung 1")
        self.fx.pair("Labor")
        labor = next(p for p in self.fx.peers if p.room == "Labor")
        labor.close()
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            snap = self.fx.service.snapshot()
            if roster_presence(snap, "Labor") == "OPTIONAL_OFF":
                break
            time.sleep(0.05)
        snap = self.fx.service.snapshot()
        self.assertEqual(roster_presence(snap, "Labor"), "OPTIONAL_OFF")
        self.assertEqual(snap["system_state"], "BEREIT")

    def test_stale_then_missing_without_dashboard(self):
        empfang = self.fx.pair("Empfang")
        behandlung = self.fx.pair("Behandlung 1")
        empfang.heartbeat()
        behandlung.heartbeat()
        # Keine Statusseite abfragen: der Wächter läuft unabhängig.
        time.sleep(0.55)
        snap = self.fx.service.snapshot()
        self.assertEqual(roster_presence(snap, "Empfang"), "STALE")
        self.assertEqual(snap["system_state"], "GESTÖRT")
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            snap = self.fx.service.snapshot()
            if roster_presence(snap, "Empfang") == "MISSING":
                break
            time.sleep(0.05)
        snap = self.fx.service.snapshot()
        self.assertEqual(roster_presence(snap, "Empfang"), "MISSING")
        self.assertEqual(snap["system_state"], "GESTÖRT")
        deadline = time.monotonic() + 1
        events = []
        while time.monotonic() < deadline:
            events = list(self.fx.service.data["events"])
            if any("Empfang" in item["detail"] and "MISSING" in item["detail"] for item in events):
                break
            time.sleep(0.05)
        self.assertTrue(any("Empfang" in item["detail"] and "MISSING" in item["detail"] for item in events))

    def test_single_missed_heartbeat_does_not_leave_present_immediately(self):
        self.fx.pair("Empfang")
        self.fx.pair("Behandlung 1")
        time.sleep(0.15)
        snap = self.fx.service.snapshot()
        self.assertEqual(roster_presence(snap, "Empfang"), "PRESENT")
        self.assertEqual(snap["system_state"], "BEREIT")

    def test_hard_killed_client_becomes_missing_after_timeout(self):
        empfang = self.fx.pair("Empfang")
        behandlung = self.fx.pair("Behandlung 1")
        behandlung.close()
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            if roster_presence(self.fx.service.snapshot(), "Behandlung 1") == "MISSING":
                break
            time.sleep(0.05)
        ready = Path(self.fx.folder) / "ready"
        proc = subprocess.Popen(
            [
                sys.executable,
                str(Path(__file__).with_name("hold_client.py")),
                "127.0.0.1",
                str(self.fx.port),
                behandlung.client_id,
                behandlung.token,
                "Behandlung 1",
                str(ready),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline and not ready.exists():
                time.sleep(0.05)
            self.assertTrue(ready.exists(), "Halte-Client nicht bereit")
            # zweite Instanz der alten Sitzung ist weg; der Kindprozess hält den Platz
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                if roster_presence(self.fx.service.snapshot(), "Behandlung 1") == "PRESENT":
                    break
                time.sleep(0.05)
            self.assertEqual(roster_presence(self.fx.service.snapshot(), "Behandlung 1"), "PRESENT")
            os.kill(proc.pid, signal.SIGKILL)
            proc.wait(timeout=2)
            deadline = time.monotonic() + 2.5
            while time.monotonic() < deadline:
                if roster_presence(self.fx.service.snapshot(), "Behandlung 1") == "MISSING":
                    break
                time.sleep(0.05)
            snap = self.fx.service.snapshot()
            self.assertEqual(roster_presence(snap, "Behandlung 1"), "MISSING")
            self.assertEqual(snap["system_state"], "GESTÖRT")
            self.assertEqual(roster_presence(snap, "Empfang"), "PRESENT")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=2)
            empfang.heartbeat()

    def test_restart_starts_required_rooms_as_missing_not_bereit(self):
        self.fx.pair("Empfang")
        self.fx.pair("Behandlung 1")
        self.fx.stop()
        self.fx.start()
        snap = self.fx.service.snapshot()
        self.assertEqual(roster_presence(snap, "Empfang"), "MISSING")
        self.assertEqual(roster_presence(snap, "Behandlung 1"), "MISSING")
        self.assertEqual(snap["system_state"], "GESTÖRT")

    def test_audio_not_ready_marks_gestoert(self):
        empfang = self.fx.pair("Empfang")
        behandlung = self.fx.pair("Behandlung 1")
        behandlung.heartbeat(audio_ready=False)
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            if self.fx.service.snapshot()["system_state"] == "GESTÖRT":
                break
            time.sleep(0.05)
        self.assertEqual(self.fx.service.snapshot()["system_state"], "GESTÖRT")
        empfang.heartbeat()


if __name__ == "__main__":
    unittest.main()

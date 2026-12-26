import queue
import tempfile
import time
import unittest
from pathlib import Path

from praxisnotruf.audio import ensure_tones
from praxisnotruf.client_net import ClientNetwork, default_settings
from praxisnotruf.client_state import ClientMachine
from tests.helpers import ServiceFixture


class ClientStateTests(unittest.TestCase):
    def test_machine_path(self):
        machine = ClientMachine()
        self.assertEqual(machine.state, "UNCONFIGURED")
        machine.configure(True, "Behandlung 1")
        self.assertEqual(machine.state, "CONNECTING")
        machine.welcome({"client_id": "abc", "room": "Behandlung 1", "role": "arbeitsplatz"})
        machine.apply_state({
            "revision": 1,
            "system_state": "BEREIT",
            "roster": [{"room": "Behandlung 1", "presence": "PRESENT", "required": True, "client_id": "abc"}],
            "active": [],
            "required_present": 1,
            "required_total": 1,
        })
        self.assertEqual(machine.state, "READY")
        machine.apply_state({
            "revision": 2,
            "system_state": "GESTÖRT",
            "roster": [{"room": "Empfang", "presence": "MISSING", "required": True}],
            "active": [],
            "required_present": 0,
            "required_total": 1,
        })
        self.assertEqual(machine.state, "DEGRADED")
        self.assertTrue(machine.begin_send("alarm", "req-1"))
        self.assertEqual(machine.state, "SEND_UNCONFIRMED")
        machine.apply_state({
            "revision": 3,
            "system_state": "ALARM",
            "roster": [],
            "active": [{"id": "req-1", "room": "Behandlung 1", "source_id": "abc"}],
            "required_present": 0,
            "required_total": 1,
        })
        self.assertEqual(machine.state, "ALARM")
        self.assertFalse(machine.apply_state({"revision": 1, "system_state": "BEREIT", "active": []}))
        machine.disconnect()
        self.assertEqual(machine.state, "ALARM")
        self.assertTrue(machine.stale_view)

    def test_unconfirmed_send_and_reception_ack_rule(self):
        machine = ClientMachine()
        machine.configure(True, "Empfang")
        machine.welcome({"client_id": "emp", "room": "Empfang", "role": "empfang"})
        machine.apply_state({
            "revision": 1,
            "system_state": "ALARM",
            "roster": [
                {"room": "Behandlung 1", "presence": "PRESENT", "client_id": "src"},
                {"room": "Empfang", "presence": "PRESENT", "client_id": "emp"},
            ],
            "active": [{"id": "a1", "source_id": "src", "room": "Behandlung 1"}],
            "required_present": 2,
            "required_total": 2,
        })
        self.assertFalse(machine.can_ack("a1"))
        machine.apply_state({
            "revision": 2,
            "system_state": "ALARM",
            "roster": [
                {"room": "Behandlung 1", "presence": "MISSING", "client_id": "src"},
                {"room": "Empfang", "presence": "PRESENT", "client_id": "emp"},
            ],
            "active": [{"id": "a1", "source_id": "src", "room": "Behandlung 1"}],
            "required_present": 1,
            "required_total": 2,
        })
        self.assertTrue(machine.can_ack("a1"))
        machine.disconnect()
        machine.pending_kind = "alarm"
        machine.pending_request = "x"
        machine.disconnect()
        self.assertEqual(machine.state, "SEND_UNCONFIRMED")

    def test_tones_are_wav(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = ensure_tones(Path(folder))
            self.assertTrue(paths["alarm"].exists())
            self.assertGreater(paths["alarm"].stat().st_size, 44)

    def test_client_network_pairs_alarms_and_delivers(self):
        fx = ServiceFixture()
        try:
            empfang = fx.pair("Empfang")
            code = fx.pair_code("Behandlung 1")
            events = queue.Queue()
            machine = ClientMachine()
            cfg = default_settings()
            cfg.update(server_host="127.0.0.1", server_port=fx.port, http_port=fx.http_port, room="Behandlung 1", pairing_code=code, tls=False)
            worker = ClientNetwork(cfg, events, machine)
            worker.start()
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline and machine.state not in ("READY", "DEGRADED", "ALARM"):
                time.sleep(0.05)
            self.assertIn(machine.state, ("READY", "DEGRADED"))
            req = worker.request("alarm")
            self.assertIsNotNone(req)
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline and req not in machine.active:
                time.sleep(0.05)
            self.assertIn(req, machine.active)
            worker.delivered(req)
            empfang.wire.send({"type": "delivered", "alarm_id": req})
            deadline = time.monotonic() + 4
            seen = 0
            while time.monotonic() < deadline:
                snap = fx.service.snapshot()
                if snap["active"]:
                    seen = snap["active"][0]["seen_count"]
                    if seen >= 1:
                        break
                time.sleep(0.05)
            self.assertGreaterEqual(seen, 1)
            worker.stop.set()
            worker.change.set()
            worker.join(timeout=3)
        finally:
            fx.cleanup()


if __name__ == "__main__":
    unittest.main()

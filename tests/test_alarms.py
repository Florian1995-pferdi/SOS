import json
import time
import unittest

from praxisnotruf.config import load_config
from praxisnotruf.server import Runtime
from praxisnotruf.service import StorageError
from tests.helpers import ServiceFixture


class AlarmTests(unittest.TestCase):
    def setUp(self):
        self.fx = ServiceFixture()
        self.empfang = self.fx.pair("Empfang")
        self.raum = self.fx.pair("Behandlung 1")

    def tearDown(self):
        self.fx.cleanup()

    def test_alarm_persist_broadcast_confirm_is_not_ack(self):
        self.raum.heartbeat()
        self.empfang.heartbeat()
        aid = self.raum.request("alarm")
        result = self.raum.result(aid)
        self.assertTrue(result["ok"])
        self.assertIn("gespeichert", result["message"])
        self.raum.state(lambda m: any(a["id"] == aid for a in m["active"]) and m["system_state"] == "ALARM")
        self.empfang.state(lambda m: any(a["id"] == aid for a in m["active"]))
        stored = json.loads((self.fx.data_dir / "state.json").read_text(encoding="utf-8"))
        self.assertIn(aid, stored["active"])
        self.raum.heartbeat()
        self.empfang.heartbeat()
        cid = self.empfang.request("confirm", aid)
        self.assertTrue(self.empfang.result(cid)["ok"])
        self.raum.state(lambda m: m["active"] and m["active"][0]["confirmations"])
        self.assertEqual(len(self.fx.service.snapshot()["active"]), 1)
        again = self.empfang.request("confirm", aid)
        self.assertTrue(self.empfang.result(again)["ok"])
        self.assertEqual(len(self.fx.service.snapshot()["active"][0]["confirmations"]), 1)
        self.raum.heartbeat()
        self.empfang.heartbeat()
        bad = self.empfang.request("ack", aid)
        rejected = self.empfang.result(bad)
        self.assertFalse(rejected["ok"])
        self.assertEqual(len(self.fx.service.snapshot()["active"]), 1)
        ack = self.raum.request("ack", aid)
        self.assertTrue(self.raum.result(ack)["ok"])
        self.empfang.state(lambda m: not m["active"])
        self.assertEqual(self.fx.service.data["history"][0]["id"], aid)

    def test_idempotent_request_id_and_one_alarm_per_origin(self):
        aid = self.raum.request("alarm")
        self.assertTrue(self.raum.result(aid)["ok"])
        self.raum.wire.send({"type": "alarm", "request_id": aid})
        again = self.raum.result(aid)
        self.assertTrue(again["ok"])
        self.assertEqual(len(self.fx.service.snapshot()["active"]), 1)
        second = self.raum.request("alarm")
        rejected = self.raum.result(second)
        self.assertFalse(rejected["ok"])
        self.assertIn("bereits ein Alarm", rejected["message"])

    def test_reception_ack_when_origin_missing(self):
        aid = self.raum.request("alarm")
        self.assertTrue(self.raum.result(aid)["ok"])
        self.raum.close()
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            row = next(r for r in self.fx.service.snapshot()["roster"] if r["room"] == "Behandlung 1")
            if row["presence"] == "MISSING":
                break
            time.sleep(0.05)
        self.empfang.heartbeat()
        ack = self.empfang.request("ack", aid)
        self.assertTrue(self.empfang.result(ack)["ok"])
        history = self.fx.service.data["history"][0]
        self.assertEqual(history["cleared_by_role"], "empfang")
        self.assertEqual(history["cleared_by_room"], "Empfang")

    def test_reception_takeover_while_origin_present(self):
        aid = self.raum.request("alarm")
        self.assertTrue(self.raum.result(aid)["ok"])
        denied = self.empfang.request("ack", aid)
        self.assertFalse(self.empfang.result(denied)["ok"])
        taken = self.empfang.request("ack", aid, takeover=True)
        self.assertTrue(self.empfang.result(taken)["ok"])

    def test_alarm_survives_restart(self):
        aid = self.raum.request("alarm")
        self.assertTrue(self.raum.result(aid)["ok"])
        token, cid = self.raum.token, self.raum.client_id
        self.fx.stop()
        self.fx.start()
        snap = self.fx.service.snapshot()
        self.assertEqual(snap["system_state"], "ALARM")
        self.assertEqual(snap["active"][0]["id"], aid)
        again = self.fx.relogin(type("P", (), {"room": "Behandlung 1", "client_id": cid, "token": token})())
        again.state(lambda m: any(a["id"] == aid for a in m["active"]) and m["system_state"] == "ALARM")
        ack = again.request("ack", aid)
        self.assertTrue(again.result(ack)["ok"])

    def test_corrupt_state_refuses_start(self):
        self.fx.stop()
        (self.fx.data_dir / "state.json").write_text("{kaputt", encoding="utf-8")
        with self.assertRaises(StorageError):
            Runtime(self.fx.data_dir, self.fx.config)

    def test_roles_follow_roster_after_restart(self):
        self.fx.stop()
        data = json.loads(self.fx.config_path.read_text(encoding="utf-8"))
        for item in data["roster"]:
            if item["room"] == "Empfang":
                item["role"] = "arbeitsplatz"
            if item["room"] == "Behandlung 1":
                item["role"] = "empfang"
        self.fx.config_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        self.fx.config = load_config(self.fx.config_path)
        self.fx.start()
        empfang = self.fx.relogin(self.empfang)
        raum = self.fx.relogin(self.raum)
        self.assertEqual(self.fx.service.data["clients"][raum.client_id]["role"], "empfang")
        self.assertEqual(self.fx.service.data["clients"][empfang.client_id]["role"], "arbeitsplatz")
        aid = raum.request("alarm")
        self.assertTrue(raum.result(aid)["ok"])
        denied = empfang.request("ack", aid)
        self.assertFalse(empfang.result(denied)["ok"])
        ack = raum.request("ack", aid)
        self.assertTrue(raum.result(ack)["ok"])

    def test_multiple_alarms_independent(self):
        a = self.raum.request("alarm")
        b = self.empfang.request("alarm")
        self.assertTrue(self.raum.result(a)["ok"])
        self.assertTrue(self.empfang.result(b)["ok"])
        self.assertEqual(len(self.fx.service.snapshot()["active"]), 2)
        ack = self.raum.request("ack", a)
        self.assertTrue(self.raum.result(ack)["ok"])
        self.assertEqual(self.fx.service.snapshot()["active"][0]["id"], b)


if __name__ == "__main__":
    unittest.main()

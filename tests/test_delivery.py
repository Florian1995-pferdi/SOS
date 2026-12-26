import unittest

from tests.helpers import ServiceFixture


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.fx = ServiceFixture()
        self.empfang = self.fx.pair("Empfang")
        self.raum = self.fx.pair("Behandlung 1")

    def tearDown(self):
        self.fx.cleanup()

    def test_delivered_updates_seen_quota(self):
        self.raum.heartbeat()
        self.empfang.heartbeat()
        aid = self.raum.request("alarm")
        self.assertTrue(self.raum.result(aid)["ok"])
        snap = self.raum.state(lambda m: m["active"] and m["active"][0]["id"] == aid)
        self.assertEqual(snap["active"][0]["seen_count"], 0)
        self.assertEqual(snap["active"][0]["present_count"], 2)
        self.raum.wire.send({"type": "delivered", "alarm_id": aid})
        self.empfang.wire.send({"type": "delivered", "alarm_id": aid})
        snap = self.empfang.state(lambda m: m["active"] and m["active"][0]["seen_count"] == 2)
        self.assertEqual(snap["active"][0]["present_count"], 2)
        self.assertEqual(sorted(snap["active"][0]["seen_rooms"]), ["Behandlung 1", "Empfang"])
        stored = self.fx.service.snapshot()["active"][0]
        self.assertEqual(stored["seen_count"], 2)

    def test_missing_present_client_is_listed(self):
        aid = self.raum.request("alarm")
        self.assertTrue(self.raum.result(aid)["ok"])
        self.raum.wire.send({"type": "delivered", "alarm_id": aid})
        snap = self.raum.state(lambda m: m["active"] and m["active"][0]["seen_count"] == 1)
        self.assertIn("Empfang", snap["active"][0]["missing_delivery"])


if __name__ == "__main__":
    unittest.main()

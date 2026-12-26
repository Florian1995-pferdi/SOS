import json
import unittest
from urllib.request import urlopen

from tests.helpers import ServiceFixture


class DisplayTests(unittest.TestCase):
    def setUp(self):
        self.fx = ServiceFixture()

    def tearDown(self):
        self.fx.cleanup()

    def test_live_view_requires_login_and_hides_pairing_code(self):
        with urlopen(f"http://127.0.0.1:{self.fx.http_port}/login", timeout=3) as response:
            login = response.read().decode("utf-8")
        self.assertIn("ANMELDEN", login)
        code = self.fx.pair_code("Labor")
        with self.fx.opener.open(f"http://127.0.0.1:{self.fx.http_port}/", timeout=3) as response:
            live = response.read().decode("utf-8")
        self.assertNotIn(code, live)
        self.assertNotIn("CODE ERZEUGEN", live)
        with self.fx.opener.open(f"http://127.0.0.1:{self.fx.http_port}/manage", timeout=3) as response:
            manage = response.read().decode("utf-8")
        self.assertIn("CODE ERZEUGEN", manage)
        self.assertNotIn(code, manage)

    def test_api_state_has_delivery_fields_after_alarm(self):
        raum = self.fx.pair("Behandlung 1")
        self.fx.pair("Empfang")
        aid = raum.request("alarm")
        self.assertTrue(raum.result(aid)["ok"])
        raum.wire.send({"type": "delivered", "alarm_id": aid})
        with self.fx.opener.open(f"http://127.0.0.1:{self.fx.http_port}/api/state", timeout=3) as response:
            state = json.loads(response.read().decode("utf-8"))
        self.assertEqual(state["active"][0]["id"], aid)
        self.assertIn("seen_count", state["active"][0])
        self.assertIn("present_count", state["active"][0])


if __name__ == "__main__":
    unittest.main()

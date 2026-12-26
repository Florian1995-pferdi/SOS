import json
import time
import unittest
from urllib.request import urlopen

from tests.helpers import ServiceFixture


class RegistrationTests(unittest.TestCase):
    def setUp(self):
        self.fx = ServiceFixture()

    def tearDown(self):
        self.fx.cleanup()

    def test_pair_assigns_identity_and_token_relogin(self):
        peer = self.fx.pair("Behandlung 1")
        self.assertTrue(peer.client_id)
        self.assertTrue(peer.token)
        snap = self.fx.service.snapshot()
        row = next(item for item in snap["roster"] if item["room"] == "Behandlung 1")
        self.assertEqual(row["presence"], "PRESENT")
        self.assertEqual(row["client_id"], peer.client_id)
        peer.close()
        time.sleep(0.3)
        again = self.fx.relogin(peer)
        self.assertEqual(again.client_id, peer.client_id)
        self.assertEqual(again.room, "Behandlung 1")

    def test_wrong_code_and_unknown_room_rejected(self):
        bad = self.fx.raw_hello({
            "type": "hello",
            "protocol": 2,
            "room": "Behandlung 1",
            "pairing_code": "ffffffff",
        })
        self.assertIn("Kopplungscode", bad.error()["message"])
        unknown = self.fx.raw_hello({
            "type": "hello",
            "protocol": 2,
            "room": "Keller",
            "pairing_code": "abcd",
        })
        self.assertIn("Sollbestand", unknown.error()["message"])

    def test_duplicate_room_and_second_instance_rejected(self):
        first = self.fx.pair("Behandlung 1")
        with self.assertRaises(Exception):
            self.fx.pair_code("Behandlung 1")
        second = self.fx.raw_hello({
            "type": "hello",
            "protocol": 2,
            "room": "Behandlung 1",
            "pairing_code": "deadbeef",
        })
        self.assertIn("vergeben", second.error()["message"])
        clone = self.fx.raw_hello({
            "type": "hello",
            "protocol": 2,
            "room": "Behandlung 1",
            "client_id": first.client_id,
            "token": first.token,
        })
        self.assertIn("zweite Instanz", clone.error()["message"])

    def test_wrong_token_rejected(self):
        peer = self.fx.pair("Empfang")
        peer.close()
        time.sleep(0.3)
        bad = self.fx.raw_hello({
            "type": "hello",
            "protocol": 2,
            "room": "Empfang",
            "client_id": peer.client_id,
            "token": "0" * 64,
        })
        self.assertIn("Schlüssel", bad.error()["message"])

    def test_expired_pairing_code_rejected(self):
        self.fx.cleanup()
        self.fx = ServiceFixture(pairing_ttl=1)
        code = self.fx.pair_code("Labor")
        time.sleep(1.2)
        peer = self.fx.raw_hello({
            "type": "hello",
            "protocol": 2,
            "room": "Labor",
            "pairing_code": code,
        })
        self.assertIn("abgelaufen", peer.error()["message"])

    def test_pairing_code_is_single_use(self):
        code = self.fx.pair_code("Labor")
        first = self.fx.raw_hello({
            "type": "hello",
            "protocol": 2,
            "room": "Labor",
            "pairing_code": code,
        })
        first.welcome()
        first.close()
        time.sleep(0.3)
        second = self.fx.raw_hello({
            "type": "hello",
            "protocol": 2,
            "room": "Labor",
            "pairing_code": code,
        })
        self.assertTrue(second.error()["message"])

    def test_status_page_escapes_and_hides_secrets(self):
        self.fx.pair("Empfang")
        with urlopen(f"http://127.0.0.1:{self.fx.http_port}/", timeout=3) as response:
            denied = response.read().decode("utf-8")
        self.assertIn("Anmeldung", denied)
        self.assertNotIn("ARBEITSPLÄTZE", denied)
        with self.fx.opener.open(f"http://127.0.0.1:{self.fx.http_port}/", timeout=3) as response:
            page = response.read().decode("utf-8")
        self.assertIn("PRAXISNOTRUF", page)
        self.assertIn("ARBEITSPLÄTZE", page)
        self.assertNotIn("token", page.lower())
        self.assertNotIn("pairing_code", page)
        self.assertNotIn("CODE ERZEUGEN", page)
        with self.fx.opener.open(f"http://127.0.0.1:{self.fx.http_port}/manage", timeout=3) as response:
            manage = response.read().decode("utf-8")
        self.assertIn("CODE ERZEUGEN", manage)
        with urlopen(f"http://127.0.0.1:{self.fx.http_port}/health", timeout=3) as response:
            health = json.loads(response.read().decode("utf-8"))
        self.assertIn(health["system_state"], ("BEREIT", "GESTÖRT", "ALARM"))
        self.assertEqual(health["storage"], "ok")


if __name__ == "__main__":
    unittest.main()

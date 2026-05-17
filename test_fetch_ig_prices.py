from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from trading.fetch_ig_prices import get_keyring_service, parse_simple_env_file, resolve_credentials


class FetchIGPricesCredentialTests(unittest.TestCase):
    def test_parse_simple_env_file_supports_lowercase_keys_and_quotes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "apikey.env"
            path.write_text(
                "demo_api_key = 'demo-key'\n"
                "live_api_key = 'live-key'\n"
                "username = 'alice'\n"
                "password = 'secret'\n"
                "login_url = 'https://demo-api.ig.com/gateway/deal/session'\n",
                encoding="utf-8",
            )

            values = parse_simple_env_file(path)

        self.assertEqual(values["DEMO_API_KEY"], "demo-key")
        self.assertEqual(values["LIVE_API_KEY"], "live-key")
        self.assertEqual(values["USERNAME"], "alice")
        self.assertEqual(values["PASSWORD"], "secret")
        self.assertEqual(values["LOGIN_URL"], "https://demo-api.ig.com/gateway/deal/session")

    def test_resolve_credentials_selects_demo_and_live_keys_separately(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "apikey.env"
            path.write_text(
                "demo_api_key = 'demo-key'\n"
                "live_api_key = 'live-key'\n"
                "username = 'alice'\n"
                "password = 'secret'\n"
                "login_url = 'https://demo-api.ig.com/gateway/deal/session'\n",
                encoding="utf-8",
            )

            with patch("trading.fetch_ig_prices.keyring", None):
                demo_credentials = resolve_credentials("demo", path)
                live_credentials = resolve_credentials("live", path)

        self.assertEqual(demo_credentials.api_key, "demo-key")
        self.assertEqual(demo_credentials.identifier, "alice")
        self.assertEqual(demo_credentials.password, "secret")
        self.assertEqual(demo_credentials.base_url, "https://demo-api.ig.com/gateway/deal")

        self.assertEqual(live_credentials.api_key, "live-key")
        self.assertEqual(live_credentials.identifier, "alice")
        self.assertEqual(live_credentials.password, "secret")
        self.assertEqual(live_credentials.base_url, "https://api.ig.com/gateway/deal")

    def test_resolve_credentials_uses_keyring_before_plaintext_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "apikey.env"
            path.write_text(
                "demo_api_key = 'file-demo-key'\n"
                "username = 'file-user'\n"
                "password = 'file-pass'\n"
                "login_url = 'https://demo-api.ig.com/gateway/deal/session'\n",
                encoding="utf-8",
            )

            secret_map = {
                "demo_api_key": "vault-demo-key",
                "username": "vault-user",
                "password": "vault-pass",
            }

            def fake_get_password(service: str, name: str) -> str | None:
                return secret_map.get(name)

            with patch("trading.fetch_ig_prices.keyring") as mock_keyring:
                mock_keyring.get_password.side_effect = fake_get_password
                credentials = resolve_credentials("demo", path)

        self.assertEqual(credentials.api_key, "vault-demo-key")
        self.assertEqual(credentials.identifier, "vault-user")
        self.assertEqual(credentials.password, "vault-pass")

    def test_custom_profile_uses_separate_keyring_service(self) -> None:
        self.assertEqual(get_keyring_service("primary"), "KC Trading IG")
        self.assertEqual(get_keyring_service("demo2"), "KC Trading IG [demo2]")

        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "apikey.env"
            path.write_text("login_url = 'https://demo-api.ig.com/gateway/deal/session'\n", encoding="utf-8")

            def fake_get_password(service: str, name: str) -> str | None:
                values = {
                    "KC Trading IG [demo2]": {
                        "demo_api_key": "demo2-key",
                        "username": "demo2-user",
                        "password": "demo2-pass",
                    }
                }
                return values.get(service, {}).get(name)

            with patch("trading.fetch_ig_prices.keyring") as mock_keyring:
                mock_keyring.get_password.side_effect = fake_get_password
                credentials = resolve_credentials("demo", path, profile="demo2")

        self.assertEqual(credentials.api_key, "demo2-key")
        self.assertEqual(credentials.identifier, "demo2-user")
        self.assertEqual(credentials.password, "demo2-pass")
        self.assertIn("profile demo2", credentials.source)


if __name__ == "__main__":
    unittest.main()

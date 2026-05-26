"""
ig_rest.py
Lightweight REST client for IG Markets that reads from cred_*.env files.

Designed to be simple and stable for OHLC polling.
"""

import os
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests
from dotenv import load_dotenv


class IGRESTClient:
    """
    REST client for IG that loads credentials from a .env file.

    Usage:
        client = IGRESTClient.from_env("cred_ann_live.env")
        bars = client.get_prices("CS.D.EURUSD.MINI.IP", resolution="MINUTE_3", num_points=100)
    """

    def __init__(
        self,
        username: str,
        password: str,
        api_key: str,
        environment: str = "live",
        base_url: Optional[str] = None,
    ):
        self.username = username
        self.password = password
        self.api_key = api_key
        self.environment = environment.lower()

        if base_url:
            self.base_url = base_url.rstrip("/")
        else:
            self.base_url = (
                "https://demo-api.ig.com/gateway/deal"
                if self.environment == "demo"
                else "https://api.ig.com/gateway/deal"
            )

        self.session: Optional[requests.Session] = None
        self.cst: Optional[str] = None
        self.x_security_token: Optional[str] = None
        self.account_id: Optional[str] = None

    @classmethod
    def from_env(cls, env_file: str | Path) -> "IGRESTClient":
        """Create client from a cred_*.env file."""
        env_path = Path(env_file)
        if not env_path.exists():
            raise FileNotFoundError(f"Credential file not found: {env_path}")

        load_dotenv(dotenv_path=env_path, override=True)

        username = os.getenv("IG_USERNAME")
        password = os.getenv("IG_PASSWORD")
        api_key = os.getenv("IG_API_KEY")
        environment = os.getenv("IG_ENV", "live")

        if not all([username, password, api_key]):
            raise ValueError("Missing IG_USERNAME / IG_PASSWORD / IG_API_KEY in env file")

        return cls(
            username=username,
            password=password,
            api_key=api_key,
            environment=environment,
        )

    def login(self) -> None:
        """Perform REST login and store session tokens."""
        if self.session:
            return  # already logged in

        session = requests.Session()
        headers = {
            "X-IG-API-KEY": self.api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Version": "2",
        }
        payload = {"identifier": self.username, "password": self.password}

        resp = session.post(f"{self.base_url}/session", json=payload, headers=headers, timeout=15)
        resp.raise_for_status()

        self.cst = resp.headers.get("CST")
        self.x_security_token = resp.headers.get("X-SECURITY-TOKEN")
        body = resp.json()
        self.account_id = body.get("currentAccountId") or body.get("accounts", [{}])[0].get("accountId")

        if not self.cst or not self.x_security_token:
            raise RuntimeError("Failed to obtain CST / X-SECURITY-TOKEN from IG")

        # Store authenticated session
        session.headers.update({
            "CST": self.cst,
            "X-SECURITY-TOKEN": self.x_security_token,
            "X-IG-API-KEY": self.api_key,
            "Accept": "application/json",
            "Version": "3",
        })
        self.session = session

    def _ensure_login(self) -> None:
        if self.session is None:
            self.login()

    def get_prices(
        self,
        epic: str,
        resolution: str = "MINUTE_3",
        num_points: Optional[int] = None,
        start: Optional[str] = None,
        end: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Fetch historical prices for an epic.

        resolution: MINUTE, MINUTE_3, MINUTE_5, MINUTE_15, HOUR, DAY, etc.
        num_points: number of points to return (alternative to start/end)
        start / end: ISO strings (e.g. "2026-05-20T09:30:00")
        """
        self._ensure_login()

        params: Dict[str, Any] = {"resolution": resolution}

        if num_points:
            params["max"] = num_points
        if start:
            params["from"] = start
        if end:
            params["to"] = end

        url = f"{self.base_url}/prices/{epic}"
        resp = self.session.get(url, params=params, timeout=30)
        resp.raise_for_status()

        data = resp.json()
        prices = data.get("prices", [])

        # Normalize to simple dicts
        result = []
        for p in prices:
            result.append({
                "timestamp": p.get("snapshotTime"),
                "open": p.get("openPrice", {}).get("bid"),
                "high": p.get("highPrice", {}).get("bid"),
                "low": p.get("lowPrice", {}).get("bid"),
                "close": p.get("closePrice", {}).get("bid"),
                "volume": p.get("lastTradedVolume"),
            })

        return result

    def logout(self) -> None:
        if self.session:
            try:
                self.session.delete(f"{self.base_url}/session")
            except Exception:
                pass
            self.session = None


# Convenience function for quick one-off use
def fetch_bars(epic: str, resolution: str = "MINUTE_3", num_points: int = 200, env_file: str = "cred_ann_live.env") -> List[Dict[str, Any]]:
    client = IGRESTClient.from_env(env_file)
    return client.get_prices(epic, resolution=resolution, num_points=num_points)


# ============================================================
# High-frequency market snapshot (tick-level) REST client
# ============================================================

class IGMarketSnapshotClient:
    """
    Lightweight REST client focused on current market snapshot.
    Uses /markets/{epic} which returns live bid/offer, high, low, etc.

    This is much lighter than historical price bars and suitable for
    high-frequency polling (sub-second to a few seconds).
    """

    def __init__(
        self,
        username: str,
        password: str,
        api_key: str,
        environment: str = "live",
        base_url: Optional[str] = None,
    ):
        self.username = username
        self.password = password
        self.api_key = api_key
        self.environment = environment.lower()

        if base_url:
            self.base_url = base_url.rstrip("/")
        else:
            self.base_url = (
                "https://demo-api.ig.com/gateway/deal"
                if self.environment == "demo"
                else "https://api.ig.com/gateway/deal"
            )

        self.session: Optional[requests.Session] = None
        self.cst: Optional[str] = None
        self.x_security_token: Optional[str] = None

    @classmethod
    def from_env(cls, env_file: str | Path) -> "IGMarketSnapshotClient":
        env_path = Path(env_file)
        if not env_path.exists():
            raise FileNotFoundError(f"Credential file not found: {env_path}")

        load_dotenv(dotenv_path=env_path, override=True)

        username = os.getenv("IG_USERNAME")
        password = os.getenv("IG_PASSWORD")
        api_key = os.getenv("IG_API_KEY")
        environment = os.getenv("IG_ENV", "live")

        if not all([username, password, api_key]):
            raise ValueError("Missing IG_USERNAME / IG_PASSWORD / IG_API_KEY in env file")

        return cls(username, password, api_key, environment)

    def login(self) -> None:
        if self.session:
            return

        session = requests.Session()
        headers = {
            "X-IG-API-KEY": self.api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Version": "2",
        }
        payload = {"identifier": self.username, "password": self.password}

        resp = session.post(f"{self.base_url}/session", json=payload, headers=headers, timeout=15)
        resp.raise_for_status()

        self.cst = resp.headers.get("CST")
        self.x_security_token = resp.headers.get("X-SECURITY-TOKEN")

        session.headers.update({
            "CST": self.cst,
            "X-SECURITY-TOKEN": self.x_security_token,
            "X-IG-API-KEY": self.api_key,
            "Accept": "application/json",
            "Version": "1",
        })
        self.session = session

    def get_market_snapshot(self, epic: str) -> Dict[str, Any]:
        """
        Get current market data for an epic (bid, offer, high, low, status, etc.)
        This is the lightest and fastest way to poll price changes via REST.
        """
        self.login()  # ensure we are logged in
        url = f"{self.base_url}/markets/{epic}"
        resp = self.session.get(url, timeout=10)
        resp.raise_for_status()
        return resp.json()

    def logout(self) -> None:
        if self.session:
            try:
                self.session.delete(f"{self.base_url}/session")
            except Exception:
                pass
            self.session = None
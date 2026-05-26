"""
ig_rest.py
Lightweight REST client for IG Markets that reads from cred_*.env files.

Includes:
- Historical prices (OHLC)
- Market snapshot polling (/markets/{epic})
- Order placement for demo/live (working orders + market positions)
- Position and working order management

Designed for the KC paper trader on Dow futures.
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
    REST client for IG that loads credentials from a cred_*.env file.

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
        self.account_id: Optional[str] = None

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
        body = resp.json()
        self.account_id = body.get("currentAccountId") or body.get("accounts", [{}])[0].get("accountId")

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


# ============================================================
# ORDER PLACEMENT + MANAGEMENT (for KC strategy on demo)
# ============================================================

class IGOrderClient:
    """
    Order placement and management client for IG.
    Designed for the KC paper trader (limit entry orders + SL/TP).

    Supports:
    - Creating working orders (LIMIT entry)
    - Cancelling working orders
    - Closing positions
    - Listing open positions + working orders

    Uses Version 2 endpoints for working orders.
    """

    def __init__(
        self,
        username: str,
        password: str,
        api_key: str,
        environment: str = "demo",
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
    def from_env(cls, env_file: str | Path) -> "IGOrderClient":
        env_path = Path(env_file)
        if not env_path.exists():
            raise FileNotFoundError(f"Credential file not found: {env_path}")

        load_dotenv(dotenv_path=env_path, override=True)

        username = os.getenv("IG_USERNAME")
        password = os.getenv("IG_PASSWORD")
        api_key = os.getenv("IG_API_KEY")
        environment = os.getenv("IG_ENV", "demo")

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
        body = resp.json()
        self.account_id = body.get("currentAccountId") or body.get("accounts", [{}])[0].get("accountId")

        session.headers.update({
            "CST": self.cst,
            "X-SECURITY-TOKEN": self.x_security_token,
            "X-IG-API-KEY": self.api_key,
            "Accept": "application/json",
            "Version": "2",
        })
        self.session = session

    def _ensure_login(self) -> None:
        if self.session is None:
            self.login()

    # ---------- WORKING ORDERS (LIMIT entry for KC signals) ----------

    def create_working_order(
        self,
        epic: str,
        direction: str,          # "BUY" or "SELL"
        size: float,
        level: float,            # limit entry price
        stop_level: Optional[float] = None,
        profit_level: Optional[float] = None,
        expiry: str = "-",
        currency_code: str = "USD",
        force_open: bool = True,
    ) -> Dict[str, Any]:
        """
        Create a LIMIT working order (used for KC offset entry).
        direction: "BUY" or "SELL"
        level: the limit price for entry
        """
        self._ensure_login()

        url = f"{self.base_url}/workingorders/otc"
        headers = {
            "Version": "2",
            "Content-Type": "application/json; charset=UTF-8",
        }

        payload = {
            "currencyCode": currency_code,
            "direction": direction.upper(),
            "epic": epic,
            "expiry": expiry,
            "forceOpen": force_open,
            "orderType": "LIMIT",
            "size": size,
            "level": level,
            "timeInForce": "GOOD_TILL_CANCELLED",
        }

        if stop_level:
            payload["stopLevel"] = stop_level
        if profit_level:
            payload["profitLevel"] = profit_level

        resp = self.session.post(url, json=payload, headers=headers, timeout=15)
        resp.raise_for_status()
        return resp.json()

    def cancel_working_order(self, deal_id: str) -> Dict[str, Any]:
        """Cancel an existing working order."""
        self._ensure_login()

        url = f"{self.base_url}/workingorders/otc/{deal_id}"
        headers = {"Version": "2"}

        resp = self.session.delete(url, headers=headers, timeout=15)
        resp.raise_for_status()
        return resp.json()

    def list_working_orders(self) -> List[Dict[str, Any]]:
        """List all current working orders."""
        self._ensure_login()

        url = f"{self.base_url}/workingorders"
        headers = {"Version": "2"}

        resp = self.session.get(url, headers=headers, timeout=15)
        resp.raise_for_status()
        return resp.json().get("workingOrders", [])

    # ---------- POSITIONS (market close for KC exits) ----------

    def create_position(
        self,
        epic: str,
        direction: str,
        size: float,
        stop_level: Optional[float] = None,
        profit_level: Optional[float] = None,
        currency_code: str = "USD",
        force_open: bool = True,
    ) -> Dict[str, Any]:
        """
        Create a market position (used for immediate exit or testing).
        """
        self._ensure_login()

        url = f"{self.base_url}/positions/otc"
        headers = {"Version": "2", "Content-Type": "application/json; charset=UTF-8"}

        payload = {
            "currencyCode": currency_code,
            "direction": direction.upper(),
            "epic": epic,
            "expiry": "-",
            "forceOpen": force_open,
            "orderType": "MARKET",
            "size": size,
        }

        if stop_level:
            payload["stopLevel"] = stop_level
        if profit_level:
            payload["profitLevel"] = profit_level

        resp = self.session.post(url, json=payload, headers=headers, timeout=15)
        resp.raise_for_status()
        return resp.json()

    def close_position(self, deal_id: str, direction: str, size: float, epic: str) -> Dict[str, Any]:
        """Close an existing position by dealId."""
        self._ensure_login()

        url = f"{self.base_url}/positions/otc/{deal_id}"
        headers = {"Version": "1", "Content-Type": "application/json; charset=UTF-8"}

        payload = {
            "dealId": deal_id,
            "direction": "SELL" if direction.upper() == "BUY" else "BUY",
            "size": size,
            "orderType": "MARKET",
        }

        resp = self.session.delete(url, json=payload, headers=headers, timeout=15)
        resp.raise_for_status()
        return resp.json()

    def list_open_positions(self) -> List[Dict[str, Any]]:
        """List all open positions."""
        self._ensure_login()

        url = f"{self.base_url}/positions"
        headers = {"Version": "2"}

        resp = self.session.get(url, headers=headers, timeout=15)
        resp.raise_for_status()
        return resp.json().get("positions", [])

    def logout(self) -> None:
        if self.session:
            try:
                self.session.delete(f"{self.base_url}/session")
            except Exception:
                pass
            self.session = None


# Convenience wrapper for the paper trader
def get_order_client(env_file: str = "cred_ann_demo.env") -> IGOrderClient:
    """Quickly get a logged-in order client for the demo account."""
    client = IGOrderClient.from_env(env_file)
    client.login()
    return client
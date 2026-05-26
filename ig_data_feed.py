"""
ig_data_feed.py
Unified, switchable data feed for IG Markets.

Supports two backends:
- "rest"     → REST polling (always works, coarser granularity)
- "stream"   → Lightstreamer real-time (best when market is open)

The goal is that your strategy code can switch between them with one line change.
"""

import os
import threading
import time
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from ig_rest import IGRESTClient
from ig_stream import IGStreamClient


class IGDataFeed(ABC):
    """Abstract interface for both REST and Streaming feeds."""

    @abstractmethod
    def start(self) -> None:
        pass

    @abstractmethod
    def stop(self) -> None:
        pass

    @abstractmethod
    def subscribe_bars(
        self,
        epic: str,
        callback: Callable[[Dict[str, Any]], None],
        resolution: str = "MINUTE_3",
    ) -> str:
        """Subscribe to new bars. Callback receives one bar dict at a time."""
        pass

    @abstractmethod
    def get_latest_bars(self, epic: str, n: int = 50, resolution: str = "MINUTE_3") -> List[Dict[str, Any]]:
        """Get the most recent N bars (useful for initialization)."""
        pass


class IGRestFeed(IGDataFeed):
    """
    REST-based feed.
    Polls the IG REST API at a fixed interval.
    Granularity depends on poll_interval and resolution.
    """

    def __init__(
        self,
        env_file: str = "trading/cred_ann_live.env",
        poll_interval: float = 5.0,
    ):
        self.client = IGRESTClient.from_env(env_file)
        self.poll_interval = poll_interval
        self._threads: Dict[str, threading.Thread] = {}
        self._stop_flags: Dict[str, bool] = {}

    def start(self) -> None:
        self.client.login()
        print("[REST] Logged in and ready.")

    def stop(self) -> None:
        for key in list(self._stop_flags.keys()):
            self._stop_flags[key] = True
        self._threads.clear()
        self.client.logout()
        print("[REST] Stopped.")

    def subscribe_bars(
        self,
        epic: str,
        callback: Callable[[Dict[str, Any]], None],
        resolution: str = "MINUTE_3",
    ) -> str:
        key = f"{epic}_{resolution}"
        self._stop_flags[key] = False

        def _poller():
            last_timestamp = None
            while not self._stop_flags.get(key, True):
                try:
                    bars = self.client.get_prices(epic, resolution=resolution, num_points=5)
                    if bars:
                        latest = bars[-1]
                        if latest.get("timestamp") != last_timestamp:
                            last_timestamp = latest.get("timestamp")
                            callback(latest)
                except Exception as e:
                    print(f"[REST] Polling error for {epic}: {e}")
                time.sleep(self.poll_interval)

        t = threading.Thread(target=_poller, daemon=True)
        t.start()
        self._threads[key] = t
        print(f"[REST] Started polling {epic} every {self.poll_interval}s ({resolution})")
        return key

    def get_latest_bars(self, epic: str, n: int = 50, resolution: str = "MINUTE_3") -> List[Dict[str, Any]]:
        return self.client.get_prices(epic, resolution=resolution, num_points=n)


class IGStreamFeed(IGDataFeed):
    """
    Streaming-based feed (Lightstreamer).
    Provides true real-time ticks when the market is open.
    Falls back gracefully when no ticks are flowing.
    """

    def __init__(
        self,
        env_file: str = "trading/cred_ann_live.env",
        use_market_style: bool = True,
    ):
        from dotenv import load_dotenv
        load_dotenv(env_file)

        import requests
        BASE = "https://api.ig.com/gateway/deal" if os.getenv("IG_ENV", "live") == "live" else "https://demo-api.ig.com/gateway/deal"
        h = {"X-IG-API-KEY": os.getenv("IG_API_KEY"), "Content-Type": "application/json", "Accept": "application/json", "Version": "2"}
        r = requests.post(f"{BASE}/session", json={"identifier": os.getenv("IG_USERNAME"), "password": os.getenv("IG_PASSWORD")}, headers=h, timeout=15)
        r.raise_for_status()
        body = r.json()
        self.account_id = body.get("currentAccountId") or body["accounts"][0]["accountId"]
        self.ls_endpoint = body["lightstreamerEndpoint"]
        self.cst = r.headers["CST"]
        self.x_sec = r.headers["X-SECURITY-TOKEN"]

        self.stream_client = IGStreamClient(self.ls_endpoint, self.cst, self.x_sec, self.account_id)
        self.use_market_style = use_market_style
        self._callbacks: Dict[str, Callable] = {}

    def start(self) -> None:
        self.stream_client.connect()
        print("[STREAM] Connected to Lightstreamer.")

    def stop(self) -> None:
        self.stream_client.disconnect()
        print("[STREAM] Disconnected.")

    def subscribe_bars(
        self,
        epic: str,
        callback: Callable[[Dict[str, Any]], None],
        resolution: str = "MINUTE_3",  # resolution is ignored for streaming
    ) -> str:
        def _handler(tick: Dict[str, Any]):
            # Convert tick into a minimal bar-like dict so the interface stays consistent
            bar = {
                "timestamp": tick.get("UPDATE_TIME") or tick.get("TIMESTAMP"),
                "bid": tick.get("BID") or tick.get("BIDPRICE1"),
                "offer": tick.get("OFFER") or tick.get("ASKPRICE1"),
                "epic": epic,
                "source": "stream",
            }
            callback(bar)

        key = self.stream_client.subscribe_price(epic, _handler, use_market_style=self.use_market_style)
        return key

    def get_latest_bars(self, epic: str, n: int = 50, resolution: str = "MINUTE_3") -> List[Dict[str, Any]]:
        # Streaming doesn't store history — fall back to REST for initialization
        rest = IGRESTClient.from_env("trading/cred_ann_live.env")
        return rest.get_prices(epic, resolution=resolution, num_points=n)


def create_ig_feed(mode: str = "rest", **kwargs) -> IGDataFeed:
    """
    Factory function to create the desired feed type.

    mode = "rest" or "stream"
    """
    mode = mode.lower()
    if mode == "rest":
        return IGRestFeed(**kwargs)
    elif mode == "stream":
        return IGStreamFeed(**kwargs)
    else:
        raise ValueError(f"Unknown feed mode: {mode}. Use 'rest' or 'stream'.")
"""
ig_stream.py (v2)
IG Markets streaming client — updated with the correct authentication method.

NOTE: During weekend / off-market hours, IG often stops pushing live updates
even on 24h instruments. This code is ready for when the market reopens.
"""

import logging
from typing import Callable, Dict, Any, List, Optional

from lightstreamer.client import LightstreamerClient, Subscription, ItemUpdate

logger = logging.getLogger(__name__)


class IGStreamClient:
    """
    Streaming client using the correct IG Lightstreamer pattern:

        ls_password = "CST-{cst}|XST-{x_security_token}"
        client.connectionDetails.setUser(account_id)
        client.connectionDetails.setPassword(ls_password)
    """

    def __init__(
        self,
        lightstreamer_endpoint: str,
        cst: str,
        x_security_token: str,
        account_id: str,
    ):
        self.endpoint = lightstreamer_endpoint.rstrip("/")
        self.cst = cst
        self.x_security_token = x_security_token
        self.account_id = account_id

        self._client: Optional[LightstreamerClient] = None
        self._subs: Dict[str, Subscription] = {}

    def connect(self) -> None:
        self._client = LightstreamerClient(self.endpoint, None)

        # This is the proven working authentication method for IG
        ls_password = f"CST-{self.cst}|XST-{self.x_security_token}"
        self._client.connectionDetails.setUser(self.account_id)
        self._client.connectionDetails.setPassword(ls_password)

        self._client.connect()
        logger.info("Connected to IG Lightstreamer (%s)", self.endpoint)

    def subscribe_price(
        self,
        epic: str,
        on_update: Callable[[Dict[str, Any]], None],
        fields: Optional[List[str]] = None,
        use_market_style: bool = True,
    ) -> str:
        """
        Subscribe to price updates.

        use_market_style=True  -> subscribes to MARKET:{epic}
        use_market_style=False -> subscribes to PRICE:{account}:{epic}
        """
        if not self._client:
            raise RuntimeError("Call connect() first")

        if fields is None:
            fields = ["BID", "OFFER", "UPDATE_TIME", "HIGH", "LOW"]

        if use_market_style:
            item_name = f"MARKET:{epic}"
        else:
            item_name = f"PRICE:{self.account_id}:{epic}"

        def _handler(update: ItemUpdate):
            data = {f: update.getValue(f) for f in fields if update.getValue(f)}
            data["epic"] = epic
            on_update(data)

        sub = Subscription(mode="MERGE", items=[item_name], fields=fields)
        sub.addListener(_handler)
        self._client.subscribe(sub)

        key = f"price_{epic}"
        self._subs[key] = sub
        logger.info("Subscribed to %s", item_name)
        return key

    def disconnect(self) -> None:
        if self._client:
            self._client.disconnect()
            self._client = None
            self._subs.clear()
            logger.info("Disconnected from Lightstreamer")
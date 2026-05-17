from __future__ import annotations

"""Phase-1 IG demo-order execution adapter.

This module wires the current non-future-aware strategy contract into IG's
REST dealing endpoints, while keeping all execution paths explicitly demo-only
at the runner layer.
"""

from dataclasses import asdict, dataclass
from typing import Any
from urllib.parse import quote

from trading.fetch_ig_prices import IGSession, request_json, session_headers
from trading.keltner_reversion import Bar, PendingOrder, StrategyConfig, Trade, target_price_for_bar


@dataclass
class BrokerWorkingOrder:
    deal_id: str | None
    direction: str
    entry_level: float
    stop_level: float
    limit_level: float | None = None
    size: float = 1.0
    status: str | None = None


@dataclass
class BrokerPosition:
    deal_id: str
    direction: str
    entry_level: float
    stop_level: float | None
    limit_level: float | None = None
    size: float = 1.0
    status: str | None = None


@dataclass
class Phase1ProtectionPlan:
    stop_level: float
    limit_level: float | None
    moved_to_entry: bool = False
    moved_to_middle: bool = False


def _as_float(value: Any) -> float | None:
    if value in (None, "", "null"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


class IGPhase1DemoAdapter:
    """Execution adapter for phase-1 demo trading.

    The current design assumes:
    - entries are placed as IG working orders
    - exits use broker-hosted stop/limit protection where possible
    - target levels are re-derived from the last completed bar only
    - the original breakeven-to-entry rule remains active
    - the optional KC-middle stop ratchet is layered on top
    """

    def __init__(self, session: IGSession, epic: str, config: StrategyConfig) -> None:
        self.session = session
        self.epic = epic
        self.config = config

    def build_entry_order_plan(
        self,
        pending_order: PendingOrder,
        prior_completed_middle: float | None,
        prior_completed_upper: float | None,
        prior_completed_lower: float | None,
    ) -> BrokerWorkingOrder:
        limit_level = target_price_for_bar(
            pending_order.side,
            self.config,
            prior_completed_middle,
            prior_completed_upper,
            prior_completed_lower,
        )
        direction = "BUY" if pending_order.side == "long" else "SELL"
        return BrokerWorkingOrder(
            deal_id=None,
            direction=direction,
            entry_level=pending_order.entry_price,
            stop_level=pending_order.stop_price,
            limit_level=limit_level,
            size=self.config.order_size,
            status="planned",
        )

    def protection_plan_after_completed_bar(
        self,
        trade: Trade,
        bar: Bar,
        middle_value: float | None,
        prior_completed_middle: float | None,
        prior_completed_upper: float | None,
        prior_completed_lower: float | None,
    ) -> Phase1ProtectionPlan:
        stop_level = trade.current_stop_price
        moved_to_entry = False
        moved_to_middle = False

        if bar and trade.entry_time and bar.timestamp >= trade.entry_time:
            if trade.side == "long" and bar.low > trade.entry_price:
                stop_level = max(stop_level, trade.entry_price)
                moved_to_entry = True
            elif trade.side == "short" and bar.high < trade.entry_price:
                stop_level = min(stop_level, trade.entry_price)
                moved_to_entry = True

        if self.config.mid_stop_adjust_on_close and middle_value is not None:
            if trade.side == "long" and bar.close > middle_value:
                revised = max(stop_level, middle_value)
                moved_to_middle = revised != stop_level
                stop_level = revised
            elif trade.side == "short" and bar.close < middle_value:
                revised = min(stop_level, middle_value)
                moved_to_middle = revised != stop_level
                stop_level = revised

        limit_level = target_price_for_bar(
            trade.side,
            self.config,
            prior_completed_middle,
            prior_completed_upper,
            prior_completed_lower,
        )
        return Phase1ProtectionPlan(
            stop_level=stop_level,
            limit_level=limit_level,
            moved_to_entry=moved_to_entry,
            moved_to_middle=moved_to_middle,
        )

    def fetch_market_details(self) -> dict[str, Any]:
        response, _ = request_json(
            "GET",
            f"{self.session.base_url}/markets/{quote(self.epic, safe='')}",
            headers=session_headers(self.session, "4"),
        )
        return response

    def default_currency_code(self) -> str:
        market = self.fetch_market_details()
        instrument = market.get("instrument") or {}
        currencies = instrument.get("currencies") or []
        if currencies:
            code = currencies[0].get("code")
            if code:
                return code
        code = instrument.get("currency") or instrument.get("currencyCode")
        if code:
            return str(code)
        return "USD"

    def default_expiry(self) -> str:
        market = self.fetch_market_details()
        instrument = market.get("instrument") or {}
        expiry = instrument.get("expiry")
        if expiry not in (None, ""):
            return str(expiry)
        return "-"

    def fetch_confirm(self, deal_reference: str) -> dict[str, Any]:
        response, _ = request_json(
            "GET",
            f"{self.session.base_url}/confirms/{quote(deal_reference, safe='')}",
            headers=session_headers(self.session, "1"),
        )
        return response

    def list_working_orders(self) -> list[BrokerWorkingOrder]:
        response, _ = request_json(
            "GET",
            f"{self.session.base_url}/workingorders",
            headers=session_headers(self.session, "2"),
        )
        results: list[BrokerWorkingOrder] = []
        for item in response.get("workingOrders") or []:
            order = item.get("workingOrderData") or item.get("workingOrder") or item
            results.append(
                BrokerWorkingOrder(
                    deal_id=order.get("dealId") or order.get("dealIdOrigin"),
                    direction=str(order.get("direction") or ""),
                    entry_level=_as_float(order.get("level")) or 0.0,
                    stop_level=_as_float(order.get("stopLevel")) or 0.0,
                    limit_level=_as_float(order.get("limitLevel")),
                    size=_as_float(order.get("size")) or 0.0,
                    status=order.get("status"),
                )
            )
        return results

    def list_positions(self) -> list[BrokerPosition]:
        response, _ = request_json(
            "GET",
            f"{self.session.base_url}/positions",
            headers=session_headers(self.session, "2"),
        )
        results: list[BrokerPosition] = []
        for item in response.get("positions") or []:
            position = item.get("position") or item
            results.append(
                BrokerPosition(
                    deal_id=str(position.get("dealId") or ""),
                    direction=str(position.get("direction") or ""),
                    entry_level=_as_float(position.get("level")) or 0.0,
                    stop_level=_as_float(position.get("stopLevel")),
                    limit_level=_as_float(position.get("limitLevel")),
                    size=_as_float(position.get("size")) or 0.0,
                    status=position.get("status"),
                )
            )
        return results

    def place_entry_working_order(
        self,
        plan: BrokerWorkingOrder,
        *,
        currency_code: str | None = None,
        expiry: str | None = None,
        time_in_force: str = "GOOD_TILL_CANCELLED",
    ) -> dict[str, Any]:
        payload = {
            "currencyCode": currency_code or self.default_currency_code(),
            "direction": plan.direction,
            "epic": self.epic,
            "expiry": expiry or self.default_expiry(),
            "goodTillDate": None,
            "guaranteedStop": False,
            "level": plan.entry_level,
            "limitDistance": None,
            "limitLevel": plan.limit_level,
            "size": plan.size,
            "stopDistance": None,
            "stopLevel": plan.stop_level,
            "timeInForce": time_in_force,
            "type": "STOP",
        }
        response, _ = request_json(
            "POST",
            f"{self.session.base_url}/workingorders/otc",
            headers=session_headers(self.session, "2"),
            payload=payload,
        )
        deal_reference = response.get("dealReference")
        if not deal_reference:
            return response
        return self.fetch_confirm(str(deal_reference))

    def cancel_working_order(self, deal_id: str) -> dict[str, Any]:
        response, _ = request_json(
            "POST",
            f"{self.session.base_url}/workingorders/otc/{quote(deal_id, safe='')}",
            headers={**session_headers(self.session, "2"), "_method": "DELETE"},
            payload={},
        )
        deal_reference = response.get("dealReference")
        if not deal_reference:
            return response
        return self.fetch_confirm(str(deal_reference))

    def amend_position_protection(self, deal_id: str, plan: Phase1ProtectionPlan) -> dict[str, Any]:
        payload = {
            "limitLevel": plan.limit_level,
            "stopLevel": plan.stop_level,
        }
        response, _ = request_json(
            "PUT",
            f"{self.session.base_url}/positions/otc/{quote(deal_id, safe='')}",
            headers=session_headers(self.session, "2"),
            payload=payload,
        )
        deal_reference = response.get("dealReference")
        if not deal_reference:
            return response
        return self.fetch_confirm(str(deal_reference))

    def close_position_market(
        self,
        deal_id: str,
        direction: str,
        size: float,
        *,
        expiry: str | None = None,
    ) -> dict[str, Any]:
        payload = {
            "dealId": deal_id,
            "direction": direction,
            "epic": self.epic,
            "expiry": expiry or self.default_expiry(),
            "level": None,
            "orderType": "MARKET",
            "quoteId": None,
            "size": size,
        }
        response, _ = request_json(
            "POST",
            f"{self.session.base_url}/positions/otc",
            headers={**session_headers(self.session, "1"), "_method": "DELETE"},
            payload=payload,
        )
        deal_reference = response.get("dealReference")
        if not deal_reference:
            return response
        return self.fetch_confirm(str(deal_reference))

    def reconcile(self) -> dict[str, Any]:
        working_orders = [asdict(item) for item in self.list_working_orders()]
        positions = [asdict(item) for item in self.list_positions()]
        return {
            "epic": self.epic,
            "strategy_config": asdict(self.config),
            "working_orders": working_orders,
            "positions": positions,
            "working_order_count": len(working_orders),
            "position_count": len(positions),
        }

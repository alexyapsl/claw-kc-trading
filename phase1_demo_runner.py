from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict, is_dataclass
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from trading.fetch_ig_prices import DEFAULT_CREDENTIALS_FILE, login_v2, resolve_credentials
from trading.keltner_reversion import StrategyConfig, load_config
from trading.phase1_demo_adapter import BrokerWorkingOrder, IGPhase1DemoAdapter, Phase1ProtectionPlan


DEFAULT_CONFIG = Path(__file__).resolve().parent / "config_kc_1_6_offset_4_opposite_band_midstop.json"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Demo-only CLI around the phase-1 IG execution adapter.")
    parser.add_argument("--environment", choices=["demo"], default="demo")
    parser.add_argument("--profile", default="demo2")
    parser.add_argument("--credentials-file", default=str(DEFAULT_CREDENTIALS_FILE))
    parser.add_argument("--epic", default="IX.D.DOW.IFS.IP")
    parser.add_argument("--config-file", default=str(DEFAULT_CONFIG))
    parser.add_argument("--enable-demo-execution", action="store_true", help="Required for any broker write action.")

    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("status", help="List current demo working orders and positions")
    subparsers.add_parser("market-defaults", help="Fetch inferred market currency / expiry defaults")

    place_order = subparsers.add_parser("place-working-order", help="Place a demo working order")
    place_order.add_argument("--side", choices=["long", "short"], required=True)
    place_order.add_argument("--entry-price", type=float, required=True)
    place_order.add_argument("--stop-price", type=float, required=True)
    place_order.add_argument("--limit-price", type=float)
    place_order.add_argument("--size", type=float, default=1.0)
    place_order.add_argument("--currency-code")
    place_order.add_argument("--expiry")

    cancel_order = subparsers.add_parser("cancel-working-order", help="Cancel a demo working order")
    cancel_order.add_argument("--deal-id", required=True)

    amend_position = subparsers.add_parser("amend-position", help="Amend stop / limit protection for a demo position")
    amend_position.add_argument("--deal-id", required=True)
    amend_position.add_argument("--stop-level", type=float, required=True)
    amend_position.add_argument("--limit-level", type=float)

    close_position = subparsers.add_parser("close-position", help="Close a demo position at market")
    close_position.add_argument("--deal-id", required=True)
    close_position.add_argument("--side", choices=["long", "short"], required=True, help="Current position side, used to derive the closing direction")
    close_position.add_argument("--size", type=float, required=True)
    close_position.add_argument("--expiry")

    return parser


def load_strategy_config(path: str | Path) -> StrategyConfig:
    return load_config(path)


def require_execution_enabled(args: argparse.Namespace) -> None:
    if args.enable_demo_execution:
        return
    raise SystemExit("Refusing broker write because --enable-demo-execution was not supplied.")


def to_jsonable(payload: object) -> object:
    if is_dataclass(payload):
        return {key: to_jsonable(value) for key, value in asdict(payload).items()}
    if isinstance(payload, dict):
        return {key: to_jsonable(value) for key, value in payload.items()}
    if isinstance(payload, list):
        return [to_jsonable(value) for value in payload]
    if isinstance(payload, tuple):
        return [to_jsonable(value) for value in payload]
    return payload


def print_json(payload: object) -> None:
    print(json.dumps(to_jsonable(payload), indent=2, default=str))


def main() -> int:
    args = build_parser().parse_args()
    config = load_strategy_config(args.config_file)
    credentials = resolve_credentials(args.environment, Path(args.credentials_file), profile=args.profile)
    session, _ = login_v2(credentials.base_url, credentials.api_key, credentials.identifier, credentials.password)
    adapter = IGPhase1DemoAdapter(session, args.epic, config)

    if args.command == "status":
        print_json(adapter.reconcile())
        return 0

    if args.command == "market-defaults":
        print_json({
            "epic": args.epic,
            "currency_code": adapter.default_currency_code(),
            "expiry": adapter.default_expiry(),
            "strategy_config": config,
        })
        return 0

    if args.command == "place-working-order":
        direction = "BUY" if args.side == "long" else "SELL"
        plan = BrokerWorkingOrder(
            deal_id=None,
            direction=direction,
            entry_level=args.entry_price,
            stop_level=args.stop_price,
            limit_level=args.limit_price,
            size=args.size,
            status="planned",
        )
        if not args.enable_demo_execution:
            print_json({"dry_run": True, "plan": plan, "config": config})
            return 0
        print_json(adapter.place_entry_working_order(plan, currency_code=args.currency_code, expiry=args.expiry))
        return 0

    if args.command == "cancel-working-order":
        require_execution_enabled(args)
        print_json(adapter.cancel_working_order(args.deal_id))
        return 0

    if args.command == "amend-position":
        require_execution_enabled(args)
        plan = Phase1ProtectionPlan(stop_level=args.stop_level, limit_level=args.limit_level)
        print_json(adapter.amend_position_protection(args.deal_id, plan))
        return 0

    if args.command == "close-position":
        require_execution_enabled(args)
        direction = "SELL" if args.side == "long" else "BUY"
        print_json(adapter.close_position_market(args.deal_id, direction, args.size, expiry=args.expiry))
        return 0

    raise SystemExit(f"Unsupported command: {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import argparse
import csv
import json
import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean
from typing import Any
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

try:
    import keyring
except ImportError:  # pragma: no cover - dependency may be absent on some machines
    keyring = None


IG_DATETIME_FORMAT = "%Y-%m-%d %H:%M:%S"
DEFAULT_CREDENTIALS_FILE = Path(__file__).resolve().parent.parent / "apikey.env"
DEFAULT_KEYRING_SERVICE = "KC Trading IG"
DEFAULT_KEYRING_PROFILE = os.getenv("IG_PROFILE", "primary").strip() or "primary"
DEFAULT_DATA_ENVIRONMENT = os.getenv("IG_DATA_ENVIRONMENT", "live").strip().lower() or "live"
DEFAULT_BASE_URLS = {
    "demo": "https://demo-api.ig.com/gateway/deal",
    "live": "https://api.ig.com/gateway/deal",
}
SECRET_FILE_KEYS = {
    "DEMO_API_KEY",
    "LIVE_API_KEY",
    "IG_API_KEY",
    "IG_DEMO_API_KEY",
    "IG_LIVE_API_KEY",
    "USERNAME",
    "IG_IDENTIFIER",
    "PASSWORD",
    "IG_PASSWORD",
}


@dataclass
class IGSession:
    base_url: str
    api_key: str
    cst: str
    security_token: str


@dataclass
class IGCredentials:
    environment: str
    api_key: str
    identifier: str
    password: str
    base_url: str
    source: str


def normalize_profile(profile: str | None) -> str:
    value = (profile or DEFAULT_KEYRING_PROFILE).strip()
    return value or "primary"


def get_keyring_service(profile: str | None = None) -> str:
    base_service = os.getenv("IG_KEYRING_SERVICE", DEFAULT_KEYRING_SERVICE)
    normalized_profile = normalize_profile(profile)
    if normalized_profile.lower() == "primary":
        return base_service
    return f"{base_service} [{normalized_profile}]"


def parse_simple_env_file(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}

    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        normalized_key = key.strip().upper()
        normalized_value = value.strip()
        if len(normalized_value) >= 2 and normalized_value[0] == normalized_value[-1] and normalized_value[0] in {"'", '"'}:
            normalized_value = normalized_value[1:-1]
        values[normalized_key] = normalized_value

    return values


def get_keyring_secret(secret_name: str, profile: str | None = None) -> str | None:
    if keyring is None:
        return None

    try:
        value = keyring.get_password(get_keyring_service(profile), secret_name)
    except Exception:
        return None
    return value or None


def lookup_value(
    file_values: dict[str, str],
    env_names: tuple[str, ...] = (),
    keyring_names: tuple[str, ...] = (),
    file_names: tuple[str, ...] = (),
    profile: str | None = None,
) -> tuple[str | None, str | None]:
    for name in env_names:
        value = os.getenv(name)
        if value:
            return value, f"environment variable {name}"

    service = get_keyring_service(profile)
    for name in keyring_names:
        value = get_keyring_secret(name, profile=profile)
        if value:
            return value, f"Windows Credential Manager {service}/{name}"

    for name in file_names:
        value = file_values.get(name)
        if value:
            return value, f"credentials file key {name}"

    return None, None


def require_value(
    label: str,
    file_values: dict[str, str],
    *,
    env_names: tuple[str, ...] = (),
    keyring_names: tuple[str, ...] = (),
    file_names: tuple[str, ...] = (),
    profile: str | None = None,
) -> tuple[str, str]:
    value, source = lookup_value(
        file_values,
        env_names=env_names,
        keyring_names=keyring_names,
        file_names=file_names,
        profile=profile,
    )
    if value and source:
        return value, source
    options = ", ".join(dict.fromkeys([*env_names, *keyring_names, *file_names]))
    raise SystemExit(f"Missing required {label}. Set one of: {options}")


def normalize_base_url(value: str) -> str:
    normalized = value.strip().rstrip("/")
    if normalized.endswith("/session"):
        normalized = normalized[: -len("/session")]
    return normalized


def resolve_base_url(environment: str, file_values: dict[str, str]) -> tuple[str, str]:
    aliases_by_environment = {
        "demo": {
            "env": ("IG_DEMO_BASE_URL", "DEMO_BASE_URL", "IG_DEMO_LOGIN_URL", "DEMO_LOGIN_URL", "IG_LOGIN_URL"),
            "file": ("IG_DEMO_BASE_URL", "DEMO_BASE_URL", "IG_DEMO_LOGIN_URL", "DEMO_LOGIN_URL", "IG_LOGIN_URL", "LOGIN_URL"),
        },
        "live": {
            "env": ("IG_LIVE_BASE_URL", "LIVE_BASE_URL", "IG_LIVE_LOGIN_URL", "LIVE_LOGIN_URL"),
            "file": ("IG_LIVE_BASE_URL", "LIVE_BASE_URL", "IG_LIVE_LOGIN_URL", "LIVE_LOGIN_URL"),
        },
    }
    aliases = aliases_by_environment[environment]
    value, source = lookup_value(file_values, env_names=aliases["env"], file_names=aliases["file"])
    if value and source:
        return normalize_base_url(value), source
    return DEFAULT_BASE_URLS[environment], f"default {environment} endpoint"


def resolve_credentials(
    environment: str,
    credentials_file: Path | None = None,
    profile: str | None = None,
) -> IGCredentials:
    credentials_path = credentials_file or Path(os.getenv("IG_CREDENTIALS_FILE", DEFAULT_CREDENTIALS_FILE))
    file_values = parse_simple_env_file(credentials_path)
    normalized_profile = normalize_profile(profile)

    api_key, api_key_source = require_value(
        f"{environment} API key",
        file_values,
        env_names=(f"IG_{environment.upper()}_API_KEY", f"{environment.upper()}_API_KEY", "IG_API_KEY"),
        keyring_names=(f"{environment}_api_key", f"ig_{environment}_api_key"),
        file_names=(f"IG_{environment.upper()}_API_KEY", f"{environment.upper()}_API_KEY", "IG_API_KEY"),
        profile=normalized_profile,
    )
    identifier, identifier_source = require_value(
        "IG identifier",
        file_values,
        env_names=("IG_IDENTIFIER",),
        keyring_names=("username", "ig_identifier"),
        file_names=("IG_IDENTIFIER", "USERNAME"),
        profile=normalized_profile,
    )
    password, password_source = require_value(
        "IG password",
        file_values,
        env_names=("IG_PASSWORD",),
        keyring_names=("password", "ig_password"),
        file_names=("IG_PASSWORD", "PASSWORD"),
        profile=normalized_profile,
    )
    base_url, base_url_source = resolve_base_url(environment, file_values)

    return IGCredentials(
        environment=environment,
        api_key=api_key,
        identifier=identifier,
        password=password,
        base_url=base_url,
        source=(
            f"profile {normalized_profile}, api key from {api_key_source}, "
            f"identifier from {identifier_source}, password from {password_source}, "
            f"base URL from {base_url_source}"
        ),
    )


def request_json(
    method: str,
    url: str,
    headers: dict[str, str],
    payload: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, str]]:
    data = None
    request_headers = dict(headers)
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        request_headers.setdefault("Content-Type", "application/json; charset=UTF-8")
    request_headers.setdefault("Accept", "application/json; charset=UTF-8")
    request = Request(url, data=data, headers=request_headers, method=method)
    try:
        with urlopen(request) as response:
            body = response.read().decode("utf-8")
            result = json.loads(body) if body else {}
            response_headers = {key: value for key, value in response.headers.items()}
        return result, response_headers
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        detail: str | dict[str, Any]
        try:
            parsed = json.loads(body) if body else {}
            detail = parsed.get("errorCode") or parsed
        except json.JSONDecodeError:
            detail = body
        raise RuntimeError(f"IG API {exc.code} error for {method} {url}: {detail}") from exc


def parse_ig_datetime(value: str) -> datetime:
    return datetime.strptime(value, IG_DATETIME_FORMAT)


def format_ig_datetime(value: datetime) -> str:
    return value.strftime(IG_DATETIME_FORMAT)


def login_v2(base_url: str, api_key: str, identifier: str, password: str) -> tuple[IGSession, dict[str, Any]]:
    response, response_headers = request_json(
        "POST",
        f"{base_url}/session",
        headers={
            "X-IG-API-KEY": api_key,
            "Version": "2",
        },
        payload={
            "identifier": identifier,
            "password": password,
            "encryptedPassword": False,
        },
    )
    cst = response_headers.get("CST")
    security_token = response_headers.get("X-SECURITY-TOKEN")
    if not cst or not security_token:
        raise SystemExit("IG login succeeded but session tokens were missing from response headers")
    return IGSession(base_url=base_url, api_key=api_key, cst=cst, security_token=security_token), response


def session_headers(session: IGSession, version: str) -> dict[str, str]:
    return {
        "X-IG-API-KEY": session.api_key,
        "CST": session.cst,
        "X-SECURITY-TOKEN": session.security_token,
        "Version": version,
    }


def switch_account(session: IGSession, account_id: str) -> dict[str, Any]:
    response, _ = request_json(
        "PUT",
        f"{session.base_url}/session",
        headers=session_headers(session, "1"),
        payload={
            "accountId": account_id,
            "defaultAccount": False,
        },
    )
    return response


def search_markets(session: IGSession, search_term: str) -> list[dict[str, Any]]:
    response, _ = request_json(
        "GET",
        f"{session.base_url}/markets?searchTerm={quote(search_term, safe='')}",
        headers=session_headers(session, "1"),
    )
    return response.get("markets") or []


def fetch_prices(session: IGSession, epic: str, resolution: str, start: str, end: str) -> list[dict[str, Any]]:
    response, _ = request_json(
        "GET",
        f"{session.base_url}/prices/{quote(epic, safe='')}/{resolution}/{quote(start, safe='')}/{quote(end, safe='')}",
        headers=session_headers(session, "2"),
    )
    allowance = response.get("metadata", {}).get("allowance")
    if allowance:
        remaining = allowance.get("remainingAllowance")
        total = allowance.get("totalAllowance")
        expiry = allowance.get("allowanceExpiry")
        print(f"Historical allowance remaining: {remaining}/{total}, resets in {expiry}s")
    return response.get("prices") or []


def fetch_prices_range(
    session: IGSession,
    epic: str,
    resolution: str,
    start: str,
    end: str,
    chunk_days: int,
) -> list[dict[str, Any]]:
    if chunk_days <= 0:
        return fetch_prices(session, epic, resolution, start, end)

    start_dt = parse_ig_datetime(start)
    end_dt = parse_ig_datetime(end)
    all_prices: list[dict[str, Any]] = []
    current = start_dt
    while current < end_dt:
        chunk_end = min(current + timedelta(days=chunk_days), end_dt)
        chunk_start_text = format_ig_datetime(current)
        chunk_end_text = format_ig_datetime(chunk_end)
        print(f"Fetching chunk: {chunk_start_text} -> {chunk_end_text}")
        chunk_prices = fetch_prices(session, epic, resolution, chunk_start_text, chunk_end_text)
        print(f"Chunk returned {len(chunk_prices)} prices")
        all_prices.extend(chunk_prices)
        current = chunk_end

    deduped: dict[str, dict[str, Any]] = {}
    for item in all_prices:
        key = item.get("snapshotTimeUTC") or item.get("snapshotTime") or json.dumps(item, sort_keys=True)
        deduped[key] = item

    return [deduped[key] for key in sorted(deduped)]


def select_price(price_block: dict[str, Any]) -> float | None:
    last_traded = price_block.get("lastTraded")
    if last_traded is not None:
        return float(last_traded)

    bid = price_block.get("bid")
    ask = price_block.get("ask")
    if bid is not None and ask is not None:
        return mean((float(bid), float(ask)))
    if bid is not None:
        return float(bid)
    if ask is not None:
        return float(ask)
    return None


def normalize_rows(prices: list[dict[str, Any]]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for item in prices:
        timestamp = item.get("snapshotTimeUTC")
        if timestamp:
            if not timestamp.endswith("Z"):
                timestamp = f"{timestamp}Z"
        else:
            timestamp = item.get("snapshotTime")
            if timestamp is None:
                continue
            timestamp = timestamp.replace("/", "-").replace(" ", "T") + "Z"

        open_price = select_price(item.get("openPrice") or {})
        high_price = select_price(item.get("highPrice") or {})
        low_price = select_price(item.get("lowPrice") or {})
        close_price = select_price(item.get("closePrice") or {})
        if None in (open_price, high_price, low_price, close_price):
            continue

        rows.append(
            {
                "timestamp": timestamp,
                "open": f"{open_price:.6f}",
                "high": f"{high_price:.6f}",
                "low": f"{low_price:.6f}",
                "close": f"{close_price:.6f}",
            }
        )
    return rows


def write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["timestamp", "open", "high", "low", "close"])
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description="Fetch IG historical prices and normalize them into the CSV schema used by this backtester.")
    parser.add_argument("--environment", choices=["demo", "live"], default=DEFAULT_DATA_ENVIRONMENT, help="IG environment to use (defaults to live for data pulls)")
    parser.add_argument("--profile", default=DEFAULT_KEYRING_PROFILE, help="Credential profile to use from Windows Credential Manager")
    parser.add_argument(
        "--credentials-file",
        default=str(DEFAULT_CREDENTIALS_FILE),
        help="Optional path to a simple key file. Supports USERNAME/PASSWORD plus DEMO_API_KEY and LIVE_API_KEY style entries.",
    )
    parser.add_argument("--account-id", help="Optional IG account ID to switch to after login")
    parser.add_argument("--search-term", help="Optional market search term, for example 'Wall Street' or 'US 30'")
    parser.add_argument("--epic", help="IG market epic. Required unless you only want to search")
    parser.add_argument("--resolution", default="MINUTE_3", help="IG resolution, for example MINUTE_3 or MINUTE_5")
    parser.add_argument("--start", help="Start date in IG format yyyy-MM-dd HH:mm:ss")
    parser.add_argument("--end", help="End date in IG format yyyy-MM-dd HH:mm:ss")
    parser.add_argument("--chunk-days", type=int, default=0, help="Split dense historical downloads into chunks of this many days")
    parser.add_argument("--output", help="CSV output path for normalized OHLC data")
    args = parser.parse_args()

    if not args.search_term and not args.epic:
        parser.error("Provide --epic to fetch prices, or --search-term to discover matching markets")
    if args.epic and (not args.start or not args.end or not args.output):
        parser.error("Fetching prices requires --start, --end, and --output")

    credentials = resolve_credentials(args.environment, Path(args.credentials_file), profile=args.profile)
    print(f"Using IG credentials for {args.environment} ({credentials.source})")

    session, login_response = login_v2(credentials.base_url, credentials.api_key, credentials.identifier, credentials.password)
    print(f"Logged into IG {args.environment}. Current account: {login_response.get('currentAccountId')}")

    if args.account_id:
        switch_response = switch_account(session, args.account_id)
        print(f"Switched active IG account to: {switch_response.get('currentAccountId', args.account_id)}")

    if args.search_term:
        markets = search_markets(session, args.search_term)
        if not markets:
            print(f"No markets found for search term: {args.search_term}")
        else:
            print(f"Found {len(markets)} markets for '{args.search_term}':")
            for market in markets:
                instrument = market.get('instrumentName') or market.get('instrumentType') or 'Unknown instrument'
                epic = market.get('epic') or 'UNKNOWN_EPIC'
                expiry = market.get('expiry') or '-'
                market_status = market.get('marketStatus') or '-'
                print(f"- {epic} | {instrument} | expiry={expiry} | status={market_status}")

    if args.epic:
        prices = fetch_prices_range(session, args.epic, args.resolution, args.start, args.end, args.chunk_days)
        rows = normalize_rows(prices)
        output_path = Path(args.output)
        write_csv(output_path, rows)
        print(f"Wrote {len(rows)} rows to {output_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

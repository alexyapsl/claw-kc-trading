from __future__ import annotations

import argparse
import shutil
from pathlib import Path

import keyring

from trading.fetch_ig_prices import (
    DEFAULT_CREDENTIALS_FILE,
    DEFAULT_KEYRING_PROFILE,
    SECRET_FILE_KEYS,
    get_keyring_service,
    normalize_profile,
    parse_simple_env_file,
)

KEYRING_SECRET_NAMES = {
    "DEMO_API_KEY": "demo_api_key",
    "LIVE_API_KEY": "live_api_key",
    "USERNAME": "username",
    "PASSWORD": "password",
    "IG_DEMO_API_KEY": "demo_api_key",
    "IG_LIVE_API_KEY": "live_api_key",
    "IG_IDENTIFIER": "ig_identifier",
    "IG_PASSWORD": "ig_password",
}


def render_non_secret_env(file_values: dict[str, str], service: str) -> str:
    retained = [(key, value) for key, value in file_values.items() if key not in SECRET_FILE_KEYS]
    lines = [
        f"# IG secrets were migrated into Windows Credential Manager service: {service}",
        "# This file should keep only non-secret settings.",
    ]
    if retained:
        lines.append("")
        for key, value in retained:
            escaped = value.replace("'", "\\'")
            lines.append(f"{key.lower()} = '{escaped}'")
    else:
        lines.append("")
        lines.append("# Add non-secret overrides here, for example:")
        lines.append("# login_url = 'https://demo-api.ig.com/gateway/deal/session'")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Store IG credentials in Windows Credential Manager and optionally strip them from the local file.")
    parser.add_argument("--credentials-file", default=str(DEFAULT_CREDENTIALS_FILE), help="Path to the local key file to migrate")
    parser.add_argument("--profile", default=DEFAULT_KEYRING_PROFILE, help="Credential profile name to store under")
    parser.add_argument("--service", help="Explicit Windows Credential Manager service name override")
    parser.add_argument("--strip-file", action="store_true", help="After storing secrets, keep only non-secret values in the file")
    args = parser.parse_args()

    normalized_profile = normalize_profile(args.profile)
    service = args.service or get_keyring_service(normalized_profile)

    path = Path(args.credentials_file)
    file_values = parse_simple_env_file(path)
    if not file_values:
        raise SystemExit(f"No credentials found in {path}")

    stored_names: list[str] = []
    for file_key, secret_name in KEYRING_SECRET_NAMES.items():
        value = file_values.get(file_key)
        if not value:
            continue
        keyring.set_password(service, secret_name, value)
        stored_names.append(secret_name)

    if not stored_names:
        raise SystemExit(f"No secret values found in {path}")

    print(f"Stored {len(stored_names)} secret entries in Windows Credential Manager service '{service}' (profile={normalized_profile})")
    for name in stored_names:
        print(f"- {name}")

    if args.strip_file:
        backup_path = path.with_suffix(path.suffix + ".bak")
        shutil.copy2(path, backup_path)
        path.write_text(render_non_secret_env(file_values, service), encoding="utf-8")
        print(f"Backed up original file to {backup_path}")
        print(f"Stripped secrets from {path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

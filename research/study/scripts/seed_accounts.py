#!/usr/bin/env python3
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import create_app
from study.db import get_db, init_db
from study.seed import append_credentials, ensure_participant_accounts, seed_accounts, write_credentials


def main():
    parser = argparse.ArgumentParser(description="Create CHI27 study accounts")
    parser.add_argument("--participants", type=int, default=20)
    parser.add_argument("--ensure", action="store_true", help="Add missing participant accounts only")
    parser.add_argument("--output", default=str(ROOT / "instance" / "account_credentials.csv"))
    args = parser.parse_args()
    destination = Path(args.output)
    app = create_app()
    with app.app_context():
        init_db(get_db())
        if args.ensure:
            created = ensure_participant_accounts(get_db(), args.participants)
            if created:
                append_credentials(destination, created)
            print(f"Added {len(created)} accounts; credentials: {destination}")
            for username, _password, role in created:
                print(f"{username}\t{role}")
            return
        if destination.exists():
            raise SystemExit(f"Credential file already exists: {destination}")
        existing = get_db().execute("SELECT COUNT(*) count FROM users").fetchone()["count"]
        if existing:
            raise SystemExit("Users already exist; refusing to replace credentials.")
        credentials = seed_accounts(get_db(), args.participants)
        write_credentials(destination, credentials)
    print(f"Created {len(credentials)} accounts; credentials: {destination}")


if __name__ == "__main__":
    main()


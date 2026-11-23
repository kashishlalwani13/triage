"""Check that this computer can reach the Supabase database.

Run from the project folder:  python src/check_connection.py
It never prints DATABASE_URL, because that string contains the password.
"""

import os
import sys

import psycopg
from dotenv import dotenv_values, load_dotenv


def get_database_url() -> str:
    # Read .env so the password stays out of the code.
    # override=True: .env wins over a stale copy of DATABASE_URL already set in the terminal
    # (VS Code can load .env into new terminals, and that copy doesn't update when .env changes).
    # TRIAGE_ENV_FILE lets you point at another file, e.g. a second Supabase project for testing the setup:
    #   TRIAGE_ENV_FILE=.env.test python src/setup_database.py
    env_file = os.getenv("TRIAGE_ENV_FILE", ".env")
    if env_file != ".env" and not os.path.exists(env_file):
        # Never fall back silently: that would run against the main database by mistake.
        sys.exit(f"TRIAGE_ENV_FILE points to {env_file}, but that file doesn't exist. Nothing was run.")
    if env_file != ".env" and not dotenv_values(env_file).get("DATABASE_URL"):
        # Same danger: without the label, the terminal's own DATABASE_URL (the main database) would be used.
        sys.exit(f"{env_file} has no line starting with DATABASE_URL=  Nothing was run.")
    load_dotenv(env_file, override=True)
    url = os.getenv("DATABASE_URL")
    if not url:
        sys.exit("DATABASE_URL is missing. Copy .env.example to .env and fill it in.")
    return url


def main() -> None:
    url = get_database_url()
    try:
        with psycopg.connect(url, connect_timeout=10) as conn:
            answer = conn.execute("select 1").fetchone()[0]
            version = conn.execute("show server_version").fetchone()[0]
    except psycopg.OperationalError as error:
        # Usually a wrong password, a typo in the URL, or no internet.
        sys.exit(f"Could not connect to the database:\n{error}")

    print(f"Connected. select 1 returned: {answer}")
    print(f"PostgreSQL version: {version}")


if __name__ == "__main__":
    main()

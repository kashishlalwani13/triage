"""The escalation clock: every few seconds, page the next level for overdue STAT requests.

Run:  python src/escalation_clock.py          (keeps running; stop with Ctrl + C)
      python src/escalation_clock.py --once   (one check, then exit)
A database trigger can't do this job: triggers react to changes, and time passing is not a change.
The ladder logic itself lives in sql/escalation.sql; this file only rings the bell.
"""

import sys
import time

import psycopg

from check_connection import get_database_url

CHECK_EVERY_SECONDS = 5


def check_once(conn) -> int:
    """Ask the database to escalate anything overdue. Returns how many pages were sent."""
    return conn.execute("select escalate_stat_requests()").fetchone()[0]


def main() -> None:
    run_once = "--once" in sys.argv

    # autocommit: each check is saved immediately, so pages show up in the app right away.
    with psycopg.connect(get_database_url(), autocommit=True) as conn:
        print(f"Escalation clock running, checking every {CHECK_EVERY_SECONDS}s. Stop with Ctrl + C.")
        try:
            while True:
                sent = check_once(conn)
                if sent or run_once:
                    print(f"{time.strftime('%H:%M:%S')}  pages sent: {sent}")
                if run_once:
                    break
                time.sleep(CHECK_EVERY_SECONDS)
        except KeyboardInterrupt:
            print("\nClock stopped.")


if __name__ == "__main__":
    main()

"""Copy config/settings.yaml into the settings table, so rules written in SQL can read them.

Run:  python src/sync_settings.py   (after sql/schema.sql, and again whenever settings.yaml changes)
The YAML file is the source of truth; the table is only a copy. Each run replaces the whole copy.
"""

import pandas as pd
import psycopg
import yaml

from check_connection import get_database_url

SETTINGS_PATH = "config/settings.yaml"


def flatten(section: dict, prefix: str = "") -> dict[str, str]:
    """Turn nested YAML into flat text keys, e.g. approval -> regular_limit_usd becomes 'approval.regular_limit_usd'."""
    flat = {}
    for name, value in section.items():
        key = f"{prefix}{name}"
        if isinstance(value, dict):
            flat.update(flatten(value, prefix=f"{key}."))
        elif isinstance(value, list):
            flat[key] = ",".join(str(v) for v in value)   # [1, 2, 4] -> '1,2,4'
        elif isinstance(value, bool):
            flat[key] = str(value).lower()                 # True -> 'true', which Postgres reads as a boolean
        else:
            flat[key] = str(value)
    return flat


def main() -> None:
    with open(SETTINGS_PATH) as f:
        settings = flatten(yaml.safe_load(f))

    # One transaction: delete the old copy and write the new one together, so the
    # table is never half-updated, and a rule removed from the YAML disappears here too.
    with psycopg.connect(get_database_url()) as conn:
        conn.execute("delete from settings")
        for key, value in settings.items():
            conn.execute("insert into settings (key, value) values (%s, %s)", (key, value))

    print(pd.DataFrame(settings.items(), columns=["key", "value"]).to_string(index=False))
    print(f"Synced {len(settings)} settings from {SETTINGS_PATH}")


if __name__ == "__main__":
    main()

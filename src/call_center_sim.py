"""Simulate the same week of supply requests through two paths and store the results for the dashboard.

Run:  python src/call_center_sim.py      (after sql/call_center_sim.sql and python src/sync_settings.py)

- Call-center path (the process Triage replaces): the nurse phones, waits in a queue for an agent (fewer agents
  after hours, STAT calls answered first), and the agent types the request "on behalf of" the nurse, sometimes
  wrongly (wrong item, unit or quantity).
- Direct path: the nurse fills in the form. Item and unit come from the catalog, so they can't be mistyped.

Fair comparison: each simulated request gets ONE fulfilment time, used on both paths (common random numbers),
so any difference comes only from the phone step. The direct path's system time (submit to ERP) is measured from
this system's integration log. Everything on the phone side is an assumption in config/settings.yaml
(call_center_sim): these results illustrate those assumptions, they don't measure a real call center.
"""

import heapq
import random
import statistics

import psycopg
import yaml

from check_connection import get_database_url

SETTINGS_PATH = "config/settings.yaml"
TYPES = {"stat": "STAT", "emergency_replenishment": "EMERGENCY_REPLENISHMENT", "regular": "REGULAR"}
MINUTES_PER_DAY = 24 * 60


def load_settings() -> dict:
    with open(SETTINGS_PATH) as f:
        settings = yaml.safe_load(f)
    return {"sim": settings["call_center_sim"], "targets": settings["targets_min"], "hours": settings["business_hours"]}


WORKER_POLL_SECONDS = 5   # src/erp_worker.py checks the outbox this often, so a new request waits half that on average


def measured_system_minutes(conn) -> float:
    """Median minutes the integration takes once a request is picked up: first attempt to the successful one
    (including any retries), measured from this system's real log, plus the worker's average pickup wait.
    Not "saved to sent": requests saved before the worker existed waited days in the outbox, which says nothing
    about the system."""
    value = conn.execute(
        """
        select percentile_cont(0.5) within group (order by extract(epoch from ok.attempted_at - first.attempted_at))
        from integration_log ok
        join lateral (select min(attempted_at) as attempted_at from integration_log f
                      where f.request_id = ok.request_id) first on true
        where ok.succeeded
        """
    ).fetchone()[0]
    seconds = (float(value) if value is not None else 1.0) + WORKER_POLL_SECONDS / 2
    return seconds / 60


def is_business_hours(minute: float, start_hour: int, end_hour: int) -> bool:
    """Minute 0 is Monday 00:00 of the simulated week."""
    day = int(minute // MINUTES_PER_DAY) % 7
    hour = (minute % MINUTES_PER_DAY) / 60
    return day < 5 and start_hour <= hour < end_hour


def make_requests(sim: dict, start_hour: int, end_hour: int, rng: random.Random) -> list[dict]:
    """The simulated week of needs, shared by both paths: when, what type, and how long fulfilment takes."""
    business_minutes = [m for m in range(sim["days"] * MINUTES_PER_DAY) if is_business_hours(m, start_hour, end_hour)]
    other_minutes = [m for m in range(sim["days"] * MINUTES_PER_DAY) if not is_business_hours(m, start_hour, end_hour)]
    types, weights = list(sim["type_mix"]), list(sim["type_mix"].values())
    requests = []
    for number in range(1, sim["requests_per_day"] * sim["days"] + 1):
        pool = business_minutes if rng.random() < sim["business_hours_share"] else other_minutes
        kind = rng.choices(types, weights=weights)[0]
        low, high = sim["fulfil_min"][kind]
        requests.append({"no": number, "type": kind, "needed_at": rng.choice(pool) + rng.random(),
                         "fulfil": rng.uniform(low, high)})
    return sorted(requests, key=lambda r: r["needed_at"])


def entry_error(sim: dict, path: str, rng: random.Random) -> str | None:
    rates = sim["error_rates"]
    roll = rng.random()
    if path == "CALL_CENTER":
        if roll < rates["wrong_item"]:
            return "WRONG_ITEM"
        roll -= rates["wrong_item"]
        if roll < rates["wrong_uom"]:
            return "WRONG_UOM"
        roll -= rates["wrong_uom"]
    return "WRONG_QUANTITY" if roll < rates["wrong_quantity"] else None


def simulate_call_center(requests: list[dict], sim: dict, start_hour: int, end_hour: int,
                         rng: random.Random) -> dict[int, float]:
    """Minute by minute: callers join the queue; each free agent on shift takes the next call, STAT first.
    Returns, per request, the minute the agent finishes typing it in (the request then exists in the system)."""
    agents_free_at = [0.0] * sim["agents_business_hours"]   # agent 0 works around the clock, the others days only
    waiting: list[tuple] = []                                # (0 for STAT else 1, arrival minute, request number)
    entered_at, upcoming = {}, list(requests)
    end = sim["days"] * MINUTES_PER_DAY + 24 * 60            # leave time to clear the queue
    for minute in range(int(end)):
        while upcoming and upcoming[0]["needed_at"] < minute + 1:
            r = upcoming.pop(0)
            heapq.heappush(waiting, (0 if r["type"] == "stat" else 1, r["needed_at"], r["no"]))
        on_shift = sim["agents_business_hours"] if is_business_hours(minute, start_hour, end_hour) else sim["agents_after_hours"]
        for agent in range(on_shift):
            if waiting and agents_free_at[agent] <= minute:
                _, arrived, number = heapq.heappop(waiting)
                start = max(minute, arrived)
                done = start + rng.uniform(*sim["call_handle_min"])
                agents_free_at[agent] = done
                entered_at[number] = done
    return entered_at


def main() -> None:
    settings = load_settings()
    sim, targets = settings["sim"], settings["targets"]
    start_hour = int(settings["hours"]["start"][:2])
    end_hour = int(settings["hours"]["end"][:2])
    rng = random.Random(sim["seed"])

    with psycopg.connect(get_database_url()) as conn:   # one transaction: the old results are replaced, or nothing
        system_min = measured_system_minutes(conn)
        requests = make_requests(sim, start_hour, end_hour, rng)
        phone_entered = simulate_call_center(requests, sim, start_hour, end_hour, rng)

        conn.execute("delete from call_center_sim_results")
        rows = []
        for r in requests:
            for path in ("DIRECT", "CALL_CENTER"):
                if path == "DIRECT":
                    to_erp = rng.uniform(*sim["direct_entry_min"]) + system_min
                else:
                    to_erp = phone_entered[r["no"]] - r["needed_at"] + system_min
                target = targets[r["type"]]
                rows.append((r["no"], TYPES[r["type"]], path, not is_business_hours(r["needed_at"], start_hour, end_hour),
                             round(r["needed_at"], 2), round(to_erp, 2), round(r["fulfil"], 2), target,
                             to_erp + r["fulfil"] <= target, entry_error(sim, path, rng)))
        with conn.cursor() as cursor:   # one batched round trip instead of one per row
            cursor.executemany(
                """insert into call_center_sim_results (request_no, request_type, path, after_hours, needed_at_min,
                       minutes_to_erp, fulfil_min, target_min, target_met, entry_error)
                   values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                rows)

    print(f"Simulated {len(requests)} requests x 2 paths. Direct path system time (measured): {system_min:.2f} min.")
    stat_phone = [phone_entered[r["no"]] - r["needed_at"] for r in requests if r["type"] == "stat"]
    print(f"Median STAT wait + call on the phone path: {statistics.median(stat_phone):.1f} min (assumption-driven).")
    print("Compare the paths: python src/run_sql.py sql/checks/path_comparison.sql")


if __name__ == "__main__":
    main()

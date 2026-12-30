"""Decides whether this scheduled start should do the work, and waits for the right moment.

GitHub schedules run on UTC, often start late and are sometimes dropped, while the target is
7am in London all year. So the workflow is set to start many times each morning. The first
start between 05:00 and 09:59 in London waits for START and does the work. Later ones see that
this morning's page is already built and stop.
"""
import datetime as dt
import sys
import time
from zoneinfo import ZoneInfo

LONDON = ZoneInfo("Europe/London")
START = (6, 50)  # Seoul and Tokyo have closed by then in winter, and it leaves time before 7


def should_run(now: dt.datetime, last_built: str | None) -> bool:
    local = now.astimezone(LONDON)
    if not 5 <= local.hour <= 9 or local.weekday() > 4:
        return False
    if last_built:
        prev = dt.datetime.fromisoformat(last_built).astimezone(LONDON)
        if prev.date() == local.date() and prev.hour >= 6:
            return False
    return True


if __name__ == "__main__":
    now = dt.datetime.now(dt.timezone.utc)
    if not should_run(now, sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] else None):
        print("skip")
        sys.exit(0)
    local = now.astimezone(LONDON)
    gap = (local.replace(hour=START[0], minute=START[1], second=0, microsecond=0) - local).total_seconds()
    if gap > 0:
        print(f"waiting {gap / 60:.0f} minutes", file=sys.stderr)
        time.sleep(gap)
    print("run")

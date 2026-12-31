"""Decides whether this scheduled start should do the work, and waits for the right moment.

GitHub schedules run on UTC, often start late and are sometimes dropped, while the target is
7am in London all year. So the workflow is set to start many times each morning. The first
start after 05:00 in London waits for START and does the work. Later ones see that this morning's
page is already built and stop, except for one refresh in the afternoon.
"""
import datetime as dt
import sys
import time
from zoneinfo import ZoneInfo

LONDON = ZoneInfo("Europe/London")
START = (6, 50)  # Seoul and Tokyo have closed by then in winter, and it leaves time before 7


AFTERNOON = 15  # US data is out by then, so a second update adds the day's printed figures


def decide(now: dt.datetime, last_built: str | None) -> str:
    """'run' = the day's main update, with the email. 'refresh' = afternoon update, no email. 'skip' = nothing to do."""
    local = now.astimezone(LONDON)
    if not 5 <= local.hour <= 20 or local.weekday() > 4:
        return "skip"
    prev = dt.datetime.fromisoformat(last_built).astimezone(LONDON) if last_built else None
    if prev is None or prev.date() != local.date() or prev.hour < 6:
        return "run"  # also covers a morning start that GitHub delivered hours late
    return "refresh" if local.hour >= AFTERNOON and prev.hour < AFTERNOON else "skip"


if __name__ == "__main__":
    now = dt.datetime.now(dt.timezone.utc)
    verdict = decide(now, sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] else None)
    if verdict == "run":
        local = now.astimezone(LONDON)
        gap = (local.replace(hour=START[0], minute=START[1], second=0, microsecond=0) - local).total_seconds()
        if gap > 0:
            print(f"waiting {gap / 60:.0f} minutes", file=sys.stderr)
            time.sleep(gap)
    print(verdict)

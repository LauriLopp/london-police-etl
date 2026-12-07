"""Ajastuse arvutamise testid."""

from datetime import datetime, timezone

from etl import scheduler
from etl.scheduler import after_failure, next_monthly_run


def dt(*a):
    return datetime(*a, tzinfo=timezone.utc)


def test_before_run_time_runs_same_month():
    assert next_monthly_run(dt(2026, 12, 1, 5, 0), day=1, hour=6) == dt(2026, 12, 1, 6, 0)


def test_after_run_time_runs_next_month():
    assert next_monthly_run(dt(2026, 12, 1, 6, 0), day=1, hour=6) == dt(2027, 1, 1, 6, 0)
    assert next_monthly_run(dt(2026, 6, 15, 12, 0), day=1, hour=6) == dt(2026, 7, 1, 6, 0)


def test_failure_retry_wait_doubles():
    now = dt(2026, 12, 7, 10, 0)
    waits = [(after_failure(now, n, max_retries=5, retry_seconds=300) - now).total_seconds() / 60
             for n in range(1, 6)]
    assert waits == [5, 10, 20, 40, 80]


def test_failure_after_limit_waits_for_schedule(monkeypatch):
    # Kordused otsas: järgmine katse on igakuisel ajastatud ajal.
    monkeypatch.setattr(scheduler, "INTERVAL_SECONDS", 0)
    now = dt(2026, 12, 7, 10, 0)
    assert after_failure(now, 6, max_retries=5) == next_monthly_run(now)

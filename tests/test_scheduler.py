"""Ajastuse arvutamise testid."""

from datetime import datetime, timezone

from etl.scheduler import next_monthly_run


def dt(*a):
    return datetime(*a, tzinfo=timezone.utc)


def test_before_run_time_runs_same_month():
    assert next_monthly_run(dt(2026, 12, 1, 5, 0), day=1, hour=6) == dt(2026, 12, 1, 6, 0)


def test_after_run_time_runs_next_month():
    assert next_monthly_run(dt(2026, 12, 1, 6, 0), day=1, hour=6) == dt(2027, 1, 1, 6, 0)
    assert next_monthly_run(dt(2026, 6, 15, 12, 0), day=1, hour=6) == dt(2026, 7, 1, 6, 0)

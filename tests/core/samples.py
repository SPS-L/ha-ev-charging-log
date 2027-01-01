"""The hand-worked case used by several tests."""

from datetime import UTC, date, datetime, timedelta

from custom_components.ev_charging_log.core.models import Price, Record

T0 = datetime(2027, 1, 4, 18, tzinfo=UTC)
PRICES = [Price(date(2026, 1, 1), 0.3, 0.0)]


def home(name, day, km, start, end, kwh=None, solar=0.0, intensity=1000, **extra):
    """A home charge. Without kwh it uses 0.6 kWh per point gained."""
    if kwh is None:
        kwh = 0.6 * (end - start) if None not in (start, end) else 6.0
    when = T0 + timedelta(days=day)
    grid = kwh * (1 - solar)
    return Record(
        id=name, kind="home", start=when, end=when + timedelta(hours=6),
        energy_kwh=kwh, solar_kwh=kwh * solar, grid_kwh=grid, co2_g=grid * intensity,
        charging_hours=6, km=km, start_pct=start, end_pct=end, **extra,
    )


def external(name, day, start, end, **extra):
    when = T0 + timedelta(days=day)
    return Record(id=name, kind="external", start=when, end=when, start_pct=start, end_pct=end, **extra)


A = home("A", 0, 45000, 20, 80)
B = home("B", 3, 45200, 40, 80, solar=1.0)
C = home("C", 6, 45400, 50, None, kwh=0.0)

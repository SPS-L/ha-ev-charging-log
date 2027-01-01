import json
from datetime import UTC, datetime, timedelta

from custom_components.ev_charging_log.core.models import LARGE_GAP, Record

T0 = datetime(2027, 1, 1, tzinfo=UTC)
T1 = T0 + timedelta(hours=9)


def test_record_survives_json_round_trip():
    r = Record(id="a", kind="home", start=T0, end=T1, energy_kwh=36.0, solar_kwh=0.0,
               grid_kwh=36.0, co2_g=36000.0, km=45000, start_pct=20, end_pct=80,
               flags={LARGE_GAP}, original={"km": 54000})
    assert Record.from_json(json.loads(json.dumps(r.to_json()))) == r
    assert r.pct_gained == 60


def test_pct_gained_is_unknown_when_a_value_is_missing():
    assert Record(id="a", kind="home", start=T0, start_pct=20).pct_gained is None

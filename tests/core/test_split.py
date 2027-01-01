import json
from datetime import UTC, datetime, timedelta

import pytest

from custom_components.ev_charging_log.core.split import SplitAccumulator, grid_power

T0 = datetime(2027, 1, 1, tzinfo=UTC)
HOUR = timedelta(hours=1)
MINUTE = timedelta(minutes=1)


@pytest.mark.parametrize(
    "policy,expected",
    [("house_first", 2000), ("proportional", 4000 * 2 / 6), ("car_first", 0)],
)
def test_policies(policy, expected):
    # PV 4 kW, house 2 kW, car 4 kW, so 2 kW are imported.
    assert grid_power(policy, 4000, 2000, 4000) == pytest.approx(expected)


def test_export_and_night_noise():
    assert grid_power("house_first", 4000, -500, 6500) == 0
    assert grid_power("proportional", 4000, 6900, -1.4) == 4000


def test_shares_are_applied_to_metered_energy():
    a = SplitAccumulator("house_first", solar_co2=0)
    a.power(T0, 4000, 2000, 4000, 1000)
    a.power(T0 + HOUR, 4000, 2000, 4000, 1000)
    a.energy(T0 + HOUR, 4.2)
    assert (a.grid_kwh, a.solar_kwh, a.co2_g) == pytest.approx((2.1, 2.1, 2100))
    assert a.charging_hours == pytest.approx(1)


def test_solar_co2_setting():
    a = SplitAccumulator("house_first", solar_co2=40)
    a.power(T0, 4000, 2000, 4000, 1000)
    a.energy(T0 + HOUR, 4.0)
    assert a.co2_g == pytest.approx(2080)


def test_gap_uses_last_share_and_is_counted():
    a = SplitAccumulator("house_first", solar_co2=0)
    a.power(T0, 4000, 1000, 4000, 1000)
    a.energy(T0 + MINUTE, 0.1)
    a.power(T0 + MINUTE, None, None, None, None)
    a.energy(T0 + 11 * MINUTE, 0.6)
    assert a.gap_kwh == pytest.approx(0.6)
    assert a.grid_kwh == pytest.approx(0.175)


def test_missing_intensity_uses_last_value():
    a = SplitAccumulator("house_first", solar_co2=0)
    a.power(T0, 4000, 4000, 0, 900)
    a.power(T0 + MINUTE, 4000, 4000, 0, None)
    a.energy(T0 + 2 * MINUTE, 1.0)
    assert a.co2_g == pytest.approx(900)


def test_co2_is_unknown_while_no_intensity_was_ever_seen():
    a = SplitAccumulator("house_first", solar_co2=0)
    a.power(T0, 4000, 4000, 0, None)
    a.energy(T0 + MINUTE, 1.0)
    assert a.co2_g is None


def test_price_sensor_cost():
    a = SplitAccumulator("house_first", solar_co2=0)
    a.power(T0, 4000, 2000, 4000, 1000, grid_price=0.3, solar_price=0.1)
    a.energy(T0 + HOUR, 4.0)
    assert a.sensor_cost_eur == pytest.approx(0.8)


def test_no_price_sensor_means_no_cost():
    a = SplitAccumulator("house_first", solar_co2=0)
    a.power(T0, 4000, 2000, 4000, 1000)
    a.energy(T0 + HOUR, 4.0)
    assert a.sensor_cost_eur is None


def test_state_survives_restart():
    a = SplitAccumulator("house_first", solar_co2=0)
    a.power(T0, 4000, 1000, 4000, 1000)
    a.energy(T0 + MINUTE, 1.0)
    b = SplitAccumulator("house_first", 0, json.loads(json.dumps(a.to_json())))
    b.energy(T0 + 2 * MINUTE, 1.0)
    assert b.grid_kwh == pytest.approx(0.5)


def test_intensity_first_seen_between_counter_updates():
    a = SplitAccumulator("house_first", solar_co2=0)
    a.power(T0, 4000, 4000, 0, None)
    a.power(T0 + MINUTE, 4000, 4000, 0, 900)
    a.energy(T0 + 2 * MINUTE, 1.0)
    assert a.co2_g == pytest.approx(900)


def test_open_session_keeps_its_settings_after_a_change():
    a = SplitAccumulator("car_first", solar_co2=40)
    b = SplitAccumulator("house_first", 0, json.loads(json.dumps(a.to_json())))
    assert (b.policy, b.solar_co2) == ("car_first", 40)


def test_price_first_seen_partway_covers_the_whole_session():
    a = SplitAccumulator("house_first", solar_co2=0)
    a.power(T0, 4000, 2000, 4000, 1000)
    a.energy(T0 + HOUR, 4.0)
    a.power(T0 + HOUR, 4000, 2000, 4000, 1000, grid_price=0.3)
    a.power(T0 + HOUR, 4000, 2000, 4000, 1000, grid_price=0.3, solar_price=0.1)
    a.energy(T0 + 2 * HOUR, 4.0)
    assert a.sensor_cost_eur == pytest.approx(4 * 0.3 + 4 * 0.1)


def test_steady_readings_leave_no_gap():
    a = SplitAccumulator("house_first", solar_co2=0)
    a.power(T0, 4000, 4000, 0, 1000)
    # The charger's counter and its power differ by a few percent.
    a.energy(T0 + HOUR, 4.2)
    assert a.gap_kwh == 0

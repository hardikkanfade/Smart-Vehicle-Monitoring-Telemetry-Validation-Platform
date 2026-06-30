from datetime import datetime, timezone
import pytest
from database.models import Telemetry, Alert
from validation.alert_engine import process_alerts, ALERT_OVERSPEED, ALERT_LOW_BATTERY, ALERT_OVERHEATING, ALERT_TIRE_PRESSURE, ALERT_VALIDATION_ERROR

@pytest.fixture
def base_telemetry():
    return Telemetry(
        vehicle_id="VEHICLE_TEST",
        timestamp=datetime.now(timezone.utc),
        speed_kmh=60.0,
        battery_pct=80.0,
        battery_voltage=380.0,
        battery_current=20.0,
        motor_temp_c=65.0,
        cabin_temp_c=22.0,
        gps_lat=37.7749,
        gps_lon=-122.4194,
        rpm=3000,
        tire_pressure_psi=32.0,
        brake_status="released",
        charging_status="not_charging",
        door_lock_status="locked",
        headlight_status="auto",
        network_strength=90,
        vehicle_health_score=98.0
    )

def test_overspeed_trigger_and_resolve(db_session, base_telemetry):
    db_session.add(base_telemetry)
    db_session.commit()

    # 1. Trigger warning overspeed (145 km/h)
    base_telemetry.speed_kmh = 145.0
    alerts = process_alerts(db_session, base_telemetry, is_valid=True, errors=[])
    db_session.commit()

    assert len(alerts) == 1
    assert alerts[0].alert_type == ALERT_OVERSPEED
    assert alerts[0].severity == "WARNING"
    assert alerts[0].is_resolved is False

    # Check database
    db_alert = db_session.query(Alert).filter(Alert.alert_type == ALERT_OVERSPEED).first()
    assert db_alert is not None
    assert db_alert.is_resolved is False

    # 2. Escalate to CRITICAL (165 km/h)
    base_telemetry.speed_kmh = 165.0
    process_alerts(db_session, base_telemetry, is_valid=True, errors=[])
    db_session.commit()

    db_alert = db_session.query(Alert).filter(Alert.alert_type == ALERT_OVERSPEED).first()
    assert db_alert.severity == "CRITICAL"
    assert db_alert.is_resolved is False

    # 3. Auto-resolve (80 km/h)
    base_telemetry.speed_kmh = 80.0
    process_alerts(db_session, base_telemetry, is_valid=True, errors=[])
    db_session.commit()

    db_alert = db_session.query(Alert).filter(Alert.alert_type == ALERT_OVERSPEED).first()
    assert db_alert.is_resolved is True
    assert db_alert.resolved_at is not None

def test_low_battery_trigger(db_session, base_telemetry):
    db_session.add(base_telemetry)
    db_session.commit()

    # Trigger warning low battery (10%)
    base_telemetry.battery_pct = 10.0
    alerts = process_alerts(db_session, base_telemetry, is_valid=True, errors=[])
    db_session.commit()

    assert len(alerts) == 1
    assert alerts[0].alert_type == ALERT_LOW_BATTERY
    assert alerts[0].severity == "WARNING"

    # Trigger critical low battery (3%)
    base_telemetry.battery_pct = 3.0
    process_alerts(db_session, base_telemetry, is_valid=True, errors=[])
    db_session.commit()

    db_alert = db_session.query(Alert).filter(Alert.alert_type == ALERT_LOW_BATTERY).first()
    assert db_alert.severity == "CRITICAL"

def test_motor_overheating(db_session, base_telemetry):
    db_session.add(base_telemetry)
    db_session.commit()

    # Trigger overheating (105°C)
    base_telemetry.motor_temp_c = 105.0
    alerts = process_alerts(db_session, base_telemetry, is_valid=True, errors=[])
    db_session.commit()

    assert len(alerts) == 1
    assert alerts[0].alert_type == ALERT_OVERHEATING
    assert alerts[0].severity == "WARNING"

def test_tire_pressure_alert(db_session, base_telemetry):
    db_session.add(base_telemetry)
    db_session.commit()

    # Low tire pressure (28 PSI)
    base_telemetry.tire_pressure_psi = 28.0
    alerts = process_alerts(db_session, base_telemetry, is_valid=True, errors=[])
    db_session.commit()

    assert len(alerts) == 1
    assert alerts[0].alert_type == ALERT_TIRE_PRESSURE
    assert alerts[0].severity == "WARNING"

def test_validation_error_alert(db_session, base_telemetry):
    db_session.add(base_telemetry)
    db_session.commit()

    # Invalid packet
    alerts = process_alerts(db_session, base_telemetry, is_valid=False, errors=["Speed out of bounds"])
    db_session.commit()

    assert len(alerts) == 1
    assert alerts[0].alert_type == ALERT_VALIDATION_ERROR
    assert alerts[0].severity == "WARNING"
    assert alerts[0].is_resolved is True  # Resolved instantly as it's packet-specific

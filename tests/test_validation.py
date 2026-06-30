import pytest
from validation.engine import validate_telemetry

@pytest.fixture
def base_valid_packet():
    return {
        "vehicle_id": "VEHICLE_TEST",
        "timestamp": "2026-06-30T12:00:00Z",
        "speed_kmh": 60.0,
        "battery_pct": 80.0,
        "battery_voltage": 380.0,
        "battery_current": 20.0,
        "motor_temp_c": 65.0,
        "cabin_temp_c": 22.0,
        "gps_lat": 37.7749,
        "gps_lon": -122.4194,
        "rpm": 3000,
        "tire_pressure_psi": 32.0,
        "brake_status": "released",
        "charging_status": "not_charging",
        "door_lock_status": "locked",
        "headlight_status": "auto",
        "network_strength": 90,
        "vehicle_health_score": 98.0
    }

def test_valid_packet(base_valid_packet):
    is_valid, errors, warnings = validate_telemetry(base_valid_packet)
    assert is_valid is True
    assert len(errors) == 0

def test_missing_required_fields(base_valid_packet):
    # Remove a required field
    del base_valid_packet["speed_kmh"]
    is_valid, errors, warnings = validate_telemetry(base_valid_packet)
    assert is_valid is False
    assert any("Missing required field: 'speed_kmh'" in e for e in errors)

def test_critical_missing_fields(base_valid_packet):
    # Remove vehicle_id
    del base_valid_packet["vehicle_id"]
    is_valid, errors, warnings = validate_telemetry(base_valid_packet)
    assert is_valid is False
    assert any("vehicle_id" in e for e in errors)

def test_out_of_bounds_fields(base_valid_packet):
    # Speed over 160
    base_valid_packet["speed_kmh"] = 185.5
    is_valid, errors, warnings = validate_telemetry(base_valid_packet)
    assert is_valid is False
    assert any("speed_kmh" in e and "out of bounds" in e for e in errors)

def test_invalid_enum_values(base_valid_packet):
    # Invalid brake status
    base_valid_packet["brake_status"] = "somewhat_engaged"
    is_valid, errors, warnings = validate_telemetry(base_valid_packet)
    assert is_valid is False
    assert any("brake_status" in e and "not in allowed set" in e for e in errors)

def test_warnings_generation(base_valid_packet):
    # Low battery should trigger a warning but remain valid
    base_valid_packet["battery_pct"] = 10.0
    is_valid, errors, warnings = validate_telemetry(base_valid_packet)
    assert is_valid is True
    assert len(errors) == 0
    assert any("Low battery level" in w for w in warnings)

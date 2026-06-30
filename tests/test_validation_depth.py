from datetime import datetime, timezone, timedelta
from unittest.mock import patch
import pytest
from mqtt.subscriber import MQTTSubscriber
from database.models import Telemetry, ValidationResult

@pytest.fixture
def subscriber():
    return MQTTSubscriber()

@pytest.fixture
def valid_packet_data():
    return {
        "vehicle_id": "VEHICLE_001",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "speed_kmh": 50.0,
        "battery_pct": 80.0,
        "battery_voltage": 380.0,
        "battery_current": 10.0,
        "motor_temp_c": 50.0,
        "cabin_temp_c": 22.0,
        "gps_lat": 37.7749,
        "gps_lon": -122.4194,
        "rpm": 2500,
        "tire_pressure_psi": 32.0,
        "brake_status": "released",
        "charging_status": "not_charging",
        "door_lock_status": "locked",
        "headlight_status": "auto",
        "network_strength": 95,
        "vehicle_health_score": 99.0
    }

def test_duplicate_packet_detection(db_session, subscriber, valid_packet_data):
    timestamp_str = datetime.now(timezone.utc).isoformat()
    valid_packet_data["timestamp"] = timestamp_str

    with patch("mqtt.subscriber.SessionLocal", return_value=db_session):
        # Ingest first packet (should be valid)
        subscriber.process_telemetry_packet(valid_packet_data)
        
        # Verify first packet exists and is valid
        t1 = db_session.query(Telemetry).filter(Telemetry.vehicle_id == "VEHICLE_001").first()
        assert t1 is not None
        v1 = db_session.query(ValidationResult).filter(ValidationResult.telemetry_id == t1.id).first()
        assert v1.is_valid is True

        # Ingest second packet with same timestamp (should be flagged as duplicate)
        subscriber.process_telemetry_packet(valid_packet_data)
        
        # Verify second packet exists but is invalid
        t_all = db_session.query(Telemetry).filter(Telemetry.vehicle_id == "VEHICLE_001").all()
        assert len(t_all) == 2
        v2 = db_session.query(ValidationResult).filter(ValidationResult.telemetry_id == t_all[1].id).first()
        assert v2.is_valid is False
        assert any("Duplicate packet detected" in err for err in v2.errors)

def test_out_of_order_detection(db_session, subscriber, valid_packet_data):
    base_time = datetime.now(timezone.utc)
    
    # First packet: 12:00:00
    valid_packet_data["timestamp"] = base_time.isoformat()
    
    # Second packet: 11:59:50 (out of order, earlier than first)
    out_of_order_packet = valid_packet_data.copy()
    out_of_order_packet["timestamp"] = (base_time - timedelta(seconds=10)).isoformat()

    with patch("mqtt.subscriber.SessionLocal", return_value=db_session):
        # Ingest first packet
        subscriber.process_telemetry_packet(valid_packet_data)
        
        # Ingest second packet (out of order)
        subscriber.process_telemetry_packet(out_of_order_packet)

        # Verify second packet is invalid
        t_all = db_session.query(Telemetry).filter(Telemetry.vehicle_id == "VEHICLE_001").order_by(Telemetry.id.asc()).all()
        assert len(t_all) == 2
        v2 = db_session.query(ValidationResult).filter(ValidationResult.telemetry_id == t_all[1].id).first()
        assert v2.is_valid is False
        assert any("Out-of-order packet" in err for err in v2.errors)

def test_stale_packet_detection(db_session, subscriber, valid_packet_data):
    # Packet is 70 seconds old (limit is 60 seconds)
    stale_time = datetime.now(timezone.utc) - timedelta(seconds=75)
    valid_packet_data["timestamp"] = stale_time.isoformat()

    with patch("mqtt.subscriber.SessionLocal", return_value=db_session):
        subscriber.process_telemetry_packet(valid_packet_data)

        # Verify packet is invalid and flagged as stale
        t = db_session.query(Telemetry).filter(Telemetry.vehicle_id == "VEHICLE_001").first()
        v = db_session.query(ValidationResult).filter(ValidationResult.telemetry_id == t.id).first()
        assert v.is_valid is False
        assert any("Stale packet" in err for err in v.errors)

def test_future_packet_detection(db_session, subscriber, valid_packet_data):
    # Packet is 10 seconds in the future
    future_time = datetime.now(timezone.utc) + timedelta(seconds=10)
    valid_packet_data["timestamp"] = future_time.isoformat()

    with patch("mqtt.subscriber.SessionLocal", return_value=db_session):
        subscriber.process_telemetry_packet(valid_packet_data)

        # Verify packet is invalid and flagged as future
        t = db_session.query(Telemetry).filter(Telemetry.vehicle_id == "VEHICLE_001").first()
        v = db_session.query(ValidationResult).filter(ValidationResult.telemetry_id == t.id).first()
        assert v.is_valid is False
        assert any("Future packet" in err for err in v.errors)

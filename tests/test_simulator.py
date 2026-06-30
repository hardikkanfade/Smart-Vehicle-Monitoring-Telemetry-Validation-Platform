import pytest
from simulator.simulator import VehicleSimulator

def test_simulator_initialization():
    sim = VehicleSimulator(vehicle_id="TEST_VEH_001")
    assert sim.vehicle_id == "TEST_VEH_001"
    assert sim.speed_kmh == 0.0
    assert sim.battery_pct == 85.0
    assert sim.gps_lat == 37.7749
    assert sim.gps_lon == -122.4194

def test_simulator_state_delta():
    sim = VehicleSimulator(vehicle_id="TEST_VEH_001")
    
    # Run multiple state updates and assert changes are gradual
    previous_speed = sim.speed_kmh
    previous_lat = sim.gps_lat
    
    for _ in range(5):
        sim.update_state()
        
        # Speed change should be within realistic bounds (e.g., max 15 km/h acceleration/deceleration per second)
        speed_diff = abs(sim.speed_kmh - previous_speed)
        assert speed_diff <= 15.0
        
        # If speed > 0, GPS coordinates should change
        if sim.speed_kmh > 0:
            assert sim.gps_lat != previous_lat
            
        previous_speed = sim.speed_kmh
        previous_lat = sim.gps_lat

def test_generate_packet():
    sim = VehicleSimulator(vehicle_id="TEST_VEH_001")
    packet = sim.generate_packet()
    
    # Assert packet is a valid dict with all expected keys
    assert isinstance(packet, dict)
    assert packet["vehicle_id"] == "TEST_VEH_001"
    assert "timestamp" in packet
    
    expected_fields = [
        "speed_kmh", "battery_pct", "battery_voltage", "battery_current",
        "motor_temp_c", "cabin_temp_c", "gps_lat", "gps_lon", "rpm",
        "tire_pressure_psi", "brake_status", "charging_status",
        "door_lock_status", "headlight_status", "network_strength",
        "vehicle_health_score"
    ]
    
    for field in expected_fields:
        assert field in packet
        assert packet[field] is not None

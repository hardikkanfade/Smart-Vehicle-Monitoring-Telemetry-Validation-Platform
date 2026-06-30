from typing import Any, Dict, List, Tuple
from configs.config import settings
from configs.logger import get_logger

logger = get_logger("validation_engine")

# Enum allowed values
ALLOWED_BRAKE_STATUS = {"engaged", "released"}
ALLOWED_CHARGING_STATUS = {"charging", "not_charging", "fault"}
ALLOWED_DOOR_LOCK_STATUS = {"locked", "unlocked"}
ALLOWED_HEADLIGHT_STATUS = {"on", "off", "auto"}

REQUIRED_FIELDS = {
    "vehicle_id",
    "timestamp",
    "speed_kmh",
    "battery_pct",
    "battery_voltage",
    "battery_current",
    "motor_temp_c",
    "cabin_temp_c",
    "gps_lat",
    "gps_lon",
    "rpm",
    "tire_pressure_psi",
    "brake_status",
    "charging_status",
    "door_lock_status",
    "headlight_status",
    "network_strength",
    "vehicle_health_score"
}

def validate_telemetry(data: Dict[str, Any]) -> Tuple[bool, List[str], List[str]]:
    """
    Validates a telemetry packet against range and enum rules.
    Returns:
        is_valid (bool): True if no errors are found.
        errors (list): List of error messages for out-of-bounds or missing fields.
        warnings (list): List of warning messages for borderline/sub-optimal values.
    """
    errors: List[str] = []
    warnings: List[str] = []

    # 1. Check for missing required fields
    for field in REQUIRED_FIELDS:
        if field not in data or data[field] is None:
            errors.append(f"Missing required field: '{field}'")

    if errors:
        # If critical identity fields are missing, we cannot proceed with full validation
        if "vehicle_id" in errors or "timestamp" in errors:
            return False, errors, warnings

    # Helper function for range checking
    def check_range(field_name: str, val: Any, min_val: float, max_val: float):
        if val is None:
            return
        try:
            val_float = float(val)
            if not (min_val <= val_float <= max_val):
                errors.append(
                    f"Field '{field_name}' value {val_float} is out of bounds [{min_val}, {max_val}]"
                )
        except (ValueError, TypeError):
            errors.append(f"Field '{field_name}' has invalid numeric type: {val}")

    # 2. Perform range checks
    check_range("speed_kmh", data.get("speed_kmh"), settings.MIN_SPEED_KMH, settings.MAX_SPEED_KMH)
    check_range("battery_pct", data.get("battery_pct"), settings.MIN_BATTERY_PCT, settings.MAX_BATTERY_PCT)
    check_range("battery_voltage", data.get("battery_voltage"), settings.MIN_BATTERY_VOLTAGE, settings.MAX_BATTERY_VOLTAGE)
    check_range("battery_current", data.get("battery_current"), settings.MIN_BATTERY_CURRENT, settings.MAX_BATTERY_CURRENT)
    check_range("motor_temp_c", data.get("motor_temp_c"), settings.MIN_MOTOR_TEMP_C, settings.MAX_MOTOR_TEMP_C)
    check_range("cabin_temp_c", data.get("cabin_temp_c"), settings.MIN_CABIN_TEMP_C, settings.MAX_CABIN_TEMP_C)
    check_range("gps_lat", data.get("gps_lat"), settings.MIN_GPS_LAT, settings.MAX_GPS_LAT)
    check_range("gps_lon", data.get("gps_lon"), settings.MIN_GPS_LON, settings.MAX_GPS_LON)
    check_range("rpm", data.get("rpm"), settings.MIN_RPM, settings.MAX_RPM)
    check_range("tire_pressure_psi", data.get("tire_pressure_psi"), settings.MIN_TIRE_PRESSURE_PSI, settings.MAX_TIRE_PRESSURE_PSI)
    check_range("network_strength", data.get("network_strength"), settings.MIN_NETWORK_STRENGTH, settings.MAX_NETWORK_STRENGTH)
    check_range("vehicle_health_score", data.get("vehicle_health_score"), settings.MIN_HEALTH_SCORE, settings.MAX_HEALTH_SCORE)

    # 3. Perform enum checks
    def check_enum(field_name: str, val: Any, allowed_set: set):
        if val is None:
            return
        if str(val).lower() not in allowed_set:
            errors.append(f"Field '{field_name}' value '{val}' is not in allowed set {allowed_set}")

    check_enum("brake_status", data.get("brake_status"), ALLOWED_BRAKE_STATUS)
    check_enum("charging_status", data.get("charging_status"), ALLOWED_CHARGING_STATUS)
    check_enum("door_lock_status", data.get("door_lock_status"), ALLOWED_DOOR_LOCK_STATUS)
    check_enum("headlight_status", data.get("headlight_status"), ALLOWED_HEADLIGHT_STATUS)

    # 4. Generate Warnings (borderline cases that aren't outright errors)
    # Examples: Low battery, low tire pressure, high motor temperature approaching limits
    battery_pct = data.get("battery_pct")
    if battery_pct is not None and isinstance(battery_pct, (int, float)) and battery_pct < 15.0:
        warnings.append(f"Low battery level: {battery_pct}%")

    motor_temp = data.get("motor_temp_c")
    if motor_temp is not None and isinstance(motor_temp, (int, float)) and motor_temp > 100.0:
        warnings.append(f"High motor temperature: {motor_temp}°C")

    tire_press = data.get("tire_pressure_psi")
    if tire_press is not None and isinstance(tire_press, (int, float)) and tire_press < 30.0:
        warnings.append(f"Low tire pressure warning: {tire_press} PSI")

    is_valid = len(errors) == 0
    return is_valid, errors, warnings

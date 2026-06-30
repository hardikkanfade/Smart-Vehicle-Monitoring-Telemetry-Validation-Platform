from datetime import datetime, timezone
from sqlalchemy.orm import Session
from database.models import Telemetry, Alert
from configs.logger import get_logger

logger = get_logger("alert_engine")

# Alert Types
ALERT_OVERSPEED = "OVERSPEED"
ALERT_LOW_BATTERY = "LOW_BATTERY"
ALERT_OVERHEATING = "OVERHEATING"
ALERT_TIRE_PRESSURE = "TIRE_PRESSURE"
ALERT_VALIDATION_ERROR = "VALIDATION_ERROR"

def process_alerts(db: Session, telemetry: Telemetry, is_valid: bool, errors: list) -> list[Alert]:
    """
    Evaluates telemetry data against alert thresholds, creates new alerts, 
    and auto-resolves existing active alerts when conditions return to normal.
    
    Returns:
        list[Alert]: A list of new or modified Alert objects.
    """
    vehicle_id = telemetry.vehicle_id
    new_alerts = []

    # Helper function to get or create/resolve alerts
    def evaluate_condition(alert_type: str, condition_active: bool, severity: str, message: str):
        # Query for any active (unresolved) alert of this type for this vehicle
        active_alert = db.query(Alert).filter(
            Alert.vehicle_id == vehicle_id,
            Alert.alert_type == alert_type,
            Alert.is_resolved == False
        ).first()

        if condition_active:
            if not active_alert:
                # Create a new alert
                alert = Alert(
                    vehicle_id=vehicle_id,
                    telemetry_id=telemetry.id,
                    alert_type=alert_type,
                    severity=severity,
                    message=message,
                    is_resolved=False,
                    created_at=datetime.now(timezone.utc)
                )
                db.add(alert)
                new_alerts.append(alert)
                logger.warning(f"ALERT TRIGGERED: Vehicle={vehicle_id} | Type={alert_type} | Severity={severity} | Msg={message}")
            else:
                # If severity changed (e.g. from WARNING to CRITICAL), update it
                if active_alert.severity != severity:
                    active_alert.severity = severity
                    active_alert.message = message
                    logger.warning(f"ALERT ESCALATED: Vehicle={vehicle_id} | Type={alert_type} | Severity={severity} | Msg={message}")
        else:
            if active_alert:
                # Resolve the active alert
                active_alert.is_resolved = True
                active_alert.resolved_at = datetime.now(timezone.utc)
                logger.info(f"ALERT RESOLVED: Vehicle={vehicle_id} | Type={alert_type} | Msg=Condition returned to normal.")

    # 1. Overspeed Alert
    speed = telemetry.speed_kmh
    is_overspeed = speed is not None and speed > 140.0
    overspeed_severity = "CRITICAL" if (speed is not None and speed > 155.0) else "WARNING"
    overspeed_msg = f"Vehicle speed high: {speed} km/h (Limit: 140 km/h)"
    evaluate_condition(ALERT_OVERSPEED, is_overspeed, overspeed_severity, overspeed_msg)

    # 2. Low Battery Alert
    battery = telemetry.battery_pct
    is_low_battery = battery is not None and battery < 15.0
    battery_severity = "CRITICAL" if (battery is not None and battery < 5.0) else "WARNING"
    battery_msg = f"Battery level low: {battery}% (Threshold: 15%)"
    evaluate_condition(ALERT_LOW_BATTERY, is_low_battery, battery_severity, battery_msg)

    # 3. Overheating Alert
    motor_temp = telemetry.motor_temp_c
    is_overheating = motor_temp is not None and motor_temp > 100.0
    overheating_severity = "CRITICAL" if (motor_temp is not None and motor_temp > 115.0) else "WARNING"
    overheating_msg = f"Motor temperature high: {motor_temp}°C (Limit: 100°C)"
    evaluate_condition(ALERT_OVERHEATING, is_overheating, overheating_severity, overheating_msg)

    # 4. Tire Pressure Alert
    tire_press = telemetry.tire_pressure_psi
    is_tire_pressure_fault = tire_press is not None and (tire_press < 29.0 or tire_press > 35.0)
    tire_pressure_msg = f"Tire pressure abnormal: {tire_press} PSI (Safe range: 29-35 PSI)"
    evaluate_condition(ALERT_TIRE_PRESSURE, is_tire_pressure_fault, "WARNING", tire_pressure_msg)

    # 5. Validation Error Alert (does not auto-resolve as it's packet-specific, 
    # but we can log it as an alert if the packet is invalid)
    if not is_valid and errors:
        error_msg = "; ".join(errors[:3])  # Limit message length
        alert = Alert(
            vehicle_id=vehicle_id,
            telemetry_id=telemetry.id,
            alert_type=ALERT_VALIDATION_ERROR,
            severity="WARNING",
            message=f"Telemetry validation failed: {error_msg}",
            is_resolved=True,  # Validation alerts are packet-specific and resolved instantly
            created_at=datetime.now(timezone.utc),
            resolved_at=datetime.now(timezone.utc)
        )
        db.add(alert)
        new_alerts.append(alert)
        logger.warning(f"ALERT TRIGGERED (Validation): Vehicle={vehicle_id} | Msg={alert.message}")

    return new_alerts

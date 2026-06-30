import time
import json
from datetime import datetime, timezone
import paho.mqtt.client as mqtt

from configs.config import settings
from configs.logger import get_logger
from database.connection import SessionLocal, init_db
from database.models import Telemetry, ValidationResult
from validation.engine import validate_telemetry
from validation.alert_engine import process_alerts
from validation import fault_injector as faults

logger = get_logger("mqtt_subscriber")

class MQTTSubscriber:
    def __init__(self):
        self.client = mqtt.Client(client_id=settings.MQTT_CLIENT_ID_SUBSCRIBER)
        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message

    def on_connect(self, client, userdata, flags, rc):
        if rc == 0:
            logger.info("Successfully connected to MQTT Broker!")
            # Subscribe to both telemetry and control topics
            self.client.subscribe(settings.MQTT_TELEMETRY_TOPIC)
            self.client.subscribe(settings.MQTT_CONTROL_TOPIC)
            logger.info(f"Subscribed to topics: {settings.MQTT_TELEMETRY_TOPIC}, {settings.MQTT_CONTROL_TOPIC}")
        else:
            logger.error(f"Failed to connect to MQTT Broker, return code {rc}")

    def on_disconnect(self, client, userdata, rc):
        logger.warning(f"Disconnected from MQTT Broker with code {rc}. Reconnecting...")

    def on_message(self, client, userdata, msg):
        """
        Callback when a message is received from the broker.
        """
        try:
            payload_str = msg.payload.decode("utf-8")
            data = json.loads(payload_str)
        except Exception as e:
            logger.error(f"Failed to decode or parse JSON payload: {e}. Payload: {msg.payload}")
            return

        # Check if this is a control message
        if msg.topic == settings.MQTT_CONTROL_TOPIC:
            action = data.get("action")
            if action == "fault":
                config = data.get("config", {})
                faults.update_faults(config)
            return

        try:
            self.process_telemetry_packet(data)
        except Exception as e:
            logger.error(f"Failed to process telemetry packet: {e}. Data: {data}", exc_info=True)

    def process_telemetry_packet(self, data: dict):
        """
        Validates the packet, runs depth validation (duplicates, staleness, ordering),
        writes it to the database, and processes alerts.
        """
        # 1. Base validation (range and enum checks)
        is_valid, errors, warnings = validate_telemetry(data)
        
        # 2. Parse the timestamp. Fallback to current time if missing or invalid.
        timestamp_str = data.get("timestamp")
        timestamp_dt = None
        if timestamp_str:
            try:
                timestamp_str = timestamp_str.replace("Z", "+00:00")
                timestamp_dt = datetime.fromisoformat(timestamp_str)
            except ValueError:
                logger.warning(f"Invalid timestamp format '{timestamp_str}'. Using current time.")
                
        if not timestamp_dt:
            timestamp_dt = datetime.now(timezone.utc)

        # Convert to naive UTC datetime for database compatibility and comparisons
        if timestamp_dt.tzinfo is not None:
            timestamp_dt = timestamp_dt.astimezone(timezone.utc).replace(tzinfo=None)

        vehicle_id = data.get("vehicle_id", "UNKNOWN")

        # Simulate database failure fault
        if faults.should_fail_db():
            logger.error("FAULT INJECTED: Simulating database unavailability. Ingestion aborted.")
            raise RuntimeError("Database connection timed out (simulated).")

        # Create database session
        db = SessionLocal()
        try:
            # 3. Validation Depth Checks (requires DB access)
            
            # A. Duplicate Packet Detection
            duplicate_exists = db.query(Telemetry).filter(
                Telemetry.vehicle_id == vehicle_id,
                Telemetry.timestamp == timestamp_dt
            ).first() is not None
            
            if duplicate_exists:
                is_valid = False
                errors.append(f"Duplicate packet detected for vehicle '{vehicle_id}' at timestamp {timestamp_dt}")

            # B. Out-of-Order Detection
            latest_packet = db.query(Telemetry).filter(
                Telemetry.vehicle_id == vehicle_id
            ).order_by(Telemetry.timestamp.desc()).first()
            
            if latest_packet and timestamp_dt <= latest_packet.timestamp:
                is_valid = False
                errors.append(
                    f"Out-of-order packet. Timestamp {timestamp_dt} is older than or equal to latest ingested {latest_packet.timestamp}"
                )

            # C. Staleness Check
            now_naive = datetime.utcnow()
            latency = (now_naive - timestamp_dt).total_seconds()

            if latency > settings.MAX_LATENCY_SECONDS:
                is_valid = False
                errors.append(
                    f"Stale packet. Latency is {latency:.2f}s, which exceeds limit of {settings.MAX_LATENCY_SECONDS}s"
                )
            elif latency < -5.0:  # More than 5 seconds in the future
                is_valid = False
                errors.append(
                    f"Future packet. Packet timestamp {timestamp_dt} is in the future relative to server time."
                )

            # 4. Save Telemetry Record
            telemetry_record = Telemetry(
                vehicle_id=vehicle_id,
                timestamp=timestamp_dt,
                speed_kmh=data.get("speed_kmh"),
                battery_pct=data.get("battery_pct"),
                battery_voltage=data.get("battery_voltage"),
                battery_current=data.get("battery_current"),
                motor_temp_c=data.get("motor_temp_c"),
                cabin_temp_c=data.get("cabin_temp_c"),
                gps_lat=data.get("gps_lat"),
                gps_lon=data.get("gps_lon"),
                rpm=data.get("rpm"),
                tire_pressure_psi=data.get("tire_pressure_psi"),
                brake_status=data.get("brake_status"),
                charging_status=data.get("charging_status"),
                door_lock_status=data.get("door_lock_status"),
                headlight_status=data.get("headlight_status"),
                network_strength=data.get("network_strength"),
                vehicle_health_score=data.get("vehicle_health_score"),
            )
            db.add(telemetry_record)
            db.flush()  # Populates telemetry_record.id

            # Save Validation Result
            val_record = ValidationResult(
                telemetry_id=telemetry_record.id,
                is_valid=is_valid,
                errors=errors if errors else None,
                warnings=warnings if warnings else None,
            )
            db.add(val_record)
            db.flush()

            # 5. Alert Engine Integration
            process_alerts(db, telemetry_record, is_valid, errors)

            db.commit()
            
            status_str = "VALID" if is_valid else f"INVALID ({len(errors)} errors)"
            logger.info(
                f"Ingested packet from {vehicle_id} | Status: {status_str} | ID: {telemetry_record.id}"
            )
        except Exception as e:
            db.rollback()
            logger.error(f"Database transaction failed: {e}")
            raise e
        finally:
            db.close()

    def start(self):
        """
        Connect to the broker and start the message loop.
        """
        init_db()

        retries = 10
        delay = 3
        for i in range(retries):
            try:
                logger.info(f"Connecting to MQTT Broker at {settings.MQTT_BROKER_HOST}:{settings.MQTT_BROKER_PORT} (Attempt {i+1}/{retries})...")
                self.client.connect(settings.MQTT_BROKER_HOST, settings.MQTT_BROKER_PORT, keepalive=60)
                self.client.loop_forever()
                return
            except Exception as e:
                logger.warning(f"MQTT connection failed: {e}. Retrying in {delay}s...")
                time.sleep(delay)
        logger.error("Could not connect to MQTT Broker. Exiting.")
        raise RuntimeError("MQTT Broker connection failed")

if __name__ == "__main__":
    subscriber = MQTTSubscriber()
    subscriber.start()

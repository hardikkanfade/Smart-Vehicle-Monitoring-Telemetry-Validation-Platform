import time
import json
import random
import math
from datetime import datetime, timezone
import paho.mqtt.client as mqtt

from configs.config import settings
from configs.logger import get_logger
from validation import fault_injector as faults

logger = get_logger("vehicle_simulator")

class VehicleSimulator:
    def __init__(self, vehicle_id: str):
        self.vehicle_id = vehicle_id
        self.interval = settings.SIMULATOR_INTERVAL_SECONDS
        self.running = True  # Control flag to start/stop publishing
        
        # Initialize vehicle state with realistic starting values
        self.speed_kmh = 0.0
        self.battery_pct = 85.0
        self.battery_voltage = 380.0
        self.battery_current = 0.0
        self.motor_temp_c = 30.0
        self.cabin_temp_c = 22.0
        
        # Start at a realistic location (San Francisco, CA)
        self.gps_lat = 37.7749
        self.gps_lon = -122.4194
        
        self.rpm = 0
        self.tire_pressure_psi = 32.0
        self.brake_status = "released"
        self.charging_status = "not_charging"
        self.door_lock_status = "unlocked"
        self.headlight_status = "auto"
        self.network_strength = 90
        self.vehicle_health_score = 98.5

        # MQTT Client Setup
        self.client = mqtt.Client(client_id=settings.MQTT_CLIENT_ID_SIMULATOR)
        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message

    def on_connect(self, client, userdata, flags, rc):
        if rc == 0:
            logger.info("Successfully connected to MQTT Broker!")
            self.client.subscribe(settings.MQTT_CONTROL_TOPIC)
            logger.info(f"Subscribed to control topic: {settings.MQTT_CONTROL_TOPIC}")
        else:
            logger.error(f"Failed to connect to MQTT Broker, return code {rc}")

    def on_disconnect(self, client, userdata, rc):
        logger.warning(f"Disconnected from MQTT Broker with code {rc}. Reconnecting...")

    def on_message(self, client, userdata, msg):
        """
        Handle control and fault messages received from the broker.
        """
        if msg.topic == settings.MQTT_CONTROL_TOPIC:
            try:
                payload = json.loads(msg.payload.decode("utf-8"))
                action = payload.get("action")
                logger.info(f"Received control command: {payload}")
                
                if action == "stop":
                    self.running = False
                    logger.info("Simulation PAUSED.")
                elif action == "start":
                    self.running = True
                    logger.info("Simulation RESUMED.")
                elif action == "configure":
                    if "interval" in payload:
                        self.interval = float(payload["interval"])
                        logger.info(f"Interval updated to: {self.interval}s")
                    if "vehicle_id" in payload:
                        self.vehicle_id = payload["vehicle_id"]
                        logger.info(f"Vehicle ID updated to: {self.vehicle_id}")
                elif action == "fault":
                    config = payload.get("config", {})
                    faults.update_faults(config)
            except Exception as e:
                logger.error(f"Failed to process control message: {e}")

    def connect(self):
        """
        Connect to the MQTT broker with a retry mechanism.
        """
        retries = 10
        delay = 3
        for i in range(retries):
            try:
                logger.info(f"Connecting to MQTT Broker at {settings.MQTT_BROKER_HOST}:{settings.MQTT_BROKER_PORT} (Attempt {i+1}/{retries})...")
                self.client.connect(settings.MQTT_BROKER_HOST, settings.MQTT_BROKER_PORT, keepalive=60)
                self.client.loop_start()
                return
            except Exception as e:
                logger.warning(f"MQTT connection attempt failed: {e}. Retrying in {delay}s...")
                time.sleep(delay)
        logger.error("Could not connect to MQTT Broker. Exiting.")
        raise RuntimeError("MQTT Broker connection failed")

    def update_state(self):
        """
        Update the vehicle telemetry state by applying realistic, incremental deltas.
        """
        if not hasattr(self, 'driving_mode'):
            self.driving_mode = "accelerate"
            
        if random.random() < 0.15:
            self.driving_mode = random.choice(["accelerate", "decelerate", "cruise", "stop"])

        if self.driving_mode == "accelerate":
            self.speed_kmh += random.uniform(2.0, 8.0)
            self.brake_status = "released"
            self.door_lock_status = "locked"
        elif self.driving_mode == "decelerate":
            self.speed_kmh -= random.uniform(3.0, 9.0)
            self.brake_status = "engaged"
        elif self.driving_mode == "stop":
            self.speed_kmh -= random.uniform(8.0, 15.0)
            self.brake_status = "engaged"
            if self.speed_kmh <= 0:
                self.door_lock_status = "unlocked"

        self.speed_kmh = max(0.0, min(self.speed_kmh, 130.0))
        
        if self.speed_kmh == 0.0:
            self.brake_status = "engaged"
            self.rpm = 0
        else:
            self.rpm = int(self.speed_kmh * 45 + random.randint(-50, 50))
            self.rpm = max(0, min(self.rpm, 7500))

        # Battery state of charge
        if self.speed_kmh > 0:
            drain_rate = 0.001 * (1 + (self.speed_kmh / 50.0))
            self.battery_pct -= drain_rate
        self.battery_pct = max(0.0, self.battery_pct)

        # Battery Current & Voltage
        if self.speed_kmh > 0:
            if self.brake_status == "engaged":
                self.battery_current = random.uniform(-30.0, -5.0)
            else:
                self.battery_current = random.uniform(10.0, 80.0) + (self.speed_kmh * 0.3)
        else:
            self.battery_current = 0.0

        base_voltage = 320.0 + (100.0 * (self.battery_pct / 100.0))
        self.battery_voltage = base_voltage - (self.battery_current * 0.05)
        self.battery_voltage = max(320.0, min(self.battery_voltage, 420.0))

        # Temperature updates
        if self.speed_kmh > 0:
            self.motor_temp_c += (self.speed_kmh / 100.0) * random.uniform(0.1, 0.4)
        else:
            self.motor_temp_c -= random.uniform(0.1, 0.3)
        self.motor_temp_c = max(25.0, min(self.motor_temp_c, 95.0))

        self.cabin_temp_c += random.uniform(-0.1, 0.1)
        self.cabin_temp_c = max(21.0, min(self.cabin_temp_c, 23.0))

        # GPS Updates
        if self.speed_kmh > 0:
            meters_per_sec = self.speed_kmh / 3.6
            
            if not hasattr(self, 'heading'):
                self.heading = random.uniform(0, 2 * math.pi)
            self.heading += random.uniform(-0.1, 0.1)
            
            lat_delta = (meters_per_sec * math.cos(self.heading)) / 111139.0
            lon_delta = (meters_per_sec * math.sin(self.heading)) / (111139.0 * math.cos(math.radians(self.gps_lat)))
            
            self.gps_lat += lat_delta
            self.gps_lon += lon_delta

        # Other fields
        self.tire_pressure_psi += random.uniform(-0.05, 0.05)
        self.tire_pressure_psi = max(31.0, min(self.tire_pressure_psi, 33.0))
        
        self.network_strength = int(max(60, min(100, self.network_strength + random.randint(-5, 5))))
        
        self.vehicle_health_score = 100.0
        if self.motor_temp_c > 85.0:
            self.vehicle_health_score -= (self.motor_temp_c - 85.0) * 0.2
        if self.tire_pressure_psi < 31.5:
            self.vehicle_health_score -= 2.0
        self.vehicle_health_score = max(0.0, min(100.0, self.vehicle_health_score))

    def generate_packet(self) -> dict:
        """
        Generate a telemetry JSON packet based on current state.
        """
        self.update_state()
        return {
            "vehicle_id": self.vehicle_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "speed_kmh": round(self.speed_kmh, 2),
            "battery_pct": round(self.battery_pct, 2),
            "battery_voltage": round(self.battery_voltage, 2),
            "battery_current": round(self.battery_current, 2),
            "motor_temp_c": round(self.motor_temp_c, 2),
            "cabin_temp_c": round(self.cabin_temp_c, 2),
            "gps_lat": round(self.gps_lat, 6),
            "gps_lon": round(self.gps_lon, 6),
            "rpm": self.rpm,
            "tire_pressure_psi": round(self.tire_pressure_psi, 2),
            "brake_status": self.brake_status,
            "charging_status": self.charging_status,
            "door_lock_status": self.door_lock_status,
            "headlight_status": self.headlight_status,
            "network_strength": self.network_strength,
            "vehicle_health_score": round(self.vehicle_health_score, 2)
        }

    def run(self):
        """
        Start the simulation loop, publishing telemetry once per second when running.
        """
        self.connect()
        logger.info(f"Starting telemetry simulation for vehicle: {self.vehicle_id}")
        
        try:
            while True:
                # Handle MQTT disconnect fault simulation
                if faults.should_disconnect_mqtt():
                    if self.client.is_connected():
                        logger.warning("Fault Injector triggered MQTT disconnect. Shutting down loop.")
                        self.client.loop_stop()
                        self.client.disconnect()
                else:
                    if not self.client.is_connected():
                        logger.info("MQTT disconnect fault cleared. Reconnecting...")
                        self.connect()

                if self.running and self.client.is_connected():
                    # Handle packet loss fault simulation
                    if faults.should_drop_packet():
                        time.sleep(self.interval)
                        continue
                        
                    packet = self.generate_packet()
                    
                    # Handle corrupted payload fault simulation
                    if faults.should_corrupt_payload():
                        payload = '{"vehicle_id": "' + self.vehicle_id + '", "speed_kmh": '  # Malformed JSON
                    else:
                        payload = json.dumps(packet)
                    
                    result = self.client.publish(settings.MQTT_TELEMETRY_TOPIC, payload)
                    status = result[0]
                    
                    if status == 0:
                        if faults.should_corrupt_payload():
                            logger.info("Published CORRUPTED telemetry payload.")
                        else:
                            logger.info(f"Published telemetry: Speed={packet['speed_kmh']} km/h, Battery={packet['battery_pct']}%, Temp={packet['motor_temp_c']}°C")
                    else:
                        logger.warning(f"Failed to send message to topic {settings.MQTT_TELEMETRY_TOPIC}")
                else:
                    logger.debug("Simulation is paused or disconnected. Waiting...")

                time.sleep(self.interval)
        except KeyboardInterrupt:
            logger.info("Simulation stopped by user.")
        finally:
            self.client.loop_stop()
            self.client.disconnect()

if __name__ == "__main__":
    simulator = VehicleSimulator(vehicle_id=settings.SIMULATOR_VEHICLE_ID)
    simulator.run()

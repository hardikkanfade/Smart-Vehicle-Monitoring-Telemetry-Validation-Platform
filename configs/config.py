import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

# Resolve the project root directory
BASE_DIR = Path(__file__).resolve().parent.parent

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore"
    )

    # Database Configuration
    DATABASE_URL: str = "mysql+pymysql://telemetry_user:telemetry_pass@db:3306/telemetry_db"
    MYSQL_ROOT_PASSWORD: str = "root_pass"
    MYSQL_DATABASE: str = "telemetry_db"
    MYSQL_USER: str = "telemetry_user"
    MYSQL_PASSWORD: str = "telemetry_pass"

    # MQTT Broker Configuration
    MQTT_BROKER_HOST: str = "mqtt-broker"
    MQTT_BROKER_PORT: int = 1883
    MQTT_TELEMETRY_TOPIC: str = "vehicle/telemetry"
    MQTT_CONTROL_TOPIC: str = "simulator/control"
    MQTT_CLIENT_ID_SUBSCRIBER: str = "telemetry_subscriber"

    MQTT_CLIENT_ID_SIMULATOR: str = "telemetry_simulator"

    # Simulator Configuration
    SIMULATOR_VEHICLE_ID: str = "VEHICLE_001"
    SIMULATOR_INTERVAL_SECONDS: float = 1.0

    # Validation Thresholds
    MAX_LATENCY_SECONDS: float = 60.0
    MIN_SPEED_KMH: float = 0.0

    MAX_SPEED_KMH: float = 160.0
    MIN_BATTERY_PCT: float = 0.0
    MAX_BATTERY_PCT: float = 100.0
    MIN_BATTERY_VOLTAGE: float = 320.0
    MAX_BATTERY_VOLTAGE: float = 420.0
    MIN_BATTERY_CURRENT: float = -50.0
    MAX_BATTERY_CURRENT: float = 150.0
    MIN_MOTOR_TEMP_C: float = 20.0
    MAX_MOTOR_TEMP_C: float = 120.0
    MIN_CABIN_TEMP_C: float = 15.0
    MAX_CABIN_TEMP_C: float = 35.0
    MIN_GPS_LAT: float = -90.0
    MAX_GPS_LAT: float = 90.0
    MIN_GPS_LON: float = -180.0
    MAX_GPS_LON: float = 180.0
    MIN_RPM: int = 0
    MAX_RPM: int = 8000
    MIN_TIRE_PRESSURE_PSI: float = 28.0
    MAX_TIRE_PRESSURE_PSI: float = 36.0
    MIN_NETWORK_STRENGTH: int = 0
    MAX_NETWORK_STRENGTH: int = 100
    MIN_HEALTH_SCORE: float = 0.0
    MAX_HEALTH_SCORE: float = 100.0

settings = Settings()


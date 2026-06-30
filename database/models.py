from datetime import datetime
from sqlalchemy import Column, Integer, Float, String, DateTime, Boolean, ForeignKey, JSON
from sqlalchemy.orm import relationship
from database.connection import Base

class Telemetry(Base):
    __tablename__ = "telemetry"

    id = Column(Integer, primary_key=True, autoincrement=True)
    vehicle_id = Column(String(50), nullable=False, index=True)
    timestamp = Column(DateTime, nullable=False, index=True)
    
    # Telemetry fields
    speed_kmh = Column(Float, nullable=True)
    battery_pct = Column(Float, nullable=True)
    battery_voltage = Column(Float, nullable=True)
    battery_current = Column(Float, nullable=True)
    motor_temp_c = Column(Float, nullable=True)
    cabin_temp_c = Column(Float, nullable=True)
    gps_lat = Column(Float, nullable=True)
    gps_lon = Column(Float, nullable=True)
    rpm = Column(Integer, nullable=True)
    tire_pressure_psi = Column(Float, nullable=True)
    brake_status = Column(String(20), nullable=True)
    charging_status = Column(String(20), nullable=True)
    door_lock_status = Column(String(20), nullable=True)
    headlight_status = Column(String(20), nullable=True)
    network_strength = Column(Integer, nullable=True)
    vehicle_health_score = Column(Float, nullable=True)
    
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    validation_result = relationship(
        "ValidationResult", 
        uselist=False, 
        back_populates="telemetry", 
        cascade="all, delete-orphan"
    )
    alerts = relationship("Alert", back_populates="telemetry")


class ValidationResult(Base):
    __tablename__ = "validation_results"

    id = Column(Integer, primary_key=True, autoincrement=True)
    telemetry_id = Column(Integer, ForeignKey("telemetry.id", ondelete="CASCADE"), nullable=False, unique=True)
    is_valid = Column(Boolean, nullable=False, default=True)
    errors = Column(JSON, nullable=True)      # List of validation error messages
    warnings = Column(JSON, nullable=True)    # List of validation warning messages
    created_at = Column(DateTime, default=datetime.utcnow)

    # Relationships
    telemetry = relationship("Telemetry", back_populates="validation_result")


class Alert(Base):
    __tablename__ = "alerts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    vehicle_id = Column(String(50), nullable=False, index=True)
    telemetry_id = Column(Integer, ForeignKey("telemetry.id", ondelete="SET NULL"), nullable=True)
    alert_type = Column(String(50), nullable=False)  # e.g., OVERSPEED, LOW_BATTERY, OVERHEATING, etc.
    severity = Column(String(20), nullable=False)    # INFO, WARNING, CRITICAL
    message = Column(String(255), nullable=False)
    is_resolved = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    resolved_at = Column(DateTime, nullable=True)

    # Relationships
    telemetry = relationship("Telemetry", back_populates="alerts")

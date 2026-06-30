from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any
import json
import uuid
import threading
import subprocess
from pathlib import Path
import io

from fastapi import FastAPI, Depends, HTTPException, Query, BackgroundTasks
from fastapi.responses import StreamingResponse, HTMLResponse
from pydantic import BaseModel

from sqlalchemy.orm import Session, joinedload
from sqlalchemy import text
import paho.mqtt.client as mqtt

# Prometheus metrics
from prometheus_client import Counter, Histogram, Gauge, generate_latest, CONTENT_TYPE_LATEST, REGISTRY

from configs.config import settings, BASE_DIR
from configs.logger import get_logger
from database.connection import get_db, init_db
from database.models import Telemetry, ValidationResult, Alert
from reports.generator import generate_pdf_report
from validation import fault_injector as faults

logger = get_logger("fastapi_backend")
REPORTS_DIR = Path("reports")

# Global dictionary to track active background test runs
test_runs: Dict[str, Any] = {}

# --- Prometheus Metrics Definitions ---
HTTP_REQUESTS_TOTAL = Counter(
    "http_requests_total",
    "Total count of HTTP requests",
    ["method", "endpoint", "status_code"]
)
HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "endpoint"]
)

# Custom database metrics collector to expose system-wide SRE state
class DatabaseMetricsCollector:
    def collect(self):
        # We create a new DB session to query current stats
        from database.connection import SessionLocal
        db = SessionLocal()
        try:
            # 1. Total packets
            total_packets = db.query(Telemetry).count()
            g_total = Gauge("telemetry_packets_total", "Total telemetry packets ingested")
            g_total.set(total_packets)
            yield g_total

            # 2. Invalid packets
            invalid_packets = db.query(ValidationResult).filter(ValidationResult.is_valid == False).count()
            g_invalid = Gauge("telemetry_packets_invalid_total", "Total invalid telemetry packets flagged")
            g_invalid.set(invalid_packets)
            yield g_invalid

            # 3. Active alerts
            active_alerts = db.query(Alert).filter(Alert.is_resolved == False).count()
            g_alerts = Gauge("telemetry_active_alerts_total", "Total active unresolved alerts")
            g_alerts.set(active_alerts)
            yield g_alerts
        except Exception as e:
            logger.error(f"Metrics collector failed to query database: {e}")
        finally:
            db.close()

# Register the custom collector
REGISTRY.register(DatabaseMetricsCollector())

# --- Lifespan Event Handler ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1. Initialize the database tables
    logger.info("Starting FastAPI application. Initializing database...")
    init_db()
    
    # Create reports directory if it doesn't exist
    REPORTS_DIR.mkdir(exist_ok=True)
    
    # 2. Setup MQTT Publisher Client for sending control/fault commands
    app.state.mqtt_client = mqtt.Client(client_id="backend_control_publisher")
    try:
        logger.info(f"Connecting backend MQTT client to {settings.MQTT_BROKER_HOST}:{settings.MQTT_BROKER_PORT}...")
        app.state.mqtt_client.connect(settings.MQTT_BROKER_HOST, settings.MQTT_BROKER_PORT, keepalive=60)
        app.state.mqtt_client.loop_start()
        logger.info("Backend MQTT client connected and loop started.")
    except Exception as e:
        logger.error(f"Failed to connect backend MQTT client: {e}. Control/Fault endpoints might fail.")

    yield
    
    # 3. Cleanup MQTT Client on shutdown
    logger.info("Shutting down FastAPI application.")
    if hasattr(app.state, "mqtt_client"):
        app.state.mqtt_client.loop_stop()
        app.state.mqtt_client.disconnect()
        logger.info("Backend MQTT client disconnected.")

app = FastAPI(
    title="Smart Vehicle Monitoring & Telemetry Validation Platform",
    description="Backend API for ingesting, validating, and querying connected vehicle telemetry.",
    version="1.0.0",
    lifespan=lifespan
)

# --- FastAPI Middleware for Prometheus Metrics ---
@app.middleware("http")
async def prometheus_middleware(request, call_next):
    method = request.method
    endpoint = request.url.path
    
    # Skip metrics endpoint to avoid noise
    if endpoint == "/metrics":
        return await call_next(request)
        
    start_time = datetime.now()
    try:
        response = await call_next(request)
        status_code = str(response.status_code)
        return response
    except Exception as e:
        status_code = "500"
        raise e
    finally:
        duration = (datetime.now() - start_time).total_seconds()
        HTTP_REQUESTS_TOTAL.labels(method=method, endpoint=endpoint, status_code=status_code).inc()
        HTTP_REQUEST_DURATION_SECONDS.labels(method=method, endpoint=endpoint).observe(duration)

# --- Pydantic Schemas ---

class ValidationResultSchema(BaseModel):
    is_valid: bool
    errors: Optional[List[str]] = None
    warnings: Optional[List[str]] = None

class TelemetryResponseSchema(BaseModel):
    id: int
    vehicle_id: str
    timestamp: datetime
    speed_kmh: Optional[float] = None
    battery_pct: Optional[float] = None
    battery_voltage: Optional[float] = None
    battery_current: Optional[float] = None
    motor_temp_c: Optional[float] = None
    cabin_temp_c: Optional[float] = None
    gps_lat: Optional[float] = None
    gps_lon: Optional[float] = None
    rpm: Optional[int] = None
    tire_pressure_psi: Optional[float] = None
    brake_status: Optional[str] = None
    charging_status: Optional[str] = None
    door_lock_status: Optional[str] = None
    headlight_status: Optional[str] = None
    network_strength: Optional[int] = None
    vehicle_health_score: Optional[float] = None
    created_at: datetime
    validation_result: Optional[ValidationResultSchema] = None

    class Config:
        from_attributes = True

class AlertResponseSchema(BaseModel):
    id: int
    vehicle_id: str
    telemetry_id: Optional[int] = None
    alert_type: str
    severity: str
    message: str
    is_resolved: bool
    created_at: datetime
    resolved_at: Optional[datetime] = None

    class Config:
        from_attributes = True

class SimulateRequest(BaseModel):
    action: str  # "start", "stop", "configure"
    interval: Optional[float] = None
    vehicle_id: Optional[str] = None

class FaultRequest(BaseModel):
    packet_loss: Optional[bool] = None
    packet_loss_rate: Optional[float] = None
    mqtt_disconnect: Optional[bool] = None
    corrupted_payload: Optional[bool] = None
    db_unavailability: Optional[bool] = None

class TestTriggerResponse(BaseModel):
    report_id: str
    status: str
    message: str

# --- Background Task for Test Execution ---

def run_tests_thread(report_id: str):
    """
    Runs pytest in the local virtual environment and saves the output to a JSON report.
    """
    test_runs[report_id] = {
        "status": "running",
        "started_at": datetime.now(timezone.utc).isoformat() + "Z"
    }
    logger.info(f"Test run {report_id} started.")

    try:
        python_exe = str(Path(BASE_DIR) / "venv" / "Scripts" / "python.exe")
        if not Path(python_exe).exists():
            python_exe = "python"

        result = subprocess.run(
            [python_exe, "-m", "pytest", "-v"],
            capture_output=True,
            text=True,
            cwd=str(BASE_DIR)
        )
        
        summary = {
            "status": "completed",
            "exit_code": result.returncode,
            "passed": result.returncode == 0,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "completed_at": datetime.now(timezone.utc).isoformat() + "Z"
        }
    except Exception as e:
        logger.error(f"Error running tests for report {report_id}: {e}")
        summary = {
            "status": "failed",
            "error": str(e),
            "completed_at": datetime.now(timezone.utc).isoformat() + "Z"
        }

    test_runs[report_id].update(summary)

    try:
        report_file = REPORTS_DIR / f"report_{report_id}.json"
        with open(report_file, "w") as f:
            json.dump(test_runs[report_id], f, indent=2)
        logger.info(f"Test run {report_id} finished and saved to {report_file.name}")
    except Exception as e:
        logger.error(f"Failed to save test report {report_id} to disk: {e}")

# --- API Endpoints ---

@app.get("/", response_class=HTMLResponse)
def get_dashboard():
    """
    Serves the premium vehicle telemetry dashboard.
    """
    html_path = Path(BASE_DIR) / "backend" / "templates" / "dashboard.html"
    if html_path.exists():
        with open(html_path, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read(), status_code=200)
    raise HTTPException(status_code=404, detail="Dashboard template not found.")

@app.get("/metrics")
def get_metrics():

    """
    Exposes Prometheus metrics for scraping.
    """
    return StreamingResponse(
        io.BytesIO(generate_latest()),
        media_type=CONTENT_TYPE_LATEST
    )

@app.get("/health")
def health_check(db: Session = Depends(get_db)):
    """
    Health check endpoint that verifies database connectivity.
    """
    try:
        db.execute(text("SELECT 1"))
        return {
            "status": "healthy",
            "database": "connected",
            "timestamp": datetime.now(timezone.utc).isoformat() + "Z"
        }
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        raise HTTPException(
            status_code=500,
            detail="Database connection unhealthy"
        )

@app.get("/telemetry", response_model=List[TelemetryResponseSchema])
def get_telemetry(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db)
):
    """
    Retrieve telemetry packets, including their validation results.
    """
    try:
        records = db.query(Telemetry).options(
            joinedload(Telemetry.validation_result)
        ).order_by(Telemetry.timestamp.desc()).offset(offset).limit(limit).all()
        return records
    except Exception as e:
        logger.error(f"Failed to fetch telemetry: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@app.get("/vehicle/{vehicle_id}", response_model=List[TelemetryResponseSchema])
def get_vehicle_telemetry(
    vehicle_id: str,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db)
):
    """
    Retrieve telemetry history for a specific vehicle.
    """
    try:
        records = db.query(Telemetry).options(
            joinedload(Telemetry.validation_result)
        ).filter(
            Telemetry.vehicle_id == vehicle_id
        ).order_by(Telemetry.timestamp.desc()).offset(offset).limit(limit).all()
        return records
    except Exception as e:
        logger.error(f"Failed to fetch telemetry for vehicle {vehicle_id}: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@app.get("/alerts", response_model=List[AlertResponseSchema])
def get_alerts(
    vehicle_id: Optional[str] = None,
    is_resolved: Optional[bool] = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db)
):
    """
    Retrieve alerts. Can be filtered by vehicle_id and resolution status.
    """
    try:
        query = db.query(Alert)
        if vehicle_id:
            query = query.filter(Alert.vehicle_id == vehicle_id)
        if is_resolved is not None:
            query = query.filter(Alert.is_resolved == is_resolved)
            
        alerts = query.order_by(Alert.created_at.desc()).offset(offset).limit(limit).all()
        return alerts
    except Exception as e:
        logger.error(f"Failed to fetch alerts: {e}")
        raise HTTPException(status_code=500, detail="Internal server error")

@app.post("/simulate")
def control_simulator(request: SimulateRequest):
    """
    Control the vehicle simulator dynamically by publishing a message to the MQTT control topic.
    """
    if not hasattr(app.state, "mqtt_client") or app.state.mqtt_client is None:
        raise HTTPException(status_code=500, detail="MQTT client not initialized")
        
    try:
        payload = {"action": request.action}
        if request.interval is not None:
            payload["interval"] = request.interval
        if request.vehicle_id is not None:
            payload["vehicle_id"] = request.vehicle_id
            
        payload_str = json.dumps(payload)
        
        result = app.state.mqtt_client.publish(settings.MQTT_CONTROL_TOPIC, payload_str)
        if result[0] == 0:
            logger.info(f"Published control command: {payload_str} to {settings.MQTT_CONTROL_TOPIC}")
            return {"status": "success", "message": f"Command '{request.action}' sent to simulator."}
        else:
            raise Exception("Failed to publish message to MQTT broker.")
    except Exception as e:
        logger.error(f"Failed to control simulator: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to send control command: {e}")

@app.post("/fault")
def inject_fault(request: FaultRequest):
    """
    Configures and injects faults into the system. Updates local configuration
    and broadcasts the fault config to the simulator and subscriber via MQTT.
    """
    if not hasattr(app.state, "mqtt_client") or app.state.mqtt_client is None:
        raise HTTPException(status_code=500, detail="MQTT client not initialized")

    try:
        # Filter out unset/None fields to construct config
        config_dict = {k: v for k, v in request.model_dump().items() if v is not None}
        
        # Update local fault state (for endpoints on the backend that might be affected)
        faults.update_faults(config_dict)
        
        # Broadcast fault config to other containers/processes via MQTT control topic
        payload = {
            "action": "fault",
            "config": config_dict
        }
        payload_str = json.dumps(payload)
        
        result = app.state.mqtt_client.publish(settings.MQTT_CONTROL_TOPIC, payload_str)
        if result[0] == 0:
            logger.info(f"Broadcasting fault injection config: {payload_str}")
            return {"status": "success", "message": "Fault configuration updated and broadcasted."}
        else:
            raise Exception("Failed to publish fault configuration over MQTT.")
    except Exception as e:
        logger.error(f"Failed to inject fault: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to inject fault: {e}")

@app.post("/test", response_model=TestTriggerResponse)
def trigger_test(background_tasks: BackgroundTasks):
    """
    Trigger a pytest run in the background. Returns a report ID immediately.
    """
    report_id = str(uuid.uuid4())
    background_tasks.add_task(run_tests_thread, report_id)
    return {
        "report_id": report_id,
        "status": "running",
        "message": "Test execution started in background. Use GET /test/{report_id} to fetch results."
    }

@app.get("/test/{report_id}")
def get_test_report(report_id: str):
    """
    Retrieve the status and results of a test run.
    """
    if report_id in test_runs:
        return test_runs[report_id]
        
    report_file = REPORTS_DIR / f"report_{report_id}.json"
    if report_file.exists():
        try:
            with open(report_file, "r") as f:
                report_data = json.load(f)
            return report_data
        except Exception as e:
            logger.error(f"Failed to read report file: {e}")
            raise HTTPException(status_code=500, detail="Failed to read report file.")
            
    raise HTTPException(status_code=404, detail="Test report not found.")

@app.get("/reports/{vehicle_id}/pdf")
def get_pdf_report(vehicle_id: str, db: Session = Depends(get_db)):
    """
    Generates and downloads a styled PDF validation report for the specified vehicle.
    """
    try:
        pdf_stream = generate_pdf_report(db, vehicle_id)
        return StreamingResponse(
            pdf_stream,
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename=telemetry_report_{vehicle_id}.pdf"}
        )
    except Exception as e:
        logger.error(f"Failed to generate PDF report for {vehicle_id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to generate PDF report.")

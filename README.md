# Smart Vehicle Monitoring & Telemetry Validation Platform

This platform is a connected-vehicle telemetry ingestion, validation, and alerting pipeline. It simulates a vehicle's Telematics Control Unit (TCU) publishing streaming sensor data over MQTT, validates it against safety thresholds and SRE constraints in real-time, and exposes it via a FastAPI REST API. 

The project is designed to be highly resilient, supporting automatic database fallback and remote control, and includes a full suite of automated unit/integration tests, fault injection tools, and a PDF report generator.

---

## Architecture Diagram

```
Vehicle Simulator (Python)
        │
        │ (Publishes telemetry every 1s via MQTT)
        ▼
MQTT Broker (Mosquitto / HiveMQ Public)
        │
        │ (Consumed by Subscriber Daemon)
        ▼
MQTT Subscriber (Python) ──► Validation Engine (Range & Enum Checks)
        │                ──► SRE Depth Checker (Duplicates, Staleness, Ordering)
        │                ──► Alert Engine (Triggers & Auto-resolves warnings)
        ▼
MySQL / SQLite Database (Auto-Fallback)
        ▲
        │ (Exposes REST API, Metrics & Controls)
FastAPI Backend
        ├── GET  /telemetry               (Query latest packets)
        ├── GET  /vehicle/{id}            (Query vehicle history)
        ├── GET  /alerts                  (Query active/resolved warnings)
        ├── POST /simulate                (Pause/Resume/Reconfigure simulator)
        ├── POST /fault                   (Inject packet loss, DB outages)
        ├── POST /test                    (Trigger background pytest runs)
        ├── GET  /reports/{id}/pdf        (Download styled PDF reports)
        └── GET  /metrics                 (Prometheus metrics endpoint)
```

---

## Setup & Execution

You can run this project in two modes: **Docker Mode** (fully orchestrated with MySQL, Prometheus, and Grafana) or **Dockerless Mode** (running locally with SQLite and a public MQTT broker).

### Option 1: Dockerless Mode (No Docker Required)

If you do not have Docker running, you can execute the entire pipeline locally on your host machine. The database layer will automatically fall back to a local SQLite file (`sqlite:///telemetry.db`), and you can use a free public MQTT broker.

1. **Create and Activate a Virtual Environment**:
   ```bash
   python -m venv venv
   # On Windows:
   venv\Scripts\activate
   # On macOS/Linux:
   source venv/bin/activate
   ```

2. **Install Dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure Environment Variables**:
   Edit the `.env` file in the root directory (created automatically). Set the MQTT broker to a public one:
   ```env
   DATABASE_URL=mysql+pymysql://telemetry_user:telemetry_pass@localhost:3306/telemetry_db
   MQTT_BROKER_HOST=broker.hivemq.com
   MQTT_BROKER_PORT=1883
   ```
   *(Note: Since MySQL is not running on localhost, the connection will fail and automatically fall back to `sqlite:///telemetry.db`.)*

4. **Start the MQTT Subscriber**:
   ```bash
   python -m mqtt.subscriber
   ```

5. **Start the FastAPI Backend**:
   ```bash
   uvicorn backend.main:app --host 127.0.0.1 --port 8000
   ```

6. **Start the Vehicle Simulator**:
   ```bash
   python -m simulator.simulator
   ```

---

### Option 2: Docker Mode (Full Stack)

This option spins up the backend services, database, MQTT broker, and observability dashboard (Prometheus + Grafana).

1. **Ensure Docker Desktop is running**.
2. **Start the containers**:
   ```bash
   docker compose up --build
   ```
3. **Services List**:
   - FastAPI Backend: [http://localhost:8000](http://localhost:8000)
   - Swagger Documentation: [http://localhost:8000/docs](http://localhost:8000/docs)
   - Prometheus: [http://localhost:9090](http://localhost:9090)
   - Grafana: [http://localhost:3000](http://localhost:3000)

---

## Verifying and Running Tests

### 1. Run the Pytest Suite
To run all 22 unit, integration, database-backed, and mock tests:
```bash
venv\Scripts\python -m pytest -v
```

### 2. Run the Load Test (Locust)
To run a load test against the API endpoints:
```bash
locust -f scripts/locustfile.py --host http://localhost:8000
```
Open [http://localhost:8089](http://localhost:8089) in your browser to start the load test, or run headlessly:
```bash
locust -f scripts/locustfile.py --host http://localhost:8000 --headless -u 50 -r 5 --run-time 1m
```

---

## Sample API Usage

### Query Ingested Telemetry
```bash
curl http://localhost:8000/telemetry?limit=5
```

### Pause the Vehicle Simulator
```bash
curl -X POST http://localhost:8000/simulate \
     -H "Content-Type: application/json" \
     -d '{"action": "stop"}'
```

### Reconfigure Simulator Interval (e.g. publish every 0.5 seconds)
```bash
curl -X POST http://localhost:8000/simulate \
     -H "Content-Type: application/json" \
     -d '{"action": "configure", "interval": 0.5}'
```

### Inject Faults (e.g. simulate database unavailability)
```bash
curl -X POST http://localhost:8000/fault \
     -H "Content-Type: application/json" \
     -d '{"db_unavailability": true}'
```
*(Check the subscriber logs to see it roll back transactions and log failures gracefully. Set to `false` to clear.)*

### Trigger Background Test Execution
```bash
curl -X POST http://localhost:8000/test
```
*(Returns a `report_id`. Query `curl http://localhost:8000/test/<report_id>` to view results.)*

### Download Styled PDF Validation Report
```bash
curl http://localhost:8000/reports/VEHICLE_001/pdf --output vehicle_report.pdf
```

---

## Simulated vs. Real Limitations

- **Telemetry Generation**: The telemetry values are generated via a mathematical random walk. Speed changes occur gradually (max 15 km/h per second), battery drain rates scale with speed, temperatures rise under acceleration, and GPS coordinates are updated continuously based on heading and speed.
- **MQTT Network**: In production, vehicle data is published over cellular networks (LTE/5G) which experience high latency and packet loss. Our **Fault Injector** mimics this by dropping packets and disconnecting.
- **Clock Drift**: The staleness and future-dating validation rules protect against clock drift or packet buffering on the TCU.

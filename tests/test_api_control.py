import json
from unittest.mock import MagicMock, patch
import pytest
from fastapi.testclient import TestClient
from backend.main import app, test_runs

@pytest.fixture
def client():
    # Setup test client
    with TestClient(app) as c:
        yield c

def test_get_dashboard(client):
    """
    Test that the root endpoint serves the HTML dashboard.
    """
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "Smart Vehicle" in response.text

def test_health_endpoint(client):

    """
    Test that the health endpoint successfully verifies the database connection.
    This runs against the in-memory SQLite database.
    """
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert data["database"] == "connected"

def test_control_simulator_success(client):
    """
    Test that the /simulate endpoint successfully publishes control commands via MQTT.
    """
    mock_mqtt = MagicMock()
    # mock_mqtt.publish returns (rc, mid) -> (0, 1) where 0 means success
    mock_mqtt.publish.return_value = (0, 1)
    app.state.mqtt_client = mock_mqtt

    payload = {"action": "stop"}
    response = client.post("/simulate", json=payload)
    
    assert response.status_code == 200
    assert response.json()["status"] == "success"
    
    # Verify MQTT publish was called with the correct topic and payload
    mock_mqtt.publish.assert_called_once()
    args, kwargs = mock_mqtt.publish.call_args
    assert args[0] == "simulator/control"
    
    sent_payload = json.loads(args[1])
    assert sent_payload["action"] == "stop"

def test_control_simulator_configure(client):
    """
    Test that /simulate configuration commands are properly formatted and published.
    """
    mock_mqtt = MagicMock()
    mock_mqtt.publish.return_value = (0, 1)
    app.state.mqtt_client = mock_mqtt

    payload = {"action": "configure", "interval": 0.5, "vehicle_id": "NEW_VEH_002"}
    response = client.post("/simulate", json=payload)
    
    assert response.status_code == 200
    
    args, kwargs = mock_mqtt.publish.call_args
    sent_payload = json.loads(args[1])
    assert sent_payload["action"] == "configure"
    assert sent_payload["interval"] == 0.5
    assert sent_payload["vehicle_id"] == "NEW_VEH_002"

@patch("backend.main.subprocess.run")
def test_trigger_test_run(mock_sub_run, client):
    """
    Test that the /test endpoint triggers a background test run,
    writes the report to a JSON file, and can be queried.
    """
    # Mock subprocess run to return a successful run immediately
    mock_res = MagicMock()
    mock_res.returncode = 0
    mock_res.stdout = "============================= 9 passed ============================="
    mock_res.stderr = ""
    mock_sub_run.return_value = mock_res

    # Trigger test
    response = client.post("/test")
    assert response.status_code == 200
    data = response.json()
    assert "report_id" in data
    assert data["status"] == "running"
    
    report_id = data["report_id"]
    
    # Wait briefly for background thread to complete
    import time
    timeout = 2.0
    start_time = time.time()
    report_data = None
    while time.time() - start_time < timeout:
        report_response = client.get(f"/test/{report_id}")
        assert report_response.status_code == 200
        report_data = report_response.json()
        if report_data["status"] == "completed":
            break
        time.sleep(0.1)
        
    assert report_data is not None
    assert report_data["status"] == "completed"
    assert report_data["passed"] is True
    assert "9 passed" in report_data["stdout"]
    
    # Clean up global state
    if report_id in test_runs:
        del test_runs[report_id]

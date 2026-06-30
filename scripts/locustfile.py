import random
from locust import HttpUser, task, between

class TelemetryUser(HttpUser):
    # Simulate a user thinking for 1 to 3 seconds between tasks
    wait_time = between(1, 3)

    @task(3)
    def view_latest_telemetry(self):
        """
        Query the global telemetry endpoint.
        """
        self.client.get("/telemetry?limit=20")

    @task(2)
    def view_vehicle_history(self):
        """
        Query telemetry history for a specific vehicle.
        """
        vehicle_id = random.choice(["VEHICLE_001", "VEHICLE_002", "TEST_VEHICLE"])
        self.client.get(f"/vehicle/{vehicle_id}?limit=20")

    @task(1)
    def view_active_alerts(self):
        """
        Query the active alerts.
        """
        self.client.get("/alerts?is_resolved=false")

    @task(1)
    def check_system_health(self):
        """
        Check the API and DB health.
        """
        self.client.get("/health")

import pytest
from fastapi.testclient import TestClient

from backend import runtime, security
from backend.database.connection import Base, engine
from backend.main import app


@pytest.fixture(autouse=True)
def fresh_start():
    Base.metadata.create_all(bind=engine)
    runtime.state_manager.states.clear()
    security._failures.clear()
    yield
    runtime.simulation.stop()
    Base.metadata.drop_all(bind=engine)


client = TestClient(app)


def admin_headers():
    """Log in with default credentials and return auth headers."""
    res = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert res.status_code == 200, res.text
    token = res.json()["token"]
    return {"Authorization": f"Bearer {token}"}


class TestAdminAuth:
    def test_login_success(self):
        res = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "ok"
        assert len(data["token"]) >= 32

    def test_login_wrong_password(self):
        res = client.post("/api/auth/login", json={"username": "admin", "password": "wrong"})
        assert res.status_code == 401

    def test_login_wrong_username(self):
        res = client.post("/api/auth/login", json={"username": "nobody", "password": "admin123"})
        assert res.status_code == 401

    def test_protected_endpoint_rejects_no_token(self):
        res = client.post("/api/camera/stop")
        assert res.status_code == 401

    def test_protected_endpoint_rejects_bad_token(self):
        res = client.post("/api/camera/stop", headers={"Authorization": "Bearer bogus"})
        assert res.status_code == 401

    def test_camera_frame_requires_auth(self):
        res = client.get("/api/camera/frame")
        assert res.status_code == 401

    def test_logout_invalidates_token(self):
        res = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        token = res.json()["token"]
        hdrs = {"Authorization": f"Bearer {token}"}
        assert client.post("/api/camera/stop", headers=hdrs).status_code == 200
        client.post("/api/auth/logout", headers=hdrs)
        assert client.post("/api/camera/stop", headers=hdrs).status_code == 401


class TestQueueAPI:
    def test_list_queues_empty(self):
        response = client.get("/api/queues")
        assert response.status_code == 200
        assert response.json() == []

    def test_create_queue(self):
        response = client.post("/api/queues", json={"name": "Canteen Counter 1", "location": "Building A"}, headers=admin_headers())
        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "Canteen Counter 1"
        assert data["location"] == "Building A"
        assert data["id"] is not None

    def test_list_queues_after_create(self):
        client.post("/api/queues", json={"name": "Queue 1"}, headers=admin_headers())
        client.post("/api/queues", json={"name": "Queue 2"}, headers=admin_headers())
        response = client.get("/api/queues")
        assert response.status_code == 200
        assert len(response.json()) == 2

    def test_get_queue(self):
        create_res = client.post("/api/queues", json={"name": "Test Queue"}, headers=admin_headers())
        queue_id = create_res.json()["id"]
        response = client.get(f"/api/queues/{queue_id}")
        assert response.status_code == 200
        assert response.json()["name"] == "Test Queue"

    def test_get_queue_not_found(self):
        response = client.get("/api/queues/999")
        assert response.status_code == 404


class TestLiveStatus:
    def test_live_status(self):
        create_res = client.post("/api/queues", json={"name": "Live Queue"}, headers=admin_headers())
        queue_id = create_res.json()["id"]
        response = client.get(f"/api/queues/{queue_id}/live")
        assert response.status_code == 200
        data = response.json()
        assert data["queue_id"] == queue_id
        assert "estimated_wait_minutes" in data


class TestEvents:
    def test_store_event(self):
        create_res = client.post("/api/queues", json={"name": "Event Queue"}, headers=admin_headers())
        queue_id = create_res.json()["id"]
        response = client.post("/api/events", json={
            "queue_id": queue_id,
            "queue_length": 5,
            "arrival_rate": 1.5,
            "departure_rate": 0.8,
            "active_counters": 2,
        }, headers=admin_headers())
        assert response.status_code == 200
        assert response.json()["status"] == "ok"

    def test_store_service_event(self):
        create_res = client.post("/api/queues", json={"name": "Service Queue"}, headers=admin_headers())
        queue_id = create_res.json()["id"]
        response = client.post("/api/service-events", json={
            "queue_id": queue_id,
            "person_temp_id": "person_0",
            "start_time": "2024-01-01T10:00:00",
            "end_time": "2024-01-01T10:00:30",
            "service_time": 30.0,
        }, headers=admin_headers())
        assert response.status_code == 200


class TestAnalytics:
    def test_get_analytics(self):
        create_res = client.post("/api/queues", json={"name": "Analytics Queue"}, headers=admin_headers())
        queue_id = create_res.json()["id"]
        response = client.get(f"/api/queues/{queue_id}/analytics")
        assert response.status_code == 200


class TestConfig:
    def test_create_counter(self):
        create_res = client.post("/api/queues", json={"name": "Counter Queue"}, headers=admin_headers())
        queue_id = create_res.json()["id"]
        response = client.post("/api/config/counter", json={
            "queue_id": queue_id,
            "name": "Counter 1",
        }, headers=admin_headers())
        assert response.status_code == 200
        assert response.json()["name"] == "Counter 1"


class TestModelMetrics:
    def test_model_metrics_returns_response(self):
        response = client.get("/api/model/metrics")
        assert response.status_code == 200
        data = response.json()
        # Returns either online predictor metrics or batch model info
        has_online = "linear_weight" in data or "total_updates" in data
        has_batch = "model_name" in data or "error" in data
        assert has_online or has_batch


class TestSecurity:
    def test_creating_a_queue_needs_sign_in(self):
        assert client.post("/api/queues", json={"name": "Nope"}).status_code == 401

    def test_outsiders_cannot_send_counts(self):
        assert client.post("/api/events", json={"queue_id": 1, "queue_length": 5}).status_code == 401

    def test_password_guessing_is_limited(self):
        codes = [client.post("/api/auth/login", json={"username": "admin", "password": "x"}).status_code
                 for _ in range(10)]
        assert codes[0] == 401 and codes[-1] == 429

    @pytest.mark.parametrize("path", ["/..%2f..%2fdata%2fqueue_management.db", "/%2e%2e/%2e%2e/run.py",
                                      "/..%2f..%2frun.py"])
    def test_files_outside_the_website_are_never_served(self, path):
        body = client.get(path).content
        assert b"SQLite" not in body and b"PROJECT_ROOT" not in body

    def test_camera_socket_rejects_bad_token(self):
        from starlette.websockets import WebSocketDisconnect
        with client.websocket_connect("/ws/camera") as ws:
            ws.send_json({"token": "bogus"})
            with pytest.raises(WebSocketDisconnect):
                ws.receive_json()


def make_queue(counters=1, name="Canteen"):
    return client.post("/api/queues", json={"name": name, "counters": counters},
                       headers=admin_headers()).json()["id"]


class TestLiveLine:
    def test_every_click_counts(self):
        q, h = make_queue(), admin_headers()
        lengths = [client.post(f"/api/queues/{q}/adjust?delta=1", headers=h).json()["queue_length"]
                   for _ in range(10)]
        assert lengths == list(range(1, 11))
        assert client.post(f"/api/queues/{q}/set-length?length=4", headers=h).json()["queue_length"] == 4

    def test_empty_queue_has_no_wait(self):
        q = make_queue()
        assert client.get(f"/api/queues/{q}/live").json()["estimated_wait_minutes"] == 0

    def test_join_then_call_next(self):
        q, h = make_queue(), admin_headers()
        client.post(f"/api/queues/{q}/join", headers=h)
        assert client.post(f"/api/queues/{q}/call-next", headers=h).json()["queue_length"] == 0
        assert client.post(f"/api/queues/{q}/call-next", headers=h).status_code == 409

    def test_more_counters_means_shorter_wait(self):
        h = admin_headers()
        waits = []
        for counters in (1, 3):
            q = make_queue(counters)
            client.post(f"/api/queues/{q}/set-length?length=6", headers=h)
            waits.append(client.get(f"/api/queues/{q}/live").json()["estimated_wait_minutes"])
        assert waits[1] < waits[0]

    def test_closing_every_counter_closes_the_queue(self):
        q, h = make_queue(), admin_headers()
        counter = client.get(f"/api/queues/{q}/live").json()["counters"][0]["id"]
        client.patch(f"/api/counters/{counter}", json={"active": False}, headers=h)
        live = client.get(f"/api/queues/{q}/live").json()
        assert live["is_open"] is False and live["estimated_wait_minutes"] is None

    def test_delete_queue_with_history(self):
        q, h = make_queue(), admin_headers()
        client.post(f"/api/queues/{q}/adjust?delta=3", headers=h)
        assert client.delete(f"/api/queues/{q}", headers=h).status_code == 200
        assert client.get(f"/api/queues/{q}").status_code == 404


class TestOnline:
    KEY = {"X-Camera-Key": "test-camera-key"}

    def test_camera_key_is_enough_to_send_counts(self):
        q = make_queue()
        for _ in range(3):
            r = client.post("/api/events", json={"queue_id": q, "queue_length": 4}, headers=self.KEY)
        assert r.status_code == 200
        assert client.get(f"/api/queues/{q}/live").json()["queue_length"] == 4
        assert client.post("/api/events", json={"queue_id": q}, headers={"X-Camera-Key": "bad"}).status_code == 401
        assert client.get("/api/camera/connection").status_code == 401

    def test_remote_waits_teach_the_model(self):
        q = make_queue()
        before = client.get("/api/model/metrics").json()["total_updates"]
        r = client.post("/api/waiting-events", headers=self.KEY, json={
            "queue_id": q, "person_temp_id": "a", "queue_enter_time": "2026-12-23T10:00:00Z",
            "actual_wait": 90, "features": {"queue_length": 2}})
        assert r.status_code == 200
        assert client.get("/api/model/metrics").json()["total_updates"] == before + 1

    def test_line_survives_a_restart(self):
        from backend.database.connection import SessionLocal
        from backend.services.queue_service import QueueStateManager, sync_from_database
        q = make_queue()
        client.post(f"/api/queues/{q}/set-length?length=6", headers=admin_headers())
        fresh = QueueStateManager()
        with SessionLocal() as db:
            runtime.state_manager.save_learning(db)
            sync_from_database(fresh, db)
            fresh.load_learning(db)
        assert fresh.get(q).length == 6

    def test_weak_password_cannot_go_online(self):
        import os
        import subprocess
        import sys
        env = {**os.environ, "HOSTED": "1", "ADMIN_PASSWORD": "admin123"}
        done = subprocess.run([sys.executable, "-c", "import backend.config"], env=env, capture_output=True, text=True)
        assert done.returncode != 0 and "ADMIN_PASSWORD" in done.stderr


class TestSimulation:
    def test_simulation_never_touches_real_history(self):
        q, h = make_queue(2), admin_headers()
        assert client.post("/api/simulation/start", headers=h).json()["running"]
        assert client.get(f"/api/queues/{q}/analytics").json()["total_observations"] > 100
        assert client.get("/api/model/metrics").json()["simulated"] is True
        client.post("/api/simulation/stop", headers=h)
        assert client.get(f"/api/queues/{q}/analytics").json()["total_observations"] == 0
        assert client.get(f"/api/queues/{q}/live").json()["queue_length"] == 0

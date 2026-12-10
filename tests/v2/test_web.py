import base64
import tempfile
import unittest
from pathlib import Path

from viral.config import Config
from viral.db import Database
from viral.web import create_app


def basic(user: str, password: str) -> dict:
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    return {"Authorization": f"Basic {token}"}


class TestDashboard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.url = f"sqlite:///{Path(self.tmp.name) / 'web.db'}"
        self.config = Config(
            database_url=self.url,
            app_env="development",
            dashboard_password="",
        )
        self.app = create_app(self.config)
        self.client = self.app.test_client()
        self.db = Database(self.url)

    def tearDown(self):
        self.tmp.cleanup()

    def test_healthz(self):
        response = self.client.get("/healthz")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"ok": True})

    def test_index_and_status(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        response = self.client.get("/api/status")
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        for key in ("jobs", "posts", "sources", "candidates", "clips", "due"):
            self.assertIn(key, data)

    def test_ingest_enqueues_job(self):
        response = self.client.post("/api/ingest", json={"url": "https://youtu.be/x"})
        self.assertEqual(response.status_code, 202)
        job_id = response.get_json()["job_id"]
        with self.db.connect() as conn:
            row = self.db.fetchone(conn, "SELECT * FROM jobs WHERE id = ?", (job_id,))
        self.assertEqual(row["type"], "ingest")

    def test_ingest_requires_url(self):
        response = self.client.post("/api/ingest", json={})
        self.assertEqual(response.status_code, 400)

    def test_render_validation_and_enqueue(self):
        bad = self.client.post("/api/render", json={"input_path": "x"})
        self.assertEqual(bad.status_code, 400)

        good = self.client.post(
            "/api/render",
            json={"input_path": "x.mp4", "start_s": 1, "end_s": 30},
        )
        self.assertEqual(good.status_code, 202)

    def test_publish_enqueues_job(self):
        response = self.client.post("/api/publish", json={"post_id": 5})
        self.assertEqual(response.status_code, 202)


class TestDashboardAuth(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.config = Config(
            database_url=f"sqlite:///{Path(self.tmp.name) / 'auth.db'}",
            app_env="production",
            dashboard_user="admin",
            dashboard_password="secret",
        )
        self.client = create_app(self.config).test_client()

    def tearDown(self):
        self.tmp.cleanup()

    def test_requires_auth_in_production(self):
        self.assertEqual(self.client.get("/api/status").status_code, 401)
        self.assertEqual(self.client.get("/healthz").status_code, 200)

    def test_accepts_correct_basic_auth(self):
        response = self.client.get("/api/status", headers=basic("admin", "secret"))
        self.assertEqual(response.status_code, 200)

    def test_rejects_wrong_password(self):
        response = self.client.get("/api/status", headers=basic("admin", "nope"))
        self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()

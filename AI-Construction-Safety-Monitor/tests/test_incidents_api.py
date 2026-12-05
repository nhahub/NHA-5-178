"""API tests for incident persistence, listing/filtering, review lifecycle and error handling."""
import importlib.util
import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_pipeline as p0  # noqa: E402  (fake pipeline shared with the P0 tests)
from db_support import TestDatabase, frame, person  # noqa: E402
from db.config import Database, get_database  # noqa: E402
from db.persistence import persist_incidents  # noqa: E402
from safety_rules.ppe_rules import PPERules  # noqa: E402

HAS_API_DEPS = all(importlib.util.find_spec(m) for m in ("fastapi", "httpx", "multipart"))


@unittest.skipUnless(HAS_API_DEPS, "fastapi, httpx and python-multipart are required for API tests")
class IncidentApiTestCase(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient
        from api import main
        self.main = main
        self.test_db = TestDatabase()
        self.db = self.test_db.database
        main.app.dependency_overrides[get_database] = lambda: self.db
        self.pipeline_patch = mock.patch.object(main, "get_pipeline", return_value=p0.SpyPipeline())
        self.pipeline_patch.start()
        self.client = TestClient(main.app)
        ok, encoded = cv2.imencode(".png", np.full((240, 320, 3), 90, dtype=np.uint8))
        self.png = encoded.tobytes()

    def tearDown(self):
        self.pipeline_patch.stop()
        self.main.app.dependency_overrides.clear()
        self.test_db.close()

    def upload(self, data=None, **params):
        return self.client.post("/predict/image", params=params,
                                files={"file": ("site.png", data or self.png, "image/png")})

    def seed(self, specs):
        """specs: [(ppe kind, day)] -> created incident ids (one source each)."""
        ids = []
        for n, (kind, day) in enumerate(specs):
            incidents = PPERules().process(frame(0, [person(kind=kind)]))
            ids += persist_incidents(self.db, {"kind": "video", "name": f"v{n}.mp4", "uri": f"v{n}.mp4",
                                               "fingerprint": f"{n:064d}"}, incidents,
                                     detected_at=datetime(2026, 12, day, 9, n))["created_ids"]
        return ids

    def assertError(self, response, status, code):
        self.assertEqual(response.status_code, status, response.text)
        body = response.json()
        self.assertEqual(body["code"], code, body)
        self.assertIsInstance(body["detail"], str)
        return body


class PredictPersistenceTests(IncidentApiTestCase):
    def test_default_predict_response_is_unchanged_and_stores_nothing(self):
        response = self.upload()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn("persistence", response.json())
        self.assertEqual(self.client.get("/incidents").json()["total"], 0)

    def test_persisted_incident_can_be_retrieved_with_evidence_image(self):
        body = self.upload(persist="true", camera_label="Gate 2").json()
        saved = body["persistence"]
        self.assertEqual(len(saved["created_incident_ids"]), 1)
        incident_id = saved["created_incident_ids"][0]
        listing = self.client.get("/incidents").json()
        self.assertEqual((listing["total"], listing["items"][0]["id"]), (1, incident_id))
        detail = self.client.get(f"/incidents/{incident_id}").json()
        self.assertEqual(detail["review_status"], "unverified_model_output")
        self.assertEqual(detail["incident_type"], "missing_vest")
        self.assertEqual(detail["source"]["camera_label"], "Gate 2")
        self.assertEqual(detail["evidence"][0]["class_name"], "NoVest")
        self.assertEqual(detail["confidence"], body["incidents"][0]["confidence"])
        image = self.client.get(f"/incidents/{incident_id}/evidence-image")
        self.assertEqual((image.status_code, image.headers["content-type"]), (200, "image/jpeg"))
        self.assertIsNotNone(cv2.imdecode(np.frombuffer(image.content, np.uint8), cv2.IMREAD_COLOR))

    def test_reuploading_the_same_image_does_not_duplicate(self):
        first = self.upload(persist="true").json()["persistence"]
        second = self.upload(persist="true").json()["persistence"]
        self.assertEqual(second["created_incident_ids"], [])
        self.assertEqual(second["duplicate_incident_ids"], first["created_incident_ids"])
        self.assertEqual(self.client.get("/incidents").json()["total"], 1)

    def test_persist_without_database_is_rejected_before_inference(self):
        self.main.app.dependency_overrides[get_database] = lambda: None
        spy = p0.SpyPipeline()
        with mock.patch.object(self.main, "get_pipeline", return_value=spy):
            self.assertError(self.upload(persist="true"), 503, "database_not_configured")
        self.assertEqual(spy.analyze_calls, 0)
        self.assertError(self.client.get("/incidents"), 503, "database_not_configured")
        self.assertEqual(self.upload().status_code, 200)  # analysis without persistence still works

    def test_unreachable_database_returns_503(self):
        broken = Database("sqlite:///" + (Path(self.test_db.tmp.name) / "missing" / "x.db").as_posix())
        self.main.app.dependency_overrides[get_database] = lambda: broken
        with self.assertLogs("safety_monitor.api", "ERROR") as logs:
            body = self.assertError(self.client.get("/incidents"), 503, "database_unavailable")
            health = self.client.get("/health")
        self.assertNotIn("sqlite", str(body))  # internal details stay in the server log
        self.assertTrue(any("unable to open database file" in line for line in logs.output))
        self.assertEqual((health.status_code, health.json()["database"]), (503, "unavailable"))
        broken.dispose()

    def test_health_reports_database(self):
        self.assertEqual(self.client.get("/health").json(),
                         {"status": "healthy", "models_loaded": True, "database": "ok"})


class ListingApiTests(IncidentApiTestCase):
    def test_pagination_and_filters(self):
        ids = self.seed([("vest", 1), ("helmet", 1), ("vest", 2), ("helmet", 3), ("vest", 3)])
        page = self.client.get("/incidents", params={"page": 2, "page_size": 2}).json()
        self.assertEqual((page["total"], page["pages"], [i["id"] for i in page["items"]]), (5, 3, [ids[2], ids[1]]))
        vest = self.client.get("/incidents", params={"type": "missing_vest"}).json()
        self.assertEqual(vest["total"], 3)
        dated = self.client.get("/incidents", params={"date_from": "2026-12-03", "date_to": "2026-12-03"}).json()
        self.assertEqual(sorted(i["id"] for i in dated["items"]), sorted(ids[3:]))
        self.client.post(f"/incidents/{ids[0]}/confirm", json={"reviewer": "lead"})
        confirmed = self.client.get("/incidents", params={"status": "confirmed"}).json()
        self.assertEqual([i["id"] for i in confirmed["items"]], [ids[0]])
        combined = self.client.get("/incidents", params={"status": "unverified_model_output", "type": "missing_vest",
                                                         "date_from": "2026-12-02"}).json()
        self.assertEqual([i["id"] for i in combined["items"]], [ids[4], ids[2]])

    def test_invalid_query_parameters(self):
        for params in ({"status": "approved"}, {"type": "missing_gloves"}, {"date_from": "2026-13-01"},
                       {"page": 0}, {"page_size": 101}, {"page": "abc"}, {"source_id": 0}):
            with self.subTest(params=params):
                body = self.assertError(self.client.get("/incidents", params=params), 422, "validation_error")
                self.assertTrue(body["errors"])
        self.assertError(self.client.get("/incidents", params={"date_from": "2026-12-05", "date_to": "2026-12-01"}),
                         400, "invalid_date_range")


class ReviewApiTests(IncidentApiTestCase):
    def setUp(self):
        super().setUp()
        self.ids = self.seed([("vest", 1), ("helmet", 1)])

    def test_confirm_then_dismiss_lifecycle(self):
        confirmed = self.client.post(f"/incidents/{self.ids[0]}/confirm",
                                     json={"reviewer": "  Site Lead  ", "note": "Verified on footage."})
        self.assertEqual(confirmed.status_code, 200, confirmed.text)
        review = confirmed.json()["review"]
        self.assertEqual((review["status"], review["reviewed_by"], review["note"]),
                         ("confirmed", "Site Lead", "Verified on footage."))
        self.assertTrue(review["reviewed_at"].endswith("Z"))
        dismissed = self.client.post(f"/incidents/{self.ids[1]}/dismiss", json={"reviewer": "Site Lead"})
        self.assertEqual(dismissed.json()["review_status"], "dismissed")
        for action in ("confirm", "dismiss"):
            body = self.assertError(self.client.post(f"/incidents/{self.ids[0]}/{action}", json={"reviewer": "x"}),
                                    409, "already_reviewed")
            self.assertIn("confirmed", body["detail"])
        self.assertEqual(self.client.get(f"/incidents/{self.ids[0]}").json()["review"]["reviewed_by"], "Site Lead")

    def test_review_validation_and_not_found(self):
        url = f"/incidents/{self.ids[0]}/confirm"
        for payload in (None, {}, {"reviewer": "   "}, {"reviewer": "x" * 101},
                        {"reviewer": "a", "note": "n" * 1001}, {"reviewer": "a", "status": "confirmed"}):
            with self.subTest(payload=payload):
                self.assertError(self.client.post(url, json=payload), 422, "validation_error")
        self.assertError(self.client.post("/incidents/0/confirm", json={"reviewer": "a"}), 422, "validation_error")
        self.assertError(self.client.post("/incidents/999999/dismiss", json={"reviewer": "a"}),
                         404, "incident_not_found")
        self.assertError(self.client.get("/incidents/999999"), 404, "incident_not_found")
        self.assertError(self.client.get(f"/incidents/{self.ids[0]}/evidence-image"), 404, "evidence_not_found")
        self.assertEqual(self.client.get(f"/incidents/{self.ids[0]}").json()["review_status"],
                         "unverified_model_output")

    def test_cors_allows_the_dashboard_origin_only(self):
        origin = "http://localhost:5173"
        preflight = self.client.options(f"/incidents/{self.ids[0]}/confirm", headers={
            "Origin": origin, "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type"})
        self.assertEqual(preflight.status_code, 200, preflight.text)
        self.assertEqual(preflight.headers["access-control-allow-origin"], origin)
        listing = self.client.get("/incidents", headers={"Origin": origin})
        self.assertEqual(listing.headers["access-control-allow-origin"], origin)
        other = self.client.get("/incidents", headers={"Origin": "http://evil.example"})
        self.assertNotIn("access-control-allow-origin", other.headers)

    def test_unknown_route_and_method_use_error_shape(self):
        self.assertError(self.client.get("/no-such-route"), 404, "not_found")
        self.assertError(self.client.delete(f"/incidents/{self.ids[0]}"), 405, "method_not_allowed")


if __name__ == "__main__":
    unittest.main()

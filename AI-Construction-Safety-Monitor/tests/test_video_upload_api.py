"""P3 video upload API: validation, size limits while receiving, queue limit, job status, retry,
and end-to-end processing into incidents/evidence through the unchanged rules and persistence.

The worker runs synchronously here (run_once) with a deterministic frame analyzer; the real
models are exercised in test_video_worker.RealModelVideoTests.
"""
import importlib.util
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np
from sqlalchemy import inspect

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_pipeline as p0  # noqa: E402
from db_support import TestDatabase, person  # noqa: E402
from db.config import get_database  # noqa: E402
from db.models import VideoJob  # noqa: E402
from processing import video_worker as vw  # noqa: E402

HAS_API_DEPS = all(importlib.util.find_spec(m) for m in ("fastapi", "httpx", "multipart"))
FPS, SIZE = 4, (48, 64)
BRIGHT, DARK = 200, 0
BOX = (5, 2, 40, 46)


def write_video(path, values, fps=FPS, size=SIZE, fourcc="MJPG"):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*fourcc), fps, (size[1], size[0]))
    if not writer.isOpened():
        raise unittest.SkipTest(f"No OpenCV {fourcc} video writer available")
    for value in values:
        writer.write(np.full((*size, 3), value, dtype=np.uint8))
    writer.release()
    return Path(path).read_bytes()


class FakeAnalyzer:
    """A worker without a missing vest in dark frames and one person missing a vest in bright frames."""

    def __init__(self, fail_calls=(), on_call=None):
        self.calls, self.fail_calls, self.on_call = 0, set(fail_calls), on_call

    def __call__(self, frame):
        self.calls += 1
        if self.on_call:
            self.on_call(self.calls)
        if self.calls in self.fail_calls or "all" in self.fail_calls:
            raise RuntimeError("inference failed")
        return ([person(box=BOX)] if frame.mean() > 100 else []), []


@unittest.skipUnless(HAS_API_DEPS, "fastapi, httpx and python-multipart are required for API tests")
class VideoApiTestCase(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient
        from api import main
        self.main = main
        self.test_db = TestDatabase()
        self.db = self.test_db.database
        self.tmp = Path(self.test_db.tmp.name)
        self.uploads = self.tmp / "uploads"
        self.analyzer = FakeAnalyzer()
        self.worker = vw.VideoJobWorker(self.db, self.uploads, lambda f: self.analyzer(f),
                                        background=False, progress_interval=0)
        main.app.dependency_overrides[get_database] = lambda: self.db
        main.app.state.video_worker = self.worker
        self.client = TestClient(main.app)
        # Sampled at 2 FPS: frames 0, 2, 4, 6 -> bright, bright, dark, bright -> incidents at 0 and 6.
        self.video = write_video(self.tmp / "clip.avi", [BRIGHT, BRIGHT, BRIGHT, BRIGHT, DARK, DARK, BRIGHT, BRIGHT])

    def tearDown(self):
        self.main.app.dependency_overrides.clear()
        self.main.app.state.video_worker = None
        self.worker.stop()
        self.test_db.close()

    def upload(self, data=None, name="clip.avi", **form):
        return self.client.post("/videos", files={"file": (name, self.video if data is None else data,
                                                           "application/octet-stream")}, data=form)

    def upload_ok(self, **kwargs):
        response = self.upload(**kwargs)
        self.assertEqual(response.status_code, 202, response.text)
        return response.json()

    def job(self, job_id):
        response = self.client.get(f"/videos/{job_id}")
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def assertError(self, response, status, code):
        self.assertEqual(response.status_code, status, response.text)
        body = response.json()
        self.assertEqual(body["code"], code, body)
        self.assertIsInstance(body["detail"], str)
        return body

    def job_dirs(self):
        return sorted(p.name for p in self.uploads.iterdir()) if self.uploads.exists() else []


class UploadValidationTests(VideoApiTestCase):
    def test_valid_upload_is_stored_and_queued(self):
        job = self.upload_ok(camera_label="  Gate 1  ")
        self.assertEqual(job["status"], "queued")
        self.assertEqual(job["filename"], "clip.avi")
        self.assertEqual(job["camera_label"], "Gate 1")
        self.assertEqual(job["size_bytes"], len(self.video))
        self.assertEqual(job["video"]["width"], SIZE[1])
        self.assertEqual(job["video"]["height"], SIZE[0])
        self.assertEqual(job["video"]["reported_frames"], 8)
        self.assertAlmostEqual(job["video"]["duration_seconds"], 2.0)
        self.assertEqual((job["sample_fps"], job["expected_frames"], job["processed_frames"]), (2.0, 4, 0))
        self.assertEqual(job["progress_percent"], 0)
        stored = self.uploads / job["id"] / "clip.avi"
        self.assertEqual(stored.read_bytes(), self.video)
        import hashlib
        self.assertEqual(job["fingerprint"], hashlib.sha256(self.video).hexdigest())

    def test_mp4_upload_is_accepted(self):
        data = write_video(self.tmp / "c.mp4", [BRIGHT] * 4, fourcc="mp4v")
        self.assertEqual(self.upload_ok(data=data, name="Site Cam.MP4")["filename"], "Site Cam.MP4")

    def test_unsupported_file_types_are_rejected_before_storing(self):
        for name in ("notes.txt", "clip.gif", "video", "clip.mp4.exe", "clip.webm", ".avi"):
            with self.subTest(name=name):
                self.assertError(self.upload(name=name), 400, "unsupported_video_type")
        self.assertEqual(self.job_dirs(), [])

    def test_corrupted_or_fake_videos_are_rejected_and_removed(self):
        for name, data in (("random.mp4", os.urandom(4096)), ("text.avi", b"not a video " * 100),
                           ("truncated.avi", self.video[:200])):
            with self.subTest(name=name):
                self.assertError(self.upload(data=data, name=name), 422, "invalid_video")
        self.assertEqual(self.job_dirs(), [])
        self.assertEqual(self.client.get("/videos").json()["total"], 0)

    def test_empty_upload_is_rejected(self):
        self.assertError(self.upload(data=b""), 400, "empty_upload")
        self.assertEqual(self.job_dirs(), [])

    def test_too_long_and_too_large_resolution_are_rejected(self):
        with mock.patch.object(vw, "MAX_DURATION_SECONDS", 1):
            self.assertError(self.upload(), 422, "video_too_long")
        with mock.patch.object(vw, "MAX_LONG_SIDE", 32):
            self.assertError(self.upload(), 422, "video_resolution_too_large")
        self.assertEqual(self.job_dirs(), [])

    def test_camera_label_is_limited(self):
        self.assertError(self.upload(camera_label="x" * 101), 422, "validation_error")

    def test_unsafe_filenames_cannot_escape_the_upload_directory(self):
        root = self.uploads.resolve()
        for name, stored in (("../../evil.avi", "evil.avi"), ("..\\..\\evil.avi", "evil.avi"),
                             ("C:\\Windows\\System32\\x.avi", "x.avi"), ("/etc/passwd.avi", "passwd.avi"),
                             ("CON.avi", "_CON.avi"), ("a b<>|?*:.avi", "a_b.avi"), ("..x.avi", "x.avi"),
                             ("!!!.avi", "video.avi"), ("clip.AVI", "clip.avi")):
            with self.subTest(name=name):
                job = self.upload_ok(name=name)
                path = (root / job["id"] / stored)
                self.assertTrue(path.is_file(), name)
                self.assertEqual(path.resolve().parent.parent, root)
            # Each job gets its own directory; finish it so the queue limit is not reached.
            self.worker.run_once()
        self.assertFalse((self.tmp / "evil.avi").exists())
        for name in ("..avi", "....avi", "../..", "..\\"):  # nothing but dots/separators: no extension
            with self.subTest(name=name):
                self.assertError(self.upload(name=name), 400, "unsupported_video_type")
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), ["clip.avi", "evidence", "test.db", "uploads"])


class UploadSizeLimitTests(VideoApiTestCase):
    """Limits are enforced while the request is received, not only after multipart parsing."""

    def test_declared_content_length_over_limit_is_refused_before_reading(self):
        with mock.patch.object(vw, "MAX_VIDEO_BYTES", 4096), \
                mock.patch.object(vw, "MULTIPART_OVERHEAD_BYTES", 1024):
            body = self.assertError(self.upload(data=b"\0" * 20_000, name="big.avi"), 413, "upload_too_large")
        self.assertIn("MiB", body["detail"])
        self.assertEqual(self.job_dirs(), [])

    def test_chunked_upload_without_content_length_is_cut_off(self):
        boundary = "p3testboundary"
        head = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"big.avi\"\r\n"
                "Content-Type: video/x-msvideo\r\n\r\n").encode()
        tail = f"\r\n--{boundary}--\r\n".encode()
        sent = []

        def chunks():
            yield head
            for _ in range(64):  # 64 x 16 KiB = 1 MiB, far over the patched limit
                sent.append(1)
                yield b"\0" * 16384
            yield tail

        with mock.patch.object(vw, "MAX_VIDEO_BYTES", 4096), \
                mock.patch.object(vw, "MULTIPART_OVERHEAD_BYTES", 1024):
            response = self.client.post("/videos", content=chunks(),
                                        headers={"content-type": f"multipart/form-data; boundary={boundary}"})
        self.assertError(response, 413, "upload_too_large")
        self.assertEqual(self.job_dirs(), [])

    def test_file_over_limit_inside_allowed_body_is_rejected_and_removed(self):
        with mock.patch.object(vw, "MAX_VIDEO_BYTES", len(self.video) - 1):
            self.assertError(self.upload(), 413, "upload_too_large")
        self.assertEqual(self.job_dirs(), [])

    def test_upload_at_exact_limit_is_accepted(self):
        with mock.patch.object(vw, "MAX_VIDEO_BYTES", len(self.video)):
            self.upload_ok()

    def test_other_endpoints_are_not_limited_by_the_video_guard(self):
        with mock.patch.object(vw, "MAX_VIDEO_BYTES", 10), mock.patch.object(vw, "MULTIPART_OVERHEAD_BYTES", 0), \
                mock.patch.object(self.main, "get_pipeline", return_value=p0.SpyPipeline()):
            ok, png = cv2.imencode(".png", np.full((60, 80, 3), 90, dtype=np.uint8))
            response = self.client.post("/predict/image", files={"file": ("a.png", png.tobytes(), "image/png")})
        self.assertEqual(response.status_code, 200, response.text)


class QueueAndStatusTests(VideoApiTestCase):
    def test_queue_is_limited_to_five_active_jobs(self):
        ids = [self.upload_ok()["id"] for _ in range(5)]
        self.assertError(self.upload(), 429, "queue_full")
        self.assertEqual(sorted(self.job_dirs()), sorted(ids))
        self.worker.run_once()  # one finishes -> room for one more
        self.upload_ok()
        self.assertError(self.upload(), 429, "queue_full")

    def test_status_lookup_errors(self):
        self.assertError(self.client.get("/videos/00000000-0000-0000-0000-000000000000"), 404, "job_not_found")
        self.assertError(self.client.get("/videos/not-a-uuid"), 422, "validation_error")
        # Encoded separators decode to a path that matches no route: nothing outside /videos is reachable.
        self.assertError(self.client.get("/videos/..%2F..%2Fincidents"), 404, "not_found")

    def test_list_is_newest_first_and_paginated(self):
        ids = [self.upload_ok(camera_label=f"c{i}")["id"] for i in range(3)]
        body = self.client.get("/videos", params={"page_size": 2}).json()
        self.assertEqual((body["total"], body["pages"], len(body["items"])), (3, 2, 2))
        listed = body["items"] + self.client.get("/videos", params={"page_size": 2, "page": 2}).json()["items"]
        self.assertEqual(sorted(j["id"] for j in listed), sorted(ids))
        created = [j["created_at"] for j in listed]
        self.assertEqual(created, sorted(created, reverse=True))

    def test_database_not_configured(self):
        self.main.app.dependency_overrides[get_database] = lambda: None
        self.assertError(self.upload(), 503, "database_not_configured")
        self.assertError(self.client.get("/videos"), 503, "database_not_configured")

    def test_missing_jobs_table_disables_videos_without_creating_tables(self):
        VideoJob.__table__.drop(self.db.engine)
        worker = vw.VideoJobWorker(self.db, self.uploads, FakeAnalyzer(), background=False)
        self.main.app.state.video_worker = worker
        self.assertError(self.upload(), 503, "video_jobs_unavailable")
        self.assertError(self.client.get("/videos"), 503, "video_jobs_unavailable")
        self.assertFalse(inspect(self.db.engine).has_table("video_jobs"))
        self.assertEqual(self.client.get("/incidents").status_code, 200)  # P1 endpoints unaffected
        self.assertEqual(self.job_dirs(), [])


class ProcessingTests(VideoApiTestCase):
    def incidents(self, source_id):
        return self.client.get("/incidents", params={"source_id": source_id}).json()["items"]

    def test_successful_processing_end_to_end(self):
        seen = []
        job_id = None
        self.analyzer.on_call = lambda n: seen.append(self.job(job_id) if job_id else None)
        job_id = self.upload_ok(camera_label="Gate 1")["id"]
        self.assertEqual(self.job(job_id)["status"], "queued")

        self.assertEqual(self.worker.run_once(), job_id)
        self.assertIsNone(self.worker.run_once())  # queue empty

        # Transitions and real progress observed while frames were being analysed.
        self.assertEqual({s["status"] for s in seen}, {"processing"})
        self.assertEqual([s["processed_frames"] for s in seen], [0, 1, 2, 3])
        self.assertEqual([s["progress_percent"] for s in seen], [0, 25, 50, 75])
        self.assertTrue(all(s["started_at"] for s in seen))

        job = self.job(job_id)
        self.assertEqual(job["status"], "completed")
        self.assertEqual((job["processed_frames"], job["expected_frames"], job["decoded_frames"]), (4, 4, 8))
        self.assertEqual((job["progress_percent"], job["frame_errors"], job["rules_status"]), (100, 0, "complete"))
        self.assertEqual((job["incidents_detected"], job["incidents_created"], job["incidents_already_recorded"]),
                         (2, 2, 0))
        self.assertIsNone(job["error"])
        self.assertTrue(job["finished_at"])
        self.assertEqual(job["attempts"], 1)

        items = self.incidents(job["source_id"])
        self.assertEqual(sorted((i["frame_index"], i["timestamp_seconds"]) for i in items), [(0, 0.0), (6, 1.5)])
        for item in items:
            self.assertEqual(item["review_status"], "unverified_model_output")
            self.assertEqual(item["incident_type"], "missing_vest")
            detail = self.client.get(f"/incidents/{item['id']}").json()
            self.assertEqual(detail["source"]["id"], job["source_id"])
            self.assertEqual(detail["source"]["kind"], "video")
            self.assertEqual(detail["source"]["name"], "clip.avi")
            self.assertEqual(detail["source"]["camera_label"], "Gate 1")
            self.assertEqual(detail["source"]["fingerprint"], job["fingerprint"])
            self.assertEqual(detail["person_box"], list(map(float, BOX)))
            self.assertEqual([e["class_name"] for e in detail["evidence"]], ["NoVest"])
            self.assertTrue(detail["evidence_image_path"].startswith(f"source_{job['source_id']}/"))
            image = self.client.get(f"/incidents/{item['id']}/evidence-image")
            self.assertEqual((image.status_code, image.headers["content-type"]), (200, "image/jpeg"))
            decoded = cv2.imdecode(np.frombuffer(image.content, np.uint8), cv2.IMREAD_COLOR)
            self.assertEqual(decoded.shape[:2], SIZE)
        self.assertTrue((self.uploads / job_id / "results.json").is_file())

    def test_reprocessing_the_same_video_creates_no_duplicates_and_keeps_reviews(self):
        first = self.upload_ok()["id"]
        self.worker.run_once()
        source_id = self.job(first)["source_id"]
        incident_id = self.incidents(source_id)[0]["id"]
        review = self.client.post(f"/incidents/{incident_id}/confirm", json={"reviewer": "Omar", "note": "ok"})
        self.assertEqual(review.status_code, 200, review.text)

        for _ in range(2):
            again = self.upload_ok()["id"]
            self.assertNotEqual(again, first)
            self.worker.run_once()
            job = self.job(again)
            self.assertEqual(job["status"], "completed")
            self.assertEqual((job["incidents_detected"], job["incidents_created"],
                              job["incidents_already_recorded"]), (2, 0, 2))
            self.assertEqual(job["source_id"], source_id)
        self.assertEqual(self.client.get("/incidents").json()["total"], 2)
        detail = self.client.get(f"/incidents/{incident_id}").json()
        self.assertEqual((detail["review_status"], detail["review"]["reviewed_by"]), ("confirmed", "Omar"))
        self.assertEqual(self.client.post(f"/incidents/{incident_id}/dismiss", json={"reviewer": "X"}).status_code,
                         409)

    def test_partial_processing_completes_with_frame_errors(self):
        self.analyzer.fail_calls = {2}
        job_id = self.upload_ok()["id"]
        self.worker.run_once()
        job = self.job(job_id)
        self.assertEqual((job["status"], job["rules_status"], job["frame_errors"]), ("completed", "partial", 1))
        self.assertEqual(job["processed_frames"], 4)
        # Frame 2's error resets episode continuity (unchanged rules), so frame 0 and frame 6 still count.
        self.assertEqual(sorted(i["frame_index"] for i in self.incidents(job["source_id"])), [0, 6])

    def test_failure_when_no_frame_can_be_processed(self):
        self.analyzer.fail_calls = {"all"}
        job_id = self.upload_ok()["id"]
        self.worker.run_once()
        job = self.job(job_id)
        self.assertEqual(job["status"], "failed")
        self.assertEqual(job["error"], "No sampled frame could be processed (4 frame error(s)).")
        self.assertEqual((job["processed_frames"], job["frame_errors"], job["incidents_created"]), (4, 4, None))
        self.assertIsNone(job["progress_percent"] if job["expected_frames"] is None else None)
        self.assertNotEqual(job["progress_percent"], 100)
        self.assertEqual(self.client.get("/incidents").json()["total"], 0)

    def test_failure_when_models_are_unavailable_does_not_leak_details(self):
        self.worker.prepare = mock.Mock(side_effect=FileNotFoundError("C:/secret/best.pt"))
        job_id = self.upload_ok()["id"]
        self.worker.run_once()
        job = self.job(job_id)
        self.assertEqual((job["status"], job["error"]), ("failed", "Detection models are unavailable on the server."))
        self.assertEqual(self.analyzer.calls, 0)

    def test_failure_when_stored_file_is_missing_or_changed(self):
        missing = self.upload_ok()
        (self.uploads / missing["id"] / "clip.avi").unlink()
        changed = self.upload_ok()
        (self.uploads / changed["id"] / "clip.avi").write_bytes(self.video[:-10] + b"0123456789")
        self.worker.run_once()
        self.worker.run_once()
        self.assertEqual(self.job(missing["id"])["error"], "The uploaded video file is missing on the server.")
        self.assertEqual(self.job(changed["id"])["error"], "The stored video no longer matches the uploaded file.")

    def test_unexpected_error_fails_the_job_with_a_safe_message(self):
        job_id = self.upload_ok()["id"]
        with mock.patch.object(vw, "persist_video_incidents", side_effect=RuntimeError("secret C:/path")):
            self.worker.run_once()
        job = self.job(job_id)
        self.assertEqual(job["status"], "failed")
        self.assertNotIn("secret", job["error"])
        self.assertIn("RuntimeError", job["error"])

    def test_retry_only_for_failed_jobs(self):
        self.analyzer.fail_calls = {"all"}
        job_id = self.upload_ok()["id"]
        self.assertError(self.client.post(f"/videos/{job_id}/retry"), 409, "job_not_retryable")  # queued
        self.worker.run_once()
        self.assertEqual(self.job(job_id)["status"], "failed")

        response = self.client.post(f"/videos/{job_id}/retry")
        self.assertEqual(response.status_code, 202, response.text)
        retried = response.json()
        self.assertEqual((retried["status"], retried["processed_frames"], retried["error"], retried["frame_errors"]),
                         ("queued", 0, None, 0))
        self.analyzer.fail_calls = set()
        self.worker.run_once()
        job = self.job(job_id)
        self.assertEqual((job["status"], job["attempts"], job["incidents_created"]), ("completed", 2, 2))
        self.assertError(self.client.post(f"/videos/{job_id}/retry"), 409, "job_not_retryable")  # completed
        self.assertError(self.client.post("/videos/00000000-0000-0000-0000-000000000000/retry"), 404,
                         "job_not_found")

    def test_interrupted_job_is_marked_failed_on_restart_and_queued_jobs_resume(self):
        from db.video_jobs import claim_next
        stuck = self.upload_ok()["id"]
        waiting = self.upload_ok()["id"]
        with self.db.Session() as session:
            self.assertEqual(claim_next(session).id, stuck)  # a worker took it, then the server stopped
        restarted = vw.VideoJobWorker(self.db, self.uploads, FakeAnalyzer(), background=False)
        self.main.app.state.video_worker = restarted
        restarted.ensure_ready()
        job = self.job(stuck)
        self.assertEqual(job["status"], "failed")
        self.assertIn("server stopped", job["error"])
        self.assertEqual(self.job(waiting)["status"], "queued")
        self.assertEqual(restarted.run_once(), waiting)
        self.assertEqual(self.job(waiting)["status"], "completed")


@unittest.skipUnless(HAS_API_DEPS, "fastapi, httpx and python-multipart are required for API tests")
class SharedPipelineTests(unittest.TestCase):
    def test_video_frames_use_the_shared_pipeline_under_the_inference_lock(self):
        from api import main

        class LockCheckingPipeline(p0.SpyPipeline):
            def analyze(self, image):
                assert main._inference_lock.locked(), "video inference must hold the shared lock"
                return super().analyze(image)

        spy = LockCheckingPipeline()
        with mock.patch.object(main, "get_pipeline", return_value=spy):
            associations, detections = main.analyze_video_frame(np.zeros((20, 30, 3), np.uint8))
        self.assertEqual(spy.analyze_calls, 1)
        self.assertIsInstance(associations, list)
        self.assertIsInstance(detections, list)
        self.assertFalse(main._inference_lock.locked())


if __name__ == "__main__":
    unittest.main()

"""M6 / M1 Annotated Video: a separate, optional post-processing feature on top of completed video jobs.

Covers the renderer (sizes, frame states, drawing), the real Media Foundation H.264 encode, and the API:
disabled by default, generation only after completion, no second inference, the job / results / incidents /
uploads left unchanged, Range playback, download, repeated requests, failures and interrupted generation.
"""
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_video_upload_api import HAS_API_DEPS, VideoApiTestCase, write_video  # noqa: E402
from processing import annotated_video as av  # noqa: E402

ENABLED = {"SAFETY_ANNOTATED_VIDEO": "1"}


def results(frames, sample_fps=2.0):
    return {"frames": {i: {"ok": ok, "t": i / 4.0, "people": [], "ppe": []} for i, ok in frames.items()},
            "sample_fps": sample_fps, "source": {}, "job_id": None, "decoded_frames": None}


class OutputSizeTests(unittest.TestCase):
    def test_capped_at_720p_without_stretching_or_upscaling(self):
        cases = {(3840, 2160): (1280, 720), (1920, 1080): (1280, 720), (1280, 720): (1280, 720),
                 (640, 480): (640, 480), (1600, 1200): (960, 720), (1080, 1920): (720, 1280),
                 (2160, 3840): (720, 1280), (641, 481): (640, 480), (64, 48): (64, 48)}
        for source, expected in cases.items():
            with self.subTest(source=source):
                size = av.output_size(*source)
                self.assertEqual(size, expected)
                self.assertTrue(size[0] % 2 == 0 and size[1] % 2 == 0)
                self.assertAlmostEqual(size[0] / size[1], source[0] / source[1], delta=0.01)

    def test_invalid_size_is_refused(self):
        with self.assertRaises(av.AnnotationError):
            av.output_size(0, 720)


class FrameStateTests(unittest.TestCase):
    def test_analysed_held_and_failed_frames(self):
        states = av.frame_states(8, 4.0, results({0: True, 2: True, 4: False, 6: True}))
        self.assertEqual(states, [
            ("analysed", 0, None), ("held", 0, None), ("analysed", 2, None), ("held", 2, None),
            ("not_analysed", None, "analysis failed"), ("not_analysed", None, "previous analysis failed"),
            ("analysed", 6, None), ("held", 6, None)])

    def test_nothing_is_shown_before_the_first_analysed_frame(self):
        states = av.frame_states(4, 4.0, results({2: True}))
        self.assertEqual([s[0] for s in states], ["not_analysed", "not_analysed", "analysed", "held"])
        self.assertEqual(states[0][2], "no analysed frame yet")

    def test_a_result_is_held_for_at_most_two_sampling_intervals(self):
        states = av.frame_states(8, 4.0, results({0: True}))   # limit 2 / 2 FPS = 1.0 s = 4 frames
        self.assertEqual([s[0] for s in states], ["analysed"] + ["held"] * 4 + ["not_analysed"] * 3)
        self.assertEqual(states[5][2], "held result too old")


class LoadResultsTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "results.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_failed_frames_have_no_boxes_and_invalid_boxes_are_dropped(self):
        person = {"person_id": 1, "person_box": [1, 2, 30, 40], "person_confidence": 0.9,
                  "helmet_status": "PRESENT", "vest_status": "MISSING"}
        self.path.write_text(json.dumps({"job_id": "j", "settings": {"target_fps": 2.0}, "frames": [
            {"frame_index": 0, "timestamp_seconds": 0.0, "status": "ok", "people": [person, {**person, "person_box": [5, 5, 1, 1]}],
             "ppe_detections": [{"class_name": "NoVest", "confidence": 0.8, "box": [2, 3, 20, 30]},
                                {"class_name": "NoVest", "confidence": 0.8, "box": [float("nan"), 3, 20, 30]},
                                {"class_name": "Dog", "confidence": 0.8, "box": [2, 3, 20, 30]}]},
            {"frame_index": 2, "timestamp_seconds": 0.5, "status": "error", "people": [person], "ppe_detections": None}]}))
        loaded = av.load_results(self.path)
        self.assertEqual(loaded["job_id"], "j")
        self.assertEqual(len(loaded["frames"][0]["people"]), 1)
        self.assertEqual([d["class_name"] for d in loaded["frames"][0]["ppe"]], ["NoVest"])
        self.assertEqual(loaded["frames"][2], {"ok": False, "t": 0.5, "people": [], "ppe": []})

    def test_unreadable_results_are_refused(self):
        for text in ("{", "[]", json.dumps({"frames": "x"})):
            with self.subTest(text=text):
                self.path.write_text(text)
                with self.assertRaises(av.AnnotationError):
                    av.load_results(self.path)


class DrawFrameTests(unittest.TestCase):
    ENTRY = {"ok": True, "t": 0.5, "people": [{"id": 1, "box": [100, 200, 500, 700], "confidence": 0.9,
                                              "helmet": "MISSING", "vest": "PRESENT"}],
             "ppe": [{"class_name": "NoHelmet", "box": [600, 200, 1000, 600], "confidence": 0.8}]}

    def draw(self, state, held_from=None, reason=None):
        frame = np.zeros((720, 1280, 3), np.uint8)
        return av.draw_frame(frame, state, self.ENTRY, 1.0, 4.0, 3, held_from_t=held_from, reason=reason)

    @staticmethod
    def matches(img, x, y, color):
        return bool(np.all(np.abs(img[y, x].astype(int) - np.array(color)) <= 40))

    def test_solid_person_box_and_dashed_negative_box_on_an_analysed_frame(self):
        img = self.draw(("analysed", 3, None))
        person = av.CLASS_COLORS["Person"]
        self.assertTrue(all(self.matches(img, 100, y, person) for y in range(250, 700, 10)))   # solid left edge
        left_edge = [self.matches(img, 600, y, av.CLASS_COLORS["NoHelmet"]) for y in range(240, 600)]
        self.assertTrue(any(left_edge) and not all(left_edge))   # dashed: colour with gaps
        self.assertTrue(self.matches(img, 2, 2, av.BANNER_COLORS["analysed"]))

    def test_held_frame_has_the_held_banner_and_thinner_boxes(self):
        analysed, held = self.draw(("analysed", 3, None)), self.draw(("held", 2, None), held_from=0.5)
        self.assertTrue(self.matches(held, 2, 2, av.BANNER_COLORS["held"]))
        thickness = lambda img: sum(self.matches(img, x, 400, av.CLASS_COLORS["Person"]) for x in range(90, 112))
        self.assertLess(thickness(held), thickness(analysed))

    def test_a_ppe_label_never_covers_the_worker_label(self):
        """A helmet box sharing the worker's top-left corner: the worker label stays visible above the box."""
        entry = {"ok": True, "t": 0.0, "people": [{"id": 2, "box": [300, 200, 700, 700], "confidence": 0.9,
                                                    "helmet": "PRESENT", "vest": "UNKNOWN"}],
                 "ppe": [{"class_name": "Helmet", "box": [300, 200, 500, 350], "confidence": 0.52}]}
        img = av.draw_frame(np.zeros((720, 1280, 3), np.uint8), ("analysed", 0, None), entry, 1.0, 4.0, 0)
        above = img[185:199, 300:520].reshape(-1, 3)   # the worker label band above the shared corner
        person = np.array(av.CLASS_COLORS["Person"])
        helmet = np.array(av.CLASS_COLORS["Helmet"])
        self.assertGreater((np.abs(above.astype(int) - person).max(1) <= 40).mean(), 0.5)
        self.assertEqual((np.abs(above.astype(int) - helmet).max(1) <= 40).sum(), 0)
        inside = img[204:216, 304:380].reshape(-1, 3)   # the helmet label, inside the top of its own box
        self.assertGreater((np.abs(inside.astype(int) - helmet).max(1) <= 40).mean(), 0.5)

    def test_not_analysed_frame_has_no_boxes(self):
        img = self.draw(("not_analysed", None, "analysis failed"))
        self.assertTrue(self.matches(img, 2, 2, av.BANNER_COLORS["not_analysed"]))
        self.assertFalse(img[150:680, 90:1010].any())   # nothing where the boxes would be (the footer is below)


def _video_job_results(tmp, frames_ok):
    """A results.json for a 64x48, 4 FPS clip with one person on every analysed frame."""
    entries = [{"frame_index": i, "timestamp_seconds": i / 4, "status": "ok" if ok else "error",
                "people": [{"person_id": 1, "person_box": [5, 2, 40, 46], "person_confidence": 0.9,
                            "helmet_status": "UNKNOWN", "vest_status": "MISSING"}] if ok else None,
                "ppe_detections": [] if ok else None} for i, ok in frames_ok.items()]
    path = Path(tmp) / "results.json"
    path.write_text(json.dumps({"job_id": None, "source": {"fps": 4, "width": 64, "height": 48},
                                "settings": {"target_fps": 2.0}, "frames": entries, "decoded_frames": 8}))
    return path


class RenderTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        write_video(self.dir / "clip.avi", [200] * 8)

    def tearDown(self):
        self.tmp.cleanup()

    def test_real_h264_encode_keeps_every_frame_the_fps_and_the_size(self):
        out = self.dir / "out.mp4"
        facts = av.render(self.dir / "clip.avi", _video_job_results(self.dir, {0: True, 2: True, 4: False, 6: True}), out)
        self.assertEqual((facts["width"], facts["height"], facts["fps"]), (64, 48, 4.0))
        self.assertEqual((facts["frames"], facts["frames_readback"]), (8, 8))
        self.assertEqual((facts["analysed_frames"], facts["held_frames"], facts["not_analysed_frames"]), (3, 3, 2))
        self.assertFalse(facts["has_audio"])
        capture = cv2.VideoCapture(str(out))
        try:
            self.assertEqual(capture.get(cv2.CAP_PROP_FPS), 4.0)
            self.assertIn(int(capture.get(cv2.CAP_PROP_FOURCC)).to_bytes(4, "little").lower(), (b"avc1", b"h264"))
        finally:
            capture.release()

    def test_results_for_another_frame_size_are_refused(self):
        path = _video_job_results(self.dir, {0: True})
        data = json.loads(path.read_text())
        data["source"]["width"] = 1920
        path.write_text(json.dumps(data))
        with self.assertRaises(av.AnnotationError):
            av.render(self.dir / "clip.avi", path, self.dir / "out.mp4")


@unittest.skipUnless(HAS_API_DEPS, "fastapi, httpx and python-multipart are required for API tests")
class AnnotatedVideoApiTests(VideoApiTestCase):
    def setUp(self):
        super().setUp()
        self.env = mock.patch.dict(os.environ, ENABLED)
        self.env.start()
        os.environ.pop("SAFETY_ANNOTATED_DIR", None)
        self.root = self.tmp / "annotated"
        self.service = self.main.app.state.annotation_service = av.AnnotationService(self.root, background=False)

    def tearDown(self):
        self.env.stop()
        self.main.app.state.annotation_service = None
        super().tearDown()

    def completed_job(self):
        job = self.upload_ok()
        self.assertTrue(self.worker.run_once())
        job = self.job(job["id"])
        self.assertEqual(job["status"], "completed")
        return job

    def snapshot(self, job_id):
        """Everything of the existing feature that annotation must not change."""
        job_dir = self.uploads / job_id
        return {"job": self.client.get(f"/videos/{job_id}").json(),
                "jobs": self.client.get("/videos").json(),
                "incidents": self.client.get("/incidents").json(),
                "uploads": sorted((str(p.relative_to(self.uploads)), p.stat().st_size, p.read_bytes())
                                  for p in self.uploads.rglob("*") if p.is_file()),
                "evidence": sorted(str(p) for p in self.db.evidence_dir.rglob("*") if p.is_file())
                if self.db.evidence_dir.exists() else [],
                "results": (job_dir / "results.json").read_bytes(),
                "inference_calls": self.analyzer.calls}

    def annotate(self, job_id):
        response = self.client.post(f"/videos/{job_id}/annotated")
        self.assertEqual(response.status_code, 202, response.text)
        self.assertEqual(self.service.run_pending(), 1)
        return self.client.get(f"/videos/{job_id}/annotated").json()

    # ------------------------------------------------------------------ main flow

    def test_generation_after_completion_leaves_the_job_results_and_incidents_unchanged(self):
        job = self.completed_job()
        before = self.snapshot(job["id"])
        self.assertGreater(len(before["incidents"]["items"]), 0)
        self.assertEqual(self.client.get(f"/videos/{job['id']}/annotated").json(),
                         {"job_id": job["id"], "enabled": True, "status": "none"})
        queued = self.client.post(f"/videos/{job['id']}/annotated")
        self.assertEqual(queued.status_code, 202, queued.text)
        self.assertEqual(queued.json()["status"], "queued")
        self.assertEqual(self.client.get(f"/videos/{job['id']}/annotated").json()["status"], "queued")
        self.service.run_pending()
        status = self.client.get(f"/videos/{job['id']}/annotated")
        body = status.json()
        self.assertEqual(body["status"], "ready", body)
        out = body["output"]
        self.assertEqual((out["width"], out["height"], out["fps"], out["frames"], out["frames_readback"]), (64, 48, 4.0, 8, 8))
        self.assertEqual((out["analysed_frames"], out["held_frames"], out["not_analysed_frames"]), (4, 4, 0))
        self.assertEqual(out["bytes"], (self.root / job["id"] / "annotated.mp4").stat().st_size)
        # No second inference, and nothing of the existing feature changed.
        self.assertEqual(self.snapshot(job["id"]), before)
        # Output stored separately; no server paths in responses.
        self.assertEqual(sorted(p.name for p in (self.root / job["id"]).iterdir()), ["annotated.mp4", "status.json"])
        for text in (queued.text, status.text):
            self.assertNotIn(str(self.tmp), text)
            self.assertNotIn(str(self.tmp).replace("\\", "/"), text)
            self.assertNotIn("annotated.mp4", text)

    def test_playback_supports_range_requests_and_download_is_an_attachment(self):
        job = self.completed_job()
        self.annotate(job["id"])
        data = (self.root / job["id"] / "annotated.mp4").read_bytes()
        full = self.client.get(f"/videos/{job['id']}/annotated/video")
        self.assertEqual(full.status_code, 200)
        self.assertEqual(full.headers["content-type"], "video/mp4")
        self.assertTrue(full.headers["content-disposition"].startswith("inline"))
        self.assertEqual(full.headers["cache-control"], "no-store")
        self.assertEqual(full.content, data)
        part = self.client.get(f"/videos/{job['id']}/annotated/video", headers={"Range": "bytes=100-199"})
        self.assertEqual(part.status_code, 206)
        self.assertEqual(part.headers["content-range"], f"bytes 100-199/{len(data)}")
        self.assertEqual(part.content, data[100:200])
        download = self.client.get(f"/videos/{job['id']}/annotated/video?download=1")
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download.headers["content-disposition"], 'attachment; filename="clip_annotated.mp4"')

    def test_repeated_requests_do_not_regenerate_or_conflict(self):
        job = self.completed_job()
        first = self.client.post(f"/videos/{job['id']}/annotated")
        self.assertEqual(first.status_code, 202)
        self.assertError(self.client.post(f"/videos/{job['id']}/annotated"), 409, "annotation_in_progress")
        self.service.run_pending()
        output = self.root / job["id"] / "annotated.mp4"
        stamp = (output.stat().st_mtime_ns, output.read_bytes())
        again = self.client.post(f"/videos/{job['id']}/annotated")
        self.assertEqual(again.status_code, 200)
        self.assertEqual(again.json()["status"], "ready")
        self.assertEqual(self.service.run_pending(), 0)
        self.assertEqual((output.stat().st_mtime_ns, output.read_bytes()), stamp)

    # ------------------------------------------------------------------ refused requests

    def test_disabled_by_default(self):
        job = self.completed_job()
        before = self.snapshot(job["id"])
        with mock.patch.dict(os.environ, {"SAFETY_ANNOTATED_VIDEO": ""}):
            self.assertEqual(self.client.get(f"/videos/{job['id']}/annotated").json(),
                             {"job_id": job["id"], "enabled": False, "status": "disabled"})
            self.assertError(self.client.post(f"/videos/{job['id']}/annotated"), 503, "annotated_video_disabled")
            self.assertError(self.client.get(f"/videos/{job['id']}/annotated/video"), 503, "annotated_video_disabled")
        self.assertFalse(self.root.exists())
        self.assertEqual(self.snapshot(job["id"]), before)

    def test_only_completed_jobs_can_be_annotated(self):
        job = self.upload_ok()
        self.assertError(self.client.post(f"/videos/{job['id']}/annotated"), 409, "job_not_completed")
        self.worker.run_once()
        self.assertEqual(self.job(job["id"])["status"], "completed")

    def test_unknown_or_invalid_jobs(self):
        missing = "00000000-0000-4000-8000-000000000000"
        self.assertError(self.client.get(f"/videos/{missing}/annotated"), 404, "job_not_found")
        self.assertError(self.client.post(f"/videos/{missing}/annotated"), 404, "job_not_found")
        self.assertError(self.client.get(f"/videos/{missing}/annotated/video"), 404, "job_not_found")
        self.assertEqual(self.client.post("/videos/..%2F..%2Fetc/annotated").status_code, 404)
        self.assertEqual(self.client.post("/videos/not-a-uuid/annotated").status_code, 422)

    def test_video_is_not_served_before_it_is_ready(self):
        job = self.completed_job()
        self.assertError(self.client.get(f"/videos/{job['id']}/annotated/video"), 404, "annotated_video_not_ready")

    def test_missing_invalid_or_foreign_results_are_refused(self):
        job = self.completed_job()
        results = self.uploads / job["id"] / "results.json"
        original = results.read_bytes()
        for content, status, code in ((None, 409, "results_missing"), (b"{", 422, "results_invalid"),
                                      (json.dumps({**json.loads(original), "job_id": "other"}).encode(), 422, "results_invalid")):
            with self.subTest(code=code, content=content and content[:10]):
                if content is None:
                    results.unlink()
                else:
                    results.write_bytes(content)
                self.assertError(self.client.post(f"/videos/{job['id']}/annotated"), status, code)
        self.assertFalse((self.root / job["id"]).exists())

    def test_changed_or_missing_source_video_is_refused(self):
        job = self.completed_job()
        video = self.uploads / job["id"] / "clip.avi"
        video.write_bytes(video.read_bytes() + b"x")
        self.assertError(self.client.post(f"/videos/{job['id']}/annotated"), 409, "source_changed")
        video.unlink()
        self.assertError(self.client.post(f"/videos/{job['id']}/annotated"), 409, "source_unavailable")

    def test_storage_overlapping_uploads_or_evidence_is_refused(self):
        job = self.completed_job()
        for directory in (self.uploads, self.uploads / "annotated", self.tmp, self.db.evidence_dir / "x"):
            with self.subTest(directory=directory), mock.patch.dict(os.environ, {"SAFETY_ANNOTATED_DIR": str(directory)}):
                self.assertError(self.client.get(f"/videos/{job['id']}/annotated"), 503, "annotated_storage_invalid")
                self.assertError(self.client.post(f"/videos/{job['id']}/annotated"), 503, "annotated_storage_invalid")

    def test_insufficient_disk_space_is_refused_before_writing(self):
        job = self.completed_job()
        with mock.patch.object(av.shutil, "disk_usage", return_value=mock.Mock(free=1024)):
            self.assertError(self.client.post(f"/videos/{job['id']}/annotated"), 507, "insufficient_storage")
        self.assertEqual(self.client.get(f"/videos/{job['id']}/annotated").json()["status"], "none")
        self.assertEqual(self.client.post(f"/videos/{job['id']}/annotated").status_code, 202)

    # ------------------------------------------------------------------ failures never touch the job

    def test_encoder_failure_is_recorded_without_changing_the_job(self):
        job = self.completed_job()
        before = self.snapshot(job["id"])

        def no_encoder(path, fps, size):
            raise av.EncoderUnavailable("The H.264 encoder (Windows Media Foundation) is not available on this server.")

        self.service.writer_factory = no_encoder
        status = self.annotate(job["id"])
        self.assertEqual(status["status"], "failed")
        self.assertIn("H.264 encoder", status["error"])
        self.assertEqual(self.snapshot(job["id"]), before)
        self.assertEqual(self.job(job["id"])["status"], "completed")
        self.assertEqual(sorted(p.name for p in (self.root / job["id"]).iterdir()), ["status.json"])
        self.assertError(self.client.get(f"/videos/{job['id']}/annotated/video"), 404, "annotated_video_not_ready")
        # A new request after the failure works.
        self.service.writer_factory = av.open_writer
        self.assertEqual(self.annotate(job["id"])["status"], "ready")

    def test_an_error_while_encoding_removes_the_partial_file(self):
        job = self.completed_job()

        class Broken:
            def __init__(self, path, fps, size):
                self.inner = av.open_writer(path, fps, size)
                self.count = 0

            def write(self, image):
                self.count += 1
                if self.count == 3:
                    raise RuntimeError("disk error")
                self.inner.write(image)

            def release(self):
                self.inner.release()

        self.service.writer_factory = Broken
        status = self.annotate(job["id"])
        self.assertEqual(status["status"], "failed")
        self.assertIn("RuntimeError", status["error"])
        self.assertNotIn(str(self.tmp), status["error"])
        self.assertEqual(sorted(p.name for p in (self.root / job["id"]).iterdir()), ["status.json"])

    def test_interrupted_generation_is_reported_and_can_be_restarted(self):
        job = self.completed_job()
        directory = self.root / job["id"]
        directory.mkdir(parents=True)
        (directory / "status.json").write_text(json.dumps({"status": "rendering", "frames_done": 3}))
        (directory / "annotated.part.mp4").write_bytes(b"partial")
        status = self.client.get(f"/videos/{job['id']}/annotated").json()
        self.assertEqual(status["status"], "failed")
        self.assertIn("interrupted", status["error"])
        self.assertEqual(self.annotate(job["id"])["status"], "ready")
        self.assertEqual(sorted(p.name for p in directory.iterdir()), ["annotated.mp4", "status.json"])

    def test_a_ready_status_without_its_file_is_reported_as_failed(self):
        job = self.completed_job()
        self.annotate(job["id"])
        (self.root / job["id"] / "annotated.mp4").unlink()
        status = self.client.get(f"/videos/{job['id']}/annotated").json()
        self.assertEqual(status["status"], "failed")
        self.assertError(self.client.get(f"/videos/{job['id']}/annotated/video"), 404, "annotated_video_not_ready")

    def test_existing_video_processing_is_identical_with_the_feature_enabled(self):
        """Feature A: the same upload processed with the feature on and off gives the same job, frames and incidents."""
        def process():
            job = self.completed_job()
            data = json.loads((self.uploads / job["id"] / "results.json").read_text())
            frames = [(f["frame_index"], f["status"], f["people"], f["ppe_detections"]) for f in data["frames"]]
            keep = ("status", "processed_frames", "decoded_frames", "frame_errors", "incidents_detected",
                    "rules_status", "sample_fps", "expected_frames")
            return {k: job.get(k) for k in keep}, frames
        enabled = process()
        with mock.patch.dict(os.environ, {"SAFETY_ANNOTATED_VIDEO": ""}):
            disabled = process()
        self.assertEqual(enabled, disabled)


if __name__ == "__main__":
    unittest.main()

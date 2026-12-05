"""P3 worker internals: bounded-memory evidence frames, equivalence with ingest_video.ingest(),
expected frame counts, filename sanitising, and one run of the real models on the sample video."""
import json
import sys
import unittest
from pathlib import Path

import cv2
import numpy as np
from sqlalchemy import select

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db_support import TestDatabase, person  # noqa: E402
from test_ingest_video import report_for  # noqa: E402  (same synthetic report as the P1 tests)
from db.ingest_video import ingest, read_frames  # noqa: E402
from db.models import Evidence, Incident, Source  # noqa: E402
from monitoring.video import process_capture  # noqa: E402
from processing import video_worker as vw  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_VIDEO = ROOT / "videos" / "8964295-uhd_3840_2160_25fps.mp4"
SAMPLE_RESULTS = ROOT / "runs" / "PPE" / "step5_video" / "sample_01" / "results.json"


def write_numbered_video(path, count, size=(48, 64), fps=4):
    """Frame i is filled with 20*i so frames can be identified after decoding."""
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, (size[1], size[0]))
    if not writer.isOpened():
        raise unittest.SkipTest("No OpenCV MJPG writer available")
    for i in range(count):
        writer.write(np.full((*size, 3), 20 * i, dtype=np.uint8))
    writer.release()


class SequentialFramesTests(unittest.TestCase):
    def setUp(self):
        self.test_db = TestDatabase()
        self.video = Path(self.test_db.tmp.name) / "numbered.avi"
        write_numbered_video(self.video, 10)
        self.reference = read_frames(self.video, set(range(10)))

    def tearDown(self):
        self.test_db.close()

    def test_frames_match_read_frames_and_one_pass_holds_one_frame(self):
        with vw.SequentialFrames(self.video, (48, 64)) as frames:
            for index in (0, 2, 2, 5, 9):
                self.assertTrue(np.array_equal(frames.get(index), self.reference[index]))
                self.assertEqual(frames._current[0], index)  # only the requested frame is held
            self.assertEqual(frames.opens, 1)
            self.assertEqual(frames.delivered, {0, 2, 5, 9})

    def test_earlier_frame_reopens_and_missing_frame_is_none(self):
        with vw.SequentialFrames(self.video) as frames:
            self.assertTrue(np.array_equal(frames.get(7), self.reference[7]))
            self.assertTrue(np.array_equal(frames.get(1), self.reference[1]))
            self.assertEqual(frames.opens, 2)
            self.assertIsNone(frames.get(50))
            self.assertIsNone(frames.get(51))
        self.assertIsNone(frames._capture)

    def test_frame_size_mismatch_is_an_error_like_read_frames(self):
        with self.assertRaises(ValueError):
            read_frames(self.video, {0}, (10, 10))
        with vw.SequentialFrames(self.video, (10, 10)) as frames, self.assertRaises(ValueError):
            frames.get(0)

    def test_frames_mapping_is_truthy_for_persist_incidents(self):
        with vw.SequentialFrames(self.video) as frames:
            self.assertTrue(frames)


class IngestEquivalenceTests(unittest.TestCase):
    """persist_video_incidents stores exactly what ingest_video.ingest() stores for the same report."""

    def setUp(self):
        self.a, self.b = TestDatabase(), TestDatabase()
        self.tmp = Path(self.a.tmp.name)
        self.video = self.tmp / "clip.avi"
        write_numbered_video(self.video, 12, fps=4)

    def tearDown(self):
        self.a.close()
        self.b.close()

    def snapshot(self, database):
        with database.database.Session() as session:
            rows = session.scalars(select(Incident).order_by(Incident.dedup_key)).all()
            source = session.scalars(select(Source)).one()
            evidence = session.scalars(select(Evidence).order_by(Evidence.id)).all()
            return {
                "source": (source.kind, source.name, source.uri, source.fingerprint),
                "incidents": [(r.dedup_key, r.incident_type, r.frame_index, r.timestamp_seconds, r.person_box,
                               r.review_status, r.evidence_image_path,
                               (database.database.evidence_dir / r.evidence_image_path).read_bytes())
                              for r in rows],
                "evidence": [(e.class_name, e.confidence, e.box) for e in evidence],
            }

    def test_same_incidents_keys_and_evidence_images(self):
        # Missing vest in frames 1-2 (one episode), frame 4 errors, missing again 5 and 9-11 (gap at 6-8).
        statuses = [False, True, True, False, None, True, False, False, False, True, True, True]
        report = report_for(self.video, statuses)
        report["source"].update(width=64, height=48)
        path = self.tmp / "results.json"
        path.write_text(json.dumps(report), encoding="utf-8")

        expected = ingest(self.a.database, path, self.video)
        actual = vw.persist_video_incidents(self.b.database, self.video, report)
        self.assertEqual(expected["incidents_from_rules"], 3)
        for key in ("rules_status", "incidents_from_rules", "frames_with_evidence_image"):
            self.assertEqual(actual[key], expected[key], key)
        self.assertEqual(len(actual["created_ids"]), len(expected["created_ids"]))
        self.assertEqual(self.snapshot(self.b), self.snapshot(self.a))

        again = vw.persist_video_incidents(self.b.database, self.video, report)
        self.assertEqual((again["created_ids"], sorted(again["duplicate_ids"])), ([], sorted(actual["created_ids"])))


class ExpectedFramesTests(unittest.TestCase):
    def test_expected_frames_equal_frames_sampled_by_process_capture(self):
        class Capture:
            def __init__(self, n):
                self.n = n

            def read(self):
                if self.n == 0:
                    return False, None
                self.n -= 1
                return True, np.zeros((4, 4, 3), np.uint8)

        for fps, count in ((4, 8), (25, 206), (30, 95), (1, 5), (29.97, 300), (60, 1)):
            with self.subTest(fps=fps, count=count):
                result = process_capture(Capture(count), vw._DiscardWriter(), lambda f: ([], []), fps,
                                         vw.SAMPLE_FPS, count)
                self.assertEqual(vw.expected_sampled_frames(fps, vw.SAMPLE_FPS, count), len(result["frames"]))
        self.assertEqual(vw.expected_sampled_frames(25, 2, 206), 17)  # the sample video
        self.assertIsNone(vw.expected_sampled_frames(25, 2, 0))


class SafeFilenameTests(unittest.TestCase):
    def test_storage_names(self):
        for given, expected in (("site.mp4", ("site.mp4", "site.mp4")), ("Site Cam 1.MOV", ("Site Cam 1.MOV", "Site_Cam_1.mov")),
                                ("../../x.mkv", ("x.mkv", "x.mkv")), ("a\\b\\c.avi", ("c.avi", "c.avi")),
                                ("nul.mp4", ("nul.mp4", "_nul.mp4")), ("موقع.mp4", ("موقع.mp4", "video.mp4")),
                                ("x" * 300 + ".mp4", ("x" * 255, "x" * 100 + ".mp4"))):
            with self.subTest(given=given[:20]):
                display, stored = vw.safe_filename(given)
                self.assertEqual(stored, expected[1])
                self.assertRegex(stored, r"^[A-Za-z0-9_-]+\.(mp4|mov|avi|mkv)$")
                if len(given) < 255:
                    self.assertEqual(display, expected[0])
                else:
                    self.assertEqual(len(display), 255)

    def test_rejected_types(self):
        for given in ("x.exe", "x.mp4.exe", "x", "", None, "x.webm", "x.gif"):
            with self.subTest(given=given), self.assertRaises(vw.VideoValidationError) as ctx:
                vw.safe_filename(given)
            self.assertEqual((ctx.exception.status, ctx.exception.code), (400, "unsupported_video_type"))


@unittest.skipUnless(SAMPLE_VIDEO.is_file() and SAMPLE_RESULTS.is_file() and (ROOT / "best.pt").is_file()
                     and (ROOT / "yolov8n.pt").is_file(), "sample video, saved run or weights not available")
class RealModelVideoTests(unittest.TestCase):
    """The worker with the real models reproduces the saved P0 video run (runs/PPE/step5_video/sample_01)."""

    def setUp(self):
        self.test_db = TestDatabase()
        self.uploads = Path(self.test_db.tmp.name) / "uploads"

    def tearDown(self):
        self.test_db.close()

    def test_sample_video_matches_the_saved_p0_run(self):
        from db.video_jobs import create_job, get_job
        from pipeline.ppe_pipeline import build_pipeline

        pipeline = build_pipeline()

        def analyze(frame):
            analysis = pipeline.analyze(frame)
            return analysis["associations"], analysis["ppe_detections"]

        worker = vw.VideoJobWorker(self.test_db.database, self.uploads, analyze, background=False,
                                   describe=pipeline.describe)
        worker.ensure_ready()
        _, stored = vw.safe_filename(SAMPLE_VIDEO.name)
        with open(SAMPLE_VIDEO, "rb") as handle:
            job_id, relative, path, size, sha = vw.store_upload(handle, self.uploads, stored, vw.MAX_VIDEO_BYTES)
        info = vw.probe_video(path)
        with self.test_db.database.Session() as session:
            create_job(session, id=job_id, original_filename=SAMPLE_VIDEO.name, stored_path=relative,
                       fingerprint=sha, size_bytes=size, sample_fps=vw.SAMPLE_FPS, video_fps=info["fps"],
                       width=info["width"], height=info["height"], reported_frames=info["reported_frames"],
                       duration_seconds=info["duration_seconds"],
                       expected_frames=vw.expected_sampled_frames(info["fps"], vw.SAMPLE_FPS,
                                                                  info["reported_frames"]))
        self.assertEqual(worker.run_once(), job_id)
        with self.test_db.database.Session() as session:
            job = get_job(session, job_id)
        self.assertEqual((job.status, job.error_message), ("completed", None))
        self.assertEqual((job.processed_frames, job.expected_frames, job.decoded_frames, job.frame_errors),
                         (17, 17, 206, 0))

        saved = json.loads(SAMPLE_RESULTS.read_text(encoding="utf-8"))
        ours = json.loads((path.parent / "results.json").read_text(encoding="utf-8"))
        self.assertEqual([f["frame_index"] for f in ours["frames"]], [f["frame_index"] for f in saved["frames"]])
        self.assertEqual([[p[k] for p in f["people"] for k in ("helmet_status", "vest_status")] for f in ours["frames"]],
                         [[p[k] for p in f["people"] for k in ("helmet_status", "vest_status")] for f in saved["frames"]])
        self.assertEqual([sorted(d["class_name"] for d in f["ppe_detections"]) for f in ours["frames"]],
                         [sorted(d["class_name"] for d in f["ppe_detections"]) for f in saved["frames"]])

        from safety_rules.ppe_rules import evaluate_report
        reference = evaluate_report(saved)["incidents"]
        with self.test_db.database.Session() as session:
            stored_incidents = session.scalars(select(Incident).order_by(Incident.id)).all()
            self.assertEqual([(i.frame_index, i.incident_type, i.review_status) for i in stored_incidents],
                             [(r["frame_index"], f"missing_{r['ppe_type']}", "unverified_model_output")
                              for r in reference])
            for row, ref in zip(stored_incidents, reference):
                self.assertAlmostEqual(row.confidence, ref["confidence"], places=4)
                self.assertTrue((self.test_db.database.evidence_dir / row.evidence_image_path).is_file())
        self.assertEqual(job.incidents_created, len(reference))


if __name__ == "__main__":
    unittest.main()

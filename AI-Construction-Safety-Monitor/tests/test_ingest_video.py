"""Video incidents reach the database through the unchanged rules, without duplicates."""
import json
import sys
import unittest
from pathlib import Path

import cv2
import numpy as np
from sqlalchemy import func, select

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db_support import TestDatabase, person  # noqa: E402
from db.ingest_video import ingest  # noqa: E402
from db.models import Incident  # noqa: E402
from db.repository import evidence_file, get_incident  # noqa: E402
from safety_rules.ppe_rules import evaluate_report  # noqa: E402

FPS, SIZE = 4, (48, 64)


def report_for(video, statuses):
    """A process_video-style report: one sampled frame per source frame; None = failed frame."""
    frames, errors = [], []
    for i, missing in enumerate(statuses):
        item = {"frame_index": i, "timestamp_seconds": i / FPS, "status": "ok", "error": None,
                "people": [person(box=(5, 2, 40, 46))] if missing else [], "ppe_detections": []}
        if missing is None:
            item.update(status="error", people=None, error="RuntimeError: boom")
            errors.append({"frame_index": i, "timestamp_seconds": i / FPS, "error": item["error"]})
        frames.append(item)
    return {"input": str(video), "status": "partial" if errors else "complete", "errors": errors,
            "frames": frames, "settings": {"target_fps": FPS},
            "source": {"fps": FPS, "width": SIZE[1], "height": SIZE[0], "reported_frames": len(statuses)}}


class IngestVideoTests(unittest.TestCase):
    def setUp(self):
        self.test_db = TestDatabase()
        self.db = self.test_db.database
        self.tmp = Path(self.test_db.tmp.name)
        self.video = self.tmp / "clip.avi"
        writer = cv2.VideoWriter(str(self.video), cv2.VideoWriter_fourcc(*"MJPG"), FPS, (SIZE[1], SIZE[0]))
        if not writer.isOpened():
            self.skipTest("No OpenCV video writer available")
        for i in range(6):
            writer.write(np.full((*SIZE, 3), 40 * i, dtype=np.uint8))
        writer.release()

    def tearDown(self):
        self.test_db.close()

    def write_report(self, statuses):
        path = self.tmp / "results.json"
        report = report_for(self.video, statuses)
        path.write_text(json.dumps(report), encoding="utf-8")
        return path, report

    def count(self):
        with self.db.Session() as session:
            return session.scalar(select(func.count(Incident.id)))

    def test_one_episode_is_one_incident_and_reingest_adds_nothing(self):
        path, report = self.write_report([True, True, True, False, True, True])
        expected = evaluate_report(report)["incidents"]
        first = ingest(self.db, path, camera_label="North gate")
        self.assertEqual([i["frame_index"] for i in expected], [0, 4])  # absence resets the episode
        self.assertEqual((first["incidents_from_rules"], len(first["created_ids"])), (2, 2))
        self.assertEqual(first["frames_with_evidence_image"], 2)
        second = ingest(self.db, path)
        self.assertEqual((second["created_ids"], sorted(second["duplicate_ids"])), ([], sorted(first["created_ids"])))
        self.assertEqual(self.count(), 2)
        with self.db.Session() as session:
            row = get_incident(session, first["created_ids"][1])
            self.assertEqual((row.frame_index, row.timestamp_seconds, row.review_status),
                             (4, 1.0, "unverified_model_output"))
            self.assertEqual((row.source.kind, row.source.camera_label), ("video", "North gate"))
            image = cv2.imread(str(evidence_file(self.db.evidence_dir, row)))
        self.assertIsNotNone(image)

    def test_frame_errors_reset_deduplication_as_before(self):
        path, report = self.write_report([True, None, True])
        result = ingest(self.db, path)
        self.assertEqual(result["rules_status"], "partial")
        self.assertEqual(len(result["created_ids"]), len(evaluate_report(report)["incidents"]))
        self.assertEqual(self.count(), 2)

    def test_wrong_video_is_rejected(self):
        path, _ = self.write_report([True])
        other = self.tmp / "other.avi"
        writer = cv2.VideoWriter(str(other), cv2.VideoWriter_fourcc(*"MJPG"), FPS, (32, 32))
        writer.write(np.zeros((32, 32, 3), dtype=np.uint8))
        writer.release()
        with self.assertRaises(ValueError):
            ingest(self.db, path, video_path=other)
        with self.assertRaises(FileNotFoundError):
            ingest(self.db, path, video_path=self.tmp / "nope.mp4")
        self.assertEqual(self.count(), 0)


if __name__ == "__main__":
    unittest.main()

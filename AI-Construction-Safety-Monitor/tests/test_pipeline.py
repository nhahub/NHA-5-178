"""Shared-pipeline tests: canonical settings, unchanged behaviour, and proof that
the API, image demo and video runner all run inference through PPEPipeline."""
import ast
import hashlib
import importlib.util
import inspect
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from monitoring.association import associate_ppe
from pipeline import ppe_pipeline
from pipeline.ppe_pipeline import DEFAULT_SETTINGS, PPEPipeline
from safety_rules.ppe_rules import PPERules

ENTRY_POINTS = [ROOT / "src/api/main.py", ROOT / "src/detection/demo_person_ppe.py",
                ROOT / "src/detection/process_video.py"]


class FakeBoxes(list):
    pass


class FakeBox:
    def __init__(self, cls, conf, box):
        self.cls, self.conf, self.xyxy = np.array([cls]), np.array([conf]), np.array([box], dtype=float)


class FakePPEModel:
    names = dict(ppe_pipeline.PPE_CLASS_NAMES)

    def __init__(self, boxes):
        self.boxes, self.calls = boxes, []

    def predict(self, **kwargs):
        self.calls.append(kwargs)
        result = mock.Mock()
        result.boxes = FakeBoxes(self.boxes)
        return [result]


class FakePersonDetector:
    def __init__(self, people):
        self.people, self.calls = people, 0

    def detect(self, image):
        self.calls += 1
        return [dict(p) for p in self.people]


PEOPLE = [{"person_id": 1, "box": [0.0, 0.0, 100.0, 200.0], "confidence": 0.9}]
BOXES = [FakeBox(0, 0.9, [20, 10, 60, 50]), FakeBox(2, 0.8, [20, 50, 80, 140])]  # Helmet, NoVest


def fake_pipeline():
    return PPEPipeline(FakePersonDetector(PEOPLE), FakePPEModel(BOXES))


class SpyPipeline:
    """Stands in for the shared pipeline and records every analyze() call."""

    def __init__(self):
        self.inner = fake_pipeline()
        self.settings = DEFAULT_SETTINGS
        self.analyze_calls = 0

    def analyze(self, image, **kwargs):
        self.analyze_calls += 1
        return self.inner.analyze(image, **kwargs)

    def debug_models(self):
        return self.inner.debug_models()

    def new_rules(self):
        return self.inner.new_rules()


class CanonicalConfigTests(unittest.TestCase):
    def test_canonical_checkpoint_and_ppe_settings(self):
        self.assertEqual(ppe_pipeline.PPE_WEIGHTS, ROOT / "best.pt")
        self.assertEqual(ppe_pipeline.PERSON_WEIGHTS, ROOT / "yolov8n.pt")
        self.assertEqual((DEFAULT_SETTINGS.ppe_imgsz, DEFAULT_SETTINGS.ppe_confidence), (320, 0.25))
        self.assertEqual((DEFAULT_SETTINGS.person_imgsz, DEFAULT_SETTINGS.person_confidence), (640, 0.25))
        self.assertEqual(ppe_pipeline.PPE_CLASS_NAMES, {0: "Helmet", 1: "NoHelmet", 2: "NoVest", 3: "Vest"})

    def test_association_and_rule_settings_equal_existing_defaults(self):
        assoc = inspect.signature(associate_ppe).parameters
        self.assertEqual(DEFAULT_SETTINGS.association_min_confidence, assoc["min_confidence"].default)
        self.assertEqual(DEFAULT_SETTINGS.association_min_overlap, assoc["min_overlap"].default)
        self.assertEqual(DEFAULT_SETTINGS.association_ambiguity_margin, assoc["ambiguity_margin"].default)
        rules = inspect.signature(PPERules).parameters
        self.assertEqual(DEFAULT_SETTINGS.rules_match_iou, rules["match_iou"].default)
        self.assertEqual(DEFAULT_SETTINGS.rules_min_confidence, rules["min_confidence"].default)

    @unittest.skipUnless(ppe_pipeline.PPE_WEIGHTS.is_file(), "canonical checkpoint not present")
    def test_canonical_checkpoint_hash(self):
        digest = hashlib.sha256(ppe_pipeline.PPE_WEIGHTS.read_bytes()).hexdigest()
        self.assertEqual(digest, ppe_pipeline.PPE_WEIGHTS_SHA256)


class PipelineBehaviourTests(unittest.TestCase):
    def test_predict_uses_canonical_arguments(self):
        pipeline = fake_pipeline()
        pipeline.analyze(np.zeros((10, 10, 3), dtype=np.uint8))
        call = pipeline.ppe_model.calls[0]
        self.assertEqual({k: call[k] for k in ("imgsz", "conf", "device", "save")},
                         {"imgsz": 320, "conf": 0.25, "device": "cpu", "save": False})

    def test_association_output_is_unchanged(self):
        result = fake_pipeline().analyze(np.zeros((10, 10, 3), dtype=np.uint8))
        self.assertEqual([d["class_name"] for d in result["ppe_detections"]], ["Helmet", "NoVest"])
        self.assertEqual(result["associations"], associate_ppe(PEOPLE, result["ppe_detections"]))
        self.assertEqual((result["associations"][0]["helmet_status"], result["associations"][0]["vest_status"]),
                         ("PRESENT", "MISSING"))

    def test_incidents_remain_unverified(self):
        pipeline = fake_pipeline()
        people = pipeline.analyze(np.zeros((10, 10, 3), dtype=np.uint8))["associations"]
        incidents = pipeline.new_rules().process(
            {"status": "ok", "timestamp_seconds": 0.0, "frame_index": 0, "people": people})
        self.assertEqual(len(incidents), 1)
        self.assertEqual(incidents[0]["review_status"], "unverified_model_output")


class EntryPointStructureTests(unittest.TestCase):
    """No entry point may load models, run predict or associate PPE by itself."""

    FORBIDDEN_NAMES = {"YOLO", "PersonDetector", "associate_ppe", "PPERules"}

    def test_entry_points_delegate_to_shared_pipeline(self):
        for path in ENTRY_POINTS:
            with self.subTest(path=path.name):
                tree = ast.parse(path.read_text(encoding="utf-8"))
                modules = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
                self.assertIn("pipeline.ppe_pipeline", modules)
                names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
                imported = {a.name for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))
                            for a in n.names}
                self.assertFalse(self.FORBIDDEN_NAMES & (names | imported))
                attributes = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
                self.assertNotIn("predict", attributes)
                strings = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant)}
                self.assertFalse({"best_416.pt", "NoVest", "NoHelmet"} & strings)


def dummy_weights(directory):
    person, ppe = directory / "person.pt", directory / "ppe.pt"
    person.write_bytes(b"x")
    ppe.write_bytes(b"x")
    return person, ppe


class VideoRunnerUsesPipelineTests(unittest.TestCase):
    def test_video_frames_come_from_shared_pipeline(self):
        from detection import process_video
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            tmp = Path(tmp)
            video = tmp / "clip.avi"
            writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"MJPG"), 4, (64, 48))
            if not writer.isOpened():
                self.skipTest("No OpenCV video writer available")
            for _ in range(4):
                writer.write(np.zeros((48, 64, 3), dtype=np.uint8))
            writer.release()
            out = tmp / "out"
            out.mkdir()
            person, ppe = dummy_weights(tmp)
            spy = SpyPipeline()
            with mock.patch.object(process_video, "build_pipeline", return_value=spy) as build:
                report = process_video.run(video, out, 2, person, ppe)
            build.assert_called_once_with(person, ppe, DEFAULT_SETTINGS)
            self.assertEqual(report["status"], "complete", report["errors"])
            ok_frames = [f for f in report["frames"] if f["status"] == "ok"]
            self.assertTrue(ok_frames)
            self.assertEqual(spy.analyze_calls, len(report["frames"]))
            expected = fake_pipeline().analyze(None)
            self.assertEqual(ok_frames[0]["people"], expected["associations"])
            self.assertEqual(report["settings"]["ppe_imgsz"], 320)
            self.assertEqual(report["settings"]["detector_confidence"], 0.25)


class DemoUsesPipelineTests(unittest.TestCase):
    def test_demo_results_come_from_shared_pipeline(self):
        from detection import demo_person_ppe
        root = ROOT / "runs/PPE/step4_person_association"
        if not root.is_dir():
            self.skipTest("demo output root does not exist")
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            tmp = Path(tmp)
            image = tmp / "img.png"
            cv2.imwrite(str(image), np.zeros((48, 64, 3), dtype=np.uint8))
            person, ppe = dummy_weights(tmp)
            spy = SpyPipeline()
            with mock.patch.object(demo_person_ppe, "build_pipeline", return_value=spy) as build, \
                    mock.patch("builtins.print"):
                demo_person_ppe.main([str(image), "--output", str(tmp / "out"),
                                      "--person-weights", str(person), "--ppe-weights", str(ppe)])
            build.assert_called_once_with(person, ppe)
            self.assertEqual(spy.analyze_calls, 1)
            manifest = json.loads((tmp / "out" / "results.json").read_text(encoding="utf-8"))
            expected = fake_pipeline().analyze(None)
            self.assertEqual(manifest["images"][0]["associations"], expected["associations"])
            self.assertEqual(manifest["settings"]["ppe_imgsz"], 320)
            self.assertEqual(manifest["settings"]["detection_conf"], 0.25)
            self.assertTrue(all(i["review_status"] == "unverified_model_output" for i in manifest["incidents"]))


HAS_API_DEPS = all(importlib.util.find_spec(m) for m in ("fastapi", "httpx", "multipart"))


@unittest.skipUnless(HAS_API_DEPS, "fastapi, httpx and python-multipart are required for API tests")
class ApiUsesPipelineTests(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient
        from api import main
        self.main, self.client = main, TestClient(main.app)
        ok, encoded = cv2.imencode(".png", np.zeros((48, 64, 3), dtype=np.uint8))
        self.png = encoded.tobytes()

    def post(self, data, content_type="image/png"):
        return self.client.post("/predict/image", files={"file": ("x.png", data, content_type)})

    def test_api_results_come_from_shared_pipeline(self):
        spy = SpyPipeline()
        with mock.patch.object(self.main, "get_pipeline", return_value=spy):
            response = self.post(self.png)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(spy.analyze_calls, 1)
        self.assertEqual(body["people"], fake_pipeline().analyze(None)["associations"])
        self.assertTrue(body["incidents"])
        self.assertTrue(all(i["review_status"] == "unverified_model_output" for i in body["incidents"]))

    def test_errors_are_generic_and_health_reflects_models(self):
        with mock.patch.object(self.main, "get_pipeline", side_effect=RuntimeError("secret C:/path")):
            response = self.post(self.png)
            health = self.client.get("/health")
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("secret", response.text)
        self.assertEqual(health.status_code, 503)
        with mock.patch.object(self.main, "get_pipeline", return_value=SpyPipeline()):
            self.assertEqual(self.client.get("/health").json()["models_loaded"], True)

    def test_oversized_upload_rejected(self):
        response = self.post(b"x" * (self.main.MAX_UPLOAD_BYTES + 1))
        self.assertEqual(response.status_code, 413)


if __name__ == "__main__":
    unittest.main()

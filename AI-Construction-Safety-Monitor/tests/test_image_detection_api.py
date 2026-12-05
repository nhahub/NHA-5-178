"""P4 image detection: /predict/image validation, additive response fields, person-PPE association,
incident persistence with per-violation IDs, duplicates and error handling.

Runs on the isolated test database of db_support (temporary SQLite, or SAFETY_TEST_DB_URL whose name
must end in "_test"). The real-model test uses images from test_images/ and the canonical checkpoints.
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_pipeline as p0  # noqa: E402
from db_support import TestDatabase, frame, person  # noqa: E402
from test_incidents_api import HAS_API_DEPS, IncidentApiTestCase  # noqa: E402
from db.persistence import persist_incidents  # noqa: E402
from pipeline.ppe_pipeline import PPE_WEIGHTS, PPEPipeline  # noqa: E402
from safety_rules.ppe_rules import PPERules  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
P0_KEYS = {"status", "filename", "person_count", "ppe_detection_count", "people", "ppe_detections",
           "incidents", "note"}

# Three workers: 1 has a vest but no helmet, 2 a helmet but no vest, 3 only a low-confidence NoVest (unknown).
CREW = [{"person_id": 1, "box": [0.0, 0.0, 100.0, 200.0], "confidence": 0.9},
        {"person_id": 2, "box": [200.0, 0.0, 300.0, 200.0], "confidence": 0.88},
        {"person_id": 3, "box": [400.0, 0.0, 500.0, 200.0], "confidence": 0.8}]
CREW_BOXES = [p0.FakeBox(1, 0.9, [20, 10, 60, 50]),      # NoHelmet  -> person 1
              p0.FakeBox(3, 0.85, [20, 60, 80, 140]),    # Vest      -> person 1
              p0.FakeBox(0, 0.9, [220, 10, 260, 50]),    # Helmet    -> person 2
              p0.FakeBox(2, 0.8, [220, 60, 280, 140]),   # NoVest    -> person 2
              p0.FakeBox(2, 0.4, [420, 60, 480, 140])]   # NoVest below 0.5 -> person 3 unknown


class CrewPipeline(p0.SpyPipeline):
    def __init__(self):
        super().__init__()
        self.inner = PPEPipeline(p0.FakePersonDetector(CREW), p0.FakePPEModel(CREW_BOXES))


def encode(ext, width=320, height=240, value=90):
    ok, data = cv2.imencode(ext, np.full((height, width, 3), value, dtype=np.uint8))
    assert ok
    return data.tobytes()


def webp_bytes(width=64, height=48, lossless=False):
    params = [cv2.IMWRITE_WEBP_QUALITY, 101 if lossless else 80]  # quality > 100 selects lossless (VP8L)
    ok, data = cv2.imencode(".webp", np.full((height, width, 3), 90, dtype=np.uint8), params)
    assert ok
    return data.tobytes()


def png_header(width, height):
    """A valid PNG signature and IHDR chunk announcing width x height, without pixel data."""
    import struct
    import zlib
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IEND", b"")


class ImageDetectionTestCase(IncidentApiTestCase):
    def post(self, name, data, content_type, **params):
        return self.client.post("/predict/image", params=params, files={"file": (name, data, content_type)})

    def spy(self, pipeline=None):
        """Replace the base test case's pipeline patch (tearDown stops it), so no patch outlives the test."""
        spy = pipeline or p0.SpyPipeline()
        self.pipeline_patch.stop()
        self.pipeline_patch = mock.patch.object(self.main, "get_pipeline", return_value=spy)
        self.pipeline_patch.start()
        return spy

    def incident_total(self):
        return self.client.get("/incidents").json()["total"]


class ValidUploadTests(ImageDetectionTestCase):
    def test_png_response_keeps_p0_fields_and_adds_image_info_and_timing(self):
        response = self.post("site.png", self.png, "image/png")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(set(body), P0_KEYS | {"image", "processing_ms"})
        self.assertEqual(body["image"], {"width": 320, "height": 240, "size_bytes": len(self.png),
                                         "content_type": "image/png"})
        self.assertIsInstance(body["processing_ms"], float)
        self.assertGreaterEqual(body["processing_ms"], 0)
        self.assertEqual((body["status"], body["filename"], body["person_count"], body["ppe_detection_count"]),
                         ("success", "site.png", 1, 2))
        self.assertNotIn("persistence", body)
        self.assertEqual(self.incident_total(), 0)

    def test_jpeg_upload(self):
        jpg = encode(".jpg", 640, 480)
        body = self.post("gate.jpg", jpg, "image/jpeg").json()
        self.assertEqual(body["image"], {"width": 640, "height": 480, "size_bytes": len(jpg),
                                         "content_type": "image/jpeg"})
        self.assertEqual([d["class_name"] for d in body["ppe_detections"]], ["Helmet", "NoVest"])

    def test_bmp_and_webp_remain_accepted_for_existing_clients(self):
        for name, data, content_type in (("a.bmp", encode(".bmp"), "image/bmp"),
                                         ("a.webp", webp_bytes(), "image/webp")):
            with self.subTest(content_type):
                response = self.post(name, data, content_type)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["image"]["content_type"], content_type)

    def test_several_images_in_one_session_are_independent(self):
        spy = self.spy()
        names = []
        for n in range(3):
            body = self.post(f"img{n}.png", encode(".png", value=40 + n), "image/png", persist="true").json()
            names.append(body["filename"])
            self.assertEqual(len(body["persistence"]["created_incident_ids"]), 1)
        self.assertEqual((spy.analyze_calls, names), (3, ["img0.png", "img1.png", "img2.png"]))
        listing = self.client.get("/incidents").json()["items"]
        self.assertEqual(len({item["source_id"] for item in listing}), 3)
        # A rejected image in between does not affect the others.
        self.assertEqual(self.post("bad.jpg", b"not an image", "image/jpeg").status_code, 400)
        self.assertEqual(self.post("img9.png", encode(".png", value=99), "image/png").status_code, 200)

    def test_exactly_40_megapixels_is_accepted(self):
        response = self.post("big.png", encode(".png", 8000, 5000, 0), "image/png")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((response.json()["image"]["width"], response.json()["image"]["height"]), (8000, 5000))


class RejectionTests(ImageDetectionTestCase):
    def assertRejected(self, response, status, code, message):
        body = self.assertError(response, status, code)
        self.assertEqual(body["detail"], message)
        return body

    def test_unsupported_type_keeps_status_and_message_with_specific_code(self):
        spy = self.spy()
        for name, content_type in (("notes.txt", "text/plain"), ("photo.gif", "image/gif"),
                                   ("clip.mp4", "video/mp4")):
            with self.subTest(name):
                self.assertRejected(self.post(name, b"data", content_type, persist="true"),
                                    400, "unsupported_image_type", "Please upload a supported image file.")
        self.assertEqual((spy.analyze_calls, self.incident_total()), (0, 0))

    def test_corrupted_image(self):
        spy = self.spy()
        truncated = encode(".jpg")[:200]
        for data in (b"\x89PNG\r\n\x1a\n garbage", b"\xff\xd8\xff not really a jpeg", truncated):
            with self.subTest(data[:12]):
                self.assertRejected(self.post("broken.jpg", data, "image/jpeg", persist="true"),
                                    400, "invalid_image", "Could not decode the uploaded image.")
        self.assertEqual((spy.analyze_calls, self.incident_total()), (0, 0))

    def test_empty_image(self):
        self.assertRejected(self.post("empty.png", b"", "image/png"), 400, "empty_image", "Uploaded image is empty.")

    def test_oversized_bytes_refused_by_declared_length_before_parsing(self):
        spy = self.spy()
        response = self.post("huge.png", b"\0" * (10 * 1024 * 1024 + 70 * 1024), "image/png", persist="true")
        self.assertRejected(response, 413, "image_too_large", "Uploaded image exceeds 10 MiB.")
        self.assertEqual((spy.analyze_calls, self.incident_total()), (0, 0))

    def test_oversized_bytes_within_multipart_allowance_still_refused(self):
        response = self.post("huge.png", b"\0" * (10 * 1024 * 1024 + 1), "image/png")
        self.assertRejected(response, 413, "image_too_large", "Uploaded image exceeds 10 MiB.")

    def test_chunked_oversized_body_is_refused_while_received(self):
        spy = self.spy()
        boundary = "x7MA4YWxkTrZu0gW"
        head = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"huge.png\"\r\n"
                f"Content-Type: image/png\r\n\r\n").encode()

        def body():
            yield head
            for _ in range(12):
                yield b"\0" * (1024 * 1024)
            yield f"\r\n--{boundary}--\r\n".encode()

        response = self.client.post("/predict/image", content=body(),
                                    headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        self.assertRejected(response, 413, "image_too_large", "Uploaded image exceeds 10 MiB.")
        self.assertEqual(spy.analyze_calls, 0)

    def test_image_over_40_megapixels_is_refused_before_inference(self):
        spy = self.spy()
        response = self.post("wide.png", encode(".png", 8000, 5001, 0), "image/png", persist="true")
        self.assertRejected(response, 413, "image_too_large", "Image is 8000×5001 pixels; the limit is 40 megapixels.")
        self.assertEqual((spy.analyze_calls, self.incident_total()), (0, 0))

    def test_decompression_bomb_header_is_refused_without_decoding(self):
        spy = self.spy()
        with mock.patch.object(self.main.cv2, "imdecode", wraps=cv2.imdecode) as imdecode:
            self.assertRejected(self.post("bomb.png", png_header(20000, 20000), "image/png"), 413,
                                "image_too_large", "Image is 20000×20000 pixels; the limit is 40 megapixels.")
        self.assertEqual((imdecode.call_count, spy.analyze_calls), (0, 0))

    def test_rejections_never_use_pil_open_or_install_packages(self):
        """Ultralytics wraps PIL.Image.open and pip-installs a plugin for unidentified files."""
        from PIL import Image
        from ultralytics.utils import checks
        broken = (b"garbage", b"\x89PNG\r\n\x1a\n garbage", encode(".jpg")[:200], b"RIFF\0\0\0\0WEBPVP8 ")
        with mock.patch.object(Image, "open") as pil_open, \
                mock.patch.object(checks, "check_requirements") as install:
            for data in broken:
                self.assertEqual(self.post("broken.png", data, "image/png").status_code, 400)
        self.assertEqual((pil_open.call_count, install.call_count), (0, 0))

    def test_models_unavailable_and_analysis_failure(self):
        with mock.patch.object(self.main, "get_pipeline", side_effect=FileNotFoundError("best.pt")), \
                self.assertLogs("safety_monitor.api", "ERROR"):
            self.assertError(self.post("a.png", self.png, "image/png"), 503, "service_unavailable")
        broken = mock.Mock()
        broken.analyze.side_effect = RuntimeError("boom")
        with mock.patch.object(self.main, "get_pipeline", return_value=broken), \
                self.assertLogs("safety_monitor.api", "ERROR"):
            body = self.assertError(self.post("a.png", self.png, "image/png", persist="true"), 500, "internal_error")
        self.assertNotIn("boom", str(body))
        self.assertEqual(self.incident_total(), 0)


class AssociationAndPersistenceTests(ImageDetectionTestCase):
    def setUp(self):
        super().setUp()
        self.crew = self.spy(CrewPipeline())
        self.image = encode(".png", 640, 240, 70)

    def test_detections_and_person_ppe_associations(self):
        body = self.post("crew.png", self.image, "image/png").json()
        self.assertEqual(body["person_count"], 3)
        self.assertEqual([(d["class_name"], round(d["confidence"], 2)) for d in body["ppe_detections"]],
                         [("NoHelmet", 0.9), ("Vest", 0.85), ("Helmet", 0.9), ("NoVest", 0.8), ("NoVest", 0.4)])
        for d in body["ppe_detections"]:
            self.assertEqual(len(d["box"]), 4)
        statuses = [(p["person_id"], p["helmet_status"], p["vest_status"]) for p in body["people"]]
        self.assertEqual(statuses, [(1, "MISSING", "PRESENT"), (2, "PRESENT", "MISSING"), (3, "UNKNOWN", "UNKNOWN")])
        linked = {p["person_id"]: [(a["detection_id"], a["class_name"]) for a in p["associated_ppe"]]
                  for p in body["people"]}
        self.assertEqual(linked, {1: [(1, "NoHelmet"), (2, "Vest")], 2: [(3, "Helmet"), (4, "NoVest")],
                                  3: [(5, "NoVest")]})
        self.assertIn("Detection 5 is below the confidence threshold", body["people"][2]["explanations"]["vest"])
        self.assertEqual(sorted((i["person_id"], i["ppe_type"]) for i in body["incidents"]),
                         [(1, "helmet"), (2, "vest")])

    def test_incident_ids_map_to_their_violations(self):
        body = self.post("crew.png", self.image, "image/png", persist="true", camera_label="Gate 4").json()
        saved = body["persistence"]
        self.assertEqual(len(saved["incident_ids"]), len(body["incidents"]))
        self.assertEqual(sorted(saved["incident_ids"]), sorted(saved["created_incident_ids"]))
        self.assertEqual((saved["duplicate_incident_ids"], saved["review_status"]), ([], "unverified_model_output"))
        for incident, incident_id in zip(body["incidents"], saved["incident_ids"]):
            detail = self.client.get(f"/incidents/{incident_id}").json()
            self.assertEqual(detail["incident_type"], f"missing_{incident['ppe_type']}")
            self.assertEqual(detail["person_box"], incident["person_box"])
            self.assertEqual(detail["person_id"], incident["person_id"])
            self.assertEqual(detail["review_status"], "unverified_model_output")
            self.assertIsNone(detail["review"]["reviewed_by"])
            self.assertEqual((detail["source"]["id"], detail["source"]["kind"], detail["source"]["camera_label"]),
                             (saved["source_id"], "image", "Gate 4"))
            image = self.client.get(f"/incidents/{incident_id}/evidence-image")
            self.assertEqual((image.status_code, image.headers["content-type"]), (200, "image/jpeg"))

    def test_unknown_status_never_creates_an_incident(self):
        body = self.post("crew.png", self.image, "image/png", persist="true").json()
        self.assertNotIn(3, [i["person_id"] for i in body["incidents"]])
        self.assertEqual(self.incident_total(), 2)
        items = self.client.get("/incidents").json()["items"]
        self.assertEqual({i["review_status"] for i in items}, {"unverified_model_output"})

    def test_duplicate_image_creates_no_duplicate_incidents(self):
        first = self.post("crew.png", self.image, "image/png", persist="true").json()["persistence"]
        second = self.post("crew-copy.png", self.image, "image/png", persist="true").json()["persistence"]
        self.assertEqual(second["created_incident_ids"], [])
        self.assertEqual(second["incident_ids"], first["incident_ids"])
        self.assertEqual(sorted(second["duplicate_incident_ids"]), sorted(first["incident_ids"]))
        self.assertEqual(second["source_id"], first["source_id"])
        self.assertEqual(self.incident_total(), 2)

    def test_duplicate_keeps_an_existing_review(self):
        first = self.post("crew.png", self.image, "image/png", persist="true").json()["persistence"]
        reviewed = first["incident_ids"][0]
        self.assertEqual(self.client.post(f"/incidents/{reviewed}/confirm", json={"reviewer": "Tester"}).status_code, 200)
        again = self.post("crew.png", self.image, "image/png", persist="true").json()["persistence"]
        self.assertEqual(again["incident_ids"], first["incident_ids"])
        self.assertEqual(self.client.get(f"/incidents/{reviewed}").json()["review_status"], "confirmed")

    def test_save_off_stores_nothing(self):
        body = self.post("crew.png", self.image, "image/png").json()
        self.assertEqual(len(body["incidents"]), 2)
        self.assertNotIn("persistence", body)
        self.assertEqual(self.incident_total(), 0)

    def test_persist_without_incidents_returns_empty_ids(self):
        self.spy(p0.SpyPipeline()).inner = PPEPipeline(p0.FakePersonDetector([]), p0.FakePPEModel([]))
        saved = self.post("empty-site.png", self.image, "image/png", persist="true").json()["persistence"]
        self.assertEqual((saved["source_id"], saved["created_incident_ids"], saved["incident_ids"]), (None, [], []))


class ImageHeaderTests(unittest.TestCase):
    def test_sizes_match_opencv_for_every_accepted_format(self):
        from api.image_header import image_size
        cases = {"png": encode(".png", 123, 45), "jpeg": encode(".jpg", 123, 45), "bmp": encode(".bmp", 123, 45),
                 "webp lossy": webp_bytes(123, 45), "webp lossless": webp_bytes(123, 45, lossless=True),
                 "real jpeg": (ROOT / "test_images" / "7777images.jpg").read_bytes()}
        for name, data in cases.items():
            with self.subTest(name):
                decoded = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
                self.assertEqual(image_size(data), (decoded.shape[1], decoded.shape[0]))
        self.assertEqual(image_size(png_header(20000, 20000)), (20000, 20000))

    def test_unreadable_headers_return_none(self):
        from api.image_header import image_size
        for data in (b"", b"garbage", b"\xff\xd8", b"\xff\xd8\xff\xe0\x00\x00", b"BM", b"RIFF\0\0\0\0WEBPVP8 ",
                     b"\x89PNG\r\n\x1a\n"):
            with self.subTest(data):
                self.assertIsNone(image_size(data))


class PersistenceOrderTests(unittest.TestCase):
    """The ordered IDs are opt-in, so video ingestion results keep their existing keys."""

    def setUp(self):
        self.test_db = TestDatabase()
        self.addCleanup(self.test_db.close)
        self.source = {"kind": "video", "name": "v.mp4", "uri": "v.mp4", "fingerprint": "f" * 64}

    def incidents(self):
        return PPERules().process(frame(0, [person(1, (0, 0, 100, 200), "vest"),
                                            person(2, (300, 0, 400, 200), "helmet")]))

    def test_default_result_keys_unchanged(self):
        result = persist_incidents(self.test_db.database, self.source, self.incidents())
        self.assertEqual(set(result), {"source_id", "created_ids", "duplicate_ids"})
        self.assertEqual(set(persist_incidents(self.test_db.database, self.source, [])),
                         {"source_id", "created_ids", "duplicate_ids"})

    def test_ordered_ids_follow_input_order_for_new_and_duplicate(self):
        incidents = self.incidents()
        first = persist_incidents(self.test_db.database, self.source, incidents, with_order=True)
        self.assertEqual(first["incident_ids"], first["created_ids"])
        again = persist_incidents(self.test_db.database, self.source, list(reversed(incidents)), with_order=True)
        self.assertEqual(again["incident_ids"], list(reversed(first["incident_ids"])))


REAL_IMAGES = ROOT / "test_images"


@unittest.skipUnless(HAS_API_DEPS and PPE_WEIGHTS.is_file() and (REAL_IMAGES / "7777images.jpg").is_file(),
                     "canonical checkpoints and test_images are required")
class RealImageTests(IncidentApiTestCase):
    """The real shared pipeline (unchanged weights and thresholds) on real construction-site photos."""

    def setUp(self):
        super().setUp()
        self.pipeline_patch.stop()  # use the real get_pipeline()
        self.pipeline_patch = mock.patch.object(self.main, "get_pipeline", wraps=self.main.get_pipeline)
        self.pipeline_patch.start()

    def detect(self, name, **params):
        data = (REAL_IMAGES / name).read_bytes()
        response = self.client.post("/predict/image", params=params, files={"file": (name, data, "image/jpeg")})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_worker_missing_vest(self):
        body = self.detect("7777images.jpg", persist="true")
        self.assertEqual([(p["helmet_status"], p["vest_status"]) for p in body["people"]], [("PRESENT", "MISSING")])
        self.assertEqual([i["ppe_type"] for i in body["incidents"]], ["vest"])
        detail = self.client.get(f"/incidents/{body['persistence']['incident_ids'][0]}").json()
        self.assertEqual((detail["incident_type"], detail["review_status"]), ("missing_vest", "unverified_model_output"))
        self.assertEqual(body["image"], {"width": 515, "height": 388, "size_bytes": (REAL_IMAGES / "7777images.jpg").stat().st_size,
                                         "content_type": "image/jpeg"})

    def test_worker_missing_helmet(self):
        body = self.detect("10000images.jpg", persist="true")
        self.assertEqual([(p["helmet_status"], p["vest_status"]) for p in body["people"]], [("MISSING", "PRESENT")])
        self.assertEqual([i["ppe_type"] for i in body["incidents"]], ["helmet"])
        detail = self.client.get(f"/incidents/{body['persistence']['incident_ids'][0]}").json()
        self.assertEqual((detail["incident_type"], detail["review_status"]), ("missing_helmet", "unverified_model_output"))

    def test_construction_worker_3_wears_helmet_and_vest(self):
        body = self.detect("construction.jpg")
        worker3 = next(p for p in body["people"] if p["person_id"] == 3)
        self.assertEqual((worker3["helmet_status"], worker3["vest_status"]), ("PRESENT", "PRESENT"))
        self.assertNotIn(3, [i["person_id"] for i in body["incidents"]])


if __name__ == "__main__":
    unittest.main()

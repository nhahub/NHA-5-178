"""AI Debug View: observation-only traces, the additive `debug` response field, and proof that debug
mode changes no detection, association, rule, incident or persistence result.

Runs on the isolated test database of db_support (temporary SQLite, or SAFETY_TEST_DB_URL ending in "_test").
The real-model tests use test_images/ and the canonical checkpoints.
"""
import copy
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_image_detection_api as p4  # noqa: E402
import test_pipeline as p0  # noqa: E402
from db_support import frame, person  # noqa: E402
from test_incidents_api import IncidentApiTestCase  # noqa: E402
from monitoring.association import associate_ppe  # noqa: E402
from pipeline.debug_trace import CANDIDATE_FLOOR, build_debug, raw_candidates  # noqa: E402
from pipeline.ppe_pipeline import DEFAULT_SETTINGS, PPE_CLASS_NAMES, PPEPipeline  # noqa: E402
from safety_rules.ppe_rules import PPERules  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
MODELS = {"person_weights": "yolov8n.pt", "ppe_weights": "best.pt", "ppe_classes": dict(PPE_CLASS_NAMES)}


def ppe(name, box, confidence=.9):
    return {"class_name": name, "box": box, "confidence": confidence}


PEOPLE = [{"person_id": 1, "box": [0.0, 0.0, 100.0, 200.0], "confidence": 0.9},
          {"person_id": 2, "box": [90.0, 0.0, 190.0, 200.0], "confidence": 0.8},
          {"person_id": 3, "box": [400.0, 0.0, 500.0, 200.0], "confidence": 0.7}]
DETECTIONS = [ppe("Helmet", [20, 10, 60, 50]),            # 1 -> person 1
              ppe("NoVest", [95, 60, 185, 140]),          # 2 -> person 2 (also overlaps person 1's region a little)
              ppe("NoHelmet", [88, 10, 102, 50]),         # 3 ambiguous between 1 and 2
              ppe("Vest", [420, 60, 480, 140], 0.3),      # 4 -> person 3 but below 0.5
              ppe("NoHelmet", [600, 10, 640, 50])]        # 5 unmatched (no person)


class AssociationTraceTests(unittest.TestCase):
    def test_trace_never_changes_the_records(self):
        cases = [(PEOPLE, DETECTIONS), ([PEOPLE[0]], [ppe("Helmet", [20, 10, 60, 50]), ppe("NoHelmet", [20, 10, 60, 50])]),
                 (PEOPLE, []), ([], DETECTIONS[:2])]
        for people, detections in cases:
            trace = []
            self.assertEqual(associate_ppe(copy.deepcopy(people), copy.deepcopy(detections), trace=trace),
                             associate_ppe(copy.deepcopy(people), copy.deepcopy(detections)))
            self.assertEqual(len(trace), len(detections))

    def test_trace_records_the_existing_outcomes(self):
        trace = []
        records = associate_ppe(PEOPLE, DETECTIONS, trace=trace)
        by = {t["detection_id"]: t for t in trace}
        self.assertEqual((by[1]["outcome"], by[1]["person_id"], by[1]["below_min_confidence"]), ("associated", 1, False))
        self.assertEqual((by[2]["outcome"], by[2]["person_id"]), ("associated", 2))
        self.assertEqual((by[3]["outcome"], sorted(by[3]["competitors"])), ("ambiguous", [1, 2]))
        self.assertEqual((by[4]["outcome"], by[4]["person_id"], by[4]["below_min_confidence"]), ("associated", 3, True))
        self.assertEqual((by[5]["outcome"], by[5]["region_overlaps"], by[5]["candidates"]), ("unmatched", [], []))
        # Overlaps are the values association used (the assigned one equals the stored region_overlap).
        stored = next(e for e in records[1]["associated_ppe"] if e["detection_id"] == 2)["region_overlap"]
        self.assertEqual(by[2]["candidates"][0], {"person_id": 2, "overlap": stored})
        self.assertIn({"person_id": 1, "overlap": by[2]["region_overlaps"][0]["overlap"]}, by[2]["region_overlaps"])


class RulesTraceTests(unittest.TestCase):
    def test_trace_never_changes_incidents(self):
        frames = [frame(0, [person(1)]), frame(1, [person(1)]), frame(2, [person(1, kind="helmet")]),
                  frame(3, [person(1, confidence=.4)]), frame(4, [], status="error")]
        plain, traced, trace = PPERules(), PPERules(), []
        for f in frames:
            self.assertEqual(traced.process(copy.deepcopy(f), trace=trace), plain.process(copy.deepcopy(f)))
        self.assertTrue(trace)

    def test_trace_reasons(self):
        trace = []
        rules = PPERules()
        rules.process(frame(0, [person(1)]), trace=trace)
        vest = next(t for t in trace if t["ppe_type"] == "vest")
        helmet = next(t for t in trace if t["ppe_type"] == "helmet")
        self.assertEqual((vest["result"], vest["reason"], vest["negative_detection_ids"]), ("incident", "missing_ppe_rule_met", [7]))
        self.assertEqual((helmet["result"], helmet["reason"]), ("not_evaluated", "status_not_missing"))
        trace = []
        rules.process(frame(1, [person(1)]), trace=trace)  # same episode on the next frame
        self.assertEqual(next(t for t in trace if t["ppe_type"] == "vest")["reason"], "episode_already_reported")
        trace = []
        PPERules().process(frame(0, [person(1, confidence=.4)]), trace=trace)
        self.assertEqual(next(t for t in trace if t["ppe_type"] == "vest")["reason"], "no_confident_negative_evidence")
        p = person(1)
        p["associated_ppe"].append({"detection_id": 8, "class_name": "Vest", "confidence": 0.9, "box": [0, 0, 1, 1]})
        trace = []
        self.assertEqual(PPERules().process(frame(0, [p]), trace=trace), [])
        self.assertEqual(next(t for t in trace if t["ppe_type"] == "vest")["reason"], "conflicting_positive_evidence")


def debug_for(people, detections, candidates=None, person_candidates=None):
    """build_debug on the real association/rules code, with optional raw candidates as the capture would give them."""
    trace = {"association": []}
    pipeline = PPEPipeline(p0.FakePersonDetector(people), p0.FakePPEModel(
        [p0.FakeBox({v: k for k, v in PPE_CLASS_NAMES.items()}[d["class_name"]], d["confidence"], d["box"]) for d in detections]))
    analysis = pipeline.analyze(None, trace=trace)
    if candidates is not None:
        trace["ppe_raw"] = (candidates, {"available": True, "model": "best.pt", "candidate_floor": CANDIDATE_FLOOR})
    if person_candidates is not None:
        trace["person_raw"] = (person_candidates, {"available": True, "model": "yolov8n.pt", "candidate_floor": CANDIDATE_FLOOR})
    rules_trace = []
    incidents = pipeline.new_rules().process(frame(0, analysis["associations"]), trace=rules_trace)
    return analysis, incidents, build_debug(analysis, incidents, trace, rules_trace, DEFAULT_SETTINGS, MODELS)


class BuildDebugTests(unittest.TestCase):
    def test_accepted_detections_keep_ids_confidences_and_association(self):
        analysis, _, debug = debug_for(PEOPLE, DETECTIONS)
        accepted = [d for d in debug["detections"] if d["stage"] == "accepted"]
        self.assertEqual([d["detection_id"] for d in accepted], [1, 2, 3, 4, 5])
        self.assertEqual([d["confidence"] for d in accepted], [d["confidence"] for d in analysis["ppe_detections"]])
        self.assertEqual([d["class_id"] for d in accepted], [0, 2, 1, 3, 1])
        self.assertEqual([d["association"]["outcome"] for d in accepted],
                         ["associated", "associated", "ambiguous", "associated", "unmatched"])
        self.assertEqual(debug["unmatched_detection_ids"], [5])
        self.assertEqual([d["used_as_rule_evidence"] for d in accepted], [True, True, False, False, False])
        self.assertEqual(accepted[0]["width"], 40.0)

    def test_associations_and_rules_match_the_pipeline_output(self):
        analysis, incidents, debug = debug_for(PEOPLE, DETECTIONS)
        for rec, dbg in zip(analysis["associations"], debug["people"]):
            for kind in ("helmet", "vest"):
                self.assertEqual(dbg["ppe"][kind]["status"], rec[f"{kind}_status"])
                self.assertEqual(dbg["ppe"][kind]["backend_explanations"], rec["explanations"][kind])
                self.assertEqual([e["detection_id"] for e in dbg["ppe"][kind]["evidence"]],
                                 [e["detection_id"] for e in rec["associated_ppe"]
                                  if (e["class_name"].endswith("Helmet")) == (kind == "helmet")])
        reported = {(p["person_id"], i["ppe_type"]) for p in debug["people"] for i in p["outcome"]["incidents"]}
        self.assertEqual(reported, {(i["person_id"], i["ppe_type"]) for i in incidents})
        self.assertEqual(reported, {(2, "vest")})

    def test_unknown_findings_are_the_actual_causes(self):
        _, _, debug = debug_for(PEOPLE, DETECTIONS)
        p1, p2, p3 = debug["people"]
        self.assertEqual(p1["ppe"]["helmet"]["status"], "UNKNOWN")
        self.assertIn("ambiguous_association", [f["code"] for f in p1["ppe"]["helmet"]["findings"]])
        self.assertIn("associated_below_min_confidence", [f["code"] for f in p3["ppe"]["vest"]["findings"]])
        self.assertEqual([f["code"] for f in p3["ppe"]["helmet"]["findings"]], ["no_detection_in_region"])
        self.assertEqual(p3["ppe"]["helmet"]["assessment"], "Uncertain")
        self.assertEqual((p2["ppe"]["vest"]["assessment"], p2["outcome"]["violation_reported"]), ("Missing", True))

    def test_rejected_candidates_carry_their_reason_and_never_affect_decisions(self):
        accepted = [(2, 0.9, [95.0, 60.0, 185.0, 140.0])]  # identical to DETECTIONS[1] as the capture would see it
        rejected = [(0, 0.21, [420.0, 5.0, 470.0, 45.0]), (3, 0.07, [10.0, 60.0, 90.0, 150.0])]
        people = [PEOPLE[1], PEOPLE[2]]
        analysis, incidents, debug = debug_for(people, [DETECTIONS[1]], accepted + rejected)
        rej = [d for d in debug["detections"] if d["stage"] == "rejected"]
        self.assertEqual([(d["id"], d["class_name"], d["confidence"], d["passed_threshold"]) for d in rej],
                         [("R1", "Helmet", 0.21, False), ("R2", "Vest", 0.07, False)])
        self.assertIn("not above the PPE detector threshold 0.25", rej[0]["rejection_reason"])
        self.assertTrue(debug["raw_capture"]["ppe"]["accepted_match_production"])
        worker3 = next(p for p in debug["people"] if p["person_id"] == 3)
        self.assertEqual(worker3["ppe"]["helmet"]["status"], "UNKNOWN")  # unchanged: rejected boxes are not evidence
        self.assertIn("candidates_below_detector_threshold", [f["code"] for f in worker3["ppe"]["helmet"]["findings"]])
        self.assertEqual(debug_for(people, [DETECTIONS[1]])[1], incidents)

    def test_inconsistent_capture_is_reported_not_hidden(self):
        _, _, debug = debug_for([PEOPLE[1]], [DETECTIONS[1]], [(2, 0.79, [0.0, 0.0, 5.0, 5.0])])
        self.assertFalse(debug["raw_capture"]["ppe"]["accepted_match_production"])

    def test_person_candidates(self):
        _, _, debug = debug_for([PEOPLE[0]], [], [], [(0, 0.9, [0.0, 0.0, 100.0, 200.0]), (0, 0.12, [300.0, 0.0, 350.0, 90.0])])
        persons = debug["person_detections"]
        self.assertEqual([(p["id"], p["stage"]) for p in persons], [("W1", "accepted"), ("WR1", "rejected")])
        self.assertIn("person detector threshold 0.25", persons[1]["rejection_reason"])
        self.assertTrue(debug["raw_capture"]["person"]["accepted_match_production"])

    def test_raw_capture_unavailable_for_test_doubles(self):
        _, _, debug = debug_for(PEOPLE, DETECTIONS)
        self.assertFalse(debug["raw_capture"]["ppe"]["available"])
        self.assertEqual(raw_candidates(None, "x")[0], None)
        self.assertFalse([d for d in debug["detections"] if d["stage"] == "rejected"])


class DebugApiTests(p4.ImageDetectionTestCase):
    def setUp(self):
        super().setUp()
        self.crew = self.spy(p4.CrewPipeline())
        self.image = p4.encode(".png", 640, 240, 70)

    def test_standard_response_is_unchanged_without_debug(self):
        body = self.post("crew.png", self.image, "image/png").json()
        self.assertEqual(set(body), p4.P0_KEYS | {"image", "processing_ms"})
        self.assertNotIn("debug", self.post("crew.png", self.image, "image/png", debug="false").json())

    def test_debug_adds_one_field_and_changes_nothing_else(self):
        plain = self.post("crew.png", self.image, "image/png").json()
        debug = self.post("crew.png", self.image, "image/png", debug="true").json()
        self.assertEqual(set(debug), set(plain) | {"debug"})
        for key in set(plain) - {"processing_ms"}:
            self.assertEqual(debug[key], plain[key], key)
        people = {p["person_id"]: p for p in debug["debug"]["people"]}
        self.assertEqual(sorted((p, i["ppe_type"]) for p, rec in people.items() for i in rec["outcome"]["incidents"]),
                         [(1, "helmet"), (2, "vest")])
        self.assertEqual((people[3]["ppe"]["vest"]["status"], people[3]["ppe"]["vest"]["assessment"]), ("UNKNOWN", "Uncertain"))

    def test_debug_with_persist_creates_exactly_the_same_incidents(self):
        saved = self.post("crew.png", self.image, "image/png", persist="true", debug="true").json()["persistence"]
        self.assertEqual(len(saved["created_incident_ids"]), 2)
        self.assertEqual(self.incident_total(), 2)
        again = self.post("crew.png", self.image, "image/png", persist="true").json()["persistence"]
        self.assertEqual((again["created_incident_ids"], again["incident_ids"]), ([], saved["incident_ids"]))
        self.assertEqual(self.incident_total(), 2)
        self.assertEqual({i["review_status"] for i in self.client.get("/incidents").json()["items"]}, {"unverified_model_output"})

    def test_weak_negative_evidence_stays_unknown_and_never_creates_an_incident(self):
        """Worker 3's only vest evidence is a NoVest below the association confidence. The AI Debug View displays it as an
        ESTIMATED MISSING (frontend only); the backend status stays UNKNOWN and no incident is created, even with persist."""
        body = self.post("crew.png", self.image, "image/png", persist="true", debug="true").json()
        w3 = next(p for p in body["debug"]["people"] if p["person_id"] == 3)
        vest = w3["ppe"]["vest"]
        self.assertEqual(vest["status"], "UNKNOWN")
        self.assertTrue(vest["evidence"])
        self.assertTrue(all(e["class_name"] == "NoVest" and not e["passes_min_confidence"] for e in vest["evidence"]))
        self.assertEqual((vest["rule"]["result"], vest["rule"]["reason"]), ("not_evaluated", "status_not_missing"))
        self.assertFalse(w3["outcome"]["violation_reported"])
        self.assertEqual(next(p for p in body["people"] if p["person_id"] == 3)["vest_status"], "UNKNOWN")
        self.assertNotIn(3, [i["person_id"] for i in body["incidents"]])
        self.assertEqual(self.incident_total(), 2)  # workers 1 and 2 only
        self.assertNotIn("estimate", json.dumps(body).lower())  # the backend sends no estimated status

    def test_debug_without_persist_stores_nothing(self):
        self.post("crew.png", self.image, "image/png", debug="true")
        self.assertEqual(self.incident_total(), 0)

    def test_debug_exposes_no_server_paths(self):
        text = json.dumps(self.post("crew.png", self.image, "image/png", debug="true").json()["debug"])
        self.assertNotIn(str(ROOT), text)
        self.assertNotIn(ROOT.as_posix(), text)


class RealImageDebugTests(IncidentApiTestCase):
    """The real shared pipeline (unchanged weights and thresholds): debug on/off identical, raw capture consistent."""

    def setUp(self):
        super().setUp()
        self.pipeline_patch.stop()
        self.pipeline_patch = mock.patch.object(self.main, "get_pipeline", wraps=self.main.get_pipeline)
        self.pipeline_patch.start()

    def test_real_images(self):
        for name in ("construction.jpg", "7777images.jpg", "10000images.jpg"):
            data = (p4.REAL_IMAGES / name).read_bytes()
            post = lambda **q: self.client.post("/predict/image", params=q, files={"file": (name, data, "image/jpeg")}).json()
            plain, debug, after = post(), post(debug="true"), post()
            for key in ("people", "ppe_detections", "incidents", "person_count", "ppe_detection_count", "image"):
                self.assertEqual(debug[key], plain[key], (name, key))
                self.assertEqual(after[key], plain[key], (name, key))  # the capture hook leaves later calls unchanged
            d = debug["debug"]
            for model in ("ppe", "person"):
                self.assertTrue(d["raw_capture"][model]["available"], (name, model))
                self.assertTrue(d["raw_capture"][model]["accepted_match_production"], (name, model))
            accepted = [x for x in d["detections"] if x["stage"] == "accepted"]
            self.assertEqual([(x["class_name"], x["confidence"], x["box"]) for x in accepted],
                             [(x["class_name"], x["confidence"], x["box"]) for x in plain["ppe_detections"]])
            for x in d["detections"] + d["person_detections"]:
                if x["stage"] == "rejected":
                    self.assertLessEqual(x["confidence"], 0.25)
                    self.assertGreaterEqual(x["confidence"], CANDIDATE_FLOOR)
            self.assertEqual([p["person_id"] for p in d["people"]], [p["person_id"] for p in plain["people"]])


class VideoUnaffectedTests(unittest.TestCase):
    def test_video_frames_still_use_the_plain_call(self):
        import ast
        tree = ast.parse((ROOT / "src/api/main.py").read_text(encoding="utf-8"))
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "analyze_video_frame")
        calls = [ast.unparse(c) for c in ast.walk(fn) if isinstance(c, ast.Call) and "analyze" in ast.unparse(c.func)]
        self.assertEqual(calls, ["pipeline.analyze(frame)"])


if __name__ == "__main__":
    unittest.main()

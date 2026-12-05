"""Persistence tests: schema, incident creation, duplicates, filtering and the review lifecycle."""
import sys
import unittest
from datetime import date, datetime
from pathlib import Path

import cv2
import numpy as np
from sqlalchemy import func, inspect, select

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db_support import TestDatabase, frame, person  # noqa: E402
from db.models import REVIEW_UNVERIFIED, Evidence, Incident, Source  # noqa: E402
from db.persistence import persist_incidents  # noqa: E402
from db.repository import (ConflictError, NotFoundError, evidence_file, get_incident,  # noqa: E402
                           incident_detail, list_incidents, review_incident)
from safety_rules.ppe_rules import PPERules  # noqa: E402

IMAGE = np.full((240, 320, 3), 127, dtype=np.uint8)


def source(fingerprint="a" * 64, kind="image"):
    return {"kind": kind, "name": "site.jpg", "uri": "upload:site.jpg", "fingerprint": fingerprint}


class DbTestCase(unittest.TestCase):
    def setUp(self):
        self.test_db = TestDatabase()
        self.db = self.test_db.database

    def tearDown(self):
        self.test_db.close()

    def count(self, model):
        with self.db.Session() as session:
            return session.scalar(select(func.count()).select_from(model))

    def rules_incidents(self, *frames_):
        rules = PPERules()
        return [i for f in frames_ for i in rules.process(f)]


class SchemaTests(DbTestCase):
    def test_tables_and_constraints_exist(self):
        inspector = inspect(self.db.engine)
        self.assertTrue({"sources", "incidents", "evidence"} <= set(inspector.get_table_names()))
        unique = {tuple(c["column_names"]) for c in inspector.get_unique_constraints("incidents")}
        unique |= {tuple(i["column_names"]) for i in inspector.get_indexes("incidents") if i["unique"]}
        self.assertIn(("dedup_key",), unique)

    def test_database_rejects_invalid_review_status(self):
        incidents = self.rules_incidents(frame(0, [person()]))
        result = persist_incidents(self.db, source(), incidents)
        from sqlalchemy.exc import DBAPIError  # SQLite: IntegrityError; MariaDB: OperationalError 4025
        with self.db.Session() as session:
            row = session.get(Incident, result["created_ids"][0])
            row.review_status = "approved_by_magic"
            with self.assertRaises(DBAPIError):
                session.commit()


class IncidentCreationTests(DbTestCase):
    def test_rules_incident_is_stored_unverified_with_evidence_and_image_file(self):
        incidents = self.rules_incidents(frame(0, [person(kind="vest", confidence=0.83)]))
        result = persist_incidents(self.db, source(), incidents, frames={0: IMAGE})
        self.assertEqual(len(result["created_ids"]), 1)
        with self.db.Session() as session:
            row = get_incident(session, result["created_ids"][0])
            detail = incident_detail(row)
        self.assertEqual(detail["review_status"], REVIEW_UNVERIFIED)
        self.assertEqual((detail["incident_type"], detail["decision"]), ("missing_vest", "MISSING"))
        self.assertAlmostEqual(detail["confidence"], 0.83)
        self.assertEqual(detail["source"]["fingerprint"], "a" * 64)
        self.assertEqual([e["class_name"] for e in detail["evidence"]], ["NoVest"])
        self.assertIsNone(detail["review"]["reviewed_by"])
        path = evidence_file(self.db.evidence_dir, row)
        self.assertIsNotNone(cv2.imread(str(path)))
        self.assertTrue(detail["evidence_image_path"].endswith(".jpg"))

    def test_incident_without_frame_has_no_image(self):
        result = persist_incidents(self.db, source(), self.rules_incidents(frame(0, [person()])))
        with self.db.Session() as session:
            row = get_incident(session, result["created_ids"][0])
            self.assertIsNone(row.evidence_image_path)
            with self.assertRaises(NotFoundError):
                evidence_file(self.db.evidence_dir, row)

    def test_only_unverified_model_output_can_be_created(self):
        incident = self.rules_incidents(frame(0, [person()]))[0]
        incident["review_status"] = "confirmed"
        with self.assertRaises(ValueError):
            persist_incidents(self.db, source(), [incident])
        self.assertEqual(self.count(Incident), 0)

    def test_failed_batch_stores_nothing_and_removes_evidence_files(self):
        good = self.rules_incidents(frame(0, [person()]))[0]
        bad = dict(good, person_box=[0, 0, 100, 201], person_id="not-a-number")
        with self.assertRaises(ValueError):
            persist_incidents(self.db, source(), [good, bad], frames={0: IMAGE})
        self.assertEqual((self.count(Incident), self.count(Evidence), self.count(Source)), (0, 0, 0))
        self.assertEqual(list(self.db.evidence_dir.rglob("*.jpg")) if self.db.evidence_dir.exists() else [], [])


class DuplicateTests(DbTestCase):
    def test_same_analysis_stored_twice_is_not_duplicated(self):
        incidents = self.rules_incidents(frame(0, [person(kind="helmet"), person(2, (200, 0, 300, 200))]))
        first = persist_incidents(self.db, source(), incidents, frames={0: IMAGE})
        second = persist_incidents(self.db, source(), incidents, frames={0: IMAGE})
        self.assertEqual(len(first["created_ids"]), 2)
        self.assertEqual(second["created_ids"], [])
        self.assertEqual(sorted(second["duplicate_ids"]), sorted(first["created_ids"]))
        self.assertEqual((self.count(Incident), self.count(Source)), (2, 1))
        self.assertEqual(len(list(self.db.evidence_dir.rglob("*.jpg"))), 2)

    def test_consecutive_frames_keep_rules_deduplication(self):
        frames_ = [frame(i, [person(box=(0 + i, 0, 100 + i, 200))]) for i in range(4)]
        incidents = self.rules_incidents(*frames_)
        self.assertEqual(len(incidents), 1)  # one contiguous episode -> one incident
        persist_incidents(self.db, source(kind="video"), incidents)
        self.assertEqual(self.count(Incident), 1)

    def test_new_episode_after_reset_is_a_new_incident(self):
        incidents = self.rules_incidents(frame(0, [person()]), frame(1, [person()]),
                                         frame(2, [], status="error"), frame(3, [person()]))
        self.assertEqual([i["frame_index"] for i in incidents], [0, 3])
        persist_incidents(self.db, source(kind="video"), incidents)
        self.assertEqual(self.count(Incident), 2)

    def test_same_incident_in_different_sources_is_kept(self):
        incidents = self.rules_incidents(frame(0, [person()]))
        persist_incidents(self.db, source("a" * 64), incidents)
        persist_incidents(self.db, source("b" * 64), incidents)
        self.assertEqual((self.count(Incident), self.count(Source)), (2, 2))


class ListingTests(DbTestCase):
    def setUp(self):
        super().setUp()
        self.ids = []
        for n, (kind, day) in enumerate([("vest", 1), ("helmet", 1), ("vest", 2), ("helmet", 3), ("vest", 3)]):
            incidents = self.rules_incidents(frame(0, [person(kind=kind)]))
            result = persist_incidents(self.db, source(f"{n:064d}"), incidents,
                                       detected_at=datetime(2026, 12, day, 10, n))
            self.ids += result["created_ids"]

    def test_pagination_newest_first(self):
        with self.db.Session() as session:
            page1, total = list_incidents(session, page=1, page_size=2)
            page3, _ = list_incidents(session, page=3, page_size=2)
        self.assertEqual(total, 5)
        self.assertEqual([i["id"] for i in page1], [self.ids[4], self.ids[3]])
        self.assertEqual([i["id"] for i in page3], [self.ids[0]])

    def test_filters(self):
        with self.db.Session() as session:
            vest, n_vest = list_incidents(session, incident_type="missing_vest")
            day, n_day = list_incidents(session, date_from=date(2026, 12, 2), date_to=date(2026, 12, 3))
            review_incident(session, self.ids[0], "dismiss", "inspector")
            dismissed, n_dismissed = list_incidents(session, status="dismissed")
            open_, n_open = list_incidents(session, status=REVIEW_UNVERIFIED, incident_type="missing_vest")
        self.assertEqual((n_vest, {i["incident_type"] for i in vest}), (3, {"missing_vest"}))
        self.assertEqual(n_day, 3)
        self.assertTrue(all(i["detected_at"] >= "2026-12-02" for i in day))
        self.assertEqual([i["id"] for i in dismissed], [self.ids[0]])
        self.assertEqual(n_open, 2)


class ReviewLifecycleTests(DbTestCase):
    def setUp(self):
        super().setUp()
        incidents = self.rules_incidents(frame(0, [person(), person(2, (200, 0, 300, 200))]))
        self.ids = persist_incidents(self.db, source(), incidents)["created_ids"]

    def test_confirm_and_dismiss_record_reviewer_once(self):
        with self.db.Session() as session:
            confirmed = incident_detail(review_incident(session, self.ids[0], "confirm", "site lead", "No vest."))
            dismissed = incident_detail(review_incident(session, self.ids[1], "dismiss", "site lead"))
        self.assertEqual(confirmed["review"]["status"], "confirmed")
        self.assertEqual((confirmed["review"]["reviewed_by"], confirmed["review"]["note"]), ("site lead", "No vest."))
        self.assertIsNotNone(confirmed["review"]["reviewed_at"])
        self.assertEqual(dismissed["review_status"], "dismissed")
        with self.db.Session() as session:
            for decision in ("confirm", "dismiss"):
                with self.assertRaises(ConflictError) as ctx:
                    review_incident(session, self.ids[0], decision, "someone else")
                self.assertEqual(ctx.exception.current_status, "confirmed")
            self.assertEqual(get_incident(session, self.ids[0]).reviewed_by, "site lead")

    def test_unknown_incident(self):
        with self.db.Session() as session:
            with self.assertRaises(NotFoundError):
                review_incident(session, 999999, "confirm", "x")
            with self.assertRaises(NotFoundError):
                get_incident(session, 999999)


if __name__ == "__main__":
    unittest.main()

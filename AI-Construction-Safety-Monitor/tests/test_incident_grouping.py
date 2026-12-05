"""M10: 5-second first-occurrence grouping of video incident candidates per tracked worker.

Pure-function tests, rules-replay tests (unchanged safety_rules.ppe_rules feeding the grouping) and
storage tests on the isolated test database of db_support (temporary SQLite, or a *_test server).
Every incident used here is created by the test itself in that temporary database.
"""
import copy
import json
import sys
import threading
import unittest
from pathlib import Path

import cv2
import numpy as np
from sqlalchemy import func, select

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db_support import TestDatabase, person  # noqa: E402
from db.ingest_video import ingest  # noqa: E402
from db.models import Incident, Source  # noqa: E402
from db.repository import review_incident  # noqa: E402
from processing.video_worker import persist_video_incidents  # noqa: E402
from safety_rules.incident_grouping import GROUPING_WINDOW_SECONDS, group_incidents  # noqa: E402
from safety_rules.ppe_rules import evaluate_report  # noqa: E402

FPS = 2  # one sampled frame per source frame, 0.5 s apart
SIZE = (48, 64)
LEFT, RIGHT = (2, 2, 28, 46), (34, 2, 62, 46)  # two workers, no overlap


def cand(track, kind="vest", t=0.0, frame=None, **extra):
    item = {"dedup_person_id": track, "ppe_type": kind, "timestamp_seconds": t,
            "frame_index": int(round(t * FPS)) if frame is None else frame, "person_id": 1}
    item.update(extra)
    return item


def worker(box=LEFT, kinds=("vest",), pid=1):
    """A person with MISSING + confident negative evidence for each kind in `kinds` (UNKNOWN otherwise)."""
    base = person(pid=pid, box=box, kind=kinds[0]) if kinds else person(pid=pid, box=box)
    if not kinds:
        base["vest_status"] = base["helmet_status"] = "UNKNOWN"
        base["associated_ppe"] = []
    for kind in kinds[1:]:
        extra = person(pid=pid, box=box, kind=kind)
        base[f"{kind}_status"] = "MISSING"
        base["associated_ppe"] = base["associated_ppe"] + [dict(extra["associated_ppe"][0], detection_id=8)]
    return base


def report(frames, video="clip.avi"):
    """frames: list of people lists (one per sampled frame) or None for a failed frame."""
    items, errors = [], []
    for i, people in enumerate(frames):
        item = {"frame_index": i, "timestamp_seconds": i / FPS, "status": "ok", "error": None,
                "people": people, "ppe_detections": []}
        if people is None:
            item.update(status="error", people=None, error="RuntimeError: boom")
            errors.append({"frame_index": i, "timestamp_seconds": i / FPS, "error": item["error"]})
        items.append(item)
    return {"input": str(video), "status": "partial" if errors else "complete", "errors": errors,
            "frames": items, "settings": {"target_fps": FPS},
            "source": {"fps": FPS, "width": SIZE[1], "height": SIZE[0], "reported_frames": len(frames)}}


def flicker(pattern, box=LEFT, kinds=("vest",)):
    """'M' = violation shown, 'u' = same worker present but status UNKNOWN, '-' = nobody in frame."""
    return [[worker(box, kinds)] if c == "M" else [worker(box, ())] if c == "u" else [] for c in pattern]


def grouped_times(frames):
    result = group_incidents(evaluate_report(report(frames))["incidents"])
    return [(i["dedup_person_id"], i["ppe_type"], i["timestamp_seconds"]) for i in result["incidents"]], result


class GroupingFunctionTests(unittest.TestCase):
    def test_policy_constant(self):
        self.assertEqual(GROUPING_WINDOW_SECONDS, 5.0)

    def test_same_track_same_type_within_window_is_one_incident(self):
        result = group_incidents([cand(1, t=0.0), cand(1, t=2.5), cand(1, t=4.0)])
        self.assertEqual([i["timestamp_seconds"] for i in result["incidents"]], [0.0])
        self.assertEqual([(g["index"], g["kept_index"], g["seconds_after_first"]) for g in result["grouped"]],
                         [(1, 0, 2.5), (2, 0, 4.0)])

    def test_exactly_five_seconds_is_grouped_inclusive(self):
        self.assertEqual(len(group_incidents([cand(1, t=0.0), cand(1, t=5.0)])["incidents"]), 1)
        # Real frame timestamps are index / fps: 125 / 25 = 5.0 and e.g. 1.2 + 5.0 in float.
        self.assertEqual(len(group_incidents([cand(1, t=13 / 25 + 0.68), cand(1, t=13 / 25 + 0.68 + 5.0)])["incidents"]), 1)
        self.assertEqual(len(group_incidents([cand(1, t=125 / 25 - 5.0), cand(1, t=125 / 25)])["incidents"]), 1)

    def test_after_five_seconds_starts_a_new_incident(self):
        for later in (5.04, 5.5, 5.0 + 1 / 30):  # next frame at 25, 2 or 30 fps
            with self.subTest(later=later):
                result = group_incidents([cand(1, t=0.0), cand(1, t=later)])
                self.assertEqual([i["timestamp_seconds"] for i in result["incidents"]], [0.0, later])

    def test_window_is_fixed_from_first_occurrence_not_extended(self):
        result = group_incidents([cand(1, t=0.0), cand(1, t=3.0), cand(1, t=6.0), cand(1, t=9.0), cand(1, t=11.5)])
        # 3.0 joins 0.0; 6.0 is 6 s after the first (a sliding window would have kept it in);
        # 6.0 anchors a new window that takes 9.0; 11.5 is 5.5 s after 6.0 -> new.
        self.assertEqual([i["timestamp_seconds"] for i in result["incidents"]], [0.0, 6.0, 11.5])
        self.assertEqual([(g["timestamp_seconds"], g["first_timestamp_seconds"]) for g in result["grouped"]],
                         [(3.0, 0.0), (9.0, 6.0)])

    def test_different_tracks_are_never_grouped(self):
        result = group_incidents([cand(1, t=0.0), cand(2, t=0.0), cand(2, t=1.0), cand(1, t=1.0)])
        self.assertEqual([(i["dedup_person_id"], i["timestamp_seconds"]) for i in result["incidents"]],
                         [(1, 0.0), (2, 0.0)])

    def test_different_types_are_never_grouped(self):
        result = group_incidents([cand(1, "helmet", 0.0), cand(1, "vest", 0.0), cand(1, "vest", 1.0)])
        self.assertEqual([i["ppe_type"] for i in result["incidents"]], ["helmet", "vest"])

    def test_missing_or_invalid_track_ids_are_never_grouped(self):
        for bad in (None, True, False, "3", 3.0, [3]):
            with self.subTest(track=bad):
                items = [cand(bad, t=0.0), cand(bad, t=1.0)]
                self.assertEqual(len(group_incidents(items)["incidents"]), 2)
        missing = [{k: v for k, v in cand(1, t=t).items() if k != "dedup_person_id"} for t in (0.0, 1.0)]
        self.assertEqual(len(group_incidents(missing)["incidents"]), 2)
        # an invalid candidate never joins (or anchors) a valid track's group
        mixed = group_incidents([cand(4, t=0.0), cand("4", t=1.0), cand(None, t=1.0), cand(4, t=2.0)])
        self.assertEqual([i["dedup_person_id"] for i in mixed["incidents"]], [4, "4", None])

    def test_person_id_is_not_used_as_identity(self):
        # Same detector index, different tracks -> separate; different index, same track -> grouped.
        self.assertEqual(len(group_incidents([cand(1, t=0, person_id=1), cand(2, t=1, person_id=1)])["incidents"]), 2)
        self.assertEqual(len(group_incidents([cand(1, t=0, person_id=1), cand(1, t=1, person_id=3)])["incidents"]), 1)

    def test_same_valid_track_after_a_gap_follows_the_track(self):
        # Identity is the track ID: a candidate carrying the same valid track is the same worker.
        self.assertEqual(len(group_incidents([cand(7, t=0.0), cand(7, t=4.5)])["incidents"]), 1)

    def test_non_increasing_time_is_never_grouped(self):
        self.assertEqual(len(group_incidents([cand(1, t=3.0), cand(1, t=1.0)])["incidents"]), 2)

    def test_two_evaluations_are_independent(self):
        # Each call is one job's evaluation; the same track IDs in another job are unrelated.
        first = group_incidents([cand(1, t=0.0)])
        second = group_incidents([cand(1, t=1.0)])
        self.assertEqual((len(first["incidents"]), len(second["incidents"])), (1, 1))

    def test_first_occurrence_is_kept_unchanged_and_input_not_modified(self):
        items = [cand(1, t=0.0, evidence=[{"class_name": "NoVest", "confidence": 0.6}], confidence=0.6,
                      person_box=[1, 2, 3, 4]),
                 cand(1, t=1.0, evidence=[{"class_name": "NoVest", "confidence": 0.9}], confidence=0.9,
                      person_box=[5, 6, 7, 8])]
        before = copy.deepcopy(items)
        result = group_incidents(items)
        self.assertEqual(items, before)
        self.assertIs(result["incidents"][0], items[0])
        self.assertEqual(result["incidents"][0]["confidence"], 0.6)

    def test_empty_and_invalid_window(self):
        self.assertEqual(group_incidents([]), {"incidents": [], "grouped": []})
        with self.assertRaises(ValueError):
            group_incidents([], window=-1)


class RulesReplayTests(unittest.TestCase):
    """The unchanged rules engine produces the candidates; grouping is applied after it."""

    def test_flicker_on_one_track_within_window_is_one_incident(self):
        kept, result = grouped_times(flicker("MuM"))
        self.assertEqual(len(evaluate_report(report(flicker("MuM")))["incidents"]), 2)  # rules alone
        self.assertEqual(kept, [(1, "vest", 0.0)])
        self.assertEqual(len(result["grouped"]), 1)

    def test_boundary_on_real_sampling(self):
        exactly = "M" + "u" * 9 + "M"  # second occurrence at 10 * 0.5 = 5.0 s
        self.assertEqual(grouped_times(flicker(exactly))[0], [(1, "vest", 0.0)])
        after = "M" + "u" * 10 + "M"  # 5.5 s
        self.assertEqual(grouped_times(flicker(after))[0], [(1, "vest", 0.0), (1, "vest", 5.5)])

    def test_repeats_do_not_extend_the_window(self):
        pattern = "MuuuuuMuuuuuM"  # 0.0, 3.0, 6.0 s on one unbroken track
        kept, _ = grouped_times(flicker(pattern))
        self.assertEqual(kept, [(1, "vest", 0.0), (1, "vest", 6.0)])

    def test_disappearance_ends_the_track_so_reappearance_is_separate(self):
        kept, _ = grouped_times(flicker("MM-MM"))
        self.assertEqual([t for _, _, t in kept], [0.0, 1.5])
        self.assertNotEqual(kept[0][0], kept[1][0])  # the rules issued a new track ID

    def test_tracking_loss_gives_new_track_and_separate_incident(self):
        frames = [[worker(LEFT)], [worker(RIGHT)]]  # box jumps: IoU 0 -> no continuation
        kept, _ = grouped_times(frames)
        self.assertEqual(len(kept), 2)
        self.assertNotEqual(kept[0][0], kept[1][0])

    def test_two_workers_simultaneously_are_two_incidents(self):
        frames = [[worker(LEFT, pid=1), worker(RIGHT, pid=2)],
                  [worker(LEFT, (), pid=1), worker(RIGHT, (), pid=2)],
                  [worker(RIGHT, pid=1), worker(LEFT, pid=2)]]  # detector order swaps; tracks do not
        kept, result = grouped_times(frames)
        self.assertEqual(len(kept), 2)
        self.assertEqual(len({track for track, _, _ in kept}), 2)
        self.assertEqual(len(result["grouped"]), 2)

    def test_one_worker_missing_helmet_and_vest_is_two_incidents(self):
        frames = flicker("MuM", kinds=("helmet", "vest"))
        kept, _ = grouped_times(frames)
        self.assertEqual(sorted(kind for _, kind, _ in kept), ["helmet", "vest"])
        self.assertEqual({track for track, _, _ in kept}, {1})

    def test_processing_error_prevents_grouping(self):
        frames = [[worker()], None, [worker()]]
        evaluated = evaluate_report(report(frames))
        self.assertEqual(evaluated["status"], "partial")
        kept = group_incidents(evaluated["incidents"])["incidents"]
        self.assertEqual(len(kept), 2)
        self.assertNotEqual(kept[0]["dedup_person_id"], kept[1]["dedup_person_id"])

    def test_sampling_gap_prevents_grouping(self):
        r = report(flicker("MM"))
        r["frames"][1]["timestamp_seconds"] = 3.0  # 3 s gap > one sampling interval
        r["frames"][1]["frame_index"] = 6
        kept = group_incidents(evaluate_report(r)["incidents"])["incidents"]
        self.assertEqual(len(kept), 2)

    def test_grouping_output_is_a_subset_of_the_rules_output(self):
        frames = flicker("MuMuuMuuuuuuM") + [[worker(LEFT), worker(RIGHT)]]
        raw = evaluate_report(report(frames))["incidents"]
        kept = group_incidents(raw)["incidents"]
        self.assertTrue(all(any(k is r for r in raw) for k in kept))
        self.assertEqual([raw.index(k) for k in kept], sorted(raw.index(k) for k in kept))


class GroupingStorageTests(unittest.TestCase):
    """Worker path (persist_video_incidents) and ingest path on the isolated test database."""

    def setUp(self):
        self.test_db = TestDatabase()
        self.db = self.test_db.database
        self.tmp = Path(self.test_db.tmp.name)

    def tearDown(self):
        self.test_db.close()

    def video(self, name, frames=16, shade=0):
        path = self.tmp / name
        writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), FPS, (SIZE[1], SIZE[0]))
        if not writer.isOpened():
            self.skipTest("No OpenCV video writer available")
        for i in range(frames):
            writer.write(np.full((*SIZE, 3), (shade + 15 * i) % 255, dtype=np.uint8))
        writer.release()
        return path

    def rows(self):
        with self.db.Session() as session:
            return [(i.source_id, i.frame_index, i.timestamp_seconds, i.incident_type, i.dedup_person_id,
                     i.review_status, i.evidence_image_path) for i in
                    session.scalars(select(Incident).order_by(Incident.id))]

    def test_worker_path_stores_first_occurrence_only_with_its_evidence(self):
        video = self.video("a.avi")
        r = report(flicker("MuuMuM"), video)
        with self.assertLogs("safety_monitor.video", level="INFO") as logs:
            summary = persist_video_incidents(self.db, video, r)
        self.assertEqual((summary["candidates_from_rules"], summary["incidents_from_rules"]), (3, 1))
        self.assertEqual(len(summary["grouped_candidates"]), 2)
        self.assertEqual(len([m for m in logs.output if "Incident grouping" in m]), 2)
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        _, frame, t, kind, _, status, image = rows[0]
        self.assertEqual((frame, t, kind, status), (0, 0.0, "missing_vest", "unverified_model_output"))
        self.assertTrue((self.db.evidence_dir / image).is_file())
        self.assertEqual(summary["frames_with_evidence_image"], 1)

    def test_ingest_path_matches_worker_path(self):
        video = self.video("a.avi")
        r = report(flicker("MuuMuM") + [[worker(LEFT), worker(RIGHT)]], video)
        path = self.tmp / "results.json"
        path.write_text(json.dumps(r), encoding="utf-8")
        summary = ingest(self.db, path)
        self.assertEqual(summary["incidents_from_rules"], len(summary["created_ids"]))
        self.assertEqual(summary["incidents_from_rules"], len(group_incidents(evaluate_report(r)["incidents"])["incidents"]))

    def test_repeated_processing_creates_no_new_rows(self):
        video = self.video("a.avi")
        r = report(flicker("MuMuuuuuuuuuuM"), video)  # 0.0 kept, 1.0 grouped, 6.5 new
        first = persist_video_incidents(self.db, video, r)
        second = persist_video_incidents(self.db, video, copy.deepcopy(r))
        self.assertEqual(len(first["created_ids"]), 2)
        self.assertEqual((second["created_ids"], second["duplicate_ids"]), ([], first["created_ids"]))
        self.assertEqual(second["incidents_from_rules"], len(second["created_ids"]) + len(second["duplicate_ids"]))
        self.assertEqual(len(self.rows()), 2)

    def test_concurrent_processing_of_the_same_video_creates_no_duplicates(self):
        video = self.video("a.avi")
        r = report(flicker("MuMuM") + [[worker(LEFT), worker(RIGHT)]], video)
        barrier, results, errors = threading.Barrier(2), [], []

        def run():
            try:
                barrier.wait()
                results.append(persist_video_incidents(self.db, video, copy.deepcopy(r)))
            except Exception as exc:  # pragma: no cover - reported below
                errors.append(exc)

        threads = [threading.Thread(target=run) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
        self.assertEqual(errors, [])
        expected = len(group_incidents(evaluate_report(r)["incidents"])["incidents"])
        self.assertEqual(len(self.rows()), expected)
        self.assertEqual(sorted(len(x["created_ids"]) for x in results), [0, expected])
        with self.db.Session() as session:
            self.assertEqual(session.scalar(select(func.count(Source.id))), 1)

    def test_different_sources_and_jobs_are_never_grouped_together(self):
        a, b = self.video("a.avi", shade=0), self.video("b.avi", shade=7)  # different bytes -> two sources
        persist_video_incidents(self.db, a, report(flicker("MuM"), a))
        persist_video_incidents(self.db, b, report(flicker("MuM"), b))
        rows = self.rows()
        self.assertEqual(len(rows), 2)
        self.assertEqual(len({source for source, *_ in rows}), 2)
        self.assertEqual([(frame, t) for _, frame, t, *_ in rows], [(0, 0.0), (0, 0.0)])

    def test_existing_confirmed_and_dismissed_incidents_are_unchanged(self):
        video = self.video("a.avi")
        r = report([[worker(LEFT), worker(RIGHT)]] * 2, video)
        first = persist_video_incidents(self.db, video, r)
        confirmed_id, dismissed_id = first["created_ids"]
        with self.db.Session() as session:
            review_incident(session, confirmed_id, "confirm", "fixture reviewer", "fixture")
            review_incident(session, dismissed_id, "dismiss", "fixture reviewer", "fixture")

        def snapshot():
            with self.db.Session() as session:
                return [(i.id, i.dedup_key, i.review_status, i.reviewed_by, i.reviewed_at, i.review_note,
                         i.frame_index, i.timestamp_seconds, i.evidence_image_path)
                        for i in session.scalars(select(Incident).order_by(Incident.id))]

        before = snapshot()
        self.assertEqual([row[2] for row in before], ["confirmed", "dismissed"])
        again = persist_video_incidents(self.db, video, copy.deepcopy(r))  # same video again
        other = self.video("b.avi", shade=9)
        persist_video_incidents(self.db, other, report(flicker("MuM"), other))  # new grouped incident
        self.assertEqual(sorted(again["duplicate_ids"]), sorted(first["created_ids"]))
        after = snapshot()
        self.assertEqual(after[:2], before)
        self.assertEqual(after[2][2], "unverified_model_output")
        self.assertEqual(len(after), 3)


if __name__ == "__main__":
    unittest.main()

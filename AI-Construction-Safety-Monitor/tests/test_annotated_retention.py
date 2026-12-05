"""M9 Annotated Video retention (7 days): dry run by default, deletion only in-server under the service lock.

Every test builds synthetic folders in the system temporary directory; no project file is read or changed.
"""
import json
import os
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from processing import annotated_retention as ret  # noqa: E402
from processing import annotated_video as av  # noqa: E402

NOW = datetime(2026, 12, 12, 0, 0, 0, tzinfo=timezone.utc)
OLD = "2026-12-01T10:00:00Z"        # 10.58 days before NOW
FRESH = "2026-12-10T10:00:00Z"      # 1.58 days before NOW


def uid(n):
    return f"{n:08x}-0000-4000-8000-000000000000"


def stamp_to_ts(value):
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()


def make_job(root, n, status="ready", files=("annotated.mp4",), mtime=None, **fields):
    folder = Path(root) / uid(n)
    folder.mkdir()
    for name in files:
        (folder / name).write_bytes(b"v" * 1000)
    if status is not None:
        (folder / "status.json").write_text(json.dumps({"status": status, **fields}), encoding="utf-8")
    ts = stamp_to_ts(mtime or fields.get("finished_at") or fields.get("requested_at") or OLD)
    for p in folder.iterdir():
        os.utime(p, (ts, ts))
    return folder


def tree(root):
    """Names, sizes and modification times of everything under root (to prove a dry run changes nothing)."""
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        for name in sorted(dirnames + filenames):
            p = os.path.join(dirpath, name)
            st = os.lstat(p)
            out.append((os.path.relpath(p, root), st.st_size, st.st_mtime_ns))
    return sorted(out)


class RetentionTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.root = self.base / "annotated"
        self.root.mkdir()
        self.service = av.AnnotationService(self.root, background=False)

    def tearDown(self):
        self._tmp.cleanup()

    def decisions(self, report):
        return {e["entry"]: e["decision"] for e in report["entries"]}


class ScanDecisionTests(RetentionTestCase):
    def build_all_cases(self):
        make_job(self.root, 1, finished_at=OLD)                                           # expired ready
        make_job(self.root, 2, status="failed", files=(), finished_at=OLD, error="x")      # expired failed
        make_job(self.root, 3, finished_at=FRESH)                                         # fresh
        make_job(self.root, 4, status="rendering", files=("annotated.part.mp4",), requested_at="2026-12-11T23:00:00Z")
        make_job(self.root, 5, status="queued", files=(), requested_at="2026-11-20T00:00:00Z")  # interrupted
        make_job(self.root, 6, status=None)                                               # no status.json
        bad = self.root / uid(7)
        bad.mkdir()
        (bad / "status.json").write_text("{broken", encoding="utf-8")                     # unreadable
        make_job(self.root, 8, files=("annotated.mp4", "notes.txt"), finished_at=OLD)     # unknown file
        make_job(self.root, 9, finished_at="2026-12-20T10:00:00Z", mtime=OLD)             # future finished_at
        make_job(self.root, 10, finished_at="2026-11-01T10:00:00Z", mtime=FRESH)          # mtime disagrees
        make_job(self.root, 11, files=(), finished_at=OLD)                                # ready, mp4 gone
        (self.root / "not-a-job").mkdir()
        (self.root / "not-a-job" / "annotated.mp4").write_bytes(b"z")                     # look-alike
        (self.root / "stray.mp4").write_bytes(b"z")                                       # loose file
        make_job(self.root, 13, status="unexpected", finished_at=OLD)                     # unknown status
        make_job(self.root, 14, finished_at="2026-12-01 10:00:00", mtime=OLD)             # malformed stamp

    def test_every_case_gets_the_designed_decision(self):
        self.build_all_cases()
        report = ret.scan(self.root, 7, NOW)
        got = self.decisions(report)
        expected = {uid(1): ret.WOULD_DELETE, uid(2): ret.WOULD_DELETE, uid(3): ret.KEEP, uid(4): ret.EXCLUDE,
                    uid(5): ret.EXCLUDE, uid(6): ret.SKIP, uid(7): ret.SKIP, uid(8): ret.SKIP, uid(9): ret.SKIP,
                    uid(10): ret.SKIP, uid(11): ret.WOULD_DELETE, "not-a-job": ret.SKIP, "stray.mp4": ret.SKIP,
                    uid(13): ret.SKIP, uid(14): ret.SKIP}
        self.assertEqual(got, expected)
        s = report["summary"]
        self.assertEqual((s["would_delete"], s["keep"], s["excluded_active"], s["skipped"]), (3, 1, 2, 9))
        self.assertEqual(s["would_free_bytes"], 1000 + len(json.dumps({"status": "ready", "finished_at": OLD}))
                         + len(json.dumps({"status": "failed", "finished_at": OLD, "error": "x"}))
                         + len(json.dumps({"status": "ready", "finished_at": OLD})))

    def test_scan_and_service_dry_run_change_nothing(self):
        self.build_all_cases()
        before = tree(self.base)
        ret.scan(self.root, 7, NOW)
        report = self.service.cleanup(now=NOW, retention_days=7)          # default: dry run
        self.assertTrue(report["dry_run"])
        self.assertEqual(report["summary"]["deleted"], 0)
        self.assertEqual(tree(self.base), before)

    def test_candidate_report_has_paths_timestamps_ages_and_reasons(self):
        make_job(self.root, 1, finished_at=OLD)
        entry = ret.scan(self.root, 7, NOW)["entries"][0]
        self.assertEqual(entry["decision"], ret.WOULD_DELETE)
        self.assertEqual(entry["finished_at"], OLD)
        self.assertEqual(entry["age_days"], 10.583)
        self.assertEqual(entry["expires_at"], "2026-12-08T10:00:00Z")
        self.assertIn("age 10.583 days > 7 days", entry["reason"])
        self.assertEqual({f["name"] for f in entry["files"]}, {"annotated.mp4", "status.json"})
        self.assertTrue(all(Path(f["path"]).parent == self.root.resolve() / uid(1) for f in entry["files"]))

    def test_boundary_exactly_seven_days_is_kept(self):
        make_job(self.root, 1, finished_at="2026-12-05T00:00:00Z")
        self.assertEqual(self.decisions(ret.scan(self.root, 7, NOW))[uid(1)], ret.KEEP)
        make_job(self.root, 2, finished_at="2026-12-04T23:59:59Z")
        self.assertEqual(self.decisions(ret.scan(self.root, 7, NOW))[uid(2)], ret.WOULD_DELETE)

    def test_later_of_finished_at_and_file_time_is_used(self):
        # finished_at 8 days ago, status.json modified 20 h later (within the 1-day tolerance): the later counts
        make_job(self.root, 1, finished_at="2026-12-04T00:00:00Z", mtime="2026-12-04T20:00:00Z")
        entry = ret.scan(self.root, 7, NOW)["entries"][0]
        self.assertEqual(entry["decision"], ret.WOULD_DELETE)
        self.assertEqual(entry["expires_at"], "2026-12-11T20:00:00Z")

    def test_symlink_or_junction_named_like_a_job_is_never_followed(self):
        decoy = self.base / "uploads"
        decoy.mkdir()
        (decoy / "status.json").write_text(json.dumps({"status": "ready", "finished_at": OLD}), encoding="utf-8")
        (decoy / "annotated.mp4").write_bytes(b"original upload stand-in")
        link = self.root / uid(1)
        if sys.platform == "win32":
            import _winapi
            _winapi.CreateJunction(str(decoy), str(link))
        else:
            os.symlink(decoy, link, target_is_directory=True)
        report = self.service.cleanup(dry_run=False, now=NOW, retention_days=7)
        self.assertEqual(self.decisions(report)[uid(1)], ret.SKIP)
        self.assertTrue((decoy / "annotated.mp4").is_file())
        self.assertTrue((decoy / "status.json").is_file())

    @unittest.skipUnless(sys.platform == "win32", "Windows junctions")
    def test_junction_inside_a_job_folder_blocks_the_folder(self):
        evidence = self.base / "evidence"
        evidence.mkdir()
        (evidence / "image.jpg").write_bytes(b"evidence")
        folder = make_job(self.root, 1, finished_at=OLD)
        import _winapi
        _winapi.CreateJunction(str(evidence), str(folder / "annotated.part.mp4"))
        report = self.service.cleanup(dry_run=False, now=NOW, retention_days=7)
        self.assertEqual(self.decisions(report)[uid(1)], ret.SKIP)
        self.assertTrue((evidence / "image.jpg").is_file())
        self.assertTrue((folder / "annotated.mp4").is_file())

    def test_file_symlink_inside_a_job_folder_blocks_the_folder(self):
        outside = self.base / "evidence.jpg"
        outside.write_bytes(b"evidence")
        folder = make_job(self.root, 1, finished_at=OLD)
        try:
            os.symlink(outside, folder / "annotated.part.mp4")
        except (OSError, NotImplementedError):
            self.skipTest("creating file symlinks needs privileges on this system")
        report = self.service.cleanup(dry_run=False, now=NOW, retention_days=7)
        self.assertEqual(self.decisions(report)[uid(1)], ret.SKIP)
        self.assertTrue(outside.is_file())


class RootSafetyTests(RetentionTestCase):
    def test_root_refusals(self):
        uploads = self.base / "uploads"
        uploads.mkdir()
        with self.assertRaises(ret.RetentionConfigError):
            ret.scan(self.base / "missing", 7, NOW)
        with self.assertRaises(ret.RetentionConfigError):
            ret.scan(self.base, 7, NOW, protected=[uploads])             # root contains a protected dir
        with self.assertRaises(ret.RetentionConfigError):
            ret.scan(uploads, 7, NOW, protected=[uploads])               # root is the protected dir
        inner = uploads / "annotated"
        inner.mkdir()
        with self.assertRaises(ret.RetentionConfigError):
            ret.scan(inner, 7, NOW, protected=[uploads])                 # root inside a protected dir
        for days in (0, -1, 7.5, "7"):
            with self.assertRaises(ret.RetentionConfigError):
                ret.scan(self.root, days, NOW)

    def test_junction_root_is_refused(self):
        target = self.base / "real"
        target.mkdir()
        link = self.base / "link_root"
        if sys.platform == "win32":
            import _winapi
            _winapi.CreateJunction(str(target), str(link))
        else:
            os.symlink(target, link, target_is_directory=True)
        with self.assertRaises(ret.RetentionConfigError):
            ret.scan(link, 7, NOW)

    def test_retention_days_setting(self):
        self.assertEqual(ret.retention_days_from_env({}), 7)
        self.assertEqual(ret.retention_days_from_env({ret.RETENTION_ENV: " 14 "}), 14)
        for bad in ("0", "-3", "seven", "7.5"):
            with self.assertRaises(ret.RetentionConfigError):
                ret.retention_days_from_env({ret.RETENTION_ENV: bad})


class DeletionTests(RetentionTestCase):
    """The deleting mode, exercised only on synthetic folders in a temporary directory."""

    def test_only_expired_known_files_are_removed(self):
        make_job(self.root, 1, finished_at=OLD)
        make_job(self.root, 2, status="failed", files=(), finished_at=OLD)
        make_job(self.root, 3, finished_at=FRESH)
        make_job(self.root, 8, files=("annotated.mp4", "notes.txt"), finished_at=OLD)
        report = self.service.cleanup(dry_run=False, now=NOW, retention_days=7)
        self.assertFalse(report["dry_run"])
        self.assertEqual(report["summary"]["deleted"], 2)
        self.assertFalse((self.root / uid(1)).exists())
        self.assertFalse((self.root / uid(2)).exists())
        self.assertTrue((self.root / uid(3) / "annotated.mp4").is_file())
        self.assertTrue((self.root / uid(8) / "notes.txt").is_file())
        self.assertEqual([p.name for p in self.root.iterdir() if p.name.startswith(ret.TRASH_PREFIX)], [])
        self.assertEqual(report["problems"], [])

    def test_job_active_in_memory_is_never_deleted(self):
        # A regeneration of a failed output reserves the job in memory before it rewrites status.json:
        # the old, expired "failed" status is still on disk at that moment.
        make_job(self.root, 1, status="failed", files=(), finished_at=OLD)
        with self.service._lock:
            self.service._active[uid(1)] = {"status": "queued"}
        report = self.service.cleanup(dry_run=False, now=NOW, retention_days=7)
        self.assertEqual(self.decisions(report)[uid(1)], ret.EXCLUDE)
        self.assertTrue((self.root / uid(1) / "status.json").is_file())

    def test_job_becoming_active_after_the_scan_is_rechecked_under_the_lock(self):
        make_job(self.root, 1, finished_at=OLD)
        original = ret.move_to_trash
        calls = []

        def spy(root, entry, now):
            calls.append(entry)
            return original(root, entry, now)

        real_scan = ret.scan

        def scan_then_activate(*a, **k):
            report = real_scan(*a, **k)
            self.service._active[uid(1)] = {"status": "queued"}    # a generation starts right after the scan
            return report

        ret.scan, ret.move_to_trash = scan_then_activate, spy
        try:
            report = self.service.cleanup(dry_run=False, now=NOW, retention_days=7)
        finally:
            ret.scan, ret.move_to_trash = real_scan, original
        entry = next(e for e in report["entries"] if e["entry"] == uid(1))
        self.assertIn("no longer expired", entry["delete_error"])
        self.assertEqual(calls, [])
        self.assertTrue((self.root / uid(1) / "annotated.mp4").is_file())

    @unittest.skipUnless(sys.platform == "win32", "Windows file locking")
    def test_output_open_for_playback_is_skipped_and_kept(self):
        folder = make_job(self.root, 1, finished_at=OLD)
        with open(folder / "annotated.mp4", "rb"):
            report = self.service.cleanup(dry_run=False, now=NOW, retention_days=7)
        entry = next(e for e in report["entries"] if e["entry"] == uid(1))
        self.assertIn("could not move to trash", entry["delete_error"])
        self.assertTrue((folder / "annotated.mp4").is_file())
        # retried on the next run once the file is closed
        report = self.service.cleanup(dry_run=False, now=NOW, retention_days=7)
        self.assertEqual(report["summary"]["deleted"], 1)
        self.assertFalse(folder.exists())

    def test_status_becomes_none_after_deletion(self):
        make_job(self.root, 1, finished_at=OLD, output={"bytes": 1000})
        self.assertEqual(self.service.status(uid(1))["status"], "ready")
        self.service.cleanup(dry_run=False, now=NOW, retention_days=7)
        self.assertEqual(self.service.status(uid(1))["status"], "none")

    def test_leftover_trash_with_unknown_content_is_left_in_place(self):
        trash = self.root / f"{ret.TRASH_PREFIX}{uid(1)}-20261201T000000Z"
        trash.mkdir()
        (trash / "annotated.mp4").write_bytes(b"v")
        (trash / "keep.txt").write_bytes(b"k")
        report = self.service.cleanup(dry_run=False, now=NOW, retention_days=7)
        self.assertFalse((trash / "annotated.mp4").exists())
        self.assertTrue((trash / "keep.txt").is_file())
        self.assertTrue(any("unexpected content" in p for p in report["problems"]))

    def test_concurrent_cleanup_and_generation_reservation_do_not_interleave(self):
        make_job(self.root, 1, finished_at=OLD)
        results = {}
        barrier = threading.Barrier(2)

        def cleanup():
            barrier.wait()
            results["report"] = self.service.cleanup(dry_run=False, now=NOW, retention_days=7)

        def reserve():
            barrier.wait()
            with self.service._lock:
                if (self.root / uid(1)).exists():
                    self.service._active[uid(1)] = {"status": "queued"}
                    results["reserved_existing"] = True

        threads = [threading.Thread(target=cleanup), threading.Thread(target=reserve)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(10)
        folder_exists = (self.root / uid(1)).exists()
        # Either the reservation came first (folder kept, job excluded) or the deletion came first (folder gone).
        self.assertEqual(folder_exists, bool(results.get("reserved_existing")))


class CommandLineTests(RetentionTestCase):
    def test_cli_is_dry_run_only_and_refuses_bad_roots(self):
        make_job(self.root, 1, finished_at=OLD)
        before = tree(self.base)
        out = self.base / "report.json"
        self.assertEqual(ret.main(["--root", str(self.root), "--now", "2026-12-12T00:00:00Z", "--json", str(out)]), 0)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["summary"]["would_delete"], 1)
        out.unlink()
        self.assertEqual(tree(self.base), before)
        self.assertEqual(ret.main(["--root", str(self.base / "missing")]), 2)
        self.assertEqual(ret.main(["--root", str(self.root), "--days", "0"]), 2)
        self.assertEqual(ret.main(["--root", str(self.root), "--now", "yesterday"]), 2)


class NoAutomaticCleanupTests(unittest.TestCase):
    def test_nothing_in_the_application_calls_the_deleting_mode(self):
        src = Path(__file__).resolve().parents[1] / "src"
        callers = [f"{path.relative_to(src).as_posix()}: {line.strip()}"
                   for path in src.rglob("*.py")
                   for line in path.read_text(encoding="utf-8").splitlines()
                   if ".cleanup(" in line.split("#", 1)[0]]
        self.assertEqual(callers, [], "startup/scheduled cleanup is not approved yet")


if __name__ == "__main__":
    unittest.main()

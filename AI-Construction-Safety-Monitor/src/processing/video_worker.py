"""Uploaded-video validation, safe storage and the background processing worker (P3).

Processing is the existing P0/P1 path, unchanged:
    monitoring.video.process_capture   decode + 2 FPS sampling + per-frame inference and errors
    PPEPipeline.analyze                person detection -> PPE detection -> association
    safety_rules.ppe_rules.evaluate_report   incidents, episode de-duplication, resets on errors/gaps
    safety_rules.incident_grouping.group_incidents   (M10) one incident per track + type per 5 s window
    db.persistence.persist_incidents   evidence images, dedup_key, one transaction per video

It is `process_video.py` followed by `ingest_video.ingest()`, with two differences:
- no annotated output video is written (approved decision D5);
- evidence frames come from SequentialFrames, which decodes the video once, in order, and keeps a
  single frame in memory, instead of ingest_video.read_frames, which keeps every incident frame
  (about 25 MB each at 4K) in memory at once. persist_incidents receives the same frames and
  produces the same incidents, dedup keys and evidence images.
"""
import logging
import os
import re
import shutil
import sys
import threading
import time
import uuid
from pathlib import Path

import cv2

PROJECT = Path(__file__).resolve().parents[2]
if str(PROJECT / "src") not in sys.path:
    sys.path.insert(0, str(PROJECT / "src"))

from db.persistence import persist_incidents, sha256_file  # noqa: E402
from db.video_jobs import (claim_next, complete_job, fail_job, recover_interrupted,  # noqa: E402
                           table_exists, update_progress)
from monitoring.video import process_capture, sample_indices  # noqa: E402
from safety_rules.incident_grouping import group_incidents  # noqa: E402
from safety_rules.ppe_rules import evaluate_report  # noqa: E402

logger = logging.getLogger("safety_monitor.video")

# Approved limits (P3 decisions D2, D7, queue limit).
ALLOWED_EXTENSIONS = (".mp4", ".mov", ".avi", ".mkv")
MAX_VIDEO_BYTES = 200 * 1024 * 1024
MAX_DURATION_SECONDS = 5 * 60
MAX_LONG_SIDE = 4096
SAMPLE_FPS = 2.0
MAX_ACTIVE_JOBS = 5  # queued + processing
MULTIPART_OVERHEAD_BYTES = 64 * 1024  # boundaries, part headers and the camera_label field
COPY_CHUNK_BYTES = 1024 * 1024

UPLOAD_DIR_ENV = "SAFETY_UPLOAD_DIR"
DEFAULT_UPLOAD_DIR = PROJECT / "runs" / "uploads"
WINDOWS_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
                    *(f"LPT{i}" for i in range(1, 10))}


def upload_dir_from_env():
    return Path(os.environ.get(UPLOAD_DIR_ENV, "").strip() or DEFAULT_UPLOAD_DIR)


def max_request_bytes():
    return MAX_VIDEO_BYTES + MULTIPART_OVERHEAD_BYTES


class VideoValidationError(ValueError):
    """A rejected upload: HTTP status, machine code and a message safe to show to the user."""

    def __init__(self, status, code, message):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


class JobsUnavailableError(RuntimeError):
    pass


class JobFailure(Exception):
    """Processing failed; `message` is shown to the user, `values` are stored with the failure."""

    def __init__(self, message, **values):
        super().__init__(message)
        self.message, self.values = message, values


# ---------------------------------------------------------------- upload validation and storage

def safe_filename(filename):
    """(display name, storage name). The storage name has no directories, dots or special characters."""
    base = re.split(r"[\\/]", filename or "")[-1]
    stem, ext = os.path.splitext(base)
    ext = ext.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise VideoValidationError(400, "unsupported_video_type",
                                   f"Unsupported file type. Allowed: {', '.join(ALLOWED_EXTENSIONS)}.")
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", stem).strip("_-")[:100] or "video"
    if stem.upper() in WINDOWS_RESERVED:
        stem = f"_{stem}"
    display = "".join(ch for ch in base if ch.isprintable()).strip()[:255] or f"video{ext}"
    return display, stem + ext


def store_upload(fileobj, upload_dir, stored_name, max_bytes):
    """Copy an uploaded file to <upload_dir>/<new uuid>/<stored_name> in chunks, hashing as it goes.

    Returns (job_id, relative path, absolute path, size, sha256). The job directory is removed if
    the upload is empty or too large.
    """
    import hashlib

    job_id = str(uuid.uuid4())
    root = Path(upload_dir).resolve()
    job_dir = root / job_id
    target = (job_dir / stored_name).resolve()
    if target.parent != job_dir:
        raise VideoValidationError(400, "invalid_filename", "Invalid file name.")
    job_dir.mkdir(parents=True, exist_ok=False)
    digest, size = hashlib.sha256(), 0
    try:
        with open(target, "xb") as out:
            while chunk := fileobj.read(COPY_CHUNK_BYTES):
                size += len(chunk)
                if size > max_bytes:
                    raise VideoValidationError(413, "upload_too_large",
                                               f"The video exceeds the {max_bytes // (1024 * 1024)} MiB upload limit.")
                digest.update(chunk)
                out.write(chunk)
        if size == 0:
            raise VideoValidationError(400, "empty_upload", "The uploaded file is empty.")
    except BaseException:
        remove_job_dir(upload_dir, job_id)
        raise
    return job_id, f"{job_id}/{stored_name}", target, size, digest.hexdigest()


def remove_job_dir(upload_dir, job_id):
    root = Path(upload_dir).resolve()
    job_dir = (root / str(job_id)).resolve()
    if job_dir.parent == root:
        shutil.rmtree(job_dir, ignore_errors=True)


def resolve_stored_path(upload_dir, relative):
    """Absolute path of a stored upload, confined to the upload directory."""
    root = Path(upload_dir).resolve()
    path = (root / relative).resolve()
    if root not in path.parents:
        raise JobFailure("The stored video path is invalid.")
    return path


def probe_video(path):
    """Open the file with OpenCV and decode its first frame; enforce resolution and duration limits."""
    capture = cv2.VideoCapture(str(path))
    try:
        if not capture.isOpened():
            raise VideoValidationError(422, "invalid_video", "The file could not be opened as a video. "
                                       "It may be corrupted or use an unsupported codec.")
        fps = float(capture.get(cv2.CAP_PROP_FPS))
        width, height = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)), int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        count_raw = float(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        if not (fps > 0 and fps < 1000 and width > 0 and height > 0):
            raise VideoValidationError(422, "invalid_video", "The video has an invalid frame rate or frame size.")
        if max(width, height) > MAX_LONG_SIDE:
            raise VideoValidationError(422, "video_resolution_too_large",
                                       f"The video is {width}x{height}; the longest side may be at most "
                                       f"{MAX_LONG_SIDE} pixels.")
        count = int(count_raw) if count_raw == count_raw and count_raw > 0 else 0
        if count <= 0:
            raise VideoValidationError(422, "invalid_video", "The video does not report its length, so the "
                                       f"{MAX_DURATION_SECONDS // 60}-minute limit cannot be checked.")
        duration = count / fps
        if duration > MAX_DURATION_SECONDS + 1e-6:
            raise VideoValidationError(422, "video_too_long",
                                       f"The video is {duration:.1f} s long; the limit is "
                                       f"{MAX_DURATION_SECONDS // 60} minutes.")
        ok, frame = capture.read()
        if not ok or frame is None or frame.ndim != 3 or frame.shape[:2] != (height, width):
            raise VideoValidationError(422, "invalid_video", "The first video frame could not be decoded. "
                                       "The file may be corrupted.")
        return {"fps": fps, "width": width, "height": height, "reported_frames": count,
                "duration_seconds": duration}
    finally:
        capture.release()


def expected_sampled_frames(source_fps, target_fps, reported_frames):
    """Frames process_capture will sample if the container's frame count is right (same selector)."""
    if reported_frames <= 0:
        return None
    selector = sample_indices(source_fps, target_fps)
    return sum(next(selector) for _ in range(reported_frames))


# ---------------------------------------------------------------- bounded-memory evidence frames

class SequentialFrames:
    """Read-only {frame_index: BGR frame} view of a video for persist_incidents.

    Decodes on demand with the same 0-based successive-read indexing as process_capture and
    ingest_video.read_frames, and holds at most one decoded frame. Requests in increasing frame
    order (the order evaluate_report emits incidents) cost a single pass; an earlier frame
    re-opens the video. A frame the decoder cannot reach yields None (stored without an image),
    exactly as read_frames leaves it out.
    """

    def __init__(self, video, expected_size=None):
        self.video = Path(video)
        self.expected_size = expected_size
        self._capture = None
        self._next = 0
        self._current = None
        self.delivered = set()
        self.opens = 0

    def __bool__(self):  # persist_incidents does `frames or {}`
        return True

    def _open(self):
        self.close()
        capture = cv2.VideoCapture(str(self.video))
        if not capture.isOpened():
            capture.release()
            raise ValueError("Cannot open the video to render evidence images")
        self._capture, self._next = capture, 0
        self.opens += 1

    def get(self, index, default=None):
        index = int(index)
        if self._current is not None and self._current[0] == index:
            return self._current[1]
        if self._capture is None or index < self._next:
            self._open()
        self._current = None  # release the previous frame before decoding the next one
        while self._next <= index:
            ok, frame = self._capture.read()
            if not ok:
                return default
            current, self._next = self._next, self._next + 1
            if current == index:
                if self.expected_size and frame.shape[:2] != self.expected_size:
                    raise ValueError("Video frame size differs from the processed video")
                self._current = (index, frame)
                self.delivered.add(index)
                return frame
        return default

    def close(self):
        if self._capture is not None:
            self._capture.release()
        self._capture, self._current = None, None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def persist_video_incidents(database, video, report, camera_label=None):
    """ingest_video.ingest() for an in-memory report, with bounded-memory evidence frames."""
    video = Path(video)
    evaluated = evaluate_report(report)
    grouping = group_incidents(evaluated["incidents"])  # M10: 5 s first-occurrence window per track
    incidents = grouping["incidents"]
    log_grouped(report.get("job_id") or video.parent.name, grouping["grouped"])
    source_info = report.get("source", {})
    size = (source_info["height"], source_info["width"]) if "height" in source_info else None
    source = {"kind": "video", "name": video.name[:255], "uri": str(video.resolve())[:1024],
              "fingerprint": sha256_file(video), "camera_label": camera_label}
    with SequentialFrames(video, size) as frames:
        saved = persist_incidents(database, source, incidents, frames)
    return {"rules_status": evaluated["status"], "incidents_from_rules": len(incidents),
            "candidates_from_rules": len(evaluated["incidents"]), "grouped_candidates": grouping["grouped"],
            "frames_with_evidence_image": len(frames.delivered), **saved}


def log_grouped(label, grouped):
    """One INFO line per grouped (not stored) candidate: later occurrences are logged, not stored."""
    for item in grouped:
        logger.info("Incident grouping %s: track %s %s at frame %s (%.2f s) grouped into first occurrence "
                    "at frame %s (%.2f s), +%.2f s", label, item["dedup_person_id"], item["ppe_type"],
                    item["frame_index"], item["timestamp_seconds"], item["first_frame_index"],
                    item["first_timestamp_seconds"], item["seconds_after_first"])


class _DiscardWriter:
    """process_capture writes annotated frames; no annotated video is kept (decision D5)."""

    def write(self, frame):
        pass


# ---------------------------------------------------------------- worker

class VideoJobWorker:
    """One background thread processing one queued job at a time, oldest first.

    analyze_frame(frame) -> (associations, ppe_detections); the API passes the shared pipeline
    wrapped in its inference lock, so image requests interleave between video frames.
    """

    def __init__(self, database, upload_dir, analyze_frame, prepare=None, describe=None,
                 sample_fps=SAMPLE_FPS, background=True, progress_interval=1.0):
        self.database = database
        self.upload_dir = Path(upload_dir)
        self.analyze_frame = analyze_frame
        self.prepare = prepare
        self.describe = describe
        self.sample_fps = sample_fps
        self.background = background
        self.progress_interval = progress_interval
        self.admission_lock = threading.Lock()  # makes "count active jobs, then create" atomic
        self._init_lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread = None
        self._ready = False

    # -- lifecycle
    def ensure_ready(self):
        """Check the table, recover interrupted jobs and start the thread (once). Never creates tables."""
        with self._init_lock:
            if self._ready:
                return
            if not table_exists(self.database):
                raise JobsUnavailableError("Video processing is not set up for this database: the video_jobs "
                                           "table does not exist (run src/db/manage.py init).")
            with self.database.Session() as session:
                recovered = recover_interrupted(session)
            if recovered:
                logger.warning("Marked %d interrupted video job(s) as failed", recovered)
            self.upload_dir.mkdir(parents=True, exist_ok=True)
            if self.background:
                self._thread = threading.Thread(target=self._loop, name="video-job-worker", daemon=True)
                self._thread.start()
            self._ready = True
        self.notify()

    def notify(self):
        self._wake.set()

    def stop(self, timeout=5.0):
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout)

    def _loop(self):
        while not self._stop.is_set():
            try:
                worked = self.run_once() is not None
            except Exception:
                logger.exception("Video worker could not claim or finish a job")
                worked = False
            if not worked:
                self._wake.wait(timeout=2.0)
                self._wake.clear()

    # -- processing
    def run_once(self):
        """Process the oldest queued job; returns its id, or None when the queue is empty."""
        with self.database.Session() as session:
            job = claim_next(session)
        if job is None:
            return None
        logger.info("Processing video job %s (%s)", job.id, job.original_filename)
        try:
            values = self._process(job)
        except JobFailure as failure:
            self._finish(fail_job, job.id, failure.message, **failure.values)
        except Exception as exc:
            logger.exception("Video job %s failed", job.id)
            self._finish(fail_job, job.id, f"Processing failed unexpectedly ({type(exc).__name__}). "
                                           "Details are in the server log.")
        else:
            self._finish(complete_job, job.id, **values)
        return job.id

    def _finish(self, transition, job_id, *args, **values):
        with self.database.Session() as session:
            if not transition(session, job_id, *args, **values):
                logger.error("Video job %s was not in 'processing' when finishing", job_id)

    def _progress(self, job_id, **values):
        try:
            with self.database.Session() as session:
                update_progress(session, job_id, **values)
        except Exception:
            logger.exception("Could not record progress of video job %s", job_id)

    def _process(self, job):
        video = resolve_stored_path(self.upload_dir, job.stored_path)
        if not video.is_file():
            raise JobFailure("The uploaded video file is missing on the server.")
        if sha256_file(video) != job.fingerprint:
            raise JobFailure("The stored video no longer matches the uploaded file.")
        try:
            probe_video(video)
        except VideoValidationError as exc:
            raise JobFailure(exc.message)
        if self.prepare is not None:
            try:
                self.prepare()
            except Exception:
                logger.exception("Detection models could not be loaded for job %s", job.id)
                raise JobFailure("Detection models are unavailable on the server.")

        report = {"input": str(video.resolve()), "status": "error", "errors": [], "frames": [],
                  "settings": {"target_fps": self.sample_fps,
                               "pipeline": self.describe() if self.describe else None},
                  "timestamp_method": "source frame index / reported FPS; approximate for variable-frame-rate video",
                  "job_id": job.id}
        capture = cv2.VideoCapture(str(video))
        try:
            if not capture.isOpened():
                raise JobFailure("The video could not be opened for processing.")
            fps = float(capture.get(cv2.CAP_PROP_FPS))
            width, height = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)), int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
            count_raw = float(capture.get(cv2.CAP_PROP_FRAME_COUNT))
            count = int(count_raw) if count_raw == count_raw and count_raw > 0 else 0
            report["source"] = {"fps": fps, "width": width, "height": height, "reported_frames": count}
            expected = expected_sampled_frames(fps, self.sample_fps, count)
            self._progress(job.id, expected_frames=expected)

            processed, last_flush = 0, time.monotonic()

            def infer(frame):
                nonlocal processed, last_flush
                try:
                    return self.analyze_frame(frame)
                finally:
                    processed += 1
                    if time.monotonic() - last_flush >= self.progress_interval:
                        last_flush = time.monotonic()
                        self._progress(job.id, processed_frames=processed)

            result = process_capture(capture, _DiscardWriter(), infer, fps, self.sample_fps, count,
                                     (height, width))
        finally:
            capture.release()

        report.update(result)
        if not result["frames"]:
            report["errors"].append({"error": "No valid sampled frames could be processed"})
        successful = any(frame["status"] == "ok" for frame in result["frames"])
        report["status"] = "error" if not successful else ("partial" if report["errors"] else "complete")
        counts = {"processed_frames": len(result["frames"]), "decoded_frames": result["decoded_frames"],
                  "frame_errors": len(report["errors"])}
        self._write_results(video, report)
        if not successful:
            raise JobFailure(f"No sampled frame could be processed ({counts['frame_errors']} frame error(s)).",
                             **counts)
        self._progress(job.id, **counts)

        summary = persist_video_incidents(self.database, video, report, job.camera_label)
        return {**counts, "rules_status": summary["rules_status"],
                "incidents_detected": summary["incidents_from_rules"],
                "incidents_created": len(summary["created_ids"]),
                "incidents_already_recorded": len(summary["duplicate_ids"]),
                "source_id": summary["source_id"]}

    @staticmethod
    def _write_results(video, report):
        """Keep the per-frame results next to the upload, in the process_video.py results.json format."""
        import json

        try:
            (video.parent / "results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        except OSError:
            logger.exception("Could not write results.json for %s", video.parent.name)

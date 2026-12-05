"""Annotated Video (M6, M1): an optional, separate post-processing feature.

It turns a COMPLETED video job into a playable H.264 MP4 with the job's existing detections drawn on it.

Isolation from the existing video processing (Feature A):
- It never runs a model. It only reads the job's stored upload and the `results.json` that the existing
  worker already wrote, and decodes the video once more. This module imports no detector or pipeline.
- It never writes to the database and never touches incidents, evidence images or the upload directory.
  Its own state lives in a status file next to its output, under a separate directory.
- It runs in its own background thread, one video at a time, and only when a user requests it.
  A failure is recorded as this feature's own status; the video job is not affected.

Rendering rules (M1):
- Output at the original frame rate with every decoded frame, scaled down (never up, never stretched)
  to fit 1280x720 (landscape) or 720x1280 (portrait); even dimensions for H.264.
- An analysed frame (a frame in results.json with status "ok") shows its detections: banner ANALYSED.
- Frames after it show the same detections with thinner boxes and banner "HELD from t=...", until the next
  analysed frame, for at most HOLD_LIMIT_INTERVALS sampling intervals.
- A frame whose analysis failed, frames after a failed analysis, frames before the first analysed frame and
  frames beyond the hold limit show NOT ANALYSED and no boxes.
- No audio (M1). Encoder: Windows Media Foundation H.264 through OpenCV (no new dependency).
"""
import json
import logging
import math
import os
import queue
import shutil
import threading
import time
from pathlib import Path

import cv2
import numpy as np

logger = logging.getLogger("safety_monitor.annotated_video")

MAX_LANDSCAPE = (1280, 720)
HOLD_LIMIT_INTERVALS = 2.0          # a result is held for at most 2 sampling intervals (1.0 s at 2 FPS)
DEFAULT_SAMPLE_FPS = 2.0
ESTIMATED_BITS_PER_PIXEL_SECOND = 22.0   # measured Media Foundation rate (~20 Mbit/s at 1280x720, 25 fps)
DISK_MARGIN_BYTES = 512 * 1024 * 1024
OUTPUT_NAME, PART_NAME, STATUS_NAME = "annotated.mp4", "annotated.part.mp4", "status.json"
FOURCC = "avc1"

# Dashboard colours (frontend DetectionView CLASS_COLORS), as BGR.
def _bgr(hex_color):
    h = hex_color.lstrip("#")
    return int(h[4:6], 16), int(h[2:4], 16), int(h[0:2], 16)


CLASS_COLORS = {"Person": _bgr("#2563eb"), "Helmet": _bgr("#15803d"), "Vest": _bgr("#0f766e"),
                "NoHelmet": _bgr("#dc2626"), "NoVest": _bgr("#c2410c")}
NEGATIVE = {"NoHelmet", "NoVest"}
CLASS_LABELS = {"Helmet": "Helmet", "NoHelmet": "No helmet", "Vest": "Vest", "NoVest": "No vest"}
BANNER_COLORS = {"analysed": (61, 128, 21), "held": (0, 140, 230), "not_analysed": (60, 60, 60)}
WHITE, BLACK = (255, 255, 255), (0, 0, 0)


class AnnotationError(Exception):
    """A failure with a message that is safe to show to the user."""


class EncoderUnavailable(AnnotationError):
    pass


# ------------------------------------------------------------------ geometry and results

def output_size(width, height):
    """Largest size that fits 1280x720 (or 720x1280 for portrait) without upscaling or stretching; even sides."""
    if width <= 0 or height <= 0:
        raise AnnotationError("The video has an invalid frame size.")
    box_w, box_h = MAX_LANDSCAPE if width >= height else MAX_LANDSCAPE[::-1]
    scale = min(1.0, box_w / width, box_h / height)
    out_w, out_h = max(2, int(width * scale) // 2 * 2), max(2, int(height * scale) // 2 * 2)
    return out_w, out_h


def _finite_box(box):
    try:
        values = [float(v) for v in box]
    except (TypeError, ValueError):
        return None
    if len(values) != 4 or not all(math.isfinite(v) for v in values) or values[0] >= values[2] or values[1] >= values[3]:
        return None
    return values


def load_results(path):
    """Index of the analysed frames in results.json: {frame_index: entry}, plus the sampling rate."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise AnnotationError("The processing results of this job could not be read.")
    frames = data.get("frames") if isinstance(data, dict) else None
    if not isinstance(frames, list):
        raise AnnotationError("The processing results of this job are invalid.")
    index = {}
    for f in frames:
        if not isinstance(f, dict) or not isinstance(f.get("frame_index"), int):
            continue
        ok = f.get("status") == "ok"
        people = []
        for p in (f.get("people") or []) if ok else []:
            box = _finite_box(p.get("person_box")) if isinstance(p, dict) else None
            if box:
                people.append({"id": p.get("person_id"), "box": box, "confidence": p.get("person_confidence"),
                               "helmet": p.get("helmet_status"), "vest": p.get("vest_status")})
        ppe = []
        for d in (f.get("ppe_detections") or []) if ok else []:
            box = _finite_box(d.get("box")) if isinstance(d, dict) else None
            if box and d.get("class_name") in CLASS_LABELS:
                ppe.append({"class_name": d["class_name"], "box": box, "confidence": d.get("confidence")})
        index[f["frame_index"]] = {"ok": ok, "t": f.get("timestamp_seconds"), "people": people, "ppe": ppe}
    settings = data.get("settings") or {}
    sample_fps = settings.get("target_fps") if isinstance(settings, dict) else None
    if not (isinstance(sample_fps, (int, float)) and sample_fps > 0):
        sample_fps = DEFAULT_SAMPLE_FPS
    return {"frames": index, "sample_fps": float(sample_fps), "source": data.get("source") or {},
            "job_id": data.get("job_id"), "decoded_frames": data.get("decoded_frames")}


def frame_states(frame_count, fps, results):
    """The state of every output frame: ('analysed'|'held'|'not_analysed', source frame index or None, reason)."""
    limit = HOLD_LIMIT_INTERVALS / results["sample_fps"]
    states, last = [], None   # last = index of the most recent analysed frame; None after a failed analysis
    why_not = "no analysed frame yet"
    for i in range(frame_count):
        entry = results["frames"].get(i)
        if entry is not None and entry["ok"]:
            last = i
            states.append(("analysed", i, None))
        elif entry is not None:
            last, why_not = None, "previous analysis failed"
            states.append(("not_analysed", None, "analysis failed"))
        elif last is None:
            states.append(("not_analysed", None, why_not))
        elif (i - last) / fps > limit + 1e-9:
            states.append(("not_analysed", None, "held result too old"))
        else:
            states.append(("held", last, None))
    return states


# ------------------------------------------------------------------ drawing

def _dashed_rect(img, p1, p2, color, thickness, dash):
    x1, y1 = p1
    x2, y2 = p2
    for (ax, ay, bx, by) in ((x1, y1, x2, y1), (x2, y1, x2, y2), (x2, y2, x1, y2), (x1, y2, x1, y1)):
        length = max(abs(bx - ax), abs(by - ay))
        steps = max(1, int(length // (dash * 2)) + 1)
        for k in range(steps):
            s, e = k * 2 * dash, min(length, k * 2 * dash + dash)
            if s >= length:
                break
            fx, fy = (ax + (bx - ax) * s / length, ay + (by - ay) * s / length) if length else (ax, ay)
            tx, ty = (ax + (bx - ax) * e / length, ay + (by - ay) * e / length) if length else (bx, by)
            cv2.line(img, (int(fx), int(fy)), (int(tx), int(ty)), color, thickness, cv2.LINE_AA)


def _label(img, text, x, y, color, scale, thickness, inside=False):
    """A filled label at (x, y): above that point, or just below it with inside=True (or when there is no room)."""
    (tw, th), base = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, thickness)
    pad = max(2, int(th * 0.3))
    h, w = img.shape[:2]
    lx = min(max(0, x), max(0, w - tw - 2 * pad))
    top = y - th - 2 * pad - base
    if inside or top < 0:
        top = y
    top = min(top, max(0, h - th - 2 * pad - base))
    cv2.rectangle(img, (lx, top), (lx + tw + 2 * pad, top + th + 2 * pad + base), color, -1)
    cv2.putText(img, text, (lx + pad, top + pad + th), cv2.FONT_HERSHEY_SIMPLEX, scale, WHITE, thickness, cv2.LINE_AA)


def _pct(value):
    return f"{round(value * 100)}%" if isinstance(value, (int, float)) and math.isfinite(value) else "?"


def draw_frame(frame, state, entry, scale, fps, frame_index, held_from_t=None, reason=None):
    """Draw boxes (analysed/held) and the banner on an already resized BGR frame; returns the frame."""
    h, w = frame.shape[:2]
    font = max(0.4, 0.55 * h / 720)
    text_th = 1 if h < 900 else 2
    box_th = max(2, round(h / 360))
    kind, _, _ = state
    if kind in ("analysed", "held") and entry is not None:
        thickness = box_th if kind == "analysed" else max(1, box_th - 1)
        # PPE first, labelled inside the top of its own box; workers last, labelled above their box, so a
        # worker's label (ID and statuses) is never covered by a PPE label.
        items = [(d["class_name"], d["box"], f"{CLASS_LABELS[d['class_name']]} {_pct(d['confidence'])}") for d in entry["ppe"]]
        items += [("Person", p["box"], f"W{p['id']} H:{p['helmet'] or '?'} V:{p['vest'] or '?'} {_pct(p['confidence'])}")
                  for p in entry["people"]]
        boxes = []
        for cls, box, text in items:
            x1, y1, x2, y2 = (int(round(v * scale)) for v in box)
            color = CLASS_COLORS[cls]
            if cls in NEGATIVE:
                _dashed_rect(frame, (x1, y1), (x2, y2), color, thickness, max(6, box_th * 4))
            else:
                cv2.rectangle(frame, (x1, y1), (x2, y2), color, thickness, cv2.LINE_AA)
            boxes.append((cls, x1, y1, color, text))
        for cls, x1, y1, color, text in boxes:
            _label(frame, text, x1 + (thickness if cls != "Person" else 0), y1 + (thickness if cls != "Person" else 0),
                   color, font * (0.8 if cls != "Person" else 0.9), text_th, inside=cls != "Person")
    t_now = frame_index / fps
    if kind == "analysed":
        banner = f"ANALYSED  t={t_now:.2f}s  frame {frame_index}"
    elif kind == "held":
        banner = f"HELD from t={held_from_t:.2f}s (+{t_now - held_from_t:.2f}s)"
    else:
        banner = f"NOT ANALYSED  t={t_now:.2f}s" + (f"  ({reason})" if reason else "")
    _label(frame, banner, 0, 0, BANNER_COLORS[kind], font, text_th)
    footer = "AI model output - unverified - requires human review | dashed = No helmet / No vest"
    footer_width = cv2.getTextSize(footer, cv2.FONT_HERSHEY_SIMPLEX, font * 0.75, 1)[0][0]
    if footer_width < w:  # skipped on very narrow videos rather than overflowing
        _label(frame, footer, 0, h - 1, (40, 40, 40), font * 0.75, 1)
    return frame


# ------------------------------------------------------------------ rendering

def open_writer(path, fps, size):
    writer = cv2.VideoWriter(str(path), cv2.CAP_MSMF, cv2.VideoWriter_fourcc(*FOURCC), float(fps), size)
    if not writer.isOpened():
        writer.release()
        raise EncoderUnavailable("The H.264 encoder (Windows Media Foundation) is not available on this server.")
    return writer


def render(video, results_path, out_path, progress=None, writer_factory=open_writer):
    """Render the annotated MP4. Returns facts about the output. Raises AnnotationError on any failure."""
    results = load_results(results_path)
    capture = cv2.VideoCapture(str(video))
    if not capture.isOpened():
        raise AnnotationError("The uploaded video could not be opened.")
    writer = None
    counts = {"analysed": 0, "held": 0, "not_analysed": 0, "undecodable": 0}
    try:
        fps = float(capture.get(cv2.CAP_PROP_FPS))
        width, height = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH)), int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
        reported = capture.get(cv2.CAP_PROP_FRAME_COUNT)
        if not (math.isfinite(fps) and 0 < fps < 1000):
            raise AnnotationError("The video has an invalid frame rate.")
        source = results["source"]
        if source.get("width") not in (None, width) or source.get("height") not in (None, height):
            raise AnnotationError("The processing results do not match this video's frame size.")
        out_w, out_h = output_size(width, height)
        scale = out_w / width
        total = results.get("decoded_frames") if isinstance(results.get("decoded_frames"), int) else int(reported or 0)
        states = frame_states(max(total, 0), fps, results)
        writer = writer_factory(out_path, fps, (out_w, out_h))
        index, last_report = 0, 0.0
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            if index < len(states):
                state = states[index]
            else:  # more frames than the processing run decoded: never invent results for them
                state = ("not_analysed", None, "not in processing results")
            if frame is None or frame.ndim != 3 or frame.shape[:2] != (height, width):
                image = np.zeros((out_h, out_w, 3), np.uint8)
                state = ("not_analysed", None, "frame could not be decoded")
                counts["undecodable"] += 1
            else:
                image = cv2.resize(frame, (out_w, out_h), interpolation=cv2.INTER_AREA) if (out_w, out_h) != (width, height) else frame
            entry = results["frames"].get(state[1]) if state[1] is not None else None
            held_from = entry["t"] if entry and isinstance(entry.get("t"), (int, float)) else (state[1] / fps if state[1] is not None else None)
            draw_frame(image, state, entry, scale, fps, index, held_from_t=held_from, reason=state[2])
            writer.write(image)
            counts[state[0]] += 1
            index += 1
            if progress and time.monotonic() - last_report >= 1.0:
                last_report = time.monotonic()
                progress(index, total or None)
        if index == 0:
            raise AnnotationError("No frame of the video could be decoded.")
    finally:
        capture.release()
        if writer is not None:
            writer.release()
    check = cv2.VideoCapture(str(out_path))
    try:
        written = int(check.get(cv2.CAP_PROP_FRAME_COUNT)) if check.isOpened() else 0
    finally:
        check.release()
    if written <= 0 or not Path(out_path).is_file() or Path(out_path).stat().st_size == 0:
        raise AnnotationError("The encoder produced no playable output.")
    return {"width": out_w, "height": out_h, "source_width": width, "source_height": height, "fps": fps,
            "frames": index, "frames_readback": written, "sample_fps": results["sample_fps"],
            "analysed_frames": counts["analysed"], "held_frames": counts["held"],
            "not_analysed_frames": counts["not_analysed"], "undecodable_frames": counts["undecodable"],
            "has_audio": False, "codec": "H.264 (Windows Media Foundation)"}


def estimate_bytes(width, height, fps, seconds):
    return int(ESTIMATED_BITS_PER_PIXEL_SECOND * width * height * (fps / 25.0) * seconds / 8 * 1.25)


# ------------------------------------------------------------------ generation service

def _write_json(path, data, attempts=20):
    """Atomic write. On Windows os.replace fails while another thread has the target open: retry briefly."""
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    for attempt in range(attempts):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.05)


class AnnotationInProgress(Exception):
    pass


class AnnotationService:
    """Requested generations, one at a time in one background thread.

    The state of a generation in progress is kept in memory (and mirrored to <root>/<job id>/status.json at each
    transition); a finished or failed state is read from status.json. A status file left "queued" or "rendering"
    by a stopped server is reported as failed (interrupted).
    """

    ACTIVE = ("queued", "rendering")

    def __init__(self, root, background=True, writer_factory=open_writer):
        self.root = Path(root).resolve()
        self.background = background
        self.writer_factory = writer_factory
        self._lock = threading.Lock()
        self._active = {}          # job id -> current state (dict)
        self._queue = queue.Queue()
        self._thread = None

    def job_dir(self, job_id):
        path = (self.root / str(job_id)).resolve()
        if path.parent != self.root:
            raise AnnotationError("Invalid job id.")
        return path

    def output_path(self, job_id):
        return self.job_dir(job_id) / OUTPUT_NAME

    def _set(self, job_id, state, persist=True):
        with self._lock:
            if job_id in self._active:
                self._active[job_id] = state
        if persist:
            _write_json(self.job_dir(job_id) / STATUS_NAME, state)

    def status(self, job_id):
        job_id = str(job_id)
        with self._lock:
            active = self._active.get(job_id)
        if active is not None:
            return dict(active)
        return self._file_status(job_id)

    def _file_status(self, job_id):
        path = self.job_dir(job_id) / STATUS_NAME
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {"status": "none"}
        except (OSError, ValueError):
            return {"status": "failed", "error": "The annotation status could not be read. Generate it again."}
        if not isinstance(data, dict):
            return {"status": "failed", "error": "The annotation status could not be read. Generate it again."}
        if data.get("status") in self.ACTIVE:
            return {**data, "status": "failed", "error": "Generation was interrupted (the server stopped). Generate it again."}
        if data.get("status") == "ready":
            out = self.output_path(job_id)
            expected = (data.get("output") or {}).get("bytes")
            if not out.is_file() or out.stat().st_size != expected:
                return {**data, "status": "failed", "error": "The annotated video file is missing or incomplete. Generate it again."}
        return data

    def start(self, job_id, video, results_path, expected):
        """Queue a generation. Returns (started, status). Raises AnnotationInProgress while one is active."""
        job_id = str(job_id)
        directory = self.job_dir(job_id)
        with self._lock:
            if job_id in self._active:
                raise AnnotationInProgress()
            self._active[job_id] = {"status": "queued"}   # reserved: a second request now gets 409
        try:
            current = self._file_status(job_id)
            if current.get("status") == "ready":
                with self._lock:
                    self._active.pop(job_id, None)
                return False, current
            directory.mkdir(parents=True, exist_ok=True)
            need = estimate_bytes(*expected["size"], expected["fps"], expected["seconds"])
            free = shutil.disk_usage(directory).free
            if free < need + DISK_MARGIN_BYTES:
                raise AnnotationError(f"Not enough free disk space for the annotated video (about {need // 2**20} MiB needed).")
            (directory / PART_NAME).unlink(missing_ok=True)
            state = {"status": "queued", "requested_at": _now(), "estimated_bytes": need}
            self._set(job_id, state)
        except BaseException:
            with self._lock:
                self._active.pop(job_id, None)
            raise
        self._queue.put((job_id, Path(video), Path(results_path)))
        if self.background:
            self._ensure_thread()
        return True, dict(state)

    def cleanup(self, dry_run=True, retention_days=None, now=None, protected=()):
        """7-day (configurable) retention of this service's outputs (M9). DRY RUN BY DEFAULT: returns the report of
        processing.annotated_retention.scan and logs every candidate. Nothing in the application calls it with
        dry_run=False yet (no startup or scheduled cleanup, no endpoint).

        With dry_run=False each expired folder is re-checked and renamed to a trash folder while the service lock
        is held, so a generation cannot start in it at the same time and active jobs are never touched; then only
        the known files are removed. A folder that cannot be renamed (e.g. a file open for playback) is skipped."""
        from processing import annotated_retention as retention
        days = retention.retention_days_from_env() if retention_days is None else retention_days
        now = now or retention.utc_now()
        with self._lock:
            active = set(self._active)
        report = retention.scan(self.root, days, now, protected, is_active=lambda job_id: job_id in active)
        report["dry_run"] = bool(dry_run)
        if not dry_run:
            from datetime import timedelta
            keep = timedelta(days=days)
            for entry in report["entries"]:
                if entry["decision"] != retention.WOULD_DELETE:
                    continue
                with self._lock:
                    again = retention.evaluate_entry(self.root, self.root / entry["entry"], now, keep,
                                                     is_active=lambda job_id: job_id in self._active)
                    if again["decision"] != retention.WOULD_DELETE:
                        entry["delete_error"] = f"no longer expired: {again['reason']}"
                        continue
                    try:
                        retention.move_to_trash(self.root, entry["entry"], now)
                    except OSError as exc:
                        entry["delete_error"] = f"could not move to trash ({type(exc).__name__}); retried next run"
                        continue
                entry["deleted"] = True
                logger.info("Retention deleted %s (%s bytes): %s", entry["path"], entry.get("bytes"), entry["reason"])
            removed, problems = retention.purge_trash(self.root)
            report["removed_files"], report["problems"] = removed, problems
        report["summary"] = retention.summarize(report["entries"])
        retention.log_report(report)
        return report

    def run_pending(self):
        """Process queued generations in this thread (tests). Returns the number processed."""
        done = 0
        while True:
            try:
                task = self._queue.get_nowait()
            except queue.Empty:
                return done
            self._generate(*task)
            done += 1

    def _ensure_thread(self):
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._loop, name="annotated-video", daemon=True)
                self._thread.start()

    def _loop(self):
        while True:
            task = self._queue.get()
            try:
                self._generate(*task)
            except Exception:  # never let the thread die
                logger.exception("Annotated video thread error")

    def _generate(self, job_id, video, results_path):
        directory = self.job_dir(job_id)
        part, final = directory / PART_NAME, directory / OUTPUT_NAME
        with self._lock:
            base = dict(self._active.get(job_id) or {"status": "queued", "requested_at": _now()})
        started = time.monotonic()
        base.update(status="rendering", started_at=_now(), frames_done=0)
        try:
            self._set(job_id, dict(base))

            def progress(done, total):   # in memory only: polls read it without touching the file
                self._set(job_id, {**base, "frames_done": done, "frames_total": total}, persist=False)

            facts = render(video, results_path, part, progress=progress, writer_factory=self.writer_factory)
            final.unlink(missing_ok=True)
            os.replace(part, final)
            facts["bytes"] = final.stat().st_size
            facts["render_seconds"] = round(time.monotonic() - started, 1)
            outcome = {**base, "status": "ready", "finished_at": _now(), "frames_done": facts["frames"],
                       "frames_total": facts["frames"], "output": facts}
        except AnnotationError as exc:
            outcome = {**base, "status": "failed", "finished_at": _now(), "error": str(exc)}
        except Exception as exc:
            logger.exception("Annotated video for job %s failed", job_id)
            outcome = {**base, "status": "failed", "finished_at": _now(),
                       "error": f"Generation failed unexpectedly ({type(exc).__name__}). Details are in the server log."}
        if outcome["status"] == "failed":
            for leftover in (part, final):
                try:
                    leftover.unlink(missing_ok=True)
                except OSError:
                    logger.warning("Could not remove a temporary annotated video file for job %s", job_id)
        try:
            _write_json(directory / STATUS_NAME, outcome)
        except OSError:
            logger.exception("Could not record the annotated video status of job %s", job_id)
        finally:
            with self._lock:
                self._active.pop(job_id, None)


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

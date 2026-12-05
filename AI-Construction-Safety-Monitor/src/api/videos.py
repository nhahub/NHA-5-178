"""Video upload and processing-job endpoints (P3).

POST /videos                 upload a video (multipart `file`, optional `camera_label`) -> 202 + job
GET  /videos                 recent jobs, newest first
GET  /videos/{job_id}        one job's status and results
POST /videos/{job_id}/retry  re-queue a failed job

The request body size is limited while it is received (UploadSizeLimitMiddleware), before
multipart parsing, including chunked uploads without a Content-Length header.
No authentication, as for the incident endpoints.
"""
import threading
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile

from api.errors import ApiError, error_response
from db.config import get_database
from db.video_jobs import (JobNotFoundError, JobStateError, count_active, create_job, get_job, job_to_dict,
                           list_jobs, retry_job)
from processing import video_worker as vw

router = APIRouter(prefix="/videos", tags=["videos"])
_worker_lock = threading.Lock()


class UploadSizeLimitMiddleware:
    """Reject POST /videos bodies larger than the limit while they are received.

    A declared Content-Length over the limit is refused before any byte is read. Otherwise bytes
    are counted as they arrive and the request fails with 413 as soon as the count passes the limit.
    """

    def __init__(self, app, path="/videos", limit=vw.max_request_bytes, message=None, code="upload_too_large"):
        self.app, self.path, self.limit, self.code = app, path, limit, code
        self.message = message or f"The upload exceeds the {vw.MAX_VIDEO_BYTES // (1024 * 1024)} MiB limit."

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"].rstrip("/") != self.path:
            return await self.app(scope, receive, send)
        limit = self.limit()
        message = self.message
        declared = dict(scope.get("headers") or []).get(b"content-length")
        if declared is not None:
            try:
                too_large = int(declared) > limit
            except ValueError:
                response = error_response(400, "Invalid Content-Length header.", "bad_request")
                return await response(scope, receive, send)
            if too_large:
                response = error_response(413, message, self.code, headers={"Connection": "close"})
                return await response(scope, receive, send)
        received = 0

        async def limited_receive():
            nonlocal received
            event = await receive()
            if event["type"] == "http.request":
                received += len(event.get("body", b""))
                if received > limit:
                    raise ApiError(413, message, self.code)
            return event

        await self.app(scope, limited_receive, send)


def get_video_worker(request: Request, database=Depends(get_database)):
    if database is None:
        raise ApiError(503, "Database is not configured (set SAFETY_DB_URL).", "database_not_configured")
    state = request.app.state
    with _worker_lock:
        worker = getattr(state, "video_worker", None)
        if worker is None or worker.database is not database:
            factory = getattr(state, "video_worker_factory", None)
            if factory is None:
                raise ApiError(503, "Video processing is not available.", "video_jobs_unavailable")
            if worker is not None:
                worker.stop()
            worker = state.video_worker = factory(database)
    try:
        worker.ensure_ready()
    except vw.JobsUnavailableError as exc:
        raise ApiError(503, str(exc), "video_jobs_unavailable")
    return worker


def _queue_full():
    return ApiError(429, f"The processing queue is full ({vw.MAX_ACTIVE_JOBS} videos waiting or in progress). "
                         "Try again when a job has finished.", "queue_full")


def _job_or_404(session, job_id):
    try:
        return get_job(session, str(job_id))
    except JobNotFoundError:
        raise ApiError(404, f"Video job {job_id} not found.", "job_not_found")


@router.post("", status_code=202)
def upload_video(file: UploadFile = File(...),
                 camera_label: str | None = Form(None, max_length=100),
                 worker=Depends(get_video_worker)):
    """Validate and store an uploaded video, then queue it for processing."""
    try:
        display_name, stored_name = vw.safe_filename(file.filename)
    except vw.VideoValidationError as exc:
        raise ApiError(exc.status, exc.message, exc.code)
    camera_label = (camera_label or "").strip() or None
    with worker.database.Session() as session:
        if count_active(session) >= vw.MAX_ACTIVE_JOBS:
            raise _queue_full()
    job_id = None
    try:
        job_id, relative, path, size, sha256 = vw.store_upload(file.file, worker.upload_dir, stored_name,
                                                               vw.MAX_VIDEO_BYTES)
        info = vw.probe_video(path)
        with worker.admission_lock, worker.database.Session() as session:
            if count_active(session) >= vw.MAX_ACTIVE_JOBS:
                raise _queue_full()
            job = create_job(session, id=job_id, original_filename=display_name, stored_path=relative,
                             fingerprint=sha256, size_bytes=size, camera_label=camera_label,
                             sample_fps=worker.sample_fps, video_fps=info["fps"], width=info["width"],
                             height=info["height"], reported_frames=info["reported_frames"],
                             duration_seconds=info["duration_seconds"],
                             expected_frames=vw.expected_sampled_frames(info["fps"], worker.sample_fps,
                                                                        info["reported_frames"]))
            body = job_to_dict(job)
    except vw.VideoValidationError as exc:
        if job_id:
            vw.remove_job_dir(worker.upload_dir, job_id)
        raise ApiError(exc.status, exc.message, exc.code)
    except BaseException:
        if job_id:
            vw.remove_job_dir(worker.upload_dir, job_id)
        raise
    worker.notify()
    return body


@router.get("")
def videos_list(page: int = Query(1, ge=1, le=1_000_000), page_size: int = Query(20, ge=1, le=100),
                worker=Depends(get_video_worker)):
    with worker.database.Session() as session:
        items, total = list_jobs(session, page, page_size)
    return {"items": items, "page": page, "page_size": page_size, "total": total,
            "pages": (total + page_size - 1) // page_size}


@router.get("/{job_id}")
def video_job(job_id: UUID, worker=Depends(get_video_worker)):
    with worker.database.Session() as session:
        return job_to_dict(_job_or_404(session, job_id))


@router.post("/{job_id}/retry", status_code=202)
def video_job_retry(job_id: UUID, worker=Depends(get_video_worker)):
    """Re-queue a failed job. Re-processing cannot duplicate incidents (dedup keys)."""
    with worker.admission_lock, worker.database.Session() as session:
        current = _job_or_404(session, job_id).status
        if current == "failed" and count_active(session) >= vw.MAX_ACTIVE_JOBS:
            raise _queue_full()
        try:
            job = retry_job(session, str(job_id))
        except JobStateError as exc:
            current = exc.current_status
            job = None
        if job is None:
            raise ApiError(409, f"Only failed jobs can be retried; this job is {current}.", "job_not_retryable")
        body = job_to_dict(job)
    worker.notify()
    return body

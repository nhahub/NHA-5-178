"""Annotated Video endpoints (M6, M1): a separate, optional feature on top of completed video jobs.

GET  /videos/{job_id}/annotated            status of this feature for the job (read-only)
POST /videos/{job_id}/annotated            request generation -> 202; 200 if the video is already ready
GET  /videos/{job_id}/annotated/video      the MP4, HTTP Range supported; ?download=1 -> attachment

Disabled by default: set SAFETY_ANNOTATED_VIDEO=1 to enable. Outputs are stored under SAFETY_ANNOTATED_DIR
(default: an `annotated` directory next to the upload directory), never inside the upload or evidence
directories. Nothing here writes to the database, runs a model or changes a job; the existing /videos
endpoints and the processing worker are unchanged. No authentication, as for the other endpoints.
"""
import os
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import FileResponse

from api.errors import ApiError
from api.videos import get_video_worker
from db.config import get_database
from db.models import JOB_COMPLETED
from db.persistence import sha256_file
from db.video_jobs import JobNotFoundError, get_job
from processing import annotated_video as av
from processing import video_worker as vw

ENABLE_ENV = "SAFETY_ANNOTATED_VIDEO"
DIR_ENV = "SAFETY_ANNOTATED_DIR"

router = APIRouter(prefix="/videos", tags=["annotated video"])


def feature_enabled():
    return os.environ.get(ENABLE_ENV, "").strip().lower() in ("1", "true", "yes", "on")


def annotated_root(upload_dir, evidence_dir):
    """The output directory; refused if it is, contains or lies inside the upload or evidence directory."""
    raw = os.environ.get(DIR_ENV, "").strip()
    root = (Path(raw) if raw else Path(upload_dir).parent / "annotated").resolve()
    for other in (Path(upload_dir).resolve(), Path(evidence_dir).resolve() if evidence_dir else None):
        if other is not None and (root == other or other in root.parents or root in other.parents):
            raise ApiError(503, "Annotated video storage is misconfigured (it overlaps the upload or evidence "
                                "directory).", "annotated_storage_invalid")
    return root


def optional_service(request: Request, database=Depends(get_database)):
    """(worker, service) when the feature is enabled, else None. The worker is only used to find jobs."""
    if not feature_enabled():
        return None
    worker = get_video_worker(request, database)
    root = annotated_root(worker.upload_dir, getattr(worker.database, "evidence_dir", None))
    state = request.app.state
    service = getattr(state, "annotation_service", None)
    if service is None or service.root != root:
        service = state.annotation_service = av.AnnotationService(root)
    return worker, service


def require_service(pair=Depends(optional_service)):
    if pair is None:
        raise ApiError(503, f"Annotated video is not enabled on this server (set {ENABLE_ENV}=1).",
                       "annotated_video_disabled")
    return pair


def _job(worker, job_id):
    with worker.database.Session() as session:
        try:
            return get_job(session, str(job_id))
        except JobNotFoundError:
            raise ApiError(404, f"Video job {job_id} not found.", "job_not_found")


def _public(job_id, data):
    """Status for the client; never contains server paths."""
    body = {"job_id": str(job_id), "enabled": True, "status": data.get("status", "none")}
    for key in ("error", "requested_at", "started_at", "finished_at", "frames_done", "frames_total", "output"):
        if data.get(key) is not None:
            body[key] = data[key]
    return body


@router.get("/{job_id}/annotated")
def annotated_status(job_id: UUID, pair=Depends(optional_service)):
    if pair is None:
        return {"job_id": str(job_id), "enabled": False, "status": "disabled"}
    worker, service = pair
    _job(worker, job_id)
    return _public(job_id, service.status(job_id))


@router.post("/{job_id}/annotated", status_code=202)
def annotated_generate(job_id: UUID, response: Response, pair=Depends(require_service)):
    worker, service = pair
    job = _job(worker, job_id)
    if job.status != JOB_COMPLETED:
        raise ApiError(409, "The annotated video can be generated only after processing has completed; "
                            f"this job is {job.status}.", "job_not_completed")
    try:
        video = vw.resolve_stored_path(worker.upload_dir, job.stored_path)
    except vw.JobFailure:
        raise ApiError(409, "The stored video path of this job is invalid.", "source_unavailable")
    results = video.parent / "results.json"
    if not video.is_file():
        raise ApiError(409, "The uploaded video file of this job is missing on the server.", "source_unavailable")
    if not results.is_file():
        raise ApiError(409, "This job has no processing results to draw.", "results_missing")
    if sha256_file(video) != job.fingerprint:
        raise ApiError(409, "The stored video no longer matches the uploaded file.", "source_changed")
    try:
        loaded = av.load_results(results)
    except av.AnnotationError as exc:
        raise ApiError(422, str(exc), "results_invalid")
    if loaded["job_id"] not in (None, job.id):
        raise ApiError(422, "The processing results belong to a different job.", "results_invalid")
    expected = {"size": av.output_size(job.width, job.height), "fps": job.video_fps, "seconds": job.duration_seconds}
    try:
        started, data = service.start(job.id, video, results, expected)
    except av.AnnotationInProgress:
        raise ApiError(409, "The annotated video for this job is already being generated.", "annotation_in_progress")
    except av.AnnotationError as exc:
        raise ApiError(507, str(exc), "insufficient_storage")
    if not started:
        response.status_code = 200  # already ready: nothing is regenerated
    return _public(job_id, data)


@router.get("/{job_id}/annotated/video", response_class=FileResponse)
def annotated_video_file(job_id: UUID, download: bool = Query(False), pair=Depends(require_service)):
    worker, service = pair
    job = _job(worker, job_id)
    if service.status(job_id).get("status") != "ready":
        raise ApiError(404, "The annotated video is not available. Generate it first.", "annotated_video_not_ready")
    try:
        stem = os.path.splitext(vw.safe_filename(job.original_filename)[1])[0]
    except vw.VideoValidationError:
        stem = "video"
    return FileResponse(service.output_path(job_id), media_type="video/mp4", filename=f"{stem}_annotated.mp4",
                        content_disposition_type="attachment" if download else "inline",
                        headers={"Cache-Control": "no-store"})

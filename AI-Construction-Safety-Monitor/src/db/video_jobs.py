"""Video processing jobs: creation, the queued -> processing -> completed/failed lifecycle, and queries.

Every status change is a conditional UPDATE on the current status, so a job can only move along
the allowed transitions even if two threads race:

    queued -> processing -> completed | failed        failed -> queued (explicit retry only)
"""
from sqlalchemy import func, inspect, select, update

from db.models import (JOB_COMPLETED, JOB_FAILED, JOB_PROCESSING, JOB_QUEUED, VideoJob, utcnow)

ACTIVE_STATUSES = (JOB_QUEUED, JOB_PROCESSING)
MAX_ERROR_LENGTH = 1000


class JobNotFoundError(LookupError):
    pass


class JobStateError(RuntimeError):
    def __init__(self, current_status):
        super().__init__(f"Job is {current_status}")
        self.current_status = current_status


def _iso(value):
    return value.isoformat(timespec="seconds") + "Z" if value else None


def table_exists(database):
    return inspect(database.engine).has_table(VideoJob.__tablename__)


def progress_percent(job):
    """Real progress only: None when the expected frame count is unknown; 100 only when completed."""
    if job.status == JOB_COMPLETED:
        return 100
    if not job.expected_frames:
        return None
    return min(99, (100 * job.processed_frames) // job.expected_frames)


def job_to_dict(job):
    return {
        "id": job.id, "status": job.status, "filename": job.original_filename,
        "size_bytes": job.size_bytes, "camera_label": job.camera_label, "fingerprint": job.fingerprint,
        "video": {"fps": job.video_fps, "width": job.width, "height": job.height,
                  "reported_frames": job.reported_frames, "duration_seconds": job.duration_seconds},
        "sample_fps": job.sample_fps,
        "expected_frames": job.expected_frames, "processed_frames": job.processed_frames,
        "progress_percent": progress_percent(job),
        "decoded_frames": job.decoded_frames, "frame_errors": job.frame_errors,
        "rules_status": job.rules_status,
        "incidents_detected": job.incidents_detected, "incidents_created": job.incidents_created,
        "incidents_already_recorded": job.incidents_already_recorded, "source_id": job.source_id,
        "error": job.error_message, "attempts": job.attempts,
        "created_at": _iso(job.created_at), "started_at": _iso(job.started_at),
        "finished_at": _iso(job.finished_at), "updated_at": _iso(job.updated_at),
    }


def count_active(session):
    return session.scalar(select(func.count(VideoJob.id)).where(VideoJob.status.in_(ACTIVE_STATUSES)))


def create_job(session, **fields):
    now = utcnow()
    job = VideoJob(status=JOB_QUEUED, processed_frames=0, frame_errors=0, attempts=0,
                   created_at=now, updated_at=now, **fields)
    session.add(job)
    session.commit()
    return job


def get_job(session, job_id):
    job = session.get(VideoJob, job_id)
    if job is None:
        raise JobNotFoundError(job_id)
    return job


def list_jobs(session, page=1, page_size=20):
    total = session.scalar(select(func.count(VideoJob.id)))
    rows = session.scalars(select(VideoJob).order_by(VideoJob.created_at.desc(), VideoJob.id.desc())
                           .offset((page - 1) * page_size).limit(page_size)).all()
    return [job_to_dict(r) for r in rows], total


def _transition(session, job_id, from_status, **values):
    values.setdefault("updated_at", utcnow())
    result = session.execute(update(VideoJob).where(VideoJob.id == job_id, VideoJob.status == from_status)
                             .values(**values).execution_options(synchronize_session=False))
    session.commit()
    return result.rowcount == 1


def claim_next(session):
    """Move the oldest queued job to processing; None when nothing is queued."""
    while True:
        job_id = session.scalar(select(VideoJob.id).where(VideoJob.status == JOB_QUEUED)
                                .order_by(VideoJob.created_at, VideoJob.id).limit(1))
        if job_id is None:
            return None
        now = utcnow()
        if _transition(session, job_id, JOB_QUEUED, status=JOB_PROCESSING, started_at=now,
                       attempts=VideoJob.attempts + 1, updated_at=now):
            session.expire_all()
            return get_job(session, job_id)


def update_progress(session, job_id, **values):
    return _transition(session, job_id, JOB_PROCESSING, **values)


def complete_job(session, job_id, **values):
    now = utcnow()
    return _transition(session, job_id, JOB_PROCESSING, status=JOB_COMPLETED, finished_at=now,
                       error_message=None, updated_at=now, **values)


def fail_job(session, job_id, message, **values):
    now = utcnow()
    return _transition(session, job_id, JOB_PROCESSING, status=JOB_FAILED, finished_at=now,
                       error_message=str(message)[:MAX_ERROR_LENGTH], updated_at=now, **values)


def retry_job(session, job_id):
    """failed -> queued with progress and results cleared. Other states raise JobStateError."""
    get_job(session, job_id)
    if not _transition(session, job_id, JOB_FAILED, status=JOB_QUEUED, started_at=None, finished_at=None,
                       processed_frames=0, decoded_frames=None, frame_errors=0, rules_status=None,
                       incidents_detected=None, incidents_created=None, incidents_already_recorded=None,
                       error_message=None):
        session.expire_all()
        raise JobStateError(get_job(session, job_id).status)
    session.expire_all()
    return get_job(session, job_id)


def recover_interrupted(session):
    """At startup: a job left in 'processing' by a stopped server is marked failed (retry is safe)."""
    now = utcnow()
    result = session.execute(update(VideoJob).where(VideoJob.status == JOB_PROCESSING).values(
        status=JOB_FAILED, finished_at=now, updated_at=now,
        error_message="The server stopped while this video was being processed. Retry the job.")
        .execution_options(synchronize_session=False))
    session.commit()
    return result.rowcount

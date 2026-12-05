"""Minimal incident schema: sources, incidents (with human review state) and detection evidence.

Evidence images are stored as files; only their relative paths are stored here.
All datetimes are naive UTC.
"""
from datetime import datetime, timezone

from sqlalchemy import (JSON, BigInteger, CheckConstraint, DateTime, Double, ForeignKey, Index, Integer,
                        String, Text)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

REVIEW_UNVERIFIED = "unverified_model_output"
REVIEW_CONFIRMED = "confirmed"
REVIEW_DISMISSED = "dismissed"
REVIEW_STATUSES = (REVIEW_UNVERIFIED, REVIEW_CONFIRMED, REVIEW_DISMISSED)

# safety_rules.ppe_rules emits ppe_type 'helmet'/'vest' with decision 'MISSING'.
INCIDENT_TYPES = {"helmet": "missing_helmet", "vest": "missing_vest"}
SOURCE_KINDS = ("image", "video")


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _in(column, values):
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Base(DeclarativeBase):
    pass


class Source(Base):
    """An analysed image upload or video file, identified by a SHA-256 of its content."""
    __tablename__ = "sources"
    __table_args__ = (CheckConstraint(_in("kind", SOURCE_KINDS), name="ck_sources_kind"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(255))
    uri: Mapped[str] = mapped_column(String(1024))
    fingerprint: Mapped[str] = mapped_column(String(64), unique=True)
    camera_label: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    incidents: Mapped[list["Incident"]] = relationship(back_populates="source")


class Incident(Base):
    """An unverified model-derived PPE incident candidate and its human review state."""
    __tablename__ = "incidents"
    __table_args__ = (
        CheckConstraint(_in("incident_type", INCIDENT_TYPES.values()), name="ck_incidents_type"),
        CheckConstraint(_in("review_status", REVIEW_STATUSES), name="ck_incidents_review_status"),
        Index("ix_incidents_status_detected", "review_status", "detected_at"),
        Index("ix_incidents_type_detected", "incident_type", "detected_at"),
        Index("ix_incidents_detected", "detected_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id"), index=True)
    # sha256(source fingerprint | frame | type | rounded person box): same incident is never stored twice.
    dedup_key: Mapped[str] = mapped_column(String(64), unique=True)
    incident_type: Mapped[str] = mapped_column(String(32))
    decision: Mapped[str] = mapped_column(String(16))
    confidence: Mapped[float] = mapped_column(Double)
    frame_index: Mapped[int] = mapped_column(Integer)
    timestamp_seconds: Mapped[float] = mapped_column(Double)
    person_id: Mapped[int] = mapped_column(Integer)
    dedup_person_id: Mapped[int] = mapped_column(Integer)
    person_box: Mapped[list] = mapped_column(JSON)
    person_confidence: Mapped[float] = mapped_column(Double)
    evidence_image_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    review_status: Mapped[str] = mapped_column(String(32), default=REVIEW_UNVERIFIED)
    reviewed_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    source: Mapped[Source] = relationship(back_populates="incidents")
    evidence: Mapped[list["Evidence"]] = relationship(back_populates="incident", cascade="all, delete-orphan",
                                                      order_by="Evidence.id")


class Evidence(Base):
    """A PPE detection that supports an incident (e.g. the NoVest box)."""
    __tablename__ = "evidence"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id", ondelete="CASCADE"), index=True)
    detection_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    class_name: Mapped[str] = mapped_column(String(32))
    confidence: Mapped[float] = mapped_column(Double)
    box: Mapped[list] = mapped_column(JSON)
    region_overlap: Mapped[float | None] = mapped_column(Double, nullable=True)

    incident: Mapped[Incident] = relationship(back_populates="evidence")


# P3: uploaded-video processing jobs. Additive table; the three tables above are unchanged.
JOB_QUEUED = "queued"
JOB_PROCESSING = "processing"
JOB_COMPLETED = "completed"
JOB_FAILED = "failed"
JOB_STATUSES = (JOB_QUEUED, JOB_PROCESSING, JOB_COMPLETED, JOB_FAILED)


class VideoJob(Base):
    """One uploaded video and the state of its background processing.

    Incidents found by the job are ordinary incidents of `source_id` (set once any are stored).
    Frame counts are real counts; `expected_frames` is derived from the container's frame count.
    """
    __tablename__ = "video_jobs"
    __table_args__ = (
        CheckConstraint(_in("status", JOB_STATUSES), name="ck_video_jobs_status"),
        Index("ix_video_jobs_status_created", "status", "created_at"),
        Index("ix_video_jobs_created", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)  # server-generated UUID
    status: Mapped[str] = mapped_column(String(16), default=JOB_QUEUED)
    original_filename: Mapped[str] = mapped_column(String(255))  # display only, never used as a path
    stored_path: Mapped[str] = mapped_column(String(512))  # relative to the upload directory
    fingerprint: Mapped[str] = mapped_column(String(64), index=True)  # SHA-256 of the uploaded bytes
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    camera_label: Mapped[str | None] = mapped_column(String(100), nullable=True)
    sample_fps: Mapped[float] = mapped_column(Double)
    video_fps: Mapped[float] = mapped_column(Double)
    width: Mapped[int] = mapped_column(Integer)
    height: Mapped[int] = mapped_column(Integer)
    reported_frames: Mapped[int] = mapped_column(Integer)
    duration_seconds: Mapped[float] = mapped_column(Double)
    expected_frames: Mapped[int | None] = mapped_column(Integer, nullable=True)
    processed_frames: Mapped[int] = mapped_column(Integer, default=0)
    decoded_frames: Mapped[int | None] = mapped_column(Integer, nullable=True)
    frame_errors: Mapped[int] = mapped_column(Integer, default=0)
    rules_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    incidents_detected: Mapped[int | None] = mapped_column(Integer, nullable=True)
    incidents_created: Mapped[int | None] = mapped_column(Integer, nullable=True)
    incidents_already_recorded: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("sources.id"), nullable=True, index=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

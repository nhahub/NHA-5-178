"""Incident queries and the human review lifecycle."""
from datetime import datetime, time, timedelta
from pathlib import Path

from sqlalchemy import func, select, update
from sqlalchemy.orm import selectinload

from db.models import (REVIEW_CONFIRMED, REVIEW_DISMISSED, REVIEW_UNVERIFIED, Incident, utcnow)

REVIEW_DECISIONS = {"confirm": REVIEW_CONFIRMED, "dismiss": REVIEW_DISMISSED}


class NotFoundError(LookupError):
    pass


class ConflictError(RuntimeError):
    def __init__(self, current_status):
        super().__init__(f"Incident was already reviewed: {current_status}")
        self.current_status = current_status


def _iso(value):
    return value.isoformat(timespec="seconds") + "Z" if value else None


def incident_summary(incident):
    return {
        "id": incident.id, "incident_type": incident.incident_type, "decision": incident.decision,
        "confidence": incident.confidence, "review_status": incident.review_status,
        "detected_at": _iso(incident.detected_at), "source_id": incident.source_id,
        "frame_index": incident.frame_index, "timestamp_seconds": incident.timestamp_seconds,
        "has_evidence_image": incident.evidence_image_path is not None,
    }


def incident_detail(incident):
    source = incident.source
    return {
        **incident_summary(incident),
        "person_id": incident.person_id, "dedup_person_id": incident.dedup_person_id,
        "person_box": incident.person_box, "person_confidence": incident.person_confidence,
        "evidence_image_path": incident.evidence_image_path,
        "review": {"status": incident.review_status, "reviewed_by": incident.reviewed_by,
                   "reviewed_at": _iso(incident.reviewed_at), "note": incident.review_note},
        "source": {"id": source.id, "kind": source.kind, "name": source.name, "uri": source.uri,
                   "camera_label": source.camera_label, "fingerprint": source.fingerprint},
        "evidence": [{"id": e.id, "detection_id": e.detection_id, "class_name": e.class_name,
                      "confidence": e.confidence, "box": e.box, "region_overlap": e.region_overlap}
                     for e in incident.evidence],
    }


def list_incidents(session, status=None, incident_type=None, date_from=None, date_to=None,
                   source_id=None, page=1, page_size=20):
    """Newest first. date_from/date_to are inclusive UTC calendar dates on detected_at."""
    conditions = []
    if status:
        conditions.append(Incident.review_status == status)
    if incident_type:
        conditions.append(Incident.incident_type == incident_type)
    if date_from:
        conditions.append(Incident.detected_at >= datetime.combine(date_from, time.min))
    if date_to:
        conditions.append(Incident.detected_at < datetime.combine(date_to + timedelta(days=1), time.min))
    if source_id:
        conditions.append(Incident.source_id == source_id)
    total = session.scalar(select(func.count(Incident.id)).where(*conditions))
    rows = session.scalars(select(Incident).where(*conditions)
                           .order_by(Incident.detected_at.desc(), Incident.id.desc())
                           .offset((page - 1) * page_size).limit(page_size)).all()
    return [incident_summary(r) for r in rows], total


def get_incident(session, incident_id):
    row = session.scalar(select(Incident).where(Incident.id == incident_id)
                         .options(selectinload(Incident.evidence), selectinload(Incident.source)))
    if row is None:
        raise NotFoundError(f"Incident {incident_id} not found")
    return row


def review_incident(session, incident_id, decision, reviewer, note=None):
    """Move an unverified incident to confirmed/dismissed exactly once (atomic, race-safe)."""
    status = REVIEW_DECISIONS[decision]
    result = session.execute(
        update(Incident)
        .where(Incident.id == incident_id, Incident.review_status == REVIEW_UNVERIFIED)
        .values(review_status=status, reviewed_by=reviewer, reviewed_at=utcnow(), review_note=note)
        .execution_options(synchronize_session=False))
    if result.rowcount != 1:
        session.rollback()
        current = session.scalar(select(Incident.review_status).where(Incident.id == incident_id))
        if current is None:
            raise NotFoundError(f"Incident {incident_id} not found")
        raise ConflictError(current)
    session.commit()
    session.expire_all()
    return get_incident(session, incident_id)


def evidence_file(evidence_dir, incident):
    """Absolute path of the incident's evidence image, confined to the evidence directory."""
    if not incident.evidence_image_path:
        raise NotFoundError("Incident has no evidence image")
    root = Path(evidence_dir).resolve()
    path = (root / incident.evidence_image_path).resolve()
    if root not in path.parents or not path.is_file():
        raise NotFoundError("Evidence image file is missing")
    return path

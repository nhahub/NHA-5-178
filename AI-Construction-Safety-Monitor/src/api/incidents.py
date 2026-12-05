"""Incident review endpoints: list/filter, details with evidence, evidence image, confirm, dismiss.

Endpoints are synchronous, so FastAPI runs them (and their database I/O) in its worker
thread pool rather than on the event loop. No authentication: `reviewer` is a free-text name.
"""
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi import Path as PathParam
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from api.errors import ApiError
from db.config import get_database
from db.models import INCIDENT_TYPES, REVIEW_STATUSES
from db.repository import (ConflictError, NotFoundError, evidence_file, get_incident, incident_detail,
                           list_incidents, review_incident)

router = APIRouter(prefix="/incidents", tags=["incidents"])

ReviewStatus = Literal[REVIEW_STATUSES]
IncidentType = Literal[tuple(INCIDENT_TYPES.values())]
IncidentId = PathParam(ge=1, le=2_147_483_647)


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reviewer: str = Field(min_length=1, max_length=100, description="Name of the person reviewing")
    note: str | None = Field(default=None, max_length=1000)


def require_database(database=Depends(get_database)):
    if database is None:
        raise ApiError(503, "Database is not configured (set SAFETY_DB_URL).", "database_not_configured")
    return database


@router.get("")
def incidents_list(status: ReviewStatus | None = None,
                   incident_type: IncidentType | None = Query(None, alias="type"),
                   date_from: date | None = Query(None, description="Inclusive UTC date, YYYY-MM-DD"),
                   date_to: date | None = Query(None, description="Inclusive UTC date, YYYY-MM-DD"),
                   source_id: int | None = Query(None, ge=1, le=2_147_483_647),
                   page: int = Query(1, ge=1, le=1_000_000),
                   page_size: int = Query(20, ge=1, le=100),
                   database=Depends(require_database)):
    if date_from and date_to and date_from > date_to:
        raise ApiError(400, "date_from must not be after date_to.", "invalid_date_range")
    with database.Session() as session:
        items, total = list_incidents(session, status, incident_type, date_from, date_to, source_id,
                                      page, page_size)
    return {"items": items, "page": page, "page_size": page_size, "total": total,
            "pages": (total + page_size - 1) // page_size}


@router.get("/{incident_id}")
def incident_get(incident_id: int = IncidentId, database=Depends(require_database)):
    with database.Session() as session:
        try:
            return incident_detail(get_incident(session, incident_id))
        except NotFoundError:
            raise ApiError(404, f"Incident {incident_id} not found.", "incident_not_found")


@router.get("/{incident_id}/evidence-image", response_class=FileResponse)
def incident_evidence_image(incident_id: int = IncidentId, database=Depends(require_database)):
    with database.Session() as session:
        try:
            path = evidence_file(database.evidence_dir, get_incident(session, incident_id))
        except NotFoundError as exc:
            raise ApiError(404, str(exc) + ".", "evidence_not_found")
    return FileResponse(path, media_type="image/jpeg")


def _review(incident_id, decision, body, database):
    with database.Session() as session:
        try:
            return incident_detail(review_incident(session, incident_id, decision, body.reviewer, body.note))
        except NotFoundError:
            raise ApiError(404, f"Incident {incident_id} not found.", "incident_not_found")
        except ConflictError as exc:
            raise ApiError(409, f"Incident {incident_id} was already reviewed ({exc.current_status}).",
                           "already_reviewed")


@router.post("/{incident_id}/confirm")
def incident_confirm(body: ReviewRequest, incident_id: int = IncidentId, database=Depends(require_database)):
    """A human confirms the model output is a real PPE violation."""
    return _review(incident_id, "confirm", body, database)


@router.post("/{incident_id}/dismiss")
def incident_dismiss(body: ReviewRequest, incident_id: int = IncidentId, database=Depends(require_database)):
    """A human rejects the model output (false positive or not actionable)."""
    return _review(incident_id, "dismiss", body, database)

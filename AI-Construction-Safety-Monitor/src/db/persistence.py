"""Store incidents produced by safety_rules.ppe_rules, with evidence images written as files.

The rules engine decides what an incident is and de-duplicates contiguous episodes across
consecutive frames; this module stores its output unchanged. A deterministic dedup key
(source content + frame + type + person box) makes storing the same analysis twice a no-op.
"""
import hashlib
from pathlib import Path

import cv2
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from db.models import INCIDENT_TYPES, REVIEW_UNVERIFIED, Evidence, Incident, Source, utcnow

MAX_EVIDENCE_SIDE = 1280
JPEG_QUALITY = 90


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path, chunk=1024 * 1024):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while block := handle.read(chunk):
            digest.update(block)
    return digest.hexdigest()


def dedup_key(fingerprint, incident):
    box = ",".join(str(round(float(v))) for v in incident["person_box"])
    raw = f"{fingerprint}|{int(incident['frame_index'])}|{incident['ppe_type']}|{box}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def render_evidence_image(frame, incident):
    """JPEG bytes of the frame with the person box (yellow) and evidence boxes (red)."""
    image = frame.copy()
    x1, y1, x2, y2 = map(int, incident["person_box"])
    thickness = max(2, image.shape[1] // 640)
    cv2.rectangle(image, (x1, y1), (x2, y2), (0, 220, 255), thickness)
    for item in incident.get("evidence", []):
        bx1, by1, bx2, by2 = map(int, item["box"])
        cv2.rectangle(image, (bx1, by1), (bx2, by2), (0, 0, 255), thickness)
        cv2.putText(image, f"{item['class_name']} {item['confidence']:.2f}", (bx1, max(20, by1 - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6 * thickness / 2, (0, 0, 255), thickness)
    scale = MAX_EVIDENCE_SIDE / max(image.shape[:2])
    if scale < 1:
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
    if not ok:
        raise OSError("Could not encode evidence image")
    return encoded.tobytes()


def _validate(incident):
    if incident.get("review_status") != REVIEW_UNVERIFIED:
        raise ValueError("Only unverified model output can be stored as a new incident")
    if incident.get("ppe_type") not in INCIDENT_TYPES or incident.get("decision") != "MISSING":
        raise ValueError(f"Unsupported incident: {incident.get('ppe_type')}/{incident.get('decision')}")


def _store(session, evidence_dir, source, incidents, frames, detected_at, written):
    row = session.scalar(select(Source).where(Source.fingerprint == source["fingerprint"]))
    if row is None:
        row = Source(**source)
        session.add(row)
        session.flush()
    created, duplicates, ordered = [], [], []
    for incident in incidents:
        key = dedup_key(source["fingerprint"], incident)
        existing = session.scalar(select(Incident.id).where(Incident.dedup_key == key))
        if existing is not None:
            duplicates.append(existing)
            ordered.append(existing)
            continue
        image_path = None
        frame = frames.get(incident["frame_index"])
        if frame is not None:
            image_path = f"source_{row.id}/{key[:32]}.jpg"
            target = Path(evidence_dir) / image_path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(render_evidence_image(frame, incident))
            written.append(target)
        item = Incident(
            source=row, dedup_key=key, incident_type=INCIDENT_TYPES[incident["ppe_type"]],
            decision=incident["decision"], confidence=float(incident["confidence"]),
            frame_index=int(incident["frame_index"]), timestamp_seconds=float(incident["timestamp_seconds"]),
            person_id=int(incident["person_id"]), dedup_person_id=int(incident["dedup_person_id"]),
            person_box=[float(v) for v in incident["person_box"]],
            person_confidence=float(incident["person_confidence"]), evidence_image_path=image_path,
            detected_at=detected_at, review_status=REVIEW_UNVERIFIED,
            evidence=[Evidence(detection_id=e.get("detection_id"), class_name=e["class_name"],
                               confidence=float(e["confidence"]), box=[float(v) for v in e["box"]],
                               region_overlap=e.get("region_overlap")) for e in incident["evidence"]])
        session.add(item)
        session.flush()
        created.append(item.id)
        ordered.append(item.id)
    return {"source_id": row.id, "created_ids": created, "duplicate_ids": duplicates, "incident_ids": ordered}


def persist_incidents(database, source, incidents, frames=None, detected_at=None, with_order=False):
    """Store new incidents for one source in a single transaction.

    source: dict(kind, name, uri, fingerprint[, camera_label]).
    frames: {frame_index: BGR image} used to write evidence images; missing frames store no image.
    Returns {"source_id", "created_ids", "duplicate_ids"}. With with_order=True it also returns
    "incident_ids": incident_ids[i] is the stored (new or already recorded) incident of incidents[i].
    """
    for incident in incidents:
        _validate(incident)
    if not incidents:
        # Sources are recorded only for incident traceability.
        empty = {"source_id": None, "created_ids": [], "duplicate_ids": []}
        return {**empty, "incident_ids": []} if with_order else empty
    frames = frames or {}
    detected_at = detected_at or utcnow()
    for attempt in (1, 2):
        written = []
        try:
            with database.Session() as session:
                result = _store(session, database.evidence_dir, source, incidents, frames, detected_at, written)
                session.commit()
            if not with_order:
                result.pop("incident_ids")
            return result
        except IntegrityError:
            # A concurrent request stored the same source/incident first; retry sees it as a duplicate.
            _remove(written)
            if attempt == 2:
                raise
        except BaseException:
            _remove(written)
            raise


def _remove(paths):
    for path in paths:
        try:
            path.unlink()
        except OSError:
            pass

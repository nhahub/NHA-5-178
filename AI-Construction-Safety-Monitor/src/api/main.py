"""FastAPI entry point: single-image analysis through the shared PPE pipeline,
optional incident persistence, and the incident review endpoints.

Experimental decision-support prototype. Incidents are unverified model
outputs and require human review; they are not confirmed violations.
"""
import logging
import os
import sys
import threading
import time
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT / "src"))

from api import errors  # noqa: E402
from api.errors import ApiError  # noqa: E402
from api.image_header import image_size  # noqa: E402
from api.incidents import router as incidents_router  # noqa: E402
from api.videos import UploadSizeLimitMiddleware  # noqa: E402
from api.videos import router as videos_router  # noqa: E402
from api.annotated_videos import router as annotated_router  # noqa: E402
from db.config import get_database  # noqa: E402
from db.persistence import persist_incidents, sha256_bytes  # noqa: E402
from pipeline.debug_trace import build_debug  # noqa: E402
from pipeline.ppe_pipeline import build_pipeline  # noqa: E402
from processing.video_worker import JobsUnavailableError, VideoJobWorker, upload_dir_from_env  # noqa: E402

logger = logging.getLogger("safety_monitor.api")

SUPPORTED_CONTENT_TYPES = ("image/jpeg", "image/png", "image/bmp", "image/webp")
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MiB
MAX_IMAGE_PIXELS = 40_000_000  # decoded size limit (40 megapixels)
IMAGE_MULTIPART_OVERHEAD_BYTES = 64 * 1024
TOO_LARGE_MESSAGE = f"Uploaded image exceeds {MAX_UPLOAD_BYTES // (1024 * 1024)} MiB."


@asynccontextmanager
async def lifespan(app):
    """Resume queued video jobs at startup when a database with the video_jobs table is configured.

    Never creates tables: without video_jobs the video endpoints answer 503 and nothing is written.
    """
    database = get_database()
    if database is not None:
        try:
            worker = app.state.video_worker = build_video_worker(database)
            await run_in_threadpool(worker.ensure_ready)
        except JobsUnavailableError as exc:
            logger.warning("Video processing disabled: %s", exc)
        except Exception:
            logger.exception("Video processing could not start; it will be retried on the next request")
    yield
    worker = getattr(app.state, "video_worker", None)
    if worker is not None:
        worker.stop()


app = FastAPI(
    title="AI Construction Safety Monitor",
    description="Experimental PPE decision-support prototype API. "
                "Incidents are unverified model outputs that require human review.",
    version="0.3.0-prototype",
    lifespan=lifespan,
)
errors.install(app)
app.include_router(incidents_router)
app.include_router(videos_router)
app.include_router(annotated_router)  # M6: optional annotated video, off by default
# Added before CORS so that CORS (outermost) also covers the 413 responses of this guard.
app.add_middleware(UploadSizeLimitMiddleware)
# The same guard for single images: oversized bodies are refused while received, before multipart parsing.
app.add_middleware(UploadSizeLimitMiddleware, path="/predict/image",
                   limit=lambda: MAX_UPLOAD_BYTES + IMAGE_MULTIPART_OVERHEAD_BYTES,
                   message=TOO_LARGE_MESSAGE, code="image_too_large")

# Browser access for the React dashboard. Comma-separated origins in SAFETY_CORS_ORIGINS;
# defaults to the local Vite dev (5173) and preview (4173) servers. Headers only; no API change.
DEFAULT_CORS_ORIGINS = ("http://localhost:5173,http://127.0.0.1:5173,"
                        "http://localhost:4173,http://127.0.0.1:4173")
CORS_ORIGINS = [o.strip() for o in os.environ.get("SAFETY_CORS_ORIGINS", DEFAULT_CORS_ORIGINS).split(",")
                if o.strip()]
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["GET", "POST"],
                   allow_headers=["Content-Type"], allow_credentials=False)

# Ultralytics models are not documented as thread-safe; serialise inference.
_inference_lock = threading.Lock()


@lru_cache(maxsize=1)
def get_pipeline():
    """Load models once; a failed load is not cached and is retried next call."""
    return build_pipeline()


def analyze_image(image, debug=False):
    """Analysis and incidents of one image. With debug=True a third value, the AI Debug View data,
    is returned; it is recorded from the same inference and never changes the first two."""
    pipeline = get_pipeline()
    trace = {} if debug else None
    with _inference_lock:
        analysis = pipeline.analyze(image, trace=trace) if debug else pipeline.analyze(image)
    rules = pipeline.new_rules()
    frame = {
        "status": "ok",
        "timestamp_seconds": 0.0,
        "frame_index": 0,
        "people": analysis["associations"],
    }
    if not debug:
        return analysis, rules.process(frame)
    rules_trace = []
    incidents = rules.process(frame, trace=rules_trace)
    details = build_debug(analysis, incidents, trace, rules_trace, pipeline.settings, pipeline.debug_models())
    return analysis, incidents, details


def timed_analyze_image(image, debug=False):
    """analyze_image plus its wall-clock time in milliseconds (inference, association and rules).

    Returns (analysis, incidents, ms, debug); debug is None unless requested.
    """
    started = time.perf_counter()
    if debug:
        analysis, incidents, details = analyze_image(image, debug=True)
    else:
        (analysis, incidents), details = analyze_image(image), None
    return analysis, incidents, round((time.perf_counter() - started) * 1000, 1), details


def check_header_pixels(content):
    """Refuse an image over the pixel limit from its header, before decoding it.

    An unreadable header only skips this early refusal: the decoded size is checked again.
    """
    size = image_size(content)
    if size is not None and size[0] * size[1] > MAX_IMAGE_PIXELS:
        raise too_many_pixels(*size)


def too_many_pixels(width, height):
    return ApiError(413, f"Image is {width}×{height} pixels; the limit is "
                         f"{MAX_IMAGE_PIXELS // 1_000_000} megapixels.", "image_too_large")


def analyze_video_frame(frame):
    """One video frame through the shared pipeline (as process_video.py does), under the inference lock."""
    pipeline = get_pipeline()
    with _inference_lock:
        analysis = pipeline.analyze(frame)
    return analysis["associations"], analysis["ppe_detections"]


def build_video_worker(database):
    return VideoJobWorker(database, upload_dir_from_env(), analyze_video_frame, prepare=get_pipeline,
                          describe=lambda: get_pipeline().describe())


app.state.video_worker_factory = build_video_worker


@app.get("/")
def home():
    return {
        "message": "AI Construction Safety Monitor API is running",
        "status": "success",
    }


@app.get("/health")
def health_check(database=Depends(get_database)):
    database_state = "not_configured"
    if database is not None:
        try:
            database.ping()
            database_state = "ok"
        except Exception:
            logger.exception("Health check: database is unavailable")
            database_state = "unavailable"
    try:
        get_pipeline()
    except Exception:
        logger.exception("Health check: models could not be loaded")
        return JSONResponse(status_code=503, content={
            "status": "unhealthy", "models_loaded": False, "database": database_state,
            "detail": "Detection models are unavailable on the server."})
    if database_state == "unavailable":
        return JSONResponse(status_code=503, content={
            "status": "unhealthy", "models_loaded": True, "database": database_state,
            "detail": "Database is unavailable."})
    return {"status": "healthy", "models_loaded": True, "database": database_state}


@app.post("/predict/image")
async def predict_image(
        file: UploadFile = File(...),
        persist: bool = Query(False, description="Store incident candidates and evidence images"),
        camera_label: str | None = Query(None, min_length=1, max_length=100),
        debug: bool = Query(False, description="Add the AI Debug View data (raw and rejected detections, "
                                               "association and rule traces) under `debug`; results are identical"),
        database=Depends(get_database)):
    if persist and database is None:
        raise ApiError(503, "Database is not configured (set SAFETY_DB_URL); incidents cannot be saved.",
                       "database_not_configured")
    if file.content_type not in SUPPORTED_CONTENT_TYPES:
        raise ApiError(400, "Please upload a supported image file.", "unsupported_image_type")

    content = await file.read(MAX_UPLOAD_BYTES + 1)

    if not content:
        raise ApiError(400, "Uploaded image is empty.", "empty_image")
    if len(content) > MAX_UPLOAD_BYTES:
        raise ApiError(413, TOO_LARGE_MESSAGE, "image_too_large")

    check_header_pixels(content)  # refused before decoding

    image = cv2.imdecode(np.frombuffer(content, dtype=np.uint8), cv2.IMREAD_COLOR)

    if image is None:
        raise ApiError(400, "Could not decode the uploaded image.", "invalid_image")
    height, width = image.shape[:2]
    if width * height > MAX_IMAGE_PIXELS:
        raise too_many_pixels(width, height)

    try:
        analysis, incidents, processing_ms, details = await run_in_threadpool(timed_analyze_image, image, debug)
    except FileNotFoundError:
        logger.exception("Model file missing during image analysis")
        raise HTTPException(status_code=503, detail="Detection models are unavailable on the server.")
    except Exception:
        logger.exception("Image analysis failed")
        raise HTTPException(status_code=500, detail="Image analysis failed.")

    response = {
        "status": "success",
        "filename": file.filename,
        "person_count": len(analysis["person_detections"]),
        "ppe_detection_count": len(analysis["ppe_detections"]),
        "people": analysis["associations"],
        "ppe_detections": analysis["ppe_detections"],
        "incidents": incidents,
        "note": "Single-image analysis; no persistent person tracking.",
        # Added in P4 (additive): decoded image size (boxes are in these pixel coordinates) and timing.
        "image": {"width": width, "height": height, "size_bytes": len(content),
                  "content_type": file.content_type},
        "processing_ms": processing_ms,
    }
    if details is not None:
        response["debug"] = details  # additive, only with ?debug=true; persistence below is unchanged
    if persist:
        name = (file.filename or "upload")[:255]
        source = {"kind": "image", "name": name, "uri": f"upload:{name}",
                  "fingerprint": sha256_bytes(content), "camera_label": camera_label}
        # Database and evidence-file I/O run in a worker thread, never on the event loop.
        try:
            saved = await run_in_threadpool(persist_incidents, database, source, incidents, {0: image},
                                           with_order=True)
        except SQLAlchemyError:
            raise  # mapped to 503/500 by api.errors
        except Exception:
            logger.exception("Incident persistence failed")
            raise ApiError(500, "Incidents could not be saved.", "persistence_failed")
        response["persistence"] = {
            "source_id": saved["source_id"],
            "created_incident_ids": saved["created_ids"],
            "duplicate_incident_ids": saved["duplicate_ids"],
            # incident_ids[i] is the stored incident (new or already recorded) of incidents[i].
            "incident_ids": saved["incident_ids"],
            "review_status": "unverified_model_output",
        }
    return response

"""Store the PPE incidents of a processed video (process_video.py results.json) in the database.

Incidents come from safety_rules.ppe_rules.evaluate_report, unchanged: contiguous missing-evidence
episodes across consecutive sampled frames yield one incident, and errors/gaps reset continuity.
Then (M10) safety_rules.incident_grouping keeps one incident per track + type per 5 s window,
exactly as the upload worker does. Evidence images are cut from the source video at each incident's frame and saved as files.
Re-running on the same video and results stores nothing new.

    set SAFETY_DB_URL=mysql+pymysql://...
    .venv\\Scripts\\python.exe src/db/ingest_video.py runs/PPE/step5_video/<run>/results.json [--video file.mp4]
"""
import argparse
import json
import sys
from pathlib import Path

import cv2

PROJECT = Path(__file__).resolve().parents[2]
if str(PROJECT / "src") not in sys.path:
    sys.path.insert(0, str(PROJECT / "src"))

from db.config import get_database  # noqa: E402
from db.persistence import persist_incidents, sha256_file  # noqa: E402
from safety_rules.incident_grouping import group_incidents  # noqa: E402
from safety_rules.ppe_rules import evaluate_report  # noqa: E402


def read_frames(video, indices, expected_size=None):
    """Decode sequentially (same indexing as monitoring.video.process_capture) and keep `indices`."""
    wanted, frames = set(indices), {}
    capture = cv2.VideoCapture(str(video))
    if not capture.isOpened():
        raise ValueError(f"Cannot open video: {video}")
    try:
        index = 0
        while wanted - frames.keys() and index <= max(wanted):
            ok, frame = capture.read()
            if not ok:
                break
            if index in wanted:
                if expected_size and frame.shape[:2] != expected_size:
                    raise ValueError("Video frame size differs from the results file; wrong video?")
                frames[index] = frame
            index += 1
    finally:
        capture.release()
    return frames


def ingest(database, results_path, video_path=None, camera_label=None):
    report = json.loads(Path(results_path).read_text(encoding="utf-8"))
    evaluated = evaluate_report(report)
    grouping = group_incidents(evaluated["incidents"])
    incidents = grouping["incidents"]
    video = Path(video_path or report.get("input", ""))
    if not video.is_file():
        raise FileNotFoundError(f"Source video not found: {video} (use --video)")
    source_info = report.get("source", {})
    size = (source_info["height"], source_info["width"]) if "height" in source_info else None
    frames = read_frames(video, {i["frame_index"] for i in incidents}, size) if incidents else {}
    source = {"kind": "video", "name": video.name[:255], "uri": str(video.resolve())[:1024],
              "fingerprint": sha256_file(video), "camera_label": camera_label}
    saved = persist_incidents(database, source, incidents, frames)
    return {"rules_status": evaluated["status"], "incidents_from_rules": len(incidents),
            "candidates_from_rules": len(evaluated["incidents"]), "grouped_candidates": grouping["grouped"],
            "frames_with_evidence_image": len(frames), **saved}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("results", type=Path, help="results.json written by src/detection/process_video.py")
    parser.add_argument("--video", type=Path, help="Source video (default: the 'input' path in results.json)")
    parser.add_argument("--camera-label", help="Optional camera/location label (max 100 characters)")
    args = parser.parse_args(argv)
    if args.camera_label is not None and not 1 <= len(args.camera_label.strip()) <= 100:
        parser.error("--camera-label must be 1-100 characters")
    if not args.results.is_file():
        parser.error(f"Results file does not exist: {args.results}")
    database = get_database()
    if database is None:
        parser.error("SAFETY_DB_URL is not set")
    summary = ingest(database, args.results, args.video,
                     args.camera_label.strip() if args.camera_label else None)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

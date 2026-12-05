"""Offline check of generated annotated videos (read-only).

For each job: decode the annotated MP4 and the original upload side by side and check
- frame count and FPS equal the original; size fits 1280x720 with the source aspect ratio;
- the banner colour of every frame (ANALYSED / HELD / NOT ANALYSED) against results.json: a frame is ANALYSED
  exactly when results.json has an "ok" entry for that frame index (independent of the renderer's own logic);
- alignment: on every analysed frame, each worker's box edge has the worker colour at the scaled box position;
- quality: PSNR of the decoded output against the exact expected frame (source resized + the same overlay),
  i.e. the loss added by the H.264 encode; plus file size and bitrate.
Usage: python -B -I analyze.py <project dir> <job id> [...]
"""
import json
import math
import sys
from pathlib import Path

import cv2
import numpy as np

project = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(project / "src"))
from processing import annotated_video as av  # noqa: E402


def banner_kind(img):
    px = img[3, 3].astype(int)
    best = min(av.BANNER_COLORS.items(), key=lambda kv: np.abs(px - np.array(kv[1])).sum())
    return best[0] if np.abs(px - np.array(best[1])).max() <= 45 else "unknown"


def psnr(a, b):
    mse = np.mean((a.astype(np.float64) - b.astype(np.float64)) ** 2)
    return float("inf") if mse == 0 else 10 * math.log10(255 ** 2 / mse)


out = {}
for job in sys.argv[2:]:
    up = next(p for p in (project / "runs/test_env/uploads" / job).iterdir() if p.suffix.lower() in (".mp4", ".avi", ".mov", ".mkv"))
    results_path = project / "runs/test_env/uploads" / job / "results.json"
    video = project / "runs/test_env/annotated" / job / "annotated.mp4"
    raw = json.loads(results_path.read_text(encoding="utf-8"))
    ok_frames = {f["frame_index"] for f in raw["frames"] if f.get("status") == "ok"}
    results = av.load_results(results_path)
    src, ann = cv2.VideoCapture(str(up)), cv2.VideoCapture(str(video))
    fps_src, fps_out = src.get(cv2.CAP_PROP_FPS), ann.get(cv2.CAP_PROP_FPS)
    sw, sh = int(src.get(3)), int(src.get(4))
    ow, oh = int(ann.get(3)), int(ann.get(4))
    scale = ow / sw
    states = av.frame_states(raw.get("decoded_frames") or int(src.get(7)), fps_src, results)
    n = 0
    banner_mismatch, analysed_mismatch, align_checked, align_fail, psnrs = [], [], 0, [], []
    while True:
        ok1, f_src = src.read()
        ok2, f_out = ann.read()
        if not ok1 or not ok2:
            extra = (ok1, ok2)
            break
        kind = banner_kind(f_out)
        if kind != states[n][0]:
            banner_mismatch.append((n, kind, states[n][0]))
        if (kind == "analysed") != (n in ok_frames):
            analysed_mismatch.append((n, kind, n in ok_frames))
        if n in ok_frames:
            for p in results["frames"][n]["people"]:
                x1, y1, x2, y2 = (int(round(v * scale)) for v in p["box"])
                y = min(oh - 40, max(40, (y1 + y2) // 2))
                strip = f_out[y - 3:y + 4, max(0, x1 - 2):x1 + 3].reshape(-1, 3).astype(int)
                align_checked += 1
                if not (np.abs(strip - np.array(av.CLASS_COLORS["Person"])).max(1) <= 50).any():
                    align_fail.append((n, p["id"]))
        if n % 5 == 0:   # every 5th frame for PSNR
            expected = cv2.resize(f_src, (ow, oh), interpolation=cv2.INTER_AREA)
            entry = results["frames"].get(states[n][1]) if states[n][1] is not None else None
            held = entry["t"] if entry else None
            av.draw_frame(expected, states[n], entry, scale, fps_src, n, held_from_t=held, reason=states[n][2])
            psnrs.append(psnr(expected, f_out))
        n += 1
    size = video.stat().st_size
    duration = n / fps_out
    out[job] = {
        "source": f"{sw}x{sh} @ {fps_src:g} fps", "output": f"{ow}x{oh} @ {fps_out:g} fps",
        "aspect_source": round(sw / sh, 4), "aspect_output": round(ow / oh, 4),
        "frames_compared": n, "stream_ended_together": extra == (False, False),
        "frames_in_results_ok": len(ok_frames),
        "banner_counts": {k: sum(1 for s in states[:n] if s[0] == k) for k in ("analysed", "held", "not_analysed")},
        "banner_mismatches": banner_mismatch[:10], "banner_mismatch_count": len(banner_mismatch),
        "analysed_vs_results_mismatch_count": len(analysed_mismatch),
        "alignment_boxes_checked": align_checked, "alignment_failures": align_fail[:10],
        "psnr_db_mean": round(float(np.mean(psnrs)), 2), "psnr_db_min": round(float(np.min(psnrs)), 2), "psnr_frames": len(psnrs),
        "bytes": size, "mib": round(size / 2 ** 20, 2), "duration_s": round(duration, 3),
        "bitrate_mbit_s": round(size * 8 / duration / 1e6, 2),
        "source_bytes": up.stat().st_size,
    }
    src.release()
    ann.release()
print(json.dumps(out, indent=1))

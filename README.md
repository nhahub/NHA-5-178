# NHA-5-178 — AI Construction Safety Monitor

Team **Skills Dynamix** (Team No. 178, group ALX5_AIS2_S1), Digital Egypt Pioneers Initiative (DEPI), AI & Data Science track.

This repository contains a **prototype decision-support system** for PPE compliance review on construction sites. It detects workers, safety helmets and high-visibility vests in images and recorded videos, and turns likely "missing helmet" and "missing vest" findings into incidents that a safety supervisor confirms or dismisses in a web dashboard.

> The system is a student prototype. It is **not certified, not production-ready, and not a replacement for human safety supervision**. All incidents are unverified model outputs until a person reviews them.

## Highlights

- Image detection and recorded-video processing (2 frames per second), with per-worker helmet and vest status (Present / Missing / Unknown).
- Human review of every incident (confirm or dismiss, once).
- **M10 duplicate grouping:** repeated video incidents of the same tracked worker and violation within 5 seconds are stored once.
- **AI Debug View** for images: raw and rejected detections, association and rule checks, without changing results.
- **Annotated Video** (optional, off by default): the existing detections drawn on a playable MP4.
- **Retention:** a manual, dry-run report only; nothing is deleted automatically.

Not implemented: live camera streams, alerts, restricted zones, risk levels, fall, proximity and crowding rules, and authentication.

## Contents

| Path | Contents |
|---|---|
| [`AI-Construction-Safety-Monitor/`](AI-Construction-Safety-Monitor/README.md) | The application: backend, dashboard, models, tests. Start with its README for setup. |
| `01_Project_Planning_and_Management.pdf` | Stage 1 deliverable |
| `02_Literature_Review.docx` | Stage 2 deliverable |
| `03_Requirements_Gathering.docx` | Stage 3 deliverable |
| `runs/detect/` | Training run of the deployed PPE model |

### Final submission documents

- [Project Overview](AI-Construction-Safety-Monitor/docs/final_submission/Project_Overview.md)
- [Technical Documentation](AI-Construction-Safety-Monitor/docs/final_submission/Technical_Documentation.md)
- [Testing and Results](AI-Construction-Safety-Monitor/docs/final_submission/Testing_and_Results.md)
- [User Manual](AI-Construction-Safety-Monitor/docs/final_submission/User_Manual.md)

## Quick start

Setup and run instructions (database, backend and dashboard) are in the [project README](AI-Construction-Safety-Monitor/README.md#setup-and-running-windows-powershell-from-this-folder).

## Dataset

The project dataset is available on Google Drive:

**[Download Dataset](https://drive.google.com/drive/folders/1QYWoTmy1U7GKh3MS0KlttqeH91CYun_M?usp=drive_link)**

The original public source is the Personal Protective Equipment (PPE) dataset on Mendeley Data: <https://data.mendeley.com/datasets/zkzghjvpn2/6>.

The dataset is only needed for training and evaluation, not for running the application. The training and evaluation scripts expect it inside the application folder, as `AI-Construction-Safety-Monitor/dataset/` (for example, `dataset/processed/PPE/data_balanced.yaml`). The contents of the Google Drive folder were not re-checked for the final submission.

## Key results

| Result | Value |
|---|---|
| Test split, excluding 9 frames shared with another split: mAP50 / mAP50-95 | 0.620 / 0.429 |
| Validation split mAP50 (a different image set; not interchangeable with the test split) | 0.6815 |
| Backend / frontend tests | 228 passed, 1 skipped / 112 passed |

Details and limitations: [Testing and Results](AI-Construction-Safety-Monitor/docs/final_submission/Testing_and_Results.md).

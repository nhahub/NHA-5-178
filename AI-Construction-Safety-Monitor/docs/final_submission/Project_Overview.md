# AI Construction Safety Monitor — Project Overview

**A prototype decision-support system for PPE compliance review on construction sites**

| | |
|---|---|
| Team | Skills Dynamix (Team No. 178) |
| Group | ALX5_AIS2_S1 |
| Programme | Digital Egypt Pioneers Initiative (DEPI), AI & Data Science track |
| Document status | Final submission documentation, December 2026 |

| Role | Team member |
|---|---|
| Team leader | Omar Mohamed Elsayed Khalil |
| Computer vision / AI | Naira Wahed Ahmed Ali |
| Frontend | Noureen Hamdy Mahmoued |
| Backend | Seifelden Mohamed Awad Farfour |

Team details are taken from the team's requirements document (`03_Requirements_Gathering.docx`).

> **Important.** This is a **prototype decision-support system**. It is not certified, it is not production-ready, and it does not replace a human safety supervisor. Every incident the system produces is an *unverified model output* until a person reviews it.

## Contents

1. [Problem statement and motivation](#1-problem-statement-and-motivation)
2. [Objectives](#2-objectives)
3. [Scope and intended users](#3-scope-and-intended-users)
4. [Main features](#4-main-features)
5. [High-level architecture](#5-high-level-architecture)
6. [Technologies](#6-technologies)
7. [Expected workflow](#7-expected-workflow)
8. [Requirements coverage](#8-requirements-coverage)
9. [Limitations](#9-limitations)
10. [Future work](#10-future-work)
11. [Related documents](#11-related-documents)

## 1. Problem statement and motivation

Construction workers are required to wear personal protective equipment (PPE) such as safety helmets and high-visibility vests. Checking this manually across many workers, cameras and hours of footage is slow, and missed observations are easy.

This project explores whether a computer-vision model can **point a safety supervisor to likely PPE violations** in images and recorded videos, so that the supervisor can review the evidence and decide. The system proposes; a person decides.

The team's literature review (`02_Literature_Review.docx`, seven sources) gives the background for the detection approach. It is not reproduced here.

## 2. Objectives

1. Detect workers and four PPE classes (Helmet, NoHelmet, Vest, NoVest) in construction-site images and recorded video files.
2. Link PPE detections to individual workers and decide, conservatively, whether each worker's helmet and vest is Present, Missing or Unknown.
3. Turn confident "missing PPE" findings into **incident candidates** with an evidence image.
4. Store incidents in a database and let a supervisor confirm or dismiss each one in a web dashboard.
5. Be transparent about what the model saw, through the AI Debug View and the optional Annotated Video.
6. Measure and report the model's performance honestly, including its weaknesses.

## 3. Scope and intended users

**Intended user:** a site safety supervisor who reviews PPE incidents. No technical knowledge is needed to use the dashboard (see the [User Manual](User_Manual.md)).

**In scope (implemented):**

- uploaded still images and uploaded, recorded video files;
- two violation types: **missing helmet** and **missing safety vest**;
- a local web dashboard and a local REST API;
- human review of every incident.

**Out of scope (not implemented):**

- live camera streams;
- restricted zones, risk levels, fall detection, proximity and crowding rules;
- alerts or notifications;
- user accounts and authentication;
- identifying people (the system never recognises who a worker is).

## 4. Main features

| Feature | What it does |
|---|---|
| Image detection | Upload one or more photos; the system detects workers and PPE, shows each worker's helmet and vest status, and can save incidents for review. |
| Video upload and processing | Upload a recorded video; a background job samples it at 2 frames per second, runs the same detection and rules, and stores incidents. |
| Incident review | Overview statistics, a filterable incident list and an incident page with the evidence image. A supervisor confirms or dismisses each incident once. |
| Duplicate protection | The same image or video processed again does not create duplicate incidents. |
| Duplicate grouping (M10) | In a video, repeated incidents of the same tracked worker and the same violation within 5 seconds are grouped into one incident. |
| AI Debug View | For images, an optional view showing raw and rejected detections, how PPE was linked to workers, and why each rule did or did not report an incident. It does not change any result. |
| Annotated Video (optional) | For a processed video, renders a playable MP4 with the existing detections drawn on it. Off by default. It runs no new analysis. |
| Annotated Video retention | A dry-run report of old annotated videos. It is run by hand only and deletes nothing. There is no automatic clean-up. |

## 5. High-level architecture

```
  Supervisor's browser
        │
        ▼
  React dashboard (Vite)  ──HTTP/JSON──►  FastAPI backend
                                              │
                    ┌─────────────────────────┼──────────────────────────┐
                    ▼                         ▼                          ▼
         Shared inference pipeline     Video job worker          Annotated Video renderer
         (person + PPE detection,      (2 fps sampling,          (optional; reads existing
          association, PPE rules)       rules, M10 grouping)       results only)
                    │                         │                          │
                    └────────────┬────────────┘                          │
                                 ▼                                       ▼
                 MySQL / MariaDB (sources, incidents,           MP4 files in a separate
                 evidence, video_jobs) + evidence JPEGs         "annotated" folder
```

All inference goes through one shared module, so image analysis and video processing use the same models and settings. See the [Technical Documentation](Technical_Documentation.md) for details.

## 6. Technologies

| Area | Technology |
|---|---|
| Detection models | Ultralytics YOLOv8n: a COCO person detector (`yolov8n.pt`) and a four-class PPE detector trained by the team (`best.pt`) |
| Image and video handling | OpenCV, NumPy |
| Deep-learning runtime | PyTorch (CPU) |
| Backend | Python, FastAPI, Uvicorn, SQLAlchemy, PyMySQL |
| Database | MySQL 8 or MariaDB 10.4+ (development used MariaDB 10.4.32 from XAMPP) |
| Frontend | React 19, Vite |
| Testing | Python `unittest`, Vitest with Testing Library |

**Dataset:** Personal Protective Equipment (PPE) dataset, Mendeley Data (<https://data.mendeley.com/datasets/zkzghjvpn2/6>), 2,286 images in YOLO format with four classes.

## 7. Expected workflow

1. The supervisor uploads site photos (**Image detection**) or a recorded video (**Upload video**).
2. The system detects workers, helmets and vests, and decides for each worker whether each item is Present, Missing or Unknown.
3. A confident "missing" finding becomes an incident with an evidence image, stored as **Needs review**.
4. The supervisor opens **Incidents**, looks at each evidence image and chooses **Confirm violation** or **Dismiss**.
5. If needed, the supervisor uses the **AI debug view** (images) or the optional **Annotated video** (videos) to understand what the model saw.

## 8. Requirements coverage

Status of the functional requirements in the team's requirements document:

| Requirement | Status |
|---|---|
| FR-01 Video input | Implemented for uploaded video files; live camera streams are not implemented |
| FR-02, FR-03, FR-04, FR-08, FR-09, FR-10, FR-11 | Implemented |
| FR-05 Restricted zones | Not implemented |
| FR-06 Risk level | Not implemented |
| FR-07 Incident record | Implemented, without a risk level |
| FR-12 Logging | Partial (some application log messages are not shown by the server console) |
| FR-13 to FR-15 (fall, proximity, crowding) | Not implemented |

## 9. Limitations

- **Model accuracy is limited.** On the held-out test split, mAP50 is 0.620, and the "no vest" class is the weakest (AP50 0.410). The model misses some violations and reports some false ones. See [Testing and Results](Testing_and_Results.md). These figures describe a labelled dataset; they are not a measure of performance on any real site.
- **Linking PPE to workers is approximate.** Head and torso areas are estimated from the person box, not from body pose.
- **Worker tracking in video is simple.** A worker keeps an identity only while they are matched between neighbouring sampled frames. Fast movement, occlusion, people crossing, camera movement or leaving the frame start a new track. Duplicate incidents for the same person can therefore still occur, even with M10 grouping.
- **Unknown never creates an incident.** When the model is not confident, the worker is shown as Unknown, and a real violation may go unreported.
- **CPU only.** About 0.4 s per sampled 4K frame was measured in an earlier demo.
- **No authentication.** The reviewer name is free text. The system is meant for local use only.
- **No live streams, alerts or zone rules.**
- **Annotated Video and retention:** the Annotated Video is optional and off by default. Retention is a manual dry-run report; nothing is deleted automatically.

## 10. Future work

These items are **not implemented**:

- better training data, especially for "no vest"; an evaluated retraining candidate (M6.4, option C) exists but is not deployed;
- stronger worker tracking, to reduce duplicate incidents after track breaks;
- live camera input, alerts and the remaining rules (zones, risk levels, falls, proximity, crowding);
- authentication and role-based review;
- validation on representative footage from real sites.

## 11. Related documents

- [Technical Documentation](Technical_Documentation.md)
- [Testing and Results](Testing_and_Results.md)
- [User Manual](User_Manual.md)
- [Project README](../../README.md)

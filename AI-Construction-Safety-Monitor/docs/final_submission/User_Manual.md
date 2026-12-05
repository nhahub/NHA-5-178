# AI Construction Safety Monitor — User Manual

**For site safety supervisors.** This manual explains how to use the dashboard to check photos and videos for missing helmets and safety vests, and how to review the incidents the system finds.

> **Please read first.** This system is a **prototype decision-support tool**. It is not certified and it does **not** replace your own judgement or site inspections.
>
> - The model makes mistakes. It can miss real violations and report violations that are not real.
> - Every incident is **"Needs review"** until you confirm or dismiss it.
> - A worker shown as **Unknown** never creates an incident, even if they really lack PPE.

## Contents

1. [Before you start](#1-before-you-start)
2. [Starting the system](#2-starting-the-system)
3. [The dashboard at a glance](#3-the-dashboard-at-a-glance)
4. [Checking photos (Image detection)](#4-checking-photos-image-detection)
5. [Reading detections and PPE statuses](#5-reading-detections-and-ppe-statuses)
6. [What "Unknown" means](#6-what-unknown-means)
7. [Checking a video (Upload video)](#7-checking-a-video-upload-video)
8. [Annotated video (optional)](#8-annotated-video-optional)
9. [Reviewing incidents](#9-reviewing-incidents)
10. [The AI debug view](#10-the-ai-debug-view)
11. [Troubleshooting](#11-troubleshooting)

## 1. Before you start

You need:

- a Windows computer on which the system has been installed (see the [Technical Documentation](Technical_Documentation.md#14-installation-and-local-execution));
- the database server running (for example MariaDB from XAMPP);
- a modern web browser;
- photos (JPG, JPEG or PNG) or video files (MP4, MOV, AVI or MKV) from the site.

If someone else installed the system for you, ask them to start it, or follow section 2.

## 2. Starting the system

Three programs run at the same time, each in its own window. Commands are typed in Windows PowerShell inside the project folder.

1. **Database.** Start MySQL/MariaDB, for example with the **Start** button next to MySQL in the XAMPP control panel.
2. **Backend (the analysis server).**
   ```powershell
   $env:SAFETY_DB_URL = "mysql+pymysql://<user>:<password>@127.0.0.1:3306/safety_monitor?charset=utf8mb4"
   .\.venv\Scripts\python.exe -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000
   ```
   To allow annotated videos, also run `$env:SAFETY_ANNOTATED_VIDEO = "1"` before the second line.
3. **Dashboard.**
   ```powershell
   cd frontend
   npm run dev
   ```
4. Open **http://127.0.0.1:5173** in your browser.

Leave all three windows open while you work. To stop, press `Ctrl+C` in the backend and dashboard windows.

## 3. The dashboard at a glance

The left sidebar has four pages:

| Page | Use it to |
|---|---|
| **Overview** | See totals: **Total incidents**, **Awaiting review**, **Confirmed violations**, **Dismissed**; **Violations by type**; **Latest incidents**. |
| **Incidents** | List, filter and open incidents. The number next to it is how many await review. |
| **Image detection** | Check photos. |
| **Upload video** | Check a recorded video. |

The top bar shows the system state:

- **System online** — everything works;
- **Degraded** — usually the database is not reachable;
- **API unreachable** — the backend is not running.

Use **Refresh** to reload. The sidebar footer reminds you: *"Decision-support prototype. Model outputs are unverified until reviewed by a person."*

## 4. Checking photos (Image detection)

1. Open **Image detection**.
2. Click **Browse images or drop them here**, or drag files onto the box. You can select several images at once (up to 20; JPG, JPEG or PNG; up to 10 MiB and 40 megapixels each). Each image shows **Ready**, or **Cannot be analysed** with the reason. Use **Remove** to take one out.
3. Check the options:
   - **Save incidents for review** (on by default). When it is off, images are analysed but nothing is stored.
   - **Camera / location label (optional, saved with incidents)**, for example "Gate 1".
   - **Collect AI debug data** (optional): adds the AI debug view (section 10). Results are identical.
4. Click **Run detection (N)**. Images are analysed one at a time: **Waiting**, **Analysing…**, then **Done** or **Failed**. A failed image has its own **Retry**.
5. Click **View result** to see an image's result. **Clear all** removes all images.

Results stay only while the browser tab is open. **Reloading the page loses them.** Saved incidents stay in the **Incidents** page.

## 5. Reading detections and PPE statuses

In a result, switch between **Original image** and **Detection result**. The result view draws boxes with labels and confidence:

| Label | Meaning |
|---|---|
| Person | a detected worker |
| Helmet / Vest | PPE detected |
| No helmet / No vest | a head or torso detected *without* PPE (dashed box) |

**Violations** lists each incident found:

- **Incident #N** with its status, if saved;
- **already recorded** if the same photo was analysed before;
- **Not saved** if saving was off.

**Open in Incidents page →** shows them in the incident list. If there are none, you see *"No missing helmet or vest detected."*

**Workers and PPE** lists each **Worker N** with a **Helmet** and a **Vest** status:

| Status | Meaning |
|---|---|
| **Present** | the model linked a confident Helmet/Vest detection to this worker |
| **Missing** | the model linked a confident No helmet/No vest detection to this worker; this can create an incident |
| **Unknown** | the model could not decide (section 6) |

The confidence numbers are the model's own scores, not a probability that it is right.

## 6. What "Unknown" means

**Unknown** means *the model was not confident enough to decide*. Common reasons:

- the PPE detection was too weak (below the required confidence);
- the head or torso was hidden, too small, or outside the picture;
- two workers stood so close that a detection could belong to either;
- conflicting detections (for example both Helmet and No helmet).

An Unknown status **never creates an incident**. If many workers are Unknown, check the photo yourself.

## 7. Checking a video (Upload video)

1. Open **Upload video**.
2. Click **Choose a video**, or drop it on the box (MP4, MOV, AVI or MKV; up to 200 MiB and 5 minutes).
3. Optionally fill in **Camera / location label**.
4. Click **Upload and process**. A progress bar shows the upload; **Cancel upload** stops it.
5. The **Video processing job** page opens. It shows the progress:
   - *"Waiting in the queue…"* — videos are processed one at a time, oldest first;
   - *"Detecting workers and PPE in sampled frames…"* — the system checks 2 frames per second of video;
   - *"All frames analysed. Saving incidents and evidence images…"*
6. When it finishes you see **Processing complete**, with **Processed frames**, **Expected frames**, **Frame errors**, **New incidents** and **Already recorded**.
   - **Partially processed** means some frames failed; the others were used.
   - **Processing failed** offers **Retry processing**.
7. **Incidents from this video** lists the incidents found. **Open in Incidents page →** opens them in the normal list.

**About repeated incidents:** if the same worker is missing the same item several times within 5 seconds, the system records only the first time. If the worker is lost and found again (for example after walking behind something), a new incident may be created for the same person. Please dismiss such duplicates during review.

The **Recent video jobs** list on the **Upload video** page shows earlier uploads and their status.

## 8. Annotated video (optional)

On a finished video job page, the **Annotated video** panel (marked *optional*) creates a copy of the video with the detections drawn on it. It runs no new analysis and changes nothing.

- If you see *"Annotated video is not enabled on this server. It is optional and off by default."*, the backend was started without `SAFETY_ANNOTATED_VIDEO=1`.
- Click **Generate annotated video**. The panel shows **Waiting**, then progress, then the video.
- Play it in the page, or click **Download MP4**.
- Frame labels in the video:
  - **ANALYSED** — this frame was checked by the model;
  - **HELD from t=…** — boxes from the last checked frame, kept for up to 1 second;
  - **NOT ANALYSED** — no boxes are shown.
- If it fails (**Generation failed**), click **Generate again**. The job and its incidents are not affected.

Old annotated videos are **not** deleted automatically. An administrator can run a report that lists old annotated videos; that report deletes nothing.

## 9. Reviewing incidents

### Finding incidents

Open **Incidents**. Filters:

- **Review status**: All statuses / **Needs review** / **Confirmed violation** / **Dismissed**;
- **Violation type**: All types / **Missing helmet** / **Missing safety vest**;
- **From (UTC date)** and **To (UTC date)**.

**Clear filters** resets them. The search box searches only the rows on the current page (ID, type, source, camera). Click a row to open the incident.

### The incident page

**Incident #N** shows:

- **Evidence image:** the worker in a yellow box (**Person**) and the missing-PPE detection in a red box (**Missing-PPE detection**). **Full size** opens it larger.
- **Detection:** violation, model confidence, time detected, source (video file or uploaded image), frame and position in the video, the worker, and the **Supporting detections**.

### Confirm or dismiss

In **Human review**:

1. Look carefully at the evidence image.
2. Optionally enter **Reviewer name (optional)** and **Review note (optional)** (up to 1000 characters). Your name is remembered in this browser.
3. Click **Confirm violation** if it is a real PPE violation, or **Dismiss** if it is not (wrong detection, PPE actually worn, not a worker, a duplicate…).
4. Confirm with **Yes, confirm violation** or **Yes, dismiss**, or click **Cancel**.

**A review can only be recorded once.** After saving you see **Review saved** and the review record (reviewer, time, note). If someone else reviewed it first, you see **Already reviewed**.

The reviewer name is not checked against any account; there are no logins.

## 10. The AI debug view

Available for **photos** only, when **Collect AI debug data** was on before **Run detection**. In the result, switch from **Standard view** to **AI debug view**.

It shows *why* the system decided what it did:

- **Show** filters: **Accepted**, **Rejected (below threshold)**, **Person detector**, **PPE detector**, **Association lines**, **Labels**;
- a per-worker selection (or **All workers**);
- a decision trace for each worker: **Raw detection → Threshold → Association → Rules → Final**;
- rule results: **Incident reported**, **No incident** or **Rule not applied**, with an explanation;
- a **Raw detections** table, including detections below the threshold.

For Unknown workers, the debug view may show an estimate marked *"Estimated by the debug view — not a pipeline decision"* or *"Inconclusive — no defensible estimate"*. **These estimates are for explanation only.** They do not change the result and never create incidents.

## 11. Troubleshooting

| Problem | What to do |
|---|---|
| Top bar shows **API unreachable** | The backend window is closed or showed an error. Start it again (section 2). |
| Top bar shows **Degraded** | The database is not running. Start MySQL in XAMPP, then click **Refresh**. |
| An image shows **Cannot be analysed** | Wrong file type, or the file is too large. Use JPG/PNG up to 10 MiB. |
| A video is rejected | Use MP4/MOV/AVI/MKV, at most 200 MiB and 5 minutes. |
| A video upload error with the code `queue_full` | Five videos are already waiting or processing. Wait and try again. |
| A job shows **Processing failed** | Click **Retry processing**. Jobs interrupted by a server restart also show as failed. |
| Image results disappeared | Results are lost when the page is reloaded. Saved incidents are still under **Incidents**. |
| **Already reviewed** | Someone has already reviewed the incident; the page shows their decision. |
| Annotated video not available | Ask the administrator to start the backend with `SAFETY_ANNOTATED_VIDEO=1`. |

---

**Remember:** the system helps you find possible violations faster. The decision is always yours.

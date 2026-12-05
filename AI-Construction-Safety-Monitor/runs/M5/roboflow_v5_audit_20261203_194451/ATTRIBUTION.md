# Attribution record: Roboflow PPE v5

Copied from the archive's own files (`extracted/README.dataset.txt`, `extracted/README.roboflow.txt`, `extracted/data.yaml`), which are kept unmodified in this folder.

| Field | Value |
|---|---|
| Title | PPE (version 5, "2025-10-11 12:39pm") |
| Creator | "Provided by a Roboflow user"; Roboflow workspace `yolo-lcvp8`, project `ppe-i5d8n` (the same project as v9) |
| Source | https://universe.roboflow.com/yolo-lcvp8/ppe-i5d8n (version: https://universe.roboflow.com/yolo-lcvp8/ppe-i5d8n/dataset/5) |
| License | CC BY 4.0 (stated in `README.dataset.txt` and `data.yaml`) |
| Export | roboflow.com, YOLOv8 format, exported May 1, 2026 at 1:33 AM GMT; 9,673 images; preprocessing: auto-orientation (EXIF stripped); no augmentation applied by the export |
| Archive | `dataset/roboflow_ppe_v5/PPE.v5i.yolov8.zip`, SHA256 `029b5b1246f3c84e17f3a28b31e99bb2c6231512815565ba848f6927673be05f` |

**CC BY 4.0 obligations if the dataset is used or redistributed:**
- credit the creator
- link to the source and to the licence (https://creativecommons.org/licenses/by/4.0/)
- state any changes made, for example class remapping, re-splitting or exclusions

**Unverified:**
- The archive doesn't name the individual upstream image sources.
- V5 has the same watermarked news and stock-photo images as v9, plus images v9 doesn't contain:
  - live-camera crowd frames whose on-screen text names a hotel webcam service (`crowd2_*`)
  - drone footage (`DJI_*`)
  - night street photos (`DSC_*`)
  - photos of identifiable members of the public and of officials
- The Roboflow uploader's right to license these images under CC BY 4.0 hasn't been checked. Nor has the consent position for identifiable people.
- This audit hasn't reviewed the project page or any upstream terms.

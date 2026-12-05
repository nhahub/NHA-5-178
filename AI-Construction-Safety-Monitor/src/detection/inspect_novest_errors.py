
from pathlib import Path
from datetime import datetime
from ultralytics import YOLO
import cv2

# Project paths
PROJECT_ROOT = Path(__file__).resolve().parents[2]
MODEL_PATH = PROJECT_ROOT / "best.pt"

DATASET_DIR = PROJECT_ROOT / "dataset" / "processed" / "PPE"
IMAGES_DIR = DATASET_DIR / "valid" / "images"
LABELS_DIR = DATASET_DIR / "valid" / "labels"

# NoVest class ID
NOVEST_CLASS_ID = 2

IMAGE_SIZE = 320
CONFIDENCE = 0.25
IOU_THRESHOLD = 0.50

# Create a new output folder without deleting previous results
OUTPUT_DIR = (
    PROJECT_ROOT
    / "runs"
    / f"novest_error_review_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
)

FN_DIR = OUTPUT_DIR / "false_negatives"
FP_DIR = OUTPUT_DIR / "false_positives"


def calculate_iou(box1, box2):
    x1 = max(box1[0], box2[0])
    y1 = max(box1[1], box2[1])
    x2 = min(box1[2], box2[2])
    y2 = min(box1[3], box2[3])

    intersection = max(0, x2 - x1) * max(0, y2 - y1)

    area1 = max(0, box1[2] - box1[0]) * max(
        0, box1[3] - box1[1]
    )
    area2 = max(0, box2[2] - box2[0]) * max(
        0, box2[3] - box2[1]
    )

    union = area1 + area2 - intersection

    return intersection / union if union > 0 else 0


def read_labels(label_path):
    objects = []

    if not label_path.exists():
        return objects

    with open(label_path, "r", encoding="utf-8") as file:
        for line in file:
            parts = line.split()

            if len(parts) != 5:
                continue

            cls = int(parts[0])
            xc, yc, w, h = map(float, parts[1:])

            objects.append({
                "class": cls,
                "box": [
                    xc - w / 2,
                    yc - h / 2,
                    xc + w / 2,
                    yc + h / 2
                ]
            })

    return objects


def draw_box(image, box, color, label):
    height, width = image.shape[:2]

    x1 = int(box[0] * width)
    y1 = int(box[1] * height)
    x2 = int(box[2] * width)
    y2 = int(box[3] * height)

    cv2.rectangle(image, (x1, y1), (x2, y2), color, 2)

    text_y = max(20, y1 - 7)

    cv2.putText(
        image,
        label,
        (x1, text_y),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.6,
        color,
        2
    )


def main():
    if not MODEL_PATH.exists():
        raise FileNotFoundError(f"Model not found: {MODEL_PATH}")

    if not IMAGES_DIR.exists() or not LABELS_DIR.exists():
        raise FileNotFoundError("Validation images or labels not found.")

    FN_DIR.mkdir(parents=True, exist_ok=True)
    FP_DIR.mkdir(parents=True, exist_ok=True)

    model = YOLO(str(MODEL_PATH))

    total_fn = 0
    total_fp = 0
    reviewed_images = 0

    for image_path in sorted(IMAGES_DIR.iterdir()):
        if image_path.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
            continue

        image = cv2.imread(str(image_path))

        if image is None:
            continue

        ground_truth = read_labels(
            LABELS_DIR / f"{image_path.stem}.txt"
        )

        height, width = image.shape[:2]

        result = model.predict(
            source=image,
            imgsz=IMAGE_SIZE,
            conf=CONFIDENCE,
            device="cpu",
            verbose=False
        )[0]

        predictions = []

        for box in result.boxes:
            cls = int(box.cls[0])

            if cls != NOVEST_CLASS_ID:
                continue

            x1, y1, x2, y2 = box.xyxy[0].tolist()

            predictions.append({
                "box": [
                    x1 / width,
                    y1 / height,
                    x2 / width,
                    y2 / height
                ]
            })

        novest_gt = [
            obj for obj in ground_truth
            if obj["class"] == NOVEST_CLASS_ID
        ]

        candidates = []

        for gi, gt in enumerate(novest_gt):
            for pi, pred in enumerate(predictions):
                overlap = calculate_iou(gt["box"], pred["box"])

                if overlap >= IOU_THRESHOLD:
                    candidates.append((overlap, gi, pi))

        candidates.sort(reverse=True)

        matched_gt = set()
        matched_pred = set()

        for overlap, gi, pi in candidates:
            if gi in matched_gt or pi in matched_pred:
                continue

            matched_gt.add(gi)
            matched_pred.add(pi)

        missed_gt = [
            i for i in range(len(novest_gt))
            if i not in matched_gt
        ]

        false_predictions = [
            i for i in range(len(predictions))
            if i not in matched_pred
        ]

        if not missed_gt and not false_predictions:
            continue

        reviewed_images += 1
        total_fn += len(missed_gt)
        total_fp += len(false_predictions)

        output_image = image.copy()

        # Draw all NoVest ground-truth boxes
        for i, gt in enumerate(novest_gt):
            if i in matched_gt:
                draw_box(
                    output_image, gt["box"],
                    (0, 255, 0), "GT NoVest - Matched"
                )
            else:
                draw_box(
                    output_image, gt["box"],
                    (0, 165, 255), "GT NoVest - MISSED"
                )

        # Draw all NoVest predictions
        for i, pred in enumerate(predictions):
            if i in matched_pred:
                draw_box(
                    output_image, pred["box"],
                    (255, 0, 0), "Pred NoVest - Matched"
                )
            else:
                draw_box(
                    output_image, pred["box"],
                    (0, 0, 255), "Pred NoVest - FALSE"
                )

        cv2.putText(
            output_image,
            f"Image: {image_path.name}",
            (10, 25),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (255, 255, 255),
            2
        )

        if missed_gt:
            cv2.imwrite(
                str(FN_DIR / image_path.name),
                output_image
            )

        if false_predictions:
            cv2.imwrite(
                str(FP_DIR / image_path.name),
                output_image
            )

        print(
            f"{image_path.name}: "
            f"FN={len(missed_gt)}, "
            f"FP={len(false_predictions)}"
        )

    print("\n========== NoVest ERROR REVIEW ==========")
    print(f"Images with errors: {reviewed_images}")
    print(f"False Negatives: {total_fn}")
    print(f"False Positives: {total_fp}")
    print(f"Saved results to: {OUTPUT_DIR}")
    print("\nAnalysis completed!")


if __name__ == "__main__":
    main()

from pathlib import Path
from collections import defaultdict
from ultralytics import YOLO
import cv2

PROJECT_ROOT = Path(__file__).resolve().parents[2]

DATASET_DIR = PROJECT_ROOT / "dataset" / "processed" / "PPE"
IMAGES_DIR = DATASET_DIR / "valid" / "images"
LABELS_DIR = DATASET_DIR / "valid" / "labels"

MODEL_PATH = PROJECT_ROOT / "best_416.pt"
IMAGE_SIZE = 416

# قيم الاختبار الجديدة
CONFIDENCE_VALUES = [0.30, 0.35, 0.40]

IOU_THRESHOLD = 0.50

CLASS_NAMES = {
    0: "Helmet",
    1: "NoHelmet",
    2: "NoVest",
    3: "Vest"
}


def calculate_iou(a, b):
    x1 = max(a[0], b[0])
    y1 = max(a[1], b[1])
    x2 = min(a[2], b[2])
    y2 = min(a[3], b[3])

    intersection = max(0, x2 - x1) * max(0, y2 - y1)

    area_a = max(0, a[2] - a[0]) * max(0, a[3] - a[1])
    area_b = max(0, b[2] - b[0]) * max(0, b[3] - b[1])

    union = area_a + area_b - intersection

    return intersection / union if union else 0


def read_labels(path):
    objects = []

    if not path.exists():
        return objects

    with open(path, encoding="utf-8") as file:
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


def evaluate_model(model, confidence):
    tp = 0
    fp = 0
    fn = 0

    class_stats = defaultdict(
        lambda: {"TP": 0, "FP": 0, "FN": 0}
    )

    image_paths = sorted(
        p for p in IMAGES_DIR.iterdir()
        if p.suffix.lower() in {".jpg", ".jpeg", ".png"}
    )

    for image_path in image_paths:
        ground_truth = read_labels(
            LABELS_DIR / f"{image_path.stem}.txt"
        )

        image = cv2.imread(str(image_path))

        if image is None:
            continue

        height, width = image.shape[:2]

        result = model.predict(
            source=str(image_path),
            imgsz=IMAGE_SIZE,
            conf=confidence,
            device="cpu",
            verbose=False
        )[0]

        predictions = []

        for box in result.boxes:
            x1, y1, x2, y2 = box.xyxy[0].tolist()

            predictions.append({
                "class": int(box.cls[0]),
                "box": [
                    x1 / width,
                    y1 / height,
                    x2 / width,
                    y2 / height
                ]
            })

        candidates = []

        for gi, gt in enumerate(ground_truth):
            for pi, pred in enumerate(predictions):

                if gt["class"] != pred["class"]:
                    continue

                overlap = calculate_iou(
                    gt["box"], pred["box"]
                )

                if overlap >= IOU_THRESHOLD:
                    candidates.append((overlap, gi, pi))

        candidates.sort(reverse=True)

        used_gt = set()
        used_pred = set()

        for overlap, gi, pi in candidates:
            if gi in used_gt or pi in used_pred:
                continue

            used_gt.add(gi)
            used_pred.add(pi)

            tp += 1
            class_stats[ground_truth[gi]["class"]]["TP"] += 1

        for gi, gt in enumerate(ground_truth):
            if gi not in used_gt:
                fn += 1
                class_stats[gt["class"]]["FN"] += 1

        for pi, pred in enumerate(predictions):
            if pi not in used_pred:
                fp += 1
                class_stats[pred["class"]]["FP"] += 1

    precision = tp / (tp + fp) if tp + fp else 0
    recall = tp / (tp + fn) if tp + fn else 0

    return tp, fp, fn, precision, recall, class_stats


def main():
    if not MODEL_PATH.exists():
        raise FileNotFoundError(
            f"Model not found: {MODEL_PATH}"
        )

    if not IMAGES_DIR.exists() or not LABELS_DIR.exists():
        raise FileNotFoundError(
            "Validation images or labels folder not found."
        )

    model = YOLO(str(MODEL_PATH))

    print("\nCONFIDENCE FINE-TUNING - MODEL 416")
    print("=" * 60)

    for confidence in CONFIDENCE_VALUES:
        print(f"\nTesting Confidence: {confidence:.2f}")

        tp, fp, fn, precision, recall, classes = evaluate_model(
            model, confidence
        )

        print(f"TP: {tp}")
        print(f"FP: {fp}")
        print(f"FN: {fn}")
        print(f"Precision: {precision:.4f}")
        print(f"Recall: {recall:.4f}")

        print("\nPer-class results:")

        for cls, name in CLASS_NAMES.items():
            stats = classes[cls]

            p = (
                stats["TP"] / (stats["TP"] + stats["FP"])
                if stats["TP"] + stats["FP"] else 0
            )

            r = (
                stats["TP"] / (stats["TP"] + stats["FN"])
                if stats["TP"] + stats["FN"] else 0
            )

            print(
                f"{name}: "
                f"Precision={p:.4f}, "
                f"Recall={r:.4f}"
            )

    print("\nTesting completed!")


if __name__ == "__main__":
    main()
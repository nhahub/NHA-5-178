from ultralytics import YOLO
from pathlib import Path


def main():
    # 1. Load the best trained model
    project_root = Path(__file__).resolve().parents[2]
    model_path = project_root / "best.pt"

    if not model_path.exists():
        raise FileNotFoundError(f"Model not found: {model_path}")

    model = YOLO(str(model_path))

    # 2. Evaluate on Validation Dataset
    results = model.val(
        data=str(project_root / "dataset/processed/PPE/data_balanced.yaml"),
        split="val",
        imgsz=320,
        batch=4,
        device="cpu",
        workers=0,
        plots=True,
        project=str(project_root / "runs/PPE"),
        name="validation_evaluation",
        exist_ok=True
    )

    # 3. Print Evaluation Results
    print("\n================================")
    print("VALIDATION EVALUATION COMPLETED!")
    print("================================")

    print(f"Precision: {results.box.mp:.4f}")
    print(f"Recall: {results.box.mr:.4f}")
    print(f"mAP50: {results.box.map50:.4f}")
    print(f"mAP50-95: {results.box.map:.4f}")

    print("\nResults saved successfully.")


if __name__ == "__main__":
    main()
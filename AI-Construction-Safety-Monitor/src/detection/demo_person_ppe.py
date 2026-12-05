"""Image-only PPE detection, person association and safety rules (shared pipeline)."""

import argparse
import json
import sys
from pathlib import Path

import cv2

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT / "src"))

from pipeline.ppe_pipeline import PERSON_WEIGHTS, PPE_WEIGHTS, build_pipeline


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)

    parser.add_argument("images", nargs="+", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--person-weights", type=Path, default=PERSON_WEIGHTS)
    parser.add_argument("--ppe-weights", type=Path, default=PPE_WEIGHTS)

    args = parser.parse_args(argv)

    root = (PROJECT / "runs/PPE/step4_person_association").resolve()
    out = args.output.resolve()

    if out == root or root not in out.parents:
        parser.error(
            "Output must be a new subdirectory under "
            "runs/PPE/step4_person_association"
        )

    for path in [args.person_weights, args.ppe_weights, *args.images]:
        if not path.is_file():
            parser.error(f"File does not exist: {path}")

    pipeline = build_pipeline(args.person_weights, args.ppe_weights)
    settings = pipeline.settings

    out.mkdir(parents=True, exist_ok=False)

    # Note: images are fed to one rules instance as consecutive "frames"
    # (existing behaviour, preserved); unrelated images rarely overlap by IoU.
    rules = pipeline.new_rules()

    manifest = {
        "person_weights": str(args.person_weights.resolve()),
        "ppe_weights": str(args.ppe_weights.resolve()),
        "settings": {
            "person_imgsz": settings.person_imgsz,
            "ppe_imgsz": settings.ppe_imgsz,
            "detection_conf": settings.ppe_confidence,
            "association_conf": settings.association_min_confidence,
            "region_overlap": settings.association_min_overlap,
            "ambiguity_margin": settings.association_ambiguity_margin,
            "pipeline": settings.as_dict(),
        },
        "images": [],
        "incidents": []
    }

    for number, path in enumerate(args.images, 1):
        image = cv2.imread(str(path))

        if image is None:
            raise ValueError(f"Cannot read image: {path}")

        analysis = pipeline.analyze(image)
        people = analysis["person_detections"]
        detections = analysis["ppe_detections"]
        associations = analysis["associations"]

        frame = {
            "status": "ok",
            "timestamp_seconds": float(number - 1),
            "frame_index": number - 1,
            "people": associations
        }

        incidents = rules.process(frame)

        manifest["incidents"].extend(incidents)

        visual = image.copy()

        for person in associations:
            x1, y1, x2, y2 = map(int, person["person_box"])

            cv2.rectangle(visual, (x1, y1), (x2, y2), (0, 255, 0), 2)

            label = (
                f"P{person['person_id']} "
                f"H:{person['helmet_status']} "
                f"V:{person['vest_status']}"
            )

            cv2.putText(visual, label, (x1, max(15, y1 - 5)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 0), 1)

        name = f"{number:03d}_{path.stem}.jpg"

        if not cv2.imwrite(str(out / name), visual):
            raise OSError(f"Could not write {name}")

        manifest["images"].append({
            "source": str(path.resolve()),
            "visualization": name,
            "person_detections": people,
            "ppe_detections": detections,
            "associations": associations
        })

    (out / "results.json").write_text(
        json.dumps(manifest, indent=2),
        encoding="utf-8"
    )

    print(f"Processed images: {len(manifest['images'])}")
    print(f"Experimental incidents: {len(manifest['incidents'])}")
    print(f"Results saved to: {out}")


if __name__ == "__main__":
    main()

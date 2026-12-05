"""Shared person/PPE inference pipeline used by the API, image demo and video runner.

This module only centralises model loading, the class map and the inference
settings. Association (monitoring.association) and incident rules
(safety_rules.ppe_rules) are called unchanged with their existing defaults.

Canonical configuration (see README, "Canonical inference configuration"):
- PPE checkpoint: <project>/best.pt (SHA-256 949868ad...3f23, the evaluated
  balanced_30_epochs checkpoint).
- PPE image size 320 and detector confidence 0.25: the only operating point at
  which best.pt has a saved fixed-threshold evaluation
  (runs/PPE/step3_evaluation/review_20261118_01/small_object_fixed_threshold.txt)
  and the setting of the saved video run (runs/PPE/step5_video/sample_01).
- NMS IoU is left at the Ultralytics default (0.7), as in the evaluation.
"""
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
if str(PROJECT / "src") not in sys.path:
    sys.path.insert(0, str(PROJECT / "src"))

from monitoring.association import associate_ppe  # noqa: E402
from person_detection.person_detector import PersonDetector  # noqa: E402
from pipeline.debug_trace import RawCandidateCapture, capturing, raw_candidates  # noqa: E402
from safety_rules.ppe_rules import PPERules  # noqa: E402

PPE_CLASS_NAMES = {0: "Helmet", 1: "NoHelmet", 2: "NoVest", 3: "Vest"}

PERSON_WEIGHTS = PROJECT / "yolov8n.pt"
PPE_WEIGHTS = PROJECT / "best.pt"
PPE_WEIGHTS_SHA256 = "949868ad6938a30ac1b380c25e0ceb6eebb17ece9fbf0a00953b453143503f23"


@dataclass(frozen=True)
class InferenceSettings:
    device: str = "cpu"
    # Person detector (COCO yolov8n person class); unchanged existing values.
    person_imgsz: int = 640
    person_confidence: float = 0.25
    # PPE detector: evaluated operating point of best.pt.
    ppe_imgsz: int = 320
    ppe_confidence: float = 0.25
    # Association: identical to monitoring.association.associate_ppe defaults.
    association_min_confidence: float = 0.5
    association_min_overlap: float = 0.6
    association_ambiguity_margin: float = 0.15
    # Incident rules: identical to safety_rules.ppe_rules.PPERules defaults.
    rules_match_iou: float = 0.5
    rules_min_confidence: float = 0.5

    def as_dict(self):
        return asdict(self)


DEFAULT_SETTINGS = InferenceSettings()


def load_ppe_model(weights):
    """Load a local PPE checkpoint and verify its class map."""
    from ultralytics import YOLO

    weights = Path(weights)
    if not weights.is_file():
        raise FileNotFoundError(f"Local PPE checkpoint not found: {weights}")
    model = YOLO(str(weights.resolve()))
    names = {int(k): v for k, v in model.names.items()}
    if names != PPE_CLASS_NAMES:
        raise ValueError(f"Unexpected PPE class mapping: {names}")
    return model


class PPEPipeline:
    """Person detection -> PPE detection -> conservative association, per image/frame."""

    def __init__(self, person_detector, ppe_model, settings=DEFAULT_SETTINGS,
                 person_weights=None, ppe_weights=None):
        self.person_detector = person_detector
        self.ppe_model = ppe_model
        self.settings = settings
        self.person_weights = Path(person_weights) if person_weights else None
        self.ppe_weights = Path(ppe_weights) if ppe_weights else None

    def detect_ppe(self, image):
        s = self.settings
        result = self.ppe_model.predict(source=image, imgsz=s.ppe_imgsz, conf=s.ppe_confidence,
                                        device=s.device, verbose=False, save=False)[0]
        return [{"class_name": PPE_CLASS_NAMES[int(b.cls[0])], "confidence": float(b.conf[0]),
                 "box": [float(x) for x in b.xyxy[0].tolist()]} for b in result.boxes]

    def analyze(self, image, trace=None):
        """Return person detections, PPE detections and per-person associations.

        trace: optional dict, for the AI Debug View only. When given, the same calls run with
        observation hooks (raw detector candidates of the same forward pass and the association
        trace, see pipeline.debug_trace); the returned analysis is identical with or without it.
        """
        s = self.settings
        person_capture = ppe_capture = None
        if trace is not None:
            person_capture = RawCandidateCapture.attach(getattr(self.person_detector, "model", None))
            ppe_capture = RawCandidateCapture.attach(self.ppe_model)
            trace.update(person_capture=person_capture, ppe_capture=ppe_capture, association=[])
        with capturing(person_capture):
            people = self.person_detector.detect(image)
        with capturing(ppe_capture):
            detections = self.detect_ppe(image)
        if trace is not None:
            # Plain values, read now: the capture objects are reused by the next call.
            models = self.debug_models()
            trace["person_raw"] = raw_candidates(person_capture, models["person_weights"])
            trace["ppe_raw"] = raw_candidates(ppe_capture, models["ppe_weights"])
            del trace["person_capture"], trace["ppe_capture"]
        associations = associate_ppe(people, detections, min_confidence=s.association_min_confidence,
                                     min_overlap=s.association_min_overlap,
                                     ambiguity_margin=s.association_ambiguity_margin,
                                     trace=trace["association"] if trace is not None else None)
        return {"person_detections": people, "ppe_detections": detections,
                "associations": associations}

    def debug_models(self):
        """Model identifiers for the debug view: file names and class map only, never server paths."""
        return {"person_weights": self.person_weights.name if self.person_weights else "person detector",
                "ppe_weights": self.ppe_weights.name if self.ppe_weights else "PPE detector",
                "ppe_classes": dict(PPE_CLASS_NAMES)}

    def new_rules(self):
        """Fresh incident-rule state; incidents stay 'unverified_model_output'."""
        s = self.settings
        return PPERules(match_iou=s.rules_match_iou, min_confidence=s.rules_min_confidence)

    def describe(self):
        return {"person_weights": str(self.person_weights.resolve()) if self.person_weights else None,
                "ppe_weights": str(self.ppe_weights.resolve()) if self.ppe_weights else None,
                "settings": self.settings.as_dict()}


def build_pipeline(person_weights=PERSON_WEIGHTS, ppe_weights=PPE_WEIGHTS, settings=DEFAULT_SETTINGS):
    """Load both local checkpoints with the canonical settings."""
    person_weights, ppe_weights = Path(person_weights), Path(ppe_weights)
    for weights in (person_weights, ppe_weights):
        if not weights.is_file():
            raise FileNotFoundError(f"Local checkpoint not found: {weights}")
    person = PersonDetector(person_weights, confidence=settings.person_confidence,
                            image_size=settings.person_imgsz, device=settings.device)
    ppe = load_ppe_model(ppe_weights)
    return PPEPipeline(person, ppe, settings, person_weights, ppe_weights)

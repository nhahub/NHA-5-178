"""AI Debug View support: observation-only instrumentation of the shared pipeline.

Nothing here changes a detection, association, rule or incident. It records:

1. Raw detector candidates of the SAME forward pass (RawCandidateCapture). The predictor's postprocess is
   wrapped so that, during a debug request only, the raw head output is kept before the production
   postprocess runs unchanged. The kept tensor is then passed through Ultralytics' own NMS with the
   predictor's own settings (IoU, classes, agnostic, max_det) except a lower confidence floor
   (CANDIDATE_FLOOR). Candidates at or below the production threshold are the "rejected" detections;
   the candidates above it are compared with the production result (consistency check).
   There is no second inference pass and the production confidence threshold is never changed.
2. The per-detection association trace and the per-person rule trace (optional `trace` arguments of
   monitoring.association.associate_ppe and safety_rules.ppe_rules.PPERules.process).

build_debug() assembles these into the additive `debug` field of /predict/image. It reports backend
decisions as returned and only adds descriptive facts (e.g. the overlap of a rejected candidate with a
person's PPE region, computed with the existing region/overlap functions). It makes no new decisions.
The structure is per frame, so it can later be reused for video-frame debugging.
"""
from contextlib import nullcontext

from monitoring.association import PPE_TYPES, overlap_fraction, region_for_person

CANDIDATE_FLOOR = 0.05      # lowest raw-candidate confidence reported (display limit, not a model setting)
MAX_CANDIDATES = 300        # Ultralytics' max_det default; the NMS call uses the predictor's own max_det
DEBUG_VERSION = 1


class RawCandidateCapture:
    """Keeps the raw head output of one predict() call of an Ultralytics YOLO model (debug requests only)."""

    _ATTR = "_safety_debug_capture"

    def __init__(self, model):
        self.model, self.active, self.captured = model, False, None
        model.add_callback("on_predict_start", lambda predictor: self._wrap(predictor))
        if getattr(model, "predictor", None) is not None:
            self._wrap(model.predictor)

    @classmethod
    def attach(cls, model):
        """The capture for this model, created on first use; None for objects that are not Ultralytics models."""
        if model is None or not callable(getattr(model, "add_callback", None)) or not hasattr(model, "predictor"):
            return None
        capture = getattr(model, cls._ATTR, None)
        if capture is None:
            capture = cls(model)
            setattr(model, cls._ATTR, capture)
        return capture

    def _wrap(self, predictor):
        if getattr(predictor, self._ATTR, None) is self:
            return
        original = predictor.postprocess

        def postprocess(preds, img, orig_imgs, **kwargs):
            if self.active:
                raw = preds[0] if isinstance(preds, (list, tuple)) else preds
                origs = orig_imgs if isinstance(orig_imgs, list) else None
                self.captured = {"raw": raw.detach().clone(), "img_shape": tuple(img.shape[2:]),
                                 "orig_shape": tuple(origs[0].shape) if origs else None, "predictor": predictor}
            return original(preds, img, orig_imgs, **kwargs)

        predictor.postprocess = postprocess
        setattr(predictor, self._ATTR, self)

    def __enter__(self):
        self.active, self.captured = True, None
        return self

    def __exit__(self, *exc):
        self.active = False
        return False

    def candidates(self, floor=CANDIDATE_FLOOR):
        """[(class_id, confidence, [x1, y1, x2, y2])] in original-image pixels, or None if nothing was captured."""
        if self.captured is None or self.captured["orig_shape"] is None:
            return None
        from ultralytics.utils import nms, ops

        predictor = self.captured["predictor"]
        args = predictor.args
        det = nms.non_max_suppression(self.captured["raw"].clone(), floor, args.iou, args.classes, args.agnostic_nms,
                                      max_det=args.max_det, nc=0, end2end=getattr(predictor.model, "end2end", False))[0]
        boxes = ops.scale_boxes(self.captured["img_shape"], det[:, :4].clone(), self.captured["orig_shape"])
        return [(int(c), float(s), [float(v) for v in b]) for b, s, c in
                zip(boxes.tolist(), det[:, 4].tolist(), det[:, 5].tolist())]


def capturing(capture):
    return capture if capture is not None else nullcontext()


def raw_candidates(capture, model_label):
    """Candidates of a capture plus an availability record (never raises)."""
    if capture is None:
        return None, {"available": False, "model": model_label,
                      "reason": "The detector object does not expose Ultralytics raw predictions (for example a test double)."}
    try:
        found = capture.candidates()
    except Exception as exc:  # observation must never break the analysis
        return None, {"available": False, "model": model_label, "reason": f"Raw candidates could not be computed ({type(exc).__name__})."}
    if found is None:
        return None, {"available": False, "model": model_label, "reason": "No raw prediction was captured for this call."}
    return found, {"available": True, "model": model_label, "candidate_floor": CANDIDATE_FLOOR}


def _wh(box):
    return round(box[2] - box[0], 2), round(box[3] - box[1], 2)


def _same(a, b, tol=0.5):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def _split(candidates, accepted, threshold, key):
    """Match candidates above the production threshold to the production detections; the rest are rejected.

    Ultralytics keeps a candidate when confidence > threshold (strict), so 'rejected' means <= threshold.
    """
    above = [c for c in candidates if c[1] > threshold]
    rejected = [c for c in candidates if c[1] <= threshold]
    unmatched = list(above)
    for item in accepted:
        cid, conf, box = key(item)
        hit = next((c for c in unmatched if (cid is None or c[0] == cid) and abs(c[1] - conf) <= 1e-4
                    and _same(c[2], box)), None)
        if hit is not None:
            unmatched.remove(hit)
    consistent = len(above) == len(accepted) and not unmatched
    return rejected, consistent


def build_debug(analysis, incidents, trace, rules_trace, settings, models):
    """The additive `debug` object of one analysed image (or frame)."""
    s = settings
    class_ids = {name: cid for cid, name in models["ppe_classes"].items()}
    people = analysis["person_detections"]
    accepted_ppe = analysis["ppe_detections"]
    assoc_trace = {t["detection_id"]: t for t in trace.get("association", [])}

    # ---- PPE detections: accepted (production) and rejected (raw candidates <= threshold)
    ppe_raw, ppe_raw_info = trace.get("ppe_raw") or raw_candidates(None, models["ppe_weights"])
    detections = []
    for index, d in enumerate(accepted_ppe, 1):
        t = assoc_trace.get(index, {})
        w, h = _wh(d["box"])
        detections.append({
            "id": f"D{index}", "detection_id": index, "source": "ppe", "model": models["ppe_weights"],
            "class_name": d["class_name"], "class_id": class_ids.get(d["class_name"]), "confidence": d["confidence"],
            "box": d["box"], "width": w, "height": h, "stage": "accepted", "passed_threshold": True,
            "rejection_reason": None,
            "association": {k: t[k] for k in ("outcome", "person_id", "competitors", "below_min_confidence",
                                              "region_overlaps", "candidates") if k in t},
            "used_as_rule_evidence": (t.get("outcome") == "associated" and d["confidence"] >= s.association_min_confidence)})
    if ppe_raw is not None:
        rejected, consistent = _split(ppe_raw, accepted_ppe, s.ppe_confidence,
                                      lambda d: (class_ids[d["class_name"]], d["confidence"], d["box"]))
        ppe_raw_info["accepted_match_production"] = consistent
        for n, (cid, conf, box) in enumerate(sorted(rejected, key=lambda c: -c[1]), 1):
            name = models["ppe_classes"].get(cid, str(cid))
            kind = PPE_TYPES[name][0] if name in PPE_TYPES else None
            overlaps = []
            if kind:
                for p in people:
                    ov = overlap_fraction(box, region_for_person(p["box"], kind))
                    if ov > 0:
                        overlaps.append({"person_id": p["person_id"], "overlap": ov})
            w, h = _wh(box)
            detections.append({
                "id": f"R{n}", "detection_id": None, "source": "ppe", "model": models["ppe_weights"],
                "class_name": name, "class_id": cid, "confidence": conf, "box": box, "width": w, "height": h,
                "stage": "rejected", "passed_threshold": False,
                "rejection_reason": f"Detector confidence {conf:.3f} is not above the PPE detector threshold "
                                    f"{s.ppe_confidence:.2f}; the production pipeline discards it before association.",
                "association": {"outcome": "not_considered", "region_overlaps": overlaps,
                                "note": "Rejected detections never reach association; overlaps are shown for context only."},
                "used_as_rule_evidence": False})

    # ---- Person detections
    person_raw, person_raw_info = trace.get("person_raw") or raw_candidates(None, models["person_weights"])
    persons = []
    for p in people:
        w, h = _wh(p["box"])
        persons.append({"id": f"W{p['person_id']}", "person_id": p["person_id"], "source": "person",
                        "model": models["person_weights"], "class_name": "Person", "confidence": p["confidence"],
                        "box": p["box"], "width": w, "height": h, "stage": "accepted", "passed_threshold": True,
                        "rejection_reason": None})
    if person_raw is not None:
        rejected, consistent = _split(person_raw, people, s.person_confidence,
                                      lambda p: (None, p["confidence"], p["box"]))  # single (person) class
        person_raw_info["accepted_match_production"] = consistent
        for n, (_, conf, box) in enumerate(sorted(rejected, key=lambda c: -c[1]), 1):
            w, h = _wh(box)
            persons.append({"id": f"WR{n}", "person_id": None, "source": "person", "model": models["person_weights"],
                            "class_name": "Person", "confidence": conf, "box": box, "width": w, "height": h,
                            "stage": "rejected", "passed_threshold": False,
                            "rejection_reason": f"Detector confidence {conf:.3f} is not above the person detector threshold "
                                                f"{s.person_confidence:.2f}; it is not a worker in the analysis."})

    # ---- Per person: PPE assessments, rule checks and the backend outcome
    rules_by = {(r.get("person_id"), r.get("ppe_type")): r for r in rules_trace}
    incidents_by = {}
    for i in incidents:
        incidents_by.setdefault(i["person_id"], []).append(i)
    rejected_ppe = [d for d in detections if d["stage"] == "rejected"]
    out_people = []
    for rec in analysis["associations"]:
        pid = rec["person_id"]
        ppe = {}
        for kind, positive, negative in (("helmet", "Helmet", "NoHelmet"), ("vest", "Vest", "NoVest")):
            region = region_for_person(rec["person_box"], kind)
            evidence = [{"detection_id": e["detection_id"], "class_name": e["class_name"], "confidence": e["confidence"],
                         "region_overlap": e["region_overlap"],
                         "passes_min_confidence": e["confidence"] >= s.association_min_confidence}
                        for e in rec["associated_ppe"] if PPE_TYPES[e["class_name"]][0] == kind]
            findings = _findings(pid, kind, evidence, detections, rejected_ppe, rec["explanations"][kind], s)
            ppe[kind] = {"status": rec[f"{kind}_status"],
                         "assessment": {"PRESENT": "Present", "MISSING": "Missing", "UNKNOWN": "Uncertain"}.get(rec[f"{kind}_status"]),
                         "region": region, "evidence": evidence, "backend_explanations": list(rec["explanations"][kind]),
                         "rule": rules_by.get((pid, kind)), "findings": findings}
        mine = incidents_by.get(pid, [])
        out_people.append({
            "person_id": pid, "box": rec["person_box"], "confidence": rec["person_confidence"], "ppe": ppe,
            "outcome": {"violation_reported": bool(mine),
                        "incidents": [{"ppe_type": i["ppe_type"], "confidence": i["confidence"],
                                       "evidence_detection_ids": [e.get("detection_id") for e in i["evidence"]]} for i in mine],
                        "helmet_status": rec["helmet_status"], "vest_status": rec["vest_status"]}})

    return {
        "version": DEBUG_VERSION,
        "models": {"person": {"weights": models["person_weights"], "image_size": s.person_imgsz,
                              "confidence_threshold": s.person_confidence, "class": "person"},
                   "ppe": {"weights": models["ppe_weights"], "image_size": s.ppe_imgsz,
                           "confidence_threshold": s.ppe_confidence,
                           "classes": {str(k): v for k, v in models["ppe_classes"].items()}}},
        "thresholds": {"ppe_detector_confidence": s.ppe_confidence, "person_detector_confidence": s.person_confidence,
                       "association_min_confidence": s.association_min_confidence,
                       "association_min_overlap": s.association_min_overlap,
                       "association_ambiguity_margin": s.association_ambiguity_margin,
                       "rules_min_confidence": s.rules_min_confidence,
                       "regions": {"helmet": "top 40% of the person box",
                                   "vest": "from 20% to 80% of the person box height"}},
        "raw_capture": {"ppe": ppe_raw_info, "person": person_raw_info},
        "detections": detections,
        "person_detections": persons,
        "people": out_people,
        "unmatched_detection_ids": [d["detection_id"] for d in detections
                                    if d["stage"] == "accepted" and d["association"].get("outcome") == "unmatched"],
        "limitations": LIMITATIONS,
    }


def _findings(pid, kind, evidence, detections, rejected, explanations, s):
    """Factual observations for one person and PPE type (shown mainly for Uncertain results)."""
    out = []
    mine_kind = [d for d in detections if d["stage"] == "accepted" and PPE_TYPES[d["class_name"]][0] == kind]
    if any("Conflicting" in e for e in explanations):
        out.append({"code": "conflicting_evidence",
                    "text": f"Confident positive and negative {kind} evidence were both associated with this worker.",
                    "detection_ids": [e["detection_id"] for e in evidence if e["passes_min_confidence"]]})
    low = [e for e in evidence if not e["passes_min_confidence"]]
    if low:
        out.append({"code": "associated_below_min_confidence",
                    "text": f"Associated detection(s) below the association confidence {s.association_min_confidence:.2f} "
                            f"do not count as evidence.", "detection_ids": [e["detection_id"] for e in low]})
    amb = [d for d in mine_kind if d["association"].get("outcome") == "ambiguous" and pid in d["association"].get("competitors", [])]
    if amb:
        out.append({"code": "ambiguous_association",
                    "text": "Detection(s) fit this worker and another worker almost equally "
                            f"(overlap difference <= {s.association_ambiguity_margin:.2f}), so they were assigned to nobody.",
                    "detection_ids": [d["detection_id"] for d in amb]})
    other = [d for d in mine_kind if d["association"].get("outcome") == "associated" and d["association"].get("person_id") != pid
             and any(o["person_id"] == pid for o in d["association"].get("region_overlaps", []))]
    if other:
        out.append({"code": "associated_to_other_worker",
                    "text": "Detection(s) overlapping this worker's region were assigned to another worker with a larger overlap.",
                    "detection_ids": [d["detection_id"] for d in other]})
    weak = [d for d in mine_kind if d["association"].get("outcome") == "unmatched"
            and any(o["person_id"] == pid for o in d["association"].get("region_overlaps", []))]
    if weak:
        best = max(o["overlap"] for d in weak for o in d["association"]["region_overlaps"] if o["person_id"] == pid)
        out.append({"code": "overlap_below_min_overlap",
                    "text": f"Detection(s) touch this worker's {kind} region but less than {s.association_min_overlap:.0%} of the box "
                            f"is inside it (largest: {best:.0%}), so they were not associated.",
                    "detection_ids": [d["detection_id"] for d in weak]})
    rej = [d for d in rejected if PPE_TYPES.get(d["class_name"], (None,))[0] == kind
           and any(o["person_id"] == pid and o["overlap"] >= s.association_min_overlap for o in d["association"]["region_overlaps"])]
    if rej:
        out.append({"code": "candidates_below_detector_threshold",
                    "text": f"The detector produced {len(rej)} {kind} candidate(s) inside this worker's region, but none above "
                            f"the detector threshold {s.ppe_confidence:.2f} (highest {max(d['confidence'] for d in rej):.2f}).",
                    "detection_ids": [d["id"] for d in rej]})
    if not evidence and not amb and not other and not weak and not rej:
        out.append({"code": "no_detection_in_region",
                    "text": f"No {kind} detection (accepted or, when available, rejected candidate) overlaps this worker's {kind} region.",
                    "detection_ids": []})
    return out


LIMITATIONS = [
    "The pipeline has no single worker-level status (Compliant / Violation / Unknown). The backend decides a helmet "
    "status and a vest status (Present / Missing / Unknown) per worker, and the rules decide whether an incident "
    "(violation) is reported. The debug view shows exactly these; it does not derive a 'Compliant' label.",
    "Association has no confidence score. The only numeric association value is the fraction of the PPE box inside the "
    "worker's helmet or vest region (region overlap), compared with min_overlap and the ambiguity margin.",
    f"Rejected candidates come from the same forward pass, re-filtered by Ultralytics' own NMS at a display floor of "
    f"{CANDIDATE_FLOOR:.2f}; weaker candidates and boxes suppressed by NMS are not shown.",
    "Helmet and vest regions are fixed fractions of the person box (not pose estimation); 'visibility' is not "
    "measured by the pipeline, so it cannot be reported as a reason.",
]

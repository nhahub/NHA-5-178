"""M6.4 controlled training run (one option per process). .venv-gpu only.

.venv-gpu/Scripts/python -B -I train_m6_4.py <project_dir> <option A|B|C> <run_name> [smoke]

Identical for A/B/C: architecture (yolov8n), initial checkpoint (COCO yolov8n copy, sha256 asserted), imgsz 640, SGD
(pinned: optimizer=auto would pick AdamW or MuSGD depending on dataset size), LR schedule, Ultralytics default augmentation,
seed, epochs/patience, batch, workers. No class weights, no oversampling, no train_balanced, no offline flips.
val = valid_v2 (epoch selection and early stopping). test_clean_v2 is never passed to training.
Network: YOLO_OFFLINE=1 is required (no telemetry, no downloads); the AMP check in 8.4.202 builds yolo26n from the bundled
YAML and downloads nothing. The shared Ultralytics settings.json is not modified.
"""
import hashlib, json, os, sys, time
from pathlib import Path

assert os.environ.get("YOLO_OFFLINE") == "1" and os.environ.get("YOLO_AUTOINSTALL") == "false"

PROJECT = Path(sys.argv[1]).resolve()
OPTION, NAME = sys.argv[2], sys.argv[3]
SMOKE = len(sys.argv) > 4 and sys.argv[4] == "smoke"
assert OPTION in ("A", "B", "C")
COMMON = Path(__file__).resolve().parents[1]
INIT = COMMON / "init/yolov8n_coco_init.pt"
INIT_SHA = "f59b3d833e2ff32e194b5bb8e08d211dc7c5bdf144b90d2c8412c47ccfc83b36"
DATA = PROJECT / f"dataset/derived/ppe_m6_v1/data_{OPTION}.yaml"
PROJ_DIR = PROJECT / "runs/M6"
# NOTE: checks with side-effect-sensitive state live in main(); Windows dataloader workers re-import this module.

HP = dict(imgsz=640, epochs=100, patience=30, batch=32, workers=6, optimizer="SGD", lr0=0.01, lrf=0.01, momentum=0.937,
          weight_decay=0.0005, warmup_epochs=3.0, cos_lr=False, close_mosaic=10, seed=20261204, deterministic=True,
          amp=True, cache=False, device=0, pretrained=True, plots=True, val=True, exist_ok=False, verbose=True)
if SMOKE:
    HP.update(epochs=2, fraction=0.25, patience=100)


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()


def main():
    assert not (PROJ_DIR / NAME).exists(), "run dir exists"
    import torch
    from ultralytics import YOLO
    from ultralytics.utils import ONLINE
    from ultralytics.utils.events import events
    assert not ONLINE and not events.enabled, "telemetry/online must be off"
    assert sha(INIT) == INIT_SHA
    mem_log = []

    def on_fit_epoch_end(trainer):
        mem_log.append({"epoch": trainer.epoch + 1, "time": time.strftime("%H:%M:%S"),
                        "max_alloc_GB": round(torch.cuda.max_memory_allocated() / 1e9, 3),
                        "max_reserved_GB": round(torch.cuda.max_memory_reserved() / 1e9, 3),
                        "amp": bool(trainer.amp), "fitness": None if trainer.fitness is None else float(trainer.fitness)})
        (Path(trainer.save_dir) / "m6_4_gpu_memory.json").write_text(json.dumps(mem_log, indent=1), encoding="utf-8")
        print(f"M6_4_EPOCH {OPTION} {trainer.epoch + 1}/{trainer.epochs} fitness={mem_log[-1]['fitness']} "
              f"peak_reserved={mem_log[-1]['max_reserved_GB']}GB", flush=True)

    model = YOLO(str(INIT))
    model.add_callback("on_fit_epoch_end", on_fit_epoch_end)
    t0 = time.time()
    model.train(data=str(DATA), project=str(PROJ_DIR), name=NAME, **HP)
    run = PROJ_DIR / NAME
    rec = {"option": OPTION, "smoke": SMOKE, "data_yaml": str(DATA), "data_yaml_sha256": sha(DATA),
           "init_checkpoint": str(INIT), "init_sha256": INIT_SHA, "hyperparameters": HP,
           "torch": torch.__version__, "cuda": torch.version.cuda, "gpu": torch.cuda.get_device_name(0),
           "train_seconds": round(time.time() - t0, 1), "init_sha256_after": sha(INIT),
           "weights": {p.name: sha(p) for p in sorted((run / "weights").glob("*.pt"))},
           "gpu_memory_peak": mem_log[-1] if mem_log else None}
    (run / "m6_4_run_record.json").write_text(json.dumps(rec, indent=1), encoding="utf-8")
    print("M6_4_DONE", OPTION, json.dumps(rec["weights"]), rec["train_seconds"], flush=True)


if __name__ == "__main__":
    main()

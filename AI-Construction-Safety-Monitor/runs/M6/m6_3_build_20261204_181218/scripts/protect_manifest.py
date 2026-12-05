import hashlib, sys
from pathlib import Path
paths = ["dataset/processed/PPE", "../runs/detect/runs/PPE/balanced_30_epochs/weights/best.pt", "best_416.pt", "yolov8n.pt",
         "dataset/roboflow_ppe_v9/PPE.v9i.yolov8.zip", "dataset/roboflow_ppe_v5/PPE.v5i.yolov8.zip",
         "runs/M5/baseline_eval_20261203_174822", "runs/M5/annotation_audit_20261203_180621", "runs/M5/roboflow_v9_audit_20261203_191208",
         "runs/evidence", "runs/uploads", "runs/test_env"]
h, n = hashlib.sha256(), 0
for root in map(Path, paths):
    assert root.exists(), root
    files = [root] if root.is_file() else sorted(p for p in root.rglob("*") if p.is_file())
    for p in files:
        st = p.stat(); h.update(f"{p.as_posix()}|{st.st_size}|{st.st_mtime_ns}|{hashlib.sha256(p.read_bytes()).hexdigest()}\n".encode()); n += 1
print(n, h.hexdigest())

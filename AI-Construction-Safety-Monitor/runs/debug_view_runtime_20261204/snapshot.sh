#!/bin/bash
# Usage: snapshot.sh <out file>. Read-only: checksums, counts, statuses, hashes, config, storage manifest.
cd "/c/My Files/depi-main/depi-main/AI-Construction-Safety-Monitor"
M=/c/xampp/mysql/bin/mysql.exe
{
echo "## db checksums"; for db in safety_monitor safety_monitor_test; do $M -u root -N -e "CHECKSUM TABLE $db.sources, $db.incidents, $db.evidence, $db.video_jobs"; done
echo "## db counts"; for db in safety_monitor safety_monitor_test; do for t in sources incidents evidence video_jobs; do echo "$db.$t $($M -u root -N -e "SELECT COUNT(*) FROM $db.$t")"; done; done
echo "## incident statuses"; for db in safety_monitor safety_monitor_test; do $M -u root -N -e "SELECT '$db', id, review_status FROM $db.incidents ORDER BY id"; done
echo "## model + code hashes"; sha256sum best.pt yolov8n.pt best_416.pt src/db/persistence.py src/processing/video_worker.py src/pipeline/ppe_pipeline.py src/pipeline/debug_trace.py src/monitoring/association.py src/safety_rules/ppe_rules.py src/api/main.py
echo "## config"; YOLO_AUTOINSTALL=false .venv/Scripts/python.exe -B -c "
import sys, inspect; sys.path.insert(0,'src')
from pipeline.ppe_pipeline import DEFAULT_SETTINGS, PPE_CLASS_NAMES, PPE_WEIGHTS_SHA256
from monitoring.association import associate_ppe
from safety_rules.ppe_rules import PPERules
print(DEFAULT_SETTINGS.as_dict()); print(PPE_CLASS_NAMES, PPE_WEIGHTS_SHA256)
print(inspect.signature(associate_ppe)); print(inspect.signature(PPERules))"
echo "## storage manifest"; for d in runs/evidence runs/uploads runs/test_env/evidence runs/test_env/uploads; do echo "# $d $(find $d -type f 2>/dev/null | wc -l) files"; find $d -type f -print0 2>/dev/null | sort -z | xargs -0 -r sha256sum; done
} > "$1" 2>&1

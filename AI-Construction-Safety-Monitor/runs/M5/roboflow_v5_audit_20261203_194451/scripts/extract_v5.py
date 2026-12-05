"""Isolated extraction of Roboflow PPE v5 after archive_check_v5.py refused only because of duplicate entry names.
Allows duplicates ONLY if every copy is byte-identical; refuses otherwise. Writes <audit_dir>/extracted/ and extraction_log.json.
python -B -I extract_v5.py <zip> <audit_dir>"""
import hashlib, json, stat, sys, zipfile
from collections import defaultdict
from pathlib import Path, PurePosixPath
Z, AUD = Path(sys.argv[1]), Path(sys.argv[2])
EX, LOG = AUD / "extracted", AUD / "extraction_log.json"
assert not EX.exists() and not LOG.exists()
chk = json.loads((AUD / "archive_check.json").read_text(encoding="utf-8"))
assert chk["crc_test_first_bad"] is None and not chk["unsafe_paths"] and not chk["symlinks"] and not chk["encrypted"] and chk["max_compression_ratio"] < 100
with zipfile.ZipFile(Z) as zf:
    groups = defaultdict(list)
    for i in zf.infolist():
        groups[i.filename].append(i)
    dup_report = {}
    for n, L in groups.items():
        if len(L) > 1:
            shas = {hashlib.sha256(zf.read(i)).hexdigest() for i in L}
            assert len(shas) == 1, f"non-identical duplicates for {n}: refusing"
            dup_report[n] = {"copies": len(L), "identical_sha256": shas.pop()}
    EX.mkdir()
    root = EX.resolve()
    for n, L in groups.items():
        dst = (EX / n).resolve()
        assert root in dst.parents
        dst.parent.mkdir(parents=True, exist_ok=True)
        assert not dst.exists()
        dst.write_bytes(zf.read(L[0]))
n_files = sum(1 for p in EX.rglob("*") if p.is_file())
log = {"archive": Z.as_posix(), "archive_sha256": chk["sha256"], "zip_entries": chk["entries"], "unique_names": len(groups),
       "duplicate_names_byte_identical": dup_report, "extracted_files": n_files}
LOG.write_text(json.dumps(log, indent=1), encoding="utf-8")
print(json.dumps(log, indent=1))

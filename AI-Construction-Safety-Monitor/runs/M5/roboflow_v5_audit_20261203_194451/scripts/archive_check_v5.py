"""Read-only archive check + isolated extraction for Roboflow PPE v5.
python -B -I archive_check_v5.py <zip> <audit_dir>   -> writes <audit_dir>/archive_check.json and <audit_dir>/extracted/ (must not exist)."""
import hashlib, json, stat, sys, zipfile
from collections import Counter
from pathlib import Path, PurePosixPath
Z, AUD = Path(sys.argv[1]), Path(sys.argv[2])
OUT, EX = AUD / "archive_check.json", AUD / "extracted"
assert not OUT.exists() and not EX.exists()
h = hashlib.sha256()
with open(Z, "rb") as f:
    for chunk in iter(lambda: f.read(1 << 20), b""):
        h.update(chunk)
res = {"archive": Z.as_posix(), "size_bytes": Z.stat().st_size, "sha256": h.hexdigest()}
with zipfile.ZipFile(Z) as zf:
    infos = zf.infolist()
    bad = zf.testzip()
    names = [i.filename for i in infos]
    unsafe = [n for n in names if n.startswith(("/", "\\")) or ":" in n or ".." in PurePosixPath(n.replace("\\", "/")).parts]
    links = [i.filename for i in infos if stat.S_ISLNK(i.external_attr >> 16)]
    enc = [i.filename for i in infos if i.flag_bits & 0x1]
    ratios = [i.file_size / i.compress_size for i in infos if i.compress_size]
    res.update({"entries": len(infos), "files": sum(not i.is_dir() for i in infos), "dirs": sum(i.is_dir() for i in infos),
                "crc_test_first_bad": bad, "unsafe_paths": unsafe, "symlinks": links, "encrypted": enc,
                "duplicate_names": [n for n, c in Counter(names).items() if c > 1],
                "uncompressed_total_bytes": sum(i.file_size for i in infos), "max_compression_ratio": round(max(ratios), 2),
                "top_level": sorted(Counter(n.split("/")[0] for n in names).items()),
                "by_dir_ext": sorted(Counter("/".join(n.split("/")[:-1]) + " *" + PurePosixPath(n).suffix.lower() for n in names if not n.endswith("/")).items()),
                "date_range": [min(i.date_time for i in infos), max(i.date_time for i in infos)]})
    ok = bad is None and not unsafe and not links and not enc and not res["duplicate_names"] and res["max_compression_ratio"] < 100
    res["safe_to_extract"] = ok
    if ok:
        EX.mkdir()
        zf.extractall(EX)
        res["extracted_files"] = sum(1 for p in EX.rglob("*") if p.is_file())
OUT.write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
print(json.dumps(res, indent=1, default=str))

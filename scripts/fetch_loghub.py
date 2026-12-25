#!/usr/bin/env python3
"""Download public Loghub datasets into data/raw/loghub/ (never committed).

Loghub is free for research and academic use. Any use or distribution must
reference https://github.com/logpai/loghub and cite:
  Zhu et al. "Loghub: A Large Collection of System Log Datasets for AI-driven
  Log Analytics." ISSRE 2023.

Usage:
  python scripts/fetch_loghub.py Hadoop            # 48.6 MiB, job-level failure labels
  python scripts/fetch_loghub.py Hadoop Spark      # Spark is 2.75 GiB
  python scripts/fetch_loghub.py --list
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ZENODO = "https://zenodo.org/records/8196385/files"

DATASETS = {
    # name: (file, approx size, why we use it)
    "Hadoop": ("Hadoop.zip", "48.6 MiB", "real-log check: jobs with injected machine-down / network / disk-full faults"),
    "Spark": ("Spark.tar.gz", "2.75 GiB", "message wording; scan for real failure lines"),
    "HDFS_v1": ("HDFS_v1.zip", "1.47 GiB", "message wording only (labels are normal/anomaly per block)"),
    "OpenStack": ("OpenStack.tar.gz", "58.6 MiB", "optional second domain"),
}

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / "data" / "raw" / "loghub"

LICENSE_NOTE = (
    "Loghub data: free for research/academic use. Reference https://github.com/logpai/loghub "
    "and cite Zhu et al., ISSRE 2023. Do not redistribute raw logs from this repo.\n"
)


def _safe_extract_tar(tf: tarfile.TarFile, dest: Path) -> None:
    dest = dest.resolve()
    for m in tf.getmembers():
        target = (dest / m.name).resolve()
        if not str(target).startswith(str(dest)) or m.issym() or m.islnk():
            raise RuntimeError(f"refusing unsafe archive member: {m.name}")
    tf.extractall(dest)


def _safe_extract_zip(zf: zipfile.ZipFile, dest: Path) -> None:
    dest = dest.resolve()
    for name in zf.namelist():
        target = (dest / name).resolve()
        if not str(target).startswith(str(dest)):
            raise RuntimeError(f"refusing unsafe archive member: {name}")
    zf.extractall(dest)


def fetch(name: str, force: bool = False) -> Path:
    file, size, _ = DATASETS[name]
    out_dir = DEST / name
    archive = DEST / file
    if out_dir.exists() and any(out_dir.iterdir()) and not force:
        print(f"[skip] {name} already in {out_dir}")
        return out_dir
    DEST.mkdir(parents=True, exist_ok=True)
    url = f"{ZENODO}/{file}?download=1"
    print(f"[get ] {name} ({size}) <- {url}")
    with urllib.request.urlopen(url) as r, archive.open("wb") as f:
        shutil.copyfileobj(r, f)
    out_dir.mkdir(parents=True, exist_ok=True)
    if file.endswith(".zip"):
        with zipfile.ZipFile(archive) as zf:
            _safe_extract_zip(zf, out_dir)
    else:
        with tarfile.open(archive) as tf:
            _safe_extract_tar(tf, out_dir)
    archive.unlink()
    (out_dir / "LOGHUB_LICENSE_NOTE.txt").write_text(LICENSE_NOTE)
    print(f"[done] {name} -> {out_dir}")
    return out_dir


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("names", nargs="*", help="datasets to fetch")
    ap.add_argument("--list", action="store_true", help="show available datasets")
    ap.add_argument("--force", action="store_true", help="re-download even if present")
    args = ap.parse_args(argv)
    if args.list or not args.names:
        for k, (f, s, why) in DATASETS.items():
            print(f"{k:10s} {s:>9s}  {why}")
        return 0
    unknown = [n for n in args.names if n not in DATASETS]
    if unknown:
        print(f"unknown dataset(s): {unknown}; use --list", file=sys.stderr)
        return 2
    print(LICENSE_NOTE)
    for n in args.names:
        fetch(n, force=args.force)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

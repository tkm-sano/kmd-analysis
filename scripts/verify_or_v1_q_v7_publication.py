"""Verify the released snapshot or the separately retained SHA-256 catalogues."""

import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "results/or_v1_q_v7_20261204"


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_rows(root, rows):
    files = size = 0
    for row in rows:
        path = root / row["path_relative_to_repository"]
        if not path.is_file() or path.stat().st_size != int(row["bytes"]) or sha(path) != row["sha256"]:
            raise ValueError(f"File differs from the recorded snapshot: {row['path_relative_to_repository']}")
        size += int(row["bytes"])
        files += 1
    return files, size


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--retained-ledgers", type=Path, help="Directory containing the retained CSV.gz ledger files")
    cli.add_argument("--data-root", type=Path, default=ROOT, help="Repository-shaped directory holding the retained files")
    args = cli.parse_args()
    with (RELEASE / "publication_files.csv").open(encoding="utf-8", newline="") as stream:
        public = verify_rows(ROOT, csv.DictReader(stream))
    print(f"PASS: {public[0]} published source and result files, {public[1]} bytes")
    if args.retained_ledgers:
        groups = json.loads((RELEASE / "retained_data_groups.json").read_text(encoding="utf-8"))
        for group in groups:
            ledger = args.retained_ledgers / group["ledger_name"]
            if ledger.stat().st_size != group["ledger_bytes"] or sha(ledger) != group["ledger_sha256"]:
                raise ValueError(f"Retained ledger differs: {ledger.name}")
            with gzip.open(ledger, "rt", encoding="utf-8", newline="") as stream:
                counts = verify_rows(args.data_root, csv.DictReader(stream))
            if counts != (group["original_files"],group["original_bytes"]):
                raise ValueError(f"Retained ledger totals differ: {ledger.name}")
            print(f"PASS: {group['group']} · {counts[0]} files · {counts[1]} bytes")


if __name__ == "__main__":
    main()

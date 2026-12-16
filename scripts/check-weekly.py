"""Cache the exact archives for this run and compare them with the deployed release."""

import hashlib
import json
from pathlib import Path

from canpop.data import STATCAN_URLS, ensure_dataset


def changed_tables(previous, data_dir):
    changed = []
    for table in STATCAN_URLS:
        archive = ensure_dataset(table, data_dir, refresh=True)
        with archive.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != previous.get(table, {}).get("sha256"):
            changed.append(table)
    return changed


if __name__ == "__main__":
    baseline = json.loads(Path("previous/site/data/manifest.json").read_text())
    changed = changed_tables(baseline["source_zips"], Path("data"))
    print("changed=" + ("true" if changed else "false"))
    print("tables=" + ",".join(changed))

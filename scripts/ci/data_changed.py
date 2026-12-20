"""Exit 0 when a data refresh changed more than its date stamps, 1 otherwise.

Usage: python scripts/ci/data_changed.py <file or dir> ...
Compares each JSON file with its committed version (git HEAD), ignoring the
top-level keys that only carry the run date ("updated", "generated"), so a
monthly run on unchanged DVF data does not open a pull request for nothing.
"""
import json
import subprocess
import sys
from pathlib import Path

DATE_KEYS = {"updated", "generated"}


def strip(value):
    if isinstance(value, dict):
        return {k: v for k, v in value.items() if k not in DATE_KEYS}
    return value


def committed(path: Path):
    out = subprocess.run(["git", "show", f"HEAD:{path.as_posix()}"], capture_output=True, text=True)
    return json.loads(out.stdout) if out.returncode == 0 else None


def main(args):
    files = []
    for arg in args:
        p = Path(arg)
        files += sorted(p.rglob("*.json")) if p.is_dir() else [p]
    changed = [f for f in files if strip(committed(f)) != strip(json.loads(f.read_text("utf-8")))]
    for f in changed[:20]:
        print(f"changed: {f}")
    print(f"{len(changed)} file(s) changed beyond the date stamp")
    return 0 if changed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

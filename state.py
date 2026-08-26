"""
Two small pieces of bookkeeping:
- is_stable(): true once a file's mtime hasn't changed for N seconds
               (avoids reading a file mid-write/mid-copy)
- processed log: content-hash of each successfully processed file, so
                  unchanged files are skipped on later scans, and so
                  automation never reprocesses its own already-handled input
"""
import hashlib
import json
import time
from pathlib import Path


def is_stable(path, wait_seconds):
    """True if the file's mtime is at least wait_seconds in the past."""
    mtime = Path(path).stat().st_mtime
    return (time.time() - mtime) >= wait_seconds


def file_hash(path, chunk_size=8192):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(chunk_size), b""):
            h.update(chunk)
    return h.hexdigest()


def load_log(log_path):
    log_path = Path(log_path)
    if not log_path.exists():
        return {}
    return json.loads(log_path.read_text())


def save_log(log_path, log):
    Path(log_path).write_text(json.dumps(log, indent=2))


def already_processed(log, filename, current_hash):
    entry = log.get(filename)
    return entry is not None and entry.get("hash") == current_hash


def mark_processed(log, filename, current_hash):
    log[filename] = {"hash": current_hash, "last_processed": time.time()}

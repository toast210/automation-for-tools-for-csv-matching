"""
Manages the 'pending' lock files that track which inputs still need a
human to map their columns, and prevents two people from mapping the
same file at once.

One JSON file per input filename, e.g. pending/leads.csv.pending.json
"""
import json
import time
from pathlib import Path

PENDING_SUFFIX = ".pending.json"


def _pending_path(pending_folder, filename):
    return Path(pending_folder) / f"{filename}{PENDING_SUFFIX}"


def create_pending(pending_folder, filename, source_columns):
    """Called by automation when a file needs mapping for the first time
    (or its columns changed). No-ops if a pending entry already exists."""
    path = _pending_path(pending_folder, filename)
    if path.exists():
        return  # already awaiting mapping, don't overwrite an in-progress claim

    entry = {
        "file": filename,
        "status": "awaiting_mapping",
        "source_columns": source_columns,
        "claimed_by": None,
        "claimed_at": None,
        "completed_by": None,
        "completed_at": None,
    }
    path.write_text(json.dumps(entry, indent=2))


def list_pending(pending_folder, status_filter=None):
    """Return all pending entries, optionally filtered by status."""
    folder = Path(pending_folder)
    entries = []
    for p in folder.glob(f"*{PENDING_SUFFIX}"):
        entry = json.loads(p.read_text())
        if status_filter is None or entry["status"] == status_filter:
            entries.append(entry)
    return entries


def get_status(pending_folder, filename):
    path = _pending_path(pending_folder, filename)
    if not path.exists():
        return None
    return json.loads(path.read_text())


def claim(pending_folder, filename, claimed_by, stale_after_seconds=900):
    """
    Attempt to claim a file for mapping.
    Returns (success: bool, entry: dict, message: str)

    - If status is 'awaiting_mapping' -> claim succeeds.
    - If status is 'in_progress' but stale (older than stale_after_seconds)
      -> treat as abandoned, claim succeeds (reclaim).
    - If status is 'in_progress' and fresh -> claim fails, someone else has it.
    - If status is 'done' -> claim fails, already completed.
    """
    path = _pending_path(pending_folder, filename)
    if not path.exists():
        return False, None, "No pending mapping request found for this file."

    entry = json.loads(path.read_text())

    if entry["status"] == "done":
        return False, entry, f"Already mapped by {entry['completed_by']} at {entry['completed_at']}."

    if entry["status"] == "in_progress":
        claimed_at = entry.get("claimed_at")
        is_stale = claimed_at is not None and (time.time() - claimed_at) > stale_after_seconds
        if not is_stale:
            return False, entry, f"Currently being mapped by {entry['claimed_by']}. Try again shortly."
        # stale claim -> fall through and reclaim below

    entry["status"] = "in_progress"
    entry["claimed_by"] = claimed_by
    entry["claimed_at"] = time.time()
    path.write_text(json.dumps(entry, indent=2))
    return True, entry, "Claimed."


def complete(pending_folder, filename, completed_by):
    """Mark a pending entry as done after a config has been saved."""
    path = _pending_path(pending_folder, filename)
    if not path.exists():
        return
    entry = json.loads(path.read_text())
    entry["status"] = "done"
    entry["completed_by"] = completed_by
    entry["completed_at"] = time.time()
    path.write_text(json.dumps(entry, indent=2))


def clear(pending_folder, filename):
    """Remove a pending entry entirely (e.g. after automation confirms
    the config was picked up and the file was processed successfully)."""
    path = _pending_path(pending_folder, filename)
    if path.exists():
        path.unlink()

"""Append session events to a JSON Lines audit log."""

import json
from datetime import datetime, timezone
from pathlib import Path


def append_audit_event(
    log_path: Path, session_id: str, event: str, *, details: dict,
) -> None:
    """Append one UTC-timestamped event with caller-selected details."""
    # Keep event metadata separate so details cannot overwrite the session ID,
    # timestamp, or event name. Callers choose which fields to record.
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "session_id": session_id,
        "event": event,
        "details": details,
    }

    # Serialize before touching the filesystem. JSON escapes newlines in fields,
    # so a value containing line breaks still occupies one physical log line.
    line = json.dumps(record, allow_nan=False) + "\n"
    log_path.parent.mkdir(parents=True, exist_ok=True)

    # Append to preserve earlier events across CLI sessions.
    with log_path.open("a", encoding="utf-8", newline="\n") as log:
        log.write(line)

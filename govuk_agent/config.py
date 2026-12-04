"""Configuration for the GOV.UK guidance agent."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    """Values needed to configure the client and run the CLI."""

    # Hide the credential from the default debug representation.
    api_key: str = field(repr=False)
    model: str
    base_url: str | None
    audit_log: Path
    notes_dir: Path


def load_settings(environ: Mapping[str, str] | None = None) -> Settings:
    """Read settings from the environment and check required values."""
    # Accept a mapping so tests can supply settings without changing os.environ.
    env = os.environ if environ is None else environ
    api_key = env.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise ValueError("Set OPENAI_API_KEY before running the GOV.UK guidance agent.")

    # Blank optional settings use the same defaults as omitted settings.
    return Settings(
        api_key=api_key,
        model=env.get("OPENAI_MODEL", "").strip() or "gpt-6.2-sol",
        base_url=env.get("OPENAI_BASE_URL", "").strip() or None,
        audit_log=Path(env.get("GOVUK_AUDIT_LOG", "").strip() or "logs/audit.jsonl"),
        notes_dir=Path(env.get("GOVUK_NOTES_DIR", "").strip() or "notes"),
    )

"""DDG Science pipeline (working package name: watchtower)."""

from pathlib import Path

import yaml

__version__ = "0.0.1"

PACKAGE_DIR = Path(__file__).parent


def project_flags(path: Path | None = None) -> dict:
    """Read project.yaml, the single source of project flags."""
    return yaml.safe_load((path or PACKAGE_DIR / "project.yaml").read_text())

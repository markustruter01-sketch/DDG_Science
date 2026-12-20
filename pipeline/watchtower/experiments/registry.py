"""Experiment registry: lock before testing, test once (handoff 3.7, D5).

A registration is a JSON file. Locking it records a hash of its contents.
A result can be stored once per registration, and only if the registration
is locked and unchanged. Variants are counted per idea, including failures.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from watchtower.canonical import sha256_hex

REQUIRED = ("id", "idea", "hazard", "detector_version", "thresholds", "suite_set",
            "held_out_split", "primary_measure", "pass_bar", "description")


class RegistrationError(RuntimeError):
    pass


def _path(reg_dir: Path, reg_id: str) -> Path:
    return reg_dir / f"{reg_id}.json"


def register(reg_dir: Path, spec: dict) -> dict:
    """Write and lock a registration. Refuses to overwrite an existing id."""
    missing = [k for k in REQUIRED if k not in spec]
    if missing:
        raise RegistrationError(f"missing fields {missing}")
    th = spec.get("thresholds", {})
    if "budget_false_alarms_per_site_year" in th:   # a detector test (build-order step 4, from 20 Dec 2026)
        lacking = [k for k in ("noise_budget", "delay_days") if k not in th]
        if lacking:
            raise RegistrationError(f"detector tests must state {lacking} before locking (watchtower.experiments.noise, lab.delay)")
    p = _path(reg_dir, spec["id"])
    if p.exists():
        raise RegistrationError(f"{spec['id']} already registered; a change is a new variant with a new id")
    reg = {"spec": spec, "spec_hash": sha256_hex(spec),
           "locked_at": datetime.now(timezone.utc).isoformat(), "result": None}
    reg_dir.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(reg, indent=1, sort_keys=True))
    return reg


def load(reg_dir: Path, reg_id: str) -> dict:
    p = _path(reg_dir, reg_id)
    if not p.exists():
        raise RegistrationError(f"{reg_id} is not registered")
    reg = json.loads(p.read_text())
    if sha256_hex(reg["spec"]) != reg["spec_hash"]:
        raise RegistrationError(f"{reg_id} was edited after it was locked")
    return reg


def record_result(reg_dir: Path, reg_id: str, result: dict) -> dict:
    """Store the single result of a registered run. A second result is refused."""
    reg = load(reg_dir, reg_id)
    if reg["result"] is not None:
        raise RegistrationError(f"{reg_id} already has a result; a test runs once")
    reg["result"] = {**result, "recorded_at": datetime.now(timezone.utc).isoformat()}
    _path(reg_dir, reg_id).write_text(json.dumps(reg, indent=1, sort_keys=True))
    return reg


def variant_count(reg_dir: Path, idea: str) -> int:
    """How many variants have ever been registered for this idea. Shown beside every result."""
    if not reg_dir.exists():
        return 0
    return sum(1 for p in reg_dir.glob("*.json") if json.loads(p.read_text())["spec"]["idea"] == idea)

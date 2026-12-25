"""Lock a gate draft exactly as reviewed. Usage: python3 pipeline/tools/lock_gate.py <id>. Run before any of its files is opened."""
import json
import sys
from pathlib import Path

sys.path.insert(0, "pipeline")
from watchtower.experiments.registry import register  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
draft = json.loads((ROOT / "experiments" / "drafts" / f"{sys.argv[1]}.json").read_text())
assert draft["status"].startswith("REVIEWED"), "not reviewed: handoff D55"
reg = register(ROOT / "experiments" / "registered", draft["spec"])
print(reg["spec_hash"], reg["locked_at"])

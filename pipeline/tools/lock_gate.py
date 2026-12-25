"""Lock the Mud Creek gate exactly as reviewed on 25 Dec 2026. Run once, before any of its 25 files is opened."""
import json
import sys
from pathlib import Path

sys.path.insert(0, "pipeline")
from watchtower.experiments.registry import register  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
draft = json.loads((ROOT / "experiments" / "drafts" / "gate-mud-creek-v1.json").read_text())
assert draft["status"].startswith("REVIEWED"), "not reviewed: handoff D55"
reg = register(ROOT / "experiments" / "registered", draft["spec"])
print(reg["spec_hash"], reg["locked_at"])

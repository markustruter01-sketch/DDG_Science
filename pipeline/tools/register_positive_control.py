"""Lock the Palos Verdes positive control (roadmap Phase 3 gate) exactly as reviewed by Claude Fable on 20 Dec 2026.

Reads the spec from experiments/drafts/pc-palos-verdes-v1.json unchanged and registers it. Run once, before any radar
at these points is read.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, "pipeline")
from watchtower.experiments.registry import register  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
draft = json.loads((ROOT / "experiments" / "drafts" / "pc-palos-verdes-v1.json").read_text())
assert draft["status"].startswith("REVIEWED"), "not reviewed: handoff D55"
reg = register(ROOT / "experiments" / "registered", draft["spec"])
print(reg["spec_hash"], reg["locked_at"])

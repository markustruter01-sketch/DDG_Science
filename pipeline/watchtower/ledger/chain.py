"""Forward ledger: append-only, hash-chained JSONL (handoff 3.14).

Each entry holds the hash of the previous entry, so changing or removing any
past entry breaks every hash after it. A daily digest of the chain head is
committed to the repo so entries cannot be back-dated.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from watchtower.canonical import sha256_hex

GENESIS = "0" * 64
REQUIRED = ("site_id", "detector_version", "decision", "data_available_at")
DECISIONS = {"quiet", "watch", "alert", "blind"}


class LedgerError(RuntimeError):
    pass


def _read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def verify(path: Path) -> tuple[int, str]:
    """Return (entry count, head hash). Raise LedgerError at the first broken link."""
    prev = GENESIS
    entries = _read(path)
    for i, e in enumerate(entries):
        body = {k: v for k, v in e.items() if k != "hash"}
        if e.get("seq") != i:
            raise LedgerError(f"entry {i}: sequence number is {e.get('seq')}")
        if e.get("prev_hash") != prev:
            raise LedgerError(f"entry {i}: does not link to the entry before it")
        if sha256_hex(body) != e.get("hash"):
            raise LedgerError(f"entry {i}: contents do not match its hash")
        prev = e["hash"]
    return len(entries), prev


def append(path: Path, payload: dict, now: datetime | None = None) -> dict:
    """Verify the chain, then add one decision. Decisions are written before outcomes are known."""
    missing = [k for k in REQUIRED if k not in payload]
    if missing:
        raise LedgerError(f"missing fields {missing}")
    if payload["decision"] not in DECISIONS:
        raise LedgerError(f"decision must be one of {sorted(DECISIONS)}")
    count, head = verify(path)
    body = {"seq": count, "prev_hash": head,
            "written_at": (now or datetime.now(timezone.utc)).isoformat(), "payload": payload}
    entry = {**body, "hash": sha256_hex(body)}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(json.dumps(entry, sort_keys=True) + "\n")
    return entry


def write_digest(path: Path, digest_dir: Path, now: datetime | None = None) -> Path:
    """Write today's digest (count + head hash). Committing it fixes the chain in time."""
    count, head = verify(path)
    day = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%d")
    digest_dir.mkdir(parents=True, exist_ok=True)
    out = digest_dir / f"{day}.json"
    out.write_text(json.dumps({"date": day, "entries": count, "head_hash": head}, sort_keys=True) + "\n")
    return out


def verify_against_digests(path: Path, digest_dir: Path) -> int:
    """Every past digest must still match the chain at that length. Returns digests checked."""
    entries = _read(path)
    verify(path)
    n = 0
    for d in sorted(digest_dir.glob("*.json")):
        dig = json.loads(d.read_text())
        c = dig["entries"]
        head = entries[c - 1]["hash"] if c else GENESIS
        if c > len(entries) or head != dig["head_hash"]:
            raise LedgerError(f"digest {d.name} no longer matches the ledger")
        n += 1
    return n


def append_many(path: Path, payloads: list[dict], required: tuple, now: datetime | None = None) -> int:
    """Verify the chain once, then add several records of another kind (for example forecasts). Same chaining."""
    for p in payloads:
        missing = [k for k in required if k not in p]
        if missing:
            raise LedgerError(f"missing fields {missing}")
    count, head = verify(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    stamp = (now or datetime.now(timezone.utc)).isoformat()
    with path.open("a") as f:
        for p in payloads:
            body = {"seq": count, "prev_hash": head, "written_at": stamp, "payload": p}
            head = sha256_hex(body)
            f.write(json.dumps({**body, "hash": head}, sort_keys=True) + "\n")
            count += 1
    return count


# The public records on the data branch, and where their daily digests sit.
RECORDS = {"forward.jsonl": "digests", "forecasts.jsonl": "forecast-digests", "live-forecasts.jsonl": "live-forecast-digests"}


def verify_published(data_dir: Path, anchors: Path) -> dict[str, dict]:
    """Every public record must exist, be unbroken, match its digests, and still hold the head saved in anchors. The anchors live on
    `main`, so rewriting a record AND its digests on the data branch is still caught. A missing record is a failure, never "0 entries ok"."""
    known, out = json.loads(anchors.read_text()), {}
    for name, digests in RECORDS.items():
        p, a = data_dir / "ledger" / name, known[name]
        if not p.exists():
            raise LedgerError(f"{name}: the record is missing")
        count, _ = verify(p)
        n = verify_against_digests(p, data_dir / "ledger" / digests)
        if not n:
            raise LedgerError(f"{name}: no digests to check against")
        if count < a["entries"] or _read(p)[a["entries"] - 1]["hash"] != a["head_hash"]:
            raise LedgerError(f"{name}: no longer matches the anchor saved on main")
        out[name] = {"entries": count, "digests": n}
    return out

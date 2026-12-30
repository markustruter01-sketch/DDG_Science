import base64
import importlib.util
import json
import re
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from watchtower import cli
from watchtower.ledger import LedgerError, append, chain, write_digest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("health", ROOT / "pipeline" / "tools" / "health.py")
H = importlib.util.module_from_spec(spec)
spec.loader.exec_module(H)
NOW = datetime(2027, 1, 10, tzinfo=timezone.utc)


def _records(d: Path, decision="quiet", n=3):
    anchors = {}
    for name, dig in chain.RECORDS.items():
        p = d / "ledger" / name
        for i in range(n):
            append(p, {"site_id": f"s{i}", "detector_version": "v0", "decision": decision, "data_available_at": "x"}, NOW)
        write_digest(p, d / "ledger" / dig, NOW)
        anchors[name] = {"entries": n, "head_hash": chain.verify(p)[1]}
    (d / "anchors.json").write_text(json.dumps(anchors))
    return d / "anchors.json"


def test_published_records_pass_then_every_kind_of_damage_fails(tmp_path):
    a = _records(tmp_path / "ok")
    assert chain.verify_published(tmp_path / "ok", a)["forward.jsonl"] == {"entries": 3, "digests": 1}
    with pytest.raises(LedgerError, match="missing"):                 # the fault of 31 Dec 2026: an absent file passed
        chain.verify_published(tmp_path / "nothing", a)
    _records(tmp_path / "forged", "alert")                            # record AND digests rewritten together
    with pytest.raises(LedgerError, match="anchor"):
        chain.verify_published(tmp_path / "forged", a)
    _records(tmp_path / "short", n=2)
    with pytest.raises(LedgerError, match="anchor"):
        chain.verify_published(tmp_path / "short", a)
    shutil.rmtree(tmp_path / "ok" / "ledger" / "digests")
    with pytest.raises(LedgerError, match="no digests"):
        chain.verify_published(tmp_path / "ok", a)


def test_key_end_date_and_warning():
    end = NOW + timedelta(days=30)
    mid = base64.urlsafe_b64encode(json.dumps({"exp": int(end.timestamp())}).encode()).decode().rstrip("=")
    assert H.key_end(f"a.{mid}.c") == end
    assert H.key_problem(end.isoformat(), NOW) == []
    assert "ends on" in H.key_problem(end.isoformat(), NOW + timedelta(days=9))[0]
    assert "ENDED" in H.key_problem(end.isoformat(), NOW + timedelta(days=31))[0]
    assert H.key_problem("", NOW)


def test_failed_weekly_job_is_tried_once_more_then_reported():
    r = lambda c, days: {"conclusion": c, "created_at": (NOW - timedelta(days=days)).isoformat(), "html_url": "u"}  # noqa: E731
    assert H.job_problem("W", 216, [r("failure", 0), r("success", 7)], NOW) == ([], True)
    p, again = H.job_problem("W", 216, [r("failure", 0), r("failure", 1), r("success", 7)], NOW)
    assert not again and "second try" in p[0]
    assert H.job_problem("Radar", 24, [r("failure", 0), r("success", 0.5)], NOW) == ([], False)
    assert H.job_problem("Radar", 24, [r("failure", 0), r("success", 2)], NOW)[0]
    assert H.job_problem("Radar", 24, [], NOW)[0]


def test_a_failed_source_gets_a_second_try(tmp_path, monkeypatch):
    import types
    calls = []

    def load(_):
        calls.append(1)
        if len(calls) == 1:
            raise TimeoutError("slow")
        return {"source_id": "fake"}
    monkeypatch.setitem(__import__("sys").modules, "watchtower.loaders.fake", types.SimpleNamespace(load=load))
    monkeypatch.setattr(cli, "RETRY_S", 0)
    monkeypatch.setattr("watchtower.status.write", lambda *a, loads, **k: {"loads": loads})
    monkeypatch.setattr("sys.argv", ["watchtower", "run", str(tmp_path), "fake"])
    assert cli.main() == 0 and len(calls) == 2


def test_workflows_stay_locked_down():
    for f in [*(ROOT / ".github").rglob("*.yml")]:
        s = f.read_text()
        for u in re.findall(r"uses: (\S+)", s):
            assert u.startswith("./") or re.search(r"@[0-9a-f]{40}$", u), f"{f.name}: {u} is not an exact version"
        assert len(re.findall(r"uses: actions/checkout", s)) == s.count("persist-credentials: false"), f"{f.name}: a checkout leaves its key on disk"
        for block in re.findall(r"run: (?:\|\n((?: {10,}.*\n)+)|(.*))", s):
            assert "${{ inputs." not in "".join(block), f"{f.name}: typed input goes straight into a command"

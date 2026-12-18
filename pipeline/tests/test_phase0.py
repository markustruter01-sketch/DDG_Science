import json
from datetime import datetime, timezone

import pandas as pd
import pytest

from watchtower import budget as budget_mod
from watchtower.checks import IngestCheckFailed, require_pass, run_checks
from watchtower.cli import sources_export, verification_queue
from watchtower.experiments import RegistrationError, record_result, register, variant_count
from watchtower.experiments import load as load_reg
from watchtower.ledger import LedgerError, append, verify, verify_against_digests, write_digest
from watchtower.provenance import stamp
from watchtower.status import write as write_status
from watchtower.series import SignalSeries
from watchtower.sources import LicenceBlocked, registry, require_loadable


# ---------- registry and licence guard ----------

def test_registry_loads_and_is_valid():
    sources, platforms = registry.load()
    assert len(sources) >= 30 and "opera_disp_s1" in sources and "github_actions" in platforms


def test_unknown_licence_blocks_loader():
    sources, _ = registry.load()
    unknown = next(s.id for s in sources.values() if s.licence_class == "UNKNOWN")
    with pytest.raises(LicenceBlocked):
        require_loadable(unknown, sources)


def test_owner_decision_unblocks_unknown_licence_only():
    s = registry.load()[0]["ngl_gps"]
    assert s.licence_class == "UNKNOWN" and s.owner_terms and s.raw_redistribution is False
    assert not any("licence" in b for b in s.loader_blockers(commercial=False))


def test_unlisted_source_blocked():
    with pytest.raises(LicenceBlocked):
        require_loadable("not_a_source")


def test_commercial_flag_blocks_non_commercial():
    s = registry.load()[0]["open_meteo"]
    assert s.loader_blockers(commercial=False) == []
    assert any("NON-COMMERCIAL" in b for b in s.loader_blockers(commercial=True))
    assert "open_meteo" in registry.commercial_loss_report(registry.load()[0])


def test_invalid_row_rejected(tmp_path):
    p = tmp_path / "r.yaml"
    p.write_text("sources:\n - {id: x, name: X}\n")
    with pytest.raises(registry.RegistryError):
        registry.load(p)


def test_exports_cover_every_source():
    sources, _ = registry.load()
    exp = sources_export()
    assert {s["id"] for s in exp["sources"]} == set(sources)
    q = verification_queue()
    for s in sources.values():
        assert s.id in q


# ---------- budget guard ----------

def test_budget_stops_before_limit(tmp_path):
    b = budget_mod.Budget(tmp_path / "b.json", margin=0.9)
    now = datetime(2026, 12, 18, tzinfo=timezone.utc)
    b.spend("asf_hyp3", "credits", 7000, now)
    with pytest.raises(budget_mod.BudgetExceeded):
        b.spend("asf_hyp3", "credits", 300, now)  # 7300 > 7200 (90% of 8000)
    assert budget_mod.Budget(tmp_path / "b.json", margin=0.9).state["asf_hyp3"]["month|2026-12"] == 7000
    b.spend("asf_hyp3", "credits", 300, datetime(2027, 1, 1, tzinfo=timezone.utc))  # new month


def test_budget_per_query_limit(tmp_path):
    b = budget_mod.Budget(tmp_path / "b.json", margin=1.0)
    with pytest.raises(budget_mod.BudgetExceeded):
        b.spend("usgs_earthquakes", "events", 20001)


# ---------- ingest checks ----------

def _df():
    return pd.DataFrame({"station": ["A", "B"], "date": ["2026-01-01", "2026-01-02"], "up_mm": [1.0, 2.0]})


def test_checks_pass_on_clean_data():
    r = require_pass(run_checks(_df(), "t", key=["station", "date"], date_col="date", numeric_cols=["up_mm"]))
    assert r.rows == 2 and r.passed


def test_checks_fail_on_bad_number_duplicate_and_shape_change():
    df = _df()
    df["up_mm"] = df["up_mm"].astype(object)
    df.loc[1, "up_mm"] = "N/A"
    r = run_checks(df, "t", numeric_cols=["up_mm"])
    assert not r.passed
    dup = pd.concat([_df(), _df()])
    assert not run_checks(dup, "t", key=["station", "date"]).passed
    prev = run_checks(_df(), "t").to_dict()
    renamed = _df().rename(columns={"up_mm": "up"})
    with pytest.raises(IngestCheckFailed):
        require_pass(run_checks(renamed, "t", previous=prev))


def test_checks_flag_newly_empty_column():
    prev = run_checks(_df(), "t").to_dict()
    df = _df()
    df["up_mm"] = None
    assert any("completely empty" in f for f in run_checks(df, "t", previous=prev).failures)


# ---------- series shape ----------

def test_series_rules():
    SignalSeries("s", "ngl_gps", "gps_position", "mm", ("2026-01-01", "2026-01-02"), (1.0, None))
    with pytest.raises(ValueError):
        SignalSeries("s", "ngl_gps", "gps_position", "mm", ("2026-01-02", "2026-01-02"), (1.0, 2.0))
    with pytest.raises(ValueError):
        SignalSeries("s", "egms", "los_displacement", "mm", ("2026-01-01",), (1.0,))


# ---------- ledger: tamper test ----------

def _entry(i):
    return {"site_id": f"s{i}", "detector_version": "v0", "decision": "quiet",
            "data_available_at": "2026-12-18T00:00:00+00:00"}


def test_ledger_chain_and_tamper(tmp_path):
    p = tmp_path / "l.jsonl"
    for i in range(3):
        append(p, _entry(i))
    assert verify(p)[0] == 3
    lines = p.read_text().splitlines()
    e = json.loads(lines[1])
    e["payload"]["decision"] = "alert"            # alter a past decision
    p.write_text("\n".join([lines[0], json.dumps(e, sort_keys=True), lines[2]]) + "\n")
    with pytest.raises(LedgerError):
        verify(p)
    with pytest.raises(LedgerError):
        append(p, _entry(9))                      # cannot build on a broken chain


def test_ledger_removal_and_rewrite_detected(tmp_path):
    p, d = tmp_path / "l.jsonl", tmp_path / "digests"
    for i in range(3):
        append(p, _entry(i))
    write_digest(p, d, datetime(2026, 12, 18, tzinfo=timezone.utc))
    append(p, _entry(3))
    assert verify_against_digests(p, d) == 1
    lines = p.read_text().splitlines()
    p.write_text("\n".join(lines[:1] + lines[2:]) + "\n")   # delete an entry
    with pytest.raises(LedgerError):
        verify(p)
    p.unlink()                                               # rewrite history from scratch
    for i in range(4):
        append(p, {**_entry(i), "decision": "alert"})
    assert verify(p)[0] == 4                                 # internally consistent...
    with pytest.raises(LedgerError):
        verify_against_digests(p, d)                         # ...but the committed digest catches it


def test_ledger_rejects_bad_entry(tmp_path):
    with pytest.raises(LedgerError):
        append(tmp_path / "l.jsonl", {"site_id": "s"})


# ---------- experiment registry ----------

SPEC = {"id": "reg-0001", "idea": "speed-change", "hazard": "landslide", "detector_version": "v0",
        "thresholds": {"k": 3}, "suite_set": "none", "held_out_split": "none",
        "primary_measure": "detection rate at fixed false-alarm budget", "pass_bar": "n/a",
        "description": "test fixture"}


def test_registration_lock_and_single_result(tmp_path):
    register(tmp_path, SPEC)
    with pytest.raises(RegistrationError):
        register(tmp_path, SPEC)
    record_result(tmp_path, "reg-0001", {"passed": False})
    with pytest.raises(RegistrationError):
        record_result(tmp_path, "reg-0001", {"passed": True})
    register(tmp_path, {**SPEC, "id": "reg-0002"})
    assert variant_count(tmp_path, "speed-change") == 2


def test_registration_edit_after_lock_detected(tmp_path):
    register(tmp_path, SPEC)
    f = tmp_path / "reg-0001.json"
    reg = json.loads(f.read_text())
    reg["spec"]["thresholds"]["k"] = 2
    f.write_text(json.dumps(reg))
    with pytest.raises(RegistrationError):
        load_reg(tmp_path, "reg-0001")


# ---------- provenance and status file ----------

def test_stamp():
    rec = stamp({"type": "dummy"}, sources=[], how="DUMMY")
    assert rec["provenance"]["how"] == "DUMMY"
    with pytest.raises(ValueError):
        stamp({}, sources=[], how="GUESS")


def test_status_file(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_RUN_ID", "42")
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    out = write_status(tmp_path / "s" / "status.json", datetime(2026, 12, 18, tzinfo=timezone.utc))
    on_disk = json.loads((tmp_path / "s" / "status.json").read_text())
    assert on_disk == out
    assert out["counters"] is None and out["run_url"] == "https://github.com/o/r/actions/runs/42"
    assert out["generated_at"].startswith("2026-12-18")

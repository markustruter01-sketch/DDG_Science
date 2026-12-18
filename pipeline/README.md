# DDG Science pipeline (package: watchtower)

Python pipeline that runs on GitHub Actions. The dashboard (Replit) only displays its results.

    cd pipeline && pip install -e ".[test]"
    watchtower validate        # check the source registry
    watchtower queue           # what must be verified before each loader is written
    watchtower sources-json    # export for the dashboard Sources page
    watchtower licence-report  # what a commercial flag would switch off
    watchtower ledger-verify   # run from repo root
    pytest -q

Rules live in the project handoff. Key ones enforced in code here:
- No loader for a source unless its registry row is VERIFIED, licensed, and has no open checks.
- Budget guard stops before a free limit is crossed.
- Ingest checks fail loudly; nothing is cleaned silently.
- A registration is locked before a test and takes exactly one result.
- The forward ledger is append-only and hash-chained; daily digests are committed.

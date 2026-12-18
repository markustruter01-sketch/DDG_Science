"""Source registry: load, validate, and answer 'may we load this source?'."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from watchtower import project_flags

REGISTRY_PATH = Path(__file__).with_name("registry.yaml")

LICENCE_CLASSES = {"ANY-USE", "ATTRIBUTION", "SHARE-ALIKE", "NON-COMMERCIAL", "ON-REQUEST", "UNKNOWN"}
LABELS = {"VERIFIED", "REVIEW", "UNCHECKED"}
TIERS = {"T1", "T2", "T3"}
ROLES = {"series", "labels", "signal"}
USES = {"suites", "labels", "crosscheck", "benchmark", "context"}
HAZARDS = {"landslide", "volcano", "subsidence", "glacier", "dam"}
REQUIRED = ("id", "name", "provider", "role", "hazards", "gives", "coverage", "span", "access",
            "login_secrets", "licence_class", "licence_note", "tier", "uses", "label", "open_checks", "urls")


class RegistryError(ValueError):
    pass


class LicenceBlocked(PermissionError):
    pass


@dataclass(frozen=True)
class Limit:
    amount: float
    unit: str
    per: str


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    provider: str
    role: str
    hazards: tuple[str, ...]
    gives: str
    coverage: str
    span: str
    access: str
    login_secrets: tuple[str, ...]
    licence_class: str
    licence_note: str
    tier: str
    uses: tuple[str, ...]
    label: str
    open_checks: tuple[str, ...]
    urls: tuple[str, ...]
    limits: tuple[Limit, ...] = field(default=())
    owner_terms: str = ""            # owner's written decision where the source states no licence
    raw_redistribution: bool = True  # False = never publish this source's raw values


    def loader_blockers(self, commercial: bool) -> list[str]:
        """Every reason a loader may not be written or run for this source. Empty = allowed."""
        reasons = []
        if self.label != "VERIFIED":
            reasons.append(f"catalogue label is {self.label}, not VERIFIED")
        if self.licence_class == "UNKNOWN" and not self.owner_terms:
            reasons.append("licence class UNKNOWN and no owner decision recorded")
        if commercial and self.licence_class == "NON-COMMERCIAL":
            reasons.append("project is commercial and source is NON-COMMERCIAL")
        reasons += [f"open check: {c}" for c in self.open_checks]
        return reasons


def _limits(raw: list | None) -> tuple[Limit, ...]:
    return tuple(Limit(float(x["amount"]), str(x["unit"]), str(x["per"])) for x in (raw or []))


def _check_set(src_id: str, name: str, values, allowed: set) -> None:
    bad = set(values) - allowed
    if bad:
        raise RegistryError(f"{src_id}: bad {name} {sorted(bad)}")


def load(path: Path = REGISTRY_PATH) -> tuple[dict[str, Source], dict[str, dict]]:
    """Return (sources by id, platforms by id). Raises RegistryError on any invalid row."""
    raw = yaml.safe_load(path.read_text())
    sources: dict[str, Source] = {}
    for row in raw.get("sources", []):
        missing = [k for k in REQUIRED if k not in row]
        if missing:
            raise RegistryError(f"{row.get('id', '?')}: missing {missing}")
        sid = row["id"]
        if sid in sources:
            raise RegistryError(f"duplicate id {sid}")
        _check_set(sid, "licence_class", [row["licence_class"]], LICENCE_CLASSES)
        _check_set(sid, "label", [row["label"]], LABELS)
        _check_set(sid, "tier", [row["tier"]], TIERS)
        _check_set(sid, "role", [row["role"]], ROLES)
        _check_set(sid, "uses", row["uses"], USES)
        _check_set(sid, "hazards", row["hazards"], HAZARDS)
        if not row["uses"]:
            raise RegistryError(f"{sid}: no uses (fails the admission rule)")
        sources[sid] = Source(
            **{k: (tuple(row[k]) if isinstance(row[k], list) else row[k]) for k in REQUIRED},
            limits=_limits(row.get("limits")),
            owner_terms=str(row.get("owner_terms", "")),
            raw_redistribution=bool(row.get("raw_redistribution", True)),
        )
    platforms = {}
    for p in raw.get("platforms", []):
        if p["id"] in platforms or p["id"] in sources:
            raise RegistryError(f"duplicate id {p['id']}")
        platforms[p["id"]] = {**p, "limits": _limits(p.get("limits"))}
    return sources, platforms


def registry_date(path: Path = REGISTRY_PATH) -> str:
    """The date the catalogue facts were last read, as written in registry.yaml."""
    return str(yaml.safe_load(path.read_text())["version"])


def require_loadable(source_id: str, sources: dict[str, Source] | None = None) -> Source:
    """Licence and verification guard. Call at the top of every loader."""
    sources = sources if sources is not None else load()[0]
    if source_id not in sources:
        raise LicenceBlocked(f"{source_id} is not in the source registry")
    src = sources[source_id]
    blockers = src.loader_blockers(bool(project_flags()["commercial"]))
    if blockers:
        raise LicenceBlocked(f"{source_id} blocked: " + "; ".join(blockers))
    return src


def commercial_loss_report(sources: dict[str, Source]) -> list[str]:
    """What would be lost if the project were marked commercial (P2)."""
    return [s.id for s in sources.values() if s.licence_class == "NON-COMMERCIAL"]

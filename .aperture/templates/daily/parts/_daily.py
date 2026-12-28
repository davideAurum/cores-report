"""Shared by the daily template's parts: load the capture named by the `capture` param and refuse one that is not
synthetic. Every refusal reason gives counts only, never a record's content, so nothing from a capture reaches the
report's "Source missing" note or the engine's output.

A capture is accepted only when:
- its path stays inside the repository the report describes;
- header.report_format contains SYNTHETIC (any case);
- records is a non-empty list of objects;
- every record's mrn starts with 999 (the synthetic generator's prefix).
"""
from pathlib import Path

import parts as pt

SEVERITIES = ("Unstable", "Watcher", "Stable")
DEFAULT_CAPTURE = "synthetic/daily.json"


def capture_path() -> str:
    """The capture's path relative to the repository; PartError when it leaves the repository."""
    rel = pt.param("capture", DEFAULT_CAPTURE)
    root = pt.repo()
    p = Path(rel)
    full = (p if p.is_absolute() else root / p).resolve()
    try:
        full.relative_to(root)
    except ValueError:
        raise pt.PartError("the capture must be a file inside the repository the report describes") from None
    return full.relative_to(root).as_posix()


def load() -> tuple[str, dict, list[dict]]:
    """(path, header, records) of a synthetic capture, or PartError with a counts-only reason."""
    path = capture_path()
    data = pt.read_json(path)
    if not isinstance(data, dict):
        raise pt.PartError("refused: the capture is not a JSON object with a header and records")
    header = data.get("header")
    fmt = header.get("report_format") if isinstance(header, dict) else None
    if not isinstance(fmt, str) or "SYNTHETIC" not in fmt.upper():
        raise pt.PartError("refused: the capture's header.report_format does not say SYNTHETIC; "
                           "this template reads synthetic captures only")
    records = data.get("records")
    if not isinstance(records, list) or not records:
        raise pt.PartError("refused: the capture has no records")
    bad_shape = sum(1 for r in records if not isinstance(r, dict))
    if bad_shape:
        raise pt.PartError(f"refused: {bad_shape} of {len(records)} records are not objects")
    bad_mrn = sum(1 for r in records if not str(r.get("mrn") or "").startswith("999"))
    if bad_mrn:
        raise pt.PartError(f"refused: {bad_mrn} of {len(records)} records have an MRN that does not start with 999; "
                           "this template reads synthetic captures only")
    return path, header, records


def vented(r: dict) -> bool:
    return isinstance(r.get("vent"), dict)


def dnr(r: dict) -> bool:
    return "DNR" in str(r.get("code_status") or "").upper()


def severity(r: dict) -> str:
    s = str(r.get("severity") or "").strip().capitalize()
    return s if s in SEVERITIES else "Other"


def unit(r: dict) -> str:
    return str(r.get("unit") or "").strip() or "(no unit)"


def units(records: list[dict]) -> list[str]:
    """The units in the capture, sorted by name."""
    return sorted({unit(r) for r in records})


def by_unit(records: list[dict]) -> dict[str, dict]:
    """{unit: {patients, Unstable, Watcher, Stable, Other, vented, dnr}} for every unit, sorted by name."""
    out = {u: {"patients": 0, **{s: 0 for s in SEVERITIES}, "Other": 0, "vented": 0, "dnr": 0}
           for u in units(records)}
    for r in records:
        c = out[unit(r)]
        c["patients"] += 1
        c[severity(r)] += 1
        c["vented"] += vented(r)
        c["dnr"] += dnr(r)
    return out

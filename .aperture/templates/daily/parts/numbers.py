"""Overview tiles: patients, units, vented, each severity, DNR."""
import parts as pt
import _daily as d


def main():
    _, header, records = d.load()
    n = len(records)
    sev = {s: sum(1 for r in records if d.severity(r) == s) for s in (*d.SEVERITIES, "Other")}
    tiles = [
        (n, "patients", f"capture of {header.get('report_date') or 'unknown date'}"),
        (len(d.units(records)), "units"),
        (sum(d.vented(r) for r in records), "vented", f"of {n}"),
        *[(sev[s], s.lower()) for s in d.SEVERITIES],
        (sum(d.dnr(r) for r in records), "DNR", f"of {n}"),
    ]
    if sev["Other"]:
        tiles.append((sev["Other"], "other severity", "not Unstable, Watcher or Stable"))
    pt.emit(pt.tiles(tiles, name="Census numbers"))


pt.run(main)

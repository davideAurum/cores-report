"""Per-unit counts: patients, each severity, vented and DNR, one row per unit."""
import parts as pt
import _daily as d


def main():
    path, _, records = d.load()
    counts = d.by_unit(records)
    other = any(c["Other"] for c in counts.values())
    head = ["Unit", "Patients", *d.SEVERITIES, *(["Other"] if other else []), "Vented", "DNR"]
    rows = [[u, c["patients"], *[c[s] for s in d.SEVERITIES], *([c["Other"]] if other else []), c["vented"], c["dnr"]]
            for u, c in counts.items()]
    pt.emit(pt.table(head, rows, caption=f"Patients per unit in {path}, units by name ({len(rows)} units).",
                     name="Units table"))


pt.run(main)

"""The census table: one row per patient, in the capture's order."""
import parts as pt
import _daily as d


def num(v):
    s = str(v if v is not None else "").strip()
    return int(s) if s.isdigit() else (s or None)


def main():
    path, _, records = d.load()
    rows = []
    for r in records:
        v = r.get("vent") if d.vented(r) else None
        infusions = (r.get("meds") or {}).get("infusions") or []
        rows.append([r.get("location") or d.unit(r), r.get("patient_name") or "", r.get("mrn") or "",
                     r.get("age") or "", r.get("sex") or "", r.get("code_status") or "", d.severity(r),
                     num(r.get("los_days")), "yes" if v else "no", num(v.get("fio2")) if v else None,
                     num(v.get("peep")) if v else None, len(infusions)])
    pt.emit(pt.table(["Location", "Patient", "MRN", "Age", "Sex", "Code status", "Severity", "LOS (days)", "Vent",
                      "FiO2 (%)", "PEEP", "Infusions"], rows,
                     caption=f"Every patient in {path}, in the capture's order ({len(rows)} rows).",
                     name="Census table"))


pt.run(main)

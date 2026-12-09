# Recipe: daily (Cores Report, synthetic captures only)

Made by `aperture.py new <slug> --from daily [--param capture=synthetic/daily.json] --dir synthetic`, run in Cores Report. The capture is `make_synthetic.py` output; write it and the report into the git-ignored `synthetic/` folder, so `check` can compare the report with its capture.

This template lives in Aperture as `examples/templates/cores-daily/` and is installed in Cores Report as `.aperture/templates/daily/` (the folder name must be `daily`, the template's name).

## Refusals

Every part reads the capture through `parts/_daily.py`, which refuses (and the part shows "Source missing" with a counts-only reason) when:

- the capture path leaves the repository;
- `header.report_format` does not say SYNTHETIC;
- `records` is missing or empty, or holds something other than objects;
- any record's `mrn` does not start with 999.

Never point `capture` at a real CORES capture or anything under `reports/`. A refused report is not a report to fix by hand: make a synthetic capture and create it again.

## Already filled (do not rewrite)

Each sits in a `<div data-part="...">` wrapper whose elements record the capture's fingerprint; `check` says `changed` when the capture changes after the report was made.

- **Overview tiles** (`numbers`): patients, units, vented, Unstable, Watcher, Stable, DNR (and "other severity" when a record has none of the three).
- **Census** (`census`): one row per patient in the capture's order: location, name, MRN, age, sex, code status, severity, length of stay, vent yes or no with FiO2 and PEEP, number of infusions.
- **Units** (`units`, `severity`): patients, each severity, vented and DNR per unit; the severity-by-unit figure (three panels on one scale) with its values table.

## What you write

- **Overview**: the bottom line in a sentence: how many patients, how many Unstable and where. Base it on the tiles; don't repeat them.
- **Units**: optionally, one sentence after the figure on which unit carries the load.
- **Assessment**: replace the lead. Say that the capture is synthetic (made-up patients), what the census does not show (no trends, one capture), and anything odd in the counts.
- **Actions**: usually none for a synthetic trial; say so.

Write no patient detail beyond what the parts already show. Check the numbers you quote against the tiles and tables; they are the record. Then `check`. Do not `log` or publish a report made from Cores data.

"""Render parsed CORES data (from cores_parse.py) as a filterable, sortable, printable HTML table.

Usage:
  python cores_report.py "CORES report 281 2026-09-16 0715.html" [out.html] [--letter|--legal] [--portrait] [--bw]   # parse + render
  python cores_report.py data.json [out.html] [--letter|--legal] [--portrait] [--bw]                                   # from saved JSON
--letter / --legal start the report on that paper (legal unless told), --portrait in portrait, --bw in black and white
(all can be changed in its control deck). Units listed in unit_locations.json appear in the optional Building legend.

Each patient is a block: Snapshot (location & team chips, identity, allergies, Admission, Patient summary, Tasks,
Situational Awareness, in two columns) | Data (Vitals · Vent · Volume · Labs · Lines) | Meds | Notes (typed, else blank
for handwriting). Click a column header to sort; use the control deck or floating status rail to filter. Hidden patients
are not printed. Designed for ~1000 px (letter landscape) and up. The Paper switches pick letter or legal, landscape or
portrait; Optimize widths picks the column widths that fit the shown patients on the fewest pages.
The "Inspect" toggle shows the glossary name of any element on hover (names per REPORT_GLOSSARY.md).
Opening the result with #print on the end of its URL brings up the print dialog at once (cores.py uses this).
"""
import datetime
import hashlib
import html
import json
import os
import re
import sys
import zlib

# Which version of this file made a Daily Report, for which paper and whether black and white (written into its <head>).
# cores.py re-renders a report made by any other version, or for other paper or B&W than its "orientation" and
# "black_and_white" settings, before it opens, prints or PDFs it, so an old report gets what was added since (the Paper
# switch, say) and a changed setting applies to it too.
# The unit locations file is part of the version too, so a report re-renders when a location is added or corrected.
UNIT_LOCATIONS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'unit_locations.json')


def _read(path):
    try:
        with open(path, 'rb') as fh:
            return fh.read().replace(b'\r\n', b'\n')
    except OSError:
        return b''


RENDERER = hashlib.sha1(_read(__file__) + _read(UNIT_LOCATIONS_FILE)).hexdigest()[:12]

# Paper a Daily Report prints on: (width, height) in inches, portrait. Each has its own saved column widths.
PAPERS = {'letter': (8.5, 11), 'legal': (8.5, 14)}
DEFAULT_PAPER = 'legal'
# Default column widths, in % of the printed table. The Data column starts at the narrowest width that, printed, keeps
# Volume and Labs side by side (the .duo container query switches at 352 px of content; 364 px with the cell's
# padding and border, measured with CORES's two days of I&O). The others share the rest in these proportions.
DATA_MIN_PX = 366   # 364 in print; 366 on screen, where cells have 1 px more padding a side
COL_SHARES = [28, None, 20.5, 11.5]   # Snapshot, Data, Meds, Notes (Meds wide enough for two 140 px med-list columns)


def default_widths(paper, orient):
    """['15.95%', …] for this paper and orientation: Data at DATA_MIN_PX of the printable width (rounded up to
    0.5%), the rest in COL_SHARES' proportions."""
    w, h = PAPERS[paper]
    page = ((h if orient == 'landscape' else w) - .6) * 96          # less the .3in margins, in CSS px
    data = -(-DATA_MIN_PX * 200 // page) / 2
    rest = sum(x for x in COL_SHARES if x)
    return [f'{data:g}%' if x is None else f'{round(x * (100 - data) / rest, 2):g}%' for x in COL_SHARES]


def renderer_meta(orient, bw=False, paper=DEFAULT_PAPER):
    return f'<meta name="cores-renderer" content="{RENDERER} {paper} {orient}{" bw" if bw else ""}">'


def load_unit_locations(path=UNIT_LOCATIONS_FILE):
    """{UNIT: (location, verified)} from unit_locations.json, unit names upper-cased; entries with no location are left
    out. A missing file means no locations; a broken one raises ValueError naming the file."""
    raw = _read(path)
    if not raw:
        return {}
    try:
        units = json.loads(raw.decode('utf-8-sig')).get('units', {})
    except (ValueError, AttributeError) as ex:
        raise ValueError(f'{os.path.basename(path)} is not valid: {ex}')
    out = {}
    for unit, v in units.items():
        loc, ok = (v.get('location', ''), v.get('verified', False)) if isinstance(v, dict) else (v, True)
        if str(loc or '').strip():
            out[unit.strip().upper()] = (str(loc).strip(), bool(ok))
    return out


def unit_location(locs, unit):
    """The location text for a unit, with ' ?' after one not yet confirmed; '' when unknown."""
    loc, ok = locs.get((unit or '').strip().upper(), ('', True))
    return loc + ('' if ok or not loc else ' ?')


# Lab panels in fishbone order; each renders as analyte header row, current row, prior row.
LAB_PANELS = [
    ('CBC', [('WBC', 'wbc'), ('Hgb', 'hgb'), ('Hct', 'hct'), ('Plt', 'plt')]),
    ('Chem', [('Na', 'na'), ('K', 'k'), ('Cl', 'cl'), ('CO2', 'co2'), ('BUN', 'bun'), ('Cr', 'creatinine'), ('Glu', 'glucose')]),
    ('', [('Ca', 'ca'), ('Mg', 'mg'), ('Phos', 'phos'), ('Lact', 'lactate')]),
    ('Coag', [('PT', 'pt'), ('PTT', 'ptt'), ('INR', 'inr')]),
    ('LFT', [('TP', 'total_protein'), ('Alb', 'albumin'), ('TBili', 'total_bili'), ('DBili', 'direct_bili'),
             ('AST', 'ast'), ('ALT', 'alt'), ('AlkP', 'alk_phos')]),
]
# Adult reference ranges for flagging labs (inclusive). Sex-specific entries are {'M': (lo, hi), 'F': (lo, hi)}.
# Standard textbook ranges in the units CORES prints; UAB's own lab ranges may differ slightly.
LAB_RANGES = {
    'wbc': (4.0, 11.0), 'hgb': {'M': (13.5, 17.5), 'F': (12.0, 16.0)}, 'hct': {'M': (41, 53), 'F': (36, 46)}, 'plt': (150, 400),
    'na': (135, 145), 'k': (3.5, 5.1), 'cl': (98, 107), 'co2': (22, 29), 'bun': (7, 20),
    'creatinine': {'M': (0.7, 1.3), 'F': (0.6, 1.1)}, 'glucose': (70, 110),
    'ca': (8.5, 10.5), 'mg': (1.7, 2.4), 'phos': (2.5, 4.5), 'lactate': (0.5, 2.0),
    'pt': (11.0, 13.5), 'ptt': (25, 35), 'inr': (0.8, 1.2),
    'total_protein': (6.0, 8.3), 'albumin': (3.5, 5.0), 'total_bili': (0.1, 1.2), 'direct_bili': (0.0, 0.3),
    'ast': (10, 40), 'alt': (7, 56), 'alk_phos': (40, 120),
}


def lab_flag(key, value, sex=''):
    """'up' / 'down' / '' for a lab value against LAB_RANGES (sex-specific where defined)."""
    rng = LAB_RANGES.get(key)
    if isinstance(rng, dict):
        rng = rng.get((sex or '').upper()[:1]) or rng.get('M')
    v = num(value)
    if rng is None or v is None:
        return ''
    return 'up' if v > rng[1] else 'down' if v < rng[0] else ''


# Normal ranges for red-flagging vitals (inclusive). Temp is Fahrenheit as CORES prints it.
VITAL_NORMAL = {'temp': (97.0, 100.3), 'temp_c': (36.1, 37.9), 'hr': (60, 100), 'rr': (12, 20), 'spo2': (92, 100), 'sbp': (90, 140), 'dbp': (60, 90), 'map': (65, 105)}
# Vent block, split into what the clinician set and what the ventilator measured
VENT_SETTINGS = [('set_rate', 'Rate'), ('vt_set', 'VT'), ('fio2', 'FiO2'), ('peep', 'PEEP'), ('psv', 'PSV'), ('ie_ratio', 'I:E')]
VENT_MEASURED = [('vt_measured', 'VT'), ('vt_spont', 'VT spont'), ('minute_volume_spont', 'MV spont'),
                 ('mean_airway_pressure', 'Paw'), ('static_compliance', 'Cstat')]
MED_SECTIONS = [('infusions', 'Infusions'), ('antibiotics', 'Antibiotics'), ('scheduled', 'Scheduled'), ('prn', 'PRN')]
SEV_CLASS = {'watcher': 'sev-watch', 'unstable': 'sev-unstable', 'stable': 'sev-stable'}
SEV_RANK = {'unstable': 0, 'watcher': 1, 'stable': 2}
# Location block outline and text color per unit, each at least 4.5:1 on white and on the #fafafa of every other patient.
# Thirteen hues are about as many as stay apart at a glance; the unit's name is on the chip either way. The first is UAB
# Green, the report's own color, so the home unit's chips match the headings; the third is UAB Medicine's Healing Teal.
UNIT_PALETTE = ['#1a5632', '#b34700', '#007580', '#ad1457', '#8a6d00', '#6a1b9a', '#0277bd', '#1f4e79', '#c92a63', '#6d4c41',
                '#557700', '#c62828', '#7e57c2']
# Units that always get the same color. Any other unit gets a color no other unit on the report has, starting from one
# picked from its name; which one it ends up with depends on the other units that day.
UNIT_PINNED = {'MICU': 0, 'MCCU': 1, 'CCU': 2, 'ICVU': 3, 'NICU': 4, 'BMT': 5, 'UED': 6}


def unit_colors(units):
    """{unit: color} for the units in one report, no two alike while the palette lasts."""
    n = len(UNIT_PALETTE)
    slot = {u: UNIT_PINNED[u] for u in units if u in UNIT_PINNED}
    loose = [i for i in range(n) if i not in UNIT_PINNED.values()]
    for u in sorted(set(units) - set(slot)):
        h = zlib.crc32(u.encode())
        k = h % len(loose)
        # a pinned unit's color is free on a day that unit has no patients
        free = [i for i in loose[k:] + loose[:k] + sorted(UNIT_PINNED.values()) if i not in slot.values()]
        slot[u] = free[0] if free else loose[k]  # past thirteen units, share a color, but never a pinned unit's
    return {u: UNIT_PALETTE[i] for u, i in slot.items()}


# Toggleable parts of the page, grouped for the Sections menu. Names are the data-name attributes in the markup;
# entries ending in ' column' hide a whole column (header, cells and width).
SECTIONS = [
    ('Snapshot', ['Team chip', 'Location block', 'Severity chip', 'Isolation tag', 'Patient name', 'MRN', 'Date of birth',
                  'Code status', 'Custom fields', 'Allergy / Diet block', 'Allergies', 'Diet', 'TF', 'Restraints']),
    ('Hospital Summary', ['Admission', 'Admit diagnosis', 'Admit date', 'Length of stay', 'Patient summary', 'Status lines']),
    ('Vitals', ['Vitals', 'O2 delivery', 'Ventilation', 'Vent settings', 'Vent measurements', 'Blood gas',
                'Volume', 'Volume chart', 'Net I&O since admission', 'Tubes / Lines / Drains']),
    ('Labs', ['Labs', 'CBC fishbone', 'Coags fishbone', 'BMP fishbone', 'Ca/Mg/Phos fishbone', 'LFT fishbone', 'Other labs',
              'Trends', 'Glucose trend', 'Lactic acid trend']),
    ('Meds', ['Infusions', 'Antibiotics', 'Scheduled', 'PRN']),
    ('Tasks', ['Tasks', 'Situational Awareness']),  # these and Hospital Summary's are in the Snapshot now
    ('Columns', ['Snapshot column', 'Vitals column', 'Meds column', 'Notes column']),
]
# Parts of each container: when every part is hidden the container disappears too (applied bottom-up).
COLPARTS = {
    'Admission': ['Admit diagnosis', 'Admit date', 'Length of stay'],
    'Allergy / Diet block': ['Allergies', 'Diet', 'TF', 'Restraints'],
    'Vitals': ['Temperature', 'Heart rate', 'Blood pressure', 'Respiratory rate', 'SpO2', 'O2 delivery', 'GCS'],
    'Ventilation': ['Vent settings', 'Vent measurements', 'Blood gas'],
    'Volume': ['Volume chart', 'Net I&O since admission'],
    'Trends': ['Glucose trend', 'Lactic acid trend'],
    'Labs': ['CBC fishbone', 'Coags fishbone', 'BMP fishbone', 'Ca/Mg/Phos fishbone', 'LFT fishbone', 'Other labs', 'Trends'],
    'Snapshot column': ['Team chip', 'Location block', 'Severity chip', 'Isolation tag', 'Patient name', 'MRN', 'Date of birth',
                        'Code status', 'Custom fields', 'Allergy / Diet block', 'Admission', 'Patient summary', 'Status lines',
                        'Tasks', 'Situational Awareness'],
    'Vitals column': ['Vitals', 'Ventilation', 'Volume', 'Labs', 'Tubes / Lines / Drains'],
    'Meds column': ['Infusions', 'Antibiotics', 'Scheduled', 'PRN'],
}
CHILDREN = {c for k, v in COLPARTS.items() if not k.endswith(' column') for c in v}

CSS = """
/* UAB Medicine brand (dpo.uab.edu/brandguide/uab-medicine): UAB Green #1a5632 (Pantone 357) is the primary color and
   Healing Teal #007580 (7714) the secondary; Trust Teal #68c6b8 and its tints are the only accents (used with the green,
   never alone, well under the guide's 10%), the grays are the guide's neutrals, and there is no gold. Type is Aktiv Grotesk
   where it is installed (an Adobe font), else the guide's substitute Arial. Clinical signals keep their own colors: red
   for an abnormal value or an allergy, amber for a Watcher, the unit palette for location chips, the team palette for team
   chips. B&W rules at the end take all of it back to black. */
:root{--ink:#1c1c1c;--mute:#6b6b6b;--line:#d1d3d4;--band:#f1f2f2;
 --uab-green:#1a5632;--teal:#007580;--trust:#68c6b8;--teal-30:#c0e4da;--teal-10:#e2f2ec;--lair:#033319;
 --accent:var(--uab-green);--alert:#d00000;--watch:#e08a00;--unstable:#b00020;--stable:var(--uab-green)}
*{box-sizing:border-box}
body{margin:0;padding:12px 16px;font:10.5px/1.3 "Aktiv Grotesk","Aktiv Grotesk Corp",Arial,sans-serif;color:var(--ink);background:#fff}
h1{font-size:17px;line-height:1.2;margin:0;font-weight:600}
/* Report header: a UAB Green band, the title in white and the team in a teal tint, a Healing Teal rule under it (printed in
   color too; black on white in B&W); on screen the categorized control deck attaches directly underneath */
.rpt-head{display:flex;justify-content:space-between;align-items:flex-end;gap:12px;background:var(--uab-green);color:#fff;border-bottom:3px solid var(--teal);border-radius:4px 4px 0 0;padding:8px 12px;margin-bottom:0;print-color-adjust:exact;-webkit-print-color-adjust:exact}
.rpt-head .eyebrow{font-size:9px;font-weight:700;letter-spacing:1.2px;text-transform:uppercase;color:var(--teal-30);margin-bottom:2px}
.rpt-head .team{color:var(--teal-30)}
.rpt-head .meta{flex:none;color:rgba(255,255,255,.88);text-align:right;font-size:9.5px;line-height:1.4} .rpt-head .meta b{color:#fff}
.conf{font-weight:600;color:rgba(255,255,255,.88);letter-spacing:.3px;font-size:9.5px;margin-top:2px}
/* Categorized control deck attached beneath .rpt-head: Filter & Sort, View & Content, Page & Print */
.toolbar{background:#f5faf8;border:1px solid var(--teal-30);border-top:0;border-radius:0 0 4px 4px;margin-bottom:8px;font-size:10.5px}
.toolbar .cband{display:flex;align-items:center;gap:8px;padding:3.5px 10px}
.toolbar .cband + .cband{border-top:1px solid #d7ece5}
.toolbar .ctag{flex:none;width:84px;font-size:8.5px;font-weight:700;letter-spacing:.65px;text-transform:uppercase;color:var(--uab-green);user-select:none}
.toolbar .cflow{display:flex;flex-wrap:wrap;gap:4px 6px;align-items:center;flex:1 1 auto;min-width:0}
.toolbar .csep{width:1px;height:14px;background:var(--teal-30);flex:none}
.toolbar .cpush{margin-left:auto;display:flex;flex-wrap:nowrap;align-items:center;gap:6px;flex:none}
.toolbar label{display:inline-flex;align-items:center;gap:3px;color:var(--mute);white-space:nowrap;flex:none}
.toolbar label.chk{color:var(--ink);cursor:pointer;padding:1px 5px;border:1px solid transparent;border-radius:3px}
.toolbar label.chk:hover{background:rgba(26,86,50,.05)}
.toolbar input[type=search]{width:165px;min-width:110px;flex:0 1 165px;padding:2px 6px;border:1px solid var(--line);border-radius:3px;font:inherit;background:#fff}
.toolbar input[type=number]{width:44px;padding:1.5px 4px;border:1px solid var(--line);border-radius:3px;font:inherit;background:#fff}
.toolbar select{field-sizing:content;min-width:46px;max-width:145px;padding:1.5px 4px;border:1px solid var(--line);border-radius:3px;font:inherit;background:#fff;color:var(--ink)}
.toolbar .cband:first-child select{max-width:145px} .toolbar #f-sev,.toolbar #f-o2{max-width:92px}
.toolbar button{flex:none;padding:2px 7px;border:1px solid var(--line);border-radius:3px;background:#fff;color:var(--ink);font:inherit;cursor:pointer;white-space:nowrap;transition:border-color .12s,background-color .12s}
.toolbar button:hover:not(:disabled){border-color:var(--uab-green)}
.toolbar button:disabled{opacity:.45;cursor:default}
.toolbar button.tbtn.on{background:var(--teal-10);border-color:var(--teal);color:var(--lair);font-weight:600}
.toolbar #reset.active{border-color:var(--teal);color:var(--teal);font-weight:600}
.toolbar #print{background:var(--uab-green);color:#fff;border-color:var(--uab-green);font-weight:600;padding:2px 11px}
.toolbar #print:hover{background:var(--lair)}
.toolbar #unhide[hidden]{display:none}
.toolbar input:focus-visible,.toolbar select:focus-visible,.toolbar button:focus-visible,.secmenu summary:focus-visible{outline:2px solid var(--uab-green);outline-offset:1px}
.secmenu{position:relative;flex:none} .secmenu summary{list-style:none;padding:2px 7px;border:1px solid var(--line);border-radius:3px;background:#fff;cursor:pointer;user-select:none;white-space:nowrap}
.secmenu summary:hover{border-color:var(--uab-green)}
.secmenu summary.has-hid{background:var(--teal-10);border-color:var(--teal);color:var(--lair);font-weight:600}
.secmenu summary::-webkit-details-marker{display:none}
.secmenu .menu{position:fixed;left:8px;right:8px;top:60px;z-index:25;background:#fff;border:1px solid var(--line);border-radius:4px;box-shadow:0 4px 14px rgba(0,0,0,.18);padding:8px 10px;display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:4px 14px;max-height:calc(100vh - 104px);overflow:auto;max-width:1100px;margin:0 auto}
.secmenu .grp{margin-bottom:6px} .secmenu .grp-t{font-weight:700;color:var(--accent);margin-bottom:2px;border-bottom:2px solid var(--teal)}
.secmenu label{display:block;color:var(--ink);white-space:nowrap;padding:1px 0} .secmenu label.sub{padding-left:14px;color:var(--mute)} .secmenu label input{margin:0 4px 0 0;vertical-align:-1px}
.secmenu .menu-foot{grid-column:1/-1;border-top:1px solid var(--line);padding-top:6px} .secmenu .menu-foot button{padding:2px 8px;border:1px solid var(--line);border-radius:3px;background:#fff;font:inherit;cursor:pointer}
/* saved views: a profile <select>, Save, and a small menu with the rest */
.secmenu .pmenu{position:absolute;left:0;top:calc(100% + 4px);z-index:20;background:#fff;border:1px solid var(--line);border-radius:4px;box-shadow:0 4px 14px rgba(0,0,0,.18);padding:6px 8px;display:flex;flex-direction:column;gap:4px;width:220px}
.secmenu .pmenu button{text-align:left} .secmenu .pmenu .note{color:var(--mute);border-top:1px solid var(--line);padding-top:4px;white-space:normal}
table.rpt{width:100%;border-collapse:collapse;table-layout:fixed}
.rpt > thead > tr > th,.rpt > tbody > tr > td{border:1px solid var(--line);padding:4px 6px;vertical-align:top;text-align:left;overflow:hidden}
/* column headers: a UAB Green band (repeated on every printed page), white text, the sort arrow in a teal tint */
.rpt thead th{background:var(--uab-green);color:#fff;border-color:var(--uab-green);font-weight:600;letter-spacing:.2px;position:sticky;top:0;z-index:1;user-select:none;white-space:nowrap;print-color-adjust:exact;-webkit-print-color-adjust:exact}
.rpt thead th + th{border-left-color:rgba(255,255,255,.35)}
.rpt thead th[data-key]{cursor:pointer} .rpt thead th[data-key]:hover{background:var(--lair)}
.rpt thead th .dir{color:var(--teal-30);font-size:9px;margin-left:3px}
.rpt thead th .rz{position:absolute;top:0;right:-4px;width:8px;height:100%;cursor:col-resize;z-index:2}
.rpt thead th .rz:hover,.rpt thead th .rz.on{background:var(--trust);opacity:.9}
body.resizing{cursor:col-resize;user-select:none}
.rpt > tbody.blk:nth-of-type(even) > tr > td{background:#fafafa}
.rpt > tbody.blk > tr.main > td{border-bottom:0}
.rpt > tbody.blk{border-bottom:2px solid var(--accent)}
.rpt > tbody.hide{display:none}
/* Chip line (.ptchips): Team chip left, Location block next (matched height & 2px stroke), then Severity chip and Isolation chip to the right */
.pthead{display:flex;flex-direction:column;align-items:flex-start;gap:3px;margin-bottom:3px}
.ptchips{display:flex;flex-wrap:wrap;align-items:center;gap:4px;width:100%;min-width:0}
.ptflags{display:inline-flex;align-items:center;gap:4px;flex:none}
.ptflags:empty{display:none}
.pthead .name{min-width:0;margin:0;line-height:1.18;overflow-wrap:break-word} .pthead .name > span{display:block}
.bedchip,.teamchip{height:28px;padding:1px 5px;border:2px solid var(--unit,var(--mute));border-radius:4px;text-align:center;line-height:1.08;font-weight:700;display:inline-flex;flex-direction:column;justify-content:center;align-items:center;print-color-adjust:exact;-webkit-print-color-adjust:exact}
.bedchip{flex:none;min-width:44px;color:var(--unit,var(--mute));background:#fff}
.bedchip .u,.teamchip .tc-ey{display:block;font-size:8px;font-weight:700;letter-spacing:.35px;text-transform:uppercase;line-height:1.08;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%}
.bedchip .rb,.teamchip .tc-val{display:block;font-size:10.5px;font-weight:700;line-height:1.12;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%}
.teamchip{flex:0 1 auto;min-width:44px;max-width:84px;border-color:var(--tc,var(--teal));background:color-mix(in srgb,var(--tc,var(--teal)) 8%,#fff);color:var(--tc,var(--teal));cursor:pointer}
.teamchip .tc-ey{opacity:.88}
.teamchip:hover{background:color-mix(in srgb,var(--tc,var(--teal)) 15%,#fff)}
.teamchip:focus-visible{outline:2px solid var(--uab-green);outline-offset:1px}
.teamchip .tc-face{display:block;min-width:0;max-width:100%}
.teamchip.empty{border:2px dashed var(--line);background:transparent;color:var(--mute);padding:1px 6px}
.teamchip.empty:hover{border-color:var(--uab-green);color:var(--uab-green);background:var(--teal-10)}
.teamchip .tc-add{font-size:9.5px;font-weight:600;white-space:nowrap}
.teamchip .tcin{display:none;width:98px;min-width:74px;border:0;background:transparent;font:inherit;font-size:10px;font-weight:600;color:var(--ink);padding:1px 0;text-align:center;outline:0}
.teamchip.editing{max-width:132px;background:#fff;border-color:var(--uab-green);box-shadow:0 0 0 2px rgba(26,86,50,.18)}
.teamchip.editing .tc-face{display:none} .teamchip.editing .tcin{display:block}
.adm div{margin:0 0 1px}
.sev{display:inline-flex;align-items:center;height:22px;padding:0 7px;border-radius:11px;font-weight:700;font-size:9.2px;line-height:1;color:#fff;background:var(--mute);margin:0;white-space:nowrap;print-color-adjust:exact;-webkit-print-color-adjust:exact}
.sev-watch{background:var(--watch);color:var(--ink)} .sev-unstable{background:var(--unstable)} .sev-stable{background:var(--stable)}
.pt .name{font-size:12px;font-weight:700}
.kv{color:var(--mute)} .kv b{color:var(--ink);font-weight:600}
.pt .kv{display:block} .pt .pid{display:block} .pt .pid .kv{display:inline;white-space:nowrap}
.pt [data-name="MRN"]{white-space:nowrap} .pt [data-name="MRN"]::after{content:"|";margin:0 4px;color:var(--mute)} .pt [data-name="MRN"].endvis::after{content:none}
h4{font-size:9.5px;text-transform:uppercase;letter-spacing:.5px;color:var(--accent);margin:5px 0 2px}
h4:first-child{margin-top:0}
/* a cell's sections (Vitals, Ventilation, Volume, …) are divided by a rule; their headings have none */
.sec ~ .sec{border-top:1px solid var(--line);margin-top:5px;padding-top:4px} .medbar .sec ~ .sec{border-top:0;margin-top:0;padding-top:0}
/* Volume and Labs side by side, tops level, a rule between them; Labs goes under Volume when the column is too narrow */
.duo{display:flex;flex-wrap:wrap;align-items:flex-start;container-type:inline-size} .duo > .sec{flex:none}
/* Labs takes the rest of the row, at least its widest fishbone row (CBC + coags, 174px) plus the rule; long trends wrap */
.duo > .sec ~ .sec{flex:1 1 0;min-width:184px;border-top:0;margin:0 0 0 8px;padding:0 0 0 8px;border-left:1px solid var(--line)}
/* too narrow for both (portrait): Labs on its own line under Volume, ruled off like any other section */
@container (max-width:351px){.duo > .sec ~ .sec{flex-basis:100%;margin:5px 0 0;padding:4px 0 0;border-left:0;border-top:1px solid var(--line)}}
/* the first section still shown in a cell, its earlier ones hidden in Sections, has no rule (set by the page script) */
.sec.lead{border-top:0;margin-top:0;padding-top:0} .duo > .sec.lead{border-left:0;margin-left:0;padding-left:0}
.ionet-alt{display:none}
.ionet{margin:2px 0 3px} .ionet sub{font-size:.75em;line-height:0;vertical-align:-.3em}
p{margin:0 0 4px} ul{margin:0;padding-left:14px} li{margin:0 0 2px}
[data-name="Situational Awareness"] ul,[data-name="Tasks"] ul{padding-left:11px;line-height:1.2} [data-name="Situational Awareness"] li,[data-name="Tasks"] li{margin:0}
.tasks li{list-style:none;margin-left:-14px} .tasks li::before{content:"\\2610  ";}
.status td{padding:0 6px 1px 0;vertical-align:top;border:0} .status td:first-child{color:var(--mute);white-space:nowrap}
.care{border-top:1px solid var(--line);margin-top:5px;padding-top:3px} .care > div{margin:0 0 3px}
.care .allergies{color:var(--alert);font-weight:600}
/* Snapshot: identity, Allergy / Diet block, Admission, Patient summary, Tasks and Situational Awareness flow down one
   column and on into a second. The flow (.snap) sits over the cell without adding to the row's height, so the row is
   as tall as the other cells make it (sections hidden in Sections do not count); it fills its first column to that
   height and spills into the second. A hidden copy of it in the cell (.snap-ghost, made by the page script), with its
   two columns balanced, holds the row at least as tall as two columns need, so the row grows only when the Snapshot
   does not fit beside the rest in two columns, and then only as far as balanced columns take. Under 2 x 100 px the
   Snapshot is one column. */
.rpt > tbody > tr > td.snapcell{padding:0;position:relative}
.snap,.snap-ghost{padding:4px 6px;columns:2 100px;column-gap:12px;column-rule:1px solid var(--line)}
.snap{position:absolute;inset:0;column-fill:auto;overflow:hidden}
.snap-ghost{visibility:hidden;column-fill:balance;padding-bottom:7px!important}  /* 3 px spare: the flow is inside the cell's borders */
/* filling the first column first can break differently from balanced columns (a heading is kept with what follows it)
   and push the end of a Snapshot past the second column; the page script then makes the row that much taller, by
   --sgx on screen and --pgx in print (measured on a copy laid out as it prints) */
@media print{.snap-ghost{padding-bottom:calc(7px + var(--pgx,0px))!important}}
.pm .snapcell > .snap-ghost{padding-bottom:calc(6px + var(--pgx,0px))!important}
/* on screen the Patient controls sit in a strip of their own along the bottom of the cell, out of the two columns */
@media screen{.snapcell > .snap{padding-bottom:26px} .snapcell > .snap-ghost{padding-bottom:calc(29px + var(--sgx,0px))!important} .snapcell > .ptctl{position:absolute;left:6px;bottom:4px;margin:0}}
.snap h4{break-after:avoid} .snap li,.snap .pthead,.snap .pid,.snap .care > div,.snap .adm > div,.snap .status tr{break-inside:avoid}
/* its sections are ruled off from each other and, the first one shown too, from the identity lines above them */
.snap > .sec,.snap > .sec.lead,.snap-ghost > .sec,.snap-ghost > .sec.lead{border-top:1px solid var(--line);margin-top:5px;padding-top:4px}
.abn{color:var(--alert)}
/* Isolation chip: matching 28px chip height & 2px stroke on the chip line, with a prominent biohazard icon */
.iso{flex:none;width:28px;height:28px;color:var(--unstable);background:#fdecea;border:2px solid currentColor;border-radius:4px;padding:0;display:inline-flex;align-items:center;justify-content:center;print-color-adjust:exact;-webkit-print-color-adjust:exact}
.iso svg{display:block;width:18px;height:18px}
.lines{padding-left:12px;font-size:9.5px;color:var(--ink)} .lines li{margin:0} .lines .days{color:var(--mute);font-size:9px}
.vitl .vi{white-space:nowrap} .vitl .vi:not(:last-child)::after{content:"|";margin:0 4px;color:var(--mute)} .vitl .vi.endvis::after{content:none} .vitl .unit{color:var(--mute)}
.lab{width:100%;font-size:10px;border-collapse:collapse;table-layout:fixed;margin-bottom:4px}
.lab th{font-weight:600;color:var(--mute);font-size:9px;text-align:center;padding:0 1px;border:0;border-bottom:1px solid var(--line)}
.lab th.pnl{text-align:left;color:var(--accent);font-size:9.5px;width:30px;vertical-align:top;border-bottom:0}
.lab td{text-align:center;padding:1px;border:0;white-space:nowrap}
.lab td.cur{font-weight:700} .lab td.pri{color:var(--mute);font-style:italic;font-size:9px;line-height:1.1}
.fishrow{display:flex;gap:4px;align-items:center;margin:1px 0} .fish{display:block;flex:none;overflow:visible;print-color-adjust:exact;-webkit-print-color-adjust:exact}  /* a value's arrow may run past the bone */
.lft{font-size:10px;line-height:1.2;padding-left:2px} .labarr{color:var(--alert);font-size:6.5px;vertical-align:2px;margin-left:1px}
.trend{margin:2px 0 3px;font-size:10px} .trend b{color:var(--mute);font-weight:600}
.gas{margin:2px 0 3px} .gas b{font-weight:600}
.iowrap{margin:2px 0 3px}
.iochart{display:block;overflow:visible;print-color-adjust:exact;-webkit-print-color-adjust:exact}
.io{border-collapse:collapse} .io td{padding:0 6px 0 0;text-align:right;border:0} .io td:first-child{text-align:left;color:var(--mute)} .io th{font-weight:600;text-align:right;padding:0 6px 0 0;color:var(--mute);border:0}
.medbar{display:flex;gap:0 14px;align-items:flex-start}
.medbar .medsec{min-width:130px} .medbar .medsec h4{margin-top:0}
.medsec .meds{column-width:140px} .medbar .medsec .meds{column-width:150px}
.meds{margin:0;padding:0;list-style:none;column-width:150px;column-gap:12px}
.meds li{break-inside:avoid;margin:0;padding-left:8px;text-indent:-8px;line-height:1.2}
.meds .dot{color:var(--mute);font-size:8px;margin:0 3px;vertical-align:1px}
.medsec h4{white-space:nowrap;letter-spacing:.3px}
.meds .drug{font-weight:600} .meds .det{color:var(--mute)} .meds .hi .drug{color:var(--accent)} .meds .day{color:var(--mute);font-size:9px} .meds .ld{color:var(--teal);font-size:9px}
.empty{color:var(--mute);font-style:italic}
body.inspect [data-name]{cursor:crosshair}
body.inspect .insp-hl{outline:2px solid var(--trust);outline-offset:1px;background:rgba(104,198,184,.22)!important}
#insp-tip{position:fixed;z-index:99;background:var(--lair);color:#fff;font-size:11px;padding:3px 8px;border-radius:3px;pointer-events:none;display:none;white-space:nowrap;box-shadow:0 2px 6px rgba(0,0,0,.35)}
#insp-toast{position:fixed;left:50%;bottom:40px;transform:translateX(-50%);z-index:99;background:var(--uab-green);color:#fff;font-size:12px;padding:6px 12px;border-radius:4px;display:none;box-shadow:0 2px 8px rgba(0,0,0,.3)}
.foot{color:var(--mute);font-size:9px;margin-top:8px;text-align:center}
.toolbar .optmsg{color:var(--mute);font-size:9.5px}
/* Extra custom fields typed on the report (Dispo, …, in the Snapshot) and typed Notes. Team has its own chip above. */
.ufields{margin:2px 0 0} .ufields:empty{display:none} .uf{display:flex;align-items:baseline;gap:4px} .uf b{flex:none;font-weight:600}
.ufin{flex:1 1 auto;min-width:0;width:100%;border:0;border-bottom:1px dotted var(--line);background:transparent;font:inherit;color:inherit;padding:0 1px}
.ufin:hover{border-bottom-color:var(--mute)} .ufin:focus,.notein:focus{outline:2px solid var(--trust);outline-offset:0}
.ufin::placeholder,.notein::placeholder{color:#b5b5b5}
.ufv,.notetxt{display:none} .notetxt{white-space:pre-wrap;overflow-wrap:break-word}
.notein{display:block;width:100%;min-height:42px;border:0;background:transparent;font:inherit;color:inherit;padding:0;resize:none;overflow:hidden}
.notein:hover{background:rgba(104,198,184,.08)}
.pm .ufin,.pm .notein,.pm .uf.blank,.pm .teamchip.empty,.pm .teamchip .tcin{display:none!important}
.pm .teamchip.editing .tc-face{display:block!important} .pm .ufv{display:inline} .pm .notetxt{display:block}
.fieldmenu .menu{display:block;right:auto;width:300px;max-width:calc(100vw - 16px)}
.fieldmenu .grp-t{margin-bottom:4px} .fieldmenu .fhint{color:var(--mute);font-size:9.5px;margin-bottom:5px;white-space:normal}
.fieldmenu .frow{display:flex;align-items:center;gap:6px;padding:2px 0}
.fieldmenu .frow span{flex:1} .fieldmenu .frow button{padding:0 6px;border:1px solid var(--line);border-radius:3px;background:#fff;font:inherit;cursor:pointer}
.fieldmenu .menu-foot{display:flex;gap:6px;margin-top:6px} .fieldmenu #f-new{flex:1;padding:2px 5px;border:1px solid var(--line);border-radius:3px;font:inherit}
/* Optional Building legend above the table (toggled in View & Content; printed when visible) */
.bleg{display:flex;flex-wrap:wrap;gap:4px 10px;align-items:center;margin:0 0 6px;padding:4px 8px;background:#f8faf9;border:1px solid var(--line);border-left:3px solid var(--teal);border-radius:3px;font-size:9.5px;print-color-adjust:exact;-webkit-print-color-adjust:exact}
.bleg[hidden]{display:none}
.bleg .bl-t{font-weight:700;color:var(--accent);text-transform:uppercase;letter-spacing:.6px;font-size:9px;margin-right:2px}
.bleg .bl-g{display:inline-flex;align-items:center;gap:4px;padding-right:8px;border-right:1px solid var(--line)}
.bleg .bl-g:last-child{border-right:0;padding-right:0}
.bleg .bl-b{font-weight:600;color:var(--ink);cursor:pointer;border-radius:2px;padding:0 2px}
.bleg .bl-b:hover{color:var(--uab-green);text-decoration:underline}
.bleg .bl-b.on{background:var(--teal-10);color:var(--lair);text-decoration:underline}
.bleg .bl-u{display:inline-block;padding:0 4px;border:1.5px solid var(--unit,var(--mute));border-radius:3px;font-size:8.5px;font-weight:700;line-height:1.3;color:var(--unit,var(--mute));background:#fff;cursor:pointer}
.bleg .bl-u.on{background:var(--unit,var(--mute));color:#fff}
.bleg .bl-un{color:var(--mute);font-style:italic}
/* Print summary strip above the table (Print summary in Page & Print / Status rail): printed when on */
.brk{display:flex;flex-wrap:wrap;gap:4px 6px;align-items:center;margin:0 0 6px;font-size:10px}
.brk[hidden]{display:none}
.brk .brk-t{font-weight:700;color:var(--accent);text-transform:uppercase;letter-spacing:.5px;font-size:9.5px;margin-right:2px}
.brk .bk{display:inline-flex;gap:4px;align-items:baseline;padding:0 7px;border:1.5px solid var(--unit,var(--mute));border-radius:9px;color:var(--unit,var(--mute));font-weight:700;white-space:nowrap}
.brk .bk b{color:var(--ink)} .brk .bk.tot{border-color:var(--ink);color:var(--ink)} .brk .bk.bl{border-style:dashed}
/* Floating Team Status rail (screen only): collapsible sticky side rail with Teams / Units / Buildings census & click-to-filter */
.srail{position:fixed;top:12px;right:12px;width:238px;max-height:calc(100vh - 46px);z-index:16;background:#fff;border:1px solid var(--line);border-top:3px solid var(--uab-green);border-radius:5px;box-shadow:0 6px 20px rgba(0,0,0,.13);display:flex;flex-direction:column;font-size:10px;overflow:hidden}
.srail[hidden],.rail-tab[hidden]{display:none!important}
.srail-hd{background:var(--uab-green);color:#fff;padding:6px 8px;display:flex;align-items:center;justify-content:space-between;gap:6px}
.srail-hd .sr-t{font-size:9.5px;font-weight:700;letter-spacing:.7px;text-transform:uppercase}
.srail-hd .sr-x{background:rgba(255,255,255,.14);color:#fff;border:0;border-radius:3px;padding:1px 6px;font:inherit;font-size:11px;line-height:1.2;cursor:pointer}
.srail-hd .sr-x:hover{background:rgba(255,255,255,.28)}
.srail-tabs{display:flex;background:var(--teal-10);border-bottom:1px solid var(--teal-30);padding:3px;gap:2px}
.srail-tabs button{flex:1;padding:3px 4px;border:0;border-radius:3px;background:transparent;color:var(--mute);font:inherit;font-size:9.5px;font-weight:600;cursor:pointer}
.srail-tabs button:hover{color:var(--ink)}
.srail-tabs button.on{background:#fff;color:var(--uab-green);box-shadow:0 1px 2px rgba(0,0,0,.08)}
.srail-kpi{padding:6px 8px;border-bottom:1px solid var(--line);background:#fafcfc}
.srail-kpi .kpi-main{display:flex;align-items:baseline;justify-content:space-between;gap:4px;margin-bottom:4px}
.srail-kpi .kpi-n{font-size:13px;font-weight:700;color:var(--ink)}
.srail-kpi .kpi-sub{font-size:9px;color:var(--mute)}
.srail-kpi .kpi-tags{display:flex;flex-wrap:wrap;gap:3px 5px;align-items:center}
.srail-kpi .kp{display:inline-flex;align-items:center;gap:3px;font-size:9px;font-weight:600;padding:0 5px;border-radius:8px;background:var(--band);color:var(--ink)}
.srail-kpi .kp.u{background:#fdecea;color:var(--unstable)} .srail-kpi .kp.w{background:#fff4db;color:#945900} .srail-kpi .kp.s{background:var(--teal-10);color:var(--uab-green)}
.srail-list{padding:6px;overflow-y:auto;flex:1 1 auto;display:flex;flex-direction:column;gap:5px}
.rcard{display:block;width:100%;text-align:left;background:#fff;border:1px solid var(--line);border-left:3.5px solid var(--rc,var(--mute));border-radius:4px;padding:5px 7px;font:inherit;color:var(--ink);cursor:pointer;transition:border-color .12s,box-shadow .12s,opacity .12s}
.rcard:hover{border-color:var(--rc,var(--uab-green));opacity:1!important}
.rcard.active{border-color:var(--rc,var(--uab-green));background:color-mix(in srgb,var(--rc,var(--uab-green)) 8%,#fff);box-shadow:0 0 0 1px var(--rc,var(--uab-green))}
.rcard.dim{opacity:.64}
.rcard .rc-top{display:flex;align-items:baseline;justify-content:space-between;gap:6px;margin-bottom:3px}
.rcard .rc-nm{font-weight:700;font-size:10px;line-height:1.2;overflow-wrap:anywhere}
.rcard .rc-ct{font-weight:700;font-size:11.5px;color:var(--rc,var(--ink));flex:none}
.rcard .rc-bar{display:flex;height:3px;border-radius:2px;overflow:hidden;background:var(--band);margin-bottom:3px;gap:1px}
.rcard .rc-bar i{display:block;height:100%}
.rcard .rc-meta{display:flex;flex-wrap:wrap;gap:2px 6px;font-size:8.8px;color:var(--mute)}
.rcard .rc-meta .mu{color:var(--unstable);font-weight:600} .rcard .rc-meta .mw{color:#9a5d00;font-weight:600} .rcard .rc-meta .ms{color:var(--uab-green);font-weight:600}
.srail-ft{padding:5px 8px;border-top:1px solid var(--line);background:#f8faf9;display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:4px;font-size:9.5px;color:var(--mute)}
.srail-ft select{padding:1px 4px;border:1px solid var(--line);border-radius:3px;font:inherit;background:#fff;color:var(--ink)}
.srail-ft .sr-clr{padding:1px 6px;border:1px solid var(--teal);border-radius:3px;background:#fff;color:var(--teal);font:inherit;font-weight:600;cursor:pointer}
.rail-tab{position:fixed;right:0;top:92px;z-index:16;background:var(--uab-green);color:#fff;border:1px solid var(--lair);border-right:0;border-radius:5px 0 0 5px;padding:6px 8px;font:inherit;font-size:10px;font-weight:600;cursor:pointer;box-shadow:-2px 3px 10px rgba(0,0,0,.16);display:flex;align-items:center;gap:5px}
.rail-tab:hover{background:var(--lair)}
.rail-tab .rt-ct{background:rgba(255,255,255,.2);padding:0 5px;border-radius:8px;font-size:9.5px}
/* Black and white (B&W, or the black_and_white setting): nothing told apart by color alone */
body.bw{--accent:#000;--watch:#000;--unstable:#000;--stable:#000;--teal:#000;--alert:#000}
body.bw .rpt-head{background:#fff;color:#000;border-bottom:2px solid #000;border-radius:0;padding-left:0;padding-right:0}
body.bw .rpt-head .eyebrow,body.bw .rpt-head .team,body.bw .conf{color:#000} body.bw .rpt-head .meta{color:#444} body.bw .rpt-head .meta b{color:#000}
body.bw .rpt thead th{background:#ececec;color:#000;border-color:var(--line)} body.bw .rpt thead th[data-key]:hover{background:#ddd} body.bw .rpt thead th .dir{color:#000}
body.bw .bedchip{border-color:#000;color:#000}
body.bw .teamchip{border-color:#000;color:#000;background:#efefef} body.bw .teamchip.empty{background:transparent;border-color:#777;color:#555}
body.bw .iso{background:#fff;border-color:#000;color:#000}
body.bw .bleg{background:#fff;border-color:#000} body.bw .bleg .bl-u{border-color:#000;color:#000} body.bw .bleg .bl-u.on{background:#000;color:#fff}
body.bw .care .allergies{color:#000;font-weight:700}
body.bw .abn{color:#000;font-weight:700;text-decoration:underline} body.bw .labarr{color:#000} body.bw tspan[class^="lab-"]{fill:#000}
body.bw .sev{background:#fff;color:#000;border:1px solid #000;padding:0 6px} body.bw .sev-watch{background:#c8c8c8} body.bw .sev-unstable{background:#000;color:#fff}
body.bw .hi .drug{text-decoration:underline}
body.bw .bar-in{fill:#3a3a3a} body.bw .bar-ur{fill:#9a9a9a} body.bw .bar-ot{fill:url(#bw-hatch);fill-opacity:1;stroke:#444;stroke-width:.6}
body.bw .brk .bk{border-color:#000;color:#000}
body.bw .srail{border-top-color:#000} body.bw .srail-hd,body.bw .rail-tab{background:#222;border-color:#000}
/* per-patient controls (screen only): Don't print / Print again, + Blank below, and Remove on a blank block */
.ptctl{display:flex;flex-wrap:wrap;gap:3px;margin-top:4px}
.ptctl button{padding:0 5px;font:inherit;font-size:9px;line-height:14px;border:1px solid var(--line);border-radius:3px;background:#fff;color:var(--mute);cursor:pointer}
.ptctl button:hover{border-color:var(--uab-green);color:var(--ink)}
/* a patient left out of print: dimmed on screen, its controls not */
.rpt > tbody.pxh > tr > td > :not(.ptctl){opacity:.32}
.rpt > tbody.pxh .ptctl .px{border-color:var(--alert);color:var(--alert);font-weight:600}
/* a blank patient block: empty cells with room for handwriting, an optional typed name */
.rpt > tbody.blank > tr.main > td{height:1.15in}
.bname{font-size:12px;font-weight:700;min-height:16px;outline:0;border-bottom:1px dotted var(--line)}
.bname:empty::before{content:attr(data-ph);color:var(--mute);font-weight:400;font-style:italic}
/* off-screen copy used by Optimize widths: the print rules below, applied on screen so it can be measured */
.pm{position:absolute;left:-30000px;top:0;font-size:9px;line-height:1.22;background:#fff}
.pm .rpt thead th{position:static} .pm .rpt > thead > tr > th,.pm .rpt > tbody > tr > td{padding:3px 5px} .pm .pmw{display:flow-root}
.pm .rpt > tbody > tr > td.snapcell{padding:0} .pm .snap,.pm .snap-ghost{padding:3px 5px}
@media screen{
  body{background:#e6e7e8;padding-bottom:42px}
  body.rail-open{padding-right:262px}
  .page{background:#fff;padding:14px 18px;box-shadow:0 0 6px rgba(0,0,0,.15);max-width:1800px;margin:0 auto}
  .foot{position:fixed;left:0;right:0;bottom:0;z-index:18;margin:0;padding:5px 16px;background:#f5faf8;border-top:2px solid var(--teal);box-shadow:0 -2px 8px rgba(0,0,0,.08);display:flex;align-items:center;justify-content:space-between;gap:12px;font-size:10px;text-align:left}
  .foot .count{flex:none;color:var(--ink);font-weight:600;white-space:nowrap;padding:1px 0}
  .foot .count.filtered{background:var(--teal-10);border:1px solid var(--teal);color:var(--lair);padding:0 7px;border-radius:9px}
  .foot .foot-src{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--mute)}
  body.bw .foot{background:#fff;border-top-color:#000;color:#000}
  body.bw .foot .foot-src{color:#444}
  body.bw .foot .count.filtered{background:#ececec;border-color:#000;color:#000}
  /* Print preview toggle: the sheet at paper width (set by the page script) laid out by the print rules below. The
     Toolbar is moved above the sheet, so it keeps the window's width. Keep in step with @media print. */
  body.preview .toolbar{max-width:1800px;margin:0 auto 10px;border-top:1px solid var(--teal-30);border-radius:4px}
  body.preview .page{font-size:9px;line-height:1.22}
  body.preview .rpt-head{margin-bottom:8px;border-bottom-width:4px}
  body.preview .rz,body.preview .rpt .noprint,body.preview .rpt > tbody.pxh,body.preview .teamchip.empty,body.preview .teamchip .tcin,body.preview .ufin,body.preview .notein,body.preview .uf.blank{display:none!important}
  body.preview .teamchip.editing .tc-face{display:block!important}
  body.preview .ufv{display:inline} body.preview .notetxt{display:block}
  body.preview .bname{border-bottom:0} body.preview .bname:empty::before{content:none}
  body.preview .rpt > thead > tr > th,body.preview .rpt > tbody > tr > td{padding:3px 5px}
  body.preview .rpt > tbody > tr > td.snapcell{padding:0}
  body.preview .rpt > tbody.blk:nth-of-type(even) > tr > td{background:#fff}
  body.preview .snapcell > .snap{padding:3px 5px}
  body.preview .snapcell > .snap-ghost{padding:3px 5px calc(7px + var(--pgx,0px))!important}
}
@media print{
  body{padding:0;font-size:9px;line-height:1.22}
  .page{padding:0}
  .rpt-head{margin-bottom:8px;border-bottom-width:4px}
  .toolbar,#insp-tip,#insp-toast,.rz,.noprint,.srail,.rail-tab,.rpt > tbody.pxh,.teamchip.empty,.teamchip .tcin{display:none!important}
  .teamchip.editing .tc-face{display:block!important}
  .ufin,.notein,.uf.blank{display:none!important} .ufv{display:inline} .notetxt{display:block}
  .bname{border-bottom:0} .bname:empty::before{content:none}
  .rpt thead{display:table-header-group} .rpt thead th{position:static}
  .rpt > thead > tr > th,.rpt > tbody > tr > td{padding:3px 5px}
  /* a patient never straddles a page break; a block that will not fit moves to the next page whole */
  .rpt > tbody.blk{page-break-inside:avoid;break-inside:avoid}
  .rpt > tbody.blk:nth-of-type(even) > tr > td{background:#fff}
  .snap,.snap-ghost{padding:3px 5px}
}
"""

JS = """
(function(){
  const table=document.getElementById('rpt'), rows=[...table.querySelectorAll('tbody.blk')];
  const isBlank=r=>r.classList.contains('blank');
  const esc=s=>String(s).replace(/[&<>"]/g,c=>'&#'+c.charCodeAt(0)+';');
  // the Snapshot's hidden balanced copy (see .snap-ghost in the CSS), remade whenever the Snapshot's content changes
  function ghost(td){
    const sn=td.querySelector(':scope > .snap'); if(!sn)return;
    const g=sn.cloneNode(true); g.className='snap-ghost'; g.removeAttribute('data-name'); g.setAttribute('aria-hidden','true'); g.inert=true;
    g.querySelectorAll('[id]').forEach(x=>x.removeAttribute('id'));
    g.querySelectorAll('input').forEach(x=>{x.tabIndex=-1;});
    const old=td.querySelector(':scope > .snap-ghost'); if(old)old.replaceWith(g); else td.appendChild(g);
  }
  table.querySelectorAll('td.snapcell').forEach(ghost);
  const spills=sn=>sn.scrollWidth>sn.clientWidth+1;
  function stretch(sn,v){  // the extra row height (in CSS variable v on the hidden copy) that keeps sn within two columns
    const g=sn&&sn.parentElement.querySelector(':scope > .snap-ghost'); if(!g)return 0;
    g.style.removeProperty(v); if(!sn.offsetParent)return 0;
    let x=0; while(spills(sn)&&x<400){x+=6; g.style.setProperty(v,x+'px');}
    return x;
  }
  function fit(sn){stretch(sn,document.body.classList.contains('preview')?'--pgx':'--sgx');}
  let settle=0; const refit=()=>{clearTimeout(settle); settle=setTimeout(()=>table.querySelectorAll('td.snapcell > .snap').forEach(sn=>{if(spills(sn))fit(sn);}),80);};
  if(window.ResizeObserver){const ro=new ResizeObserver(es=>{es.forEach(x=>fit(x.target)); refit();}); table.querySelectorAll('td.snapcell > .snap').forEach(sn=>ro.observe(sn));}
  // Storage helpers & display state
  const DAY=table.dataset.day||'', NOW=Date.now(), DAYMS=864e5, NOTEAM=' ', NOBLDG=' ';
  const load=(k,d)=>{try{const s=JSON.parse(localStorage.getItem(k)||'null'); return s&&typeof s==='object'?s:d;}catch(e){return d;}};
  const store=(k,v)=>{try{localStorage.setItem(k,JSON.stringify(v));}catch(e){}};
  const save=store;
  const UNITC=__UNITCOLORS__, PAPERS=__PAPERS__, DEFW=__DEFW__, COLPARTS=__COLPARTS__;
  const TEAM_PALETTE=['#006978','#1e4db7','#26633a','#6b2d7b','#8c4a08','#0369a1','#3b3f9c','#9d174d','#4d6b00','#2c5263'];
  let teamColorMap={};
  function rebuildTeamColors(teams){
    teamColorMap={}; const used=new Set(), n=TEAM_PALETTE.length;
    teams.forEach(t=>{
      let h=0; for(let i=0;i<t.length;i++)h=((h<<5)-h+t.charCodeAt(i))|0;
      let k=((h%n)+n)%n;
      for(let s=0;s<n;s++){const idx=(k+s)%n; if(!used.has(idx)){used.add(idx); teamColorMap[t]=TEAM_PALETTE[idx]; return;}}
      teamColorMap[t]=TEAM_PALETTE[k];
    });
  }
  const teamColor=t=>teamColorMap[t]||'';
  // Paper, orientation, B&W, and hidden sections
  // Print preview: the Toolbar moves above the sheet while on, and back under the Report header when off
  const pvBox=document.getElementById('preview'), KEYPV='cores-report-preview-v1';
  function setPreview(on){
    const tb=document.querySelector('.toolbar');
    document.body.classList.toggle('preview',on); pvBox.checked=on;
    if(on)document.querySelector('.page').before(tb); else document.querySelector('.rpt-head').after(tb);
    table.querySelectorAll('td.snapcell > .snap').forEach(fit);
  }
  try{if(localStorage.getItem(KEYPV)==='1')setPreview(true);}catch(e){}
  pvBox.addEventListener('change',()=>{setPreview(pvBox.checked); try{localStorage.setItem(KEYPV,pvBox.checked?'1':'0');}catch(e){}});
  const cols=[...table.querySelectorAll('colgroup col')], ths=[...table.querySelectorAll('thead th')];
  const COLNAME=ths.map(th=>th.dataset.name.replace(' header',' column'));
  const KEYS='cores-report-hidden-v1', KEYO='cores-report-orient-v1', KEYPS='cores-report-paper-v1', KEYB='cores-report-bw-v1';
  const paperSel=document.getElementById('paper'), orientSel=document.getElementById('orient'), pageSz=document.getElementById('pagesz'), optMsg=document.getElementById('opt-msg');
  let paper=paperSel.value, orient=orientSel.value, hidden=new Set();
  try{const s=localStorage.getItem(KEYPS); if(s&&PAPERS[s])paper=s;}catch(e){}
  try{const s=localStorage.getItem(KEYO); if(s==='portrait'||s==='landscape')orient=s;}catch(e){}
  const defs=o=>DEFW[paper+' '+o];
  const keyW=o=>paper==='letter'?(o==='portrait'?'cores-report-cols-portrait-v1':'cores-report-cols-v1'):'cores-report-cols-'+paper+'-'+o+'-v1';
  function loadW(o){try{const s=JSON.parse(localStorage.getItem(keyW(o))||'null'); if(s&&s.d===defs(o).join()&&s.w&&s.w.length===cols.length)return s.w;}catch(e){} return defs(o).slice();}
  let base=loadW(orient);
  const bwBox=document.getElementById('bw');
  let bw=document.body.classList.contains('bw');
  try{const s=localStorage.getItem(KEYB); if(s==='1'||s==='0')bw=s==='1';}catch(e){}
  const setBW=()=>{document.body.classList.toggle('bw',bw); bwBox.checked=bw;};
  setBW();
  bwBox.addEventListener('change',()=>{bw=bwBox.checked; setBW(); try{localStorage.setItem(KEYB,bw?'1':'0');}catch(e){}});
  const RENAMED={'Patient column':'Snapshot column','Summary column':'Hospital Summary column','I&O':'Volume','I&O chart':'Volume chart','Labs column':'Labs'};
  try{const s=JSON.parse(localStorage.getItem(KEYS)||'null'); if(Array.isArray(s))hidden=new Set(s.map(n=>RENAMED[n]||n).filter(n=>n!=='Building'&&n!=='Unit location'));}catch(e){}
  const secStyle=document.createElement('style'); document.head.appendChild(secStyle);
  function effHidden(){
    const eff=new Set(hidden);
    for(let changed=true;changed;){changed=false; for(const k in COLPARTS){const parts=COLPARTS[k]; if(!eff.has(k)&&parts.length&&parts.every(p=>eff.has(p))){eff.add(k);changed=true;}}}
    return eff;
  }
  function fitPrint(){
    const snaps=[...table.querySelectorAll('td.snapcell > .snap')];
    const pw=PAPERS[paper].map(x=>(x-.6)*96), W=orient==='portrait'?pw[0]:pw[1];
    const box=document.createElement('div'); box.className='pm'; box.style.width=W+'px';
    const t=table.cloneNode(true); t.removeAttribute('id'); t.querySelectorAll('.noprint,.teamchip.empty').forEach(x=>x.remove());
    box.appendChild(t); document.body.appendChild(box);
    try{[...t.querySelectorAll('td.snapcell > .snap')].forEach((sn,i)=>{const x=stretch(sn,'--pgx'), g=snaps[i].parentElement.querySelector(':scope > .snap-ghost');
      if(g){if(x)g.style.setProperty('--pgx',x+'px'); else g.style.removeProperty('--pgx');}});}
    finally{box.remove();}
  }
  window.addEventListener('beforeprint',fitPrint);
  const dirty=new Set();
  new MutationObserver(ms=>{
    ms.forEach(m=>{const n=m.target.nodeType===1?m.target:m.target.parentElement, sn=n&&n.closest('.snap'); if(sn)dirty.add(sn.parentElement);});
    dirty.forEach(td=>{ghost(td); fit(td.querySelector(':scope > .snap'));}); dirty.clear();
  }).observe(table,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['class','style','value']});
  // Filter & Sort DOM references
  const q=document.getElementById('q'), unit=document.getElementById('f-unit'), bldg=document.getElementById('f-bldg'),
        sev=document.getElementById('f-sev'), o2=document.getElementById('f-o2'), tasks=document.getElementById('f-tasks'),
        cnt=document.getElementById('count'), team=document.getElementById('f-team'), teamL=document.getElementById('f-team-l'),
        sortSel=document.getElementById('sort'), resetBtn=document.getElementById('reset');
  // Per-patient typed data: Team chip (prominent chip right of Location block), extra custom fields in Snapshot, and typed Notes
  const KEYF='cores-report-fields-v1', KEYV='cores-report-data-fields-v1', KEYN='cores-report-data-notes-v1';
  let fields=load(KEYF,null); fields=Array.isArray(fields)?fields.filter(f=>f&&f.id&&f.name&&f.id!=='team'):[];
  const vals=load(KEYV,{}), notesV=load(KEYN,{});
  const pts=rows.filter(r=>r.dataset.pid&&!isBlank(r)), nkey=r=>r.dataset.pid+'|'+DAY;
  pts.forEach(r=>{const v=vals[r.dataset.pid], n=notesV[nkey(r)]; if(v)v.t=NOW; if(n)n.t=NOW;});
  for(const k in vals)if(!(vals[k]&&vals[k].t>NOW-60*DAYMS))delete vals[k];
  for(const k in notesV)if(!(notesV[k]&&notesV[k].t>NOW-14*DAYMS))delete notesV[k];
  store(KEYV,vals); store(KEYN,notesV);
  function typedVal(r,id){const v=vals[r.dataset.pid]; return (v&&v.v&&v.v[id])||'';}
  function fieldVal(r,id){return typedVal(r,id)||(id==='team'&&r.dataset.team)||'';}
  function utext(r){const v=vals[r.dataset.pid], n=notesV[nkey(r)]; return ((v?Object.values(v.v||{}).join(' '):'')+' '+(n?n.v:'')).toLowerCase();}
  function setVal(r,id,val){const p=r.dataset.pid, x=vals[p]||(vals[p]={t:NOW,v:{}}); if(val.trim())x.v[id]=val; else delete x.v[id]; if(!Object.keys(x.v).length)delete vals[p]; store(KEYV,vals);}
  function setNote(r,val){const k=nkey(r); if(val.trim())notesV[k]={t:NOW,v:val}; else delete notesV[k]; store(KEYN,notesV);}
  const slug=s=>s.toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-+|-+$/g,'')||'field';
  const byText=(a,b)=>a.localeCompare(b,undefined,{numeric:true});
  const lists=document.createElement('div'); document.body.appendChild(lists);
  const opt=(v,label)=>{const o=document.createElement('option'); o.value=v; if(label!==undefined)o.textContent=label; return o;};
  function splitTeamLabel(v){
    let i=v.indexOf(' - ');
    if(i>0)return [v.slice(0,i).trim(),v.slice(i+3).replace(/ - /g,' \\u00b7 ').trim()];
    i=v.indexOf(' / ');
    if(i>0)return [v.slice(0,i).trim(),v.slice(i+3).trim()];
    return ['Team',v];
  }
  function buildTeamChips(){
    const teams=[...new Set(pts.map(r=>fieldVal(r,'team').trim()).filter(Boolean))].sort(byText);
    rebuildTeamColors(teams);
    pts.forEach(r=>{
      const tc=r.querySelector('.snap .teamchip'); if(!tc||tc.classList.contains('editing'))return;
      const v=fieldVal(r,'team').trim(), isAuto=!typedVal(r,'team').trim()&&!!(r.dataset.team||'').trim();
      if(v){
        const [ey,mn]=splitTeamLabel(v), col=teamColor(v);
        tc.className='teamchip'+(isAuto?' auto':'');
        if(col)tc.style.setProperty('--tc',col); else tc.style.removeProperty('--tc');
        tc.title=isAuto?'Team from CORES ('+v+'). Click to override; clear to restore CORES team.':'Team: '+v+' (click to edit)';
        tc.innerHTML='<span class="tc-face"><span class="tc-ey">'+esc(ey)+'</span><span class="tc-val">'+esc(mn)+'</span></span>'
          +'<input class="tcin" type="text" list="dl-team" autocomplete="off" aria-label="Team">';
      }else{
        tc.className='teamchip empty'; tc.style.removeProperty('--tc'); tc.title='Click to assign a team';
        tc.innerHTML='<span class="tc-face"><span class="tc-add">+ Team</span></span>'
          +'<input class="tcin" type="text" list="dl-team" autocomplete="off" aria-label="Team" placeholder="Team\\u2026">';
      }
      tc.tabIndex=0; tc.setAttribute('role','button');
    });
  }
  function openTeamEdit(tc){
    if(document.getElementById('inspect').checked)return;
    const r=tc&&tc.closest('tbody.blk'); if(!r||!r.dataset.pid)return;
    if(!tc.querySelector('.tcin'))buildTeamChips();
    const inp=tc.querySelector('.tcin'); if(!inp)return;
    inp.dataset.prev=typedVal(r,'team');
    inp.value=fieldVal(r,'team');
    tc.classList.add('editing');
    inp.focus(); inp.select();
  }
  function finishTeamEdit(tc){
    if(!tc||!tc.classList.contains('editing'))return;
    const r=tc.closest('tbody.blk'), inp=tc.querySelector('.tcin');
    tc.classList.remove('editing');
    if(r&&inp)setVal(r,'team',inp.value.trim());
    buildTeamChips(); refreshLists(); apply();
  }
  function refreshLists(){
    lists.innerHTML='';
    const allF=[{id:'team',name:'Team'},...fields];
    allF.forEach(f=>{const dl=document.createElement('datalist'); dl.id='dl-'+f.id;
      [...new Set(pts.map(r=>fieldVal(r,f.id).trim()).filter(Boolean))].sort(byText).forEach(v=>dl.appendChild(opt(v))); lists.appendChild(dl);});
    const showTeam=!effHidden().has('Team chip'), was=team.value, teams=[...new Set(pts.map(r=>fieldVal(r,'team').trim()).filter(Boolean))].sort(byText);
    rebuildTeamColors(teams);
    teamL.style.display=showTeam?'':'none';
    team.innerHTML=''; team.appendChild(opt('','All')); teams.forEach(t=>team.appendChild(opt(t,t))); if(teams.length)team.appendChild(opt(NOTEAM,'No team'));
    team.value=showTeam&&(teams.includes(was)||(was===NOTEAM&&teams.length))?was:'';
    const sv=sortSel.value; [...sortSel.options].filter(o=>o.value.startsWith('uf:')).forEach(o=>o.remove());
    allF.forEach(f=>sortSel.appendChild(opt('uf:'+f.id,f.name))); sortSel.value=[...sortSel.options].some(o=>o.value===sv)?sv:'location';
  }
  function buildFields(){
    pts.forEach(r=>{const box=r.querySelector('.snap .ufields'); if(!box)return; box.innerHTML='';
      fields.forEach(f=>{const v=fieldVal(r,f.id), d=document.createElement('div'), b=document.createElement('b'), i=document.createElement('input'), s=document.createElement('span');
        d.className='uf'+(v.trim()?'':' blank'); d.dataset.name=f.name+' field'; d.dataset.fid=f.id; b.textContent=f.name;
        i.className='ufin'; i.value=v; i.autocomplete='off'; i.setAttribute('list','dl-'+f.id); i.setAttribute('aria-label',f.name);
        s.className='ufv'; s.textContent=v; d.append(b,i,s); box.appendChild(d);});
    });
  }
  const grow=t=>{t.style.height='auto'; t.style.height=t.scrollHeight+'px';};
  pts.forEach(r=>{const t=r.querySelector('.notein'), n=notesV[nkey(r)]; if(!t)return; if(n){t.value=n.v; t.nextElementSibling.textContent=n.v;} grow(t);});
  if(window.ResizeObserver){const ro=new ResizeObserver(es=>es.forEach(x=>{const t=x.target.querySelector('.notein'); if(t)grow(t);})); table.querySelectorAll('td.notes').forEach(td=>ro.observe(td));}
  table.addEventListener('click',e=>{
    const tc=e.target.closest('.snap .teamchip');
    if(tc&&!tc.classList.contains('editing')&&!e.target.classList.contains('tcin'))openTeamEdit(tc);
  });
  table.addEventListener('keydown',e=>{
    const t=e.target;
    if(t.classList&&t.classList.contains('teamchip')&&!t.classList.contains('editing')&&(e.key==='Enter'||e.key===' ')){e.preventDefault(); openTeamEdit(t); return;}
    if(t.classList&&t.classList.contains('tcin')){
      const tc=t.closest('.teamchip'), r=t.closest('tbody.blk');
      if(e.key==='Enter'){
        e.preventDefault();
        const visible=[...table.querySelectorAll('tbody.blk:not(.hide):not(.blank) > tr.main > td.snapcell > .snap .teamchip')];
        const idx=visible.indexOf(tc), nxt=visible[idx+(e.shiftKey?-1:1)];
        finishTeamEdit(tc);
        if(nxt)openTeamEdit(nxt);
      }else if(e.key==='Escape'){
        e.preventDefault();
        if(r)setVal(r,'team',t.dataset.prev||'');
        tc.classList.remove('editing'); buildTeamChips(); refreshLists(); apply();
      }
      return;
    }
    if(e.key==='Enter'&&t.classList&&t.classList.contains('ufin')){
      e.preventDefault();
      const all=[...table.querySelectorAll('tbody.blk:not(.hide) > tr.main > td.snapcell > .snap .uf[data-fid="'+t.parentElement.dataset.fid+'"] .ufin')], n=all[all.indexOf(t)+(e.shiftKey?-1:1)];
      if(n){n.focus(); n.select();} else t.blur();
    }
  });
  table.addEventListener('focusout',e=>{if(e.target.classList&&e.target.classList.contains('tcin'))finishTeamEdit(e.target.closest('.teamchip'));});
  table.addEventListener('input',e=>{const t=e.target, r=t.closest('tbody.blk'); if(!r||!r.dataset.pid)return;
    if(t.classList.contains('tcin'))setVal(r,'team',t.value);
    else if(t.classList.contains('ufin')){const d=t.parentElement; setVal(r,d.dataset.fid,t.value); d.lastChild.textContent=t.value; d.classList.toggle('blank',!t.value.trim());}
    else if(t.classList.contains('notein')){setNote(r,t.value); t.nextElementSibling.textContent=t.value; grow(t);}
  });
  table.addEventListener('change',e=>{if(e.target.classList.contains('ufin')){refreshLists(); apply();}});
  // Fields menu (extra custom fields in Snapshot; Team is now the chip beside Location)
  const fmenu=document.getElementById('fieldmenu'), flist=document.getElementById('f-list'), fnew=document.getElementById('f-new');
  function buildMenu(){
    flist.innerHTML='';
    fields.forEach((f,i)=>{const row=document.createElement('div'), s=document.createElement('span'), x=document.createElement('button');
      row.className='frow'; s.textContent=f.name; x.type='button'; x.textContent='Remove';
      x.addEventListener('click',()=>{const n=pts.filter(r=>fieldVal(r,f.id).trim()).length;
        if(n&&!confirm('Remove the '+f.name+' field? What is typed in it ('+n+' patient'+(n>1?'s':'')+' here) is kept and comes back if you add '+f.name+' again.'))return;
        fields.splice(i,1); saveFields();});
      row.append(s,x); flist.appendChild(row);});
    if(!fields.length){const p=document.createElement('div'); p.className='empty'; p.textContent='No extra fields added'; flist.appendChild(p);}
  }
  function saveFields(){store(KEYF,fields); buildMenu(); buildFields(); refreshLists(); apply();}
  function addField(){const name=fnew.value.trim().replace(/\\s+/g,' '), id=slug(name); if(!name)return;
    if(id==='team'){fnew.value=''; fmenu.open=false; const first=table.querySelector('tbody.blk:not(.hide):not(.blank) .snap .teamchip'); if(first)openTeamEdit(first); return;}
    if(fields.some(f=>f.id===id)){fnew.select(); return;} fields.push({id,name}); fnew.value=''; saveFields();}
  document.getElementById('f-add').addEventListener('click',addField);
  document.getElementById('f-forget').addEventListener('click',()=>{
    if(!confirm('Erase every field value (including typed Team overrides) and typed note saved in this browser, for all patients and reports?'))return;
    for(const k in vals)delete vals[k]; for(const k in notesV)delete notesV[k];
    try{localStorage.removeItem(KEYV); localStorage.removeItem(KEYN);}catch(e){}
    pts.forEach(r=>{const t=r.querySelector('.notein'); if(t){t.value=''; t.nextElementSibling.textContent=''; grow(t);}});
    buildTeamChips(); buildFields(); refreshLists(); apply();});
  fnew.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault(); addField();}});
  fmenu.addEventListener('toggle',()=>{if(!fmenu.open)return; const b=fmenu.querySelector('summary').getBoundingClientRect(), m=fmenu.querySelector('.menu');
    m.style.top=Math.round(b.bottom+4)+'px'; m.style.left=Math.round(Math.max(8,Math.min(b.left,window.innerWidth-308)))+'px'; fnew.focus();});
  document.addEventListener('click',e=>{if(fmenu.open&&!fmenu.contains(e.target))fmenu.open=false;});
  // Per-patient Don't print and blank patient blocks
  const KEYPX='cores-report-data-printhide-v1', KEYBL='cores-report-data-blank-v1';
  const RID=table.dataset.report||'', unhide=document.getElementById('unhide');
  const pxSaved=load(KEYPX,{}), blSaved=load(KEYBL,{});
  for(const k in pxSaved)if(!(Date.now()-pxSaved[k]<30*DAYMS))delete pxSaved[k];
  for(const k in blSaved)if(!(Date.now()-(blSaved[k].t||0)<30*DAYMS))delete blSaved[k];
  let blanks=(blSaved[RID]&&Array.isArray(blSaved[RID].rows))?blSaved[RID].rows:[];
  const saveBlanks=()=>{if(blanks.length)blSaved[RID]={t:Date.now(),rows:blanks}; else delete blSaved[RID]; save(KEYBL,blSaved);};
  function setPx(r,on){
    r.classList.toggle('pxh',on); const b=r.querySelector('.ptctl .px');
    if(b){b.textContent=on?'Not printed \\u00b7 Restore':'Don\\u2019t print'; b.title=on?'Print this patient again':'Leave this patient out of the printout (still shown here, dimmed)';}
  }
  function addCtl(r){
    const c=document.createElement('div'); c.className='ptctl noprint'; c.dataset.name='Patient controls';
    c.innerHTML=(isBlank(r)?'<button type="button" class="pr" data-name="Remove blank button" title="Remove this blank patient block">Remove</button>'
      :'<button type="button" class="px" data-name="Don\\u2019t print button"></button>')
      +'<button type="button" class="pb" data-name="Blank below button" title="Add a blank patient block after this one">+ Blank below</button>';
    r.querySelector('td').appendChild(c);
  }
  const COLN=[...table.querySelectorAll('thead th')].map(th=>th.dataset.name.replace(' header',' column'));
  function blankEl(b){
    const tb=document.createElement('tbody'); tb.className='blk blank'; tb.dataset.pid=b.id; tb.dataset.name='Blank patient block';
    tb.innerHTML='<tr class="main">'+COLN.map((n,i)=>'<td'+(i===0?' class="pt"':n==='Notes column'?' class="notes"':'')+' data-name="'+n+'">'
      +(i===0?'<div class="bname" contenteditable="plaintext-only" spellcheck="false" data-name="Blank patient name" data-ph="Name (optional)"></div>':'')+'</td>').join('')
      +'</tr>';
    const nm=tb.querySelector('.bname'); nm.textContent=b.name||'';
    nm.addEventListener('input',()=>{b.name=nm.textContent; saveBlanks();});
    addCtl(tb); return tb;
  }
  function placeBlanks(){
    const last={};
    blanks.forEach(b=>{
      const el=rows.find(r=>r.dataset.pid===b.id); if(!el)return;
      const at=b.after&&(last[b.after]||rows.find(r=>r.dataset.pid===b.after&&r!==el));
      if(at)at.after(el); else table.appendChild(el);
      if(b.after)last[b.after]=el;
    });
  }
  function addBlank(after){
    const b={id:'blank-'+Date.now().toString(36)+Math.random().toString(36).slice(2,6),after:after||'',name:''};
    blanks.push(b); const el=blankEl(b); rows.push(el); table.appendChild(el); saveBlanks(); placeBlanks(); apply();
    el.querySelector('.bname').focus();
  }
  function removeBlank(id){
    const b=blanks.find(x=>x.id===id); if(!b)return;
    blanks.forEach(x=>{if(x.after===id)x.after=b.after;});
    blanks=blanks.filter(x=>x!==b); const i=rows.findIndex(r=>r.dataset.pid===id); if(i>=0){rows[i].remove(); rows.splice(i,1);}
    saveBlanks(); placeBlanks(); apply();
  }
  function syncUnhide(){const n=rows.filter(r=>r.classList.contains('pxh')).length; unhide.disabled=!n; unhide.hidden=!n; unhide.textContent='Print all'+(n?' ('+n+' left out)':'');}
  rows.forEach(r=>{addCtl(r); setPx(r,!!pxSaved[r.dataset.pid]);});
  blanks.forEach(b=>{const el=blankEl(b); rows.push(el); table.appendChild(el);});
  table.addEventListener('click',e=>{
    const btn=e.target.closest('.ptctl button'); if(!btn)return; const r=btn.closest('tbody.blk'), pid=r.dataset.pid;
    if(btn.classList.contains('px')){const on=!r.classList.contains('pxh'); setPx(r,on); if(on)pxSaved[pid]=Date.now(); else delete pxSaved[pid]; save(KEYPX,pxSaved); syncUnhide(); apply();}
    else if(btn.classList.contains('pb'))addBlank(pid);
    else if(btn.classList.contains('pr'))removeBlank(pid);
  });
  document.getElementById('add-blank').addEventListener('click',()=>addBlank(''));
  unhide.addEventListener('click',()=>{rows.forEach(r=>{if(r.classList.contains('pxh')){setPx(r,false); delete pxSaved[r.dataset.pid];}}); save(KEYPX,pxSaved); syncUnhide(); apply();});
  syncUnhide();
  // Optional Building legend (separate toggleable legend above the table; printed when shown)
  const bldgLeg=document.getElementById('bldg-legend'), bldgBtn=document.getElementById('bldg-toggle'), KEYBLDG='cores-report-bldg-legend-v1';
  let showBldg=false;
  try{showBldg=localStorage.getItem(KEYBLDG)==='1';}catch(e){}
  function syncBldgLegend(){
    const ok=showBldg&&!bldgBtn.disabled;
    bldgLeg.hidden=!ok;
    bldgBtn.classList.toggle('on',ok);
    bldgBtn.setAttribute('aria-pressed',ok?'true':'false');
    bldgLeg.querySelectorAll('[data-bldg]').forEach(el=>el.classList.toggle('on',!!bldg&&bldg.value===el.dataset.bldg));
    bldgLeg.querySelectorAll('[data-unit]').forEach(el=>el.classList.toggle('on',unit.value===el.dataset.unit));
  }
  bldgBtn.addEventListener('click',()=>{showBldg=!showBldg; try{localStorage.setItem(KEYBLDG,showBldg?'1':'0');}catch(e){} syncBldgLegend();});
  bldgLeg.addEventListener('click',e=>{
    if(document.getElementById('inspect').checked)return;
    const uEl=e.target.closest('[data-unit]'), bEl=e.target.closest('[data-bldg]');
    if(uEl){unit.value=unit.value===uEl.dataset.unit?'':uEl.dataset.unit; apply();}
    else if(bEl&&bldg){bldg.value=bldg.value===bEl.dataset.bldg?'':bEl.dataset.bldg; apply();}
  });
  // Print summary strip (#brk) and Floating Team Status rail (#status-rail)
  const brk=document.getElementById('brk'), brkSel=document.getElementById('brk-by'), railBrk=document.getElementById('rail-brk'), KEYBK='cores-report-breakdown-v1';
  const rail=document.getElementById('status-rail'), railTab=document.getElementById('rail-tab'), railBtn=document.getElementById('rail-toggle'),
        railClose=document.getElementById('rail-close'), srTitle=document.getElementById('sr-title'), srKpi=document.getElementById('sr-kpi'),
        srList=document.getElementById('sr-list'), srClear=document.getElementById('sr-clear'), rtCt=document.getElementById('rt-ct'),
        rtabLoc=document.getElementById('rtab-loc');
  const KEYRAIL='cores-report-rail-v1', KEYRMODE='cores-report-rail-mode-v1';
  const teamOf=r=>isBlank(r)?'':fieldVal(r,'team').trim();
  const bldgClean=r=>(r.dataset.uloc||'').replace(/\\s*\\?$/,'').trim();
  const GROUPS={
    team:{label:'team',title:'Team Status',of:teamOf,none:'No team',noneVal:NOTEAM,color:v=>teamColor(v),avail:()=>rows.some(r=>!isBlank(r)&&teamOf(r))},
    unit:{label:'unit',title:'Unit Status',of:r=>r.dataset.unit||'',none:'No unit',noneVal:'',color:v=>UNITC[v]||''},
    loc:{label:'building',title:'Building Status',of:bldgClean,none:'Unlisted',noneVal:NOBLDG,color:()=>'#007580',avail:()=>rows.some(r=>!isBlank(r)&&bldgClean(r))},
  };
  let brkBy='', railOpen=true, railMode=GROUPS.team.avail()?'team':'unit';
  try{const s=localStorage.getItem(KEYBK); if(s&&GROUPS[s])brkBy=s;}catch(e){}
  try{const s=localStorage.getItem(KEYRAIL); if(s==='0'||s==='1')railOpen=s==='1';}catch(e){}
  try{const s=localStorage.getItem(KEYRMODE); if(s&&GROUPS[s])railMode=s;}catch(e){}
  function syncRailVisibility(){
    rail.hidden=!railOpen;
    railTab.hidden=railOpen;
    document.body.classList.toggle('rail-open',railOpen);
    railBtn.classList.toggle('on',railOpen);
    railBtn.setAttribute('aria-pressed',railOpen?'true':'false');
  }
  function setRailOpen(on){railOpen=on; try{localStorage.setItem(KEYRAIL,on?'1':'0');}catch(e){} syncRailVisibility();}
  railBtn.addEventListener('click',()=>setRailOpen(!railOpen));
  railClose.addEventListener('click',()=>setRailOpen(false));
  railTab.addEventListener('click',()=>setRailOpen(true));
  rail.querySelectorAll('[data-rmode]').forEach(btn=>btn.addEventListener('click',()=>{
    const m=btn.dataset.rmode; if(!GROUPS[m])return;
    railMode=m; try{localStorage.setItem(KEYRMODE,m);}catch(e){} drawRail();
  }));
  function syncBrkSelects(){
    [brkSel,railBrk].forEach(sel=>{
      for(const k in GROUPS){
        const g=GROUPS[k], ok=!g.avail||g.avail()||brkBy===k; let o=sel.querySelector('option[value="'+k+'"]');
        if(ok&&!o){o=document.createElement('option'); o.value=k; o.textContent='By '+g.label; sel.appendChild(o);} else if(!ok&&o)o.remove();
      }
      sel.value=brkBy;
    });
  }
  function drawBreakdown(){
    syncBrkSelects();
    const g=GROUPS[brkBy]; brk.hidden=!g; if(!g){brk.innerHTML='';return;}
    const m=new Map(); let tot=0, nb=0;
    rows.forEach(r=>{if(r.classList.contains('hide')||r.classList.contains('pxh'))return; if(isBlank(r)){nb++;return;} const v=g.of(r); m.set(v,(m.get(v)||0)+1); tot++;});
    brk.innerHTML='<span class="brk-t">By '+g.label+'</span><span class="bk tot" data-name="Breakdown total">Total <b>'+tot+'</b></span>'
      +[...m].sort((a,b)=>(!a[0]-!b[0])||b[1]-a[1]||a[0].localeCompare(b[0],undefined,{numeric:true})).map(([v,c])=>{const col=v&&g.color(v);
        return '<span class="bk" data-name="Breakdown chip"'+(col?' style="--unit:'+col+'"':'')+'>'+esc(v||g.none)+' <b>'+c+'</b></span>';}).join('')
      +(nb?'<span class="bk bl" data-name="Breakdown blank chip">Blank <b>'+nb+'</b></span>':'');
  }
  const onBrkChange=val=>{brkBy=val; try{localStorage.setItem(KEYBK,brkBy);}catch(e){} drawBreakdown();};
  brkSel.addEventListener('change',()=>onBrkChange(brkSel.value));
  railBrk.addEventListener('change',()=>onBrkChange(railBrk.value));
  function rowMatches(r,ignoreDim){
    const d=r.dataset, t=q.value.trim().toLowerCase();
    if(t && !d.text.includes(t) && !utext(r).includes(t)) return false;
    if(ignoreDim!=='unit' && unit.value && d.unit!==unit.value) return false;
    if(ignoreDim!=='loc' && bldg && bldg.value){const bv=bldgClean(r); if(bldg.value===NOBLDG?bv:bv!==bldg.value) return false;}
    if(ignoreDim!=='sev' && sev.value && d.sev!==sev.value) return false;
    if(ignoreDim!=='o2' && o2.value && d.o2!==o2.value) return false;
    if(ignoreDim!=='team' && team.value){const tv=teamOf(r); if(team.value===NOTEAM?tv:tv!==team.value.trim()) return false;}
    if(tasks.checked && +d.tasks===0) return false;
    return true;
  }
  function activeRailFilter(){
    if(railMode==='team')return team.value;
    if(railMode==='unit')return unit.value;
    if(railMode==='loc'&&bldg)return bldg.value;
    return '';
  }
  function toggleRailFilter(val){
    if(railMode==='team'){team.value=team.value===val?'':val;}
    else if(railMode==='unit'){unit.value=unit.value===val?'':val;}
    else if(railMode==='loc'&&bldg){bldg.value=bldg.value===val?'':val;}
    apply();
  }
  srClear.addEventListener('click',()=>toggleRailFilter(activeRailFilter()));
  function drawRail(){
    const hasLoc=GROUPS.loc.avail();
    rtabLoc.hidden=!hasLoc;
    if(railMode==='loc'&&!hasLoc)railMode='team';
    const g=GROUPS[railMode]||GROUPS.team;
    srTitle.textContent=g.title;
    rail.querySelectorAll('[data-rmode]').forEach(b=>b.classList.toggle('on',b.dataset.rmode===railMode));
    let shown=0, printing=0, held=0, real=0, nb=0, ku=0, kw=0, ks=0, kvent=0, kdrips=0, ktasks=0;
    rows.forEach(r=>{
      if(isBlank(r)){nb++; return;}
      real++;
      if(r.classList.contains('hide'))return;
      shown++;
      if(r.classList.contains('pxh')){held++; return;}
      printing++;
      const s=r.dataset.sev;
      if(s==='unstable')ku++; else if(s==='watcher')kw++; else if(s==='stable')ks++;
      if(+r.dataset.vent)kvent++;
      if(+r.dataset.drips>0)kdrips++;
      ktasks+=+r.dataset.tasks||0;
    });
    rtCt.textContent=printing+'/'+real;
    const sub=[];
    if(shown<real)sub.push((real-shown)+' filtered');
    if(held)sub.push(held+' not printed');
    if(nb)sub.push('+'+nb+' blank');
    srKpi.innerHTML='<div class="kpi-main"><span class="kpi-n">'+printing+' <span style="font-weight:500;font-size:10px;color:var(--mute)">of '+real+' printing</span></span>'
      +'<span class="kpi-sub">'+esc(sub.join(' · '))+'</span></div>'
      +'<div class="kpi-tags">'
      +(ku?'<span class="kp u">'+ku+' Unstable</span>':'')
      +(kw?'<span class="kp w">'+kw+' Watcher</span>':'')
      +(ks?'<span class="kp s">'+ks+' Stable</span>':'')
      +(kvent?'<span class="kp">'+kvent+' vent</span>':'')
      +(kdrips?'<span class="kp">'+kdrips+' on drips</span>':'')
      +(ktasks?'<span class="kp">'+ktasks+' task'+(ktasks===1?'':'s')+'</span>':'')
      +'</div>';
    // Build facet cards for the active rail dimension (evaluating other filters so sibling teams/units stay clickable)
    const buckets=new Map();
    rows.forEach(r=>{
      if(isBlank(r)||r.classList.contains('pxh')||!rowMatches(r,railMode))return;
      const raw=g.of(r), key=raw||g.noneVal;
      if(!key)return;
      let b=buckets.get(key);
      if(!b){b={key,raw,label:raw||g.none,n:0,u:0,w:0,s:0,vent:0,drips:0,tasks:0}; buckets.set(key,b);}
      b.n++;
      const sv=r.dataset.sev;
      if(sv==='unstable')b.u++; else if(sv==='watcher')b.w++; else if(sv==='stable')b.s++;
      if(+r.dataset.vent)b.vent++;
      if(+r.dataset.drips>0)b.drips++;
      b.tasks+=+r.dataset.tasks||0;
    });
    const curF=activeRailFilter();
    srClear.hidden=!curF;
    const sorted=[...buckets.values()].sort((a,b)=>(!a.raw-!b.raw)||b.n-a.n||a.label.localeCompare(b.label,undefined,{numeric:true}));
    if(!sorted.length){
      srList.innerHTML='<div class="empty" style="padding:8px 4px;text-align:center">No matching patients</div>';
      return;
    }
    srList.innerHTML=sorted.map(b=>{
      const col=(b.raw&&g.color(b.raw))||'#6b6b6b', isAct=curF===b.key, isDim=!!curF&&!isAct;
      const meta=[];
      if(b.u)meta.push('<span class="mu">'+b.u+' Unstable</span>');
      if(b.w)meta.push('<span class="mw">'+b.w+' Watcher</span>');
      if(b.s)meta.push('<span class="ms">'+b.s+' Stable</span>');
      if(b.vent)meta.push(b.vent+' vent');
      if(b.drips)meta.push(b.drips+' drips');
      if(b.tasks)meta.push(b.tasks+' task'+(b.tasks===1?'':'s'));
      const bar=(b.u||b.w||b.s)?'<span class="rc-bar">'
        +(b.u?'<i style="flex:'+b.u+';background:var(--unstable)"></i>':'')
        +(b.w?'<i style="flex:'+b.w+';background:var(--watch)"></i>':'')
        +(b.s?'<i style="flex:'+b.s+';background:var(--stable)"></i>':'')
        +((b.n-b.u-b.w-b.s)>0?'<i style="flex:'+(b.n-b.u-b.w-b.s)+';background:#d1d3d4"></i>':'')
        +'</span>':'';
      return '<button type="button" class="rcard'+(isAct?' active':isDim?' dim':'')+'" data-rval="'+esc(b.key)+'" data-name="Status rail card" style="--rc:'+col+'" title="'+(isAct?'Showing only '+esc(b.label)+' · click to show all':'Filter to '+esc(b.label))+'">'
        +'<span class="rc-top"><span class="rc-nm">'+esc(b.label)+'</span><span class="rc-ct">'+b.n+'</span></span>'
        +bar
        +(meta.length?'<span class="rc-meta">'+meta.join(' · ')+'</span>':'')
        +'</button>';
    }).join('');
  }
  srList.addEventListener('click',e=>{
    if(document.getElementById('inspect').checked)return;
    const card=e.target.closest('.rcard'); if(!card)return;
    toggleRailFilter(card.dataset.rval);
  });
  function apply(){
    let n=0, real=0, nb=0, nx=0;
    rows.forEach(r=>{
      if(isBlank(r)){nb++; r.classList.remove('hide'); return;}
      real++;
      const ok=rowMatches(r,'');
      r.classList.toggle('hide',!ok); if(ok){n++; if(r.classList.contains('pxh'))nx++;}
    });
    const anyFilter=!!(q.value.trim()||unit.value||(bldg&&bldg.value)||sev.value||o2.value||team.value||tasks.checked);
    resetBtn.classList.toggle('active',anyFilter);
    cnt.classList.toggle('filtered',anyFilter);
    cnt.textContent='Showing '+n+' of '+real+' patients'+(nx?' ('+nx+' not printed)':'')+(nb?' + '+nb+' blank':'');
    syncBldgLegend();
    drawBreakdown();
    drawRail();
  }
  [q,unit,sev,o2,tasks,team].concat(bldg?[bldg]:[]).forEach(el=>el.addEventListener('input',apply));
  resetBtn.addEventListener('click',()=>{q.value='';unit.value='';if(bldg)bldg.value='';sev.value='';o2.value='';team.value='';tasks.checked=false;apply();});
  document.getElementById('print').addEventListener('click',()=>window.print());
  // Sorting
  let cur={key:'location',dir:1};
  function sortBy(key,dir){
    const numeric=['los','age','sevrank','tasks','drips'].includes(key);
    const uf=key.startsWith('uf:'), get=r=>uf?fieldVal(r,key.slice(3)).trim().toLowerCase():r.dataset[key]||'';
    const sorted=rows.filter(r=>!isBlank(r)).sort((a,b)=>{
      let x=get(a), y=get(b);
      if(numeric){x=+x||0;y=+y||0;return (x-y)*dir;}
      if(uf&&!x!==!y)return x?-1:1;
      return x.localeCompare(y,undefined,{numeric:true})*dir||(uf?(a.dataset.location||'').localeCompare(b.dataset.location||'',undefined,{numeric:true}):0);
    });
    sorted.forEach(r=>table.appendChild(r));
    placeBlanks();
    document.querySelectorAll('th[data-key]').forEach(th=>{const s=th.querySelector('.dir'); s.textContent=(th.dataset.key===key)?(dir>0?'\\u25B2':'\\u25BC'):'';});
  }
  document.querySelectorAll('th[data-key]').forEach(th=>th.addEventListener('click',()=>{
    if(document.getElementById('inspect').checked)return;
    const key=th.dataset.key; cur.dir=(cur.key===key)?-cur.dir:1; cur.key=key; sortBy(key,cur.dir);
    sortSel.value=key;
  }));
  sortSel.addEventListener('change',e=>{cur={key:e.target.value,dir:1};sortBy(cur.key,1);});
  // Inspect mode: hover shows the element's glossary name, click copies it
  const insp=document.getElementById('inspect'), tip=document.getElementById('insp-tip'), toast=document.getElementById('insp-toast');
  let hl=null;
  const chain=el=>{const n=[];for(let p=el;p;p=p.parentElement){if(p.dataset&&p.dataset.name)n.unshift(p.dataset.name);}return n.join(' \\u203A ');};
  insp.addEventListener('change',()=>{document.body.classList.toggle('inspect',insp.checked);if(!insp.checked){tip.style.display='none';if(hl){hl.classList.remove('insp-hl');hl=null;}}});
  document.addEventListener('mousemove',e=>{
    if(!insp.checked)return; const t=e.target.closest('[data-name]');
    if(hl&&hl!==t)hl.classList.remove('insp-hl'); hl=t;
    if(!t){tip.style.display='none';return;}
    t.classList.add('insp-hl'); tip.textContent=chain(t); tip.style.display='block';
    tip.style.left=Math.min(e.clientX+12,window.innerWidth-tip.offsetWidth-8)+'px'; tip.style.top=(e.clientY+16)+'px';
  });
  document.addEventListener('click',e=>{
    if(!insp.checked||e.target.closest('.toolbar'))return; const t=e.target.closest('[data-name]'); if(!t)return;
    e.preventDefault(); e.stopPropagation(); const n=chain(t);
    if(navigator.clipboard)navigator.clipboard.writeText(n).catch(()=>{});
    toast.textContent='Copied: '+n; toast.style.display='block'; clearTimeout(toast._t); toast._t=setTimeout(()=>toast.style.display='none',2000);
  },true);
  // Column widths & Section visibility rendering
  const secSum=document.getElementById('sec-sum');
  function render(){
    const rules=[], eff=effHidden();
    cols.forEach((c,i)=>{const off=eff.has(COLNAME[i]); c.style.width=off?'0':base[i];
      if(off)rules.push('.rpt thead th:nth-child('+(i+1)+'),.rpt tr.main>td:nth-child('+(i+1)+'){width:0!important;padding:0!important;border-left:0!important;border-right:0!important;font-size:0!important;overflow:hidden}'
        +'.rpt thead th:nth-child('+(i+1)+')>*,.rpt tr.main>td:nth-child('+(i+1)+')>*{display:none!important}');});
    if(eff.has('Volume')&&eff.has('Labs'))rules.push('.duo{display:none!important}');
    if(eff.has('Volume chart'))rules.push('.ionet-alt{display:block!important}');
    eff.forEach(n=>{if(!COLNAME.includes(n))rules.push('[data-name="'+n.replace(/"/g,'')+'"]{display:none!important}');});
    secStyle.textContent=rules.join(' ');
    const shown=x=>getComputedStyle(x).display!=='none';
    document.querySelectorAll('.rpt .sec').forEach(s=>{let p=s.previousElementSibling; while(p&&!(p.classList.contains('sec')&&shown(p)))p=p.previousElementSibling; s.classList.toggle('lead',!p);});
    document.querySelectorAll('.rpt .vitl,.rpt .pt .pid').forEach(c=>{const it=[...c.children].filter(x=>x.matches('.vi,[data-name="MRN"],[data-name="Date of birth"]')&&shown(x)); it.forEach((x,i)=>x.classList.toggle('endvis',i===it.length-1));});
    document.querySelectorAll('[data-sec]').forEach(cb=>{cb.checked=!hidden.has(cb.dataset.sec);});
    const nhid=hidden.size;
    secSum.textContent=(nhid?'Sections ('+nhid+' hidden) \\u25be':'Sections \\u25be');
    secSum.classList.toggle('has-hid',nhid>0);
    teamL.style.display=eff.has('Team chip')?'none':'';
    document.body.classList.toggle('portrait',orient==='portrait');
    const pw=PAPERS[paper].map(x=>(x-.6)*96), W=orient==='portrait'?pw[0]:pw[1];
    pageSz.textContent='@page{size:'+paper+' '+orient+';margin:.3in} @media screen{body.preview .page{width:'+Math.round(W+.6*96)+'px;max-width:none;padding:.3in}}'; orientSel.value=orient; paperSel.value=paper;
  }
  function saveW(){try{localStorage.setItem(keyW(orient),JSON.stringify({d:defs(orient).join(),w:base}));}catch(e){}}
  function saveS(){try{localStorage.setItem(KEYS,JSON.stringify([...hidden]));}catch(e){}}
  ths.forEach((th,i)=>{
    if(i===ths.length-1)return;
    const h=document.createElement('div'); h.className='rz'; th.appendChild(h);
    h.addEventListener('click',e=>e.stopPropagation());
    h.addEventListener('mousedown',e=>{
      e.preventDefault(); e.stopPropagation();
      let j=i+1; while(j<ths.length-1&&hidden.has(COLNAME[j]))j++;
      const x0=e.clientX, w0=ths[i].getBoundingClientRect().width, w1=ths[j].getBoundingClientRect().width, tw=table.getBoundingClientRect().width;
      h.classList.add('on'); document.body.classList.add('resizing');
      function move(ev){const d=Math.max(-(w0-90),Math.min(w1-90,ev.clientX-x0)); base[i]=((w0+d)/tw*100).toFixed(2)+'%'; base[j]=((w1-d)/tw*100).toFixed(2)+'%'; render();}
      function up(){document.removeEventListener('mousemove',move);document.removeEventListener('mouseup',up);h.classList.remove('on');document.body.classList.remove('resizing');saveW();optMsg.textContent='';}
      document.addEventListener('mousemove',move); document.addEventListener('mouseup',up);
    });
  });
  document.getElementById('cols').addEventListener('click',()=>{base=defs(orient).slice();optMsg.textContent='';render();try{localStorage.removeItem(keyW(orient));}catch(e){}});
  orientSel.addEventListener('change',()=>{orient=orientSel.value;base=loadW(orient);optMsg.textContent='';render();try{localStorage.setItem(KEYO,orient);}catch(e){}});
  paperSel.addEventListener('change',()=>{paper=paperSel.value;base=loadW(orient);optMsg.textContent='';render();try{localStorage.setItem(KEYPS,paper);}catch(e){}});
  // Optimize widths
  const page=()=>{const [w,h]=PAPERS[paper].map(x=>(x-.6)*96); return orient==='portrait'?[w,h]:[h,w];};
  const STEP=5, KMIN=8, optBtn=document.getElementById('optimize'), notesMin=document.getElementById('notes-min'), KEYNM='cores-report-notes-min-v1';
  try{const s=localStorage.getItem(KEYNM); if(s!==null&&s!==''&&isFinite(+s))notesMin.value=s;}catch(e){}
  notesMin.addEventListener('change',()=>{try{localStorage.setItem(KEYNM,notesMin.value);}catch(e){}});
  const tick=()=>new Promise(r=>setTimeout(r,0));
  async function optimize(){
    const [W,PH]=page(), eff=effHidden(), n=cols.length, notes=COLNAME.indexOf('Notes column');
    const vis=COLNAME.map(c=>!eff.has(c)), idx=[...Array(n).keys()].filter(i=>vis[i]), ni=idx.indexOf(notes);
    const snapc=COLNAME.indexOf('Snapshot column'), SNAPMIN=2*166+12+2*5+1, datac=COLNAME.indexOf('Vitals column'), DATAMIN=eff.has('Labs')||eff.has('Volume')?0:__DATAMIN__;
    const mins=idx.map(i=>i===notes?Math.max(KMIN,Math.ceil((parseFloat(notesMin.value)||0)*96/STEP)):i===snapc?Math.max(KMIN,Math.ceil(SNAPMIN/STEP)):i===datac?Math.max(KMIN,Math.ceil(DATAMIN/STEP)):KMIN), minSum=mins.reduce((a,b)=>a+b,0);
    const fixedCols=[...Array(n).keys()].filter(i=>vis[i]&&!idx.includes(i));
    if(!idx.length){optMsg.textContent='No columns to optimize';return;}
    const pct=base.map((b,i)=>vis[i]?parseFloat(b)||0:0), pctSum=pct.reduce((a,b)=>a+b,0)||1, curPx=pct.map(x=>x/pctSum*W);
    const box=document.createElement('div'); box.className='pm'; box.style.width=W+'px';
    const hd=document.querySelector('.rpt-head').cloneNode(true), t=table.cloneNode(true);
    t.removeAttribute('id'); t.querySelectorAll('.rz,.noprint,tbody.hide,tbody.pxh,.teamchip.empty').forEach(x=>x.remove());
    const blc=bldgLeg.hidden?null:bldgLeg.cloneNode(true); if(blc)blc.removeAttribute('id');
    const bkc=brk.hidden?null:brk.cloneNode(true); if(bkc)bkc.removeAttribute('id');
    box.appendChild(hd); if(blc)box.appendChild(blc); if(bkc)box.appendChild(bkc); box.appendChild(t); document.body.appendChild(box);
    try{
      const tcols=[...t.querySelectorAll('colgroup col')], blk=[...t.querySelectorAll('tbody.blk')], P=blk.length;
      if(!P){optMsg.textContent='No patients shown';return;}
      const wrap=blk.map(b=>[...b.querySelector('tr.main').children].map(td=>{const d=document.createElement('div');d.className='pmw';while(td.firstChild)d.appendChild(td.firstChild);td.appendChild(d);return d;}));
      const setW=px=>{tcols.forEach((c,i)=>c.style.width=px[i]+'px'); t.style.width=px.reduce((a,b)=>a+b,0)+'px';};
      const KMAX=Math.floor(W*0.8/STEP);
      const H=idx.map(()=>blk.map(()=>new Float32Array(KMAX+1))), fitK=idx.map(()=>new Int16Array(P).fill(-1));
      for(let k=KMIN;k<=KMAX;k++){
        setW(cols.map((c,i)=>idx.includes(i)?k*STEP:curPx[i]));
        idx.forEach((i,a)=>{for(let p=0;p<P;p++){const d=wrap[p][i]; H[a][p][k]=d.offsetHeight; if(fitK[a][p]<0&&d.scrollWidth<=d.clientWidth+1)fitK[a][p]=k;}});
        if(k%8===0){optMsg.textContent='Measuring… '+Math.round(100*(k-KMIN)/(KMAX-KMIN))+'%'; await tick();}
      }
      const avail=W-fixedCols.reduce((s,i)=>s+curPx[i],0), U=Math.floor((avail-idx.length)/STEP);
      if(minSum>U){optMsg.textContent='The Notes minimum leaves no room; lower it';return;}
      const clipped=g=>{let c=0;for(let a=0;a<idx.length;a++)for(let p=0;p<P;p++)if(fitK[a][p]>g[a])c+=fitK[a][p]-g[a];return c;};
      const realClips=()=>{let c=0;idx.forEach((i,a)=>{for(let p=0;p<P;p++){const d=wrap[p][i];if(fitK[a][p]>=0&&d.scrollWidth>d.clientWidth+1)c++;}});return c;};
      setW(curPx);
      const headH=hd.getBoundingClientRect().height+8+(blc?blc.getBoundingClientRect().height+6:0)+(bkc?bkc.getBoundingClientRect().height+6:0), theadH=t.tHead.getBoundingClientRect().height;
      const nowH=blk.map(b=>b.getBoundingClientRect().height), clipsBefore=realClips();
      const fixedH=wrap.map(w=>Math.max(0,...fixedCols.map(i=>w[i].offsetHeight)));
      const extra=blk.map((b,p)=>nowH[p]-Math.max(fixedH[p],...idx.map(i=>wrap[p][i].offsetHeight)));
      const PAGEH=PH-6, pages=hs=>{let pg=1,y=headH+theadH,start=y;for(const h of hs){if(y+h>PAGEH&&y>start){pg++;y=start=theadH;}y+=h;while(y>PAGEH){pg++;y=theadH+(y-PAGEH);}}return pg;};
      const heights=g=>blk.map((b,p)=>{let m=fixedH[p];for(let a=0;a<idx.length;a++){const v=H[a][p][Math.min(g[a],KMAX)];if(v>m)m=v;}return m+extra[p];});
      const cost=g=>{const hs=heights(g);return clipped(g)*1e9+pages(hs)*1e7+hs.reduce((a,b)=>a+b,0);};
      const fix=g=>{
        let d=U-g.reduce((a,b)=>a+b,0);
        for(let a=0;d!==0;a=(a+1)%g.length){if(d>0){g[a]++;d--;}else if(g[a]>mins[a]){g[a]--;d++;}}
        return g;
      };
      const search=g=>{
        let c=cost(g);
        for(let better=true;better;){
          better=false; let bestC=c,best=null;
          for(let a=0;a<g.length;a++)for(let b=0;b<g.length;b++)if(a!==b)for(const k of [1,2,4,8,16,32]){
            if(g[a]-k<mins[a])break;
            g[a]-=k;g[b]+=k; const v=cost(g); if(v<bestC-1e-6){bestC=v;best=[a,b,k];} g[a]+=k;g[b]-=k;
          }
          if(best){g[best[0]]-=best[2];g[best[1]]+=best[2];c=bestC;better=true;}
        }
        return [c,g];
      };
      optMsg.textContent='Searching…'; await tick();
      let [bestC,bestG]=search(fix(idx.map((i,a)=>Math.max(mins[a],Math.floor(curPx[i]/STEP))))), seed=1+Math.floor(Math.random()*2147483646);
      const rnd=()=>(seed=(seed*16807)%2147483647)/2147483647, free=U-minSum;
      for(let s=0;s<40;s++){
        const w=idx.map(()=>-Math.log(rnd()+1e-9)), ws=w.reduce((a,b)=>a+b,0);
        const [c,g]=search(fix(w.map((x,a)=>mins[a]+Math.floor(free*x/ws))));
        if(c<bestC){bestC=c;bestG=g;}
      }
      if(ni>=0){
        const keep=Math.floor(cost(bestG)/1e7);
        for(let moved=true;moved;){moved=false;
          for(let a=0;a<bestG.length;a++)if(a!==ni&&bestG[a]>mins[a]){bestG[a]--;bestG[ni]++; if(Math.floor(cost(bestG)/1e7)===keep)moved=true; else{bestG[a]++;bestG[ni]--;}}}
      }
      const px=curPx.slice(); idx.forEach((i,a)=>px[i]=bestG[a]*STEP+1);
      const big=ni>=0?notes:idx.reduce((m,i)=>px[i]>px[m]?i:m,idx[0]); px[big]+=avail-idx.reduce((s,i)=>s+px[i],0);
      const before=pages(nowH), totBefore=nowH.reduce((a,b)=>a+b,0);
      setW(px); const newH=blk.map(b=>b.getBoundingClientRect().height), after=pages(newH), totAfter=newH.reduce((a,b)=>a+b,0), clipsAfter=realClips();
      const cutBefore=clipped(idx.map(i=>curPx[i]/STEP)), cutAfter=clipped(bestG);
      const pl=x=>'~'+x+' page'+(x>1?'s':''), cl=x=>x?'; '+x+' cell'+(x>1?'s':'')+' still cut off at the right edge (hide a section to make room)':'';
      const wider=ni>=0&&px[notes]>curPx[notes]+STEP, inch=x=>(x/96).toFixed(2).replace(/0$/,'')+' in';
      const under=ni>=0&&curPx[notes]<mins[ni]*STEP-1;
      if(!under&&!(cutAfter<cutBefore-0.5||(cutAfter<cutBefore+0.5&&(after<before||(after===before&&(totAfter<totBefore*0.995||wider)))))){optMsg.textContent='Already as tight as it gets: '+pl(before)+' '+paper+' '+orient+cl(clipsBefore);return;}
      cols.forEach((c,i)=>{if(vis[i])base[i]=(px[i]/W*100).toFixed(3)+'%';});
      render(); saveW();
      optMsg.textContent='Optimized for '+paper+' '+orient+': '+pl(before)+' \\u2192 '+pl(after)+', '+Math.abs(Math.round(100*(1-totAfter/totBefore)))+(totAfter<=totBefore?'% shorter':'% taller')
        +(clipsBefore>clipsAfter?', '+(clipsBefore-clipsAfter)+' fewer cells cut off':'')+(ni>=0?', Notes '+inch(curPx[notes])+' \\u2192 '+inch(px[notes]):'')+cl(clipsAfter);
    }finally{box.remove();}
  }
  optBtn.addEventListener('click',async()=>{optBtn.disabled=true;try{await optimize();}catch(err){optMsg.textContent='Optimize failed: '+err.message;}finally{optBtn.disabled=false;}});
  document.querySelectorAll('[data-sec]').forEach(cb=>cb.addEventListener('change',()=>{if(cb.checked)hidden.delete(cb.dataset.sec);else hidden.add(cb.dataset.sec);render();refreshLists();saveS();apply();}));
  document.getElementById('sec-all').addEventListener('click',()=>{hidden.clear();render();refreshLists();saveS();apply();});
  document.addEventListener('click',e=>{const m=document.getElementById('secmenu'); if(m.open&&!m.contains(e.target))m.open=false;});
  document.getElementById('secmenu').addEventListener('toggle',e=>{const m=e.target; if(m.open){const b=m.querySelector('summary').getBoundingClientRect(); m.querySelector('.menu').style.top=Math.round(b.bottom+4)+'px';}});
  // Initialize UI state
  buildMenu(); buildTeamChips(); buildFields(); refreshLists(); syncRailVisibility(); render(); sortBy('location',1); apply();
  document.addEventListener('cores-rows-changed',()=>{buildTeamChips(); refreshLists(); apply();});
  // Saved views ("profiles", e.g. MICU, Consults)
  const KEYP='cores-report-profiles-v1', KEYPA='cores-report-profile-active-v1';
  const isPref=k=>k.startsWith('cores-report-')&&!k.startsWith('cores-report-data-')&&!k.startsWith('cores-report-profile');
  const profSel=document.getElementById('prof'), profMenu=document.getElementById('profmenu'), profFile=document.getElementById('prof-file');
  const snap=()=>{const o={};try{for(let i=0;i<localStorage.length;i++){const k=localStorage.key(i);if(isPref(k))o[k]=localStorage.getItem(k);}}catch(e){}return o;};
  const same=(a,b)=>{const ka=Object.keys(a),kb=Object.keys(b);return ka.length===kb.length&&ka.every(k=>a[k]===b[k]);};
  let profs={}, active='';
  try{const s=JSON.parse(localStorage.getItem(KEYP)||'null'); if(s&&typeof s==='object')profs=s; active=localStorage.getItem(KEYPA)||'';}catch(e){}
  if(!profs[active])active='';
  const saveP=()=>{try{localStorage.setItem(KEYP,JSON.stringify(profs));localStorage.setItem(KEYPA,active);return true;}catch(e){alert('Could not save profiles: '+e.message);return false;}};
  function listP(){
    const changed=active&&!same(profs[active],snap());
    profSel.innerHTML='<option value="">(unsaved)</option>'+Object.keys(profs).sort((a,b)=>a.localeCompare(b)).map(n=>{
      const o=document.createElement('option'); o.value=n; o.textContent=n+(n===active&&changed?' (changed)':''); return o.outerHTML;}).join('');
    profSel.value=active;
  }
  listP(); setInterval(()=>{if(document.activeElement!==profSel)listP();},2000);
  const askName=(msg,def)=>{const n=(prompt(msg,def||'')||'').trim(); if(!n)return ''; if(profs[n]&&n!==def&&!confirm('Replace the profile "'+n+'"?'))return ''; return n;};
  function saveAs(){const n=askName('Name for this view (e.g. MICU, Consults):'); if(!n)return; profs[n]=snap(); active=n; saveP(); listP();}
  function applyP(n){
    try{Object.keys(snap()).forEach(k=>localStorage.removeItem(k)); for(const k in profs[n])if(isPref(k))localStorage.setItem(k,profs[n][k]); localStorage.setItem(KEYPA,n);}
    catch(e){alert('Could not apply the profile: '+e.message);return;}
    location.reload();
  }
  profSel.addEventListener('change',()=>{const n=profSel.value; if(n)return applyP(n); active=''; saveP(); listP();});
  document.getElementById('prof-revert').addEventListener('click',()=>{profMenu.open=false; if(!active)return alert('Choose a profile first.'); applyP(active);});
  document.getElementById('prof-save').addEventListener('click',()=>{if(!active)return saveAs(); profs[active]=snap(); saveP(); listP();});
  document.getElementById('prof-saveas').addEventListener('click',()=>{profMenu.open=false; saveAs();});
  document.getElementById('prof-rename').addEventListener('click',()=>{profMenu.open=false; if(!active)return alert('Choose a profile first.');
    const n=askName('New name for "'+active+'":',active); if(!n||n===active)return; profs[n]=profs[active]; delete profs[active]; active=n; saveP(); listP();});
  document.getElementById('prof-del').addEventListener('click',()=>{profMenu.open=false; if(!active)return alert('Choose a profile first.');
    if(!confirm('Delete the profile "'+active+'"? The current view stays as it is.'))return; delete profs[active]; active=''; saveP(); listP();});
  document.getElementById('prof-export').addEventListener('click',()=>{profMenu.open=false; if(!Object.keys(profs).length)return alert('No profiles saved yet.');
    const a=document.createElement('a'); a.href=URL.createObjectURL(new Blob([JSON.stringify({'cores-report-profiles':1,profiles:profs},null,1)],{type:'application/json'}));
    a.download='Cores Report profiles.json'; document.body.appendChild(a); a.click(); a.remove(); setTimeout(()=>URL.revokeObjectURL(a.href),1000);});
  document.getElementById('prof-import').addEventListener('click',()=>{profMenu.open=false; profFile.value=''; profFile.click();});
  profFile.addEventListener('change',()=>{const f=profFile.files[0]; if(!f)return; f.text().then(txt=>{
    const d=JSON.parse(txt), ps=d&&d['cores-report-profiles']&&d.profiles; if(!ps||typeof ps!=='object')throw new Error('not a Cores Report profiles file');
    const got={}; for(const n in ps){const p=ps[n]; if(!n.trim()||!p||typeof p!=='object')continue; const c={}; for(const k in p)if(isPref(k)&&typeof p[k]==='string')c[k]=p[k]; got[n.trim()]=c;}
    const names=Object.keys(got), clash=names.filter(n=>profs[n]); if(!names.length)throw new Error('it holds no profiles');
    if(clash.length&&!confirm('Replace '+clash.length+' existing profile'+(clash.length>1?'s':'')+' ('+clash.join(', ')+')?'))return;
    Object.assign(profs,got); saveP(); listP(); alert('Imported '+names.length+' profile'+(names.length>1?'s':'')+': '+names.join(', '));
  }).catch(e=>alert('Could not import: '+e.message));});
  document.addEventListener('click',e=>{if(profMenu.open&&!profMenu.contains(e.target))profMenu.open=false;});
  // `cores print`: #print or #print-close opens the print dialog once ready
  const h=(location.hash||'').replace(/^#/,''), qp=new URLSearchParams(location.search).get('print');
  const auto=(h==='print'||h==='print-close')?h:(qp==='1'?'print':'');
  window.__coresAutoPrint=auto;
  if(auto){
    try{history.replaceState(null,'',location.pathname);}catch(e){}
    if(auto==='print-close')window.addEventListener('afterprint',()=>setTimeout(()=>window.close(),300));
    const go=()=>setTimeout(()=>window.print(),400);
    if(document.readyState==='complete')go(); else window.addEventListener('load',go);
  }
})();
"""


def e(s):
    return html.escape(str(s if s is not None else ''))


def sev_chip(sev):
    if not sev:
        return ''
    return f'<span class="sev {SEV_CLASS.get(sev.lower(), "")}" data-name="Severity chip">{e(sev)}</span>'


def flag(kind, value):
    """Wrap a vital value; red if outside VITAL_NORMAL[kind]. A temperature under 50 is in degrees C (the Medicine
    report charts C, the others F)."""
    if value in ('', None):
        return ''
    try:
        if kind == 'temp' and float(value) < 50:
            kind = 'temp_c'
        lo, hi = VITAL_NORMAL[kind]
        abn = not (lo <= float(value) <= hi)
    except (ValueError, KeyError):
        abn = False
    return f'<span class="{"abn" if abn else ""}">{e(value)}</span>'


# O2 delivery as shown after SpO2 ("SpO2 93% on NC"); each comma-separated part CORES lists is shortened if known
O2_SHORT = {'room air': 'RA', 'nasal cannula': 'NC', 'high flow nasal cannula': 'HFNC', 'ventilator': 'vent',
            'non-rebreather mask': 'NRB'}


def o2_text(o2):
    return ', '.join(O2_SHORT.get(p.strip().lower(), p.strip()) for p in (o2 or '').split(',') if p.strip())


def render_vitals(r):
    v = r['vitals']
    last = lambda k: v.get(k, {}).get('last', '')
    # BP: prefer the arterial line when present, else cuff
    art = last('art_bp')
    if art and art != '/':
        sbp, _, dbp = art.partition('/')
        mapv, src = last('map_invasive') or last('map_noninvasive'), 'arterial line'
    else:
        sbp, dbp = last('sbp'), last('dbp')
        mapv, src = last('map_noninvasive') or last('map_invasive'), 'cuff'
    bp = ''
    if sbp or dbp or mapv:
        bp = f'{flag("sbp", sbp)}/{flag("dbp", dbp)}' if (sbp or dbp) else ''
        bp += f'{" " if bp else ""}({flag("map", mapv)})' if mapv else ''
    # "T 98.6 °F | HR 80 bpm | BP 120/70 (87) mmHg | RR 16 bpm | SpO2 96% on NC | GCS 15"; RR and GCS only where the
    # report has them (I-PASS, Medicine). A temperature under 50 is in degrees C, as in flag().
    t = num(last('temp'))
    cells = [('T', 'Temperature', flag('temp', last('temp')), ' °C' if t is not None and t < 50 else ' °F'),
             ('HR', 'Heart rate', flag('hr', last('hr')), ' bpm'), ('BP', 'Blood pressure', bp, ' mmHg'),
             ('RR', 'Respiratory rate', flag('rr', last('rr')), ' bpm'), ('SpO2', 'SpO2', flag('spo2', last('spo2')), '%'),
             ('GCS', 'GCS', e(last('gcs')) if last('gcs') else '', '')]
    o2, after = o2_text(r.get('o2_delivery')), {}
    if o2 and cells[4][2]:
        after['SpO2'] = f' <span data-name="O2 delivery">on {e(o2)}</span>'
    elif o2:                                     # no SpO2 to hang it on
        cells.insert(5, ('O2', 'O2 delivery', e(o2), ''))
    cells = [c for c in cells if c[2]]           # only the vitals CORES actually reported
    if not cells:
        return ''
    items = '<wbr>'.join(f'<span class="vi" data-name="{n}"' + (f' title="BP from the {src}"' if k == 'BP' else '')
                         + f'><b>{k}</b> {c}' + (f'<span class="unit">{u}</span>' if u else '') + after.get(k, '') + '</span>'
                         for k, n, c, u in cells)
    return f'<div class="sec" data-name="Vitals"><h4>Vitals</h4><div class="vitl">{items}</div></div>'


def render_ventilation(r):
    out = ''
    if r.get('vent'):
        v = r['vent']
        known = {'mode'} | {k for k, _ in VENT_SETTINGS} | {k for k, _ in VENT_MEASURED}
        settings = ([e(v['mode'])] if v.get('mode') else []) + [f'{lbl} {e(v[k])}' for k, lbl in VENT_SETTINGS if v.get(k)]
        measured = [f'{lbl} {e(v[k])}' for k, lbl in VENT_MEASURED if v.get(k)] + [f'{e(k)} {e(val)}' for k, val in v.items() if k not in known]
        if settings:
            out += f'<div class="gas" data-name="Vent settings"><b>Set</b> {" · ".join(settings)}</div>'
        if measured:
            out += f'<div class="gas" data-name="Vent measurements"><b>Measured</b> {" · ".join(measured)}</div>'
    for g in r.get('gases') or []:
        vals = ' '.join(f'<b>{e(k)}</b> {e(v)}' for k, v in g['values'].items())
        out += f'<div class="gas" data-name="Blood gas"><b>{e(g["type"])}</b> <span class="kv">({e(g["time"])})</span> {vals}</div>'
    return (f'<div class="sec" data-name="Ventilation"><h4>Ventilation</h4>{out}</div>') if out else ''


def num(s):
    try:
        return float(str(s).replace(',', ''))
    except (TypeError, ValueError):
        return None


def vbar(x, y0, y1, w, fill, round_end=True, extra=''):
    """Vertical bar of width w centred on x, from baseline y0 to tip y1; square at the baseline, 4px-rounded at
    the data end unless round_end is False (used where a second segment continues the bar)."""
    if y0 == y1:
        return ''
    h = abs(y1 - y0)
    rad = min(4, w / 2, h) if round_end else 0
    xl, xr = x - w / 2, x + w / 2
    if y1 < y0:  # up
        path = f'M{xl},{y0} V{y1 + rad} a{rad},{rad} 0 0 1 {rad},-{rad} H{xr - rad} a{rad},{rad} 0 0 1 {rad},{rad} V{y0} Z'
    else:        # down
        path = f'M{xl},{y0} V{y1 - rad} a{rad},{rad} 0 0 0 {rad},{rad} H{xr - rad} a{rad},{rad} 0 0 0 {rad},-{rad} V{y0} Z'
    return f'<path d="{path}" fill="{fill}"{extra}/>'


def io_day_labels(cols, report_date):
    """Replace CORES's 'Tdy' / 'Yst' with the report date and the day before, in the same M/D form CORES uses
    for the third column (e.g. 9/15, 9/14). Other labels pass through unchanged."""
    m = re.match(r'(\d{2})/(\d{2})/(\d{2})', report_date or '')
    if not m:
        return cols
    today = datetime.date(2000 + int(m.group(3)), int(m.group(1)), int(m.group(2)))
    fmt = lambda d: f'{d.month}/{d.day}'
    sub = {'tdy': fmt(today), 'today': fmt(today), 'yst': fmt(today - datetime.timedelta(days=1)), 'yesterday': fmt(today - datetime.timedelta(days=1))}
    return [sub.get(c.strip().lower(), c) for c in cols]


# Lucide icons (lucide.dev, ISC License, Copyright (c) Lucide Contributors): the inside of each 24x24 SVG
LUCIDE = {
    'biohazard': '<circle cx="12" cy="11.9" r="2"/><path d="M6.7 3.4c-.9 2.5 0 5.2 2.2 6.7C6.5 9 3.7 9.6 2 11.6"/><path d="m8.9 10.1 1.4.8"/>'
                 '<path d="M17.3 3.4c.9 2.5 0 5.2-2.2 6.7 2.4-1.2 5.2-.6 6.9 1.5"/><path d="m15.1 10.1-1.4.8"/>'
                 '<path d="M16.7 20.8c-2.6-.4-4.6-2.6-4.7-5.3-.2 2.6-2.1 4.8-4.7 5.2"/><path d="M12 13.9v1.6"/>'
                 '<path d="M13.5 5.4c-1-.2-2-.2-3 0"/><path d="M17 16.4c.7-.7 1.2-1.6 1.5-2.5"/><path d="M5.5 13.9c.3.9.8 1.8 1.5 2.5"/>',
    'square-sigma': '<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M16 8.9V7H8l4 5-4 5h8v-1.9"/>',
    'square-arrow-right-enter': '<path d="m10 16 4-4-4-4"/><path d="M3 12h11"/>'
                                '<path d="M3 8V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-3"/>',
    'square-arrow-right-exit': '<path d="M10 12h11"/><path d="m17 16 4-4-4-4"/>'
                               '<path d="M21 6.344V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-1.344"/>',
}


def icon(name, size, color, rotate=0, x=None, y=None, extra='', stroke=2.5):
    """A Lucide icon as an <svg> of size px, stroked in color (stroke wide, in 24ths of the icon) and turned rotate
    degrees clockwise; x and y place it inside another SVG."""
    pos = f' x="{x:g}" y="{y:g}"' if x is not None else ''
    body = LUCIDE[name] if not rotate else f'<g transform="rotate({rotate} 12 12)">{LUCIDE[name]}</g>'
    return (f'<svg{pos} width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="{stroke:g}" '
            f'stroke-linecap="round" stroke-linejoin="round"{extra}>{body}</svg>')


# Volume chart: intake bars in UAB Green, urine in Healing Teal, other output in the lighter Trust Teal edged in Healing
# Teal so that it still shows on white (B&W replaces all three, see the CSS)
IO_IN, IO_OUT, IO_OTHER, IO_OTHER_EDGE = '#1a5632', '#007580', '#68c6b8', ' stroke="#007580" stroke-width=".7"'


def io_chart(io, report_date='', total=''):
    """Mirror columns per day, drawn at fixed pixel size so its text matches the report (10px): intake (UAB Green)
    rises from a baseline, output (teal) hangs below it with urine solid at the baseline and other output
    continuing as a wash, connected; today's column is left out, only the days before it are shown. Under the bars a
    small table: In, Out and Net rows (labelled with icons), one value per day. The legend sits GAP to the right of the bars, its middle entry level with the zero line, and total
    (the net since admission) GAP to the right of the table."""
    cols = io_day_labels(io['columns'], report_date)
    rows = io['rows']
    get = lambda k, i: num(rows[k][i]) if k in rows and i < len(rows[k]) else None
    days = []
    for i, c in enumerate(cols):
        if io['columns'][i].strip().lower() in ('tdy', 'today'):
            continue
        i_, o_, u_, n_ = get('Intake', i), get('Output', i), get('Urine', i), get('Net', i)
        if i_ is None and o_ is None:
            continue
        days.append((c, i_, o_, u_, n_))
    if not days:
        return ''
    peak = max(max(i_ or 0, o_ or 0) for _, i_, o_, _, _ in days) or 1
    FS, BW, SLOT, MAXH, G, ROW = 10, 10, 30, 24, 14, 11   # G = left gutter for the row icons, ROW = table row pitch
    GAP, LEGW, ICON = 8, 78, 10                           # bars to legend; legend / total width; icon size
    y_day, base = 9, 13 + MAXH                   # day-label baseline; zero line
    y_in = base + MAXH + ROW                     # table rows under the bars; a rule above Net, as under a sum
    y_out, y_net = y_in + ROW, y_in + 2 * ROW + 2
    X1 = G + SLOT * len(days)                    # right end of the bars and the table
    W, H = X1 + GAP + LEGW, round(y_net + 3)
    px = lambda v: MAXH * v / peak
    txt = lambda x, y, s, **kw: '<text x="%s" y="%s" text-anchor="%s" font-size="%s" font-weight="%s" fill="%s">%s</text>' % (
        x, y, kw.get('anchor', 'middle'), kw.get('size', FS), kw.get('weight', 400), kw.get('fill', '#6b6b6b'), e(s))
    val = lambda v, sign='': '—' if v is None else format(v, sign + 'g')
    svg = [f'<svg class="iochart" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-label="Intake and output by day">']
    for k, (c, i_, o_, u_, n_) in enumerate(days):
        x = G + SLOT * (k + 0.5)
        tip = f'{c}: in {val(i_)} · out {val(o_)}' + (f' (urine {u_:g})' if u_ is not None else '') + (f' · net {n_:+g}' if n_ is not None else '')
        svg.append(f'<g data-name="{e(c)} I&amp;O"><title>{e(tip)}</title>')
        svg.append(txt(x, y_day, c))
        if (i_ or 0) > 0:
            svg.append(vbar(x, base, base - px(i_), BW, IO_IN, extra=' class="bar-in"'))
        if (o_ or 0) > 0:
            bot = base + px(o_)
            if u_ is None or u_ >= o_:
                svg.append(vbar(x, base, bot, BW, IO_OUT, extra=' class="bar-ur"'))
            elif u_ <= 0:
                svg.append(vbar(x, base, bot, BW, IO_OTHER, extra=IO_OTHER_EDGE + ' class="bar-ot"'))
            else:
                yu = base + px(u_)
                svg.append(vbar(x, base, yu, BW, IO_OUT, round_end=False, extra=' class="bar-ur"'))
                svg.append(vbar(x, yu, bot, BW, IO_OTHER, extra=IO_OTHER_EDGE + ' class="bar-ot"'))
        svg.append(txt(x, y_in, val(i_), size=9.5, fill='#1c1c1c'))
        svg.append(txt(x, y_out, val(o_), size=9.5, fill='#1c1c1c'))
        svg.append(txt(x, y_net, val(n_, '+'), size=9.5, weight=700, fill='#1c1c1c'))
        svg.append('</g>')
    svg.append(f'<line x1="0" y1="{base}" x2="{X1}" y2="{base}" stroke="#bdbdbd" stroke-width="1"/>')
    svg.append(f'<line x1="{G}" y1="{y_out + 3.5}" x2="{X1}" y2="{y_out + 3.5}" stroke="#cfcfcf" stroke-width="1"/>')
    svg.append('<g data-name="Volume legend">')
    for dy, label, extra in ((-11, 'Intake', f' fill="{IO_IN}" class="bar-in"'), (0, 'Urine', f' fill="{IO_OUT}" class="bar-ur"'),
                             (11, 'Other out', f' fill="{IO_OTHER}"{IO_OTHER_EDGE} class="bar-ot"')):
        svg.append(f'<rect x="{X1 + GAP}" y="{base + dy - 4}" width="8" height="8" rx="2"{extra}/>')
        svg.append(txt(X1 + GAP + 11, base + dy + 3, label, anchor='start', size=9))
    svg.append('</g>')
    mid = lambda y: y - 3.3 - ICON / 2          # top of an icon centred on a 9.5px text row with baseline y
    for y, name, kind, rot, stroke, tip in ((y_in, 'In row label', 'square-arrow-right-enter', 90, 3, 'In'),
                                            (y_out, 'Out row label', 'square-arrow-right-exit', 90, 3, 'Out'),
                                            (y_net, 'Net row label', 'square-sigma', 0, 2.5, 'Net')):
        svg.append(f'<g data-name="{name}"><title>{tip}</title>{icon(kind, ICON, "#1c1c1c", rot, 0, mid(y), stroke=stroke)}</g>')
    if total:                                    # "Σcum = 1250 mL" level with Out; Σ and its subscript bold, the rest regular
        svg.append(f'<g data-name="Net I&amp;O since admission"><title>Net I&amp;O since admission</title>'
                   f'<text x="{X1 + GAP}" y="{y_out}" font-size="9.5" fill="#1c1c1c"><tspan font-weight="700" font-size="14">&#931;</tspan>'
                   f'<tspan font-weight="700" font-size="7" dy="2.5">cum</tspan><tspan dy="-2.5"> = {e(total)}</tspan></text></g>')
    svg.append('</svg>')
    return ''.join(svg)


def render_io(r, report_date=''):
    io = r.get('io')
    cum = r.get('net_io_since_admission')
    if not io and not cum:
        return ''
    chart = io_chart(io, report_date, cum or '') if io else ''
    if not chart and not cum:                    # e.g. only today's column had values
        return ''
    out = '<div class="sec" data-name="Volume"><h4>Volume</h4>'
    if chart:
        out += f'<div class="iowrap" data-name="Volume chart">{chart}</div>'
    if cum:   # beside a chart the total is drawn in it; this copy shows only when there is none, or it is hidden
        out += (f'<div class="ionet{" ionet-alt" if chart else ""}" data-name="Net I&amp;O since admission" '
                f'title="Net I&amp;O since admission"><b>&Sigma;<sub>cum</sub></b> = {e(cum)}</div>')
    return out + '</div>'


def render_tld(r):
    tld = r.get('tld') or []
    if not tld:
        return ''
    lis = ''.join(f'<li data-name="TLD item">{("<span class=days>d" + e(x["days"]) + "</span> ") if x.get("days") is not None else ""}{e(x["description"])}</li>' for x in tld)
    return f'<div class="sec" data-name="Tubes / Lines / Drains"><h4>Tubes / Lines / Drains</h4><ul class="lines">{lis}</ul></div>'


def render_trends(r):
    names = {'glucose_trend': 'Glucose trend', 'lactate_trend': 'Lactic acid trend'}
    trends = [(k, r.get(k)) for k in names if r.get(k)]
    if not trends:
        return ''
    out = ''.join(f'<div class="trend" data-name="{names[k]}"><b>{names[k].split()[0]}</b> {e(" → ".join(v))}</div>' for k, v in trends)
    return f'<div data-name="Trends">{out}</div>'


LINE = '#9a9a9a'


def _t(x, y, s, anchor='middle', weight=700, fill='#1c1c1c'):
    """SVG text; s is already-escaped text or markup (values come through disp())."""
    return f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="10" font-weight="{weight}" fill="{fill}">{s}</text>'


ARROW = {'up': '&#9650;', 'down': '&#9660;'}


def lab_disp(labs, sex):
    """Returns disp(key) -> escaped current value plus a small red arrow when outside the reference range."""
    def disp(k):
        v = (labs.get(k) or {}).get('current', '') or ''
        f = lab_flag(k, v, sex)
        return e(v) + (f'<tspan class="lab-{f}" font-size="6.5" fill="#d00000" dy="-1">{ARROW[f]}</tspan>' if f else '')
    return disp


def fish_x(cur, disp, top, left, right, bottom, name, labels):
    """An X: left value < top/bottom values > right value (CBC: WBC > Hgb/Hct < Plt; LFT: ALT > Bili/AlkP < AST)."""
    W, H, cx, cy, ax, ay = 108, 36, 54, 18, 24, 15
    g = [f'<line x1="{cx - ax}" y1="{cy - ay}" x2="{cx + ax}" y2="{cy + ay}" stroke="{LINE}"/>',
         f'<line x1="{cx - ax}" y1="{cy + ay}" x2="{cx + ax}" y2="{cy - ay}" stroke="{LINE}"/>',
         _t(cx - ax - 3, cy + 4, disp(left), 'end'), _t(cx + ax + 3, cy + 4, disp(right), 'start'),
         _t(cx, cy - 5, disp(top)), _t(cx, cy + 13, disp(bottom))]
    tip = f"{name} — " + ' · '.join(f'{l} {cur(k)}' for l, k in zip(labels, (top, left, right, bottom)))
    return f'<svg class="fish" viewBox="0 0 {W} {H}" width="{W}" height="{H}" data-name="{e(name)} fishbone"><title>{e(tip)}</title>{"".join(g)}</svg>'


def fish_cbc(cur, disp):
    """Horizontal spine with forked ends: WBC left, Platelets right, Hgb above the spine, Hct below."""
    W, H, cy, a, b, arm = 110, 30, 15, 40, 72, 10
    g = [f'<line x1="{a}" y1="{cy}" x2="{b}" y2="{cy}" stroke="{LINE}"/>']
    for x, d in ((a, -1), (b, 1)):
        g += [f'<line x1="{x}" y1="{cy}" x2="{x + d * arm}" y2="{cy - 12}" stroke="{LINE}"/>',
              f'<line x1="{x}" y1="{cy}" x2="{x + d * arm}" y2="{cy + 12}" stroke="{LINE}"/>']
    g += [_t(a - arm - 2, cy + 4, disp('wbc'), 'end'), _t(b + arm + 2, cy + 4, disp('plt'), 'start'),
          _t((a + b) / 2, cy - 3, disp('hgb')), _t((a + b) / 2, cy + 11, disp('hct'))]
    tip = f"CBC — WBC {cur('wbc')} · Hgb {cur('hgb')} · Hct {cur('hct')} · Plt {cur('plt')}"
    return f'<svg class="fish" viewBox="0 0 {W} {H}" width="{W}" height="{H}" data-name="CBC fishbone"><title>{e(tip)}</title>{"".join(g)}</svg>'


def fish_lft(cur, disp):
    return fish_x(cur, disp, 'total_bili', 'alt', 'ast', 'alk_phos', 'LFT', ('TBili', 'ALT', 'AST', 'AlkP'))


def fish_bmp(cur, disp):
    """Na | Cl | BUN over K | CO2 | Cr, with Glu after a chevron."""
    cw, rh, W, H = 23, 13, 0, 30
    x0, ymid = 1, 15
    g = []
    for i, (top, bot) in enumerate((('na', 'k'), ('cl', 'co2'), ('bun', 'creatinine'))):
        x = x0 + i * cw
        g += [_t(x + cw / 2, ymid - 3, disp(top)), _t(x + cw / 2, ymid + 11, disp(bot))]
        if i:
            g.append(f'<line x1="{x}" y1="{ymid - rh}" x2="{x}" y2="{ymid + rh}" stroke="{LINE}"/>')
    xe = x0 + 3 * cw
    g.append(f'<line x1="{x0}" y1="{ymid}" x2="{xe}" y2="{ymid}" stroke="{LINE}"/>')
    g += [f'<line x1="{xe}" y1="{ymid}" x2="{xe + 9}" y2="{ymid - rh}" stroke="{LINE}"/>',
          f'<line x1="{xe}" y1="{ymid}" x2="{xe + 9}" y2="{ymid + rh}" stroke="{LINE}"/>',
          _t(xe + 10, ymid + 4, disp('glucose'), 'start')]
    W = xe + 10 + 21
    tip = (f"BMP — Na {cur('na')} · K {cur('k')} · Cl {cur('cl')} · CO2 {cur('co2')} · BUN {cur('bun')} · "
           f"Cr {cur('creatinine')} · Glu {cur('glucose')}")
    return f'<svg class="fish" viewBox="0 0 {W} {H}" width="{W}" height="{H}" data-name="BMP fishbone"><title>{e(tip)}</title>{"".join(g)}</svg>'


def fish_coag(cur, disp):
    """Inverted Y: PT left of the stem, PTT right, INR below between the arms."""
    W, H, jx, jy = 60, 36, 30, 15
    g = [f'<line x1="{jx}" y1="2" x2="{jx}" y2="{jy}" stroke="{LINE}"/>',
         f'<line x1="{jx}" y1="{jy}" x2="{jx - 16}" y2="{H - 2}" stroke="{LINE}"/>',
         f'<line x1="{jx}" y1="{jy}" x2="{jx + 16}" y2="{H - 2}" stroke="{LINE}"/>',
         _t(jx - 3, jy - 2, disp('pt'), 'end'), _t(jx + 3, jy - 2, disp('ptt'), 'start'), _t(jx, H - 4, disp('inr'))]
    tip = f"Coags — PT {cur('pt')} · PTT {cur('ptt')} · INR {cur('inr')}"
    return f'<svg class="fish" viewBox="0 0 {W} {H}" width="{W}" height="{H}" data-name="Coags fishbone"><title>{e(tip)}</title>{"".join(g)}</svg>'


def fish_renal(cur, disp):
    """Bracket with three ticks: Ca, Mg, Phos top to bottom."""
    W, H, bx = 50, 42, 6
    ys = (8, 21, 34)
    g = [f'<line x1="{bx}" y1="{ys[0]}" x2="{bx}" y2="{ys[-1]}" stroke="{LINE}"/>']
    for y, k in zip(ys, ('ca', 'mg', 'phos')):
        g += [f'<line x1="{bx}" y1="{y}" x2="{bx + 6}" y2="{y}" stroke="{LINE}"/>', _t(bx + 9, y + 4, disp(k), 'start')]
    tip = f"Renal — Ca {cur('ca')} · Mg {cur('mg')} · Phos {cur('phos')}"
    return f'<svg class="fish" viewBox="0 0 {W} {H}" width="{W}" height="{H}" data-name="Ca/Mg/Phos fishbone"><title>{e(tip)}</title>{"".join(g)}</svg>'


def lab_arrow(f):
    return f'<span class="labarr lab-{f}">{ARROW[f]}</span>' if f else ''


def render_labs(r):
    """Today's labs as fishbones: CBC + coags, BMP + Ca/Mg/Phos, LFT X + the remaining values (TP, Alb, DBili) as a small labelled list; glucose / lactate trends beneath."""
    labs = r.get('labs') or {}
    if not labs:
        return ''
    cur = lambda k: (labs.get(k) or {}).get('current', '') or ''
    disp = lab_disp(labs, r.get('sex', ''))
    has = lambda *ks: any(cur(k) for k in ks)
    rows = [
        (fish_cbc(cur, disp) if has('wbc', 'hgb', 'hct', 'plt') else '') + (fish_coag(cur, disp) if has('pt', 'ptt', 'inr') else ''),
        (fish_bmp(cur, disp) if has('na', 'k', 'cl', 'co2', 'bun', 'creatinine', 'glucose') else '') + (fish_renal(cur, disp) if has('ca', 'mg', 'phos') else ''),
    ]
    extra = [(l, k) for l, k in (('TP', 'total_protein'), ('Alb', 'albumin'), ('DBili', 'direct_bili')) if cur(k)]
    extra_html = ('<div class="lft" data-name="Other labs">' + ''.join(f'<div><span class="kv">{e(l)}</span> <b>{e(cur(k))}</b>{lab_arrow(lab_flag(k, cur(k), r.get("sex", "")))}</div>' for l, k in extra) + '</div>') if extra else ''
    rows.append((fish_lft(cur, disp) if has('total_bili', 'alt', 'ast', 'alk_phos') else '') + extra_html)
    body = ''.join(f'<div class="fishrow">{row}</div>' for row in rows if row) + render_trends(r)
    if not body:                                 # e.g. every lab has only a prior value
        return ''
    return f'<div class="sec" data-name="Labs"><h4>Labs <span class="kv" style="font-weight:400;text-transform:none">(today)</span></h4>{body}</div>'


FREQ_RE = re.compile(r'\b((?:\d+ times )?Daily\b.*|Nightly\b.*|BID\b.*|TID\b.*|QID(?:ACHS)?\b.*|Every \d+ (?:hr|min|days?)\b.*|Once\b.*|'
                     r'Mon/Wed/Fri\b.*|Weekly\b.*|Monthly\b.*|PRN\b.*|Q\d+H?\b.*)$')


def split_dose(s):
    """'1.5 gm = 1 vial(s) IV Piggyback Every 12 hr' -> ('1.5 gm = 1 vial(s) IV Piggyback', 'Every 12 hr').
    The route stays with the dose; frequency is everything from the first frequency word on."""
    m = FREQ_RE.search(s)
    if not m or m.start() == 0:
        return s.strip(), ''
    return s[:m.start()].strip(), m.group(1).strip()


def dose_html(d):
    dose, freq = split_dose(d)
    return e(dose) + (f'<span class="dot">·</span>{e(freq)}' if freq else '')


def merge_doses(items):
    """Collapse entries with the same drug name into one line: 'magnesium sulfate 2 gm, 4 gm'.
    Returns [{drug, doses: [(dose_frequency, last_dose)], days_on, highlighted}] in first-seen order. An IV drip's
    current rate takes the last dose's place: CORES prints both as '@ …'.
    Identical dose strings collapse to one (keeping a last-dose tag if either had one). Doses are sorted by their
    leading number when every dose starts with one (25 mcg, 50 mcg, 100 mcg), else left in source order.
    days_on is kept only if every merged entry agrees; highlighted if any entry is."""
    out, by_drug = [], {}
    for it in items:
        key = it['drug'].strip().lower()
        m = by_drug.get(key)
        if m is None:
            m = by_drug[key] = {'drug': it['drug'], 'doses': [], 'days_on': it.get('days_on'), 'highlighted': False}
            out.append(m)
        elif m['days_on'] != it.get('days_on'):
            m['days_on'] = None
        dose, ld = it['dose_frequency'].strip(), it.get('last_dose') or it.get('rate') or ''
        dup = next((i for i, (d, _) in enumerate(m['doses']) if d == dose), None)
        if dup is None:
            m['doses'].append((dose, ld))
        elif ld and not m['doses'][dup][1]:
            m['doses'][dup] = (dose, ld)
        m['highlighted'] = m['highlighted'] or bool(it.get('highlighted'))
    for m in out:
        nums = [re.match(r'\s*([\d,]*\.?\d+)', d) for d, _ in m['doses']]
        if len(m['doses']) > 1 and all(nums):
            m['doses'].sort(key=lambda dl: float(re.match(r'\s*([\d,]*\.?\d+)', dl[0]).group(1).replace(',', '')))
    return out


def render_meds(r, keys, bar=False):
    """Med sections for the given keys. bar=True: side by side in a full-width row, width proportional to item
    count, each list flowing into as many 150 px columns as fit. bar=False: stacked in a column."""
    meds = r.get('meds') or {}
    secs = ''
    for key, title in [(k, t) for k, t in MED_SECTIONS if k in keys] + [(k, k.title()) for k in meds if k not in dict(MED_SECTIONS) and 'other' in keys]:
        items = meds.get(key)
        if not items:
            continue
        lis, items = '', merge_doses(items)
        for it in items:
            day = f'<span class="day">d{it["days_on"]}</span> ' if it.get('days_on') is not None else ''
            doses = ', '.join(dose_html(d) + (f' <span class="ld">@ {e(ld)}</span>' if ld else '') for d, ld in it['doses'])
            lis += (f'<li class="{"hi" if it.get("highlighted") else ""}" data-name="Med entry">{day}<span class="drug">{e(it["drug"])}</span>'
                    f'<span class="dot">·</span><span class="det">{doses}</span></li>')
        secs += f'<div class="medsec sec" style="flex:{len(items) + 2} 1 0" data-name="{e(title)}"><h4>{e(title)} <span class="kv" style="font-weight:400">({len(items)})</span></h4><ul class="meds">{lis}</ul></div>'
    if not secs:
        return '' if bar else '<p class="empty">None listed</p>'
    return f'<div class="medbar">{secs}</div>' if bar else secs


def admit_date(report_date, los):
    """Report date 'MM/DD/YY HH:MM' minus LOS days -> 'MM/DD/YY', or '' if either is missing."""
    m = re.match(r'(\d{2})/(\d{2})/(\d{2})', report_date or '')
    if not m or los is None:
        return ''
    d = datetime.date(2000 + int(m.group(3)), int(m.group(1)), int(m.group(2))) - datetime.timedelta(days=los)
    return d.strftime('%m/%d/%y')


def row_text(r, uloc=''):
    """All searchable text for a patient, lowercased."""
    parts = [r['location'], r['unit'], uloc, r.get('severity', ''), r['patient_name'], r['mrn'], r['dob'], r['code_status'], r['allergies'],
             allergy_text(r['allergies']),
             r['diet'], r.get('o2_delivery', ''), r.get('admit_diagnosis', ''), r.get('isolation', ''), r.get('tube_feeds', ''),
             r.get('restraints', ''), r.get('admit_attending', ''), r.get('admit_service', ''),
             ' '.join(x['description'] for x in (r.get('tld') or [])),
             ' '.join(r['summary']['lines']), ' '.join(r['tasks']), ' '.join(r['sit_awareness']), ' '.join(r.get('notes') or []),
             ' '.join((r.get('handoff') or {}).values()), r.get('team', '')]
    for items in (r.get('meds') or {}).values():
        parts += [f'{i["drug"]} {i["dose_frequency"]}' for i in items]
    return re.sub(r'\s+', ' ', ' '.join(parts)).lower()


def allergy_text(a):
    """The Allergies field as shown: 'No Known Medication (or Drug) Allergies' shortened to NKDA, alone or in a list
    ('NKA, No Known Medication Allergies' -> 'NKA, NKDA')."""
    nkda = re.compile(r'\s*no known (medication|drug) allergies\.?\s*', re.I)
    if not a or not nkda.search(a):
        return a
    return ', '.join('NKDA' if nkda.fullmatch(p) else p.strip() for p in a.split(','))


def split_commas(s, bare=False):
    """s split at its commas, except one inside parentheses or between digits ('(1,800 calories)'); bare=True splits
    only at a comma with no space after it."""
    out, depth, start = [], 0, 0
    for i, c in enumerate(s):
        depth += (c == '(') - (c == ')')
        if c == ',' and depth <= 0 and not (s[i - 1:i].isdigit() and s[i + 1:i + 2].isdigit()) and not (bare and s[i + 1:i + 2].isspace()):
            out.append(s[start:i])
            start = i + 1
    return out + [s[start:]]


def diet_text(d):
    """Each diet order up to its first comma, the orders joined by ' / ': 'NPO,Regular, For Level 4 Pureed…' ->
    'NPO / Regular'. CORES separates orders with a bare comma and an order's details with a comma and a space."""
    heads = [split_commas(o.strip(' ,'))[0].strip() for o in split_commas((d or '').strip(' ,'), bare=True)]
    return ' / '.join(dict.fromkeys(h for h in heads if h))


def render_name(name):
    """'DOE, JANE Q' as last name and comma on one line, first name and middle initial under it."""
    last, comma, rest = name.partition(',')
    if comma and last.strip() and rest.strip():
        inner = f'<span data-name="Last name">{e(last.strip())},</span><span data-name="First name and MI">{e(rest.strip())}</span>'
    else:
        inner = f'<span>{e(name)}</span>'
    return f'<span class="name" data-name="Patient name">{inner}</span>'


def render_row(r, report_date='', unit_color=None, uloc=''):
    s = r['summary']
    narrative = ''.join(f'<p>{e(p)}</p>' for p in s['narrative'])
    status = ''.join(f'<tr data-name="{e(k)} line"><td>{e(k)}</td><td>{e(v)}</td></tr>' for k, v in s['status'].items())
    status = f'<table class="status" data-name="Status lines">{status}</table>' if status else ''
    adm = admit_date(report_date, r['los_days'])
    dx = re.sub(r'^\s*ADMIT:\s*', '', r.get('admit_diagnosis') or '', flags=re.I)
    admit = '<div class="adm sec" data-name="Admission"><h4>Admission</h4>'
    if dx:
        admit += f'<div data-name="Admit diagnosis"><b>Dx:</b> {e(dx)}</div>'
    n = r['los_days']
    los = '(LOS unknown)' if n is None else f'(LOS {e(n)} day{"" if n == 1 else "s"})'
    admit += (f'<div><span data-name="Admit date"><b>Date:</b> {e(adm) or "—"}</span> '
              f'<span class="kv" data-name="Length of stay">{los}</span></div></div>')
    care_items = (('Allergies', allergy_text(r['allergies'])), ('Diet', diet_text(r['diet'])), ('TF', r.get('tube_feeds', '')), ('Restraints', r.get('restraints', '')))
    full = {'Diet': (r['diet'] or '').strip()}  # hovering a shortened diet shows all of it
    care = ''.join(f'<div data-name="{k}"><b>{k}</b> <span class="{k.lower()}"'
                   + (f' title="{e(full[k])}"' if full.get(k, v) != v else '') + f'>{e(v)}</span></div>' for k, v in care_items if v)
    care = f'<div class="care" data-name="Allergy / Diet block">{care}</div>' if care else ''
    iso = (f'<span class="iso" data-name="Isolation tag" title="{e(r["isolation"])}">{icon("biohazard", 18, "currentColor", stroke=2.15)}</span>'
           if r.get('isolation') else '')
    name = render_name(r['patient_name'])
    handoff = ''.join(f'<div class="sec" data-name="{e(k)}"><h4>{e(k)}</h4><p>{e(v)}</p></div>' for k, v in (r.get('handoff') or {}).items())
    notes = ''.join(f'<p>{e(n)}</p>' for n in r.get('notes') or [])
    tasks = ''.join(f'<li>{e(t.replace("[ ] ", "", 1))}</li>' for t in r['tasks'])
    plan = ''.join(f'<li>{e(re.sub(r"^- ?", "", p))}</li>' for p in r['sit_awareness'])
    age = re.sub(r'\D', '', r['age'])
    sev = r.get('severity', '') or ''
    vented = 1 if (r.get('vent') or 'vent' in (r.get('o2_delivery') or '').lower()) else 0
    raw_team = (r.get('team') or '').strip()
    data = {
        'location': r['location'], 'unit': r['unit'], 'pname': r['patient_name'], 'sev': sev.lower(),
        'sevrank': SEV_RANK.get(sev.lower(), 9), 'los': r['los_days'] or 0, 'age': age or 0, 'o2': r.get('o2_delivery', ''),
        'vent': vented, 'tasks': len(r['tasks']), 'drips': len((r.get('meds') or {}).get('infusions', [])),
        'text': row_text(r, uloc), 'uloc': uloc,
        'team': raw_team,  # the patient's team in CORES (from the capture), behind the Team chip
        'pid': r.get('mrn') or f"{r['patient_name']}|{r.get('dob', '')}",  # key for typed values and Don't print (MRN; name+DOB if none)
    }
    attrs = ' '.join(f'data-{k}="{e(v)}"' for k, v in data.items())
    io, labs = render_io(r, report_date), render_labs(r)
    duo = f'<div class="sec duo">{io}{labs}</div>' if io and labs else io + labs   # Volume and Labs side by side
    roombed = e(r['room']) + (f'-<span data-name="Bed">{e(r["bed"])}</span>' if r['bed'] else '')
    tint = f' style="--unit:{unit_color}"' if unit_color else ''
    where = f'{r["location"]} · {uloc}' if uloc else r['location']
    chip = (f'<div class="bedchip" data-name="Location block" title="{e(where)}"{tint}><span class="u" data-name="Unit">{e(r["unit"])}</span>'
            + (f'<span class="rb" data-name="Room">{roombed}</span>' if r['room'] else '') + '</div>')
    if raw_team:
        t_ey, t_sep, t_mn = raw_team.partition(' - ')
        if not t_sep:
            t_ey, t_sep, t_mn = raw_team.partition(' / ')
        t_ey, t_mn = (t_ey.strip(), t_mn.replace(' - ', ' · ').strip()) if t_sep else ('Team', raw_team)
        tchip = f'<div class="teamchip auto" data-name="Team chip"><span class="tc-face"><span class="tc-ey">{e(t_ey)}</span><span class="tc-val">{e(t_mn)}</span></span></div>'
    else:
        tchip = '<div class="teamchip empty" data-name="Team chip"><span class="tc-face"><span class="tc-add">+ Team</span></span></div>'
    tags = sev_chip(sev)
    flags = f'<span class="ptflags">{tags}{iso}</span>' if (tags or iso) else ''
    return f'''
<tbody class="blk" {attrs} data-name="Patient block">
<tr class="main">
 <td class="pt snapcell" data-name="Snapshot column"><div class="snap" data-name="Snapshot flow"><div class="pthead"><div class="ptchips">{tchip}{chip}{flags}</div>{name}</div>
   <div class="pid"><span data-name="MRN"><b>MRN</b> {e(r["mrn"])}</span><span data-name="Date of birth"><b>DOB</b> {e(r["dob"])} <span class="kv">(<span data-name="Age">{e(r["age"])}</span> <span data-name="Sex">{e(r["sex"])}</span>)</span></span></div>
   <span class="pid" data-name="Code status"><b>Code</b> {e(r["code_status"]) or "—"}</span>
   <div class="ufields" data-name="Custom fields"></div>{care}
   {admit}<div class="sec" data-name="Patient summary"><h4>Patient Summary</h4>{narrative or '<p class="empty">No summary</p>'}</div>{status}{('<div class="sec"><h4>Notes</h4>' + notes + '</div>') if notes else ''}
   <div class="sec" data-name="Tasks"><h4>Tasks</h4>{('<ul class="tasks">' + tasks + '</ul>') if tasks else '<p class="empty">None</p>'}</div>
   <div class="sec" data-name="Situational Awareness"><h4>Situational Awareness</h4>{('<ul>' + plan + '</ul>') if plan else '<p class="empty">None</p>'}</div>{handoff}</div></td>
 <td data-name="Vitals column">{render_vitals(r)}{render_ventilation(r)}{duo}{render_tld(r)}</td>
 <td data-name="Meds column">{render_meds(r, ('infusions', 'antibiotics', 'scheduled', 'prn', 'other'))}</td>
 <td class="notes" data-name="Notes column"><textarea class="notein" rows="3" placeholder="Type or handwrite" aria-label="Notes" data-name="Typed notes"></textarea><div class="notetxt"></div></td>
</tr>
</tbody>'''


def render_building_legend(units, locs, colors):
    """HTML inside #bldg-legend mapping the report's units to their buildings from unit_locations.json, and the sorted
    list of building names present on this report."""
    by_bldg, unlisted = {}, []
    for u in units:
        loc, ok = locs.get(u.strip().upper(), ('', True))
        if loc:
            by_bldg.setdefault(loc, []).append((u, ok))
        else:
            unlisted.append(u)
    if not by_bldg:
        return '', []
    bldgs = sorted(by_bldg)
    groups = []
    for b in bldgs:
        chips = ''.join(
            f'<span class="bl-u" data-unit="{e(u)}" data-name="Building legend unit"'
            + (f' style="--unit:{colors[u]}"' if colors.get(u) else '')
            + (' title="Not confirmed yet: correct it in unit_locations.json"' if not ok else f' title="Filter to {e(u)}"')
            + f'>{e(u)}{" ?" if not ok else ""}</span>'
            for u, ok in by_bldg[b]
        )
        groups.append(f'<span class="bl-g" data-name="Building legend group"><span class="bl-b" data-bldg="{e(b)}" title="Filter to {e(b)}">{e(b)}</span>{chips}</span>')
    if unlisted:
        uchips = ''.join(
            f'<span class="bl-u" data-unit="{e(u)}" data-name="Building legend unit"'
            + (f' style="--unit:{colors[u]}"' if colors.get(u) else '')
            + f' title="No building in unit_locations.json · click to filter to {e(u)}">{e(u)}</span>'
            for u in unlisted
        )
        groups.append(f'<span class="bl-g" data-name="Building legend group"><span class="bl-b bl-un" data-bldg=" " title="Units not listed in unit_locations.json">Unlisted</span>{uchips}</span>')
    return '<span class="bl-t">Buildings</span>' + ''.join(groups), bldgs + ([' '] if unlisted else [])


def sections_menu():
    out = ''
    for group, names in SECTIONS:
        items = ''.join(f'<label class="{"sub" if n in CHILDREN else ""}"><input type="checkbox" data-sec="{e(n)}" checked> '
                        f'{e(n.replace(" column", "").replace(" row", ""))}</label>' for n in names)
        out += f'<div class="grp"><div class="grp-t">{e(group)}</div>{items}</div>'
    return out


def script_json(v):
    """JSON safe to put inside <script>: a unit named '</script>…' cannot end the script early."""
    return json.dumps(v).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')


def options(values):
    return ''.join(f'<option value="{e(v)}">{e(v)}</option>' for v in values)


def render(data, orientation='landscape', bw=False, paper=DEFAULT_PAPER, unit_locations=None):
    """The Daily Report page. paper ('letter' or 'legal') and orientation are what it prints on until the control deck's
    Paper switches are changed; bw=True starts it in black and white until the B&W box is changed.
    unit_locations is {UNIT: (location, verified)}; by default it is read from unit_locations.json."""
    orient = 'portrait' if orientation == 'portrait' else 'landscape'
    paper = paper if paper in PAPERS else DEFAULT_PAPER
    locs = load_unit_locations() if unit_locations is None else unit_locations
    h = data.get('header', {})
    team = ' / '.join(x for x in (h.get('service', ''), h.get('team', '')) if x)  # the Medicine report has a team only
    recs = data['records']
    gen = datetime.datetime.now().strftime('%m/%d/%y %H:%M')
    units = sorted({r['unit'] for r in recs if r['unit']})
    sevs = sorted({r.get('severity', '') for r in recs if r.get('severity')}, key=lambda s: SEV_RANK.get(s.lower(), 9))
    o2s = sorted({r.get('o2_delivery', '') for r in recs if r.get('o2_delivery')})
    colors = unit_colors(units)
    rows = ''.join(render_row(r, h.get('report_date', ''), colors.get(r['unit']), unit_location(locs, r['unit'])) for r in recs)
    unit_opts = ''.join(f'<option value="{e(u)}">{e(u)}' + (f' · {e(unit_location(locs, u))}' if unit_location(locs, u) else '')
                        + '</option>' for u in units)
    bldg_html, bldg_list = render_building_legend(units, locs, colors)
    bldg_opts = ''.join(f'<option value="{e(b)}">{"Unlisted" if b == " " else e(b)}</option>' for b in bldg_list)
    bldg_filter = f'<label id="f-bldg-l">Building <select id="f-bldg"><option value="">All</option>{bldg_opts}</select></label>' if bldg_list else ''
    bldg_dis = '' if bldg_html else ' disabled title="No unit buildings configured in unit_locations.json"'
    rid = hashlib.sha1(f'{data.get("source", "")}|{h.get("report_date", "")}'.encode()).hexdigest()[:12]  # keys its blank blocks
    body_cls = ' '.join(x for x in ('bw' if bw else '', 'portrait' if orient == 'portrait' else '') if x)
    return f'''<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">{renderer_meta(orient, bw, paper)}<title>ICU Daily Report {e(team)} — {e(h.get("report_date", ""))}</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><style>{CSS}</style>
<style id="pagesz">@page{{size:{paper} {orient};margin:.3in}}</style></head>
<body{f' class="{body_cls}"' if body_cls else ''}><div class="page">
<svg width="0" height="0" style="position:absolute" aria-hidden="true"><defs><pattern id="bw-hatch" width="3" height="3" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="3" height="3" fill="#fff"/><line x1="0" y1="0" x2="0" y2="3" stroke="#444" stroke-width="1.1"/></pattern></defs></svg>
<div class="rpt-head" data-name="Report header"><div><div class="eyebrow">UAB Medicine &middot; CORES Daily Report</div><h1 data-name="Source report format">{e(h.get("report_format", "ICU Daily Report"))} &nbsp;<span class="team" data-name="Current service / team">{e(team)}</span></h1>
<div class="conf">CONFIDENTIAL — contains PHI. Handle and dispose of properly.</div></div>
<div class="meta">CORES data as of <b data-name="Report date">{e(h.get("report_date", ""))}</b> for <span data-name="Printed by">{e(h.get("printed_by", ""))}</span><br>{len(recs)} patients · rendered {gen}</div></div>
<div class="toolbar" data-name="Toolbar">
 <div class="cband" data-name="Filter &amp; Sort controls">
  <span class="ctag">Filter &amp; Sort</span>
  <div class="cflow">
   <input type="search" id="q" placeholder="Search name, MRN, drug, dx…">
   <label>Unit <select id="f-unit"><option value="">All</option>{unit_opts}</select></label>
   {bldg_filter}
   <label id="f-team-l">Team <select id="f-team"><option value="">All</option></select></label>
   <label>Severity <select id="f-sev"><option value="">All</option>{''.join(f'<option value="{e(s.lower())}">{e(s)}</option>' for s in sevs)}</select></label>
   <label>O2 <select id="f-o2"><option value="">All</option>{options(o2s)}</select></label>
   <label class="chk"><input type="checkbox" id="f-tasks"> Open tasks</label>
   <div class="cpush">
    <label>Sort <select id="sort"><option value="location">Location</option><option value="pname">Name</option><option value="sevrank">Severity</option><option value="los">LOS</option><option value="age">Age</option><option value="tasks">Open tasks</option><option value="drips">Drips</option></select></label>
    <button id="reset" type="button" title="Clear search and active filters">Reset</button>
   </div>
  </div>
 </div>
 <div class="cband" data-name="View &amp; Content controls">
  <span class="ctag">View &amp; Content</span>
  <div class="cflow">
   <label title="A saved view: column widths, paper, B&amp;W, sections, legend and rail settings, restored in one click">Profile <select id="prof"><option value="">(unsaved)</option></select></label>
   <button id="prof-save" type="button" title="Save the current view into the selected profile">Save</button>
   <details class="secmenu" id="profmenu"><summary title="More profile actions">&#8943;</summary><div class="pmenu">
    <button id="prof-saveas" type="button">Save as new profile…</button><button id="prof-revert" type="button">Undo changes since saved</button><button id="prof-rename" type="button">Rename…</button><button id="prof-del" type="button">Delete profile</button>
    <button id="prof-export" type="button">Export profiles to a file…</button><button id="prof-import" type="button">Import profiles from a file…</button><input type="file" id="prof-file" accept=".json,application/json" hidden>
    <div class="note">Profiles are kept in this browser only. Export them to carry them to another computer or browser.</div></div></details>
   <span class="csep" aria-hidden="true"></span>
   <details class="secmenu" id="secmenu"><summary id="sec-sum" title="Choose which sections and columns are shown">Sections &#9662;</summary><div class="menu">{sections_menu()}<div class="menu-foot"><button id="sec-all" type="button">Show all</button></div></div></details>
   <details class="secmenu fieldmenu" id="fieldmenu"><summary title="Add extra per-patient fields (Dispo, …) in the Snapshot, kept in this browser">Fields &#9662;</summary><div class="menu" data-name="Fields menu"><div class="grp-t">Extra Snapshot fields</div><div class="fhint">Team has its own chip left of the location chip (hide it in Sections).</div><div id="f-list"></div><div class="menu-foot"><input id="f-new" placeholder="New field, e.g. Dispo" maxlength="40"> <button id="f-add" type="button">Add</button></div><div class="menu-foot"><button id="f-forget" type="button" title="Erase every field value (including typed Team overrides) and typed note this browser holds">Forget typed data</button></div></div></details>
   <button id="rail-toggle" class="tbtn" type="button" title="Show or collapse the floating Team Status dashboard rail">Status rail</button>
   <button id="bldg-toggle" class="tbtn" type="button"{bldg_dis or ' title="Show or hide the unit-to-building legend bar above the table (printed when shown)"'}>Building legend</button>
   <span class="csep" aria-hidden="true"></span>
   <button id="add-blank" type="button" title="Add an empty patient block at the end, to fill in by hand">+ Blank patient</button>
   <div class="cpush"><label class="chk" title="Hover to see an element's glossary name, click to copy it"><input type="checkbox" id="inspect"> Inspect</label></div>
  </div>
 </div>
 <div class="cband" data-name="Page &amp; Print controls">
  <span class="ctag">Page &amp; Print</span>
  <div class="cflow">
   <label title="Paper size and orientation for printing; column widths are kept separately for each">Paper <select id="paper">{''.join(f'<option value="{p}"{" selected" if p == paper else ""}>{p.title()}</option>' for p in PAPERS)}</select>
    <select id="orient" aria-label="Orientation">{''.join(f'<option value="{o}"{" selected" if o == orient else ""}>{o.title()}</option>' for o in ('landscape', 'portrait'))}</select></label>
   <label class="chk" title="Black and white, for a black-and-white printer: grays, hatching, bold and underlining in place of color"><input type="checkbox" id="bw"> B&amp;W</label>
   <label title="Print a compact patient-count summary strip above the table">Print summary <select id="brk-by"><option value="">Off</option></select></label>
   <span class="csep" aria-hidden="true"></span>
   <button id="optimize" type="button" title="Choose the column widths that fit the shown patients on the fewest printed pages">Optimize widths</button>
   <label title="The narrowest Optimize widths may make the Notes column (for handwriting), in inches on paper; any width the other columns do not need goes to Notes">Notes &ge; <input type="number" id="notes-min" min="0" max="6" step="0.1" value="0.75"> in</label>
   <button id="cols" type="button" title="Restore the default column widths">Reset columns</button>
   <span class="optmsg" id="opt-msg"></span>
   <div class="cpush">
    <button id="unhide" type="button" title="Restore every patient left out with Don't print" hidden>Print all</button>
    <label class="chk" title="Show the report at paper width, as it will print"><input type="checkbox" id="preview"> Print preview</label>
    <button id="print" type="button">Print</button>
   </div>
  </div>
 </div>
</div>
<div id="insp-tip"></div><div id="insp-toast"></div>
<div class="bleg" id="bldg-legend" data-name="Building legend" hidden>{bldg_html}</div>
<div class="brk" id="brk" data-name="Breakdown" hidden></div>
<table class="rpt" id="rpt" data-name="Report table" data-day="{e(h.get("report_date", "")[:8])}" data-report="{rid}">
<colgroup>{''.join(f'<col style="width:{w}">' for w in default_widths(paper, orient))}</colgroup>
<thead data-name="Column headers"><tr>
 <th data-key="location" data-name="Snapshot header">Snapshot<span class="dir"></span></th>
 <th data-key="o2" data-name="Vitals header">Data<span class="dir"></span></th>
 <th data-key="drips" data-name="Meds header">Meds<span class="dir"></span></th>
 <th data-name="Notes header" style="cursor:default">Notes</th>
</tr></thead>
{rows}
</table>
<div class="foot" id="rpt-foot" data-name="Report footer"><span class="count noprint" id="count" data-name="Patient count"></span><span class="foot-src">Generated from {e(data.get("source", ""))} &middot; {len(recs)} patients</span></div>
</div>
<aside class="srail noprint" id="status-rail" data-name="Team status rail" hidden>
 <div class="srail-hd"><span class="sr-t" id="sr-title">Team Status</span><button type="button" class="sr-x" id="rail-close" title="Collapse status rail">&#10095;</button></div>
 <div class="srail-tabs" role="tablist"><button type="button" data-rmode="team" class="on">Teams</button><button type="button" data-rmode="unit">Units</button><button type="button" data-rmode="loc" id="rtab-loc">Buildings</button></div>
 <div class="srail-kpi" id="sr-kpi"></div>
 <div class="srail-list" id="sr-list"></div>
 <div class="srail-ft"><label title="Print a compact summary strip above the table">Print strip <select id="rail-brk"><option value="">Off</option></select></label><button type="button" class="sr-clr" id="sr-clear" hidden>All</button></div>
</aside>
<button type="button" class="rail-tab noprint" id="rail-tab" title="Open status rail" hidden>&#10094; Status <span class="rt-ct" id="rt-ct"></span></button>
<script>{JS.replace('__COLPARTS__', json.dumps(COLPARTS)).replace('__UNITCOLORS__', script_json(colors)).replace('__PAPERS__', json.dumps(PAPERS)).replace('__DATAMIN__', str(DATA_MIN_PX)).replace('__DEFW__', json.dumps({f'{p} {o}': default_widths(p, o) for p in PAPERS for o in ('landscape', 'portrait')}))}</script>
</body></html>'''


def main(argv):
    args = [a for a in argv if not a.startswith('--')]
    if not args:
        sys.exit(__doc__)
    src = args[0]
    if src.lower().endswith('.json'):
        data = json.load(open(src, encoding='utf-8'))
    else:
        from cores_parse import parse_file
        data = parse_file(src)
    out = args[1] if len(args) > 1 else re.sub(r'\.(html?|json)$', '', src) + ' - Daily Report.html'
    with open(out, 'w', encoding='utf-8') as fh:
        fh.write(render(data, 'portrait' if '--portrait' in argv else 'landscape', '--bw' in argv,
                        'letter' if '--letter' in argv else 'legal' if '--legal' in argv else DEFAULT_PAPER))
    print(f'{len(data["records"])} patients -> {out}')


if __name__ == '__main__':
    main(sys.argv[1:])

"""Severity by unit: three small-multiple dot panels (Unstable, Watcher, Stable), one row per unit, the count of
patients as the dot's position. Drawn with the figure helper, the capture as its data source."""
import math
import re

import parts as pt
import _daily as d

fg = pt.fg


def axis(top: int) -> tuple[int, int]:
    """(high end, tick step) of a count axis that holds `top`, in whole numbers."""
    step = 1 if top <= 6 else math.ceil(top / 5)
    return max(step, math.ceil(max(top, 1) / step) * step), step


def headline(counts: dict) -> str:
    most = max(c["Unstable"] for c in counts.values())
    if not most:
        return "No unit has an Unstable patient"
    top = [u for u, c in counts.items() if c["Unstable"] == most]
    who = top[0] if len(top) == 1 else ", ".join(top[:-1]) + " and " + top[-1]
    each = "" if len(top) == 1 else " each"
    return f"{who}{each} {'has' if len(top) == 1 else 'have'} the most Unstable patients ({most})"


def draw():
    path, _, records = d.load()
    pt.attrs()      # the figure records the capture itself; drop the helper's pending record
    counts = d.by_unit(records)
    names = list(counts)
    hi, step = axis(max(c[s] for c in counts.values() for s in d.SEVERITIES))
    row_h, top_pad, bottom_pad, left = 26, 34, 44, 110
    height = top_pad + row_h * len(names) + bottom_pad
    chart = fg.Chart(720, height, "Patients per unit at each severity: Unstable, Watcher and Stable panels")
    panels = chart.small_multiples(d.SEVERITIES, x=fg.Linear(0, hi), y=fg.Rows(names),
                                   area=(left, top_pad, 700, top_pad + row_h * len(names)), gap=30,
                                   xlabel="patients")
    for i, (sev, p) in enumerate(zip(d.SEVERITIES, panels)):
        p.title(sev).grid_x(range(0, hi + 1, step), title=(i == len(panels) - 1))
        if i == 0:
            p.row_labels()
        for u in names:
            n = counts[u][sev]
            p.mark(sev, n, u, series=i + 1, tip=f"{u}: {n} {sev}")
    report = pt.report() or (pt.repo() / "daily-report.html")
    fig = fg.Figure("fig-severity-by-unit", "Severity by unit", title=headline(counts),
                    caption=f"Patients per unit at each severity in {path}; one row per unit, the same scale "
                            "in every panel. Counts, not rates.",
                    source_note="counted from the capture", report=report, data=pt.repo() / path)
    pt.emit(explicit_ends(fig.html(chart, head=["Unit", *d.SEVERITIES],
                                   rows=[[u, *[counts[u][s] for s in d.SEVERITIES]] for u in names])))


SVG_EMPTY = re.compile(r"<(line|circle|rect|polyline|polygon|path|ellipse)(\s[^<>]*?)?\s*/>")


def explicit_ends(html: str) -> str:
    """The figure helper closes empty SVG shapes as <line .../>, which is right inside <svg>, but the engine's part
    check refuses any self-closing tag that is not an HTML void tag. Writing <line ...></line> means the same in SVG
    and passes the check; drop this when the engine allows self-closing tags inside <svg>."""
    return SVG_EMPTY.sub(lambda m: f"<{m.group(1)}{m.group(2) or ''}></{m.group(1)}>", html)


def main():
    try:
        draw()
    except fg.FigureError as e:
        raise pt.PartError(f"the figure could not be drawn: {e}") from None


pt.run(main)

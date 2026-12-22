"""Tests for the Daily Report's layout and controls (cores_report.py):
- Team field as a prominent color-coded chip to the right of the Location block per row
- Team status dashboard as a collapsible floating rail (Teams / Units / Buildings + click-to-filter)
- Categorized header control deck (Filter & Sort, View & Content, Page & Print)
- Building legend as a separate optionally visible legend bar above the table, not a per-row field
"""
import json
import random
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cores_report  # noqa: E402
import make_synthetic  # noqa: E402


def sample_report(n=6, seed=7):
    rng = random.Random(seed)
    records = [make_synthetic.patient(i, rng) for i in range(n)]
    teams = ['Pulmonary - Consult', 'Pulmonary IP - IP']
    for i, r in enumerate(records[:-1]):
        r['team'] = teams[i % 2]
    return {
        'header': {
            'report_format': 'SYNTHETIC test report (no real patients)',
            'service': '',
            'team': ', '.join(teams),
            'teams': teams,
            'report_date': '09/15/26 06:30',
            'printed_by': 'Test User',
            'printed_by_id': 'test',
        },
        'source': 'synthetic.json',
        'records': records,
    }


def find_browser():
    for p in (
        '/usr/bin/google-chrome',
        '/usr/bin/microsoft-edge',
        r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe',
        r'C:\Program Files\Microsoft\Edge\Application\msedge.exe',
        r'C:\Program Files\Google\Chrome\Application\chrome.exe',
    ):
        if Path(p).exists():
            return p
    return shutil.which('google-chrome') or shutil.which('msedge')


BROWSER = find_browser()
NODE = shutil.which('node')


class ReportMarkupTests(unittest.TestCase):
    def test_chip_line_orders_team_location_severity_and_isolation(self):
        data = sample_report(5)
        # Ensure patient 0 has team, severity, and isolation all populated
        data['records'][0]['severity'] = 'Watcher'
        data['records'][0]['isolation'] = 'Contact Precautions'
        html = cores_report.render(data)
        self.assertEqual(html.count('data-name="Patient block"'), 5)
        self.assertEqual(html.count('data-name="Team chip"'), 5)
        chips = re.findall(r'<div class="ptchips">(.*?)</div><span class="name"', html)
        self.assertEqual(len(chips), 5)
        for c in chips:
            self.assertLess(c.index('data-name="Team chip"'), c.index('data-name="Location block"'))
        # Patient 0 has Team chip -> Location block -> Severity chip -> Isolation tag on the chip line
        c0 = chips[0]
        self.assertLess(c0.index('data-name="Team chip"'), c0.index('data-name="Location block"'))
        self.assertLess(c0.index('data-name="Location block"'), c0.index('data-name="Severity chip"'))
        self.assertLess(c0.index('data-name="Severity chip"'), c0.index('data-name="Isolation tag"'))
        self.assertNotIn('class="pttags"', html)
        self.assertNotIn('class="nameiso"', html)
        # Service - Team splits into eyebrow + main label; unassigned row gets empty + Team chip
        self.assertIn('<span class="tc-ey">Pulmonary</span><span class="tc-val">Consult</span>', html)
        self.assertIn('class="teamchip empty" data-name="Team chip"', html)
        self.assertIn('Team chip', dict(cores_report.SECTIONS)['Snapshot'])

    def test_building_is_optional_legend_not_per_row_field(self):
        locs = {'MICU': ('West Pavilion', True), 'MCCU': ('West Pavilion', True), 'CCU': ('North Pavilion', False)}
        html = cores_report.render(sample_report(6), unit_locations=locs)
        self.assertNotIn('data-name="Building"', html)
        self.assertNotIn('Building', dict(cores_report.SECTIONS)['Snapshot'])
        self.assertIn('id="bldg-legend" data-name="Building legend" hidden', html)
        self.assertIn('data-bldg="West Pavilion"', html)
        self.assertIn('CCU ?</span>', html)  # unverified location marked with ?
        self.assertIn('Unlisted</span>', html)
        # With no unit locations configured, the Building legend toggle is disabled
        empty_html = cores_report.render(sample_report(3), unit_locations={})
        self.assertIn('id="bldg-toggle" class="tbtn" type="button" disabled', empty_html)

    def test_header_control_deck_is_categorized_into_three_bands(self):
        html = cores_report.render(sample_report(4))
        for band in ('Filter &amp; Sort controls', 'View &amp; Content controls', 'Page &amp; Print controls'):
            self.assertIn(f'data-name="{band}"', html)
        for cid in ('q', 'f-unit', 'f-bldg', 'f-team', 'f-sev', 'f-o2', 'f-tasks', 'sort', 'reset',
                    'prof', 'prof-save', 'secmenu', 'fieldmenu', 'rail-toggle', 'bldg-toggle', 'add-blank', 'inspect',
                    'paper', 'orient', 'bw', 'brk-by', 'optimize', 'notes-min', 'cols', 'unhide', 'preview', 'print'):
            self.assertIn(f'id="{cid}"', html, cid)
        # Showing X of Y patients (#count) lives in the Report footer, not inside the Toolbar
        toolbar_html = html.split('<div class="toolbar"', 1)[1].split('<div id="insp-tip">', 1)[0]
        foot_html = html.split('<div class="foot" id="rpt-foot"', 1)[1].split('</div>', 1)[0]
        self.assertNotIn('id="count"', toolbar_html)
        self.assertIn('id="count"', foot_html)

    def test_floating_status_rail_markup_is_present_and_noprint(self):
        html = cores_report.render(sample_report(4))
        self.assertIn('<aside class="srail noprint" id="status-rail" data-name="Team status rail"', html)
        self.assertIn('id="rail-tab"', html)
        for mode in ('team', 'unit', 'loc'):
            self.assertIn(f'data-rmode="{mode}"', html)


@unittest.skipUnless(BROWSER and NODE, 'needs Node and Chrome/Edge for headless DOM verification')
class ReportBrowserTests(unittest.TestCase):
    def test_interactive_rail_legend_and_team_chip_editing_in_browser(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        tdir = Path(tmp.name)
        report_file = tdir / 'report.html'
        report_file.write_text(cores_report.render(sample_report(6)), encoding='utf-8')
        driver = tdir / 'drive.mjs'
        driver.write_text(f"""
import {{ spawn }} from 'node:child_process';
import {{ mkdtempSync, readFileSync, rmSync }} from 'node:fs';
import {{ tmpdir }} from 'node:os';
import {{ join }} from 'node:path';
import {{ pathToFileURL }} from 'node:url';

const profile = mkdtempSync(join(tmpdir(), 'cores-rpt-test-'));
const sleep = ms => new Promise(r => setTimeout(r, ms));
const proc = spawn({json.dumps(BROWSER)}, [
  '--headless=new', '--disable-gpu', '--no-sandbox', '--no-first-run', '--no-default-browser-check',
  '--remote-debugging-port=0', '--user-data-dir=' + profile, 'about:blank'
], {{ stdio: 'ignore' }});

let ws = null, seq = 0;
const waiting = new Map(), errs = [];
const send = (method, params = {{}}, sessionId) => new Promise((res, rej) => {{
  const id = ++seq; waiting.set(id, {{ res, rej }});
  ws.send(JSON.stringify({{ id, method, params, sessionId }}));
}});

try {{
  let wsUrl = '';
  for (let i = 0; i < 100 && !wsUrl; i++) {{
    await sleep(100);
    try {{
      const [p, path] = readFileSync(join(profile, 'DevToolsActivePort'), 'utf8').trim().split('\\n');
      if (p && path) wsUrl = 'ws://127.0.0.1:' + p + path;
    }} catch (e) {{}}
  }}
  if (!wsUrl) throw new Error('no DevTools port');
  ws = new WebSocket(wsUrl);
  await new Promise((res, rej) => {{ ws.onopen = res; ws.onerror = rej; }});
  ws.onmessage = ev => {{
    const m = JSON.parse(ev.data);
    if (m.method === 'Runtime.exceptionThrown') errs.push(m.params.exceptionDetails.text || 'exception');
    if (m.id && waiting.has(m.id)) {{
      const w = waiting.get(m.id); waiting.delete(m.id);
      m.error ? w.rej(new Error(m.error.message)) : w.res(m.result);
    }}
  }};
  const {{ targetId }} = await send('Target.createTarget', {{ url: pathToFileURL({json.dumps(str(report_file))}).href }});
  const {{ sessionId }} = await send('Target.attachToTarget', {{ targetId, flatten: true }});
  await send('Runtime.enable', {{}}, sessionId);
  await send('Emulation.setDeviceMetricsOverride', {{ width: 1600, height: 700, deviceScaleFactor: 1, mobile: false }}, sessionId);
  await sleep(400);
  const r = await send('Runtime.evaluate', {{
    returnByValue: true,
    expression: `(() => {{
      // 0a. Landscape Filter & Sort band keeps search through Reset on one single line
      const qR = document.getElementById('q').getBoundingClientRect();
      const rstR = document.getElementById('reset').getBoundingClientRect();
      const singleLineFilter = Math.abs((qR.top + qR.height / 2) - (rstR.top + rstR.height / 2)) < 4;
      // 0b. Frozen screen footer stays pinned to viewport bottom before and after scrolling, holding #count
      const foot = document.getElementById('rpt-foot'), cnt = document.getElementById('count');
      const vw = document.documentElement.clientWidth, vh = document.documentElement.clientHeight;
      const footFixed0 = getComputedStyle(foot).position === 'fixed'
        && Math.abs(foot.getBoundingClientRect().bottom - vh) <= 1
        && foot.contains(cnt) && cnt.textContent.startsWith('Showing 6 of 6 patients');
      window.scrollTo(0, 450);
      const footFixedScrolled = window.scrollY > 100
        && Math.abs(foot.getBoundingClientRect().bottom - vh) <= 1
        && Math.abs(foot.getBoundingClientRect().left) <= 1
        && Math.abs(foot.getBoundingClientRect().right - vw) <= 1;
      window.scrollTo(0, 0);
      // 0c. Switching to Portrait wraps Filter & Sort cleanly with zero overlapping or overflowing controls
      const orientSel = document.getElementById('orient');
      orientSel.value = 'portrait';
      orientSel.dispatchEvent(new Event('change', {{ bubbles: true }}));
      const tbRect = document.querySelector('.toolbar').getBoundingClientRect();
      const items = [...document.querySelectorAll('.toolbar .cband:first-child .cflow > input, .toolbar .cband:first-child .cflow > label, .toolbar .cband:first-child .cpush > *')]
        .filter(el => getComputedStyle(el).display !== 'none');
      const rects = items.map(el => el.getBoundingClientRect());
      let portraitNoOverlap = rects.every(b => b.width > 20 && b.right <= tbRect.right + 1 && b.left >= tbRect.left - 1);
      for (let i = 0; i < rects.length; i++) {{
        const sel = items[i].querySelector && items[i].querySelector('select');
        if (sel && sel.getBoundingClientRect().right > rects[i].right + 1) portraitNoOverlap = false;
        for (let j = i + 1; j < rects.length; j++) {{
          if (Math.abs(rects[i].top - rects[j].top) < 8) {{
            if (!(rects[i].right <= rects[j].left + 1 || rects[j].right <= rects[i].left + 1)) portraitNoOverlap = false;
          }}
        }}
      }}
      orientSel.value = 'landscape';
      orientSel.dispatchEvent(new Event('change', {{ bubbles: true }}));
      // 1. Rail open by default, click first team card to filter, sibling cards remain visible
      const initialCards = document.querySelectorAll('#sr-list .rcard').length;
      document.querySelector('#sr-list .rcard').click();
      const filteredShown = document.querySelectorAll('tbody.blk:not(.hide)').length;
      const cardsAfterClick = document.querySelectorAll('#sr-list .rcard').length;
      const countFilteredCls = cnt.classList.contains('filtered');
      document.getElementById('sr-clear').click();
      const restoredShown = document.querySelectorAll('tbody.blk:not(.hide)').length;
      // 2. Collapse and re-open floating rail
      document.getElementById('rail-close').click();
      const collapsedOk = document.getElementById('status-rail').hidden && !document.getElementById('rail-tab').hidden;
      document.getElementById('rail-tab').click();
      const reopenedOk = !document.getElementById('status-rail').hidden;
      // 3. Toggle Building legend and click a building to filter
      document.getElementById('bldg-toggle').click();
      const legendShown = !document.getElementById('bldg-legend').hidden;
      document.querySelector('#bldg-legend [data-bldg="West Pavilion"]').click();
      const bldgFiltered = document.getElementById('f-bldg').value === 'West Pavilion';
      document.getElementById('reset').click();
      // 4. Inline edit Team chip and press Enter to jump to next patient's Team chip
      const rows = [...document.querySelectorAll('tbody.blk:not(.hide)')];
      const tc0 = rows[0].querySelector('.snap .teamchip');
      tc0.click();
      const inp0 = tc0.querySelector('.tcin');
      inp0.value = 'ICU - Blue';
      inp0.dispatchEvent(new Event('input', {{ bubbles: true }}));
      inp0.dispatchEvent(new KeyboardEvent('keydown', {{ key: 'Enter', bubbles: true }}));
      const nextEditing = rows[1].querySelector('.snap .teamchip').classList.contains('editing');
      rows[1].querySelector('.snap .teamchip .tcin').blur();
      const updatedChip = rows[0].querySelector('.snap .teamchip .tc-face').textContent;
      // 5. Team chip, Location chip, and Isolation chip share matching height and uniform 2px border strokes
      const rowIso = rows.find(x => x.querySelector('.snap .iso'));
      const tcEl = rowIso.querySelector('.snap .teamchip'), bcEl = rowIso.querySelector('.snap .bedchip'), isoEl = rowIso.querySelector('.snap .iso');
      const tcH = tcEl.getBoundingClientRect().height, bcH = bcEl.getBoundingClientRect().height, isoH = isoEl.getBoundingClientRect().height;
      const tcS = getComputedStyle(tcEl), bcS = getComputedStyle(bcEl), isoS = getComputedStyle(isoEl);
      const matchedChips = Math.abs(tcH - bcH) <= 1 && Math.abs(isoH - bcH) <= 1 && isoH >= 26
        && tcS.borderTopWidth === '2px' && tcS.borderLeftWidth === '2px'
        && bcS.borderTopWidth === '2px' && isoS.borderTopWidth === '2px';
      return {{ singleLineFilter, footFixed0, footFixedScrolled, portraitNoOverlap, countFilteredCls, matchedChips, initialCards, filteredShown, cardsAfterClick, restoredShown, collapsedOk, reopenedOk, legendShown, bldgFiltered, nextEditing, updatedChip }};
    }})()`
  }}, sessionId);
  if (errs.length) throw new Error('Page errors: ' + errs.join('; '));
  console.log(JSON.stringify(r.result.value));
}} finally {{
  try {{ if (ws && ws.readyState === 1) await send('Browser.close'); }} catch (e) {{}}
  await sleep(200);
  try {{ proc.kill(); }} catch (e) {{}}
  try {{ rmSync(profile, {{ recursive: true, force: true }}); }} catch (e) {{}}
}}
""", encoding='utf-8')
        proc = subprocess.run([NODE, str(driver)], capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr or proc.stdout)
        res = json.loads(proc.stdout.strip())
        self.assertTrue(res['singleLineFilter'])
        self.assertTrue(res['footFixed0'])
        self.assertTrue(res['footFixedScrolled'])
        self.assertTrue(res['portraitNoOverlap'])
        self.assertTrue(res['countFilteredCls'])
        self.assertTrue(res['matchedChips'])
        self.assertEqual(res['initialCards'], 3)
        self.assertEqual(res['cardsAfterClick'], 3)
        self.assertLess(res['filteredShown'], res['restoredShown'])
        self.assertEqual(res['restoredShown'], 6)
        self.assertTrue(res['collapsedOk'])
        self.assertTrue(res['reopenedOk'])
        self.assertTrue(res['legendShown'])
        self.assertTrue(res['bldgFiltered'])
        self.assertTrue(res['nextEditing'])
        self.assertEqual(res['updatedChip'], 'ICUBlue')


if __name__ == '__main__':
    unittest.main()

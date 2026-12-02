# CORES Daily Report

Turns a UAB CORES ("Core Work Mgr") ICU handoff report into a clean, filterable, printable **Daily Report** with one
command: `cores generate`.

> The captures, the JSON files and the Daily Reports contain PHI. Everything here runs on your own computer and
> nothing is sent anywhere. Keep `reports\` and Downloads tidy with `cores clean`. (The one file that does leave the
> PC is the cores log, in your own OneDrive: what ran and how it ended, no patient data. See *The log*.)

## Every day

1. **`cores capture`** puts the capture script on the clipboard, with its `captureCores()` call already at the end,
   and prints the steps below.
2. **In the CORES patient-list window** (the Cerner-hosted one, inside Citrix): press F12, open *Console*, paste,
   press Enter, then open the report from CORES as you normally do (its own report / print button). The script
   captures the window CORES opens as soon as the report has rendered, so it works whenever CORES's own button
   works. The report's HTML is put on the clipboard, which Citrix relays to your PC, and unless you used
   `cores capture --no-download` it is also downloaded as `CORES report 281 <date> <time>.html`. The report window
   closes itself. From the moment the script is armed, the **CORES Capture HUD** in the bottom-right corner of the
   patient list follows the capture: the step under way with a spinner and the elapsed time, patient rows, reloads, and
   the same messages as the console, neutral unless they say how something went (green done, yellow a problem worked
   around, red failed). A capture ends in one verdict line: **SUCCESS** (green), **CAPTURED WITH PROBLEMS** (yellow:
   the report is in hand but something needs a look, such as a click on the banner or an unrendered report) or
   **FAILED** (red). Drag the HUD by its title bar, resize it from any edge or corner, collapse it with –, hide it with ×;
   its place and size are remembered. Its magnifying glass opens **Find in CORES**, which finds where CORES keeps
   something: type words with a comma between (`pulm, interv`, or a number for an id) and press Find. The answer goes
   into the HUD: whether each word was found, where (page, list rows, including heading rows that group rows under
   them, and the page's data with the names of the fields beside each match), and what that suggests; names that do not
   look like a programmer's field name show as `<name>` and no values are included. **Copy for Claude** copies it to
   paste into a chat. In the Console the same search is `probeCores('pulm', 'interv')`. Beside Find, **Describe** shows the layout of the CORES patient records (each patient's data on the list): which fields are filled, in how many records, and what kind of thing each holds (text, a number, a list and its entries' fields, JSON or HTML text), with a guess at which fields could hold each part of the Daily Report; never a value. Type a data path such as `window.some.list` in the box first to describe that instead; in the Console, `describeCores()`. **Columns**, with CORES's column picker open, lists every column name it offers (found by its *Microbiolgy Results* column, CORES's spelling, or by an XPath typed in the box), with the highlighted ones marked; in the Console, `listCoresColumns()`. **Map** shows the whole shape of CORES's patient data at once: every field, what kind of thing it holds, in how many patients and how long its lists run; the values shared by 3 or more patients (column and result names, units, statuses, drug names); the columns on the list; and the page's top-level data. Every identifier the page itself holds (each patient's name and its parts, MRN, FIN, IDs, birth date, and staff names) is redacted wherever it turns up, dates and long numbers are dropped, and nothing unique to one patient is shown; in the Console, `mapCores()`.
   The capture also carries **CORES's own clinical data** for each patient, as the patient list holds it once its columns have loaded and a report has been opened: results (vitals, labs, vent and O2, each with its time), medication orders, pending results, code status and handoff fields. The HUD logs how much it took. It travels in the capture file (`<!-- CORES data … -->` before its closing `</html>`), so it stays on this PC like the rest of the capture; `captureCores({data: false})` leaves it out. **`cores compare [FILE]`** checks it against what the printed report says: for each vital sign, lab and the medication list, in how many patients the two agree, differ, or only one has a value, and which CORES result labels it matched. It prints counts and shared labels only, never a patient's values. The capture also records each patient's rounding team from the CORES patient list (CORES's Service - Team, e.g. *Pulmonary - Consult*), so the Daily Report's header names your teams and each patient's **Team** field is filled in; anything typed there overrides it, and clearing it goes back to the CORES team. (`cores capture --direct` makes the script open the report itself instead, `--id 8` for I-PASS
   Detailed; CORES sometimes answers "Can't Load Patient List" to a window it did not open, so this is the fallback.)
3. **`cores generate`** takes the newest capture: the newest file in Downloads or the report on the clipboard,
   whichever was captured later. (The same capture in both places is read from the file.) It says which one it
   used and how old it is, and it warns when the capture is more than 6 hours old, so an old file left in
   Downloads cannot quietly become today's report. It saves the capture into `reports\`, checks that it is
   complete and parses, writes `reports\CORES report 281 <date> <time> - Daily Report.html` and opens it. Every
   option is optional: `--print` also brings the print dialog up (or prints without a dialog once a printer is
   configured, see *Printing*), and `--clipboard` uses the clipboard even when Downloads has a newer capture.
   If one patient's row cannot be read, the report is still built: that patient shows as a block marked
   **NOT READ**, and `cores generate` says how many rows were affected.

**One paste, no clicks: `cores capture --auto` (new, opt-in).** In step 1, run `cores capture --auto` instead. In
step 2, paste and press Enter, and that is all: the script presses CORES's own three buttons itself (Reports, then
the report *ANES ICU w/ Meds*, then *Just Print*), as you would by hand. CORES opens the report window and the
script captures it. Watch the HUD. If it hands a step back, it names the button it could not press: press that
button yourself. The capture stays armed, so the rest goes on by itself. Step 3 is the same. Plain `cores capture`
works as before; `--auto` cannot be combined with `--direct` or `--no-run`.

Hands-free: keep `cores watch --clipboard --print` running in a terminal; every capture is saved, rendered and
printed as it arrives, from the clipboard or from Downloads.

**The Trace.** `cores capture --trace` also arms the Trace in the paste. It only watches: what fills CORES's patient
records, what the report button calls, and which requests go out. Its result shows in the HUD when the capture
ends. `CORES_PAGE_NOTES.md` (section *Trace*) says how to run it, how to read it, and what it found.

**The report does not stay on the clipboard.** Once `cores generate` or `cores watch` has saved the report into
`reports\`, it takes it off the clipboard and leaves one line there that names the saved file. A stray Ctrl+V then
pastes that line, not every patient's report. Running `cores generate` a second time still works: it reads the
line and builds from the saved file. Something else you copied in the meantime is never touched. One thing cores
cannot reach: if Windows clipboard history (Win+V) is switched on, Windows keeps its own copy; `cores doctor` says
whether it is on.

Order matters with the clipboard: run `cores generate` *before* the next `cores capture`, because the latter
puts the script on the clipboard. If you do it the other way round nothing is lost: `cores capture` first saves any
report it finds on the clipboard into `reports\` and tells you so; `cores generate` then builds it. Inside Citrix the
browser's download may land in a Citrix folder rather than your Downloads, which is why the clipboard is the
dependable route.

No terminal handy? Drop the downloaded file onto **Make Daily Report.cmd** or **Print Daily Report.cmd**, or
double-click either to use the newest capture (Downloads or the clipboard, whichever is newer). (A file dropped from anywhere other than Downloads or
this folder is copied into `reports\`, and the original stays where it was; the window says so and stays open for a
few seconds.)

**About "allow pasting".** The first time you paste into the DevTools console, Chrome refuses and makes you type
`allow pasting` and press Enter; paste again after that. It cannot be part of the paste, but Chrome remembers it.
DevTools > *Sources* > *Snippets* never asks: paste the script into a new snippet once and run it with Ctrl+Enter.

**Saving straight into a folder.** `cores capture --folder` makes the patient list show a *Choose folder* button
after the first capture; pick a folder once (for example this folder's `reports\` through the Citrix client drive)
and every later capture is written there, with at most one click when the browser asks again. It works only if the
Cerner-hosted browser allows the folder picker (the File System Access API); the clipboard route needs nothing.

`cores` on its own lists just these two commands; `cores latest` shows what `cores generate` would use next.

## Setup (once per computer)

1. Install Python 3.10 or newer from python.org (keep the *py launcher* option ticked; `cores.cmd` uses `py -3`, or
   `python` on PATH if there is no launcher, or `.venv\Scripts\python.exe` if you make a venv in the folder).
   Cannot install anything on this PC? Skip this step and run `.\bundle` instead -- see
   [No Python on the computer?](#no-python-on-the-computer) -- then carry on at step 2.
   Microsoft Edge or Google Chrome is needed for PDF output and no-dialog printing; Adobe Acrobat (or Reader) for
   printing to a named printer.
2. Copy this folder anywhere. It is self-contained. Open a terminal in it and run

   ```
   .\cores setup --add-path
   ```

   That installs the two Python packages (`beautifulsoup4`, `lxml`), creates `reports\`, runs `cores doctor`, and
   adds the folder to your user PATH so that `cores` works from any folder once you open a new terminal. Leave off
   `--add-path` to keep using `.\cores` from inside the folder.

`cores doctor` at any time lists what is installed, the printers Windows knows, the inbox folder, the reports folder
and the log folder.

### No Python on the computer?

Run `.\bundle`. It needs internet once and nothing else -- in particular it does **not** need Python, so you can run
it on the locked-down PC that has none, which is the whole point:

```
.\bundle
```

It downloads python.org's embeddable Python and the packages into `python\` inside this folder (about 17 MB to
download, 35 MB on disk). From then on `cores.cmd` uses that private Python in preference to any other, so the folder
runs on any Windows PC with nothing installed. Copy it (without `reports\`) and use `.\cores` as usual.

| | |
|---|---|
| `.\bundle` | build `python\`, replacing whatever is there |
| `.\bundle -DryRun` | only list what would be downloaded |
| `.\bundle -Version 3.13.7` | a particular Python, if PyPI has no lxml wheel for the default yet |
| `.\bundle -Arch arm64` | the Windows build (default: this machine) |

How it manages without Python: if the PC has one, `.\bundle` uses it to run `cores bundle`. If it has none, it
unpacks python.org's embeddable build into `%TEMP%`, runs `cores bundle` with *that*, and deletes it again -- so the
downloading, checksums and verification only ever exist in one place, `cores.py`. Nothing is installed, no admin
rights are needed and nothing outside this folder changes.

`cores doctor` reports the bundle by running it, not by looking for the file: a `python\` that quietly borrows an
installed Python's standard library (an embeddable build missing its `python*._pth`) works on the PC that made it and
fails on the PC you copied it to, so doctor marks it `!!` and `cores.cmd` ignores it in favour of a real Python until
you rebuild it.

Microsoft Edge (present on every Windows PC) is still what makes PDFs and prints without a dialog.

## Updates

`cores update` installs the newest release from
[GitHub Releases](https://github.com/davideAurum/cores-report/releases) into this folder. It shows what changed and asks
first. `reports\`, `python\` and `cores.config.json` are never touched. The download is checked against the checksum
the release publishes, every Python file is compiled before anything is replaced, and the files are swapped all at
once: if one cannot be replaced (an editor has it open), everything is put back as it was.

`cores generate` and `cores capture` end with a one-line note when a newer release is out. They ask GitHub at most
once a day, in the background, and say nothing when there is no internet. `cores doctor` checks too; turn the note off
with `cores config --set check_updates false`.

| | |
|---|---|
| `cores update` | install the newest release (`-y`: without asking) |
| `cores update --check` | only say whether there is a newer one, and what changed |
| `cores update --version 1.2.0` | install that release, also to go back to an older one |
| `cores update --from cores-report-1.2.0.zip` | install a release zip downloaded by hand, with no internet |
| `cores --version` | the version installed |

A release that needs different Python packages says so after updating (run `cores setup`, or `.\bundle` if the folder
has `python\`). A folder that is a git checkout is updated with `git pull` instead; `cores update` refuses to overwrite
tracked files.

**First install.** Download `cores-report-X.Y.Z.zip` from the Releases page, unzip it anywhere, and carry on at
*Setup* step 2. A folder copied from before releases existed has no `cores update`: install the zip over it once
(copying the files in is fine; `reports\` and your settings stay), and from then on `cores update` works.

### Making a release

On the development copy (a git checkout with the GitHub CLI `gh` logged in), on `main` with everything committed and
pushed:

```
py release.py patch      # fixes:        1.4.2 -> 1.4.3
py release.py minor      # new features: 1.4.2 -> 1.5.0
py release.py major      # 1.4.2 -> 2.0.0, or give a version: py release.py 2.0.0
```

It sets `VERSION` in `cores.py`, commits *Release X.Y.Z*, tags `vX.Y.Z`, builds `dist\cores-report-X.Y.Z.zip` from
the tag with `git archive`, unpacks it and checks it the way `cores update` will, then asks before pushing and
publishing the release with the zip and its `.sha256` attached. The release notes are the commit subjects since the
previous release; `--notes "..."` replaces them, and they can be edited on GitHub afterwards.
`py release.py minor --dry-run` builds and checks the zip without committing, tagging or pushing anything; try it on a
copy of the folder with `cores update --from dist\cores-report-X.Y.Z.zip`.
`release.py`, `tests\`, `test\` and `docs\` are not in the zip (`.gitattributes` leaves them out, and the zip is
checked for them), and `.gitattributes` makes the `.cmd` and `.ps1` files CRLF in the zip whatever the building
machine uses.

## Commands

`FILE` is optional everywhere: the newest matching file is used.

| Command | What it does |
|---|---|
| `cores generate [FILE \| --clipboard] [--print] [--pdf] [--no-open] [--copy] [--clean]` | newest capture (Downloads or the clipboard, whichever was captured later) -> `reports\` -> JSON -> Daily Report -> browser. `--clipboard` uses the clipboard even when Downloads has a newer capture. `FILE` may also be a `.json` or a Daily Report. `--copy` leaves the capture in Downloads instead of moving it. `--to PRINTER`, `--kiosk` and `--dialog` choose how to print and imply `--print`. |
| `cores capture [--auto \| --direct [--id 281]] [--no-download] [--folder] [--no-run] [--trace]` | capture script plus its `captureCores(...)` call to the clipboard, and the steps; default captures the window CORES opens when you open the report, `--auto` (new, opt-in) has the script press CORES's Reports, report and Just Print buttons itself, `--direct` opens the report's address itself; `--trace` also arms the Trace (what loads CORES's patient records, see `CORES_PAGE_NOTES.md`); `--no-run` leaves the capture call out, so nothing shows in CORES until a call is typed in the Console |
| `cores watch [--clipboard] [--print] [--pdf] [--no-open] [--copy] [--clean] [--inbox DIR] [--interval S]` | process every new capture automatically (Ctrl+C stops), from Downloads and, with `--clipboard`, from the clipboard; a re-capture that reuses a file name is processed too |
| `cores open [FILE]` | open a Daily Report in the browser |
| `cores compare [FILE]` | compare a capture's printed report with the CORES clinical data it carries: agree / differ / only one, per vital, lab and the meds (counts only) |
| `cores reload [FILE]` | re-render a Daily Report in place (default: the newest), then press F5 in the tab that has it open |
| `cores print [FILE] [--to PRINTER \| --kiosk \| --dialog]` | print a Daily Report (see *Printing*) |
| `cores pdf [FILE] [-o X.pdf] [--open]` | Daily Report -> PDF with headless Edge/Chrome, on the `paper` setting's size (legal unless set), in the `orientation` setting's direction and the `black_and_white` setting's colors |
| `cores parse FILE [-o X.json] [--copy]` | capture -> JSON only (a capture in Downloads or next to the scripts is moved into `reports\` first) |
| `cores render FILE [-o X.html] [--open] [--copy]` | capture or JSON -> Daily Report only (same rule for captures) |
| `cores latest` | newest capture / JSON / Daily Report / PDF, and what `generate` would use |
| `cores clean [--keep N] [--inbox] [--dry-run] [-y]` | delete older capture sets from `reports\` (default keeps 3); `--inbox` also removes captures left in Downloads that are identical to a copy already in `reports\` |
| `cores annotate FILE [--open] [--copy]` | annotatable copy of a capture: hover shows the parser field, click names it (same rule for captures). Its *Copy list* carries your names, the parser's field names and each part's place in the page, and no text from the report, so it can be pasted into a chat. An annotate copy made by an older version still copies samples of the text: make it again before using its Copy list |
| `cores har FILE` | fallback capture: recover the report HTML from a DevTools HAR export or a copied cURL |
| `cores doctor` | environment check |
| `cores log [--last N] [--where] [--json]` | the cores log: every command run and every capture's HUD events, from all your computers, oldest first (default the newest 30); `--where` shows the folder and each computer's file (see *The log*) |
| `cores setup [--add-path]` | install packages, create `reports\`, doctor |
| `cores config [--init] [--set KEY VALUE]` | show settings; write `cores.config.json`; change one setting |
| `cores help [COMMAND]` | this list, or one command's options (`cores help generate`) |
| `cores bundle [--dry-run] [--force] [--version X.Y.Z]` | put a private Python plus packages in `python\` so the folder needs no installed Python |
| `cores update [--check] [--version X.Y.Z] [--from ZIP] [-y]` | install the newest release from GitHub, or the one given (see *Updates*) |
| `.\bundle` (not a `cores` command) | the same thing on a PC with no Python at all -- see [No Python on the computer?](#no-python-on-the-computer) |

`cores` on its own (or `cores -h`, `-help`, `/?`, `cores help`) lists only `capture` and `generate`; every command
above still works, and `cores <command> -h` or `cores help <command>` shows its options. The pipeline pieces still
work on their own too:
`python cores_parse.py X.html` and `python cores_report.py X.html`.

## Printing

The Daily Report prints on legal paper (8.5 x 14 in), landscape, unless you choose letter or portrait; a patient block
never straddles a page break. Legal landscape gives every column about a third more width than letter, so most patients
take fewer lines and more of them fit on a page.

- **Paper** (toolbar): Legal or Letter, then Landscape or Portrait. The report sets the paper itself, so the browser's
  own Paper size and Layout choices are greyed out or ignored in the print dialog; use these switches instead, and load
  legal paper in the printer's tray. Your choices are remembered, and column widths are kept separately for each paper
  and orientation (the letter widths you had saved before legal was added are kept). `cores pdf`, `--to` and `--kiosk`
  print in a browser that has not seen these switches, so they use the `paper` and `orientation` settings
  (`cores config --set paper letter`, `cores config --set orientation portrait`).
- **B&W** (toolbar): black and white, for a black-and-white printer. Nothing is told apart by color alone: headings,
  unit chips and the isolation icon turn black, abnormal vital signs are bold and underlined, abnormal labs keep their
  ▲/▼ arrows (now black), severity shows as a fill (Unstable black, Watcher gray, Stable white), highlighted meds are
  underlined, and the Volume chart's intake, urine and other output are dark gray, mid-gray and hatched. Your choice is remembered; `cores pdf`,
  `--to` and `--kiosk` use the `black_and_white` setting (`cores config --set black_and_white true`).
- **Older reports**: a Daily Report made by an older version of cores or of `unit_locations.json` (one from before the
  Paper switch can only print landscape), or for other paper or B&W than the `paper`, `orientation` and
  `black_and_white` settings, is re-rendered from its JSON when
  `cores open`, `cores print` or `cores pdf` uses it. Double-clicking the file shows it as it was made; open it with
  `cores open` instead.
- **Optimize widths** (toolbar): picks column widths for the patients and sections currently shown. It lays the
  report out off-screen the way it prints, measures how tall every patient's cells are at every column width, then
  searches for the widths that (1) cut off the least content at the right edge, (2) use the fewest pages, and
  (3) take up the least height overall. The toolbar then shows the page count before and after (estimates, usually
  exact). The Notes column keeps its width. Press it again after changing sections, filters or paper. *Reset columns*
  undoes it. If it says cells are still cut off, the shown sections do not fit the paper; hide one in *Sections*
  (portrait usually needs that).

- **`cores print`** or **`cores generate --print`**: the report opens in your browser with the print dialog already up.
  Choose the printer and press Print. (Ctrl+P in an open report does the same.) Once a printer is set in the config
  this prints without a dialog instead; `--dialog` brings the dialog back for one run.
- **`cores print --to "PRINTER NAME"`**: no dialog. A PDF is made with headless Edge/Chrome and Adobe Acrobat sends it
  to that printer. `cores doctor` lists the printer names. Save it once with
  `cores config --set printer "PRINTER NAME"` and every `--print` goes straight there. Acrobat stays open in the
  background after printing; that is how Acrobat behaves, and the PDF stays in `reports\`.
- **`cores print --kiosk`**: no dialog, to the Windows default printer, using Edge/Chrome kiosk printing. Check what
  the default printer is first (`cores doctor` marks it); a virtual "PDF" printer as default will ask for a file name.
  If printing has not finished after two minutes the browser is closed and the command reports an error.
- On `generate` and `watch`, `--to`, `--kiosk` and `--dialog` imply `--print`.
- **`cores pdf`** writes `reports\<capture> - Daily Report.pdf` to keep, email, or print later.

## Unit locations

`unit_locations.json` maps each unit, exactly as CORES prints it (`MICU`, `MCCU`, `UED` …), to where it is, in a few
words such as `North Pavilion` (the building, no floor). Units with a location appear in the toggleable **Building legend** bar above the table (printed when shown), in the Location block's tooltip, in the Unit and Building filters, in the floating **Status rail**, and in Print summary > *By building*, which counts patients per building. Search finds patients by location too.

```json
"MICU": {"location": "North Pavilion", "verified": true}
```

`"verified": false` prints the location with a `?` after it until you confirm it. `cores generate` names every unit on
the report that has no location yet, so the file fills in from real reports. A report re-renders on `cores open`,
`print` or `pdf` after the file changes. Unit names are not PHI; keep patient details out of this file.

## The log

Every `cores` command (except `cores log` itself) adds one line to the **cores log** when it ends, and a capture brings its HUD's events along
(`<!-- CORES log … -->` before its closing `</html>`), which are added the first time a command takes that capture in.
The log outlives any one capture, report or folder, so `cores log` can still say next week whether Tuesday's capture
worked, on which computer, and how long it took.

- **Where**: one file per computer, `cores-log.<computer>.jsonl`, in `CORES Report log` in your OneDrive when the PC
  has one (the work account's first), else in `%LOCALAPPDATA%\CORES Report\log`. Computers signed in to the same
  OneDrive see each other's files; for any other shared folder, give each computer
  `cores config --set log_dir FOLDER` (`--set log_dir ""` goes back to automatic). `cores log --where` and
  `cores doctor` name the folder and say whether OneDrive has it.
- **What**: fixed fields only. The time, the computer, the command or HUD event, the cores version, how it ended
  (`ok`; `refused` when cores said why not; `error`; `interrupted`), the exit code, how long it took, a few counts
  (patients, bytes, captures, files, HUD events) and, for an error, the name of its kind. Never a message, a path, a
  file name or anything out of a report, so no patient data: a HUD event carrying anything else is dropped, and what
  another computer wrote is checked the same way before it is shown.
- **Reading it**: `cores log` shows the newest 30 entries from all the computers, oldest first; `--last N` shows more
  or fewer (0 = all) and `--json` prints them as JSON, one per line. `cores watch` gets a line per capture and one for
  the session.
- The log never stops a command: when its folder cannot be written the command carries on and says so in one line.
  `cores config --set log false` turns it off.

## Settings

Defaults work as they are. `cores config --init` writes `cores.config.json` next to `cores.py`; edit it in any editor
or use `cores config --set KEY VALUE`. `--set` checks the value first: a wrong one (`--set paper a4`) is refused
with the allowed values, and nothing is saved.

| Key | Default | Meaning |
|---|---|---|
| `reports_dir` | `reports` | where captures are collected and outputs written (relative to this folder, or absolute) |
| `inbox_dirs` | `["~/Downloads"]` | where the browser saves captures; several allowed (`--set inbox_dirs "~/Downloads;D:/drop"`) |
| `import_mode` | `move` | `move` or `copy` captures from the inbox into `reports_dir` (move leaves no PHI behind) |
| `browser` | auto | path to `msedge.exe` / `chrome.exe` for PDF and kiosk printing |
| `printer` | none | printer name for no-dialog printing (needs Acrobat) |
| `acrobat` | auto | path to `Acrobat.exe` / `AcroRd32.exe` |
| `keep` | `3` | capture sets kept by `cores clean` and `generate --clean` |
| `open_after_run` | `true` | `cores generate` opens the Daily Report |
| `paper` | `legal` | paper size Daily Reports print on, `legal` or `letter`; the report's Paper switch overrides it in your browser |
| `orientation` | `landscape` | paper Daily Reports print on, `landscape` or `portrait`; the report's Paper switch overrides it in your browser |
| `black_and_white` | `false` | Daily Reports start in black and white, for a black-and-white printer; the report's B&W box overrides it in your browser |
| `check_updates` | `true` | `generate` and `capture` say when a newer release is out (asks GitHub at most once a day) |
| `log` | `true` | every command adds a line to the cores log (see *The log*); `false` turns it off |
| `log_dir` | automatic | folder of the cores log; empty = `CORES Report log` in OneDrive when the PC has one, else `%LOCALAPPDATA%\CORES Report\log` |

## Files

| File | Role |
|---|---|
| `cores.py`, `cores.cmd` | the command and its Windows launcher |
| `bundle.cmd`, `bundle.ps1` | build `python\` on a PC with no Python installed |
| `Make Daily Report.cmd`, `Print Daily Report.cmd` | drag-and-drop targets |
| `capture_report.js` | pasted into the CORES window's console to capture a report |
| `cores_parse.py`, `cores_parse_anes.py`, `cores_parse_med.py` | capture HTML -> JSON (I-PASS six-column, Anesthesia nine-column and Medicine five-column layouts) |
| `cores_report.py` | JSON -> Daily Report HTML in the UAB Medicine brand (UAB Green and Healing Teal, Aktiv Grotesk or Arial): search, filters, sort, Sections menu, Inspect, paper orientation, B&W, Optimize widths, print layout |
| `cores_log.py` | the cores log: one line per command run and per HUD event, one file per computer, no patient data (see *The log*) |
| `annotate_source.py`, `har_extract.py` | helpers used by `cores annotate` and `cores har` |
| `REPORT_GLOSSARY.md` | agreed names for every element of the reports and the parser fields |
| `unit_locations.json` | where each unit is (see *Unit locations*); edit it in any editor |
| `make_synthetic.py` | writes a made-up report (`reports\SYNTHETIC test report.json`, no real patients) for trying layout and printing |
| `requirements.txt` | Python packages |
| `release.py` | publishes a release (development copy only; not in the release zip) |
| `tests\`, `test\`, `docs\` | development copy only, not in the release zip: the unit tests (`python -m unittest discover -s tests`), the fake CORES page with the HUD self-test, and the code review |
| `.cores-update.json` | made by `cores update`: when GitHub was last asked, and the files the installed release put here |
| `cores.config.json` | optional settings |
| `python\` | optional, made by `.\bundle`: a private Python so nothing needs installing |
| `reports\` | created on first run: captures, JSON, Daily Reports, PDFs (PHI) |

Captures left next to the scripts from before the `reports\` folder existed are still found; the first command that
uses one moves it into `reports\`. JSON files, Daily Reports, PDFs and annotate copies left next to the scripts are
PHI too: `cores clean` mentions them but never touches them (it only cleans `reports\`), so delete them or move them
into `reports\` by hand.

## If something does not work

- **`cores capture --auto` stops part-way**: the HUD names the button it could not press (Reports, the report, or
  Just Print). Press that button yourself; the capture is still armed and takes the report window when CORES opens
  it. If no window opens, allow popups for the CORES site. Plain `cores capture` always works the old way.
- **Nothing downloads after `captureCores(281)`**: allow popups for the CORES site and run it again. The console must
  belong to the Cerner-hosted patient-list window; a report opened in a plain browser tab has no CORES session.
- **The report window says "Can't Load Patient List / Unable to load the patient list from CORES"**: CORES itself
  failed to fetch the list for the report. The script presses OK and the window's Reload button for you (twice by
  default; `captureCores(281, {retries: 4})` for more) and reports the dialog text if it keeps failing. If it does,
  press F5 in the CORES patient-list window, open your list again, and run the capture again. A capture made while
  this dialog was up is the empty report template; it is named `... UNRENDERED.html` and `cores generate` refuses it.
- **The report window shows another error dialog or is slow**: the console prints what the window shows when the wait
  runs out; `captureCores(281, {timeout: 180})` waits longer.
- **The console says it could not copy to the clipboard**: the page cannot write the clipboard while the report window
  or DevTools has the focus, so the script tries from the report window first and retries for a few seconds after
  that window closes. If it still fails, click *Copy to clipboard* in the banner at the top of the patient list; one
  click always works. (DevTools' own `copy()` helper is not available in the CORES console, because the CORES page
  defines a function of that name.) The download still happens either way.
- **Fallback capture**: with DevTools *Network* open and *Preserve log* ticked, open the report as usual, right-click
  the request list, *Save all as HAR with content*, then `cores har file.har`.
- **`cores generate` says there is no report on the clipboard**: Citrix may block or cap clipboard transfer
  from the session to your PC (a capture is 0.4 to 2 MB of text). The console in CORES says whether the copy worked;
  if the banner at the top of the patient list offers *Copy to clipboard*, click it. Otherwise use the downloaded
  file: `cores generate` uses it when it is the newest capture there is.
- **`cores generate` says the capture "is incomplete"**: the file or clipboard text stops part-way (a whole capture
  ends with `</html>`), so patients at the end would be missing; it is refused rather than turned into a Daily
  Report with patients left out. A capped Citrix clipboard transfer or an interrupted download does this. Capture
  again; if the clipboard copy is cut short every time, use the downloaded file (`cores generate FILE`).
- **`cores generate` warns that "this capture is old"**: the newest capture it found was taken more than 6 hours
  ago, by the date and time in its name. The report is still built, but it shows the patients as they were then.
  For today's report, capture again. (`cores generate FILE` on a file you name never warns.)
- **A patient shows as "NOT READ"**: that patient's row in the CORES report had something the parser did not
  expect. The rest of the report is complete. `cores generate` says how many rows and which (by number, top to
  bottom). The block keeps the bed and the name where they could be read; look that patient up in CORES.
- **A command says a setting "must be ..."**: `cores.config.json` has a value that is not allowed, for example
  one typed by hand. The message ends with the line that repairs it (`cores config --set paper legal`).
  `cores config`, `cores help` and `cores doctor` still run meanwhile. `cores config --set` itself refuses a
  wrong value, lists the allowed ones and saves nothing.
- **`cores` is not recognised**: use `.\cores` from this folder, or run `.\cores setup --add-path` and open a new
  terminal.
- **`cores generate` says "no CORES report in Downloads or on the clipboard"**: `cores latest` shows where it looked; `cores config` shows the inbox
  folders.
- **`cores generate` says the capture is "a CORES report this tool has no parser for"**: the capture is fine, but
  it is a report whose columns no parser reads (only I-PASS Detailed, report 8; Anesthesia ICU w/ Meds, report 281; and
  Medicine Report +VS/Meds, report 7, are supported). Capture one of those; the message names the report and its columns.
- **The Daily Report looks wrong for a field**: `cores annotate` shows how the source maps to parser fields;
  `REPORT_GLOSSARY.md` has the agreed names.

## Moving to another computer

Copy the folder without `reports\` and without any leftover captures, JSON files, Daily Reports or PDFs next to the
scripts (all PHI; `cores clean` lists them), then `.\cores setup --add-path`. Nothing else is needed. If the other
computer has no Python, either run `.\bundle` here first and copy the `python\` folder along with the rest, or copy
the folder as it is and run `.\bundle` there -- it works on a PC with no Python.

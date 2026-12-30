# LDB_MEASURE

Desktop software for dendrochronological measurement of tree-ring widths.
You crank a rotary encoder mounted on a measuring stage under a stereo
microscope; a counter turns encoder steps into hundredths of a millimetre,
and LDB_MEASURE records ring after ring, draws the curve, cross-dates series
against references, and builds mean chronologies.

To measure you need the hardware: stereo microscope, a measuring stage with a
rotary encoder, and a supported counter (see **Connecting the counter**).
Without a counter the app still runs - you can open, view, edit, cross-date
and export existing series, just not record new ones.

---

## Install

### Prebuilt app (easiest)

Download the file for your system from the repository's **Releases** page:

| file | system |
|------|--------|
| `LDB_Measure-windows-x64.exe`  | Windows 10 / 11, 64-bit |
| `LDB_Measure-macos-arm64.dmg`  | Apple Silicon Macs (M1 and later) |

Intel Macs are not covered by a prebuilt binary - build it locally (see
*Building the standalone apps*) or run the app from source.

The builds are **not code-signed**, so the first launch needs one extra step:

* **macOS** - right-click the app and choose *Open* (once), or run
  `xattr -dr com.apple.quarantine /Applications/LDB_Measure.app`.
* **Windows** - on the SmartScreen prompt click *More info -> Run anyway*.

This does not affect access to the counter.

### From source

Use a **conda** environment. On Linux this is the recommended way - it avoids
mismatches between the pip PyQt6 wheel and the system Qt / X libraries; on
macOS and Windows a plain `venv` works just as well.

```bash
conda create -n ldb python=3.12
conda activate ldb
pip install -r requirements.txt
python LDB_Measure.py
```

`venv` alternative (macOS / Windows):

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python LDB_Measure.py
```

Runs on Python 3.10-3.12 (3.12 recommended). Runtime dependencies:
`PyQt6` (+ `PyQt6-Qt6`, `PyQt6-sip`), `numpy`, `matplotlib`, `pyserial`,
`minimalmodbus`. The `pytest*` and `hypothesis` lines in `requirements.txt`
are only needed to run the test suite; `pyinstaller` only to build the
standalone apps.

**Linux:** if Qt reports *"could not load the Qt platform plugin xcb"*,
install the X client libraries it links against - on Debian / Ubuntu:

```bash
sudo apt install libxcb-cursor0 libxkbcommon-x11-0 libxcb-icccm4 \
                 libxcb-keysyms1 libxcb-shape0
```

---

## Configuration

Settings are stored in a per-user file you edit from the in-app **Settings**
window; they persist across launches and updates.

| system | location |
|--------|----------|
| macOS   | `~/Library/Application Support/LDB_Measure/settings.txt` |
| Windows | `%APPDATA%\LDB_Measure\settings.txt` |
| Linux   | `~/.local/share/LDB_Measure/settings.txt` |

Set the environment variable `LDB_MEASURE_CONFIG_DIR` to keep the file
somewhere else (a portable install, a shared lab configuration).

On a fresh install there is no file yet and the status bar says so - open
**Settings** and set:

* **Counter type** - `wo` (WoBIT) or `pi` (AGH); see below
* **Serial port** - the serial port / device path
* **Impulses per mm** - encoder resolution, used to convert steps to
  hundredths of a millimetre (e.g. `800`)
* **Default folder** - where Open / Save start
* **Attributes** - extra metadata columns for each series (saved only
  in the `.fh` format)
* **Interface language** - *System default* (follows the operating system),
  English or Polski; a change applies the next time the app starts

### settings.txt format

Plain text, one pipe-separated directive per line (written automatically by
the Settings window; you rarely edit it by hand):

```
LICZ|wo                     # counter type: wo | pi
PORT|/dev/cu.usbserial-1420 # serial port
ST|800                      # impulses per mm
E|KeyCode,Species,Site      # extra per-series metadata columns
S|/home/you/rings           # default catalogue
LANG|auto                   # UI language: auto | en | pl
```

---

## Connecting the counter

A serial port needs **no operating-system permission** - the app is not
sandboxed, so nothing has to be granted. What matters is that the USB-serial
adapter's **driver** is installed so the port appears:

* **FTDI** chips - driver is built into Windows and macOS, works out of the box.
* **CP210x**, **CH340/CH341** - install the vendor's driver once. On macOS
  this is a *System Extension*: after installing, approve it in
  *System Settings -> Privacy & Security* (a reboot may be required).

Port name to enter in Settings:

* **macOS** - `/dev/cu.usbserial-XXXX` (use `cu.*`, **not** `tty.*` - the
  `tty` device blocks waiting for a carrier signal). List them with
  `ls /dev/cu.*`.
* **Windows** - `COMx` (check Device Manager).
* **Linux** - `/dev/ttyUSB0`, `/dev/ttyACM0`, ... (add yourself to the
  `dialout` group: `sudo usermod -aG dialout $USER`, then re-login).

Supported counters:

| type | counter | link | notes |
|------|---------|------|-------|
| `wo` | WoBIT   | Modbus RTU (via `minimalmodbus`), 38400 baud |
| `pi` | AGH counter | raw serial, 57600 baud, `<c>` / `<d>` commands |

---

## Measuring workflow

1. **New series** (Measurements panel) opens a session and zeroes the
   counter. Turn the encoder one ring at a time and press **Read ring**
   (or the space bar) to append each width. The measuring panel shows the
   state, the last width, the ring number and the year in large type.
   **Delete last ring** drops the most recent, and the next reading is
   measured from where that ring began: after a key pressed too early,
   delete, crank on to the boundary and read again. **Erase all** clears the
   current session after a question. If the counter does not answer, the
   panel turns red and says what to do; the rings read so far stay (see
   *When the counter is lost*).
2. Optionally mark the first sapwood ring with **Starts here** (press it
   right after reading that ring), or type the value. The *Sapwood* field and
   the table's SapWood column show the number of the **last heartwood ring,
   counted from the start of the series** - 130 rings with 10 sapwood rings
   show `120`. Empty means no sapwood. **Continue** pre-fills the field, so
   rings added later count as sapwood. `.fh` files store the Heidelberg/TSAP
   standard `SapWoodRings=<count>` (`10` here); the old `SapWood=` key is
   still read but no longer written.
3. **End series** commits the series to the table and the chart. The panel
   then asks what lies beyond the measured rings (see *Pith, waney edge and
   unmeasured rings*); nobody has to answer.
4. **Crossdate all** compares every series on the list with every other
   (load a reference set to compare against it); tick a position to give the
   sample that date. **Mean of selected** builds a mean
   chronology (a mean of a single sample is allowed; means are saved to the
   means catalogue).
5. Edit individual rings from the chart: right-click a curve with exactly one
   series selected -> *Delete ring / Insert ring before / Change width*, plus
   *Undo / Redo ring edit*. The Up and Down keys change how far the curves are
   raised above each other.
6. **Save** writes the series; the format dropdown picks the on-disk format
   (`.fh` keeps metadata; `.txt` / `.avr` are one file per series).

### When the counter is lost

Pull the cable or switch the counter off in the middle of a series and the
rings stay. Press **Connect the counter again**, go back to the end of the
last recorded ring and press the button that names it. That sets the counter
to zero there; until then nothing is recorded, so no false width can appear.
The same button comes when the program cannot know where a ring begins, for
example after **Delete last ring** on rings measured before **Continue**.

**New series**, **Continue**, **Erase all** and the position button read the
counter once after zeroing it. If it does not stand at zero, or does not
answer, measuring does not start, a message says what to do and the rings
stay. A turn of up to 0.05 mm in that moment is accepted and stays in the next
ring.

### After a crash

Every ring and every edit that is not saved yet is also in a recovery file,
`recovery-*.json` in the folder of `settings.txt` (see *Configuration*). If
the program or the computer stops, the next start offers to **Restore** the
sample, to **Discard** it or to **Decide later**. Restoring does not start
measuring: go to the end of the last ring, select the series and press
**Continue**. Saving or closing the sample removes the file. Copies of the
program that run at the same time have a file each. "No backup copy" in the
status bar means that the file cannot be written; measuring goes on.

### Pith, waney edge and unmeasured rings

After **End series**, or whenever one series is selected and nothing is being
measured, the panel shows what is beyond the measured rings. All of it is
optional and stored in the header of the `.fh` file; widths, length and dates
never change. `.txt` and `.avr` cannot hold it, and saving says so.

| in the panel | `.fh` field | value |
|---|---|---|
| Pith | `Pith` | `P` present, `-` absent |
| Waney edge | `WaldKante` | `WKX` present, `---` absent, `WK?` uncertain |
| Bark | `Bark` | `B` present, `-` absent |
| Not measured, inner end | with the pith `MissingRingsBefore`, else `UnmeasuredRingsBefore` | rings counted |
| To the pith, give or take | `MissingRingsBefore`, `DeltaMissingRingsBefore` | estimate, unmeasured rings included |
| Not measured, outer end | `MissingRingsAfter` | rings counted |

All names but `UnmeasuredRingsBefore` are standard Heidelberg fields. A code
read from a file, such as `WaldKante=WKE`, stays until another state is
chosen. Every other header field of a loaded `.fh` file is kept as well, in
its place; an attribute filled in under *Attributes* replaces the field of the
same name. The *LabNotes* column shows the name a loaded series had, followed
by its own notes. The field `Dated` is left out once you change the date of a
loaded series. The *Bark* column is stored as `Bark`; numbers that older versions
stored from it as `pith_growth` are still shown there.

### Comparing with another radius while measuring

Choose a series under **Compare with** below the chart. It is drawn in grey
under the one being measured, ring opposite ring, with a strip that shows
where both go the same way (grey, up) or not (red, down). The arrows, or
Ctrl+Left and Ctrl+Right (Cmd on a Mac), move it by a ring; **Reversed** is
for radii measured in opposite directions.

When the last rings fit clearly better moved by one ring, a line above the
chart names the place to look at: a boundary may be missed or double. It is a
hint, not a finding: it needs about 15 rings after the place, works well only
when the two curves are similar, and is sometimes wrong. It never changes a
ring. **Not here** hides it for that place, **Hints** switches it off.

---

## Building the standalone apps

### With GitHub Actions (no local toolchain)

`.github/workflows/release.yml` builds native binaries on GitHub's runners:

| artifact | runner |
|----------|--------|
| `LDB_Measure-windows-x64.exe`  | `windows-latest` |
| `LDB_Measure-macos-arm64.dmg`  | `macos-15` (Apple Silicon) |

* **Tag `v*`** (`git tag v0.1.0 && git push origin v0.1.0`) - runs the tests,
  builds both, and attaches them to a **draft** GitHub Release for you to
  check and publish.
* **Run workflow** (Actions tab, `workflow_dispatch`) - builds the two
  artifacts without making a release; use it for a dry run.
* **Pull request** - builds only, as a smoke check.

PyInstaller does not cross-compile, so each target is built on its own runner.
Intel macOS (`macos-13`) is left out - GitHub's Intel runners are being retired
and were unschedulable for hours; add it back to the matrix in
`release.yml` if you need an `x86_64` `.dmg`.

### Locally

```bash
pip install pyinstaller
pyinstaller --noconfirm packaging/LDB_Measure.spec
#  Windows / Linux -> dist/LDB_Measure(.exe)   one self-contained file
#  macOS           -> dist/LDB_Measure.app
```

Wrap the macOS bundle in a disk image:

```bash
hdiutil create -volname LDB_Measure -srcfolder dist/LDB_Measure.app \
               -ov -format UDZO dist/LDB_Measure.dmg
```

The app icon (`ikonki/app.png`, `packaging/LDB_Measure.icns`,
`packaging/LDB_Measure.ico`) is drawn by `packaging/make_icons.py`; the
outputs are committed, so re-run the script only after changing the drawing.

The recipe bundles `ikonki/` and `Monospace.ttf` and resolves them through
`respath.resource_path()`; `respath.py` also decides where `settings.txt`
lives. `multiprocessing.freeze_support()` runs first in `__main__` so a frozen
build's cross-dating worker processes do not relaunch the GUI.

### Translations

The UI is written in English; other languages live in `i18n/ldb_<lang>.ts`
(Qt Linguist format, read directly by `i18n.py` - no `.qm` build step). After
adding or changing a user-visible string, refresh the catalogue and fill in
the new entries (Qt Linguist, or any text editor):

```bash
pylupdate6 --no-obsolete $(git ls-files '*.py' | grep -v -E '^(testy|packaging)/|^ui_') \
           ui_LDB_*.ui -ts i18n/ldb_pl.ts
```

`testy/test_i18n.py` fails while the catalogue is out of date or has
untranslated entries.

---

## Tests

```bash
pytest                 # collects testy/ (see pytest.ini)
pytest --mpl           # also pixel-diff the charts against testy/baseline/*.png
```

`pytest.ini` sets `filterwarnings = error` (a resource leak or a
PyQt6 / matplotlib / numpy deprecation fails the run) and `conftest.py` forces
`QT_QPA_PLATFORM=offscreen`, so everything runs head-less with no extra flags.

The GUI tests drive the real window through `pytest-qt`. Key fixtures in
`testy/conftest.py`:

* `fake_counter` - a scriptable stand-in for `devices.Device`; `.feed(120,
  135, ...)` queues the 1/100 mm steps a user would crank, each
  `read_measurement()` pops the next. No hardware, no serial port.
* `main_window` / `loaded_window` - a live `LDB_Form` wired to `fake_counter`,
  optionally with three real sample files loaded.
* `no_modals` - neutralises every blocking dialog, with knobs to steer the
  answers.
* an autouse fixture points `LDB_MEASURE_CONFIG_DIR` at a throwaway directory
  so the suite never touches your real `settings.txt`.

Property-based tests (`hypothesis`) are in `test_properties.py`; chart
image-regression baselines (`pytest-mpl`) in `testy/baseline/` - regenerate
them in this environment with
`pytest testy/test_charts_visual.py --mpl-generate-path=testy/baseline`.

One test, `test_properties.py::test_corellate_is_bounded_and_never_raises`,
currently fails: a numpy `RuntimeWarning` for a degenerate correlation window,
promoted to an error by `filterwarnings`. It is deselected in CI and tracked
separately.

---

## Repository layout

| file(s) | role |
|---------|------|
| `LDB_Measure.py` | entry point, main window, wiring |
| `panel_*.py` | mixin classes, one per area of the main window (sample, measurements, chart, device, places, edges, comparison, recovery) |
| `classes.py` | Qt-free model + statistics: `Sequence`, `DataBase`, cross-dating, means |
| `dendro/io.py` | file-format registry (`.fh` `.pos` `.rwl` `.avr` `.r*` `.txt`, plus `.csv` / `.json` export) |
| `devices.py` | counter drivers (`minimalmodbus` / `pyserial`) |
| `config.py` | `settings.txt` parser / writer |
| `respath.py` | resource and user-config paths (source vs. frozen) |
| `sett_window.py`, `ccres_window.py`, `ccopt_window.py`, `editWindow.py` | secondary dialogs |
| `ui_LDB_*.py` | generated layouts (edit the `.ui` files, then run `python scripts/build_ui.py`; `--check` tells whether they are current) |
| `edges.py`, `live_check.py`, `recovery.py` | Qt-free: pith / waney edge / unmeasured rings in the header; comparison with a reference while measuring; the recovery file |
| `mplwidget.py` | the embedded matplotlib canvas |
| `theme.py`, `plotstyle.py`, `era_axis.py` | the look: colours, style sheet and icons; chart style; a year axis without a year 0 |
| `ikonki/theme/` | the icons (Lucide, licence alongside; `ldb-*` drawn for this program) |
| `dialogs.py`, `crash_guard.py` | messages and questions; keeps the program running after an unexpected error |
| `scripts/build_ui.py` | generates `ui_LDB_*.py` from the `.ui` files |
| `packaging/` | PyInstaller spec |
| `testy/` | test suite |

---

## Contact

Interested in the method or the hardware? PM the author and there are pointers
on where to source the equipment.

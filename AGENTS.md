# AGENTS.md: design-of-experiment

Python DoE tool (`doe/`), built from the published DoE literature (references in `README.md`).

## Project rules
- Independent work: implement from the published literature only, never from another product's
  code, files or documentation, and never name a commercial DoE package in code, comments, docs,
  tests or UI (this repo is public). A value the literature leaves open gets the standard choice,
  documented in the docstring as "our choice".
- Stack: Python 3.13, numpy, scipy, pytest. No other runtime dependencies. Keep `scipy.stats`
  out of `doe/` (its import costs seconds per CLI call); use `scipy.special` instead. Tests may
  use `scipy.stats` as an independent reference.
- Layout: `doe/design` (designs, diagnostics), `doe/fit` (MLR/PLS/CV/ANOVA/refinement),
  `doe/optimize` (desirability, Nelder-Mead, Monte Carlo), `doe/cli.py` (`python -m doe`),
  `examples/` (one end-to-end example), `tests/`, `doe_gui/` (Deney Tasarla Vi desktop app),
  `packaging/` (PyInstaller spec, Inno Setup script, build/installer-test scripts, icon, screenshots).
- `doe/design/ff_table.json` is generated data: never edit it by hand. Rebuild it with
  `python -m doe.design.gen_ff_table` after changing the search, and commit the regenerated file.
  `tests/test_design.py` recomputes every entry.
- Every module must be reachable from the CLI and covered by tests that check known results
  (published values, closed-form identities, analytic probabilities), not just that code runs.
- Code, comments, docs and commit messages are English. `README.md` is bilingual: Turkish first,
  English second; update both halves together.

## GUI rules (`doe_gui/`)
- The "no other runtime dependencies" rule is for `doe/`. The GUI may use PySide6, matplotlib and
  openpyxl (`pip install -e .[gui]`); `doe/` must never import them.
- The GUI computes nothing itself: designs, fits, optimisation and Monte Carlo go through
  `doe_gui/engine.py`, which mirrors `doe/cli.py` step by step. If you change a `cmd_*` function,
  change the mirror too; `tests/test_gui_engine.py` checks GUI == CLI on the example (atol 1e-12):
  design, designs (candidate comparison), fit (also with an `include` column) and optimize;
  `tests/test_formula.py` does the same for fit with `derived` formulas and `exclude`.
- One deliberate difference from the CLI: `engine.fit_all` skips a response with fewer than 2
  numeric values (the CLI fails on it), so a half-filled worksheet can be analysed; the Analiz
  page lists the skipped responses. A response cell holding text counts as missing in the GUI (the
  CLI fails on it); `engine.model_warnings` names every such cell (`engine.text_cells`). Every
  fitted response still equals the CLI's numbers.
- Size caps live only in `doe/limits.py` (engine-enforced); GUI spin boxes take their ranges from
  there (`tests/test_limits.py` checks GUI == engine).
- Shell: MDI document windows listed in `mainwindow.PAGE_CLASSES` (start screen, factors, responses,
  worksheet, analysis, optimisation, notes), built on first use by module name; the start screen must
  not import numpy/scipy/the engine (startup test). `DeneyTasarlaVi.spec` collects every `doe_gui` module.
- The design wizard (`doe_gui/wizard.py`) edits a copy of the project; Bitir is one undo step
  ("Tasarım sihirbazı") through `MainWindow.apply_wizard`. Factor/response grids live in `grids.py`
  and are shared with the Faktörler/Yanıtlar windows.
- Project file format 6 (`project.py`): a new field gets a type check, a migration from older files
  and a test. Format 5 added `responses[].formula`, worksheet `excluded_for` and `optimizer.held`
  (sweet-spot held values, 1.6); format 6 (2.0) renamed the default desirability scheme to
  `distance` (`_from_checked` migrates older files). Loading strips spaces around names (`strip_names`, positional,
  through `rename_in`; a strip that would collide is left alone). Worksheet rows carry `exp_name`
  and `include`; excluded rows never reach the fit.
  A qualitative factor stores `levels` (2 to 50 texts); format 2 `low`/`high` levels are migrated.
  Linear constraints live in the top-level `constraints` list (format 1-3 `design.constraints` is
  moved up); `doe/constraints.py` is the one model (natural units, <= 20, quantitative factors only)
  and every design request, `optimize` and Monte Carlo take it; `MAX_CONSTRAINTS` is copied in
  `project.py` (no numpy) and a test keeps the two equal.
- `doe/formula.py` is the one formula parser (no eval; GUI and CLI use it).
  `doe/progress.py` is an optional thread-local progress/cancel hook: it never changes a result
  (watched and unwatched runs are bit-identical).
- Level edits go through `grids.level_edit`: a text in both lists keeps its runs (a reorder only
  changes the reference level); a new text in an old level's slot renames it, and cells, the fixed
  level and the held value follow.
- Qualitative factors with k levels are coded k - 1 sum-to-zero columns, first level = reference
  (`doe/terms.py`); k = 2 must stay bit-identical to the -1/+1 column. Pass `FactorSet.qual`
  (not `categorical_indices`) to every engine call that builds a model matrix.
- UI text is Turkish with proper characters (`doe_gui/texts.py`); code and comments stay English.
  Technical abbreviations stay in their standard form (R2, Q2, CCF, D-Optimal, Frac Fac Res V+).
- Engine calls run in `TaskRunner` (worker thread); errors reach the user as Turkish message boxes
  via `texts.error_message`, never as tracebacks.
- Text that can come from a project or an imported file (names, units, paths, engine messages) is
  shown as plain text: use `pages.base.plain_label()`, `Qt.PlainText` message boxes, or
  `html.escape()` inside deliberate rich text.
- A frozen build needs its data files listed in `packaging/DeneyTasarlaVi.spec` (`ff_table.json`,
  `examples/*`, `doe_gui/assets`). A new data file or a runtime-only import goes there too.
- After a visual change, re-run `python packaging/screenshots.py` and commit the PNGs (the numbered
  set in `packaging/screenshots/`; there is one theme, `dark`, and it is tested for contrast).
- Every page must stay usable at 1024x700 (`tests/test_gui_layout.py`): page content lives in
  `BasePage`'s scroll area, control rows that can be wide use `FlowLayout`, names in tables and
  combos go through `name_item` / `cap_columns` / `name_combo` (capped, full name in the tooltip).
- Colours live only in `doe_gui/theme.py` (tokens -> palette, stylesheet, chart colours; dark and
  light). Never hard-code a colour in a page and never leave a foreground to the OS palette (1.1's
  white-on-white buttons under Windows dark mode). A new text/background pair goes into
  `theme.contrast_pairs`; `tests/test_gui_theme.py` checks WCAG AA and a dark-OS start. Accents (2.0):
  six hue tokens, `PAGE_ACCENT` per page type and `ICON_ACCENT` per icon (`theme.icon_color`); a
  new page or icon gets its entry there, and every accent is checked at 3:1 on each surface. The
  primary gradient's two ends are both in `contrast_pairs`. `packaging/make_icon.py` takes its
  colours from `theme` too.
- Credits (author, links, licence, version) live only in `doe_gui/about.py` (`ABOUT`); the About
  dialog, the start screen's credits line and the report/PDF footer read them there, and
  `tests/test_gui_about.py` checks every link. `LICENSE`, `CITATION.cff` and `pyproject.toml` repeat
  the same facts (the test compares them).
- Tooltips and page help are static texts in `texts.TIPS` / `texts.PAGE_HELP` (rich text, never
  project data). A disabled button's reason goes through `pages.base.set_reason` (escaped).
- Mutating actions call `main.record_undo(label)` just before changing the project (undo/redo).
  Undo snapshots are `mainwindow.copy_state` copies compared with `==` (no JSON keys, no full deepcopy
  of the worksheet: 5000-row tables must stay fast).
- Factor and response names are unique across both tables and the reserved columns, compared with
  `project.same_name` (case and Turkish letters folded, `fold_name`) for new or edited names only: the
  grids refuse a taken name before changing anything (`grids.name_problem`), and renames move keys by
  position, all at once (`project.rename_in`), never by looking a name up. A kind switch converts the worksheet values in
  the same undo step.
- The worksheet is model/view (`WorksheetModel`, `IncludeDelegate`): an edit repaints its rows, never
  rebuilds the table, and there are no per-row widgets. In `data()` and other per-cell code, Qt enums
  are module-level constants (an attribute lookup costs ~4 us in PySide6).
- Charts: `ChartCanvas` has a minimum height (`charts.CHART_MIN_PX`) and a pane is never smaller than its
  canvases (a low window scrolls); titles are one line (`charts._title`).
- Files are written through `project.write_atomic` (tmp + replace); an OSError reaches the user as a
  Turkish message (`project.file_error`), never as errno text.
- The report (`doe_gui/report.py`) escapes every project string; it is built in the worker thread
  and written (PDF via QTextDocument + QPdfWriter, QtGui only) in the UI thread. The frozen
  `--selftest` exports both formats. PDF pages get a header (title, date) and "Sayfa n / N" drawn as
  plain text (`report.pdf_steps`, `page_marks`); the body stays Qt's `print_` output. Its worksheet
  table holds the first `report.REPORT_ROWS` (100)
  runs: QTextDocument needed 17 s for 2000 rows in the UI thread. Charts label at most
  `charts.LABEL_POINTS_MAX` points; a save never redraws them.
- CSV/XLSX export neutralises formula triggers (`tabular._guard`); keep it when changing export.
- `fit.models` (per-response terms) mirrors the CLI's `models` key. One deliberate difference: the
  CLI rejects a key that is not a response, while the GUI ignores keys of removed responses. Renames
  go through `grids.apply_factor_items` / `apply_response_items`, which rename the keys and the
  factor names inside the terms (`grids.update_models`); a new place that stores factor names
  must be renamed there too.

## Gate
```
python -m pytest -q
```
Also run `python examples/run_example.py <dir>` after CLI or example changes.

GUI tests run headless (`QT_QPA_PLATFORM=offscreen`, set by the test module). After changes to
`doe_gui/`, `doe/` or `packaging/`, also build and test the installer (Windows):
```
powershell -ExecutionPolicy Bypass -File packaging/build.ps1          # PyInstaller + frozen --selftest + Inno Setup
powershell -ExecutionPolicy Bypass -File packaging/test_installer.ps1 # silent install, start 5 s, selftest, uninstall
```
`build.ps1` fails if the frozen `DeneyTasarlaVi.exe --selftest` does not reproduce the CLI results.

## Git
- Branch per change, conventional English commits with a body (why, what was rejected, what
  was left undone), one logical group per commit.
- Merge strategy: `--squash`.
- No deploy: this is a local library/CLI plus a desktop installer built locally
  (`dist/DeneyTasarlaVi-Setup-<version>.exe`, not committed). Version: `doe_gui.__version__`.

## Definition of Done
1. Every module is reachable from the CLI and tested.
2. `python -m pytest -q` is green, and the tests check known results, not just that code runs.
3. Commits are conventional and in English, with a body that says why, what was rejected and what
   was left undone. Commit per logical group.

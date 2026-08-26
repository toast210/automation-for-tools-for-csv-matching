# Automated CSV/Excel Cleaning Tool

An automated, folder-watching version of the manual Streamlit CSV-cleaning tool. Drop a file into a folder; the first time it's seen, a teammate gets emailed a link to map its columns and set row-cleaning rules once. Every future edit to that same file is cleaned automatically using the saved rules — no re-prompting, and no risk of two people clobbering each other's mapping if a file is shared across a team.

## How it works (high level)

1. `automation.py` runs continuously (or on a schedule) and polls `input/` for new or changed files.
2. If a file is new (no saved config) or its columns have changed since the config was made, automation creates a `pending` entry and **emails everyone on the notify list** a link to a mapping form.
3. Whoever opens the link first **claims** the file. Anyone else who opens the same email link afterward sees "already claimed / already done" instead of a duplicate form.
4. Once mapped, the config is saved to `configs/<filename>.yaml` and reused automatically on every future run against that file — until the file is renamed or its columns change, which triggers a fresh mapping request.
5. Cleaned output lands in `output/`; an optional platform-specific export (e.g. Facebook Custom Audience format) is generated alongside it.

## Folder structure

```
automated_csv_tool/
├── automation.py          # main polling loop + processing pipeline
├── mailer.py               # sends the "please map this file" email
├── mapping_ui.py           # Streamlit app — the form people fill out
├── processing.py           # read / map columns / filter rows / export template (done)
├── config.yaml              # global settings (done)
├── configs/                  # per-file mapping + filter rules, auto-generated
├── pending/                   # one JSON per file awaiting/being mapped (the "lock")
├── logs/
│   └── processed_log.json      # hash + timestamp of last successful run, per file
├── input/                       # watched folder — drop files here
├── output/                      # cleaned files land here (never watched)
└── archive/                      # originals moved here after a successful run
```

`output/`, `configs/`, `pending/`, `logs/`, and `archive/` must all sit **outside** `input/`, so automation never mistakes its own output for a new input file.

## What's built (v1 — no email, no database)

- [x] `processing.py` — file reading (CSV + Excel, with encoding fallback), column mapping, row filtering (7 operators), Facebook template export
- [x] `state.py` — mtime stability check + content-hash log so unchanged/mid-write files are never reprocessed
- [x] `pending.py` — claim/lock logic: `awaiting_mapping` → `in_progress` → `done`, with stale-claim timeout so an abandoned claim can be reclaimed
- [x] `mapping_ui.py` — Streamlit inbox listing files awaiting mapping, plus the claim-checked mapping form (deep-linkable via `?file=name.csv` for when email gets added later)
- [x] `automation.py` — the polling loop: stability check → hash check → config-exists/schema-drift check → process-or-flag-pending, with `--force` for a one-off run and per-file error isolation so one bad file doesn't kill the cycle
- [x] `config.yaml` — all folder paths, template toggle, debounce + poll interval

**Tested end-to-end:** a file with no config gets flagged pending → simulated mapping submission saves a config and marks it done → a second claim attempt on the same file is correctly rejected → automation picks up the saved config, filters rows, writes the cleaned CSV + Facebook export, and archives the original.

## Running it

Terminal 1 — the automation loop:
```bash
python automation.py            # runs continuously, polling every poll_interval_seconds
python automation.py --force    # runs one cycle and exits
```

Terminal 2 — the mapping inbox:
```bash
streamlit run mapping_ui.py
```

Drop a file into `input/`. Wait past `debounce_seconds`. Check the Streamlit inbox — it'll show up under "Files awaiting mapping." Map it once; every future edit to that same filename is cleaned automatically.

## What's intentionally left for later (by design, per our last discussion)

### Email notifications (`mailer.py` — not built yet)
Right now, a user has to *check* the Streamlit inbox to see pending files — nothing pushes a notification to them. `mapping_ui.py` was already built with this in mind: it reads `?file=<name>` from the URL, so an email step later just needs to construct a link like `http://your-host:8501/?file=leads.csv` and everything downstream (claiming, locking, the form) already works. When ready: SMTP setup, a notify-list setting in `config.yaml`, and a call to send the email right where `automation.py` calls `pending.create_pending()`.

### Database (Postgres — not built yet)
Per our decision, the DB's job is long-term storage of cleaned output for querying/reporting, not replacing the file-based configs/pending/logs (those stay as files — low volume, human-editable, no need for a DB). When ready: add `db.py` with an `insert_cleaned_data(df, source_filename, config_path)` function, call it right after `automation.py` writes `output/*_cleaned.csv`, and add a second Streamlit page for querying `runs`/`contacts` tables. Suggested schema is in the earlier design notes — ask if you want it regenerated here.

### Deployment
Currently designed to run as two long-running local processes (`automation.py` + `streamlit run mapping_ui.py`) on one machine, sharing the same disk. Fine for solo/single-machine use. Moving to a VPS later is mostly "run the same two processes there" — Docker Compose or systemd services, no code changes needed as long as `input/`, `configs/`, `pending/`, `logs/`, `output/` stay on the same filesystem both processes can see.

## Requirements

```bash
pip install pandas openpyxl streamlit pyyaml
```

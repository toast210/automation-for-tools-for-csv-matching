"""
The automation loop.

Run continuously with:   python automation.py
Run one cycle and exit:  python automation.py --force

Each cycle, for every file in input_folder:
  1. Skip if it's still being written (mtime not stable yet)
  2. Skip if its content hash matches the last successful run (unchanged)
  3. If no config exists yet, or its columns changed since setup -> flag it
     as pending (someone needs to map it via mapping_ui.py) and skip
  4. Otherwise, apply the saved config: map columns, filter rows,
     write cleaned output (+ optional template export), archive original
"""
import argparse
import sys
import time
import traceback
import yaml
from pathlib import Path

import processing
import pending
import state

CONFIG_PATH = "config.yaml"


def load_config():
    with open(CONFIG_PATH) as f:
        return yaml.safe_load(f)


def ensure_folders(cfg):
    for key in ("input_folder", "output_folder", "configs_folder",
                "pending_folder", "logs_folder"):
        Path(cfg[key]).mkdir(parents=True, exist_ok=True)
    if cfg.get("archive_folder"):
        Path(cfg["archive_folder"]).mkdir(parents=True, exist_ok=True)


def load_file_config(configs_folder, filename):
    path = Path(configs_folder) / f"{filename}.yaml"
    if not path.exists():
        return None
    return yaml.safe_load(path.read_text())


def process_one_file(path, cfg, log):
    filename = path.name
    print(f"[{filename}] processing...")

    df = processing.read_file(path)
    file_config = load_file_config(cfg["configs_folder"], filename)
    cleaned = processing.process_dataframe(df, file_config)

    output_path = Path(cfg["output_folder"]) / f"{path.stem}_cleaned.csv"
    cleaned.to_csv(output_path, index=False)
    print(f"[{filename}] wrote {output_path} ({len(cleaned)} rows)")

    template_cfg = cfg.get("template", {})
    if template_cfg.get("enabled") and template_cfg.get("name") == "facebook":
        fb_df = processing.apply_facebook_template(cleaned)
        if fb_df is not None:
            fb_path = Path(cfg["output_folder"]) / f"{path.stem}_facebook.csv"
            fb_df.to_csv(fb_path, index=False)
            print(f"[{filename}] wrote {fb_path} ({len(fb_df)} rows)")

    current_hash = state.file_hash(path)
    state.mark_processed(log, filename, current_hash)

    archive_folder = cfg.get("archive_folder")
    if archive_folder:
        archive_path = Path(archive_folder) / filename
        path.rename(archive_path)
        print(f"[{filename}] archived to {archive_path}")

    pending.clear(cfg["pending_folder"], filename)


def run_cycle(cfg):
    input_folder = Path(cfg["input_folder"])
    log_path = Path(cfg["logs_folder"]) / "processed_log.json"
    log = state.load_log(log_path)

    valid_extensions = {".csv", ".xlsx", ".xls"}
    files = [p for p in input_folder.iterdir()
             if p.is_file() and p.suffix.lower() in valid_extensions]
    if not files:
        print("No files in input folder.")
        return

    for path in files:
        filename = path.name
        try:
            if not state.is_stable(path, cfg["debounce_seconds"]):
                print(f"[{filename}] still changing, skipping this cycle")
                continue

            current_hash = state.file_hash(path)
            if state.already_processed(log, filename, current_hash):
                continue  # unchanged since last successful run

            file_config = load_file_config(cfg["configs_folder"], filename)
            current_columns = processing.read_file(path).columns.tolist()

            needs_mapping = (
                file_config is None
                or file_config.get("source_columns_at_setup") != current_columns
            )

            if needs_mapping:
                existing_pending = pending.get_status(cfg["pending_folder"], filename)
                if existing_pending is None or existing_pending["status"] == "done":
                    # either brand new, or config existed but columns drifted
                    # since it was last mapped -> ask again
                    pending.create_pending(cfg["pending_folder"], filename, current_columns)
                    print(f"[{filename}] needs mapping — flagged as pending")
                else:
                    print(f"[{filename}] awaiting/in-progress mapping, skipping")
                continue

            process_one_file(path, cfg, log)

        except Exception:
            print(f"[{filename}] ERROR:")
            traceback.print_exc()
            continue  # don't let one bad file kill the whole cycle

    state.save_log(log_path, log)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true",
                         help="Run a single cycle immediately and exit")
    args = parser.parse_args()

    cfg = load_config()
    ensure_folders(cfg)

    if args.force:
        run_cycle(cfg)
        return

    poll_interval = cfg.get("poll_interval_seconds", 15)
    print(f"Automation running. Polling every {poll_interval}s. Ctrl+C to stop.")
    try:
        while True:
            run_cycle(cfg)
            time.sleep(poll_interval)
    except KeyboardInterrupt:
        print("Stopped.")
        sys.exit(0)


if __name__ == "__main__":
    main()

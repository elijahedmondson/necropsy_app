"""Back up the study database, photographs and imported workbooks.

    py backup.py                     # back up into ./backups
    py backup.py D:\\StudyBackups     # or into somewhere else
    py backup.py --keep 30           # prune to the 30 most recent

Safe to run while the application is serving. SQLite runs in WAL mode, so
copying the .db file with a plain file copy can capture a torn database;
this uses SQLite's own backup, which takes a consistent snapshot.

Worth running on a schedule. On Windows, Task Scheduler:

    Program:   py
    Arguments: backup.py --keep 30
    Start in:  C:\\path\\to\\necropsy_app
"""
from __future__ import annotations

import argparse
import datetime
import shutil
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = Path(__import__("os").environ.get("NECROPSY_DATA_DIR", HERE / "data"))


def human(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:,.0f} {unit}" if unit == "B" else f"{n / 1:,.1f} {unit}"
        n /= 1024
    return f"{n} B"


def size_of(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def backup_database(source: Path, target: Path) -> bool:
    """Snapshot the SQLite database consistently, even while it is in use."""
    if not source.exists():
        print(f"  no database at {source}")
        return False
    con = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    try:
        dest = sqlite3.connect(target)
        try:
            con.backup(dest)
        finally:
            dest.close()
    finally:
        con.close()
    print(f"  database   {human(size_of(target))}  ->  {target.name}")
    return True


def copy_tree(source: Path, target: Path, label: str) -> None:
    if not source.exists() or not any(source.iterdir()):
        print(f"  {label:10} nothing to copy")
        return
    shutil.copytree(source, target, dirs_exist_ok=True)
    count = sum(1 for f in target.rglob("*") if f.is_file())
    print(f"  {label:10} {count} file(s), {human(size_of(target))}")


def prune(root: Path, keep: int) -> None:
    runs = sorted((d for d in root.iterdir() if d.is_dir()
                   and d.name.startswith("backup-")), reverse=True)
    for old in runs[keep:]:
        shutil.rmtree(old, ignore_errors=True)
        print(f"  pruned     {old.name}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("destination", nargs="?", default=str(HERE / "backups"),
                    help="where to write backups (default: ./backups)")
    ap.add_argument("--keep", type=int, default=0,
                    help="delete all but the N most recent backups")
    args = ap.parse_args()

    if not DATA.exists():
        print(f"No data directory at {DATA}. Has the application been run yet?")
        return 1

    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M")
    root = Path(args.destination).expanduser().resolve()
    run = root / f"backup-{stamp}"
    run.mkdir(parents=True, exist_ok=True)

    print(f"Backing up {DATA}\n        to {run}\n")
    ok = backup_database(DATA / "necropsy.db", run / "necropsy.db")
    copy_tree(DATA / "photos", run / "photos", "photos")
    copy_tree(DATA / "imports", run / "imports", "imports")

    secret = DATA / "secret_key.txt"
    if secret.exists():
        shutil.copy2(secret, run / "secret_key.txt")
        print("  secret     session key copied (keeps sign-ins valid on restore)")

    if args.keep > 0:
        prune(root, args.keep)

    print(f"\nDone. {human(size_of(run))} in {run}")
    if not ok:
        print("Warning: no database was backed up.")
        return 1
    print("\nTo restore: stop the application, then copy this folder's contents\n"
          f"back into {DATA}, replacing what is there.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

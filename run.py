"""Start the application.

    python run.py

Then open http://127.0.0.1:8000 in a browser. On the first run an administrator
account is created and its password printed once to this window.

Useful environment variables:

    NECROPSY_DATABASE_URL   point at Postgres instead of the local SQLite file
    NECROPSY_SECRET_KEY     fixed session key (set this on a shared server)
    NECROPSY_DATA_DIR       where the database, photos and uploads live
    NECROPSY_ADMIN_PASSWORD password for the first administrator account
    NECROPSY_HOST           interface to bind, default 127.0.0.1
    NECROPSY_PORT           port, default 8000
"""
from __future__ import annotations

import os
import sys


def main() -> int:
    try:
        import uvicorn
    except ModuleNotFoundError:
        print(
            "The dependencies are not installed yet. Run:\n\n"
            "    pip install -r requirements.txt\n",
            file=sys.stderr,
        )
        return 1

    host = os.environ.get("NECROPSY_HOST", "127.0.0.1")
    port = int(os.environ.get("NECROPSY_PORT", "8000"))
    reload_flag = os.environ.get("NECROPSY_RELOAD", "") == "1"

    print(f"\n  {('http://127.0.0.1:' + str(port)) if host in ('127.0.0.1', '0.0.0.0') else host}\n")
    uvicorn.run(
        "app.main:app",
        host=host,
        port=port,
        reload=reload_flag,
        log_level=os.environ.get("NECROPSY_LOG_LEVEL", "info"),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

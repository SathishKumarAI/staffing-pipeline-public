"""Copy your databases into the container's volume, once.

    docker compose --profile seed run --rm seed

Copies `pipeline.db` and `crm-import.db` from the folder mounted at the first
argument into the second, with SQLite's backup API, so a file another process
has open is copied whole. **A file already in the volume is left alone**: the
volume is the container's own copy from then on, and re-seeding would throw
away every role and task the daily read wrote there. Delete the volume to
start again (`docker compose down -v`).
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path


def seed(src: Path, dst: Path) -> list[str]:
    done = []
    for name in ("pipeline.db", "crm-import.db"):
        if not (src / name).is_file():
            done.append(f"{name}: not in {src}, skipped")
        elif (dst / name).exists():
            done.append(f"{name}: already in the volume, left alone")
        else:
            with sqlite3.connect(f"file:{src / name}?mode=ro", uri=True) as a, \
                    sqlite3.connect(dst / name) as b:
                a.backup(b)
            done.append(f"{name}: copied")
    return done


if __name__ == "__main__":
    print("\n".join(seed(Path(sys.argv[1]), Path(sys.argv[2]))))

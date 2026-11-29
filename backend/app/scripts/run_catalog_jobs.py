"""Catalog lookup-job sweep seam (row 321).

The compose `jobs` service (app/scripts/scheduler.py) runs
this every minute; it also runs standalone as a one-shot:

    python -m app.scripts.run_catalog_jobs

Lookup jobs execute on threads inside API workers; a
recycled worker orphans its jobs mid-flight (queued forever,
or running forever). The sweep respawns stuck queued jobs
and fails stale running ones — see
app.modules.catalog.jobs.sweep. Quiet no-op when nothing is
stuck.
"""

from app.core.db import SessionLocal
from app.modules.catalog import jobs


def run(db) -> str:
    return jobs.sweep(db)


def main() -> None:
    with SessionLocal() as db:
        print(run(db))


if __name__ == "__main__":
    main()

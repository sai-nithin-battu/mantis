"""Apply job-database migrations, then exit.

Two processes take the same file lock inside ``ensure_schema``. The desk
SQLite file used by ``POST /api/audit`` is not opened.
"""

from __future__ import annotations

from app.persistence.session import ensure_schema


def main() -> None:
    ensure_schema()


if __name__ == "__main__":
    main()

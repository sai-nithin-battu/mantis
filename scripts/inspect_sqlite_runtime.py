"""Print SQLite linkage and related runtime facts from inside the demo image."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path


def _maps() -> list[str]:
    lines = Path("/proc/self/maps").read_text(encoding="utf-8").splitlines()
    return [line for line in lines if "sqlite" in line.lower() or "sqlcipher" in line.lower()]


def main() -> None:
    print(f"uid={os.getuid()} gid={os.getgid()} euid={os.geteuid()}")
    print(f"python_sqlite_version={sqlite3.sqlite_version}")
    print(f"sqlite3_module={sqlite3.__file__}")
    connection = sqlite3.connect(":memory:")
    options = [row[0] for row in connection.execute("PRAGMA compile_options")]
    print("compile_options=" + ",".join(options))
    print(f"compile_fts5={any('FTS5' in item for item in options)}")
    print(f"compile_session={any('SESSION' in item for item in options)}")
    try:
        modules = [row[0] for row in connection.execute("SELECT name FROM pragma_module_list")]
        print("module_list=" + ",".join(modules))
    except sqlite3.Error as exc:
        print(f"module_list_error={type(exc).__name__}:{exc}")
    try:
        connection.execute("CREATE VIRTUAL TABLE probe_fts USING fts5(content)")
        print("fts5_create=available")
    except sqlite3.Error as exc:
        print(f"fts5_create={type(exc).__name__}:{exc}")
    try:
        connection.execute("SELECT sqlite3_changeset_apply")
        print("session_sql_name=present")
    except sqlite3.Error as exc:
        print(f"session_sql_name={type(exc).__name__}:{exc}")
    try:
        connection.execute("SELECT load_extension('mantis-missing-extension')")
        print("load_extension=callable")
    except sqlite3.Error as exc:
        print(f"load_extension={type(exc).__name__}:{exc}")
    print("maps_after_stdlib_sqlite:")
    for line in _maps():
        print(line)

    from sqlalchemy import create_engine, text

    engine = create_engine("sqlite:///:memory:", future=True)
    with engine.connect() as handle:
        handle.execute(text("SELECT 1"))
        print("sqlalchemy_sqlite=opened")
    print("maps_after_sqlalchemy:")
    for line in _maps():
        print(line)

    status = Path("/proc/self/status").read_text(encoding="utf-8").splitlines()
    for line in status:
        if line.startswith(("Uid:", "Gid:", "CapInh:", "CapPrm:", "CapEff:", "CapBnd:", "NoNewPrivs:")):
            print(line)


if __name__ == "__main__":
    main()

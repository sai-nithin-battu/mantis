"""Optional durable audit jobs.

The desk's existing SQLite file is unchanged. This package stores jobs and
normalised audit rows. SQLite is the tested local engine. PostgreSQL is
selected with ``MANTIS_DATABASE_URL`` and is not assumed to be running.
"""

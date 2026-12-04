#!/usr/bin/env python3
"""Copy the school's SQLite tables into MongoDB without changing school.db.

Required environment variables:
  MONGODB_URI       MongoDB Atlas connection string
Optional:
  MONGODB_DATABASE  Destination database name (default: school_records)
  SQLITE_PATH       Source SQLite path (default: ./school.db)

Run from the project directory:
  python migrate_sqlite_to_mongodb.py

This script is intentionally a data-copy step only. It does NOT switch the Flask
application to MongoDB; that requires the separate application conversion.
"""
import os
import sqlite3
import sys
from collections import OrderedDict

from pymongo import MongoClient, ReplaceOne
from pymongo.errors import PyMongoError

SOURCE_DB = os.environ.get("SQLITE_PATH", os.path.join(os.path.dirname(__file__), "school.db"))
MONGO_URI = os.environ.get("MONGODB_URI", "").strip()
MONGO_DB = os.environ.get("MONGODB_DATABASE", "school_records").strip() or "school_records"
SKIP_TABLES = {"sqlite_sequence"}
BATCH_SIZE = 500


def primary_key_columns(conn, table):
    info = conn.execute(f'PRAGMA table_info("{table}")').fetchall()
    return [r[1] for r in sorted((r for r in info if r[5]), key=lambda r: r[5])]


def document_id(row, pk_columns, fallback):
    if len(pk_columns) == 1:
        return row[pk_columns[0]]
    if pk_columns:
        # Stable composite key; original columns are retained in the document.
        return "|".join(str(row[k]) for k in pk_columns)
    return f"row-{fallback}"


def copy_table(sqlite_conn, mongo_db, table):
    source_rows = sqlite_conn.execute(f'SELECT * FROM "{table}"').fetchall()
    pk_columns = primary_key_columns(sqlite_conn, table)
    collection = mongo_db[table]
    operations = []
    for number, source_row in enumerate(source_rows, 1):
        row = dict(source_row)
        row["_id"] = document_id(row, pk_columns, number)
        operations.append(ReplaceOne({"_id": row["_id"]}, row, upsert=True))
        if len(operations) >= BATCH_SIZE:
            collection.bulk_write(operations, ordered=False)
            operations = []
    if operations:
        collection.bulk_write(operations, ordered=False)
    target_count = collection.count_documents({})
    if target_count < len(source_rows):
        raise RuntimeError(
            f"Verification failed for {table}: source={len(source_rows)}, destination={target_count}"
        )
    return len(source_rows), target_count


def main():
    if not os.path.isfile(SOURCE_DB):
        print(f"ERROR: SQLite database not found: {SOURCE_DB}", file=sys.stderr)
        return 2
    if not MONGO_URI:
        print("ERROR: MONGODB_URI is not set. Do not paste the URI into chat.", file=sys.stderr)
        print("Set it as an environment variable on the computer running this script.", file=sys.stderr)
        return 2

    sqlite_conn = sqlite3.connect(f"file:{SOURCE_DB}?mode=ro", uri=True)
    sqlite_conn.row_factory = sqlite3.Row
    client = None
    try:
        client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=15000)
        client.admin.command("ping")
        mongo_db = client[MONGO_DB]
        tables = [r[0] for r in sqlite_conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ) if r[0] not in SKIP_TABLES]

        print(f"Connected to MongoDB. Destination database: {MONGO_DB}")
        print(f"Source database: {os.path.basename(SOURCE_DB)}")
        print("Copying tables (source SQLite file is opened read-only)...")
        summary = OrderedDict()
        for table in tables:
            source_count, destination_count = copy_table(sqlite_conn, mongo_db, table)
            summary[table] = (source_count, destination_count)
            print(f"  {table}: source {source_count} | MongoDB {destination_count} | verified")

        # Save a compact migration manifest without storing credentials.
        mongo_db["_migration_meta"].replace_one(
            {"_id": "sqlite_to_mongodb_v1"},
            {"_id": "sqlite_to_mongodb_v1", "source_file": os.path.basename(SOURCE_DB),
             "tables": {name: {"source_count": a, "mongo_count": b} for name, (a, b) in summary.items()},
             "status": "copied_and_count_verified"},
            upsert=True,
        )
        print("\nMigration copy and count verification completed.")
        print("IMPORTANT: Flask is still using SQLite until the application conversion is deployed.")
        return 0
    except (PyMongoError, sqlite3.Error, RuntimeError) as exc:
        print(f"ERROR: migration did not complete: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    finally:
        sqlite_conn.close()
        if client is not None:
            client.close()


if __name__ == "__main__":
    raise SystemExit(main())

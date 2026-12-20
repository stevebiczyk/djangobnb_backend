"""Snapshot and recover a quiesced Django BnB Compose database and media pair."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

import psycopg
from psycopg import sql


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def files(root):
    if not root.is_dir():
        raise ValueError("Media directory not found")
    return {p.relative_to(root).as_posix(): digest(p)
            for p in root.rglob("*") if p.is_file()}


def connect(name):
    return psycopg.connect(host=os.environ["SQL_HOST"], port=os.environ["SQL_PORT"],
                           dbname=name, user=os.environ["SQL_USER"], password=os.environ["SQL_PASSWORD"])


def tables(db):
    return [r[0] for r in db.execute(
        "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename")]


def records(name):
    result = {}
    with connect(name) as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        db.execute("SET TIME ZONE 'UTC'")
        for table in tables(db):
            # For rehearsal-size datasets. This checks content, not just row counts.
            query = sql.SQL("SELECT to_jsonb(t)::text FROM {} t ORDER BY 1").format(sql.Identifier(table))
            fingerprint = hashlib.sha256()
            rows = 0
            with db.cursor(name="verify_rows") as cursor:
                cursor.execute(query)
                for row in cursor:
                    rows += 1
                    fingerprint.update(row[0].encode() + b"\n")
            result[table] = [rows, fingerprint.hexdigest()]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["backup", "restore", "verify"])
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--target", help="New empty database in the same Compose service")
    parser.add_argument("--media", type=Path, required=True)
    args = parser.parse_args()
    source = os.environ["SQL_DATABASE"]
    role = os.environ["SQL_USER"]
    db = args.target or source
    root, media = args.snapshot.resolve(), args.media.resolve()
    if root == media or root in media.parents or media in root.parents:
        parser.error("Keep media and snapshot trees separate")
    archive = root / "database.dump"
    manifest = root / "manifest.json"
    compose = ["docker", "compose", "exec", "-T", "db"]
    if args.action == "backup":
        if args.target or not media.is_dir():
            parser.error("Use the configured source database and its media directory")
        root.mkdir(parents=True, exist_ok=False)
        before = records(source)
        if "property_property" not in before:
            raise RuntimeError("Missing Django BnB tables")
        with archive.open("xb") as stream:
            subprocess.run(compose + ["pg_dump", "-Fc", "-U", role, "-d", source],
                           stdout=stream, check=True)
        shutil.copytree(media, root / "media")
        hashes = files(media)
        if hashes != files(root / "media") or before != records(source):
            raise RuntimeError("Source changed during backup. Stop writers and retry in a new folder.")
        manifest.write_text(json.dumps(dict(source=source, dump=digest(archive),
                                           tables=before, files=hashes), indent=2))
    else:
        saved = json.loads(manifest.read_text())
        if digest(archive) != saved["dump"] or files(root / "media") != saved["files"]:
            raise RuntimeError("Backup integrity check failed")
        if args.action == "restore":
            if not args.target or db in (saved["source"], source) or media.exists():
                parser.error("Use a separate empty database and a new media path")
            with connect(db) as conn:
                if tables(conn):
                    raise RuntimeError("Refusing to overwrite a populated database")
            with archive.open("rb") as stream:
                subprocess.run(compose + ["pg_restore", "--single-transaction", "--no-owner",
                               "--no-privileges", "-U", role, "-d", db], stdin=stream, check=True)
            shutil.copytree(root / "media", media)
        if files(media) != saved["files"] or records(db) != saved["tables"]:
            raise RuntimeError("Data differs from snapshot")
    data = json.loads(manifest.read_text())
    print(args.action, "OK", len(data["tables"]), "tables",
          len(data["files"]), "media files", data["tables"]["property_property"][0], "homes")


if __name__ == "__main__":
    main()

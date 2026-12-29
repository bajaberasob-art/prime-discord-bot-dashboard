"""Single-writer, incremental PostgreSQL snapshots for ephemeral Render workers."""
import asyncio
import hashlib
import json
import logging
import os
from contextlib import closing
from pathlib import Path
import sqlite3
import ssl
import sys
import tempfile

import asyncpg

LOG = logging.getLogger("prime.snapshots")
CHUNK = 256 * 1024
WRITER_LOCK_WAIT_SECONDS = 120
WRITER_LOCK_RETRY_SECONDS = 2
MEDIA = ("data/level_card_uploads", "level_card_uploads")


def check_db(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise ValueError("SQLite integrity failure")
        db.execute("SELECT 1 FROM guild_settings LIMIT 1")


def snapshot(source, target):
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as src:
        with closing(sqlite3.connect(target)) as dest:
            src.backup(dest, pages=256)
    check_db(target)


def blocks(path):
    with path.open("rb") as stream:
        while data := stream.read(CHUNK):
            yield data


async def connect():
    url = os.environ["PRIME_BACKUP_DATABASE_URL"]
    if ":6543/" in url:
        raise ValueError("Use a session pooler or direct PostgreSQL connection")
    ctx = ssl.create_default_context(cafile=os.getenv("PRIME_CA_FILE") or None)
    return await asyncpg.connect(url, ssl=ctx, timeout=15, command_timeout=20,
                                 statement_cache_size=0)


async def acquire(c, *, wait_seconds=0, retry_seconds=WRITER_LOCK_RETRY_SECONDS):
    """Acquire the same session lock before touching any snapshot data.

    A live bot may wait for a retiring writer; seed stays fail-fast. A timeout
    never evicts the other PostgreSQL session or pretends the bot is ready.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + wait_seconds
    waiting = False
    while not await c.fetchval("SELECT pg_try_advisory_lock(801241095)"):
        remaining = deadline - loop.time()
        if remaining <= 0:
            raise RuntimeError(
                "Another PRIME writer is active. Stop the old instance before "
                "deploying; the snapshot lock was NOT bypassed."
            )
        if not waiting:
            LOG.warning("PRIME writer lock busy; waiting up to %s seconds for the old writer",
                        wait_seconds)
            waiting = True
        await asyncio.sleep(min(retry_seconds, remaining))
    if waiting:
        LOG.info("PRIME writer lock acquired after waiting")
    await c.execute("""
        CREATE SCHEMA IF NOT EXISTS prime_private;
        REVOKE ALL ON SCHEMA prime_private FROM PUBLIC;
        CREATE TABLE IF NOT EXISTS prime_private.parts (
            digest text PRIMARY KEY, payload bytea NOT NULL);
        CREATE TABLE IF NOT EXISTS prime_private.state (
            id int PRIMARY KEY, manifest text NOT NULL, saved_at timestamptz NOT NULL);
    """)


async def save(c, path, root):
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "bot.db"
        await asyncio.to_thread(snapshot, path, copy)
        files = {"bot.db": copy}
        for folder in MEDIA:
            for item in (root / folder).rglob("*"):
                if item.is_file() and not item.is_symlink() and item.resolve().is_relative_to(root.resolve()):
                    files[item.relative_to(root).as_posix()] = item
        manifest = {}
        async with c.transaction():
            known = {row[0] for row in await c.fetch("SELECT digest FROM prime_private.parts")}
            previous = await c.fetchval("SELECT manifest FROM prime_private.state WHERE id=1")
            used = {d for parts in json.loads(previous or "{}").values() for d in parts}
            for name, item in files.items():
                hashes = manifest[name] = []
                for index, data in enumerate(blocks(item)):
                    digest = hashlib.sha256(data).hexdigest()
                    hashes.append(digest)
                    used.add(digest)
                    if digest not in known:
                        await c.execute("INSERT INTO prime_private.parts VALUES ($1,$2)", digest, data)
                        known.add(digest)
                    if index % 8 == 0:
                        await asyncio.sleep(0)
            encoded = json.dumps(manifest, sort_keys=True)
            if encoded == previous:
                return
            if previous:
                await c.execute("""INSERT INTO prime_private.state
                    SELECT 2, manifest, saved_at FROM prime_private.state WHERE id=1
                    ON CONFLICT (id) DO UPDATE SET manifest=excluded.manifest,
                    saved_at=excluded.saved_at""")
            await c.execute("""INSERT INTO prime_private.state VALUES (1,$1,now())
                ON CONFLICT (id) DO UPDATE SET manifest=excluded.manifest,saved_at=now()""",
                encoded)
            if known - used:
                await c.execute("DELETE FROM prime_private.parts WHERE digest=ANY($1::text[])",
                                list(known - used))
    LOG.info("PRIME snapshot committed (%d files)", len(files))


async def restore(c, path, root, version=1):
    raw = await c.fetchval("SELECT manifest FROM prime_private.state WHERE id=$1", version)
    if not raw:
        raise RuntimeError("No PRIME snapshot. Seed the old database first.")
    manifest = json.loads(raw)
    if not manifest.get("bot.db"):
        raise ValueError("Missing database")
    if any(Path(str(path) + suffix).exists() for suffix in ("", "-wal", "-shm", "-journal")):
        raise FileExistsError("Refusing to replace local database")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        staged = []
        for name, hashes in manifest.items():
            if name == "bot.db":
                dest = path
            else:
                dest = root / name
                if not any(name.startswith(m + "/") and dest.resolve().is_relative_to(root.resolve() / m)
                           for m in MEDIA) or ".." in Path(name).parts or dest.exists():
                    raise ValueError("Unsafe or existing media path")
            part = Path(tmp) / str(len(staged))
            with part.open("xb") as out:
                for digest in hashes:
                    data = await c.fetchval("SELECT payload FROM prime_private.parts WHERE digest=$1", digest)
                    if not data or hashlib.sha256(data).hexdigest() != digest:
                        raise ValueError("Damaged PRIME snapshot")
                    out.write(data)
            if name == "bot.db":
                await asyncio.to_thread(check_db, part)
            staged.append((part, dest))
        for part, dest in staged:
            dest.parent.mkdir(parents=True, exist_ok=True)
            part.replace(dest)


async def seed(path, root):
    c = await connect()
    try:
        await acquire(c)
        if await c.fetchval("SELECT EXISTS(SELECT 1 FROM prime_private.state)"):
            raise RuntimeError("Remote snapshot already exists")
        await save(c, path, root)
        with tempfile.TemporaryDirectory() as tmp:
            await restore(c, Path(tmp) / "verify.db", Path(tmp))
        print("PRIME snapshot seeded and verified")
    finally:
        await c.close()


async def prepare_database(c, path, root):
    """Called only while holding the session's exclusive writer lock."""
    if os.getenv("PRIME_FIRST_BOOT") != "1" or await c.fetchval(
        "SELECT EXISTS(SELECT 1 FROM prime_private.state)"
    ):
        await restore(c, path, root)
        return
    if await c.fetchval("SELECT EXISTS(SELECT 1 FROM prime_private.parts)"):
        raise RuntimeError("Incomplete PRIME snapshot. Recover it before booting.")
    if any(Path(str(path) + suffix).exists() for suffix in ("", "-wal", "-shm", "-journal")):
        raise FileExistsError("Local PRIME data exists. Seed it explicitly.")
    from database import init_db
    await init_db()
    async with c.transaction():
        await save(c, path, root)
        with tempfile.TemporaryDirectory() as tmp:
            await restore(c, Path(tmp) / "verify.db", Path(tmp))
    LOG.info("PRIME first snapshot verified. Remove PRIME_FIRST_BOOT.")


async def run_protected(main, bot):
    from database import DB_NAME
    path = Path(DB_NAME)
    root = Path(__file__).resolve().parent
    c = await connect()
    lost = asyncio.Event()

    def on_termination(_connection):
        lost.set()

    try:
        c.add_termination_listener(on_termination)
        await acquire(c, wait_seconds=WRITER_LOCK_WAIT_SECONDS)
        await prepare_database(c, path, root)
        if c.is_closed() or lost.is_set():
            raise RuntimeError("PRIME writer connection lost during startup")
        lock = asyncio.Lock()

        async def persist():
            async with lock:
                if lost.is_set() or c.is_closed():
                    raise RuntimeError("PRIME writer connection is closed; cannot save")
                await save(c, path, root)

        bot.persist_guild_restore = persist
        task = asyncio.create_task(main())
        connection_lost = asyncio.create_task(lost.wait())
        try:
            while not task.done():
                done, _ = await asyncio.wait({task, connection_lost}, timeout=60,
                                             return_when=asyncio.FIRST_COMPLETED)
                if connection_lost in done:
                    raise RuntimeError("PRIME writer connection lost; stopping bot")
                if not task.done():
                    await persist()
            await task
        finally:
            connection_lost.cancel()
            await asyncio.gather(connection_lost, return_exceptions=True)
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            if not bot.is_closed():
                await bot.close()
            if not lost.is_set() and not c.is_closed():
                # Keep the advisory lock until the bot is closed and the
                # final snapshot transaction has completed.
                await persist()
            else:
                LOG.error("PRIME writer connection lost; final snapshot unavailable")
    finally:
        await c.close()


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[1] != "seed":
        raise SystemExit("python render_store.py seed /path/to/bot.db /path/to/old-project")
    asyncio.run(seed(Path(sys.argv[2]), Path(sys.argv[3])))

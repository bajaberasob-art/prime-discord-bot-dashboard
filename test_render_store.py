"""Set PRIME_TEST_DSN to a disposable, empty PostgreSQL database for integration."""
import asyncio
import os
import sqlite3
from contextlib import closing

import asyncpg
import pytest
import render_store as store


def sample(tmp_path):
    source = tmp_path / "source.db"
    with closing(sqlite3.connect(source)) as db:
        db.execute("CREATE TABLE guild_settings (id INTEGER, data BLOB)")
        db.execute("INSERT INTO guild_settings VALUES (1, randomblob(600000))")
        db.commit()
    return source


def test_wal_snapshot(tmp_path):
    source = sample(tmp_path)
    with closing(sqlite3.connect(source)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("UPDATE guild_settings SET id=88")
        db.commit()
        copy = tmp_path / "copy.db"
        store.snapshot(source, copy)
        with closing(sqlite3.connect(copy)) as restored:
            assert restored.execute("SELECT id FROM guild_settings").fetchone() == (88,)


def test_reject_invalid_db(tmp_path):
    with pytest.raises(sqlite3.Error):
        store.snapshot(tmp_path / "missing", tmp_path / "copy")
    assert not (tmp_path / "missing").exists()


@pytest.mark.skipif(not os.getenv("PRIME_TEST_DSN"), reason="needs disposable PostgreSQL")
def test_postgres(tmp_path):
    asyncio.run(roundtrip(tmp_path))


async def roundtrip(root):
    url = os.environ["PRIME_TEST_DSN"]
    c = await asyncpg.connect(url)
    other = await asyncpg.connect(url)
    try:
        assert not await c.fetchval("SELECT to_regnamespace('prime_private') IS NOT NULL")
        transaction = c.transaction()
        await transaction.start()
        await store.acquire(c)
        with pytest.raises(RuntimeError):
            await store.acquire(other)
        dest = root / "new" / "bot.db"
        with pytest.raises(RuntimeError):
            await store.restore(c, dest, dest.parent)
        source = sample(root)
        media = root / store.MEDIA[0] / "test.png"
        media.parent.mkdir(parents=True)
        media.write_bytes(b"image")
        await store.save(c, source, root)
        with closing(sqlite3.connect(source)) as db:
            db.execute("UPDATE guild_settings SET id=2")
            db.commit()
        await c.execute("ALTER TABLE prime_private.state ADD CHECK (id=1)")
        with pytest.raises(asyncpg.CheckViolationError):
            await store.save(c, source, root)
        await store.restore(c, dest, dest.parent)
        with closing(sqlite3.connect(dest)) as db:
            assert db.execute("SELECT id FROM guild_settings").fetchone() == (1,)
        assert (dest.parent / media.relative_to(root)).read_bytes() == b"image"
        with pytest.raises(FileExistsError):
            await store.restore(c, dest, dest.parent)
        await c.execute("ALTER TABLE prime_private.state DROP CONSTRAINT state_id_check")
        await store.save(c, source, root)
        await store.restore(c, root / "v2/bot.db", root / "v2")
        with closing(sqlite3.connect(root / "v2/bot.db")) as db:
            assert db.execute("SELECT id FROM guild_settings").fetchone() == (2,)
        await store.restore(c, root / "v1/bot.db", root / "v1", 2)
        await c.execute("UPDATE prime_private.parts SET payload='bad'")
        with pytest.raises(ValueError):
            await store.restore(c, root / "broken.db", root / "broken")
        assert not (root / "broken.db").exists()
        await transaction.rollback()
    finally:
        await other.close()
        await c.close()


@pytest.mark.skipif(not os.getenv("PRIME_TEST_DSN"), reason="needs disposable PostgreSQL")
def test_first_boot_and_dashboard_restore(tmp_path, monkeypatch):
    import database
    import guild_backup

    async def exercise():
        c = await asyncpg.connect(os.environ["PRIME_TEST_DSN"])
        try:
            assert not await c.fetchval("SELECT to_regnamespace('prime_private') IS NOT NULL")
            tx = c.transaction()
            await tx.start()
            await store.acquire(c)
            path = tmp_path / "new.db"
            monkeypatch.setattr(database, "DB_NAME", str(path))
            monkeypatch.setattr(database, "_db_semaphore", None)
            monkeypatch.delenv("PRIME_FIRST_BOOT", raising=False)
            with pytest.raises(RuntimeError):
                await store.prepare_database(c, path, tmp_path)
            monkeypatch.setenv("PRIME_FIRST_BOOT", "1")
            await store.prepare_database(c, path, tmp_path)
            with closing(sqlite3.connect(path)) as db:
                db.execute("INSERT INTO guild_settings(guild_id,prefix) VALUES (700,'?')")
                db.commit()
                data, _ = guild_backup.create_guild_backup(700)
                db.execute("DELETE FROM guild_settings WHERE guild_id=700")
                db.commit()
            guild_backup.restore_guild_backup(700, data)
            await store.save(c, path, tmp_path)
            restarted = tmp_path / "restart.db"
            await store.prepare_database(c, restarted, tmp_path)
            with closing(sqlite3.connect(restarted)) as db:
                assert db.execute("SELECT prefix FROM guild_settings WHERE guild_id=700").fetchone() == ("?",)
            await c.execute("UPDATE prime_private.parts SET payload='bad'")
            with pytest.raises(ValueError):
                await store.prepare_database(c, tmp_path / "damaged.db", tmp_path)
            await tx.rollback()
        finally:
            await c.close()

    asyncio.run(exercise())

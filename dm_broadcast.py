"""Guild-scoped Discord announcement subscriptions and durable delivery queue."""

import json

import aiosqlite

from database import connect


async def ensure_schema():
    async with connect() as db:
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS dm_broadcast_sources (
                guild_id INTEGER PRIMARY KEY,
                channel_id INTEGER NOT NULL,
                recipient_ids TEXT,
                all_members INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS dm_broadcast_subscribers (
                guild_id INTEGER NOT NULL,
                member_id INTEGER NOT NULL,
                subscribed INTEGER NOT NULL DEFAULT 1,
                PRIMARY KEY (guild_id, member_id)
            );
            CREATE TABLE IF NOT EXISTS dm_broadcast_campaigns (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id INTEGER NOT NULL,
                request_key TEXT NOT NULL,
                author_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                attachments TEXT NOT NULL DEFAULT '[]',
                requires_subscription INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                UNIQUE (guild_id, request_key)
            );
            CREATE TABLE IF NOT EXISTS dm_broadcast_deliveries (
                campaign_id INTEGER NOT NULL REFERENCES dm_broadcast_campaigns(id) ON DELETE CASCADE,
                member_id INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                PRIMARY KEY (campaign_id, member_id)
            );
            CREATE INDEX IF NOT EXISTS ix_dm_broadcast_pending
                ON dm_broadcast_deliveries (status, campaign_id, member_id);
            CREATE INDEX IF NOT EXISTS ix_dm_broadcast_history
                ON dm_broadcast_campaigns (guild_id, id DESC);
        """)
        await db.execute("BEGIN IMMEDIATE")
        for table, column, default in (
            ("dm_broadcast_sources", "all_members", 0),
            ("dm_broadcast_subscribers", "subscribed", 1),
            ("dm_broadcast_campaigns", "requires_subscription", 1),
        ):
            async with db.execute(f"PRAGMA table_info({table})") as cursor:
                columns = {row[1] for row in await cursor.fetchall()}
            if column not in columns:
                await db.execute(f"ALTER TABLE {table} ADD COLUMN {column} INTEGER NOT NULL DEFAULT {default}")
        await db.commit()


async def _skip_pending(db, guild_id, member_id):
    await db.execute(
        """UPDATE dm_broadcast_deliveries SET status = 'skipped'
           WHERE member_id = ? AND status = 'pending' AND campaign_id IN
               (SELECT id FROM dm_broadcast_campaigns WHERE guild_id = ?)""",
        (member_id, guild_id),
    )


async def set_subscription(guild_id, member_id, subscribed):
    async with connect() as db:
        await db.execute(
            """INSERT INTO dm_broadcast_subscribers (guild_id, member_id, subscribed)
               VALUES (?, ?, ?) ON CONFLICT(guild_id, member_id)
               DO UPDATE SET subscribed = excluded.subscribed""",
            (guild_id, member_id, subscribed),
        )
        if not subscribed:
            await _skip_pending(db, guild_id, member_id)
        await db.commit()


async def member_left(guild_id, member_id):
    async with connect() as db:
        await db.execute(
            "DELETE FROM dm_broadcast_subscribers WHERE guild_id = ? AND member_id = ? AND subscribed = 1",
            (guild_id, member_id),
        )
        await _skip_pending(db, guild_id, member_id)
        await db.commit()


async def can_receive(guild_id, member_id, *, requires_subscription):
    async with connect() as db:
        async with db.execute(
            "SELECT subscribed FROM dm_broadcast_subscribers WHERE guild_id = ? AND member_id = ?",
            (guild_id, member_id),
        ) as cursor:
            preference = await cursor.fetchone()
            return bool(preference[0]) if preference is not None else not requires_subscription


async def source_targets_all(guild_id, channel_id):
    async with connect() as db:
        async with db.execute(
            "SELECT all_members FROM dm_broadcast_sources WHERE guild_id = ? AND channel_id = ?",
            (guild_id, channel_id),
        ) as cursor:
            row = await cursor.fetchone()
            return bool(row[0]) if row is not None else None


async def set_source(guild_id, channel_id):
    async with connect() as db:
        if channel_id is None:
            await db.execute("DELETE FROM dm_broadcast_sources WHERE guild_id = ?", (guild_id,))
        else:
            await db.execute(
                """INSERT INTO dm_broadcast_sources (guild_id, channel_id, all_members) VALUES (?, ?, 1)
                   ON CONFLICT(guild_id) DO UPDATE
                   SET channel_id = excluded.channel_id, all_members = 1, recipient_ids = NULL""",
                (guild_id, channel_id),
            )
        await db.commit()


async def _campaign_status(db, guild_id):
    async with db.execute(
        """SELECT c.id, c.title, c.created_at,
                    COUNT(d.member_id) AS total,
                    COALESCE(SUM(d.status IN ('pending', 'sending')), 0) AS pending,
                    COALESCE(SUM(d.status = 'sent'), 0) AS sent,
                    COALESCE(SUM(d.status = 'blocked'), 0) AS blocked,
                    COALESCE(SUM(d.status = 'skipped'), 0) AS skipped,
                    COALESCE(SUM(d.status = 'failed'), 0) AS failed,
                    COALESCE(SUM(d.status = 'uncertain'), 0) AS uncertain,
                    COALESCE(SUM(d.status = 'cancelled'), 0) AS cancelled
             FROM (SELECT * FROM dm_broadcast_campaigns
                   WHERE guild_id = ? ORDER BY id DESC LIMIT 20) c
             LEFT JOIN dm_broadcast_deliveries d ON d.campaign_id = c.id
             GROUP BY c.id ORDER BY c.id DESC""",
        (guild_id,),
    ) as cursor:
        return [dict(row) for row in await cursor.fetchall()]


async def dashboard(guild_id):
    async with connect(aiosqlite.Row) as db:
        async with db.execute(
            "SELECT channel_id, all_members FROM dm_broadcast_sources WHERE guild_id = ?", (guild_id,)
        ) as cursor:
            source = await cursor.fetchone()
        async with db.execute(
            "SELECT COUNT(*) FROM dm_broadcast_subscribers WHERE guild_id = ? AND subscribed = 1", (guild_id,)
        ) as cursor:
            count = (await cursor.fetchone())[0]
        return {
            "source": {
                "channel_id": str(source["channel_id"]) if source else "",
                "all_members": bool(source and source["all_members"]),
            },
            "subscribers": count,
            "campaigns": await _campaign_status(db, guild_id),
        }


async def enqueue(guild_id, request_key, author_id, title, body, *,
                  recipient_ids=None, channel_id=None, attachments=()):
    async with connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        requires_subscription = True
        if channel_id is not None:
            async with db.execute(
                """SELECT all_members, recipient_ids FROM dm_broadcast_sources
                   WHERE guild_id = ? AND channel_id = ?""",
                (guild_id, channel_id),
            ) as cursor:
                source = await cursor.fetchone()
            if source is None:
                return None
            requires_subscription = not source["all_members"]
            if requires_subscription:
                recipient_ids = json.loads(source["recipient_ids"]) if source["recipient_ids"] is not None else None
            elif recipient_ids is None:
                # The setting changed while this message was being handled.
                return None
        async with db.execute(
            """INSERT INTO dm_broadcast_campaigns
                   (guild_id, request_key, author_id, title, body, attachments, requires_subscription)
               VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(guild_id, request_key) DO NOTHING
               RETURNING id""",
            (guild_id, request_key, author_id, title, body, json.dumps(attachments), requires_subscription),
        ) as cursor:
            campaign = await cursor.fetchone()
        if campaign is None:
            async with db.execute(
                "SELECT id FROM dm_broadcast_campaigns WHERE guild_id = ? AND request_key = ?",
                (guild_id, request_key),
            ) as cursor:
                return (await cursor.fetchone())["id"]
        campaign_id = campaign["id"]
        if not requires_subscription:
            await db.executemany(
                """INSERT OR IGNORE INTO dm_broadcast_deliveries (campaign_id, member_id)
                   SELECT ?, ? WHERE NOT EXISTS (
                     SELECT 1 FROM dm_broadcast_subscribers
                     WHERE guild_id = ? AND member_id = ? AND subscribed = 0
                   )""",
                ((campaign_id, member_id, guild_id, member_id) for member_id in recipient_ids),
            )
        elif recipient_ids is None:
            await db.execute(
                """INSERT INTO dm_broadcast_deliveries (campaign_id, member_id)
                   SELECT ?, member_id FROM dm_broadcast_subscribers
                   WHERE guild_id = ? AND subscribed = 1""",
                (campaign_id, guild_id),
            )
        else:
            await db.executemany(
                """INSERT INTO dm_broadcast_deliveries (campaign_id, member_id)
                   SELECT ?, member_id FROM dm_broadcast_subscribers
                   WHERE guild_id = ? AND member_id = ? AND subscribed = 1""",
                ((campaign_id, guild_id, member_id) for member_id in recipient_ids),
            )
        await db.commit()
        return campaign_id


async def claim_delivery():
    async with connect(aiosqlite.Row) as db:
        await db.execute("BEGIN IMMEDIATE")
        async with db.execute(
            """SELECT c.id, c.guild_id, c.title, c.body, c.attachments, d.member_id,
                      d.rowid AS delivery_id, c.requires_subscription
               FROM dm_broadcast_deliveries d JOIN dm_broadcast_campaigns c ON c.id = d.campaign_id
               WHERE d.status = 'pending' ORDER BY d.campaign_id, d.member_id LIMIT 1"""
        ) as cursor:
            row = await cursor.fetchone()
        if row is None:
            return None
        await db.execute(
            """UPDATE dm_broadcast_deliveries SET status = 'sending'
               WHERE campaign_id = ? AND member_id = ?""",
            (row["id"], row["member_id"]),
        )
        await db.commit()
        return dict(row)


async def finish_delivery(campaign_id, member_id, status):
    async with connect() as db:
        await db.execute(
            """UPDATE dm_broadcast_deliveries SET status = ?
               WHERE campaign_id = ? AND member_id = ? AND status = 'sending'""",
            (status, campaign_id, member_id),
        )
        await db.commit()


async def recover_interrupted():
    async with connect() as db:
        # Discord could have accepted the DM before the process stopped.
        await db.execute("UPDATE dm_broadcast_deliveries SET status = 'uncertain' WHERE status = 'sending'")
        await db.commit()


async def cancel_pending(guild_id, campaign_id):
    async with connect() as db:
        cursor = await db.execute(
            """UPDATE dm_broadcast_deliveries SET status = 'cancelled'
               WHERE status = 'pending' AND campaign_id =
                   (SELECT id FROM dm_broadcast_campaigns WHERE guild_id = ? AND id = ?)""",
            (guild_id, campaign_id),
        )
        await db.commit()
        return cursor.rowcount

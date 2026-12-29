"""Regression tests for single-writer startup and shutdown on Render."""
import asyncio
import sys
import types
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import render_store


class WriterStartupTests(unittest.IsolatedAsyncioTestCase):
    async def test_acquire_waits_for_previous_writer(self):
        connection = MagicMock()
        connection.fetchval = AsyncMock(side_effect=[False, False, True])
        connection.execute = AsyncMock()
        with patch.object(render_store.asyncio, "sleep", new=AsyncMock()) as sleep:
            await render_store.acquire(connection, wait_seconds=10)
        self.assertEqual(connection.fetchval.await_count, 3)
        self.assertEqual(sleep.await_count, 2)
        connection.execute.assert_awaited_once()

    async def test_seed_style_acquire_fails_immediately(self):
        connection = MagicMock()
        connection.fetchval = AsyncMock(return_value=False)
        connection.execute = AsyncMock()
        with self.assertRaisesRegex(RuntimeError, "Another PRIME writer"):
            await render_store.acquire(connection)
        connection.fetchval.assert_awaited_once()
        connection.execute.assert_not_awaited()

    async def test_busy_writer_times_out_without_schema_changes(self):
        connection = MagicMock()
        connection.fetchval = AsyncMock(return_value=False)
        connection.execute = AsyncMock()
        with self.assertRaisesRegex(RuntimeError, "NOT bypassed"):
            await render_store.acquire(connection, wait_seconds=0.01, retry_seconds=0.002)
        self.assertGreaterEqual(connection.fetchval.await_count, 2)
        connection.execute.assert_not_awaited()

    async def test_cancelled_wait_does_not_touch_schema(self):
        connection = MagicMock()
        connection.fetchval = AsyncMock(return_value=False)
        connection.execute = AsyncMock()
        with patch.object(render_store.asyncio, "sleep", new=AsyncMock(side_effect=asyncio.CancelledError)):
            with self.assertRaises(asyncio.CancelledError):
                await render_store.acquire(connection, wait_seconds=10)
        connection.execute.assert_not_awaited()


class ProtectedRuntimeTests(unittest.IsolatedAsyncioTestCase):
    def make_connection(self):
        connection = MagicMock()
        connection.is_closed.return_value = False
        connection.close = AsyncMock()
        connection.fetchval = AsyncMock(return_value=True)
        connection.execute = AsyncMock()
        return connection

    def make_bot(self):
        bot = MagicMock()
        bot.is_closed.return_value = False
        bot.close = AsyncMock()
        return bot

    async def test_lock_is_held_until_final_snapshot(self):
        connection = self.make_connection()
        bot = self.make_bot()
        events = []

        async def main():
            events.append("run")

        async def close_bot():
            events.append("stop")
            bot.is_closed.return_value = True

        async def persist(*args):
            events.append("snapshot")

        async def close_connection():
            events.append("release")

        bot.close.side_effect = close_bot
        connection.close.side_effect = close_connection
        with patch.dict(sys.modules, {"database": types.SimpleNamespace(DB_NAME="bot.db")}), \
             patch.object(render_store, "connect", new=AsyncMock(return_value=connection)), \
             patch.object(render_store, "prepare_database", new=AsyncMock()), \
             patch.object(render_store, "save", new=AsyncMock(side_effect=persist)):
            await render_store.run_protected(main, bot)
        self.assertEqual(events, ["run", "stop", "snapshot", "release"])

    async def test_lock_conflict_never_starts_or_restores(self):
        connection = self.make_connection()
        connection.fetchval.return_value = False
        bot = self.make_bot()
        main = AsyncMock()
        with patch.dict(sys.modules, {"database": types.SimpleNamespace(DB_NAME="bot.db")}), \
             patch.object(render_store, "connect", new=AsyncMock(return_value=connection)), \
             patch.object(render_store, "WRITER_LOCK_WAIT_SECONDS", 0), \
             patch.object(render_store, "prepare_database", new=AsyncMock()) as prepare, \
             patch.object(render_store, "save", new=AsyncMock()) as save:
            with self.assertRaisesRegex(RuntimeError, "Another PRIME writer"):
                await render_store.run_protected(main, bot)
        main.assert_not_awaited()
        prepare.assert_not_awaited()
        save.assert_not_awaited()
        connection.close.assert_awaited_once()

    async def test_connection_loss_stops_bot_and_never_saves_without_lock(self):
        connection = self.make_connection()
        bot = self.make_bot()
        stopped = asyncio.Event()

        async def main():
            try:
                connection.is_closed.return_value = True
                callback = connection.add_termination_listener.call_args.args[0]
                callback(connection)
                await asyncio.Event().wait()
            finally:
                stopped.set()

        with patch.dict(sys.modules, {"database": types.SimpleNamespace(DB_NAME="bot.db")}), \
             patch.object(render_store, "connect", new=AsyncMock(return_value=connection)), \
             patch.object(render_store, "prepare_database", new=AsyncMock()), \
             patch.object(render_store, "save", new=AsyncMock()) as save:
            with self.assertRaisesRegex(RuntimeError, "connection lost"):
                await asyncio.wait_for(render_store.run_protected(main, bot), timeout=1)
        self.assertTrue(stopped.is_set())
        bot.close.assert_awaited_once()
        save.assert_not_awaited()
        connection.close.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()

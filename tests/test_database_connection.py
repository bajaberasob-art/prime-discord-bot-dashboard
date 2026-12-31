import asyncio
import os
import unittest
from unittest.mock import AsyncMock, patch

import database


class DatabaseConnectionCancellationTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancelled_connection_setup_releases_semaphore(self):
        original_db_name = database.DB_NAME
        database.DB_NAME = f"/tmp/prime_db_cancel_{os.getpid()}.db"
        try:
            async with database.connect():
                pass

            semaphore = database._db_semaphore
            before = semaphore._value
            with patch.object(
                database,
                "_configure",
                new=AsyncMock(side_effect=asyncio.CancelledError()),
            ):
                with self.assertRaises(asyncio.CancelledError):
                    async with database.connect():
                        pass

            self.assertEqual(
                semaphore._value,
                before,
                "Cancelled connection setup must release its semaphore slot",
            )
        finally:
            database.DB_NAME = original_db_name


class DatabaseConnectionLoopTests(unittest.TestCase):
    def test_contended_gates_are_independent_across_event_loops(self):
        async def contend():
            gate = database._get_db_semaphore()
            limit = 4 if database.LOW_MEMORY else 8
            active = peak = 0

            async def worker():
                nonlocal active, peak
                async with gate:
                    active += 1
                    peak = max(peak, active)
                    await asyncio.sleep(0)
                    active -= 1

            await asyncio.gather(*(worker() for _ in range(limit * 3)))
            self.assertEqual(peak, limit)
            self.assertEqual(gate._value, limit)
            return gate

        first = asyncio.run(contend())
        second = asyncio.run(contend())
        self.assertIsNot(first, second)


if __name__ == "__main__":
    unittest.main()

"""Offline activity log check. Use the same script from either checkout with PYTHONPATH=."""
import asyncio
import statistics
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import database
import prime_ai_control as control


async def run():
    with tempfile.TemporaryDirectory() as tmp, patch.object(database, "DB_NAME", str(Path(tmp) / "ops.db")):
        await database.init_db()
        for i in range(52):
            await control.create_operation(
                guild_id=1 if i < 51 else 2, user_id=2, channel_id=3,
                request=f"طلب {i}", intent="SERVER_ACTION", skill="messages",
                steps=[dict(tool="send_message", arguments={"content": "اختبار"},
                            target={"channel_id": 3})], permissions={},
            )
        expected = await control.list_operations(1)
        assert len(expected) == 50
        assert len(await control.list_operations(1, limit=1000)) == 51
        assert len(await control.list_operations(2)) == 1
        for row in expected:
            assert int(row["guild_id"]) == 1
            assert row == await control.get_operation(row["operation_id"])
        samples = []
        with patch.object(database, "connect", wraps=database.connect) as connect:
            start = time.process_time()
            for _ in range(12):
                before = time.perf_counter()
                rows = await control.list_operations(1)
                samples.append((time.perf_counter() - before) * 1000)
                assert rows == expected
            cpu = (time.process_time() - start) * 1000 / len(samples)
            print(f"{len(rows)} records, {connect.call_count / len(samples):g} connections per list, "
                  f"{statistics.median(samples):.2f} ms median, {cpu:.2f} ms mean CPU")


if __name__ == "__main__":
    asyncio.run(run())

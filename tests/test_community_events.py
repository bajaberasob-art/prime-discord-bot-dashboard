from __future__ import annotations

import os
import unittest
from datetime import datetime, timedelta, timezone

import database
from cogs.community_events import (
    attach_event_message,
    review_rewards,
    cancel_event,
    create_event,
    ensure_community_events_schema,
    get_event,
    list_events,
    payout_event_rewards,
    toggle_event_rsvp,
)


def _upcoming_event_time() -> str:
    local_time = datetime.now(timezone(timedelta(hours=3)))
    return (local_time + timedelta(days=2)).isoformat(timespec="seconds")


class CommunityEventsStoreTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.original_db_name = database.DB_NAME
        self.db_path = "/tmp/test_prime_community_events.db"
        for suffix in ("", "-wal", "-shm"):
            path = self.db_path + suffix
            if os.path.exists(path):
                os.remove(path)
        database.DB_NAME = self.db_path
        await database.init_db()
        await ensure_community_events_schema()

    async def asyncTearDown(self) -> None:
        database.DB_NAME = self.original_db_name
        for suffix in ("", "-wal", "-shm"):
            path = self.db_path + suffix
            if os.path.exists(path):
                os.remove(path)

    async def test_capacity_waitlist_and_promotion_are_consistent(self) -> None:
        event = await create_event(
            700, "لقاء المجتمع", "لقاء مفتوح", _upcoming_event_time(),
            "Discord Stage", 1, 100,
        )
        self.assertEqual(await toggle_event_rsvp(700, event["id"], 1), ("going", 1, 0))
        self.assertEqual(await toggle_event_rsvp(700, event["id"], 2), ("waitlist", 1, 1))
        # Cancelling a waitlisted member must not promote another member.
        self.assertEqual(await toggle_event_rsvp(700, event["id"], 2), ("cancelled", 1, 0))
        self.assertEqual(await toggle_event_rsvp(700, event["id"], 3), ("waitlist", 1, 1))
        self.assertEqual(await toggle_event_rsvp(700, event["id"], 1), ("cancelled", 1, 0))
        items = await list_events(700)
        self.assertEqual(items[0]["attendees"], 1)
        self.assertEqual(items[0]["waitlisted"], 0)

    async def test_event_is_guild_scoped_and_requires_timezone(self) -> None:
        with self.assertRaises(ValueError):
            await create_event(700, "لقاء", "", (datetime.now(timezone.utc) + timedelta(days=2)).replace(tzinfo=None).isoformat(), "", 0, 100)
        event = await create_event(
            700, "لقاء المجتمع", "", _upcoming_event_time(), "", 0, 100,
        )
        self.assertIsNotNone(await get_event(700, event["id"]))
        self.assertIsNone(await get_event(701, event["id"]))
        self.assertEqual(await list_events(701), [])

    async def test_event_reward_is_paid_once_to_confirmed_attendees(self) -> None:
        event = await create_event(
            700, "فعالية المكافآت", "", (datetime.now(timezone.utc) - timedelta(days=2)).isoformat(timespec="seconds"), "", 0, 100,
        )
        await toggle_event_rsvp(700, event["id"], 10)
        await toggle_event_rsvp(700, event["id"], 11)
        await toggle_event_rsvp(700, event["id"], 12)
        await toggle_event_rsvp(700, event["id"], 12)  # cancelled RSVP must not be paid
        # New economy accounts may have a configured starting balance. Assert
        # the reward delta rather than assuming every account starts at zero.
        initial_balances = {
            user_id: (await database.get_or_create_user(user_id, 700))["balance"]
            for user_id in (10, 11, 12)
        }
        paid = await payout_event_rewards(700, event["id"], 250, 100)
        self.assertEqual(paid, 2)
        self.assertEqual(
            (await database.get_or_create_user(10, 700))["balance"],
            initial_balances[10] + 250,
        )
        self.assertEqual(
            (await database.get_or_create_user(11, 700))["balance"],
            initial_balances[11] + 250,
        )
        self.assertEqual(
            (await database.get_or_create_user(12, 700))["balance"],
            initial_balances[12],
        )
        with self.assertRaises(Exception):
            await payout_event_rewards(700, event["id"], 250, 100)
        self.assertEqual(
            (await database.get_or_create_user(10, 700))["balance"],
            initial_balances[10] + 250,
        )

    async def test_review_cannot_pay_substituted_recipient_or_other_channel(self):
        from types import SimpleNamespace as NS
        from prime_ai import agent_services as services

        event = await create_event(700, "فعالية", "", (datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
                                   "", 0, 100)
        eid = event["id"]
        await attach_event_message(700, eid, 901, 902)
        await toggle_event_rsvp(700, eid, 11)
        await toggle_event_rsvp(700, eid, 12)
        request = services.parse(f"كافئ حضور الفعالية {eid} 250")
        msg = NS(guild=NS(id=700), channel=NS(id=900))
        with self.assertRaises(services.Notice):
            await services.reward_review(msg, request)
        msg.channel.id = 901
        reviewed, summary = await services.reward_review(msg, request)
        self.assertIn("2 مستفيد", summary)
        self.assertIn("500", summary)
        await toggle_event_rsvp(700, eid, 11)
        await toggle_event_rsvp(700, eid, 13)
        initial = (await database.get_or_create_user(13, 700))["balance"]
        with self.assertRaises(ValueError):
            await payout_event_rewards(700, eid, 250, 100, expected=reviewed)
        self.assertEqual((await database.get_or_create_user(13, 700))["balance"], initial)
        current = await review_rewards(700, eid)
        self.assertEqual(await payout_event_rewards(700, eid, 250, 100, expected=current), 2)
        with self.assertRaises(ValueError):
            await payout_event_rewards(700, eid, 250, 100, expected=current)

    async def test_event_can_be_cancelled_only_once(self) -> None:
        event = await create_event(
            700, "فعالية تجريبية", "", _upcoming_event_time(), "", 0, 100,
        )
        self.assertTrue(await cancel_event(700, event["id"]))
        self.assertFalse(await cancel_event(700, event["id"]))
        self.assertEqual((await get_event(700, event["id"]))["status"], "cancelled")


if __name__ == "__main__":
    unittest.main()

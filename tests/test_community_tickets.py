import os
import io
import base64
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock
from PIL import Image
from ticket_panel_images import normalize_ticket_thumbnail, THUMBNAIL_FILENAME

import database
from cogs.community import (
    Community,
    TicketControlView,
    TicketPanelView,
    normalize_ticket_categories,
    restore_ticket_panel_views,
)


class FakeMessage:
    id = 800

    async def pin(self):
        return None


class FakeChannel:
    id = 300
    guild = SimpleNamespace(id=700)

    async def send(self, **kwargs):
        return FakeMessage()


class FakeBot:
    def __init__(self):
        self.channel = FakeChannel()
        self.views = []

    def get_channel(self, channel_id):
        return self.channel if channel_id == self.channel.id else None

    def add_view(self, view, **kwargs):
        self.views.append((view, kwargs))


class CommunityTicketTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        database.DB_NAME = "/tmp/test_community_tickets.db"
        if os.path.exists(database.DB_NAME):
            os.remove(database.DB_NAME)
        await database.init_db()

    async def test_ticket_open_pings_owner_first_and_only_selected_roles(self):
        member = SimpleNamespace(id=61)
        content, allowed = Community._ticket_open_mentions(member, {
            "ping_role_ids": ["9", "9", "12", "700", "bad"],
            "support_role_ids": ["99"],
        }, 700)
        self.assertEqual(content.splitlines(), [
            "👤 صاحب التذكرة: <@61>", "🔔 فريق الدعم: <@&9> <@&12>",
        ])
        policy = allowed.to_dict()
        self.assertEqual(policy["users"], [61])
        self.assertEqual(policy["roles"], [9, 12])
        self.assertNotIn("everyone", policy["parse"])
        no_roles, policy = Community._ticket_open_mentions(member, {
            "ping_role_ids": [], "support_role_ids": ["99"],
        }, 700)
        self.assertEqual(no_roles, "👤 صاحب التذكرة: <@61>")
        self.assertEqual(policy.to_dict()["roles"], [])
        legacy, _ = Community._ticket_open_mentions(member, {"support_role_ids": ["99"]}, 700)
        self.assertIn("<@&99>", legacy)

    async def test_ticket_card_keeps_long_details_and_stays_within_discord_limits(self):
        ticket = {"id": 515, "category_label": "الدعم العام", "subject": "س" * 200,
                  "details": "أ" * 4000, "priority": "normal", "status": "active",
                  "intake_data": {"Extra": "م" * 1000, "Other": "ب" * 1000}}
        embed = Community._ticket_embed(ticket, welcome_message="و" * 2000)
        self.assertLessEqual(len(embed), 5700)
        self.assertLessEqual(len(embed.description), 4096)
        self.assertEqual(sum(field.value.count("أ") for field in embed.fields
                             if field.name == "تكملة تفاصيل الطلب")
                         + embed.description.count("أ"), 4000)
        fields = {field.name: field.value for field in embed.fields}
        self.assertIn("صاحب التذكرة", fields["طريقة التعامل مع التذكرة"])
        self.assertIn("فريق الدعم", fields["طريقة التعامل مع التذكرة"])
        self.assertEqual(fields["الأولوية"], "🟢 عادية")
        self.assertEqual(fields["الحالة"], "🟢 قيد المعالجة")

    async def test_persistent_views_have_stable_custom_ids(self):
        categories = normalize_ticket_categories([
            {"key": "billing", "label": "دعم الشحن", "emoji": "💳"},
        ])
        panel = TicketPanelView(categories)
        controls = TicketControlView()
        self.assertEqual(
            [item.custom_id for item in panel.children],
            ["ticket:category:billing"],
        )
        self.assertEqual(
            {item.custom_id for item in controls.children},
            {
                "ticket:claim",
                "ticket:escalate",
                "ticket:close",
                "ticket:waiting-user",
                "ticket:internal-note",
                "ticket:add-member",
                "ticket:remove-member",
                "ticket:unclaim",
                "ticket:transfer",
                "ticket:delete",
            },
        )

    async def test_published_ticket_views_restore_before_discord_cache_is_ready(self):
        await database.save_ticket_panel(
            700, 300, 801, [{"key": "support", "label": "Support"}],
            mode="dropdown",
        )
        await database.save_ticket_panel(
            700, 301, 802, [{"key": "billing", "label": "Billing"}],
            mode="buttons",
        )
        await database.save_ticket_dropdown_config(
            700, 302, 803, "Support", "Help", "#5865F2", "",
        )
        await database.replace_ticket_dropdown_categories(
            700, [{"label": "General support"}],
        )
        # setup_hook runs before guild/channel cache population.
        bot = FakeBot()
        bot.get_channel = lambda _id: None
        bot.guilds = []
        await restore_ticket_panel_views(bot)
        registered = {}
        for view, kwargs in bot.views:
            self.assertTrue(view.is_persistent())
            registered.setdefault(kwargs["message_id"], set()).update(
                item.custom_id for item in view.children
            )
        self.assertIn("ticket:select:700", registered[801])
        self.assertIn("ticket:category:billing", registered[802])
        from cogs.community import PersistentDropdownTicketView
        self.assertIn(PersistentDropdownTicketView.CUSTOM_ID, registered[803])

    async def test_custom_guild_emoji_token_survives_normalization(self):
        token = "<:support_badge:400000000000000001>"
        categories = normalize_ticket_categories([
            {"key": "support", "label": "الدعم", "emoji": token},
        ])
        self.assertEqual(categories[0]["emoji"], token)
        view = __import__("cogs.community", fromlist=["TicketSelectView"]).TicketSelectView(categories, 700)
        self.assertEqual(str(view.children[0].options[0].emoji), token)

    async def test_a1_status_change_keeps_original_ticket_owner(self):
        from unittest.mock import AsyncMock
        ticket = await database.create_ticket(700, 301, 61, "support", "الدعم", "Subject", "Details", ["9"])
        await database.claim_ticket(700, ticket["id"], 77)
        it = SimpleNamespace(guild=SimpleNamespace(id=700), user=SimpleNamespace(id=88),
                             channel=SimpleNamespace(id=301, edit=AsyncMock()), response=AsyncMock())
        support = SimpleNamespace(_is_ticket_staff=lambda *_: True)
        await Community.set_ticket_status_from_interaction(support, it, "waiting_staff", preserve_claim=True)
        updated = await database.get_ticket(700, ticket["id"])
        self.assertEqual((updated["status"], updated["claimed_by"]), ("waiting_staff", 77))

    async def test_auto_close_only_targets_stale_tickets_waiting_for_the_member(self):
        tickets = {}
        for user_id, status in ((61, "active"), (62, "waiting_staff"), (63, "waiting_user")):
            ticket = await database.create_ticket(
                700, 301 + user_id, user_id, "support", "الدعم",
                "Subject", "Details", ["9"],
            )
            tickets[status] = ticket
            await database.set_ticket_status(700, ticket["id"], status)

        async with database.connect() as db:
            for ticket in tickets.values():
                await db.execute(
                    "UPDATE tickets SET waiting_since = datetime('now', '-30 minutes') WHERE guild_id = ? AND id = ?",
                    (700, ticket["id"]),
                )
            await db.commit()

        due = await database.get_tickets_due_auto_close(700, 10)
        self.assertEqual([item["id"] for item in due], [tickets["waiting_user"]["id"]])

        closed = await database.close_ticket_if_idle(
            700, tickets["waiting_user"]["id"], 999, 10, "Auto-close test",
        )
        self.assertEqual(closed["status"], "closed")
        self.assertIsNone(await database.close_ticket_if_idle(
            700, tickets["waiting_user"]["id"], 999, 10, "Repeated close",
        ))

    async def test_auto_close_loses_race_when_member_replies(self):
        ticket = await database.create_ticket(
            700, 390, 64, "support", "الدعم", "Subject", "Details", ["9"],
        )
        await database.set_ticket_status(700, ticket["id"], "waiting_user")
        async with database.connect() as db:
            await db.execute(
                "UPDATE tickets SET waiting_since = datetime('now', '-30 minutes') WHERE guild_id = ? AND id = ?",
                (700, ticket["id"]),
            )
            await db.commit()

        self.assertEqual(
            [item["id"] for item in await database.get_tickets_due_auto_close(700, 10)],
            [ticket["id"]],
        )
        await database.record_ticket_user_message(700, ticket["id"])
        closed = await database.close_ticket_if_idle(
            700, ticket["id"], 999, 10, "Auto-close test",
        )
        self.assertIsNone(closed)
        self.assertEqual((await database.get_ticket(700, ticket["id"]))["status"], "waiting_staff")

    async def test_panel_thumbnail_upload_preserve_and_remove(self):
        buffer = io.BytesIO()
        Image.new("RGBA", (500, 300), (255, 180, 0, 160)).save(buffer, format="PNG")
        thumbnail = normalize_ticket_thumbnail("data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode())
        bot = FakeBot()
        cog = Community.__new__(Community)
        cog.bot = bot
        message = FakeMessage()
        message.edit = AsyncMock()
        message.attachments = []
        bot.channel.send = AsyncMock(return_value=message)
        bot.channel.fetch_message = AsyncMock(return_value=message)
        categories = [{"key": "support", "label": "Support"}]

        panel = await cog.deploy_ticket_panel(300, categories, {"thumbnail_data": thumbnail})
        sent = bot.channel.send.await_args.kwargs
        self.assertEqual(sent["file"].filename, THUMBNAIL_FILENAME)
        self.assertEqual(sent["embed"].image.url, f"attachment://{THUMBNAIL_FILENAME}")
        self.assertEqual(panel["thumbnail_data"], thumbnail)
        self.assertEqual((await database.get_ticket_panels())[0]["thumbnail_data"], thumbnail)

        # The old image must survive unrelated database saves and old callers.
        await database.save_ticket_panel(700, 300, 800, categories)
        panel = await cog.deploy_ticket_panel(300, categories, {"message_id": 800, "channel_id": 300})
        self.assertEqual(panel["thumbnail_data"], thumbnail)
        self.assertEqual(message.edit.await_args.kwargs["attachments"][0].filename, THUMBNAIL_FILENAME)

        managed = SimpleNamespace(filename=THUMBNAIL_FILENAME)
        other = SimpleNamespace(filename="unrelated.txt")
        message.attachments = [managed, other]
        panel = await cog.deploy_ticket_panel(300, categories, {
            "message_id": 800, "channel_id": 300, "thumbnail_data": "",
        })
        self.assertFalse(panel["thumbnail_data"])
        self.assertEqual(message.edit.await_args.kwargs["attachments"], [other])
        self.assertIsNone(message.edit.await_args.kwargs["embed"].image.url)
        self.assertEqual((await database.get_ticket_panels())[0]["thumbnail_data"], "")

    async def test_deploy_panel_and_staff_kpi_helpers_persist_data(self):
        bot = FakeBot()
        cog = Community.__new__(Community)
        cog.bot = bot
        panel = await cog.deploy_ticket_panel(
            300,
            [{"key": "questions", "label": "استفسارات", "support_role_ids": ["9"]}],
        )
        self.assertEqual((panel["guild_id"], panel["message_id"]), ("700", "800"))
        self.assertEqual(len(bot.views), 1)

        ticket = await database.create_ticket(
            700, 301, 55, "questions", "استفسارات", "Help", "Need help", ["9"]
        )
        await database.claim_ticket(700, ticket["id"], 99)
        released = await database.unclaim_ticket(700, ticket["id"], 99)
        self.assertEqual((released["claimed_by"], released["status"]), (None, "waiting_staff"))
        await database.claim_ticket(700, ticket["id"], 99)
        await database.record_ticket_response(700, ticket["id"])
        await database.close_ticket(700, ticket["id"], 99, "Solved")
        await database.save_ticket_rating(ticket["id"], 700, 55, 5)
        kpis = await cog.get_staff_kpis(700)
        self.assertEqual(kpis[0]["staff_id"], 99)
        self.assertEqual(kpis[0]["avg_rating"], 5.0)

        await database.save_ticket_transcript(
            ticket["id"], 700, 301, "Billing question", "<p>Billing question</p>"
        )
        transcripts = await cog.get_ticket_transcripts(700, "Billing")
        self.assertEqual(len(transcripts), 1)
        self.assertEqual(transcripts[0]["ticket_id"], ticket["id"])


if __name__ == "__main__":
    unittest.main()
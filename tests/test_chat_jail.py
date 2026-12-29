import os
import unittest
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import discord
from discord.ext import commands

import database
from cogs.chat_jail import ChatJailCog
from cogs.command_meta import MASTER_COMMANDS_REGISTRY
from cogs.moderation import Moderation
from cogs.sanctions_voice import SanctionsVoiceCog


def command_names(cog_type):
    return [
        value.name
        for value in cog_type.__dict__.values()
        if getattr(value, "name", None)
        and value.__class__.__name__ == "Command"
    ]


class ChatJailTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        database.DB_NAME = f"/tmp/prime_chat_jail_{os.getpid()}.db"
        for suffix in ("", "-wal", "-shm"):
            try:
                os.remove(database.DB_NAME + suffix)
            except FileNotFoundError:
                pass
        database.COMMAND_CACHE.clear()
        await database.init_db()

    async def asyncTearDown(self):
        for suffix in ("", "-wal", "-shm"):
            try:
                os.remove(database.DB_NAME + suffix)
            except FileNotFoundError:
                pass

    async def test_showall_restores_only_bulk_hidden_channels_after_restart(self):
        class Channel:
            def __init__(self, guild, channel_id, visible, *, synced=False):
                self.guild = guild
                self.id = channel_id
                self.name = f"room-{channel_id}"
                self.category_id = 70 if synced else None
                self.category = None
                self.permissions_synced = synced
                self.overwrites = (
                    {} if visible is None else {guild.default_role: discord.PermissionOverwrite(view_channel=visible)}
                )
                self.set_permissions = AsyncMock(side_effect=self.apply)

            def overwrites_for(self, role):
                allow, deny = self.overwrites.get(role, discord.PermissionOverwrite()).pair()
                return discord.PermissionOverwrite.from_pair(allow, deny)

            def permissions_for(self, role):
                return discord.Permissions(view_channel=self.overwrites_for(role).view_channel is not False)

            async def apply(self, role, *, overwrite, reason):
                if overwrite is None:
                    self.overwrites.pop(role, None)
                else:
                    self.overwrites[role] = overwrite

        role = discord.Object(id=700)
        guild = SimpleNamespace(id=700, default_role=role)
        inherited, public, private, single, moved, voice, synced = [
            Channel(guild, index, visible, synced=index == 7)
            for index, visible in enumerate((None, True, False, True, True, False, None), start=1)
        ]
        category = Channel(guild, 70, None)
        new = Channel(guild, 8, False)
        guild.text_channels = [inherited, public, private, single, moved, synced]
        channels = {channel.id: channel for channel in (*guild.text_channels, category, voice, new)}
        guild.fetch_channel = AsyncMock(side_effect=channels.__getitem__)

        cog = ChatJailCog(SimpleNamespace())
        self.assertEqual(await cog._restore_bulk_visibility(guild, "before hide"), (0, 0))
        await cog._hide_channel(guild, single.id, "single")
        self.assertEqual(await cog._bulk_channel_permissions(guild, hide=True, reason="bulk"), (4, 0))
        self.assertEqual(await cog._bulk_channel_permissions(guild, hide=True, reason="retry"), (0, 0))
        public.overwrites[role].send_messages = False
        moved.category_id = 70
        category.overwrites[role] = discord.PermissionOverwrite(view_channel=False)
        guild.text_channels.append(new)

        restarted = ChatJailCog(SimpleNamespace())
        self.assertEqual(await restarted._restore_bulk_visibility(guild, "restore"), (2, 2))
        self.assertNotIn(role, inherited.overwrites)
        self.assertTrue(public.overwrites[role].view_channel)
        self.assertFalse(public.overwrites[role].send_messages)
        for channel in (private, single, moved, voice, synced, new):
            self.assertFalse(channel.overwrites[role].view_channel)
        for channel in (private, voice, new):
            channel.set_permissions.assert_not_awaited()
        self.assertEqual(await restarted._restore_bulk_visibility(guild, "retry restore"), (0, 2))

    def test_chat_jail_commands_are_unique_and_do_not_duplicate_moderation(self):
        new_names = command_names(ChatJailCog)
        moderation_names = command_names(Moderation)
        self.assertEqual(len(new_names), 27)
        self.assertEqual(len(new_names), len(set(new_names)))
        self.assertNotIn("clear", new_names)
        self.assertNotIn("slowmode", new_names)
        self.assertIn("clear", moderation_names)
        self.assertIn("slowmode", moderation_names)

    async def test_step_three_surface_has_29_names_and_stays_disjoint_from_sanctions(self):
        intents = discord.Intents.none()
        bot = commands.Bot(command_prefix="!", intents=intents)
        await bot.add_cog(Moderation(bot))
        await bot.add_cog(ChatJailCog(bot))
        registered_names = [command.name for command in bot.tree.walk_commands()]
        step_three_names = set(command_names(ChatJailCog)) | {"clear", "slowmode"}
        self.assertEqual(len(step_three_names), 29)
        self.assertEqual(len(step_three_names), len(set(step_three_names)))
        self.assertEqual(
            set(command.name for command in bot.tree.walk_commands())
            & step_three_names,
            step_three_names,
        )
        sanctions_names = command_names(SanctionsVoiceCog)
        self.assertEqual(len(sanctions_names), 25)
        self.assertEqual(len(set(sanctions_names)), 25)
        self.assertTrue(step_three_names.isdisjoint(sanctions_names))
        await bot.close()

    def test_step_three_commands_have_central_metadata(self):
        expected = set(command_names(ChatJailCog)) | {"clear", "slowmode"}
        self.assertTrue(expected.issubset(MASTER_COMMANDS_REGISTRY))
        self.assertEqual(
            MASTER_COMMANDS_REGISTRY["emergency"]["default_aliases"][0],
            "panic",
        )

    async def test_jail_and_channel_restrictions_round_trip(self):
        await database.jail_user(700, 55, 99, "[123, 456]", "solo", 8080)
        jailed = await database.get_jailed_user(700, 55)
        self.assertEqual(jailed["saved_roles"], "[123, 456]")
        self.assertEqual(jailed["private_channel_id"], 8080)

        await database.add_channel_restriction(700, 8080, 55, "write_block")
        await database.add_channel_restriction(700, 8080, 55, "hide_member")
        restrictions = await database.get_channel_restrictions(700, 8080)
        self.assertEqual(
            {row["restriction_type"] for row in restrictions},
            {"write_block", "hide_member"},
        )
        await database.add_channel_restriction(700, 8080, 55, "write_block")
        self.assertTrue(
            await database.remove_channel_restriction(700, 8080, 55, "write_block")
        )
        self.assertFalse(
            await database.remove_channel_restriction(700, 8080, 55, "write_block")
        )

        record = await database.unjail_user(700, 55)
        self.assertEqual(record["jail_type"], "solo")
        self.assertIsNone(await database.get_jailed_user(700, 55))
    async def test_jail_permission_snapshot_round_trip(self):
        snapshot = {"123": {"view_channel": True, "send_messages": None}}
        await database.jail_user(700, 55, 99, "[456]", "general", 0, json.dumps(snapshot), 8080, 777)
        record = await database.get_jailed_user(700, 55)
        self.assertEqual(json.loads(record["permission_snapshot"]), snapshot)
        self.assertEqual(record["jail_channel_id"], 8080)
        self.assertEqual(record["jail_role_id"], 777)
        self.assertEqual(len(await database.list_jailed_users(700)), 1)
        await database.update_jail_snapshot(700, 55, "{}")
        self.assertEqual((await database.get_jailed_user(700, 55))["permission_snapshot"], "{}")

    async def test_jail_member_overwrite_denies_public_channel_even_with_role_allow(self):
        member = SimpleNamespace(id=55)
        previous = discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_messages=True)
        channel = SimpleNamespace(id=123, overwrites_for=lambda _: previous, set_permissions=AsyncMock())
        await ChatJailCog._restrict_jail_channel(channel, member, 8080, "jail test")
        overwrite = channel.set_permissions.await_args.kwargs["overwrite"]
        self.assertFalse(overwrite.view_channel)
        self.assertFalse(overwrite.send_messages)
        self.assertFalse(overwrite.connect)
        self.assertTrue(overwrite.manage_messages)

    async def test_jail_channel_allows_only_jail_chat(self):
        member = SimpleNamespace(id=55)
        channel = SimpleNamespace(id=8080, overwrites_for=lambda _: discord.PermissionOverwrite(), set_permissions=AsyncMock())
        await ChatJailCog._restrict_jail_channel(channel, member, 8080, "jail test")
        overwrite = channel.set_permissions.await_args.kwargs["overwrite"]
        self.assertTrue(overwrite.view_channel)
        self.assertTrue(overwrite.send_messages)
        self.assertFalse(overwrite.connect)

    async def test_layout_storage(self):
        layout = {"main": 2, "rooms": {"2": "chat", "3": "read"}, "category": 1}
        await database.bind_jail_layout(700, layout)
        self.assertIsNone(await database.get_jail_layout(701))
        self.assertEqual(await database.get_jail_layout(700), layout)

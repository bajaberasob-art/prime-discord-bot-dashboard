import asyncio
import json
import re
import sys
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock, Mock, patch

import aiosqlite
import discord

from prime_ai import agent_brain as brain, agent_commands as cmd
from prime_ai.errors import AccessDenied

RID = "111111111111111111"
PROMPT = f"سو لي أمر .قوانين بإمبد وزر قبول يعطي <@&{RID}>"
BODY = {"title": "قوانين السيرفر", "text": "احترم الجميع", "icon": True, "button": "قبول"}


class TestCustom(unittest.IsolatedAsyncioTestCase):
    @asynccontextmanager
    async def connect(self):
        async with aiosqlite.connect(self.file) as db:
            yield db

    async def asyncSetUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "commands.db"
        self.owner = NS(id=1, bot=False, roles=[], guild_permissions=discord.Permissions.all())
        self.user = NS(id=2, pending=False, bot=False, roles=[], add_roles=AsyncMock())
        self.role = MagicMock(spec=discord.Role)
        self.role.id = int(RID)
        self.role.name = "عضو"
        self.role.permissions = discord.Permissions.none()
        self.role.is_default.return_value = self.role.managed = False
        self.role.__lt__.return_value = True
        self.guild = NS(id=3, owner_id=1, fetch_member=AsyncMock(return_value=self.owner),
                        me=NS(id=4, top_role=5, guild_permissions=discord.Permissions.all()),
                        channels=[], icon=NS(url="https://example.org/icon.png"),
                        fetch_roles=AsyncMock(return_value=[self.role]))
        self.channel = NS(id=6, guild=self.guild, send=AsyncMock())
        self.message = NS(author=self.owner, guild=self.guild, channel=self.channel,
                          content=".قوانين")
        self.interaction = NS(guild=self.guild, channel=self.channel, user=self.user)
        self.cfg = {"safety": {"enabled": True, "dry_run": False},
                    "talk_channel": {"enabled": True, "channel_id": "6", "agent_routing": True},
                    "actions": {"send_message": {"enabled": True}, "assign_role": {"enabled": True}}}
        self.utilities = NS(p1_command_conflict=AsyncMock(return_value=False))
        self.bot = NS(get_cog=Mock(return_value=self.utilities))
        self.cog = NS(bot=self.bot, _current_http_session=Mock(),
                      _take_action_rate_limits=AsyncMock(return_value=0),
                      _load_runtime_policies=AsyncMock(return_value=(
                          {"enabled": True, "allowed_channel_ids": []}, {"config": self.cfg})))
        self.ai = NS(allow_request=Mock(return_value=0), record_audit=AsyncMock(),
                     generate_response=AsyncMock(return_value=json.dumps(BODY)))
        self.runtime = NS(access_allowed=Mock(return_value=(True, "")),
                          validate_action_policy=AsyncMock(return_value={"targets": {"member": self.user}}))
        self.service = cmd.Commands(self.cog, self.connect, self.ai, self.runtime)
        self.store = self.service.store
        await self.store.init()
        self.policies = {}
        self.enterContext(patch.dict(sys.modules, {
            "database": NS(get_command_policies=AsyncMock(return_value=self.policies),
                           get_guild_settings=AsyncMock(return_value={"settings": {}})),
            "management_access": NS(management_role_ids=lambda settings: {}),
            "prime_games.game_catalog": NS(resolve_guild_shortcut=AsyncMock(return_value=None)),
        }))
        self.enterContext(patch.object(cmd, "ensure_command_policy_binding", AsyncMock()))
        self.spec = dict(cmd.parse(json.dumps(BODY), PROMPT), owner=1)

    def test_router(self):
        for route in ("CUSTOM", "EDIT_CUSTOM", "CONTINUE_CUSTOM"):
            raw = json.dumps({"route": route})
            self.assertIs(brain.parse_decision(raw, {}), brain.INVALID)
            self.assertEqual(brain.parse_decision(raw, {"send_message"}, pending=True).route, route)
        self.assertIs(brain.parse_decision(raw, {"send_message"}), brain.INVALID)

    def test_continue_command(self):
        decision = brain.parse_decision('{"route":"CONTINUE_CUSTOM"}', {"send_message"}, pending=True)
        request = brain.action_text(decision, ".قوانين", "سو لي أمر للقوانين", None, 1500)
        self.assertEqual(cmd.parse(json.dumps(dict(BODY, button="")), request)["name"], ".قوانين")
        with self.assertRaises(cmd.Notice):
            cmd.parse(json.dumps(dict(BODY, button="")), "سو أمر .قوانين وزر قبول")

    def test_template_rejects_invented_fields_and_mentions(self):
        for extra in ({"role_id": RID}, {"tool": "ban_member"}, {"icon": "yes"},
                      {"text": "@everyone"}, {"text": "x"*1501}, {"button": ""}):
            with self.assertRaises(cmd.Notice):
                cmd.parse(json.dumps({**BODY, **extra}), PROMPT)
        for prompt in (".قوانين", PROMPT+" .help", PROMPT+" <@&123456789012345678>", "بدون اسم"):
            with self.assertRaises(cmd.Notice):
                cmd.parse(json.dumps(BODY), prompt)

    async def test_draft_review_dispatch_restart_accept(self):
        await self.service.draft(self.message, PROMPT, False)
        view = self.channel.send.call_args.kwargs["view"]
        self.assertFalse(await self.store.listing(3))
        other = NS(user=self.user, channel_id=6, guild_id=3, response=AsyncMock())
        self.assertFalse(await view.interaction_check(other))
        await self.service.commit(view)
        self.message.author = self.user
        self.assertTrue(await self.service.dispatch(self.message, lambda m: True))
        sent = self.channel.send.call_args.kwargs
        self.assertEqual(sent["embed"].thumbnail.url, self.guild.icon.url)
        self.ai.generate_response.assert_awaited_once()
        old = sent["view"].children[0]
        self.service.store = cmd.Store(self.connect)
        await self.service.store.init()
        button = await cmd.Accept.from_custom_id(None, old.item, re.fullmatch(
            r"p1:join:(?P<revision>[0-9a-f]{32})", old.item.custom_id))
        self.assertIn("✅", await self.service.accept(self.interaction, button.revision))
        self.user.add_roles.assert_awaited_once()
        self.assertIs(self.user.add_roles.call_args.args[0], self.role)
        self.user.roles.append(self.role)
        await self.service.accept(self.interaction, button.revision)
        self.user.add_roles.assert_awaited_once()

    def test_reply_options_are_literal_and_bounded(self):
        option = dict(label="الشروط", text="hello {user}")
        self.assertEqual(cmd.reply_options("menu", [option]), [option])
        for mode, options in [("other", []), ("buttons", [option] * 5), ("menu", [option, option]),
                              ("menu", [dict(option, role_id=RID)]), ("buttons", [dict(option, text="@everyone")]),
                              ("menu", [dict(option, label=" ")]), ("buttons", [dict(option, text="x"*1001)])]:
            with self.subTest(mode=mode), self.assertRaises(cmd.Notice):
                cmd.reply_options(mode, options)

    async def test_reply_buttons_and_select_survive_reload_without_role_writes(self):
        self.guild.fetch_member.side_effect = lambda uid: self.user if uid == self.user.id else self.owner
        self.user.display_name = "عضو"
        self.interaction.response = AsyncMock()
        self.interaction.followup = AsyncMock()
        self.interaction.client = NS(user=self.guild.me, get_cog=lambda name: NS(custom=self.service))
        self.interaction.message = NS(author=self.guild.me)
        self.interaction.data = {"values": ["1"]}
        options = [dict(label="خيار", text="رقمك {id}"), dict(label="الاسم", text="أهلًا {user}")]
        prev = None
        for mode in ("buttons", "menu"):
            await self.store.change(3, dict(self.spec, reply_mode=mode, replies=options), prev)
            item = (await self.store.listing(3))[0]
            prev = item["revision"]
            view = cmd.command_view(item)
            self.assertTrue(view.is_persistent())
            self.assertIsInstance(view.children[0], cmd.Accept)
            control = view.children[-1]
            self.service.store = cmd.Store(self.connect)
            restored = await type(control).from_custom_id(self.interaction, control.item,
                                                           control.template.fullmatch(control.item.custom_id))
            await restored.callback(self.interaction)
            args, kwargs = self.interaction.followup.send.await_args
            self.assertTrue(kwargs["ephemeral"])
            self.assertEqual(args[0], "أهلًا عضو")
            self.user.add_roles.assert_not_awaited()
        self.interaction.data["values"] = ["-1"]
        await restored.callback(self.interaction)
        self.assertNotIn("عضو", self.interaction.followup.send.await_args.args[0])

    async def test_reply_rejects_revoked_role_and_stale_revision(self):
        self.guild.fetch_member.side_effect = lambda uid: self.user if uid == 2 else self.owner
        await self.store.change(3, dict(self.spec, allowed_roles=[RID], reply_mode="buttons",
                                        replies=[dict(label="رد", text="{id}")]), None)
        item = (await self.store.listing(3))[0]
        revision = item["revision"]
        with self.assertRaises(AccessDenied):
            await self.service.choice(self.interaction, revision, "buttons", 0)
        self.user.roles = [self.role]
        self.assertEqual(await self.service.choice(self.interaction, revision, "buttons", 0), "2")
        for mode, index in [("buttons", -1), ("buttons", 1), ("menu", 0)]:
            with self.assertRaises(cmd.Notice):
                await self.service.choice(self.interaction, revision, mode, index)
        await self.store.change(3, dict(item, enabled=False), revision)
        with self.assertRaises(cmd.Notice):
            await self.service.choice(self.interaction, revision, "buttons", 0)

    async def test_restricted_channel_blocks_dispatch_and_components(self):
        await self.store.change(3, dict(self.spec, allowed_channels=["7"], reply_mode="menu",
                                        replies=[dict(label="رد", text="نص")]), None)
        item = (await self.store.listing(3))[0]
        self.guild.fetch_member.return_value = self.user
        self.assertTrue(await self.service.dispatch(self.message, lambda msg: True))
        self.channel.send.assert_not_awaited()
        with self.assertRaises(AccessDenied):
            await self.service.choice(self.interaction, item["revision"], "menu", 0)
        with self.assertRaises(AccessDenied):
            await self.service.accept(self.interaction, item["revision"])
        self.user.add_roles.assert_not_awaited()
        self.assertTrue(cmd.can_use(item, self.user, NS(id=7)))
        self.assertFalse(cmd.can_use(item, self.user))

    async def test_plain_and_exact(self):
        item = cmd.parse(json.dumps(dict(BODY, title="", icon=False, button="")), "أنشئ .Hi")
        self.assertEqual(item["name"], ".hi")
        self.assertEqual(cmd.render(self.guild, item)["content"], BODY["text"])
        for name in ("Hi", ".Hi there", "a.Hi", ".Hi!", "/hi", "."):
            self.assertFalse(cmd.key(name))

    async def test_duplicate_and_cross_guild(self):
        results = await asyncio.gather(*(self.store.change(3, self.spec, None) for i in range(4)),
                                       return_exceptions=True)
        self.assertEqual(sum(isinstance(r, cmd.Notice) for r in results), 3)
        item = (await self.store.listing(3))[0]
        self.assertIsNone(await self.store.get(8, revision=item["revision"]))
        self.assertIsNone(await self.store.get(8, name=item["name"]))

    async def test_stale_views(self):
        await self.store.change(3, self.spec, None)
        item = (await self.store.listing(3))[0]
        await self.store.change(3, dict(item, enabled=False), item["revision"])
        with self.assertRaises(cmd.Notice):
            await self.service.accept(self.interaction, item["revision"])
        with self.assertRaises(cmd.Notice):
            await self.store.change(3, item, item["revision"], True)
        disabled = (await self.store.listing(3))[0]
        await self.store.change(3, disabled, disabled["revision"], True)
        self.assertFalse(await self.store.listing(3))

    async def test_lost_admin(self):
        await self.service.draft(self.message, PROMPT, False)
        self.guild.owner_id = 9
        self.owner.guild_permissions = discord.Permissions.none()
        with self.assertRaises(AccessDenied):
            await self.service.commit(self.channel.send.call_args.kwargs["view"])
        self.assertFalse(await self.store.listing(3))

    async def test_protected_role_or_policy(self):
        self.cfg["safety"]["protected_role_ids"] = [RID]
        with self.assertRaises(AccessDenied):
            await self.service.authorize(self.guild, self.channel, self.spec)
        self.cfg["safety"]["protected_role_ids"] = []
        self.policies["kick"] = {"allowed_roles": [int(RID)]}
        with self.assertRaises(cmd.Notice):
            await self.service.authorize(self.guild, self.channel, self.spec)

    async def test_privilege_changes(self):
        self.role.permissions = discord.Permissions(administrator=True)
        with self.assertRaises(cmd.Notice):
            await self.service.authorize(self.guild, self.channel, self.spec)
        self.role.permissions = discord.Permissions.none()
        self.guild.channels.append(NS(overwrites_for=lambda r: discord.PermissionOverwrite(manage_messages=True)))
        with self.assertRaises(cmd.Notice):
            await self.service.authorize(self.guild, self.channel, self.spec)

    async def test_pause_and_dry_run(self):
        self.cfg["safety"]["dry_run"] = True
        await self.service.draft(self.message, PROMPT, False)
        self.assertIsNone(self.channel.send.call_args.kwargs["view"])
        self.cfg["safety"]["p1_paused"] = True
        with self.assertRaises(AccessDenied):
            await self.service.authorize(self.guild, self.channel, self.spec)

    async def test_conflict_after_preview(self):
        await self.service.draft(self.message, PROMPT, False)
        self.utilities.p1_command_conflict.return_value = True
        with self.assertRaises(cmd.Notice):
            await self.service.commit(self.channel.send.call_args.kwargs["view"])
        self.assertFalse(await self.store.listing(3))

    async def test_local_literal_draft(self):
        await self.service.draft(self.message, "سوي أمر .رد يرسل «هلا {user}»", False)
        self.ai.generate_response.assert_not_awaited()
        self.assertEqual(await self.store.listing(3), [])
        await self.service.commit(self.channel.send.call_args.kwargs["view"])
        self.assertEqual((await self.store.get(3, name=".رد"))["text"], "هلا {user}")

    async def test_lookup_and_banner(self):
        self.guild.fetch_member.side_effect = lambda uid: self.user if uid == self.user.id else self.owner
        self.user.display_name = "زائر"
        options = cmd.reply_options("lookup", [dict(label="الدعم", text="هلا {user}")])
        image = "https://cdn.discordapp.com/attachments/123/456/test.png"
        await self.store.change(3, dict(self.spec, reply_mode="lookup", replies=options, banner=image), None)
        item = (await self.store.listing(3))[0]
        view = cmd.command_view(item)
        self.assertIsInstance(view.children[-1], cmd.LookupButton)
        self.assertEqual(cmd.render(self.guild, item)["embed"].image.url, image)
        with self.assertRaises(cmd.Notice):
            cmd.banner("https://cdn.discordapp.com.example.org/attachments/123/456/test.png")
        self.assertEqual(await self.service.choice(self.interaction, item["revision"], "lookup", " الدعم "), "هلا زائر")
        with self.assertRaises(cmd.Notice):
            await self.service.choice(self.interaction, item["revision"], "lookup", "missing")

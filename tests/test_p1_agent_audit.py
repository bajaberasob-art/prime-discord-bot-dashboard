import unittest
from contextlib import asynccontextmanager
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

import aiosqlite
import discord

from prime_ai import agent_audit as a, agent_brain
from prime_ai.errors import AccessDenied


def permission(**flags):
    return str(discord.Permissions(**flags).value)


def room(cid, name, category=None, *, hidden=False, kind=0):
    rules = [{"id": "11", "type": 0, "allow": "0", "deny": "1024"}] if hidden else []
    return dict(id=str(cid), name=name, position=0, type=kind, parent_id=category, permission_overwrites=rules)


class TestAudit(unittest.IsolatedAsyncioTestCase):
    @asynccontextmanager
    async def connect(self):
        async with aiosqlite.connect(":memory:") as db:
            await db.execute("CREATE TABLE ticket_panels(guild_id INT,channel_id INT,message_id INT)")
            await db.execute("INSERT INTO ticket_panels VALUES(12,100,999)")
            yield db

    async def asyncSetUp(self):
        self.client = discord.Client(intents=discord.Intents.none())
        data = dict(id="11", name="PRIME", owner_id="90", roles=[
            dict(id="11", name="@everyone", permissions=permission(view_channel=True, send_messages=True), position=0),
            dict(id="21", name="VIP", permissions="0", position=1),
            dict(id="22", name="vip", permissions="0", position=2),
            dict(id="23", name="admin", permissions=permission(administrator=True), position=3)
        ], channels=[room(12, "ticket"), room(13, "chat"), room(14, "chat"),
                     room(15, "staff", hidden=True, kind=4), room(16, "chat", 15)])
        self.real = discord.Guild(data=data, state=self.client._connection)
        self.actor = NS(id=90, guild_permissions=discord.Permissions.all())
        me = discord.Member(guild=self.real, state=self.client._connection, data={
            "user":{"id":"91","username":"PRIME","discriminator":"0","avatar":None,"bot":True},
            "roles":["23"],"flags":0})
        self.guild = NS(id=11, owner_id=90, me=me, default_role=self.real.default_role,
                        system_channel=self.real.get_channel(13), get_channel=self.real.get_channel,
                        fetch_member=AsyncMock(return_value=self.actor),
                        fetch_roles=AsyncMock(return_value=list(self.real.roles)),
                        fetch_channels=AsyncMock(return_value=list(self.real.channels)))
        self.ticket = dict(id=4, guild_id=11, channel_id=12, user_id=43, status="open")
        self.snapshot = {"revision": 12, "settings": {"welcome_channel_id": 999, "auto_role_id": 23,
                          "verified_role_id": 21, "unverified_role_id": 21}}
        self.db = NS(connect=self.connect, get_guild_settings=AsyncMock(return_value=self.snapshot),
                     get_logging_channels=AsyncMock(return_value={}), get_ticket_settings=AsyncMock(return_value={}),
                     get_ticket_categories=AsyncMock(return_value=[]), get_ticket_dropdown_categories=AsyncMock(return_value=[]),
                     get_active_tickets=AsyncMock(return_value=[self.ticket]), get_ticket_config=AsyncMock(return_value=None),
                     get_ticket_dropdown_config=AsyncMock(return_value=None), update_guild_settings=AsyncMock(),
                     get_ticket_by_channel=AsyncMock(return_value=self.ticket), SettingsConflict=ValueError)
        self.cfg = {"talk_channel":{"enabled":True, "channel_id":"13", "agent_routing":True},
                    "safety":{"enabled":True, "dry_run":False}}
        self.enterContext(patch("prime_ai_control.list_operations", AsyncMock(return_value=[])))
        self.cog = NS(bot=NS(get_cog=lambda _:None), _take_action_rate_limits=AsyncMock(return_value=0),
                      _load_runtime_policies=AsyncMock(return_value=(
                          {"enabled":True, "allowed_channel_ids":[]}, {"config":self.cfg})))
        self.ai = NS(record_audit=AsyncMock(), allow_request=Mock(return_value=0))
        self.runtime = NS(skill_policy=AsyncMock(), access_allowed=Mock(return_value=(True, "")),
                          validate_action_policy=AsyncMock(), execute_tool=AsyncMock(return_value="renamed_channel_id=14"))
        self.audit = a.Audit(self.cog, self.db, self.ai, self.runtime)
        self.source = self.guild.get_channel(13)
        self.issues, self.counts = await a.scan(self.guild, self.db)
        self.fixes = {i.fix:i for i in self.issues if i.fix}

    async def repair(self, kind, choice=0):
        return await self.audit.repair(self.guild, 90, self.source, self.fixes[kind], choice)

    def test_inventory(self):
        self.assertEqual(self.counts, (5, 4, 1))
        self.assertEqual(self.issues[0].level, 0)
        self.assertEqual(set(self.fixes), {"auto","ticket","edit_role","rename_channel","welcome"})
        self.assertEqual([i.target for i in self.issues if i.fix == "rename_channel"], [14])
        self.assertTrue(any("قسم مخفي" in i.title for i in self.issues))
        self.assertTrue(any("تعارض" in i.title for i in self.issues))
        self.assertFalse(any("لوحة التذاكر" in i.title for i in self.issues))
        self.db.update_guild_settings.assert_not_awaited()
        self.runtime.execute_tool.assert_not_awaited()

    def test_route(self):
        reads = [name for _,name in a.READS]
        for raw in ('{"route":"AUDIT","fix":"delete_role"}', '{"route":"AUDIT","id":1}'):
            self.assertIs(agent_brain.parse_decision(raw, {}, read_tools=reads), agent_brain.INVALID)
        self.assertEqual(agent_brain.parse_decision('{"route":"AUDIT"}', {}, read_tools=reads).route, "AUDIT")
        self.assertIs(agent_brain.parse_decision('{"route":"AUDIT"}', {}), agent_brain.INVALID)

    async def test_report_privacy_and_pagination(self):
        launch = a.Launch(self.audit,90,11,13)
        it = NS(user=NS(id=99),guild_id=11,channel_id=13,guild=self.guild,channel=self.source,
                response=AsyncMock(),followup=AsyncMock())
        self.assertFalse(await launch.interaction_check(it))
        it.user = self.actor
        self.assertTrue(await launch.interaction_check(it))
        await launch.show.callback(it)
        data = it.followup.send.call_args.kwargs
        self.assertTrue(data["ephemeral"])
        self.assertEqual(len(data["embed"].fields), 5)
        self.assertFalse(data["view"].forward.disabled)
        await data["view"].forward.callback(it)
        self.assertEqual(it.response.edit_message.call_args.kwargs["view"].page, 1)

    async def test_agent_stale_references_are_diagnostic_only(self):
        self.cfg.update(access={"allowed_channels": ["13"], "blocked_channels": ["13"]},
                        actions={"assign_role": {"allowed_roles": ["404"]}})
        issues = a.inspect_agent(self.cfg, self.real.roles, self.real.channels, self.guild.me,
                                 [{"name": ".help", "role_id": "555"}],
                                 [{"state": "uncertain", "source": 13, "channel": 999, "id": "abc"}],
                                 [{"name": "skill", "allowed_channels": ["808"]}])
        text = " ".join(i.title + " " + i.detail for i in issues)
        for value in ("404", "555", "999", "808", "تعارض", "مهمة تحتاج مراجعة"):
            self.assertIn(value, text)
        self.assertFalse(any(i.fix for i in issues))

    async def test_restricted_command_reports_channel_conflicts_and_missing_embed(self):
        channels = [NS(id=i, permissions_for=lambda _: NS(view_channel=True, send_messages=True,
                                                        embed_links=False)) for i in (13, 14)]
        item = dict(name=".help", title="Help", allowed_channels=["13", "14", "15"])
        issues = a.inspect_agent({"safety": {}, "access": {"blocked_channels": ["13"]}}, [], channels, self.guild.me, [item])
        text = " ".join(i.title + " " + i.detail for i in issues)
        for value in ("13", "14", "15", "embed_links", "تعارض"):
            self.assertIn(value, text)
        self.assertFalse(any(i.fix for i in issues))

    async def test_panel_checks_continue_after_ten(self):
        @asynccontextmanager
        async def panels():
            async with self.connect() as db:
                await db.executemany("INSERT INTO ticket_panels VALUES(11,13,?)", [(i,) for i in range(1, 13)])
                yield db

        self.db.connect = panels
        msg = NS(author=self.guild.me, components=[NS(children=[NS(custom_id="ticket:open")])])
        with patch.object(discord.TextChannel, "fetch_message", AsyncMock(return_value=msg)) as fetch:
            await a.scan(self.guild, self.db)
            self.assertEqual(fetch.await_count, 12)
        with patch.object(discord.TextChannel, "fetch_message", AsyncMock(side_effect=TimeoutError)):
            issues, _ = await a.scan(self.guild, self.db)
            self.assertTrue(any("جزئي" in issue.title and "12" in issue.detail for issue in issues))

    async def test_disabled_panel(self):
        self.db.get_ticket_config.return_value = {"channel_id": 13, "message_id": 99}
        component = NS(custom_id="ticket:category:help", disabled=True)
        msg = NS(author=self.guild.me, components=[NS(children=[component])])
        with patch.object(discord.TextChannel, "fetch_message", AsyncMock(return_value=msg)):
            issues, _ = await a.scan(self.guild, self.db)
        self.assertTrue(any("عناصر معطّلة" in i.title for i in issues))

    async def test_report_confirmation_chain(self):
        report = a.Report(self.audit, 90, 11, 13, issues=[self.fixes["rename_channel"]], counts=self.counts)
        it = NS(user=self.actor, guild=self.guild, guild_id=11, channel=self.source, channel_id=13,
                data={"values":["1"]}, response=AsyncMock(), followup=AsyncMock())
        await report.menu.callback(it)
        self.runtime.execute_tool.assert_not_awaited()
        confirm = it.response.send_message.call_args.kwargs["view"]
        self.assertTrue(await confirm.interaction_check(it))
        await confirm.approve.callback(it)
        await confirm.approve.callback(it)
        self.runtime.execute_tool.assert_awaited_once()
        self.assertTrue(it.followup.send.call_args.kwargs["ephemeral"])

    async def test_dry_run_blocks_repair(self):
        self.cfg["safety"]["dry_run"] = True
        with self.assertRaises(AccessDenied):
            await self.repair("welcome",14)
        self.db.update_guild_settings.assert_not_awaited()

    async def test_rebind(self):
        await self.repair("welcome",14)
        self.db.update_guild_settings.assert_awaited_once_with(11,expected_revision=12,
                                                               audit_actor=90,welcome_channel_id=14)

    async def test_disabling_clears_legacy(self):
        await self.repair("auto")
        self.db.update_guild_settings.assert_awaited_once_with(11,expected_revision=12,audit_actor=90,
                                                               member_auto_role_id=None,auto_role_id=None)

    async def test_protected(self):
        self.cfg["safety"]["protected_role_ids"] = ["23"]
        with self.assertRaises(AccessDenied):
            await self.repair("auto")
        self.db.update_guild_settings.assert_not_awaited()

    async def test_stale(self):
        self.snapshot["revision"] += 1
        with self.assertRaises(a.Changed):
            await self.repair("welcome",14)
        self.db.update_guild_settings.assert_not_awaited()

    async def test_permission_revoked(self):
        self.guild.owner_id = 7
        self.actor.guild_permissions = discord.Permissions.none()
        with self.assertRaises(AccessDenied):
            await self.repair("rename_channel")
        self.runtime.execute_tool.assert_not_awaited()

    async def test_rename(self):
        await self.repair("rename_channel")
        step = self.runtime.execute_tool.call_args.args[-1]
        self.assertEqual(step, {"tool":"rename_channel","arguments":{"channel_id":"14","name":"chat-14"}})

    async def test_pause_read_only(self):
        self.cfg["safety"]["p1_paused"] = True
        await self.audit.authorize(self.guild,90,self.source)
        with self.assertRaises(AccessDenied):
            await self.repair("rename_channel")
        self.runtime.execute_tool.assert_not_awaited()

    async def test_ticket_cover(self):
        ch = Mock(spec=discord.TextChannel,id=12,guild=self.guild,category_id=None)
        ch.parent_id = None
        ch.permissions_for.return_value = discord.Permissions(view_channel=True)
        ch.overwrites_for.side_effect = lambda who: discord.PermissionOverwrite(
            view_channel=True if who.id == 43 else None, send_messages=False)
        fresh = Mock()
        fresh.permissions_for.return_value = discord.Permissions.none()
        self.guild.fetch_channel = AsyncMock(side_effect=[ch, fresh])
        with patch.object(a,"ensure_command_policy_binding",AsyncMock()):
            await self.repair("ticket")
        kwargs = ch.set_permissions.call_args.kwargs
        self.assertFalse(kwargs["overwrite"].view_channel)
        self.assertFalse(kwargs["overwrite"].send_messages)

    async def test_no_ticket_lockout(self):
        self.guild.fetch_channel = AsyncMock(return_value=self.real.get_channel(12))
        with patch.object(a,"ensure_command_policy_binding",AsyncMock()):
            with self.assertRaises(a.Changed):
                await self.repair("ticket")

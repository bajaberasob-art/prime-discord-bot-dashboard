"""Run the real P1 policy gates over every reviewed tool with synthetic Discord objects."""
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock, patch

import discord

import prime_ai_control as control
import prime_ai_runtime as runtime
from prime_ai import agent_tools
from prime_ai.errors import AccessDenied


class PermissionMatrix(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.actor = NS(id=2, guild_permissions=discord.Permissions.all(), roles=[], top_role=9)
        self.bot_member = NS(id=3, guild_permissions=discord.Permissions.all(), roles=[], top_role=10)
        self.target = NS(id=123456789012345678, guild_permissions=discord.Permissions.none(), roles=[], top_role=1)
        self.channel = MagicMock(spec=discord.TextChannel)
        self.channel.id = self.target.id
        self.channel.category_id = self.channel.parent_id = None
        self.channel.permissions_for.side_effect = lambda member: member.guild_permissions
        role = MagicMock(id=self.target.id, managed=False, permissions=discord.Permissions.none())
        role.__lt__.return_value = True
        self.guild = NS(id=5, owner_id=1, me=self.bot_member, get_channel=lambda cid: self.channel,
                        get_role=lambda rid: role, fetch_ban=AsyncMock(return_value=NS(user=self.target)))
        self.channel.guild = self.target.guild = self.guild
        self.target.bot = False
        self.target.guild_permissions.view_channel = True
        self.bot = NS(user=self.bot_member)
        self.enterContext(patch.object(runtime.database, "get_guild_settings", AsyncMock(return_value={"settings": {}})))
        self.enterContext(patch.object(runtime, "_resolve_member", AsyncMock(return_value=self.target)))
        message = NS(channel=self.channel, author=self.bot_member)
        self.enterContext(patch.object(runtime, "_resolve_message", AsyncMock(return_value=message)))
        self.config = control.normalize_control_settings({})
        self.config["safety"].update(enabled=True, dry_run=False)
        self.config["access"] = {}

    async def check(self, tool):
        values = dict(id=str(self.target.id), integer=1, text="اختبار", enum="read_only")
        args = {key: values[kind] for key, kind in runtime.ACTION_TOOL_SCHEMAS[tool].items()
                if not kind.startswith("optional_")}
        if tool == "edit_role":
            args["name"] = "أعضاء"
        step = {"tool": tool, "arguments": args}
        return await runtime.validate_action_policy(
            self.bot, self.guild, self.actor, self.channel, step, self.config)

    async def test_all_writes_require_actor_and_bot_permissions(self):
        for tool in sorted(agent_tools.WRITES - {"summon_member", "summon_everyone"}):
            self.config["actions"][tool].update(enabled=True)
            with self.subTest(tool=tool, case="authorized"):
                self.assertEqual((await self.check(tool))["step"]["tool"], tool)
            rule = control.ACTION_REGISTRY[tool]
            for bit in [rule["discord_permission"], *rule.get("additional_discord_permissions", [])]:
                for name, member in [("requester", self.actor), ("bot", self.bot_member)]:
                    with self.subTest(tool=tool, who=name, permission=bit):
                        limited = discord.Permissions.all()
                        limited.administrator = False
                        setattr(limited, bit, False)
                        with patch.object(member, "guild_permissions", limited):
                            with self.assertRaisesRegex(AccessDenied, f"{name}_missing_{bit}"):
                                await self.check(tool)

    async def test_summon_requires_an_admin_and_one_member(self):
        self.config["actions"]["summon_member"]["enabled"] = True
        self.config["actions"]["summon_everyone"]["enabled"] = True
        with self.assertRaisesRegex(AccessDenied, "summon_target_required"):
            await self.check("summon_everyone")
        with patch.object(self.actor, "guild_permissions", discord.Permissions(manage_messages=True)):
            with self.assertRaisesRegex(AccessDenied, "summon_admin_required"):
                await self.check("summon_member")
        with patch.object(self.bot_member, "guild_permissions", discord.Permissions.none()):
            self.assertEqual((await self.check("summon_member"))["step"]["tool"], "summon_member")

    async def test_every_write_respects_disable_role_scope_and_pause(self):
        for tool in sorted(agent_tools.WRITES):
            policy = self.config["actions"][tool]
            with self.subTest(tool=tool):
                policy.update(enabled=False)
                with self.assertRaisesRegex(AccessDenied, "action_disabled"):
                    await self.check(tool)
                policy.update(enabled=True, allowed_roles=["999"])
                with self.assertRaisesRegex(AccessDenied, "action_role_denied"):
                    await self.check(tool)
                policy.update(allowed_roles=[])
                with patch.dict(self.config["safety"], p1_paused=True):
                    with self.assertRaisesRegex(AccessDenied, "p1_paused"):
                        await self.check(tool)

    async def test_every_read_respects_skill_role_and_channel(self):
        for tool in sorted(agent_tools.READS):
            skill = next(s for s in control.SKILL_CATALOG if tool in s["actions"])
            rule = dict(skill, enabled=True, required_permission=skill["permission"],
                        allowed_actions=skill["actions"], allowed_channels=[], allowed_roles=[])
            with self.subTest(tool=tool), patch.object(control, "get_skills", AsyncMock(return_value=[rule])):
                args = (self.guild.id, skill["key"], self.actor, self.channel, tool)
                self.assertEqual((await runtime.skill_policy(*args))["key"], skill["key"])
                for error, changes in [("skill_disabled", dict(enabled=False)),
                                       ("action_not_allowed", dict(allowed_actions=[])),
                                       ("skill_role_denied", dict(allowed_roles=["999"])),
                                       ("skill_channel_denied", dict(allowed_channels=["999"]))]:
                    with patch.dict(rule, changes), self.assertRaisesRegex(AccessDenied, error):
                        await runtime.skill_policy(*args)

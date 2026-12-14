import os
import tempfile
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

import database
from prime_p1_local import parse_local_intent, parse_composite
from prime_p1_services import service_intent, entry_command, service_answer
from prime_p1_preferences import parse_preference, save, get, delete, prune, RETENTION
from prime_p1_router import P1Router

A = "123456789012345678"


class ServiceTests(unittest.IsolatedAsyncioTestCase):
    def test_exact_read_and_entry_intents(self):
        self.assertEqual(service_intent("كم مستواي؟"), "level")
        self.assertEqual(service_intent("كم رصيدي"), "wallet")
        self.assertEqual(entry_command("افتح مركز الخدمات"), "apply")
        self.assertIsNone(service_intent("كم رصيد أحمد"))
        self.assertIsNone(entry_command("افتح مركز الخدمات ثم احظر أحمد"))

    async def test_moderation_help_and_permissions_are_read_only(self):
        self.assertEqual(service_intent("وش صلاحياتك"), "permissions")
        self.assertEqual(service_intent("كيف اعطي تايم"), "timeout_help")
        self.assertEqual(service_intent("كيف انظف الشات"), "clear_help")
        guild = NS(me=NS(id=1), fetch_member=AsyncMock(return_value=NS(guild_permissions=NS(manage_messages=True))))
        answer = await service_answer(guild, NS(), "permissions", None)
        self.assertIn("✅ حذف الرسائل", answer)
        self.assertIn("❌ حظر الأعضاء", answer)
        self.assertIn("/timeout", await service_answer(guild, NS(), "timeout_help", None))

    def test_voice_and_slowmode_grammar(self):
        for phrase, command, args in (
            (f"اكتم مايك <@{A}>", "vmute", A),
            (f"فك كتم المايك <@{A}>", "vunmute", A),
            (f"افصل صوتيا <@{A}>", "vkick", A),
            ("تمهل ١٠ ثواني", "slowmode", "10"),
            ("تمهل 2 دقائق", "slowmode", "120"),
            ("فك التمهل", "slowmode", "0"),
        ):
            with self.subTest(phrase=phrase):
                plan = parse_local_intent(phrase, addressed=True)
                self.assertEqual((plan.status, plan.command, plan.arguments, plan.confirm),
                                 ("ready", command, args, True))
        self.assertNotEqual(parse_local_intent(f"لا تكتم مايك <@{A}>", addressed=True).status, "ready")
        self.assertNotEqual(parse_local_intent("تمهل 999999 دقيقة", addressed=True).status, "ready")

    def test_role_actions_exact_mentions_and_confirm(self):
        role = "223456789012345678"
        give = parse_local_intent(f"عط <@{A}> رتبة <@&{role}>", addressed=True)
        take = parse_local_intent(f"اسحب رتبة <@&{role}> من <@{A}>", addressed=True)
        self.assertEqual((give.command, give.arguments, give.confirm), ("give_role", A + " " + role, True))
        self.assertEqual((take.command, take.arguments, take.confirm), ("take_role", A + " " + role, True))
        self.assertNotEqual(parse_local_intent(f"عط <@{A}> رتبة ادارة", addressed=True).status, "ready")
        self.assertNotEqual(parse_local_intent(f"لا تعط <@{A}> <@&{role}>", addressed=True).status, "ready")

    def test_channel_composite_allowlist(self):
        for phrase in ("قفل الشات ثم تمهل 10 ثواني", "تمهل 5 ثواني ثم افتح الشات", "نظف 20 ثم افتح الشات"):
            with self.subTest(phrase=phrase):
                self.assertEqual(len(parse_composite(phrase, addressed=True)), 2)
        self.assertEqual(parse_composite(f"قفل الشات ثم اطرد <@{A}>", addressed=True), ())

    def test_read_context_and_native_routes(self):
        from prime_p1_services import contextual_query, canonical_query
        self.assertEqual(contextual_query("وضح أكثر", "القوانين"), "القوانين")
        self.assertIsNone(contextual_query("اطرد فلان", "القوانين"))
        self.assertEqual(canonical_query("كم رصيدي", None), "رصيدي")
        self.assertEqual(entry_command("افتح متجر الألعاب"), "game shop")
        self.assertEqual(entry_command("اعرض بطاقة مستواي"), "rank")
        self.assertIsNone(entry_command("افتح متجر الألعاب ثم احظر العضو"))

    async def test_game_name_uses_current_enabled_catalog_and_unique_alias(self):
        from prime_p1_services import game_request, game_shortcut
        self.assertEqual(game_request("شغل لعبة مافيا"), "مافيا")
        self.assertIsNone(game_request("شغل لعبة مافيا؟"))
        rows = [{"name": "مافيا", "key": "mafia", "family": "live", "aliases": ["مافيا"], "enabled": True}]
        with patch("prime_games.game_catalog.catalog", new_callable=AsyncMock, return_value=rows), \
             patch("prime_games.game_catalog.resolve_guild_shortcut", new_callable=AsyncMock, return_value=("live", "mafia")):
            self.assertEqual(await game_shortcut(1, "مافيا"), ".مافيا")
            rows[0]["enabled"] = False
            self.assertIsNone(await game_shortcut(1, "مافيا"))
            rows[0]["enabled"] = True
            rows.append(dict(rows[0], family="party"))
            self.assertIsNone(await game_shortcut(1, "مافيا"))

    def test_unrelated_question_skips_member_iteration(self):
        from prime_p1_local import parse_named_intent
        class NeverIterate:
            def __iter__(self):
                raise AssertionError("unrelated question must not scan members")
        self.assertEqual(parse_named_intent("ما اسم السيرفر", NeverIterate()).status, "unmatched")

    async def test_self_level_uses_scoped_read(self):
        with patch("database.get_user_level", new_callable=AsyncMock, return_value={"text_level": 3, "text_xp": 150}) as read:
            answer = await service_answer(NS(id=101, chunked=False), NS(id=202), "level", AsyncMock())
        read.assert_awaited_once_with(101, 202)
        self.assertIn("150", answer)
        self.assertIn("غير متاح", answer)

    async def test_enabled_games_only(self):
        rows = [{"name": "مافيا", "enabled": True}, {"name": "Hidden", "enabled": False}]
        with patch("prime_games.game_catalog.catalog", new_callable=AsyncMock, return_value=rows) as load:
            answer = await service_answer(NS(id=101), NS(id=202), "games", AsyncMock())
        load.assert_awaited_once_with(101)
        self.assertIn("مافيا", answer)
        self.assertNotIn("Hidden", answer)

    async def test_purge_uses_original_message_boundary(self):
        router = P1Router(NS())
        original = NS(id=123456789012345678)
        utilities = NS(_execute_alias_command=AsyncMock(return_value=True))
        fresh = NS()
        with patch.object(router, "_authorize", new_callable=AsyncMock, return_value=(utilities, fresh, None)):
            self.assertTrue(await router.execute(original, parse_local_intent("نظف 10", addressed=True)))
        utilities._execute_alias_command.assert_awaited_once_with(fresh, "clear", "10", resolved_member=None, purge_before=original.id)


class PreferencesTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.old_name = database.DB_NAME
        database.DB_NAME = os.path.join(self.directory.name, "prefs.sqlite3")

    async def asyncTearDown(self):
        database.DB_NAME = self.old_name
        self.directory.cleanup()

    async def test_personal_tone_consent_scope_and_retention(self):
        from prime_p1_preferences import save_tone, get_tone
        self.assertEqual(parse_preference("تذكر أني أفضل أسلوب رسمي"), ("tone", "formal"))
        await save_tone(1, 2, "formal", now=1000)
        self.assertEqual(await get_tone(1, 2, now=1001), "formal")
        self.assertIsNone(await get_tone(2, 2, now=1001))
        self.assertIsNone(await get_tone(1, 3, now=1001))
        self.assertIsNone(await get_tone(1, 2, now=1000 + RETENTION))
        await delete(1, 2)
        self.assertIsNone(await get_tone(1, 2, now=1001))
        await save_tone(1, 2, "friendly", now=1000)
        await prune(1, enabled=False, now=1001)
        self.assertIsNone(await get_tone(1, 2, now=1001))

    async def test_preference_consent_scope_expiration_and_delete(self):
        self.assertEqual(parse_preference("تذكر أني أفضل صورة"), ("set", "image"))
        self.assertEqual(parse_preference("انس تفضيلاتي"), ("delete", None))
        self.assertIsNone(parse_preference("احفظ كل رسائلي"))
        await save(1, 2, "image", now=1000)
        self.assertEqual(await get(1, 2, now=1001), "image")
        self.assertIsNone(await get(1, 3, now=1001))
        self.assertIsNone(await get(2, 2, now=1001))
        self.assertIsNone(await get(1, 2, now=1000 + RETENTION))
        await save(1, 2, "text", now=1000)
        await delete(1, 2)
        self.assertIsNone(await get(1, 2, now=1001))
        await save(1, 2, "embed", now=1000)
        await prune(1, enabled=False, now=1001)
        self.assertIsNone(await get(1, 2, now=1001))

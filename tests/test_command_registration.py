import unittest
from types import SimpleNamespace

from command_registration import PRIME_SELECTIVE_COMMANDS, publish_command_groups, command_registration_report


class FakeCommand:
    def __init__(self, payload):
        self.payload = payload
        self.name = payload["name"]

    def to_dict(self, tree=None):
        return dict(self.payload)


class FakeRemoteCommand:
    def __init__(self, payload):
        self.payload = payload
        self.name = payload["name"]
        self.deleted = False

    async def delete(self):
        self.deleted = True

    def to_dict(self):
        return dict(self.payload)


class FakeTree:
    def __init__(self, commands, remote):
        self.commands = commands
        self.remote = remote
        self.fetch_guilds = []
        self.fetch_count = 0

    def get_commands(self):
        return list(self.commands.values())

    def get_command(self, name):
        return self.commands.get(name)

    async def fetch_commands(self, *, guild=None):
        self.fetch_count += 1
        self.fetch_guilds.append(guild)
        return self.remote


class FakeHTTP:
    def __init__(self):
        self.global_upserts = []
        self.guild_upserts = []

    async def upsert_global_command(self, app_id, payload):
        self.global_upserts.append((app_id, dict(payload)))

    async def upsert_guild_command(self, app_id, guild_id, payload):
        self.guild_upserts.append((app_id, guild_id, dict(payload)))


def payload(name, description, *, options=None):
    return {
        "name": name,
        "description": description,
        "type": 1,
        "options": options or [],
        "default_member_permissions": None,
        "dm_permission": True,
    }


class CommandRegistrationTests(unittest.IsolatedAsyncioTestCase):
    def test_application_management_children_are_published_through_manage_only(self):
        from routed_command_tree import SLASH_COMMAND_GROUPS

        children = {
            "application_form_create", "application_forms", "application_form_toggle",
            "applications_pending", "application_view", "applications_export",
        }
        self.assertLessEqual(children, SLASH_COMMAND_GROUPS["Applications"]["manage"])
        self.assertFalse(children.intersection(SLASH_COMMAND_GROUPS["Applications"]["services"]))
        self.assertFalse(children.intersection(PRIME_SELECTIVE_COMMANDS))

    def test_selective_allowlist_includes_community_application_event_and_report_commands(self):
        expected = {
            "apply", "services", "manage", "sanctions", "event_create", "events", "event_cancel",
            "event_reward", "report_member", "reports_pending", "report_view",
        }
        self.assertTrue(expected.issubset(set(PRIME_SELECTIVE_COMMANDS)))
        self.assertEqual(len(PRIME_SELECTIVE_COMMANDS), len(set(PRIME_SELECTIVE_COMMANDS)))

    def make_bot(self, local, remote):
        bot = SimpleNamespace(application_id=12345, http=FakeHTTP())
        bot.tree = FakeTree(
            {name: FakeCommand(data) for name, data in local.items()},
            [FakeRemoteCommand(data) for data in remote],
        )
        return bot

    async def test_discord_serialization_defaults_do_not_trigger_upsert(self):
        local = payload("wallet", "wallet", options=[{"name": "member", "type": 6, "description": "member", "required": False}])
        remote = payload("wallet", "wallet", options=[{"name": "member", "type": 6, "description": "member", "choices": [], "name_localizations": {}}])
        bot = self.make_bot({"wallet": local}, [remote])
        self.assertTrue(await publish_command_groups(bot, ("wallet",)))
        self.assertEqual(bot.http.global_upserts, [])
        remote["options"][0]["required"] = True
        self.assertTrue(await publish_command_groups(bot, ("wallet",)))
        self.assertEqual(len(bot.http.global_upserts), 1)

    async def test_retired_games_removed_but_other_commands_preserved(self):
        from command_registration import remove_retired_game_commands
        bot = self.make_bot({"wallet": payload("wallet", "wallet")}, [
            payload("game", "retired"), payload("mafia", "retired"), payload("wallet", "wallet")
        ])
        await remove_retired_game_commands(bot)
        self.assertEqual([cmd.name for cmd in bot.tree.remote if cmd.deleted], ["game", "mafia"])

    async def test_registration_report_is_read_only(self):
        bot = self.make_bot(
            {"game": payload("game", "new"), "rank": payload("rank", "rank")},
            [payload("game", "old"), payload("obsolete", "old")],
        )
        report = await command_registration_report(bot)
        self.assertEqual(report["missing"], ["rank"])
        self.assertEqual(report["changed"], ["game"])
        self.assertEqual(report["remote_only"], ["obsolete"])
        self.assertEqual(bot.http.global_upserts, [])
        self.assertFalse(any(command.deleted for command in bot.tree.remote))

    async def test_only_changed_requested_groups_are_upserted(self):
        game = payload("game", "ألعاب PRIME", options=[{"name": "xo"}])
        tournament = payload("tournament", "جولات البطولات", options=[{"name": "bracket"}])
        rank = payload("rank", "رتب الأعضاء")
        bot = self.make_bot(
            {"game": game, "tournament": tournament, "rank": rank},
            [
                payload("game", "ألعاب PRIME", options=[{"name": "xo"}]),
                payload("rank", "رتب الأعضاء"),
            ],
        )

        self.assertTrue(await publish_command_groups(bot, ("game", "tournament")))

        self.assertEqual(
            [item[1]["name"] for item in bot.http.global_upserts],
            ["tournament"],
        )
        self.assertEqual(bot.http.guild_upserts, [])
        self.assertEqual(bot.tree.fetch_count, 1)

    async def test_guild_specific_registration_uses_the_selected_guild(self):
        game = payload("game", "ألعاب PRIME")
        bot = self.make_bot({"game": game}, [])
        guild = SimpleNamespace(id=9876)

        self.assertTrue(await publish_command_groups(bot, ("game",), guild=guild))

        self.assertEqual(
            [(app_id, guild_id, item["name"]) for app_id, guild_id, item in bot.http.guild_upserts],
            [(12345, 9876, "game")],
        )
        self.assertEqual(bot.http.global_upserts, [])
        self.assertEqual(bot.tree.fetch_guilds, [guild])

    async def test_standalone_visual_game_command_is_upserted_without_broad_sync(self):
        musical_chairs = payload("musical_chairs", "ابدأ الكراسي الموسيقية")
        bot = self.make_bot({"musical_chairs": musical_chairs}, [])

        self.assertTrue(await publish_command_groups(bot, ("musical_chairs",)))

        self.assertEqual(
            [item[1]["name"] for item in bot.http.global_upserts],
            ["musical_chairs"],
        )
        self.assertEqual(bot.http.guild_upserts, [])
        self.assertEqual(bot.tree.fetch_count, 1)

    async def test_group_migration_only_removes_verified_obsolete_roots(self):
        manage = payload("manage", "PRIME administration")
        bot = self.make_bot({"manage": manage}, [
            payload("application_form_create", "Old form"),
            payload("service_coupon", "Old coupon"),
            payload("rank", "Unrelated"),
        ])
        bot.tree.commands["manage"].commands = [SimpleNamespace(name="application_form_create")]
        self.assertTrue(await publish_command_groups(bot, ("manage",)))
        self.assertTrue(bot.tree.remote[0].deleted)
        self.assertFalse(bot.tree.remote[1].deleted)
        self.assertFalse(bot.tree.remote[2].deleted)
        self.assertEqual([item[1]["name"] for item in bot.http.global_upserts], ["manage"])

    async def test_missing_local_group_fails_safely_without_upserting(self):
        bot = self.make_bot({}, [])

        self.assertFalse(await publish_command_groups(bot, ("game",)))
        self.assertEqual(bot.http.global_upserts, [])
        self.assertEqual(bot.tree.fetch_count, 0)


if __name__ == "__main__":
    unittest.main()

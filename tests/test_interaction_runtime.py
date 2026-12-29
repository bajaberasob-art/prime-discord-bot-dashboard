import asyncio
import unittest
from unittest.mock import AsyncMock, Mock, PropertyMock, patch
from types import SimpleNamespace

import discord

from interaction_runtime import defer_if_needed


class InteractionAcknowledgementTests(unittest.IsolatedAsyncioTestCase):
    async def test_defer_returns_true_when_acknowledged(self):
        response = Mock()
        response.is_done.return_value = False
        response.defer = AsyncMock()
        interaction = Mock()
        interaction.response = response
        interaction.guild = None
        interaction.command = None

        self.assertTrue(await defer_if_needed(interaction))
        response.defer.assert_awaited_once_with(ephemeral=False)

    async def test_defer_timeout_is_reported_as_failure(self):
        response = Mock()
        response.is_done.return_value = False

        async def slow_defer(**kwargs):
            await asyncio.sleep(2.1)

        response.defer = AsyncMock(side_effect=slow_defer)
        interaction = Mock()
        interaction.response = response
        interaction.guild = None
        interaction.command = None

        self.assertFalse(await defer_if_needed(interaction))

    async def test_already_acknowledged_interaction_does_not_defer_twice(self):
        response = Mock()
        response.is_done.return_value = True
        response.defer = AsyncMock()
        interaction = Mock()
        interaction.response = response
        interaction.guild = None
        interaction.command = None

        self.assertTrue(await defer_if_needed(interaction))
        response.defer.assert_not_awaited()

    async def test_rejected_component_ack_never_runs_check_or_callback(self):
        from interaction_runtime import guarded_view_task
        error=discord.HTTPException(SimpleNamespace(status=400,reason="Bad Request"),
                                    {"code":40060,"message":"Interaction has already been acknowledged"})
        response=SimpleNamespace(is_done=Mock(return_value=False),defer=AsyncMock(side_effect=error))
        callback=AsyncMock()
        item=SimpleNamespace(callback=callback,_refresh_state=Mock(),_run_checks=AsyncMock(return_value=True))
        view=SimpleNamespace(interaction_check=AsyncMock(return_value=True),timeout=None)
        interaction=SimpleNamespace(response=response,data={},id=42)
        await guarded_view_task(view,item,interaction)
        callback.assert_not_awaited()
        view.interaction_check.assert_not_awaited()

    async def test_rejected_modal_ack_never_runs_submission(self):
        from interaction_runtime import guarded_modal_task
        error=discord.HTTPException(SimpleNamespace(status=400,reason="Bad Request"),
                                    {"code":40060,"message":"Interaction has already been acknowledged"})
        interaction=SimpleNamespace(response=SimpleNamespace(is_done=Mock(return_value=False),
                                    defer=AsyncMock(side_effect=error)),id=43)
        modal=SimpleNamespace(_refresh_timeout=Mock(),_refresh=Mock(),on_submit=AsyncMock(),
                              interaction_check=AsyncMock(return_value=True),stop=Mock())
        await guarded_modal_task(modal,interaction,[],{})
        modal.on_submit.assert_not_awaited()
        modal.interaction_check.assert_not_awaited()

    async def test_private_followup_after_public_defer_never_edits_secret_into_public_message(self):
        from interaction_runtime import InteractionProxy

        interaction = SimpleNamespace(
            extras={"_prime_pending_public_ack": True},
            response=SimpleNamespace(send_message=AsyncMock()),
            followup=SimpleNamespace(send=AsyncMock()),
            edit_original_response=AsyncMock(),
        )
        proxy = InteractionProxy(interaction, deferred=True)
        await proxy.followup.send("secret", ephemeral=True)
        self.assertEqual(
            interaction.edit_original_response.await_args.kwargs["content"],
            "نتيجة الأمر تظهر لصاحبه هنا في القناة.",
        )
        interaction.followup.send.assert_awaited_once_with("secret", ephemeral=True)
        self.assertFalse(interaction.extras["_prime_pending_public_ack"])

    async def test_wrapped_shortcut_preserves_private_followup(self):
        from interaction_runtime import InteractionProxy

        interaction = SimpleNamespace(
            _shortcut_adapter=True,
            response=SimpleNamespace(send_message=AsyncMock()),
            followup=SimpleNamespace(send=AsyncMock()),
        )
        proxy = InteractionProxy(interaction, deferred=True)
        await proxy.response.send_message("private", ephemeral=True)
        interaction.followup.send.assert_awaited_once_with("private", ephemeral=True)

    async def test_shortcut_delivers_public_receipt_but_never_publishes_private_content(self):
        from cogs.utilities import ShortcutInteraction

        channel = SimpleNamespace(id=1, send=AsyncMock())
        message = SimpleNamespace(id=2, channel=channel, guild=SimpleNamespace(id=3), author=SimpleNamespace())
        command = SimpleNamespace(name="summon", qualified_name="channels summon")
        shortcut = ShortcutInteraction(message, command)
        self.assertEqual(shortcut.guild_id, message.guild.id)
        await shortcut.response.send_message("done")
        self.assertEqual(channel.send.await_args.args, ("done",))
        await shortcut.followup.send("protected", ephemeral=True)
        self.assertIn("/channels summon", channel.send.await_args.args[0])
        self.assertNotIn("protected", channel.send.await_args.args[0])

    async def test_policy_does_not_acknowledge_modals_or_autocomplete_as_messages(self):
        from cogs.utilities import Utilities
        from interaction_runtime import mark_modal_callback, wrap_application_command

        cog = Utilities(SimpleNamespace(tree=SimpleNamespace(), add_check=Mock()))
        cog.command_controls[3] = {}

        @discord.app_commands.command(name="test_form", description="Test form")
        @mark_modal_callback
        async def form(interaction: discord.Interaction):
            await interaction.response.send_modal(Mock())

        @discord.app_commands.command(name="test_lookup", description="Test autocomplete")
        async def lookup(interaction: discord.Interaction):
            pass

        wrap_application_command(form)
        response = SimpleNamespace(is_done=Mock(return_value=False), defer=AsyncMock(),
                                   send_modal=AsyncMock(), autocomplete=AsyncMock())
        itx = SimpleNamespace(command=form, type=discord.InteractionType.application_command,
                              guild=SimpleNamespace(id=3), guild_id=3, user=SimpleNamespace(id=2),
                              response=response, channel_id=1)
        self.assertTrue(await cog.app_command_interceptor(itx))
        await form.callback(itx)
        response.defer.assert_not_awaited()
        response.send_modal.assert_awaited_once()

        itx.command = lookup
        itx.type = discord.InteractionType.autocomplete
        self.assertTrue(await cog.app_command_interceptor(itx))
        response.defer.assert_not_awaited()
        cog.command_controls[3]["test_lookup"] = {"enabled": False}
        self.assertFalse(await cog.app_command_interceptor(itx))
        response.autocomplete.assert_awaited_once_with([])

    async def test_deferred_component_edit_updates_source_message(self):
        from interaction_runtime import InteractionProxy

        message = Mock()
        message.edit = AsyncMock(return_value="edited-message")
        response = Mock()
        response.edit_message = AsyncMock()
        interaction = Mock()
        interaction.response = response
        interaction.message = message
        interaction.followup = Mock()
        interaction.followup.edit_message = AsyncMock()

        proxy = InteractionProxy(interaction, deferred=True)
        result = await proxy.response.edit_message(content="updated", view=None)

        self.assertEqual(result, "edited-message")
        message.edit.assert_awaited_once_with(content="updated", view=None)
        interaction.followup.edit_message.assert_not_awaited()
        response.edit_message.assert_not_awaited()

    async def test_deferred_component_edit_falls_back_to_original_response(self):
        from interaction_runtime import InteractionProxy

        response = Mock()
        response.edit_message = AsyncMock()
        interaction = Mock()
        interaction.response = response
        interaction.message = None
        interaction.followup = Mock()
        interaction.followup.edit_message = AsyncMock()
        interaction.edit_original_response = AsyncMock(return_value="original-edited")

        proxy = InteractionProxy(interaction, deferred=True)
        result = await proxy.response.edit_message(content="updated")

        self.assertEqual(result, "original-edited")
        interaction.edit_original_response.assert_awaited_once_with(content="updated")
        interaction.followup.edit_message.assert_not_awaited()

    async def test_ephemeral_component_edit_uses_webhook_not_channel_endpoint(self):
        from interaction_runtime import InteractionProxy

        message = SimpleNamespace(flags=SimpleNamespace(ephemeral=True), edit=AsyncMock())
        interaction = SimpleNamespace(
            message=message, response=Mock(), followup=Mock(),
            edit_original_response=AsyncMock(return_value="private-edited"),
        )
        proxy = InteractionProxy(interaction, deferred=True)
        result = await proxy.response.edit_message(embed="catalog", view="updated")
        self.assertEqual(result, "private-edited")
        message.edit.assert_not_awaited()
        interaction.edit_original_response.assert_awaited_once_with(embed="catalog", view="updated")

    async def test_actual_service_button_opens_modal_without_prior_ack(self):
        from cogs.applications import ApplicationServiceButton, ApplicationSubmissionModal
        from interaction_runtime import guarded_view_task

        form = {"id": 1, "name": "VIP", "enabled": True, "accepted_role_id": 900,
                "service": {"kind": "role_sale", "payment": {"method": "free"}},
                "questions": [{"key": "note", "label": "Notes", "style": "short",
                               "required": False, "max_length": 100}]}
        button = ApplicationServiceButton(form)
        role = object()
        response = SimpleNamespace(is_done=Mock(return_value=False), defer=AsyncMock(), send_modal=AsyncMock())
        interaction = SimpleNamespace(guild_id=7, guild=SimpleNamespace(me=object(), get_role=Mock(return_value=role)),
                                      user=SimpleNamespace(id=8, roles=[]), data={}, response=response, followup=Mock())
        item = SimpleNamespace(callback=button.callback, _refresh_state=Mock(), _run_checks=AsyncMock(return_value=True))
        view = SimpleNamespace(interaction_check=AsyncMock(return_value=True), timeout=None)
        with patch("cogs.applications.get_service_checkout", new=AsyncMock(return_value=(form, False, {}))) as checkout, \
             patch("cogs.applications.safe_sale_role", return_value=True):
            await guarded_view_task(view, item, interaction)
        checkout.assert_awaited_once_with(7, 1, 8)
        response.defer.assert_not_awaited()
        response.send_modal.assert_awaited_once()
        self.assertIsInstance(response.send_modal.await_args.args[0], ApplicationSubmissionModal)

    async def test_catalog_category_selection_updates_ephemeral_view(self):
        from cogs.applications import ApplicationFormsView
        from interaction_runtime import guarded_view_task

        form = {"id": 1, "name": "VIP", "description": "", "service": {
            "kind": "role_sale", "category": "Roles", "payment": {"method": "free"}}}
        view = ApplicationFormsView([form], guild_id=7, user_id=8)
        select = next(child for child in view.children if isinstance(child, discord.ui.Select))
        response = SimpleNamespace(is_done=Mock(return_value=False), defer=AsyncMock())
        message = SimpleNamespace(flags=SimpleNamespace(ephemeral=True), edit=AsyncMock())
        interaction = SimpleNamespace(guild_id=7, guild=None, user=SimpleNamespace(id=8),
                                      response=response, followup=Mock(), message=message, data={},
                                      edit_original_response=AsyncMock())
        item = SimpleNamespace(callback=select.callback, _refresh_state=Mock(), _run_checks=AsyncMock(return_value=True))
        with patch.object(type(select), "values", new_callable=PropertyMock, return_value=["1"]):
            await guarded_view_task(view, item, interaction)
        response.defer.assert_awaited_once_with(ephemeral=False)
        message.edit.assert_not_awaited()
        interaction.edit_original_response.assert_awaited_once()
        self.assertIs(interaction.edit_original_response.await_args.kwargs["view"], view)
        self.assertEqual([form["id"] for form in view.forms], [1])

    async def test_service_modal_guard_acknowledges_privately(self):
        from cogs.applications import ApplicationSubmissionModal
        from interaction_runtime import guarded_modal_task

        form = {"id": 1, "name": "VIP", "questions": [{"key": "note", "label": "Notes",
                "style": "short", "required": False, "max_length": 100}]}
        modal = ApplicationSubmissionModal(form)
        response = SimpleNamespace(is_done=Mock(return_value=False), defer=AsyncMock())
        interaction = SimpleNamespace(response=response, followup=Mock())
        with patch.object(modal, "_refresh"), patch.object(modal, "_refresh_timeout"), \
             patch.object(modal, "interaction_check", new=AsyncMock(return_value=True)), \
             patch.object(modal, "on_submit", new=AsyncMock()):
            await guarded_modal_task(modal, interaction, [], {})
            modal.on_submit.assert_awaited_once()
        response.defer.assert_awaited_once_with(ephemeral=True, thinking=True)

    async def test_unacknowledged_component_edit_uses_initial_response(self):
        from interaction_runtime import InteractionProxy

        response = Mock()
        response.edit_message = AsyncMock(return_value="initial-edited")
        interaction = Mock()
        interaction.response = response
        interaction.message = Mock()
        interaction.message.edit = AsyncMock()
        interaction.followup = Mock()
        interaction.followup.edit_message = AsyncMock()

        proxy = InteractionProxy(interaction, deferred=False)
        result = await proxy.response.edit_message(embed="embed")

        self.assertEqual(result, "initial-edited")
        response.edit_message.assert_awaited_once_with(embed="embed")
        interaction.message.edit.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()

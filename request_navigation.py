"""Owner-bound entry points into the existing application handlers."""

import discord
from interaction_runtime import mark_manual_response, mark_modal_callback
from member_insights import permitted, deny


async def dispatch(i, owner, guild, command, *args):
    cog = i.client.get_cog("Applications")
    if not cog or not await permitted(i, owner, guild, "services", command):
        return await deny(i)
    if command == "application_reply":
        return await cog.submit_reply(i, *args)
    handler = getattr(cog, command)
    await handler.callback(cog, i, *args)


class RequestPicker(discord.ui.View):
    def __init__(self, owner, guild, requests):
        super().__init__(timeout=300)
        ids = {str(r["id"]) for r in requests}
        menu = discord.ui.Select(
            placeholder="افتح طلبًا لعرض الرسائل وخيارات المتابعة",
            options=[
                discord.SelectOption(
                    label=f"#{r['id']} · {r['form_name']}"[:100], value=str(r["id"])
                )
                for r in requests
            ],
        )

        @mark_manual_response
        async def open_request(i):
            if menu.values[0] not in ids:
                return await deny(i)
            await dispatch(i, owner, guild, "application_history", int(menu.values[0]))

        menu.callback = open_request
        self.add_item(menu)


class Reply(discord.ui.Modal, title="الرد على فريق المراجعة"):
    _interaction_runtime_private_submit = True
    message = discord.ui.TextInput(
        label="ردك", style=discord.TextStyle.paragraph, max_length=500
    )

    def __init__(self, owner, guild, key, prompt):
        super().__init__(timeout=300)
        self.owner, self.guild, self.key, self.prompt = owner, guild, key, prompt

    async def on_submit(self, i):
        await dispatch(
            i,
            self.owner,
            self.guild,
            "application_reply",
            self.key,
            self.message.value,
            self.prompt,
        )


class RequestActions(discord.ui.View):
    def __init__(self, owner, guild, application, messages):
        super().__init__(timeout=300)
        key = application["id"]
        if application.get("cancelled_at"):
            return
        if (
            application["status"] == "pending"
            and messages
            and messages[-1]["kind"] == "request"
        ):
            button = discord.ui.Button(
                label="الرد على الإدارة", style=discord.ButtonStyle.primary
            )

            @mark_modal_callback
            async def reply(i):
                if not await permitted(
                    i, owner, guild, "services", "application_reply"
                ):
                    return await deny(i)
                await i.response.send_modal(
                    Reply(owner, guild, key, messages[-1]["id"])
                )

            button.callback = reply
            self.add_item(button)
        elif application["status"] in ("approved", "rejected"):
            stars = discord.ui.Select(
                placeholder="قيّم تجربتك من نجمة إلى خمس",
                options=[
                    discord.SelectOption(label="★" * n, value=str(n))
                    for n in range(5, 0, -1)
                ],
            )

            @mark_manual_response
            async def rate(i):
                await dispatch(
                    i, owner, guild, "service_rate", key, int(stars.values[0]), ""
                )

            stars.callback = rate
            self.add_item(stars)

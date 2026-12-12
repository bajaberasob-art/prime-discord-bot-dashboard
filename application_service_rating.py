"""Member-only, restart-safe rating controls for service delivery DMs."""
from __future__ import annotations

import discord
from community_applications_store import ApplicationStoreError, rate_service_experience, get_community_application


class ServiceRatingButton(discord.ui.DynamicItem[discord.ui.Button], template=r"prime:service:rate:(?P<guild_id>[0-9]+):(?P<request_id>[0-9]+):(?P<stars>[1-5])"):
    def __init__(self, guild_id: int, request_id: int, stars: int):
        self.guild_id = int(guild_id)
        self.request_id = int(request_id)
        self.stars = int(stars)
        super().__init__(discord.ui.Button(
            label=f"{stars} ★", style=discord.ButtonStyle.secondary,
            custom_id=f"prime:service:rate:{guild_id}:{request_id}:{stars}",
        ))

    @classmethod
    async def from_custom_id(cls, interaction, item, match):
        return cls(int(match["guild_id"]), int(match["request_id"]), int(match["stars"]))

    async def callback(self, interaction):
        # Database insertion verifies both the request owner and final status.
        await interaction.response.defer(thinking=True, ephemeral=True)
        try:
            changed = await rate_service_experience(
                self.guild_id, self.request_id, interaction.user.id, self.stars
            )
        except ApplicationStoreError as error:
            return await interaction.edit_original_response(content=str(error))
        if not changed:
            return await interaction.edit_original_response(content="لا يمكنك تقييم هذا الطلب أو سبق حفظ تقييمك.")
        await interaction.edit_original_response(content=f"شكرًا لك! تم حفظ تقييمك: {self.stars}/5 نجوم.")
        guild = interaction.client.get_guild(self.guild_id)
        if guild is not None:
            from application_event_embeds import publish_service_event
            application = await get_community_application(self.guild_id, self.request_id)
            if application:
                await publish_service_event(guild, application, "customer_rating", "تقييم تجربة الخدمة", score=self.stars)
                await publish_service_event(guild, application, "operations", "تقييم تجربة الخدمة", score=self.stars)


def service_rating_view(guild_id, request_id):
    view = discord.ui.View(timeout=None)
    for stars in range(1, 6):
        view.add_item(ServiceRatingButton(guild_id, request_id, stars))
    return view

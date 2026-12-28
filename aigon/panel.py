"""One persistent panel per guild, with private, requester-bound checkout."""
import logging
import discord

from interaction_runtime import mark_manual_response
from . import ASSETS, COLORS, store
from .market import label, personal_data
from .store import ShopError

log = logging.getLogger(__name__)
GOLD = 0xE8B959
NONE = discord.AllowedMentions.none()


async def reply(it, text, **kwargs):
    send = it.followup.send if it.response.is_done() else it.response.send_message
    await send(text, ephemeral=True, allowed_mentions=NONE, **kwargs)


async def active(it, message):
    data = await store.shop(it.guild_id)
    if data["message"] != str(message) or data["channel"] != str(it.channel_id):
        raise ShopError("هذه اللوحة قديمة. افتح لوحة المتجر الحالية.")
    return data


class Confirm(discord.ui.View):
    def __init__(self, it, key, revision, cost, personal):
        super().__init__(timeout=90)
        self.binding = (it.guild_id, it.channel_id, it.user.id)
        self.args = key, revision, cost, personal
        self.used = False

    @discord.ui.button(label="تأكيد واستلام", style=discord.ButtonStyle.success)
    @mark_manual_response
    async def buy(self, it, button):
        if self.used or self.binding != (it.guild_id, it.channel_id, it.user.id):
            return await reply(it, "هذا الطلب لصاحبه فقط أو انتهت صلاحيته.")
        self.used = True
        self.stop()
        await it.response.defer(thinking=True, ephemeral=True)
        try:
            cog = it.client.get_cog("Economy")
            text = await cog.market.checkout(it.guild, it.user.id, it.id, *self.args)
            if self.args[2]:
                await cog._leaderboard_changed(it.guild_id)
        except ShopError as exc:
            text = str(exc)
        except Exception:
            log.exception("AIGON checkout id=%s", it.id)
            text = f"تعذّر تأكيد التسليم. سيُراجع أي حجز معلّق تلقائيًا. رقم العملية {it.id}"
        await reply(it, text)
        try:
            await it.message.edit(view=None)
        except discord.HTTPException:
            pass


async def offer(it, panel_id, key, personal=None):
    try:
        data = await active(it, panel_id)
        cost = await store.quote(it.guild_id, it.user.id, key, data["revision"])
        title = label(it.guild, key)
        number = key if key.isdecimal() else None
        if personal:
            name, _ = personal_data(*personal)
            title = f"رتبة شخصية · {name}"
            number = personal[1]
        title = discord.utils.escape_markdown(title)
        color = int(COLORS[int(number)-1][1:], 16) if number else GOLD
        body = f"**{title}**\n" + (f"المطلوب من محفظتك **{cost:,} AG**" if cost else "متاح لك دون خصم")
        if number:
            body += f"\nرقم اللون {int(number)} · {COLORS[int(number)-1]}"
        if key.isdecimal():
            body += "\nيستبدل لون المتجر الحالي وتبقى ألوانك في مقتنياتك."
        await reply(it, body, embed=discord.Embed(colour=color, description="AIGES   ✦   AIGON"),
                    view=Confirm(it, key, data["revision"], cost, personal))
    except ShopError as exc:
        await reply(it, str(exc))


class Pick(discord.ui.Modal):
    _interaction_runtime_private_submit = True

    def __init__(self, panel_id, personal=False):
        super().__init__(title="رتبتي الشخصية" if personal else "اختر لونك", timeout=150)
        self.panel_id = panel_id
        self.name_input = None
        if personal:
            self.name_input = discord.ui.TextInput(label="اسم الرتبة", max_length=60)
            self.add_item(self.name_input)
        self.number = discord.ui.TextInput(label="رقم اللون من 1 إلى 90", placeholder="1", max_length=2)
        self.add_item(self.number)

    async def on_submit(self, it):
        value = self.number.value.strip()
        if not value.isdecimal() or not 1 <= int(value) <= 90:
            return await reply(it, "اختر رقمًا من 1 إلى 90.")
        if self.name_input is not None:
            return await offer(it, self.panel_id, "personal", (self.name_input.value.strip(), value))
        await offer(it, self.panel_id, str(int(value)))


class RolePick(discord.ui.Select):
    def __init__(self, panel_id, options):
        super().__init__(placeholder="اختر رتبة لمراجعة السعر", options=options)
        self.panel_id = panel_id

    async def callback(self, it):
        await offer(it, self.panel_id, self.values[0])


class Panel(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    async def interaction_check(self, it):
        try:
            it.extras["aigon"] = await active(it, it.message.id)
            return True
        except ShopError as exc:
            await reply(it, str(exc))
            return False

    @discord.ui.button(label="اختر رقم اللون", custom_id="aigon:pick", style=discord.ButtonStyle.primary)
    @mark_manual_response
    async def choose(self, it, button):
        await it.response.send_modal(Pick(it.message.id))

    @discord.ui.button(label="الرتب", custom_id="aigon:roles")
    async def roles(self, it, button):
        options = []
        for key, rule in it.extras["aigon"]["items"].items():
            if key.startswith("r") and rule["enabled"] and it.guild.get_role(int(key[1:])):
                options.append(discord.SelectOption(label=label(it.guild, key)[:100], value=key, description=terms(rule)))
        if not options:
            return await reply(it, "لا توجد رتب معروضة حاليًا.")
        await reply(it, "اختر الرتبة لعرض السعر قبل التأكيد.", view=discord.ui.View(timeout=90).add_item(RolePick(it.message.id, options)))

    @discord.ui.button(label="رتبة شخصية", custom_id="aigon:personal")
    @mark_manual_response
    async def personal(self, it, button):
        if not it.extras["aigon"]["items"].get("personal", {}).get("enabled"):
            return await reply(it, "الرتب الشخصية غير مفعلة في هذا السيرفر.")
        await it.response.send_modal(Pick(it.message.id, True))

    @discord.ui.button(label="مقتنياتي", custom_id="aigon:owned")
    async def owned(self, it, button):
        owned = await store.inventory(it.guild_id, it.user.id)
        numbers = sorted(int(k) for k in owned if k.isdecimal())
        roles = [discord.utils.escape_markdown(label(it.guild,k))[:44] for k in owned if not k.isdecimal()]
        text = "ألوانك · " + ("، ".join(map(str,numbers)) or "لم تقتنِ لونًا بعد")
        await reply(it, (text + "\n" + "، ".join(roles))[:1900])

    @discord.ui.button(label="إزالة اللون", custom_id="aigon:clear")
    async def clear_color(self, it, button):
        try:
            await it.client.get_cog("Economy").market.clear(it.guild, it.user.id)
            await reply(it, "أزيل لون المتجر مع الاحتفاظ بمقتنياتك.")
        except (ShopError, discord.HTTPException):
            await reply(it, "تعذرت إزالة اللون. راجع صلاحيات الرتبة.")


def terms(rule):
    text = f"{rule['price']:,} AG" if rule["price"] else "مجانًا"
    if rule["level"]:
        track = {"text":"كتابي", "voice":"صوتي", "either":"كتابي أو صوتي"}[rule["track"]]
        text += (" · مجاني من " if rule["waive"] else " · يتطلب ") + f"{track} {rule['level']}"
    return text


async def publish(channel):
    card = discord.Embed(title="متجر الألوان والرتب  ✦  AIGON", colour=GOLD,
                         description="اختر رقمًا من الصورة. راجع سعره وشرط المستوى قبل الاستلام.\nتقدر تبدّل بين ألوانك المملوكة مجانًا.")
    card.set_image(url="attachment://aigon-colors.png")
    return await channel.send(embed=card, file=discord.File(ASSETS/"aigon-colors.png"),
                              view=Panel(), allowed_mentions=NONE)

"""One persistent panel per guild, with private, requester-bound checkout."""
import asyncio
import logging
import discord

from interaction_runtime import mark_manual_response
from . import ASSETS, COLORS, store
from .market import check_gradient, gradients_available, label, personal_data, personal_palette
from .store import ShopError

log = logging.getLogger(__name__)
GOLD = 0xE8B959
NONE = discord.AllowedMentions.none()


async def reply(it, text, **kwargs):
    send = it.followup.send if it.response.is_done() else it.response.send_message
    await send(text, ephemeral=True, allowed_mentions=NONE, **kwargs)


async def active(it, message):
    guild_id = getattr(it, "guild_id", None)
    if guild_id is None:
        raise ShopError("افتح المتجر داخل السيرفر.")
    data = await store.shop(guild_id)
    channel_id = getattr(it, "channel_id", None)
    if channel_id is None:
        channel_id = getattr(getattr(getattr(it, "message", None), "channel", None), "id", None)
    if data["message"] != str(message) or data["channel"] != str(channel_id):
        log.warning("AIGON panel mismatch guild=%s actual=%s/%s stored=%s/%s revision=%s",
                    guild_id, channel_id, message, data["channel"], data["message"], data["revision"])
        if data["message"] and data["channel"]:
            link = f"https://discord.com/channels/{guild_id}/{data['channel']}/{data['message']}"
            raise ShopError(f"هذه ليست لوحة المتجر المعتمدة حاليًا. [افتح اللوحة الحالية]({link}).")
        raise ShopError("المتجر متوقف أو لم تُعتمد لوحته بعد. اطلب من المالك فحص اللوحة وإصلاحها من الداشبورد.")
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
                try:
                    await cog._leaderboard_changed(it.guild_id)
                except Exception:
                    log.exception("AIGON checkout delivered but leaderboard refresh failed id=%s", it.id)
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
        rule = data["items"].get(key, {})
        role_ids = {str(role.id) for role in it.user.roles}
        cost = await store.quote(it.guild_id, it.user.id, key, data["revision"], role_ids)
        title = label(it.guild, key, rule)
        number = key if key.isdecimal() else None
        if personal:
            number = str(int(personal[1]))
            rule = personal_palette(data["items"], number)
            name, _ = personal_data(*personal, rule)
            title = f"رتبة شخصية · {name}"
        check_gradient(it.guild, rule)
        title = discord.utils.escape_markdown(title)
        hex_code = store.color_code(number, rule) if number else None
        color = int(hex_code[1:], 16) if hex_code else GOLD
        body = f"**{title}**\n" + (f"المطلوب من محفظتك **{cost:,} AG**" if cost else "متاح لك دون خصم")
        if number:
            body += f"\nرقم اللون {int(number)} · {hex_code}"
        if rule.get("secondary_hex"):
            body += f" → {rule['secondary_hex']}"
        if key.isdecimal():
            body += "\nيستبدل لون المتجر الحالي وتبقى ألوانك في مقتنياتك."
        if rule.get("days"):
            expires = await store.lease(it.guild_id, it.user.id, int(key[1:]))
            body += f"\nالمدة {rule['days']} يومًا."
            if expires:
                body += f" تنتهي المدة الحالية <t:{expires}:R>. يضيف التجديد المدة إلى الرصيد المتبقي."
        await reply(it, body, embed=discord.Embed(colour=color, description="AIGES   ✦   AIGON"),
                    view=Confirm(it, key, data["revision"], cost, personal))
    except ShopError as exc:
        await reply(it, str(exc))


class Pick(discord.ui.Modal):
    _interaction_runtime_private_submit = True

    def __init__(self, panel_id, personal=False, *, editing=False):
        title = "تعديل رتبتي الشخصية" if editing else "رتبتي الشخصية" if personal else "اختر لونك"
        super().__init__(title=title, timeout=150)
        self.panel_id, self.editing = panel_id, editing
        self.name_input = None
        if personal:
            self.name_input = discord.ui.TextInput(label="اسم الرتبة", max_length=60)
            self.add_item(self.name_input)
        number_label = "رقم اللون من لوحتك"
        self.number = discord.ui.TextInput(label=number_label, placeholder="1", max_length=3)
        self.add_item(self.number)

    async def on_submit(self, it):
        value = self.number.value.strip()
        if not value.isdecimal() or not 1 <= int(value) <= 999:
            return await reply(it, "أدخل رقم اللون الذي تريد اختياره.")
        if self.editing:
            try:
                await active(it, self.panel_id)
                economy = it.client.get_cog("Economy")
                result = await economy.market.edit_personal(it.guild,it.user.id,self.name_input.value.strip(),value)
            except ShopError as exc:
                result = str(exc)
            except discord.HTTPException:
                result = "تعذّر تأكيد تعديل الرتبة في Discord."
            return await reply(it, result)
        if self.name_input is not None:
            return await offer(it, self.panel_id, "personal", (self.name_input.value.strip(), value))
        await offer(it, self.panel_id, str(int(value)))


class RolePick(discord.ui.Select):
    def __init__(self, panel_id, options):
        super().__init__(placeholder="اختر رتبة للشراء أو التجديد", options=options)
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
        # Existing owners use the same button to edit their cosmetic settings.
        owned = "personal" in await store.inventory(it.guild_id, it.user.id)
        await it.response.send_modal(Pick(it.message.id, True, editing=owned))

    @discord.ui.button(label="مقتنياتي", custom_id="aigon:owned")
    async def owned(self, it, button):
        owned = await store.inventory(it.guild_id, it.user.id)
        numbers = sorted(int(k) for k in owned if k.isdecimal())
        roles = [discord.utils.escape_markdown(label(it.guild,k))[:44] for k in owned if not k.isdecimal()]
        leases = await store.member_leases(it.guild_id, it.user.id)
        timed = [f"{discord.utils.escape_markdown(label(it.guild, 'r'+str(role)))[:60]} · <t:{expires}:R>"
                 for role, expires in leases[:15]]
        if timed:
            roles.extend(["\nالرتب المؤقتة · اختر الرتبة من القائمة للتجديد", *timed])
        text = "ألوانك · " + ("، ".join(map(str,numbers)) or "لم تقتنِ لونًا بعد")
        await reply(it, (text + "\n" + "، ".join(roles))[:1900])

    @discord.ui.button(label="الألوان الإضافية", custom_id="aigon:extras")
    async def extra_colors(self, it, button):
        roles = {str(role.id) for role in it.user.roles}
        items = it.extras["aigon"]["items"]
        keys = sorted((key for key, rule in items.items() if key.isdecimal() and rule["enabled"]
                       and (rule.get("hex") or rule.get("requires_role")) and store.eligible(rule, roles)
                       and (not rule.get("secondary_hex") or gradients_available(it.guild))), key=int)
        if not keys:
            return await reply(it, "لا توجد ألوان إضافية متاحة لرتبك حاليًا.")
        from .swatches import preview
        card = discord.Embed(title="الألوان الإضافية المتاحة لك", colour=GOLD)
        card.set_image(url="attachment://extra-colors.png")
        await reply(it, "اختر الرقم من زر «اختر رقم اللون».", embed=card,
                    file=discord.File(await asyncio.to_thread(preview, keys, items), filename="extra-colors.png"))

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
    if rule.get("days"):
        text = f"{rule['days']} يومًا · " + text
    return text[:100]


PANEL_TITLE = "متجر الألوان والرتب  ✦  AIGON"
PANEL_IDS = {"aigon:pick", "aigon:roles", "aigon:personal", "aigon:owned", "aigon:extras", "aigon:clear"}


def panel_card():
    card = discord.Embed(
        title=PANEL_TITLE, colour=GOLD,
        description="**لونك، هويتك.** اختر رقمًا من مجموعة الألوان، أو استكشف الرتب المتاحة.\\n"
                    "يعرض المتجر السعر وشروط المستوى قبل تأكيد الشراء.",
    )
    card.add_field(name="🎨 الألوان", value="بدّل بين الألوان التي اقتنيتها دون شراء مكرر، أو استكشف الألوان الإضافية المتاحة لك.", inline=False)
    card.add_field(name="💎 الرتب", value="اشترِ رتبة تجميلية أو جدّدها، وأنشئ رتبتك الشخصية إذا كانت الميزة مفعلة.", inline=False)
    card.set_footer(text="AIGON • المقتنيات محفوظة حتى عند إزالة اللون")
    card.set_image(url="attachment://aigon-colors.png")
    return card


def is_shop_panel(message, bot_id):
    """Never adopt a user message or unrelated bot post as a storefront."""
    return (
        getattr(getattr(message, "author", None), "id", None) == bot_id
        and any(embed.title == PANEL_TITLE for embed in message.embeds)
        and any(attachment.filename == "aigon-colors.png" for attachment in message.attachments)
    )


def panel_buttons_ready(message):
    ids = {getattr(component, "custom_id", None)
           for row in message.components for component in getattr(row, "children", ())
           if not getattr(component, "disabled", False)}
    return PANEL_IDS <= ids


async def publish(channel):
    # Nothing clickable until the new message ID and catalog are committed.
    return await channel.send(embed=panel_card(), file=discord.File(ASSETS/"aigon-colors.png"),
                              allowed_mentions=NONE)


async def activate_panel(message):
    await message.edit(view=Panel())

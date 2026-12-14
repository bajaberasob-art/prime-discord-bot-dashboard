"""Guided member actions, with fresh checks at the point of settlement."""

import json
import discord
from interaction_runtime import mark_manual_response, mark_modal_callback
from command_policy_service import CommandPolicyDenied
from .store import transaction, require
from .member import member, profile
from .automation import DEFAULT


async def settle(gid, uid, op, key, expected, value):
    async with transaction(gid, True) as s:
        cfg = await s.get("config", 0, DEFAULT)
        require(cfg["enabled"], "القسم متوقف")
        if op == "استلام":
            p = await profile(s, uid)
            require(
                (p["season"], cfg["reward"]) == expected,
                "تغيّر الموسم أو قيمة المكافأة. افتح هويتي من جديد.",
            )
            return await member(s, uid, op, key, cfg)
        require(op in ("شراء", "بيع", "هدية"))
        require(
            await s.get("item", key) == expected,
            "تغيّر العرض. افتح القائمة مجددًا لمراجعة السعر والمالك.",
        )
        return await member(s, uid, op, f"{key} {value}", cfg)


class Owned(discord.ui.View):
    def __init__(self, i):
        super().__init__(timeout=240)
        self.gid, self.uid = i.guild.id, i.user.id

    async def interaction_check(self, i):
        if (i.guild_id, i.user.id) == (self.gid, self.uid):
            return True
        await i.response.send_message("افتح القائمة من حسابك.", ephemeral=True)
        return False

    async def execute(self, i, op, key, expected, value=""):
        from .discord_ui import check

        await i.response.defer(ephemeral=True, thinking=True)
        try:
            require((i.guild_id, i.user.id) == (self.gid, self.uid))
            await check(i)
            if op == "هدية":
                target = i.guild.get_member(int(value))
                require(target and not target.bot, "اختر عضوًا من السيرفر")
            result = await settle(self.gid, self.uid, op, key, expected, value)
        except (ValueError, CommandPolicyDenied) as error:
            result = str(error)
        await i.followup.send(
            result, ephemeral=True, allowed_mentions=discord.AllowedMentions.none()
        )


class Price(discord.ui.Modal, title="تسعير المقتنى"):
    _interaction_runtime_private_submit = True
    price = discord.ui.TextInput(label="سعر البيع، أو صفر لإلغاء العرض", max_length=7)

    def __init__(self, view, key, item):
        super().__init__(timeout=180)
        self.source, self.key, self.item = view, key, item

    async def on_submit(self, i):
        await self.source.execute(
            i, "بيع", self.key, self.item, self.price.value.strip()
        )


def confirm(i, op, key, item, value):
    view = Owned(i)
    button = discord.ui.Button(
        label="تأكيد الشراء" if op == "شراء" else "تأكيد الهدية",
        style=discord.ButtonStyle.success,
    )

    @mark_manual_response
    async def submit(i):
        await view.execute(i, op, key, item, value)

    button.callback = submit
    view.add_item(button)
    return view


def manage(i, key, item):
    view = Owned(i)
    price = discord.ui.Button(
        label="تعديل السعر أو إلغاء العرض", style=discord.ButtonStyle.primary
    )

    @mark_modal_callback
    async def change(i):
        await i.response.send_modal(Price(view, key, item))

    price.callback = change
    view.add_item(price)
    gift = discord.ui.UserSelect(placeholder="اختر عضوًا لإهدائه المقتنى")

    @mark_manual_response
    async def recipient(i):
        user = gift.values[0]
        if user.bot or user.id == i.user.id:
            return await i.response.send_message(
                "اختر عضوًا آخر من السيرفر", ephemeral=True
            )
        await i.response.send_message(
            f"إهداء **{item['name']}** إلى {user.mention} يلغي عرض البيع وينقل الملكية فورًا بعد التأكيد.",
            view=confirm(i, "هدية", key, item, user.id),
            ephemeral=True,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    gift.callback = recipient
    view.add_item(gift)
    return view


async def browse(i, market, page=0):
    from .discord_ui import check

    await check(i)
    async with transaction(i.guild.id) as s:
        rows = await s.rows(
            """SELECT ref,payload FROM prime_community_state WHERE guild_id=? AND kind='item'
        AND ((?=1 AND json_extract(payload,'$.price')>0) OR (?=0 AND json_extract(payload,'$.owner')=?))
        ORDER BY stamp DESC,ref DESC LIMIT 13 OFFSET ?""",
            s.guild,
            int(market),
            int(market),
            str(i.user.id),
            page * 12,
        )
    items = {r["ref"]: json.loads(r["payload"]) for r in rows[:12]}
    view = Owned(i)
    if items:
        menu = discord.ui.Select(
            placeholder="اختر مقتنى لعرض التفاصيل",
            options=[
                discord.SelectOption(
                    label=item["name"][:100],
                    value=key,
                    description=(
                        f"{item['price']:,} نقطة"
                        if item["price"]
                        else "غير معروض للبيع"
                    ),
                )
                for key, item in items.items()
            ],
        )

        @mark_manual_response
        async def select(i):
            key = menu.values[0]
            item = items[key]
            own = item["owner"] == str(i.user.id)
            actions = (
                manage(i, key, item)
                if own
                else confirm(i, "شراء", key, item, item["price"])
            )
            price = f"{item['price']:,} نقطة" if item["price"] else "غير معروض للبيع"
            await i.response.send_message(
                f"**{item['name']}** · {price}\nالمالك <@{item['owner']}>",
                view=actions,
                ephemeral=True,
                allowed_mentions=discord.AllowedMentions.none(),
            )

        menu.callback = select
        view.add_item(menu)
    for label, dest, enabled in [
        ("السابق", page - 1, page > 0),
        ("التالي", page + 1, len(rows) > 12),
    ]:
        if enabled:
            btn = discord.ui.Button(label=label)

            @mark_manual_response
            async def turn(i, dest=dest):
                await i.response.defer(ephemeral=True, thinking=True)
                try:
                    await browse(i, market, dest)
                except (ValueError, CommandPolicyDenied) as error:
                    await i.followup.send(str(error), ephemeral=True)

            btn.callback = turn
            view.add_item(btn)
    card = discord.Embed(
        title=("السوق" if market else "مقتنياتي") + f" · صفحة {page+1}",
        color=0x72DAC0,
        description="\n".join(
            f"**{v['name']}** · "
            + (f"{v['price']:,} نقطة" if v["price"] else "غير معروض")
            for v in items.values()
        )
        or "لا توجد مقتنيات هنا.",
    )
    await i.followup.send(
        embed=card,
        view=view,
        ephemeral=True,
        allowed_mentions=discord.AllowedMentions.none(),
    )


async def rewards(i, cfg):
    async with transaction(i.guild.id) as s:
        p = await profile(s, i.user.id)
        levels = [
            n
            for n in (1, 5, 10, 15, 20, 30, 50)
            if n <= p["tier"]
            and not await s.get("pass", f"{p['season']}:{i.user.id}:{n}")
        ]
    if not levels:
        return {}
    view = Owned(i)
    menu = discord.ui.Select(
        placeholder="استلم وسامًا ومكافأته",
        options=[
            discord.SelectOption(
                label=f"المستوى {n} · {n*cfg['reward']:,} نقطة", value=str(n)
            )
            for n in levels
        ],
    )

    @mark_manual_response
    async def claim(i):
        await view.execute(i, "استلام", menu.values[0], (p["season"], cfg["reward"]))

    menu.callback = claim
    view.add_item(menu)
    return {"view": view}

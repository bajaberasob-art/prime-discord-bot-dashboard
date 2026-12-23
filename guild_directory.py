"""Searchable Discord channel, role and emoji directories without truncating large guilds."""

import discord
from interaction_runtime import mark_manual_response, mark_modal_callback
from member_insights import permitted, deny, SAFE


def member_fields(user):
    assigned = [r.mention for r in reversed(user.roles) if not r.is_default()]
    roles = " · ".join(assigned[:15]) or "لا توجد"
    if len(assigned)>15:
        roles += f" وأيضاً {len(assigned)-15} رتبة"
    return [("المعرف", str(user.id), True), ("الحساب", f"<t:{int(user.created_at.timestamp())}:F>", True), ("انضم", f"<t:{int(user.joined_at.timestamp())}:F>" if user.joined_at else "غير معروف", True), (f"الرتب • {len(assigned)}", roles, False)]


def member_breakdown(guild):
    total = guild.member_count if guild.member_count is not None else len(guild.members)
    result = f"{total:,} إجمالاً"
    if guild.chunked:
        bots = sum(m.bot for m in guild.members)
        result += f" · {total-bots:,} عضو و{bots:,} بوت"
    return result


def page(guild, kind, query="", index=0, *, actor=None):
    roles = kind == "roles"
    if roles:
        source = (r for r in reversed(guild.roles) if not r.is_default())
    elif kind == "channel_list":
        source = (c for c in guild.channels if actor is not None and c.permissions_for(actor).view_channel)
    else:
        source = guild.emojis
    query = query.strip().casefold()
    entries = [x for x in source if query in x.name.casefold() or query == str(x.id)]
    size = 15
    last = max(0, (len(entries) - 1) // size)
    index = max(0, min(last, index))
    chunk = entries[index * size : (index + 1) * size]
    if kind == "channel_list":
        lines = [f"<#{c.id}> · {discord.utils.escape_markdown(discord.utils.escape_mentions(c.name))}"
                 for c in chunk]
    elif roles:
        lines = [f"`{r.position}` {r.mention} · {len(r.members):,} عضو" for r in chunk]
    else:
        lines = [
            f"{e}  `:{e.name}:`" + ("  · متحرك" if e.animated else "") for e in chunk
        ]
    body = "\n".join(lines) or "لا توجد نتائج."
    return (
        f"**{len(entries)} نتيجة  ·  صفحة {index+1} من {last+1}**\n\n{body}",
        index,
        last,
    )


class Search(discord.ui.Modal, title="البحث في القائمة"):
    _interaction_runtime_private_submit = True
    term = discord.ui.TextInput(
        label="الاسم أو الرقم، واتركه فارغًا لعرض الكل", required=False, max_length=100
    )

    def __init__(self, source):
        super().__init__(timeout=180)
        self.source = source

    async def on_submit(self, i):
        await self.source.open(i, 0, self.term.value)


class Directory(discord.ui.View):
    def __init__(self, gid, owner, kind, index, last, query="", private=False, guard=None):
        self.guard = guard
        super().__init__(timeout=240)
        self.gid, self.owner, self.kind, self.index, self.query, self.private = (
            gid,
            owner,
            kind,
            index,
            query,
            private,
        )
        self.previous.disabled = index == 0
        self.next_page.disabled = index >= last

    async def open(self, i, index, query, edit=False):
        commands = (self.kind,)
        if self.kind == "channel_list":
            commands += ("channels channel_list",)
        if not await permitted(i, self.owner, self.gid, *commands):
            return await deny(i)
        actor = i.user
        if self.guard:
            actor = await self.guard(i)
            if actor is None:
                return await deny(i)
        body, index, last = page(i.guild, self.kind, query, index, actor=actor)
        view = Directory(self.gid, self.owner, self.kind, index, last, query, True, self.guard)
        embed = discord.Embed(
            title={"roles": "رتب السيرفر", "channel_list": "القنوات المتاحة لك"}.get(self.kind, "إيموجيات السيرفر"),
            description=body,
            color=0x72DAC0,
        )
        if edit and self.private:
            return await i.response.edit_message(
                embed=embed, view=view, allowed_mentions=SAFE
            )
        await i.response.send_message(
            embed=embed, view=view, ephemeral=True, allowed_mentions=SAFE
        )

    @discord.ui.button(label="السابق")
    @mark_manual_response
    async def previous(self, i, button):
        await self.open(i, self.index - 1, self.query, True)

    @discord.ui.button(label="بحث", style=discord.ButtonStyle.primary)
    @mark_modal_callback
    async def search(self, i, button):
        if i.guild_id != self.gid or i.user.id != self.owner:
            return await deny(i)
        await i.response.send_modal(Search(self))

    @discord.ui.button(label="التالي")
    @mark_manual_response
    async def next_page(self, i, button):
        await self.open(i, self.index + 1, self.query, True)

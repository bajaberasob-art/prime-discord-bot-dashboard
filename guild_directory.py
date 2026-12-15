"""Searchable Discord role and emoji directories without truncating large guilds."""

import discord
from interaction_runtime import mark_manual_response, mark_modal_callback
from member_insights import permitted, deny, SAFE


def page(guild, kind, query="", index=0):
    roles = kind == "roles"
    source = (
        (r for r in reversed(guild.roles) if not r.is_default())
        if roles
        else guild.emojis
    )
    query = query.strip().casefold()
    entries = [x for x in source if query in x.name.casefold() or query == str(x.id)]
    size = 15
    last = max(0, (len(entries) - 1) // size)
    index = max(0, min(last, index))
    chunk = entries[index * size : (index + 1) * size]
    if roles:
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
    def __init__(self, gid, owner, kind, index, last, query="", private=False):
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
        if not await permitted(i, self.owner, self.gid, self.kind):
            return await deny(i)
        body, index, last = page(i.guild, self.kind, query, index)
        view = Directory(self.gid, self.owner, self.kind, index, last, query, True)
        embed = discord.Embed(
            title="رتب السيرفر" if self.kind == "roles" else "إيموجيات السيرفر",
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

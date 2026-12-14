"""Step through saved public board positions, never hidden game state."""

import discord
from .store import transaction, require, number
import json

PIECES = {"X": "❌", "O": "⭕", "R": "🔴", "Y": "🟡", ".": "⬛"}


class Replay(discord.ui.View):
    def __init__(self, owner, rows, winner):
        super().__init__(timeout=180)
        self.owner = owner
        self.rows = rows
        self.winner = winner
        self.index = 0

    def frame(self):
        row = self.rows[self.index]
        self.previous.disabled = self.index == 0
        self.next.disabled = self.final.disabled = self.index == len(self.rows) - 1
        label, _, board = row["move"].partition("|")
        body = f"<@{row['actor_id']}> • {label}"
        if len(board) in (9, 42) and set(board) <= set(PIECES):
            width = 3 if len(board) == 9 else 7
            body += "\n\n" + "\n".join(
                "".join(PIECES[p] for p in board[i : i + width])
                for i in range(0, len(board), width)
            )
        if self.next.disabled:
            body += "\n\n" + (f"🏆 <@{self.winner}>" if self.winner else "تعادل")
        return discord.Embed(
            title=f"PRIME • الحركة {row['turn']} / {self.rows[-1]['turn']}",
            description=body,
            color=0x72DAC0,
        )

    async def interaction_check(self, interaction):
        return interaction.user.id == self.owner

    async def show(self, i, index):
        self.index = max(0, min(index, len(self.rows) - 1))
        await i.response.edit_message(embed=self.frame(), view=self)

    @discord.ui.button(label="السابقة")
    async def previous(self, i, _):
        await self.show(i, self.index - 1)

    @discord.ui.button(label="التالية", style=discord.ButtonStyle.success)
    async def next(self, i, _):
        await self.show(i, self.index + 1)

    @discord.ui.button(label="النتيجة")
    async def final(self, i, _):
        await self.show(i, len(self.rows) - 1)


async def open_replay(i, arg):
    key = number(arg, 2**63 - 1)
    async with transaction(i.guild.id) as s:
        game = await s.rows(
            "SELECT players_json,winner_id FROM prime_game_sessions WHERE guild_id=? AND id=? AND status='finished'",
            i.guild.id,
            key,
        )
        require(
            game and i.user.id in map(int, json.loads(game[0]["players_json"])),
            "الإعادة للاعبين بعد انتهاء المباراة",
        )
        rows = await s.rows(
            """SELECT turn,actor_id,move FROM prime_match_timeline
            WHERE guild_id=? AND session_id=? ORDER BY turn DESC LIMIT 250""",
            i.guild.id,
            key,
        )
        require(rows, "لا توجد حركات محفوظة")
    view = Replay(i.user.id, rows[::-1], game[0]["winner_id"])
    await i.followup.send(
        embed=view.frame(),
        view=view,
        ephemeral=True,
        allowed_mentions=discord.AllowedMentions.none(),
    )

"""Owner-scoped training interface with visual board and local AI."""
from __future__ import annotations
import asyncio
import discord
from PIL import ImageDraw
from game_engine import create_luxury_canvas,image_to_file,_font,draw_arabic_text
from prime_games.practice import play_turn,outcome

LEVELS={"easy":"سهل","medium":"متوسط","hard":"صعب"}


def practice_art(board,difficulty):
    image=create_luxury_canvas(1000,650,"PRIME TRAINING","SOLO / TACTICAL XO",accent="#38D9CA")
    draw=ImageDraw.Draw(image)
    draw.text((200,250),"YOU",font=_font(30,True),fill="#38D9CA",anchor="mm")
    draw.text((800,250),"PRIME AI",font=_font(30,True),fill="#E27DFF",anchor="mm")
    for i,mark in enumerate(board):
        x=348+i%3*104;y=185+i//3*104
        draw.rounded_rectangle((x,y,x+92,y+92),radius=16,fill="#101D31",outline="#3D5973",width=3)
        if mark=="X":
            draw.line((x+23,y+23,x+69,y+69),fill="#38D9CA",width=9)
            draw.line((x+23,y+69,x+69,y+23),fill="#38D9CA",width=9)
        elif mark=="O":
            draw.ellipse((x+23,y+23,x+69,y+69),outline="#E27DFF",width=9)
    status={None:"YOUR TURN","X":"VICTORY","O":"AI WINS","draw":"DRAW"}[outcome(board)]
    draw.text((500,545),status,font=_font(31,True),fill="#E6F5FF",anchor="mm")
    draw.text((500,590),f"{difficulty.upper()} / NO RANKED REWARDS",font=_font(19,True),fill="#94A8C9",anchor="mm")
    return image_to_file(image,"prime-training.png")


class PracticeView(discord.ui.View):
    def __init__(self,owner_id):
        super().__init__(timeout=600)
        self.owner_id=owner_id
        self.board=[None]*9
        self.difficulty="medium"
        self.lock=asyncio.Lock()
        self.version=0
        self._rebuild()

    async def interaction_check(self,interaction):
        if interaction.user.id!=self.owner_id:
            await interaction.response.send_message("هذه جلسة تدريب خاصة.",ephemeral=True)
            return False
        return True

    def embed(self):
        result=outcome(self.board)
        status={None:"دورك الآن", "X":"انتصرت!", "O":"فاز الخصم الآلي", "draw":"تعادل"}[result]
        embed=discord.Embed(title="PRIME ARCADE | أكاديمية التدريب",description=f"**{status}** · مستوى {LEVELS[self.difficulty]}\nتدريب فردي مجاني، بلا مكافآت أو نقاط تصنيف.",color=0x38D9CA)
        embed.set_image(url="attachment://prime-training.png")
        return embed

    def _rebuild(self):
        self.clear_items()
        result=outcome(self.board)
        for i,mark in enumerate(self.board):
            button=discord.ui.Button(label=mark or str(i+1),row=i//3,style=discord.ButtonStyle.primary if mark=="X" else discord.ButtonStyle.danger if mark=="O" else discord.ButtonStyle.secondary,disabled=bool(mark or result))
            version=self.version
            async def choose(interaction,index=i,expected=version):
                await interaction.response.defer()
                async with self.lock:
                    if expected!=self.version:
                        return
                    try:
                        self.board=await asyncio.to_thread(play_turn,self.board,index,self.difficulty)
                    except ValueError:
                        return
                    self.version+=1
                    await self._refresh(interaction)
            button.callback=choose
            self.add_item(button)
        select=discord.ui.Select(row=3,placeholder="مستوى الصعوبة",options=[discord.SelectOption(label=label,value=key,default=key==self.difficulty) for key,label in LEVELS.items()])
        async def difficulty(interaction):
            chosen=select.values[0]
            await interaction.response.defer()
            async with self.lock:
                self.difficulty=chosen
                self.board=[None]*9
                self.version+=1
                await self._refresh(interaction)
        select.callback=difficulty
        self.add_item(select)
        reset=discord.ui.Button(label="إعادة التدريب",row=4,style=discord.ButtonStyle.success)
        async def restart(interaction):
            await interaction.response.defer()
            async with self.lock:
                self.board=[None]*9
                self.version+=1
                await self._refresh(interaction)
        reset.callback=restart
        self.add_item(reset)

    async def _refresh(self,interaction):
        self._rebuild()
        file=await asyncio.to_thread(practice_art,self.board,self.difficulty)
        await interaction.edit_original_response(embed=self.embed(),attachments=[file],view=self)


async def open_practice(interaction):
    await interaction.response.defer(ephemeral=True,thinking=True)
    if interaction.guild_id is not None:
        from prime_games.game_catalog import game_entry
        if not (await game_entry(interaction.guild_id,'room','xo'))['enabled']:
            return await interaction.followup.send('لعبة XO معطلة من إدارة السيرفر.',ephemeral=True)
    view=PracticeView(interaction.user.id)
    file=await asyncio.to_thread(practice_art,view.board,view.difficulty)
    await interaction.followup.send(embed=view.embed(),file=file,view=view,ephemeral=True)

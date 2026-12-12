"""Private cross-guild game boards; refresh reopens durable matches."""
import asyncio
import discord
from PIL import ImageDraw
from game_engine import create_luxury_canvas,_font,image_to_file
from prime_games.world import find_world_match,world_status,world_move,leave_world,set_rank_visibility,monthly_world_rank

ERRORS={"world_disabled":"اللعب العالمي معطل في هذا السيرفر أو لهذه اللعبة.","other_guild_match":"لديك مباراة عالمية في سيرفر آخر. ارجع إليه.","stale":"تغيرت اللوحة. اضغط تحديث.","not_your_turn":"ليس دورك.","finished":"انتهت المباراة."}


def world_art(match,user_id):
    game=match["game_key"]
    board=match["state"]["board"]
    image=create_luxury_canvas(1000,650,"PRIME WORLD","PRIVATE CROSS-SERVER MATCH",accent="#32D6E6")
    draw=ImageDraw.Draw(image)
    cols,rows=(3,3) if game=="xo" else (7,6)
    step=105 if game=="xo" else 57
    x0=500-cols*step//2;y0=175
    for i,mark in enumerate(board):
        x=x0+(i%cols)*step;y=y0+(i//cols)*step
        draw.rounded_rectangle((x,y,x+step-8,y+step-8),radius=13,fill="#182943",outline="#395575",width=2)
        if mark=="X":
            draw.line((x+18,y+18,x+step-26,y+step-26),fill="#32D6E6",width=8)
            draw.line((x+step-26,y+18,x+18,y+step-26),fill="#32D6E6",width=8)
        elif mark:
            color="#FF678B" if mark in {"R","O"} else "#FFD36A"
            draw.ellipse((x+9,y+9,x+step-17,y+step-17),fill=color if game=="connect4" else None,outline=color,width=6)
    status=match["status"]
    text="YOUR TURN" if match["current_player_id"]==user_id else "OPPONENT TURN"
    if status=="finished":
        text="DRAW" if not match["winner_id"] else "VICTORY" if match["winner_id"]==user_id else "DEFEAT"
    elif status=="cancelled":
        text="CLOSED"
    draw.text((500,570),text,font=_font(30,True),fill="#EAF5FF",anchor="mm")
    draw.text((500,610),"NO ECONOMY REWARDS / ANONYMOUS MATCH",font=_font(17,True),fill="#8FA4C8",anchor="mm")
    return image_to_file(image,"prime-world.png")


class WorldView(discord.ui.View):
    def __init__(self,guild_id,user_id,result):
        super().__init__(timeout=600)
        self.guild_id=guild_id;self.user_id=user_id;self.result=result
        self.match=result.get("match")
        self.lock=asyncio.Lock()
        if self.match and self.match["status"]=="active":
            game=self.match["game_key"]
            board=self.match["state"]["board"]
            for i in range(9 if game=="xo" else 7):
                action={"index":i} if game=="xo" else {"column":i}
                button=discord.ui.Button(label=str(i+1),row=i//3 if game=="xo" else i//5,
                    disabled=self.match["current_player_id"]!=user_id or (game=="xo" and board[i] is not None),
                    style=discord.ButtonStyle.primary)
                async def move(interaction,action=action):
                    await self.run(interaction,lambda:world_move(self.match["id"],guild_id,user_id,self.match["version"],action))
                button.callback=move;self.add_item(button)
        if not self.match and result["status"]=="idle" or self.match and self.match["status"]!="active":
            for game,label in (("xo","بحث عالمي XO"),("connect4","بحث عالمي Connect 4")):
                button=discord.ui.Button(label=label,row=3,style=discord.ButtonStyle.success)
                async def search(interaction,game=game):
                    await self.run(interaction,lambda:find_world_match(guild_id,user_id,game))
                button.callback=search;self.add_item(button)
        refresh=discord.ui.Button(label="تحديث اللوحة",row=3,style=discord.ButtonStyle.secondary)
        refresh.callback=lambda interaction:self.run(interaction,lambda:world_status(guild_id,user_id,self.match["id"] if self.match else None))
        self.add_item(refresh)
        close=discord.ui.Button(label="مغادرة",row=3,style=discord.ButtonStyle.danger)
        async def leave(interaction):
            async def work():
                await leave_world(guild_id,user_id)
                return {"status":"idle"}
            await self.run(interaction,work)
        close.callback=leave;self.add_item(close)
        if not self.match or self.match["status"]!="active":
            for flag,label in ((True,"إظهار ترتيبي"),(False,"إخفاء ترتيبي")):
                button=discord.ui.Button(label=label,row=4,style=discord.ButtonStyle.secondary)
                async def visibility(interaction,flag=flag):
                    await interaction.response.defer(ephemeral=True,thinking=True)
                    await set_rank_visibility(user_id,flag)
                    await interaction.followup.send("تم تحديث خصوصية ترتيبك العالمي.",ephemeral=True)
                button.callback=visibility;self.add_item(button)
            rank=discord.ui.Button(label="ترتيب الشهر",row=4,style=discord.ButtonStyle.secondary)
            async def rankings(interaction):
                rows=await monthly_world_rank()
                desc="\n".join(f"#{i+1} **{row['alias']}** · {row['wins']} فوز" for i,row in enumerate(rows))
                await interaction.response.send_message(embed=discord.Embed(title="PRIME WORLD | الموسم الشهري",description=desc or "لا توجد نتائج منشورة بعد.",color=0x32D6E6),ephemeral=True)
            rank.callback=rankings;self.add_item(rank)

    async def interaction_check(self,interaction):
        if interaction.user.id!=self.user_id or interaction.guild_id!=self.guild_id:
            await interaction.response.send_message("هذه لوحة خاصة بصاحبها.",ephemeral=True)
            return False
        return True

    def embed(self):
        if self.match:
            match=self.match
            mark=("X" if match["player_one"]==self.user_id else "O") if match["game_key"]=="xo" else ("الأحمر" if match["player_one"]==self.user_id else "الأصفر")
            status=match["status"]
            desc=f"رمزك: **{mark}**\n"
            if status=="active":
                desc+="دورك." if match["current_player_id"]==self.user_id else "دور الخصم؛ اضغط تحديث بعد أن يلعب."
            elif status=="finished":
                desc+="تعادل." if not match["winner_id"] else "فزت!" if match["winner_id"]==self.user_id else "فاز الخصم."
            else:
                desc+="أغلقت المباراة."
        elif self.result["status"]=="waiting":
            desc="أنت في قائمة البحث لمدة 15 دقيقة. اضغط تحديث للتحقق من وجود خصم."
        else:
            desc="واجه لاعباً من سيرفر آخر وافق على اللعب العالمي. لا شات أو كشف لأسماء السيرفرات، ولا عملات. ترتيب الشهر بأسماء مستعارة بعد موافقة اللاعب."
        embed=discord.Embed(title="PRIME WORLD",description=desc,color=0x32D6E6)
        if self.match:
            embed.set_image(url="attachment://prime-world.png")
        return embed

    async def run(self,interaction,work):
        await interaction.response.defer()
        async with self.lock:
            try:
                result=await work()
                view=WorldView(self.guild_id,self.user_id,result)
                file=await asyncio.to_thread(world_art,view.match,self.user_id) if view.match else None
                await interaction.edit_original_response(embed=view.embed(),attachments=[file] if file else [],view=view)
                self.stop()
            except ValueError as error:
                await interaction.followup.send(ERRORS.get(str(error),"تعذر تنفيذ الحركة."),ephemeral=True)


async def open_world(interaction):
    if interaction.guild_id is None:
        return await interaction.response.send_message("اللعب العالمي يبدأ من السيرفر.",ephemeral=True)
    await interaction.response.defer(ephemeral=True,thinking=True)
    try:
        result=await world_status(interaction.guild_id,interaction.user.id)
    except ValueError:
        return await interaction.followup.send("لديك مباراة في سيرفر آخر.",ephemeral=True)
    view=WorldView(interaction.guild_id,interaction.user.id,result)
    kwargs={"embed":view.embed(),"view":view,"ephemeral":True}
    if view.match:
        kwargs["file"]=await asyncio.to_thread(world_art,view.match,interaction.user.id)
    await interaction.followup.send(**kwargs)

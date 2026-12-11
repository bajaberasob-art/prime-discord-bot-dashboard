"""Private academy setup and playable buttons, backed by the real local engines."""
from __future__ import annotations
import asyncio
import discord
from game_engine import image_to_file
from prime_games.ai_academy import TrainingMatch,KEYS,capacity,label,LEVELS

LEVEL_NAMES={"easy":"سهل","medium":"متوسط","hard":"صعب","mixed":"مختلط"}


async def permitted(guild_id,key,user=None,channel_id=None):
    if guild_id is None:return True
    from prime_games.game_catalog import game_entry
    from prime_games.ai_academy import EXTRA
    entry=await game_entry(guild_id,"live" if key in EXTRA else "room",key)
    if not entry["enabled"]:return False
    from prime_games.ai_policy import policy
    config=await policy(guild_id,"live" if key in EXTRA else "room",key)
    if not config["enabled"] or not config["max_bots"]:return False
    if user is not None:
        from command_policy_service import ensure_command_policy,CommandPolicyDenied
        try:await ensure_command_policy(guild_id,key,user,channel_id)
        except CommandPolicyDenied:return False
    return True


class AcademyView(discord.ui.View):
    def __init__(self,owner_id,guild_id,keys):
        super().__init__(timeout=600)
        self.owner_id=owner_id;self.guild_id=guild_id;self.keys=keys
        self.key=keys[0];self.count=1;self.level="medium";self.lock=asyncio.Lock()
        self.match=None;self.settings={};self.page=0;self.version=0
        self.rebuild()

    async def interaction_check(self,interaction):
        if interaction.user.id!=self.owner_id or interaction.guild_id!=self.guild_id:
            await interaction.response.send_message("هذه جلسة تدريب خاصة.",ephemeral=True)
            return False
        return True

    def embed(self):
        if self.match is None:
            return discord.Embed(title="PRIME AI ACADEMY",description=f"**{label(self.key)}**\nعدد الخصوم الآليين: {self.count} من {capacity(self.key)-1}\nالصعوبة: {LEVEL_NAMES[self.level]}\nاختر اللعبة والعدد، ثم ابدأ. التدريب لا يمنح عملات أو نقاط تصنيف.",color=0x715CE8)
        m=self.match
        status=("انتصرت!" if m.winner==1 else f"فاز {m.names[m.winner-1]}" if m.winner else "انتهى التدريب بالتعادل") if m.finished else "دورك الآن"
        description=f"**{status}** · {label(self.key)}\n{self.count} خصم آلي · {LEVEL_NAMES[self.level]} · {m.moves} حركة\nتدريب خاص بلا مكافآت."
        if m.key=="uno_visual" and not m.finished:
            hand=m.state.player(1).hand
            description+="\n**أوراقك:** "+ " · ".join(f"{i+1}. {c.label}" for i,c in enumerate(hand[:25]))
            if len(hand)>25:description+=f" … ({len(hand)} ورقة)"
        embed=discord.Embed(title="PRIME AI ACADEMY",description=description[:4000],color=0x715CE8)
        embed.set_image(url="attachment://prime-academy.png")
        return embed

    def add_select(self,row,placeholder,options,callback):
        sel=discord.ui.Select(row=row,placeholder=placeholder,options=options)
        async def choose(interaction):
            await callback(interaction,sel.values[0])
        sel.callback=choose;self.add_item(sel)

    def rebuild(self):
        self.clear_items()
        if self.match is None:
            async def game(i,value):
                async with self.lock:
                    if self.match is not None:return await i.response.send_message("بدأ التدريب بالفعل.",ephemeral=True)
                    self.key=value;self.count=min(self.count,capacity(value)-1);self.rebuild()
                    await i.response.edit_message(embed=self.embed(),view=self)
            async def count(i,value):
                async with self.lock:
                    if self.match is not None or not 1<=int(value)<capacity(self.key):return await i.response.send_message("حدّث اختيارك.",ephemeral=True)
                    self.count=int(value);self.rebuild();await i.response.edit_message(embed=self.embed(),view=self)
            async def level(i,value):
                async with self.lock:
                    if self.match is not None:return await i.response.send_message("بدأ التدريب بالفعل.",ephemeral=True)
                    self.level=value;self.rebuild();await i.response.edit_message(embed=self.embed(),view=self)
            self.add_select(0,"اختر اللعبة",[discord.SelectOption(label=label(k)[:100],value=k,default=k==self.key) for k in self.keys],game)
            self.add_select(1,"عدد لاعبي الكمبيوتر",[discord.SelectOption(label=f"{i} AI",value=str(i),default=i==self.count) for i in range(1,capacity(self.key))],count)
            self.add_select(2,"مستوى الصعوبة",[discord.SelectOption(label=LEVEL_NAMES[k],value=k,default=k==self.level) for k in (*LEVELS,"mixed")],level)
            start=discord.ui.Button(label="ابدأ التدريب",style=discord.ButtonStyle.success,row=3)
            async def launch(i):
                await i.response.defer()
                async with self.lock:
                    if self.match is not None:return
                    if not await permitted(self.guild_id,self.key,i.user,i.channel_id):
                        return await i.followup.send("اللعبة معطلة أو غير مسموحة في القناة.",ephemeral=True)
                    if self.guild_id is not None:
                        from prime_games.ai_policy import policy
                        from prime_games.ai_academy import EXTRA
                        config=await policy(self.guild_id,"live" if self.key in EXTRA else "room",self.key)
                        if self.count>config["max_bots"]:return await i.followup.send("عدد الكمبيوتر يتجاوز الحد الإداري.",ephemeral=True)
                    from prime_games.studio import KEYS as STUDIO_KEYS,profile
                    self.settings=await profile(self.guild_id,self.key) if self.guild_id is not None and self.key in STUDIO_KEYS else {}
                    self.match=TrainingMatch(self.key,self.count,self.level,self.settings)
                    self.version+=1;self.page=0
                    await self.refresh(i)
            start.callback=launch;self.add_item(start);return
        m=self.match
        if not m.finished:
            actions=m.actions()
            total=max(1,(len(actions)+24)//25)
            self.page=min(self.page,total-1)
            start=self.page*25
            expected=self.version
            async def move(i,value):
                await i.response.defer()
                async with self.lock:
                    if self.match is not m or expected!=self.version or m.finished:return
                    index=int(value)
                    if not 0<=index<len(actions):return
                    try:
                        await asyncio.to_thread(m.step,actions[index][1])
                        await asyncio.to_thread(m.run_ai)
                    except ValueError:
                        return await i.followup.send("الحركة غير متاحة؛ اختر حركة أخرى.",ephemeral=True)
                    self.version+=1;self.page=0
                    await self.refresh(i)
            if actions:
                self.add_select(0,"اختر حركتك",[discord.SelectOption(label=name[:100],value=str(index)) for index,(name,_) in enumerate(actions[start:start+25],start)],move)
            if total>1:
                for delta,title in ((-1,"السابق"),(1,"التالي")):
                    button=discord.ui.Button(label=title,row=1,disabled=not 0<=self.page+delta<total)
                    async def page(i,change=delta):
                        await i.response.defer()
                        async with self.lock:
                            if self.match is not m or expected!=self.version:return
                            self.page=max(0,min(total-1,self.page+change));self.rebuild()
                            await i.edit_original_response(view=self)
                    button.callback=page;self.add_item(button)
        restart=discord.ui.Button(label="إعادة المباراة",row=2,style=discord.ButtonStyle.success)
        async def reset(i):
            await i.response.defer()
            async with self.lock:
                if not await permitted(self.guild_id,self.key,i.user,i.channel_id):return await i.followup.send("اللعبة غير مسموحة.",ephemeral=True)
                if self.guild_id is not None:
                    from prime_games.ai_policy import policy
                    from prime_games.ai_academy import EXTRA
                    config=await policy(self.guild_id,"live" if self.key in EXTRA else "room",self.key)
                    if not config["enabled"] or self.count>config["max_bots"]:return await i.followup.send("تغير حد الكمبيوتر؛ اختر العدد من جديد.",ephemeral=True)
                    from prime_games.studio import KEYS as STUDIO_KEYS,profile
                    self.settings=await profile(self.guild_id,self.key) if self.key in STUDIO_KEYS else {}
                self.match=TrainingMatch(self.key,self.count,self.level,self.settings);self.version+=1;self.page=0
                await self.refresh(i)
        restart.callback=reset;self.add_item(restart)
        back=discord.ui.Button(label="تغيير اللعبة / العدد",row=2,style=discord.ButtonStyle.secondary)
        async def menu(i):
            await i.response.defer()
            async with self.lock:
                self.match=None;self.version+=1;self.page=0;self.rebuild()
                await i.edit_original_response(embed=self.embed(),attachments=[],view=self)
        back.callback=menu;self.add_item(back)

    async def refresh(self,interaction):
        self.rebuild()
        image=await asyncio.to_thread(self.match.image)
        file=await asyncio.to_thread(image_to_file,image,"prime-academy.png")
        try:await interaction.edit_original_response(embed=self.embed(),attachments=[file],view=self)
        finally:file.close()


async def open_academy(interaction):
    await interaction.response.defer(ephemeral=True,thinking=True)
    keys=[k for k in KEYS if await permitted(interaction.guild_id,k,interaction.user,interaction.channel_id)]
    if not keys:return await interaction.followup.send("لا توجد ألعاب تدريب مسموحة.",ephemeral=True)
    view=AcademyView(interaction.user.id,interaction.guild_id,keys)
    await interaction.followup.send(embed=view.embed(),view=view,ephemeral=True)

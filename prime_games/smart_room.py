"""Opt-in public casual rooms for supported reducers. Secret actions stay ephemeral."""
from __future__ import annotations
import asyncio
import discord
from game_engine import image_to_file
from prime_games.ai_academy import TrainingMatch,KEYS,capacity,label
from prime_games.ai_academy_ui import permitted
from prime_games.ai_policy import policy
from prime_games.computer_seats import seat,LEVELS

ROOMS={}
MAX_ROOMS=100


class MoveMenu(discord.ui.View):
    def __init__(self,room,user_id,actions,version,page=0):
        super().__init__(timeout=90)
        self.room=room;self.user_id=user_id;self.actions=actions;self.version=version
        self.page=page
        sel=discord.ui.Select(placeholder="اختر الحركة الخاصة بك",options=[discord.SelectOption(label=name[:100],value=str(i)) for i,(name,_) in enumerate(actions[page*25:(page+1)*25],page*25)])
        async def move(i):
            await i.response.defer(ephemeral=True)
            await room.move(i,user_id,version,actions[int(sel.values[0])][1])
        sel.callback=move;self.add_item(sel)
        if len(actions)>25:
            for d,name in ((-1,"السابق"),(1,"التالي")):
                b=discord.ui.Button(label=name,row=1,disabled=not 0<=page+d<(len(actions)+24)//25)
                async def change(i,delta=d):
                    if i.user.id!=user_id:return await i.response.send_message("القائمة خاصة باللاعب.",ephemeral=True)
                    await i.response.edit_message(view=MoveMenu(room,user_id,actions,version,page+delta))
                b.callback=change;self.add_item(b)

    async def interaction_check(self,i):
        if i.user.id!=self.user_id:
            await i.response.send_message("القائمة خاصة باللاعب.",ephemeral=True);return False
        return True


class SmartRoom(discord.ui.View):
    def __init__(self,host,guild_id,channel_id,keys):
        super().__init__(timeout=900)
        self.host=host.id;self.guild_id=guild_id;self.channel_id=channel_id;self.keys=keys;self.key=keys[0]
        self.humans={host.id:host.display_name};self.count=1;self.level="mixed";self.match=None
        self.lock=asyncio.Lock();self.version=0;self.message=None;self.closed=False
        self.rebuild()

    def embed(self):
        if self.match:
            m=self.match
            status=("الفائز: "+m.names[m.winner-1] if m.winner else "تعادل / انتهت المباراة") if m.finished else "الدور: "+m.names[m.current-1]
            e=discord.Embed(title="PRIME SMART LOBBY | "+label(self.key),description=f"**{status}**\nمباراة ودية · {len(self.humans)} لاعبين حقيقيين + {self.count} AI\nالحركات {m.moves} · المشاهدة متاحة للجميع · بلا عملات أو تصنيف.",color=0x8465EF)
            e.set_image(url="attachment://prime-smart-room.png");return e
        return discord.Embed(title="PRIME SMART LOBBY",description=f"**{label(self.key)}** · {len(self.humans)+self.count}/{capacity(self.key)}\n"+"\n".join(f"<@{uid}>" for uid in self.humans)+"\n"+" · ".join(seat(i,self.level).name for i in range(1,self.count+1))+"\nغير مصنف · المضيف يحدد الكمبيوتر والصعوبة.",color=0x8465EF)

    def rebuild(self):
        self.clear_items()
        if self.closed:return
        def button(name,row,fn,style=discord.ButtonStyle.secondary):
            b=discord.ui.Button(label=name,row=row,style=style);b.callback=fn;self.add_item(b)
        if self.match:
            if not self.match.finished:
                button("حركتي الخاصة",0,self.open_move,discord.ButtonStyle.primary)
            else:button("إعادة المواجهة",0,self.rematch,discord.ButtonStyle.success)
            button("إغلاق",0,self.close,discord.ButtonStyle.danger)
            return
        select=discord.ui.Select(row=0,placeholder="اختر اللعبة",options=[discord.SelectOption(label=label(k)[:100],value=k,default=k==self.key) for k in self.keys])
        async def game(i):
            await self.change(i,"game",select.values[0])
        select.callback=game;self.add_item(select)
        for name,op in (("انضمام","join"),("مغادرة","leave"),("+ AI","add"),("− AI","remove"),("ملء المقاعد","fill")):
            async def fn(i,a=op):await self.change(i,a)
            button(name,1,fn)
        difficulty=discord.ui.Select(row=2,placeholder="الصعوبة",options=[discord.SelectOption(label={"easy":"سهل","medium":"متوسط","hard":"صعب","mixed":"مختلط"}[k],value=k,default=k==self.level) for k in LEVELS])
        async def level(i):await self.change(i,"level",difficulty.values[0])
        difficulty.callback=level;self.add_item(difficulty)
        button("ابدأ",3,self.start,discord.ButtonStyle.success);button("إغلاق",3,self.close,discord.ButtonStyle.danger)

    async def change(self,i,op,value=None):
        await i.response.defer(ephemeral=True)
        async with self.lock:
            if self.closed or self.match:return
            if op not in {"join","leave"} and i.user.id!=self.host:return await i.followup.send("للمضيف فقط.",ephemeral=True)
            if op=="join":
                if i.user.bot or i.user.id in self.humans:return
                if len(self.humans)+self.count>=capacity(self.key):return await i.followup.send("الغرفة ممتلئة.",ephemeral=True)
                if not await permitted(self.guild_id,self.key,i.user,self.channel_id):return await i.followup.send("اللعبة غير مسموحة لك.",ephemeral=True)
                self.humans[i.user.id]=i.user.display_name
            elif op=="leave":
                if i.user.id!=self.host:self.humans.pop(i.user.id,None)
            elif op=="game":
                if value not in self.keys or len(self.humans)>=capacity(value):return await i.followup.send("سعة اللعبة لا تناسب اللاعبين.",ephemeral=True)
                self.key=value
            elif op=="level":
                self.level=value
            config=await policy(self.guild_id,"room",self.key)
            maximum=min(config["max_bots"],capacity(self.key)-len(self.humans)) if config["enabled"] else 0
            self.count=max(0,min(maximum,self.count+1 if op=="add" else self.count-1 if op=="remove" else maximum if op=="fill" else self.count))
            self.rebuild();await self.message.edit(embed=self.embed(),view=self,allowed_mentions=discord.AllowedMentions.none())

    async def start(self,i):
        await i.response.defer(ephemeral=True)
        async with self.lock:
            if i.user.id!=self.host or self.closed or self.match:return
            config=await policy(self.guild_id,"room",self.key)
            if not config["enabled"] or not 1<=self.count<=min(config["max_bots"],capacity(self.key)-len(self.humans)):return await i.followup.send("حدد عدد كمبيوتر مسموحًا أولًا.",ephemeral=True)
            for uid in self.humans:
                member=i.guild.get_member(uid)
                if member is None or not await permitted(self.guild_id,self.key,member,self.channel_id):return await i.followup.send("أحد المشاركين غير مسموح له باللعب.",ephemeral=True)
            from prime_games.studio import KEYS as STUDIO_KEYS,profile
            self.settings=await profile(self.guild_id,self.key) if self.key in STUDIO_KEYS else {}
            self.match=TrainingMatch(self.key,self.count,self.level,self.settings,humans=list(self.humans.values()))
            self.version+=1;await self.refresh()

    async def open_move(self,i):
        async with self.lock:
            m=self.match
            if not m or m.finished or self.closed:return await i.response.send_message("انتهت المباراة.",ephemeral=True)
            humans=list(self.humans)
            if i.user.id not in humans or m.current!=humans.index(i.user.id)+1:return await i.response.send_message("ليس دورك.",ephemeral=True)
            actions=m.actions()
            if not actions:return await i.response.send_message("لا توجد حركة متاحة.",ephemeral=True)
            await i.response.send_message("حركاتك الخاصة لهذه الجولة.",view=MoveMenu(self,i.user.id,actions,self.version),ephemeral=True)

    async def move(self,i,uid,version,action):
        async with self.lock:
            humans=list(self.humans)
            if self.closed or not self.match or self.match.finished or uid not in humans or i.user.id!=uid or version!=self.version or self.match.current!=humans.index(uid)+1:return await i.followup.send("هذه الحركة قديمة.",ephemeral=True)
            try:
                await asyncio.to_thread(self.match.step,action)
                await asyncio.to_thread(self.match.run_ai)
            except ValueError:return await i.followup.send("حركة غير صالحة.",ephemeral=True)
            self.version+=1;await self.refresh()
            await i.followup.send("تم تسجيل الحركة.",ephemeral=True)

    async def refresh(self):
        self.rebuild()
        image=await asyncio.to_thread(self.match.image)
        f=await asyncio.to_thread(image_to_file,image,"prime-smart-room.png")
        try:await self.message.edit(embed=self.embed(),attachments=[f],view=self,allowed_mentions=discord.AllowedMentions.none())
        finally:f.close()

    async def rematch(self,i):
        await i.response.defer(ephemeral=True)
        async with self.lock:
            if i.user.id!=self.host or self.closed or not self.match or not self.match.finished:return
            self.match=None;self.version+=1;self.rebuild();await self.message.edit(embed=self.embed(),view=self,attachments=[])

    async def close(self,i):
        if i.user.id!=self.host and not i.permissions.manage_messages:return await i.response.send_message("للمضيف أو المشرف.",ephemeral=True)
        await i.response.defer()
        await self.on_timeout()

    async def on_timeout(self):
        async with self.lock:
            self.closed=True;self.stop();ROOMS.pop((self.guild_id,self.channel_id),None)
            if self.message:
                try:await self.message.edit(view=None)
                except discord.HTTPException:pass


async def open_smart_room(i):
    if i.guild_id is None:return await i.response.send_message("داخل السيرفر فقط.",ephemeral=True)
    await i.response.defer(ephemeral=True,thinking=True)
    key=(i.guild_id,i.channel_id)
    if key in ROOMS or len(ROOMS)>=MAX_ROOMS:return await i.followup.send("توجد غرفة أو بلغ النظام الحد الأقصى.",ephemeral=True)
    from prime_games.ai_academy import EXTRA
    keys=[]
    for game in KEYS:
        if game in EXTRA:continue
        p=await policy(i.guild_id,"room",game)
        if p["enabled"] and p["max_bots"] and await permitted(i.guild_id,game,i.user,i.channel_id):keys.append(game)
    if not keys:return await i.followup.send("لا توجد ألعاب AI متاحة.",ephemeral=True)
    view=SmartRoom(i.user,i.guild_id,i.channel_id,keys)
    config=await policy(i.guild_id,"room",view.key);view.count=min(config["max_bots"],max(1,config["default_bots"]));view.level=config["level"];view.rebuild()
    if key in ROOMS:return await i.followup.send("توجد غرفة.",ephemeral=True)
    ROOMS[key]=view
    try:view.message=await i.channel.send(embed=view.embed(),view=view,allowed_mentions=discord.AllowedMentions.none())
    except Exception:ROOMS.pop(key,None);raise
    await i.followup.send("فتحت غرفة AI العامة.",ephemeral=True)

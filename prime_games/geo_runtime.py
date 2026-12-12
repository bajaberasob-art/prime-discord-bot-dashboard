"""Registered Geo Hunt event, coordinated with the existing Party runtime."""
import asyncio
import logging
import math
import secrets
import time
from collections import defaultdict
import discord
from game_engine import get_circular_avatar,image_to_file
from prime_games.party_core import Round,record_round,settings
from prime_games.party_data import COUNTRIES
from prime_games.party_media import world_geometry
from prime_games.geo_settings import geo_settings
from prime_games.game_catalog import game_entry
from prime_games.geo_source import GeoSource,hint_region
from prime_games.geo_visual import map_art,score_art
from prime_games.computer_seats import actor_label
from prime_games.party_ai import answer_round

logger=logging.getLogger(__name__)
MIN_PLAYERS=1
MAX_PLAYERS=8


class GeoLobby(discord.ui.View):
    def __init__(self,event,policy):
        super().__init__(timeout=policy["lobby_seconds"]+10)
        self.event=event;self.policy=policy;self.players=[event.host]+[p.id for p in getattr(event,"bots",[])];self.ready=asyncio.Event()
        self.cancelled=False;self.lock=asyncio.Lock()
        self.ends=int(time.time())+policy["lobby_seconds"]
        self.message=None

    def embed(self):
        e=discord.Embed(title=f"PRIME · {getattr(self.event,'display_name',None) or 'GEO HUNT'}",description="صور حقيقية من العالم. اكتب تخمينك مرة واحدة في كل جولة؛ الأقرب يحصل على نقاط أكثر. أعلى مجموع يفوز. يمكنك اللعب منفرداً أو مع أصدقائك؛ الغرفة تتسع لثمانية لاعبين.",color=0x7893AD)
        e.add_field(name=f"المشاركون ({len(self.players)}/{MAX_PLAYERS})",value="\n".join(f"{actor_label(uid)}" for uid in self.players),inline=False)
        if getattr(self.event,"bots",[]):e.add_field(name="نوع المباراة",value="ودية مع AI · بلا تصنيف",inline=False)
        e.add_field(name="الجولات",value=str(self.policy["rounds"]))
        e.add_field(name="وقت الجولة",value=f"{self.policy['seconds']} ثانية")
        e.add_field(name="البدء التلقائي",value=f"<t:{self.ends}:R>")
        e.set_footer(text="PRIME ARCADE • COUNTRY CHALLENGE")
        return e

    async def on_timeout(self):
        self.ready.set()

    async def change(self,interaction,action):
        await interaction.response.defer()
        async with self.lock:
            if self.ready.is_set() or interaction.user.bot:
                return await interaction.followup.send("أغلقت غرفة الانتظار.",ephemeral=True)
            uid=interaction.user.id
            if action=="join":
                if uid not in self.players:
                    if len(self.players)>=MAX_PLAYERS:return await interaction.followup.send("الغرفة ممتلئة.",ephemeral=True)
                    self.players.append(uid)
            elif action=="leave":
                if uid==self.event.host:return await interaction.followup.send("يمكن للمضيف إلغاء الغرفة.",ephemeral=True)
                if uid in self.players:self.players.remove(uid)
            elif action in ("start","cancel"):
                if uid!=self.event.host and not interaction.permissions.manage_messages:
                    return await interaction.followup.send("للمضيف أو المشرف فقط.",ephemeral=True)
                if action=="start" and len(self.players)<MIN_PLAYERS:
                    return await interaction.followup.send("تحتاج إلى لاعب واحد على الأقل.",ephemeral=True)
                self.cancelled=action=="cancel";self.ready.set()
            if len(self.players)==MAX_PLAYERS:self.ready.set()
            await interaction.message.edit(embed=self.embed(),view=None if self.ready.is_set() else self,allowed_mentions=discord.AllowedMentions.none())

    @discord.ui.button(label="دخول اللعبة",style=discord.ButtonStyle.success)
    async def join(self,interaction,button):await self.change(interaction,"join")

    @discord.ui.button(label="خروج",style=discord.ButtonStyle.secondary)
    async def leave(self,interaction,button):await self.change(interaction,"leave")

    @discord.ui.button(label="بدء",style=discord.ButtonStyle.primary)
    async def start(self,interaction,button):await self.change(interaction,"start")

    @discord.ui.button(label="إلغاء",style=discord.ButtonStyle.danger)
    async def cancel(self,interaction,button):await self.change(interaction,"cancel")


class GeoHint(discord.ui.View):
    def __init__(self,event,round_,code,seconds):
        super().__init__(timeout=seconds+5)
        self.event=event;self.round=round_;self.code=code

    @discord.ui.button(label="تلميح · خصم 25%",emoji="💡",style=discord.ButtonStyle.secondary)
    async def hint(self,interaction,button):
        r=self.round;uid=interaction.user.id
        if self.event.current is not r or r.closed or time.monotonic()>=r.deadline or uid not in r.eligible or uid in r.guesses:
            return await interaction.response.send_message("التلميح متاح للمشاركين قبل تثبيت التخمين فقط.",ephemeral=True)
        r.hints_used.add(uid)
        await interaction.response.send_message(f"المنطقة: **{hint_region(self.code)}**. تخصم 25% من نقاط هذه الجولة.",ephemeral=True)


async def wait_for_geo_round(round_,question,embed):
    """Use a monotonic deadline; refresh the visible countdown every five seconds.

    The timer is not reset by a guess, hint, or failed Discord edit.
    All participants may finish early by locking in their guesses.
    """
    while not round_.event.is_set():
        remaining=round_.deadline-time.monotonic()
        if remaining<=0:break
        try:
            await asyncio.wait_for(round_.event.wait(),timeout=min(5,remaining))
        except asyncio.TimeoutError:
            remaining=round_.deadline-time.monotonic()
            if remaining<=0 or round_.event.is_set():break
            embed.set_field_at(0,name="الوقت المتبقي",value=f"**{math.ceil(remaining)} ثانية** · <t:{int(time.time()+remaining)}:R>",inline=True)
            embed.set_field_at(1,name="التخمينات المسجلة",value=f"{len(round_.guesses)}/{len(round_.eligible)}",inline=True)
            try:
                await asyncio.wait_for(question.edit(embed=embed),timeout=min(3,remaining))
            except (discord.HTTPException,asyncio.TimeoutError):
                pass


async def run_geo(event,channel,guild_id):
    policy=await geo_settings(guild_id)
    lobby=GeoLobby(event,policy)
    event_id=secrets.token_hex(12)
    totals=defaultdict(int)
    hint=None;question=None
    try:
        lobby.message=await channel.send(embed=lobby.embed(),view=lobby,allowed_mentions=discord.AllowedMentions.none())
        try:await asyncio.wait_for(lobby.ready.wait(),timeout=policy["lobby_seconds"])
        except asyncio.TimeoutError:lobby.ready.set()
        async with lobby.lock:
            players=tuple(lobby.players)
            await lobby.message.edit(view=None)
        lobby.stop()
        if lobby.cancelled or len(players)<MIN_PLAYERS:
            await channel.send("ألغيت اللعبة لعدم اكتمال اللاعبين أو بطلب المضيف.")
            return
        bots={p.id:p for p in getattr(event,"bots",[])}
        members=[bots.get(uid) or channel.guild.get_member(uid) for uid in players]
        avatars=dict(zip(players,await asyncio.gather(*(get_circular_avatar(m,96,timeout=2) for m in members))))
        names={uid:getattr(m,"display_name",f"Player {i+1}") for i,(uid,m) in enumerate(zip(players,members))}
        for uid in players:totals[uid]=0
        source=GeoSource(policy["source"])
        completed=0
        for index in range(1,policy["rounds"]+1):
            if not (await settings(guild_id))["enabled"] or not (await game_entry(guild_id,"party","geo"))["enabled"]:break
            media=await source.next()
            if media is None:
                await channel.send("نفدت الصور المتاحة من المصادر. انتهت اللعبة دون احتساب جولات غير معروضة.")
                break
            puzzle,photo,credit=media
            round_=Round(puzzle,float("inf"),eligible=frozenset(players),geo_max=policy["points"],geo_cutoff=policy["cutoff_km"])
            hint=GeoHint(event,round_,puzzle.location[0],policy["seconds"])
            if not policy["hints"]:hint.clear_items()
            from prime_games.geo_guess_ui import add_guess_controls
            add_guess_controls(hint,event,round_)
            e=discord.Embed(title=f"{event.display_name or 'GEO HUNT'} | {index}/{policy['rounds']}",description=f"أمامك **{policy['seconds']} ثانية**. اختر الدولة من القائمة أو أدخل الإحداثيات؛ ويمكنك الكتابة كما في السابق. تخمين واحد لكل مشارك.\nالدولة تمثل نقطة عاصمتها تقريباً.\nالمصدر: {discord.utils.escape_markdown(credit.split(' | ')[0])}\nتفاصيل الترخيص: ||{credit}||",color=0x7893AD)
            provider="Mapillary" if credit.startswith("Mapillary ") else "Wikimedia Commons"
            e.add_field(name="الوقت المتبقي",value=f"**{policy['seconds']} ثانية**",inline=True)
            e.add_field(name="التخمينات المسجلة",value=f"0/{len(players)}",inline=True)
            e.set_footer(text=f"PRIME ARCADE • {provider}")
            e.set_image(url="attachment://prime-geo-photo.png")
            question=await channel.send(embed=e,file=image_to_file(photo,"prime-geo-photo.png"),view=hint,allowed_mentions=discord.AllowedMentions.none())
            round_.message_id=question.id;round_.deadline=time.monotonic()+policy["seconds"]
            event.current=round_
            bot_task=asyncio.create_task(answer_round(round_,list(bots.values()),policy["seconds"])) if bots else None
            try:await wait_for_geo_round(round_,question,e)
            finally:
                if bot_task:bot_task.cancel();await asyncio.gather(bot_task,return_exceptions=True)
            rows=round_.results();event.current=None
            if hint:hint.stop()
            e.set_field_at(0,name="حالة الجولة",value="**انتهت الجولة**",inline=True)
            e.set_field_at(1,name="التخمينات المسجلة",value=f"{len(round_.guesses)}/{len(players)}",inline=True)
            try:await question.edit(embed=e,view=None)
            except discord.HTTPException:pass
            if not bots:await record_round(event_id,index,guild_id,"geo",rows)
            gains={r[0]:r[1] for r in rows}
            for uid,points in gains.items():totals[uid]+=points
            completed=index
            code,place,*_=puzzle.location
            desc=f"**{COUNTRIES[code][0]} · {place}**\n"
            desc+="\n".join(f"#{i+1} {actor_label(r[0])} · {r[3]} · {r[2]:,.0f} كم · +{r[1]:,}" if r[2] is not None else f"{actor_label(r[0])} · لم يجب في الوقت المحدد · **+0**" for i,r in enumerate(rows)) or "لا توجد تخمينات."
            geometry=await world_geometry()
            mapfile=await asyncio.to_thread(map_art,puzzle.location,[r for r in rows if r[2] is not None],geometry,avatars)
            result=discord.Embed(title="كشف الموقع",description=desc,color=0xB8A17D);result.set_image(url="attachment://prime-geo-map.png")
            await channel.send(embed=result,file=mapfile,allowed_mentions=discord.AllowedMentions.none())
            scores=await asyncio.to_thread(score_art,players,totals,gains,names,avatars,index,policy["rounds"],unanswered=frozenset(players)-round_.guesses.keys())
            board=discord.Embed(title="ترتيب الجولة",color=0x7893AD);board.set_image(url="attachment://prime-geo-scores.png")
            await channel.send(embed=board,file=scores)
            if index<policy["rounds"]:await asyncio.sleep(3)
        if completed:
            ordered=sorted(players,key=lambda u:(-totals[u],u))
            best=totals[ordered[0]]
            winners=[u for u in ordered if totals[u]==best] if best>0 else []
            if len(players)==1:
                desc=f"انتهى التحدي الفردي · مجموعك **{best:,} نقطة**\n\n"
            else:
                desc=("الفائز: "+" · ".join(f"{actor_label(u)}" for u in winners) if winners else "لا يوجد فائز") + "\n\n"
            desc+="\n".join(f"#{i+1} {actor_label(u)} · {totals[u]:,} نقطة" for i,u in enumerate(ordered))
            await channel.send(embed=discord.Embed(title=f"{event.display_name or 'GEO HUNT'} | النتيجة النهائية",description=desc,color=0xB8A17D),allowed_mentions=discord.AllowedMentions.none())
    finally:
        lobby.stop()
        if hint:hint.stop()
        if event.current:event.current.closed=True
        for msg in (lobby.message,question):
            if msg:
                try:await msg.edit(view=None)
                except discord.HTTPException:pass

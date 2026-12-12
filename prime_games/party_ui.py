"""Open channel-wide events with first-correct and distance-scored rounds."""
import asyncio
import logging
import secrets
import time
from collections import defaultdict
from dataclasses import dataclass,field
from prime_games.computer_seats import actor_label
from prime_games.party_ai import participants,answer_round
import discord
from prime_games.party_data import GAMES,puzzles_for
from prime_games.party_core import Round,record_round,party_ranks,settings
from prime_games.party_media import load_puzzle_image,prompt_art,reveal_map,world_geometry
from command_policy_service import ensure_command_policy,CommandPolicyDenied
from prime_games.launch_context import LaunchContext
from prime_games.game_catalog import catalog,game_entry

logger=logging.getLogger(__name__)


@dataclass
class Event:
    host:int
    game:str
    task:object=None
    current:object=None
    display_name:str=""
    bots:list=field(default_factory=list)


class PartyRuntime:
    def __init__(self):
        self.events={}

    def cancel_all(self):
        for event in tuple(self.events.values()):
            if event.task:event.task.cancel()

    async def open(self,interaction,game,bot_count=None,level=None):
        interaction=LaunchContext.from_origin(interaction)
        if interaction.guild is None or interaction.channel is None:
            return await interaction.notify("داخل السيرفر فقط.")
        if game not in GAMES:return await interaction.notify("اللعبة غير متاحة.")
        await interaction.ack()
        try:
            await ensure_command_policy(interaction.guild_id,"game party",interaction.user,interaction.channel_id)
        except CommandPolicyDenied:
            return await interaction.notify("لا تملك صلاحية تشغيل ألعاب الروم هنا.")
        profile=await game_entry(interaction.guild_id,"party",game)
        if not profile["enabled"]:return await interaction.notify("هذه اللعبة معطلة من الإدارة.")
        policy=await settings(interaction.guild_id)
        key=(interaction.guild_id,interaction.channel_id)
        if not policy["enabled"]:
            return await interaction.notify("ألعاب الروم معطلة من الإدارة.")
        if key in self.events:
            return await interaction.notify("توجد فعالية قائمة في هذه القناة.")
        if sum(guild==key[0] for guild,_ in self.events)>=3 or len(self.events)>=50:
            return await interaction.notify("وصلت الفعاليات إلى حد التشغيل.")
        from prime_games.ai_policy import policy as ai_policy
        config=await ai_policy(interaction.guild_id,"party",game)
        count=(config["default_bots"] if config["enabled"] else 0) if bot_count is None else bot_count
        level=level or config["level"]
        from prime_games.computer_seats import LEVELS
        if type(count) is not int or not 0<=count<=config["max_bots"] or (count and not config["enabled"]) or level not in LEVELS:return await interaction.notify("عدد أو مستوى الكمبيوتر غير مسموح.")
        if key in self.events:return await interaction.notify("توجد فعالية قائمة في هذه القناة.")
        event=Event(interaction.user.id,game,display_name=profile["name"],bots=participants(count,level))
        self.events[key]=event
        event.task=asyncio.create_task(self.run(key,event,interaction.channel,policy))
        def release(_task):
            if self.events.get(key) is event:self.events.pop(key,None)
        event.task.add_done_callback(release)
        await interaction.notify("فتحت غرفة Geo Hunt في القناة." if game=="geo" else "بدأت الفعالية في القناة. جميع الأعضاء يستطيعون المشاركة.")

    async def stop(self,interaction):
        interaction=LaunchContext.from_origin(interaction)
        key=(interaction.guild_id,interaction.channel_id)
        event=self.events.get(key)
        if not event:
            return await interaction.notify("لا توجد فعالية نشطة.")
        if interaction.user.id!=event.host and not interaction.permissions.manage_messages:
            return await interaction.notify("الإيقاف متاح للمضيف أو المشرف.")
        if event.current:event.current.closed=True
        event.task.cancel()
        await interaction.notify("تم إيقاف الفعالية.")

    async def on_message(self,message):
        if message.guild is None or message.author.bot or not message.content or len(message.content)>160:return
        event=self.events.get((message.guild.id,message.channel.id))
        if not event or not event.current:return
        if event.current.accept(message.author.id,message.content,message.id):
            try:
                await message.add_reaction("✅")
            except discord.HTTPException:
                pass

    async def run(self,key,event,channel,policy):
        event_id=secrets.token_hex(12)
        totals=defaultdict(int)
        try:
            if event.game=="geo":
                from prime_games.geo_runtime import run_geo
                await run_geo(event,channel,key[0])
                return
            puzzles=puzzles_for(event.game,policy["rounds"])
            for index,puzzle in enumerate(puzzles,1):
                if not (await settings(key[0]))["enabled"] or not (await game_entry(key[0],"party",event.game))["enabled"]:
                    await channel.send("تم تعطيل ألعاب الروم من الإدارة.")
                    break
                event.current=None
                try:
                    photo,credit=await load_puzzle_image(puzzle)
                except Exception:
                    logger.warning("Party media unavailable for %s",event.game,exc_info=True)
                    await channel.send("تعذر جلب صورة الجولة من المصدر؛ تم تخطيها دون نقاط.")
                    continue
                if puzzle.flash:
                    flash=await channel.send(embed=discord.Embed(title="FLASH MEMORY",description=f"احفظ الرقم: **{puzzle.flash}**",color=0x64748B))
                    await asyncio.sleep(3)
                    try:
                        await flash.delete()
                    except discord.HTTPException:
                        try:await flash.edit(embed=discord.Embed(title="FLASH MEMORY",description="انتهى وقت الحفظ.",color=0x64748B))
                        except discord.HTTPException:
                            await channel.send("تعذر إخفاء الرقم؛ تم تخطي الجولة.")
                            continue
                # Display photo without answer-revealing filename. Attribution stays
                # attached to original message immediately, in a spoiler if necessary.
                embed=discord.Embed(title=f"{event.display_name or GAMES[event.game]} | {index}/{len(puzzles)}",
                    description=puzzle.prompt+f"\n\nالوقت: **{policy['seconds']} ثانية**"+(f"\n{len(event.bots)} AI · منافسة ودية بلا تصنيف" if event.bots else "")+("\nتخمين الدولة يمثل موقع عاصمتها تقريباً." if puzzle.location else "\nأول إجابة صحيحة فقط تحصل على 100 نقطة."),
                    color=0x64748B)
                if credit:embed.set_footer(text="مصدر الصورة في السطر المخصص أسفل السؤال")
                art=await asyncio.to_thread(prompt_art,event.game.upper(),puzzle.image_text or puzzle.prompt,photo)
                embed.set_image(url="attachment://prime-party.png")
                message=await channel.send(content=f"مصدر الصورة: ||{credit}||" if credit else None,embed=embed,file=art,allowed_mentions=discord.AllowedMentions.none())
                round_=Round(puzzle,time.monotonic()+policy["seconds"],message.id)
                event.current=round_
                bot_task=asyncio.create_task(answer_round(round_,event.bots,policy["seconds"])) if event.bots else None
                try:await asyncio.wait_for(round_.event.wait(),timeout=policy["seconds"])
                except asyncio.TimeoutError:pass
                finally:
                    if bot_task:bot_task.cancel();await asyncio.gather(bot_task,return_exceptions=True)
                rows=round_.results()
                event.current=None
                if not event.bots:await record_round(event_id,index,key[0],event.game,rows)
                for row in rows:totals[row[0]]+=row[1]
                if puzzle.location:
                    from prime_games.party_data import COUNTRIES
                    code,place,*_=puzzle.location
                    desc=f"الموقع: **{place}، {COUNTRIES[code][0]}**\n"
                    desc+="\n".join(f"**#{i+1}** <@{r[0]}> · {r[3]} · {r[2]:,.0f} كم · **{r[1]}** نقطة" for i,r in enumerate(rows[:15])) or "لا توجد تخمينات صحيحة الصيغة."
                    result=discord.Embed(title="كشف الخريطة",description=desc,color=0xC1A678)
                    geometry=await world_geometry()
                    art=await asyncio.to_thread(reveal_map,puzzle.location,rows,geometry)
                    result.set_image(url="attachment://prime-geo-result.png")
                    await channel.send(embed=result,file=art,allowed_mentions=discord.AllowedMentions.none())
                else:
                    desc=f"الإجابة: **{puzzle.answers[0]}**\n"
                    desc+=f"{actor_label(rows[0][0])} أول إجابة صحيحة · +100 نقطة" if rows else "انتهى الوقت دون إجابة صحيحة."
                    await channel.send(embed=discord.Embed(title="نتيجة الجولة",description=desc,color=0xC1A678),allowed_mentions=discord.AllowedMentions.none())
                if index<len(puzzles):await asyncio.sleep(3)
            ranked=sorted(totals.items(),key=lambda x:(-x[1],x[0]))[:10]
            desc="\n".join(f"**#{i+1}** {actor_label(uid)} · {score:,} نقطة" for i,(uid,score) in enumerate(ranked)) or "لا توجد نقاط لهذه الفعالية."
            await channel.send(embed=discord.Embed(title="PRIME PARTY | النتائج النهائية",description=desc,color=0xC1A678),allowed_mentions=discord.AllowedMentions.none())
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Party event failed")
            try:await channel.send("توقفت الفعالية بسبب خطأ. النقاط المسجلة محفوظة.")
            except discord.HTTPException:pass
        finally:
            if self.events.get(key) is event:self.events.pop(key,None)


class PartyMenu(discord.ui.View):
    def __init__(self,runtime,owner,profiles=None):
        super().__init__(timeout=180)
        self.runtime=runtime;self.owner=owner
        options=[discord.SelectOption(label=(profiles or {}).get(key,{}).get("name",label),value=key) for key,label in GAMES.items() if (profiles or {}).get(key,{}).get("enabled",True)]
        if options:
            select=discord.ui.Select(placeholder="اختر لعبة لكل أعضاء الروم",options=options)
            async def launch(interaction):await runtime.open(interaction,select.values[0])
            select.callback=launch;self.add_item(select)
        legacy=discord.ui.Button(label="الألعاب الجماعية الأخرى",style=discord.ButtonStyle.secondary,row=1)
        from prime_games.legacy_ui import open_legacy_library
        legacy.callback=open_legacy_library;self.add_item(legacy)
        rank=discord.ui.Button(label="متصدرو ألعاب الروم",style=discord.ButtonStyle.secondary,row=1)
        async def ranks(interaction):
            await interaction.response.defer(ephemeral=True,thinking=True)
            rows=await party_ranks(interaction.guild_id)
            await interaction.followup.send(embed=discord.Embed(title="PRIME PARTY | المتصدرون",description="\n".join(f"#{i+1} {actor_label(uid)} · {score:,}" for i,(uid,score) in enumerate(rows)) or "لا توجد نتائج بعد.",color=0x64748B),ephemeral=True,allowed_mentions=discord.AllowedMentions.none())
        rank.callback=ranks;self.add_item(rank)

    async def interaction_check(self,interaction):
        if interaction.user.id!=self.owner:
            await interaction.response.send_message("هذه القائمة خاصة بصاحبها.",ephemeral=True)
            return False
        return True


async def open_party_menu(interaction,runtime):
    if interaction.guild_id is None:return await interaction.response.send_message("داخل السيرفر فقط.",ephemeral=True)
    embed=discord.Embed(title="PRIME PARTY",description="ألعاب مباشرة لكل أعضاء الروم. اختر لعبة للبدء؛ لا يلزم تسجيل مسبق. النقاط مستقلة عن العملات.\n\nGeo Hunt: غرفة من 1–8 لاعبين، تخمين واحد ثم خريطة تكشف المسافات.\nبقية الألعاب: أول إجابة صحيحة تفوز.",color=0x64748B)
    await interaction.response.send_message(embed=embed,view=PartyMenu(runtime,interaction.user.id,{r["key"]:r for r in await catalog(interaction.guild_id) if r["family"]=="party"}),ephemeral=True)

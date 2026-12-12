"""Blind Vaults Auction game."""
from __future__ import annotations
from prime_games.computer_seats import is_ai,choose,response_delay,actor_label
from prime_games.studio_rules import setting as rule_setting
from prime_games.studio import studio_method
import asyncio,logging,random,math
from dataclasses import dataclass
from typing import Sequence
import discord
from discord import app_commands
from discord.ext import commands
from PIL import Image,ImageDraw
from game_engine import CYAN,GREEN,MUTED,PURPLE,RED,WHITE,_font,draw_arabic_text,draw_progress_bar,draw_status_avatar,get_circular_avatar,create_luxury_canvas,draw_glow_panel,image_to_file,UniversalLobbyView
logger=logging.getLogger("PrimeBlindVaults")
VAULTS=(1,2,3);BID_STEPS=(100,250,500);ROUND_SECONDS=10

@dataclass
class VaultPlayer:
    member:object
    cash:int=5000
    points:int=10
    status:str="active"
    @property
    def user_id(self):return int(getattr(self.member,"id"))
    @property
    def name(self):return str(getattr(self.member,"display_name",getattr(self.member,"name","Player")))

@dataclass
class AuctionRound:
    number:int
    contents:dict[int,str]
    multiplier:int
    probe_user_id:int
    probe_hint:str
    current_bid:int=0
    leader_id:int|None=None
    withdrawn:set[int]|None=None
    resolved:bool=False
    chosen_vault:int|None=None
    def __post_init__(self):
        if self.withdrawn is None:self.withdrawn=set()
    @classmethod
    def create(cls,n,players,rng=None):
        rng=rng or random;order=list(VAULTS);rng.shuffle(order)
        contents={order[0]:"legendary",order[1]:"normal",order[2]:"trap"}
        v=rng.choice(VAULTS);kind=contents[v]
        hints={"legendary":"الخزنة {} فيها الكنز الأسطوري.".format(v),"normal":"الخزنة {} آمنة لكنها ليست الأسطورية.".format(v),"trap":"الخزنة {} مفخخة!".format(v)}
        p=rng.choice([p for p in players if p.status=="active"])
        return cls(n,contents,rng.randint(3,4),p.user_id,hints[kind])

def validate_bid(player,amount,current_bid):
    if player.status!="active":raise ValueError("أنت خارج المزاد.")
    if amount not in BID_STEPS:raise ValueError("مزايدة غير صالحة.")
    if player.cash<current_bid+amount:raise ValueError("رصيدك لا يكفي.")

def resolve_auction_round(players,state,vault):
    if state.resolved:raise ValueError("round_already_resolved")
    if vault not in VAULTS:raise ValueError("invalid_vault")
    p=next((p for p in players if p.user_id==state.leader_id and p.status=="active"),None)
    state.resolved=True
    if p is None or state.current_bid<=0:return {"winner_id":None,"vault":vault,"content":state.contents[vault],"payout":0,"multiplier":state.multiplier}
    bid=state.current_bid;p.cash-=bid;kind=state.contents[vault];gain=0
    if kind=="legendary":gain=bid*state.multiplier;p.cash+=gain;p.points+=5
    elif kind=="normal":gain=int(bid*1.2);p.cash+=gain;p.points+=1
    else:p.points=max(0,p.points-3);p.status="trapped" if p.points==0 else p.status
    return {"winner_id":p.user_id,"vault":vault,"content":kind,"bid":bid,"payout":gain,"multiplier":state.multiplier}

def render_vault_board(players,*,round_number,current_bid,leader_id,seconds_left,result=None,avatars=None):
    from prime_games.eclipse_phase4 import vaults
    return vaults(players,round_number=round_number,current_bid=current_bid,leader_id=leader_id,seconds_left=seconds_left,result=result,avatars=avatars)

class VaultAuctionView(discord.ui.View):
    def __init__(self,g):
        super().__init__(timeout=None);self.g=g;self.round_number=g.round_number
        select=discord.ui.Select(placeholder="اختر الخزنة إذا كنت المتصدر",row=2,options=[discord.SelectOption(label=f"الخزنة {n}",value=str(n)) for n in VAULTS])
        async def choose(i):
            try:await g.choose_vault(int(i.user.id),int(select.values[0]),expected_round=self.round_number)
            except ValueError as e:await i.response.send_message(str(e),ephemeral=True);return
            await i.response.send_message("تم حفظ اختيار خزنتك سرًا.",ephemeral=True)
        select.callback=choose;self.add_item(select)
    async def bid(self,i,n):
        try:await self.g.place_bid(int(i.user.id),n,expected_round=self.round_number)
        except ValueError as e:await i.response.send_message(str(e),ephemeral=True);return
        await i.response.send_message("تمت المزايدة +$"+str(n)+". السعر الحالي $"+format(self.g.round.current_bid,","),ephemeral=True)
    @discord.ui.button(label="+100",style=discord.ButtonStyle.primary,row=0)
    async def b100(self,i,b):await self.bid(i,100)
    @discord.ui.button(label="+250",style=discord.ButtonStyle.primary,row=0)
    async def b250(self,i,b):await self.bid(i,250)
    @discord.ui.button(label="+500",style=discord.ButtonStyle.primary,row=0)
    async def b500(self,i,b):await self.bid(i,500)
    @discord.ui.button(label="انسحاب",style=discord.ButtonStyle.secondary,row=0)
    async def leave(self,i,b):
        try:await self.g.withdraw(int(i.user.id),expected_round=self.round_number)
        except ValueError as e:await i.response.send_message(str(e),ephemeral=True);return
        await i.response.send_message("انسحبت من الجولة.",ephemeral=True)
    @discord.ui.button(label="المسبار السري",style=discord.ButtonStyle.success,row=1)
    async def probe(self,i,b):
        if self.round_number!=self.g.round_number or self.g.round.resolved:await i.response.send_message("انتهت الجولة.",ephemeral=True);return
        if int(i.user.id)!=self.g.round.probe_user_id:await i.response.send_message("المسبار مخصص للاعب آخر.",ephemeral=True);return
        if self.g.probe_claimed:await i.response.send_message("استُخدم المسبار.",ephemeral=True);return
        self.g.probe_claimed=True;await i.response.send_message("🛰️ تلميح مؤكد: "+self.g.round.probe_hint,ephemeral=True)

class BlindVaultsGame:
    def __init__(self,cog,members,rng=None):
        self.cog=cog;self.players=[VaultPlayer(m) for m in members];self.rng=rng or random.Random();self.round_number=1
        self.round=AuctionRound.create(1,self.players,self.rng);self.message=None;self.avatars={};self.probe_claimed=False;self.result=None
        self.event=asyncio.Event();self.lock=asyncio.Lock();self.view=VaultAuctionView(self);self.finished=False
    async def place_bid(self,uid,n,*,expected_round=None):
        async with self.lock:
            p=next((p for p in self.players if p.user_id==uid),None)
            if not p:raise ValueError("أنت لست لاعبًا.")
            if (expected_round is not None and expected_round!=self.round_number) or self.finished or self.round.resolved:raise ValueError("انتهت الجولة.")
            if p.status!="active" or uid in self.round.withdrawn:raise ValueError("أنت منسحب أو خارج المزاد.")
            validate_bid(p,n,self.round.current_bid);bid=self.round.current_bid+n
            if bid>p.cash:raise ValueError("رصيدك لا يكفي.")
            if self.round.leader_id!=uid:self.round.chosen_vault=None
            self.round.current_bid=bid;self.round.leader_id=uid;self.event.set()
    async def choose_vault(self,uid,vault,*,expected_round=None):
        async with self.lock:
            if self.finished or self.round.resolved or (expected_round is not None and expected_round!=self.round_number):raise ValueError("انتهت الجولة.")
            if uid!=self.round.leader_id or vault not in VAULTS:raise ValueError("اختيار الخزنة للمتصدر فقط.")
            self.round.chosen_vault=vault
    async def withdraw(self,uid,*,expected_round=None):
        async with self.lock:
            if (expected_round is not None and expected_round!=self.round_number) or self.finished or self.round.resolved:raise ValueError("انتهت الجولة.")
            p=next((p for p in self.players if p.user_id==uid),None)
            if not p or p.status!="active":raise ValueError("لا يمكنك الانسحاب.")
            self.round.withdrawn.add(uid)
            if self.round.leader_id==uid:self.round.leader_id=None;self.round.current_bid=0;self.round.chosen_vault=None
            self.event.set()
    @studio_method
    def file(self,t=None):
        if t is None:t=rule_setting(self,'bid_seconds',10)
        from prime_games.eclipse_multiplayer import frame_file
        image=render_vault_board(self.players,round_number=self.round_number,current_bid=self.round.current_bid,leader_id=self.round.leader_id,seconds_left=t,result=self.result,avatars=self.avatars)
        return frame_file(image,"prime-blind-vaults.png",victory=bool(self.round.resolved and self.result and self.result.get("content")=="legendary"))
    def embed(self):
        leader=next((p for p in self.players if p.user_id==self.round.leader_id),None)
        if self.round.resolved and self.result:
            names={"legendary":"كنز أسطوري","normal":"مكسب عادي","trap":"فخ مفخخ"}
            text="الخزنة {}: **{}**. الفائز: {}".format(self.result["vault"],names[self.result["content"]],next((p.name for p in self.players if p.user_id==self.result.get("winner_id")),"لا أحد"))
        else:text="الجولة {}/{} • أعلى مزايدة: {} • المتصدر: {}\n+100/+250/+500. المؤقت {} ثانية ويتجدد بحد أقصى {} ثانية. المتصدر يختار الخزنة سرًا.".format(self.round_number,rule_setting(self,"rounds",3),"$"+format(self.round.current_bid,","),leader.name if leader else "لا أحد",rule_setting(self,"bid_seconds",10),3*rule_setting(self,"bid_seconds",10))
        return discord.Embed(title="🔐 Blind Vaults Auction",description=text,color=discord.Color.purple())
    async def refresh(self,t=None):
        if not self.message:return
        f=self.file(t)
        embed=self.embed();embed.set_image(url=f"attachment://{f.filename}")
        try:await self.message.edit(embed=embed,attachments=[f],view=None if self.round.resolved or self.finished else self.view)
        except discord.HTTPException:logger.warning("Could not refresh vault board",exc_info=True)
        finally:f.close()
    async def start(self,msg):
        self.message=msg
        avs=await asyncio.gather(*(get_circular_avatar(p.member,56,session=getattr(self.cog.bot,"session",None),timeout=3) for p in self.players),return_exceptions=True)
        for p,a in zip(self.players,avs):
            if not isinstance(a,Exception):self.avatars[p.user_id]=a
        await self.refresh();asyncio.create_task(self.run_round())
    async def run_round(self):
        try:
            clock=asyncio.get_running_loop().time
            seconds=rule_setting(self,'bid_seconds',10)
            hard_deadline=clock()+3*seconds
            deadline=min(clock()+seconds,hard_deadline)
            bot_next={p.user_id:clock()+response_delay(p.member) for p in self.players if is_ai(p.member)}
            while clock()<deadline and not self.round.resolved:
                self.event.clear()
                for p in self.players:
                    if p.user_id not in bot_next or clock()<bot_next[p.user_id] or p.user_id==self.round.leader_id or p.user_id in self.round.withdrawn or p.status!="active":continue
                    bot_next[p.user_id]=clock()+response_delay(p.member)+1.5
                    cap=p.cash*(.55 if p.member.style=="aggressive" else .25 if p.member.style=="cautious" else .4)
                    if self.round.current_bid+100>cap:continue
                    try:
                        await self.place_bid(p.user_id,100,expected_round=self.round_number)
                        await self.choose_vault(p.user_id,self.rng.choice(VAULTS),expected_round=self.round_number)
                        deadline=min(clock()+seconds,hard_deadline)
                    except ValueError:pass
                await self.refresh(max(0,deadline-clock()))
                try:await asyncio.wait_for(self.event.wait(),timeout=max(.01,min(1,deadline-clock())))
                except asyncio.TimeoutError:pass
                else:deadline=min(clock()+seconds,hard_deadline)
            async with self.lock:
                if self.round.leader_id is None:
                    self.round.resolved=True;self.result={"winner_id":None,"vault":0,"content":"normal","payout":0,"multiplier":self.round.multiplier}
                else:self.result=resolve_auction_round(self.players,self.round,self.round.chosen_vault or self.rng.choice(VAULTS))
            await self.refresh(0);await asyncio.sleep(2);self.round_number+=1
            if self.round_number>rule_setting(self,'rounds',3) or not any(p.status=="active" for p in self.players):
                self.finished=True;await self.message.edit(embed=discord.Embed(title="انتهى المزاد",description=self.summary(),color=discord.Color.gold()),view=None);await self.cog.release(self);return
            self.round=AuctionRound.create(self.round_number,[p for p in self.players if p.status=="active"],self.rng)
            self.view.stop();self.view=VaultAuctionView(self)
            self.probe_claimed=False;self.result=None;await self.refresh();asyncio.create_task(self.run_round())
        except asyncio.CancelledError:raise
        except Exception:
            logger.exception("Blind Vaults crashed");self.finished=True;await self.cog.release(self)
    def summary(self):
        ps=sorted(self.players,key=lambda p:(p.points,p.cash),reverse=True)
        return "\n".join("{}. {} — {} • {} نقطة".format(i,p.name,"$"+format(p.cash,","),p.points) for i,p in enumerate(ps,1))

class BlindVaults(commands.Cog):
    def __init__(self,bot):self.bot=bot;self.games={};self.lock=asyncio.Lock()
    async def release(self,g):
        gid=getattr(getattr(g.message,"guild",None),"id",None)
        if gid is not None:
            async with self.lock:
                if self.games.get(int(gid)) is g:self.games.pop(int(gid),None)
    @app_commands.command(name="blind_vaults",description="ابدأ مزاد الخزائن الغامضة")
    @app_commands.guild_only()
    async def blind_vaults(self,i:discord.Interaction):
        await self.launch_arcade(i)

    async def launch_arcade(self, i: discord.Interaction):
        from prime_games.legacy_ui import allowed,publish_legacy_lobby
        from prime_games.launch_context import LaunchContext
        i=LaunchContext.from_origin(i)
        if not await allowed(i,"blind_vaults"):
            return
        if i.guild is None or not isinstance(i.user,discord.Member):await i.notify("اللعبة داخل السيرفر فقط.");return
        gid=int(i.guild.id)
        async with self.lock:
            if gid in self.games:await i.notify("يوجد مزاد نشط.");return
        async def on_start(si,members):
            g=BlindVaultsGame(self,members)
            from prime_games.studio import profile as load_studio
            g.studio_profile=await load_studio(gid,"blind_vaults")
            async with self.lock:
                if gid in self.games:raise RuntimeError("blind_vaults_already_active")
                self.games[gid]=g
            f=g.file()
            embed=g.embed();embed.set_image(url=f"attachment://{f.filename}")
            try:msg=await si.followup.send("🔐 بدأ مزاد الخزائن!",embed=embed,file=f,view=g.view,wait=True)
            finally:f.close()
            await g.start(msg)
        lobby=UniversalLobbyView(i.user,game_name="Blind Vaults Auction",rules="عدد جولات قابل للتخصيص، 3 خزائن. الكنز الأسطوري 3×–4×، الخزنة العادية +20%، والفخ يخسرك المزايدة و3 نقاط. +100/+250/+500؛ المؤقت قابل للتخصيص. لاعب واحد يحصل على تلميح مؤكد كل جولة.",on_start=on_start,min_players=2,max_players=8,timeout=300,avatar_session=getattr(self.bot,"session",None))
        await publish_legacy_lobby(i,lobby,"blind_vaults")


async def setup(bot):await bot.add_cog(BlindVaults(bot))

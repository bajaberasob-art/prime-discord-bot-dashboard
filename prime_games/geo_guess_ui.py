"""Private country picker and coordinate modal for Geo Hunt."""
import time
import discord
from prime_games.party_data import COUNTRIES

def valid(event,round_,uid):
    return event.current is round_ and not round_.closed and time.monotonic()<round_.deadline and uid in round_.eligible and uid not in round_.guesses

async def submit(i,event,round_,value):
    if not valid(event,round_,i.user.id):return await i.response.send_message("انتهت الجولة أو سبق أن ثبت تخمينك.",ephemeral=True)
    if not round_.accept(i.user.id,value,round_.message_id+1):return await i.response.send_message("اختر دولة أو اكتب إحداثيات صالحة.",ephemeral=True)
    await i.response.send_message("تم تثبيت تخمينك سرًا.",ephemeral=True)

class Coordinates(discord.ui.Modal,title="حدد موقع تخمينك"):
    coords=discord.ui.TextInput(label="خط العرض، خط الطول",placeholder="24.71, 46.68",max_length=60)
    def __init__(self,event,round_,owner):
        super().__init__(timeout=90)
        self.event=event;self.round=round_;self.owner=owner
    async def on_submit(self,i):
        if i.user.id!=self.owner:return await i.response.send_message("هذا التخمين ليس لك.",ephemeral=True)
        await submit(i,self.event,self.round,str(self.coords))

class Countries(discord.ui.View):
    def __init__(self,event,round_,owner,page=0):
        super().__init__(timeout=90)
        self.event=event;self.round=round_;self.owner=owner
        codes=sorted(COUNTRIES,key=lambda c:COUNTRIES[c][0]);pages=(len(codes)+24)//25
        menu=discord.ui.Select(placeholder=f"اختر دولة · {page+1}/{pages}",options=[discord.SelectOption(label=COUNTRIES[c][0],value=c,description=COUNTRIES[c][1]) for c in codes[page*25:(page+1)*25]])
        async def choose(i):await submit(i,event,round_,COUNTRIES[menu.values[0]][0])
        menu.callback=choose;self.add_item(menu)
        for delta,label in ((-1,"السابق"),(1,"التالي")):
            b=discord.ui.Button(label=label,row=1,disabled=not 0<=page+delta<pages)
            async def change(i,d=delta):
                if not valid(event,round_,owner):return await i.response.send_message("انتهت الجولة أو ثبت تخمينك.",ephemeral=True)
                await i.response.edit_message(view=Countries(event,round_,owner,page+d))
            b.callback=change;self.add_item(b)
    async def interaction_check(self,i):
        if i.user.id!=self.owner:
            await i.response.send_message("القائمة خاصة بك.",ephemeral=True);return False
        return True

def add_guess_controls(view,event,round_):
    for label,coord in (("اختيار الدولة",False),("إحداثيات الخريطة",True)):
        b=discord.ui.Button(label=label,style=discord.ButtonStyle.primary)
        async def callback(i,coordinates=coord):
            if not valid(event,round_,i.user.id):return await i.response.send_message("التخمين متاح للمشاركين مرة واحدة فقط.",ephemeral=True)
            if coordinates:await i.response.send_modal(Coordinates(event,round_,i.user.id))
            else:await i.response.send_message("حدد الدولة من القائمة:",view=Countries(event,round_,i.user.id),ephemeral=True)
        b.callback=callback;view.add_item(b)

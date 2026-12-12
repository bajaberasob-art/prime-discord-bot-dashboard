"""Owner-only shop; purchase prices are rechecked inside a transaction."""
import asyncio
import discord
from prime_games.cosmetics import shop_catalog,owned_cosmetics,buy_cosmetic,equip_cosmetic

ERRORS={"already_owned":"تملك هذا المظهر بالفعل.","price_changed":"تغير السعر. افتح المتجر مجدداً.","insufficient_funds":"رصيدك غير كافٍ.","unavailable":"المنتج غير متاح.","not_owned":"اشتري المظهر أولاً."}

class ShopView(discord.ui.View):
    def __init__(self,guild_id,user_id,catalog,owned):
        super().__init__(timeout=180)
        self.guild_id=guild_id;self.user_id=user_id
        self.catalog=catalog;self.owned=owned;self.lock=asyncio.Lock()
        self.items={item["sku"]:item for item in catalog if item["enabled"] or item["sku"] in owned}
        if self.items:
            select=discord.ui.Select(placeholder="اختر لقباً ومظهراً لملفك",options=[discord.SelectOption(label=item["name"],value=sku,description="مملوك · تجهيز" if sku in owned else f"{item['price']} عملة") for sku,item in self.items.items()])
            async def pick(interaction):
                sku=select.values[0]
                await interaction.response.send_message(
                    f"**{self.items[sku]['name']}** — "+("تجهيز المظهر؟" if sku in self.owned else f"شراء مقابل {self.items[sku]['price']} عملة من محفظتك؟"),
                    view=ConfirmCosmetic(self,sku),ephemeral=True)
            select.callback=pick;self.add_item(select)
        clear=discord.ui.Button(label="إزالة المظهر",style=discord.ButtonStyle.secondary)
        async def unequip(interaction):
            await interaction.response.defer(ephemeral=True,thinking=True)
            await equip_cosmetic(guild_id,user_id,None)
            await interaction.followup.send("تمت إعادة المظهر الافتراضي.",ephemeral=True)
        clear.callback=unequip;self.add_item(clear)

    async def interaction_check(self,interaction):
        if interaction.user.id!=self.user_id or interaction.guild_id!=self.guild_id:
            await interaction.response.send_message("هذا المتجر خاص بصاحبه.",ephemeral=True)
            return False
        return True

class ConfirmCosmetic(discord.ui.View):
    def __init__(self,shop,sku):
        super().__init__(timeout=60)
        self.shop=shop;self.sku=sku
        button=discord.ui.Button(label="تأكيد",style=discord.ButtonStyle.success)
        button.callback=self.confirm;self.add_item(button)

    async def confirm(self,interaction):
        if not await self.shop.interaction_check(interaction):
            return
        await interaction.response.defer(ephemeral=True,thinking=True)
        async with self.shop.lock:
            try:
                if self.sku not in self.shop.owned:
                    await buy_cosmetic(self.shop.guild_id,self.shop.user_id,self.sku,self.shop.items[self.sku]["price"])
                    self.shop.owned.add(self.sku)
                await equip_cosmetic(self.shop.guild_id,self.shop.user_id,self.sku)
                self.stop()
                await interaction.followup.send("تم تجهيز المظهر في ملف لاعب PRIME ARCADE.",ephemeral=True)
            except ValueError as error:
                await interaction.followup.send(ERRORS.get(str(error),"تعذر تنفيذ الطلب."),ephemeral=True)

async def open_shop(interaction):
    if interaction.guild_id is None:
        return await interaction.response.send_message("المتجر متاح داخل السيرفر فقط.",ephemeral=True)
    await interaction.response.defer(ephemeral=True,thinking=True)
    catalog=await shop_catalog(interaction.guild_id)
    owned=await owned_cosmetics(interaction.guild_id,interaction.user.id)
    view=ShopView(interaction.guild_id,interaction.user.id,catalog,owned)
    embed=discord.Embed(title="PRIME ARCADE | متجر المظاهر",description="ألقاب وألوان تجميلية لملف اللاعب، بلا أفضلية تنافسية. الدفع من رصيد PRIME الحالي.",color=0xF1BE55)
    for sku,item in view.items.items():
        embed.add_field(name=item["name"],value="مملوك" if sku in owned else f"{item['price']} عملة",inline=False)
    await interaction.followup.send(embed=embed,view=view,ephemeral=True)

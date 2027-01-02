"""One persistent panel per guild, with private, requester-bound checkout."""
import asyncio
import aiges_icons as art
import logging
import time
import colorsys
import discord

from interaction_runtime import mark_manual_response, send_interaction_message
from . import ASSETS, COLORS, store
from .color_names import color_role_name
from .market import check_gradient, gradients_available, label, personal_data, personal_palette, prioritize_personal
from .store import ShopError

log = logging.getLogger(__name__)
GOLD = 0xE8B959
NONE = discord.AllowedMentions.none()


async def reply(it, text, **kwargs):
    await send_interaction_message(it, text, ephemeral=True, allowed_mentions=NONE, **kwargs)


async def active(it, message):
    guild_id = getattr(it, "guild_id", None)
    if guild_id is None:
        raise ShopError("افتح المتجر داخل السيرفر.")
    data = await store.shop(guild_id)
    channel_id = getattr(it, "channel_id", None)
    if channel_id is None:
        channel_id = getattr(getattr(getattr(it, "message", None), "channel", None), "id", None)
    if data["message"] != str(message) or data["channel"] != str(channel_id):
        log.warning("AIGON panel mismatch guild=%s actual=%s/%s stored=%s/%s revision=%s",
                    guild_id, channel_id, message, data["channel"], data["message"], data["revision"])
        if data["message"] and data["channel"]:
            link = f"https://discord.com/channels/{guild_id}/{data['channel']}/{data['message']}"
            raise ShopError(f"هذه ليست لوحة المتجر المعتمدة حاليًا. [افتح اللوحة الحالية]({link}).")
        if not data["revision"]:
            raise ShopError("تعذر العثور على كتالوج المتجر المحفوظ. لم يُخصم أي رصيد. يستطيع مالك السيرفر استعادة النسخة أو مراجعة الأسعار واعتماد رابط هذه اللوحة من الداشبورد.")
        raise ShopError("المتجر متوقف أو لم تُعتمد لوحته بعد. اطلب من المالك فحص اللوحة وإصلاحها من الداشبورد.")
    return data


class Confirm(discord.ui.View):
    def __init__(self, it, key, revision, cost, personal, coupon=None):
        super().__init__(timeout=90)
        self.binding = (it.guild_id, it.channel_id, it.user.id)
        self.args = key, revision, cost, personal
        self.used = False
        self.coupon = coupon

    @discord.ui.button(label="تأكيد واستلام", style=discord.ButtonStyle.success)
    @mark_manual_response
    async def buy(self, it, button):
        if self.used or self.binding != (it.guild_id, it.channel_id, it.user.id):
            return await reply(it, "هذا الطلب لصاحبه فقط أو انتهت صلاحيته.")
        self.used = True
        self.stop()
        button.disabled = True
        await it.response.edit_message(view=self)
        try:
            cog = it.client.get_cog("Economy")
            text = await cog.market.checkout(it.guild, it.user.id, it.id, *self.args, **({'coupon': self.coupon} if self.coupon else {}))
            if self.args[2]:
                try:
                    await cog._leaderboard_changed(it.guild_id)
                except Exception:
                    log.exception("AIGON checkout delivered but leaderboard refresh failed id=%s", it.id)
        except ShopError as exc:
            text = str(exc)
        except Exception:
            log.exception("AIGON checkout id=%s", it.id)
            text = f"تعذّر تأكيد التسليم. سيُراجع أي حجز معلّق تلقائيًا. رقم العملية {it.id}"
        await reply(it, text)


async def offer(it, panel_id, key, personal=None, *, coupon=None):
    try:
        data = await active(it, panel_id)
        rule = data["items"].get(key, {})
        role_ids = {str(role.id) for role in it.user.roles}
        cost = await store.quote(it.guild_id, it.user.id, key, data["revision"], role_ids, **({"coupon": coupon} if coupon else {}))
        title = rule.get('name') or label(it.guild, key, rule)
        number = key if key.isdecimal() else None
        if personal:
            number = str(int(personal[1]))
            rule = personal_palette(data["items"], number)
            name, _ = personal_data(*personal, rule)
            title = f"رتبة شخصية · {name}"
        check_gradient(it.guild, rule)
        title = discord.utils.escape_markdown(title)
        hex_code = store.color_code(number, rule) if number else None
        color = int(hex_code[1:], 16) if hex_code else GOLD
        body = f"**{title}**\n" + (f"المطلوب من محفظتك **{cost:,} AG**" if cost else "متاح لك دون خصم")
        if number:
            body += f"\nرقم اللون {int(number)} · {hex_code}"
        if rule.get("secondary_hex"):
            body += f" → {rule['secondary_hex']}"
        if coupon:
            body += "\nتم احتساب الكوبون."
        if rule.get("sale_until", 0) > time.time():
            body += f"\n⏳ ينتهي العرض <t:{rule['sale_until']}:R>."
        if key.isdecimal():
            body += f"\nاسم الرتبة: **{color_role_name(key, rule)}**"
            body += "\nيستبدل لون المتجر الحالي وتبقى ألوانك في مقتنياتك."
        if rule.get("days"):
            expires = await store.lease(it.guild_id, it.user.id, int(key[1:]))
            body += f"\nالمدة {rule['days']} يومًا."
            if expires:
                body += f" تنتهي المدة الحالية <t:{expires}:R>. يضيف التجديد المدة إلى الرصيد المتبقي."
        await reply(it, body, embed=discord.Embed(colour=color, description="AIGES   ✦   AIGON"),
                    view=Confirm(it, key, data["revision"], cost, personal, coupon))
    except ShopError as exc:
        await reply(it, str(exc))


RARITY = {"common": "عادي", "rare": "نادر", "legendary": "أسطوري"}


def product_title(guild, key, rule):
    if rule.get("name"):
        return rule["name"]
    if key.isdecimal():
        code=store.color_code(key,rule)
        h,s,v=colorsys.rgb_to_hsv(*(int(code[i:i+2],16)/255 for i in (1,3,5)))
        if v<.12: family="أسود"
        elif s<.12: family="أبيض" if v>.85 else "رمادي"
        elif h<.04 or h>.96: family="أحمر"
        elif h<.12: family="برتقالي"
        elif h<.19: family="أصفر"
        elif h<.44: family="أخضر"
        elif h<.53: family="فيروزي"
        elif h<.72: family="أزرق"
        elif h<.84: family="بنفسجي"
        else: family="وردي"
        return f"{key} · {family}" + (" متدرج" if rule.get("secondary_hex") else "")
    return label(guild, key, rule)


class Coupon(discord.ui.Modal):
    _interaction_runtime_private_submit = True

    def __init__(self, panel_id, key):
        super().__init__(title="استخدام كوبون", timeout=120)
        self.panel_id, self.key = panel_id, key
        self.code = discord.ui.TextInput(label="كود الخصم", max_length=32)
        self.add_item(self.code)

    async def on_submit(self, it):
        await offer(it, self.panel_id, self.key, coupon=self.code.value.strip())


class Product(discord.ui.View):
    def __init__(self, it, panel_id, key):
        super().__init__(timeout=180)
        self.owner, self.panel_id, self.key = it.user.id, panel_id, key

    async def interaction_check(self, it):
        if it.user.id != self.owner:
            await reply(it, "هذه الصفحة لصاحبها فقط.")
            return False
        return True

    @discord.ui.button(label="السعر والشراء", style=discord.ButtonStyle.success)
    @mark_manual_response
    async def purchase(self, it, button):
        if self.key == "personal":
            # A modal must be the FIRST interaction response. Resolve ownership
            # on submission, not before Discord's three-second ACK deadline.
            return await it.response.send_modal(Pick(self.panel_id, True, editing=None, icons="ROLE_ICONS" in getattr(it.guild,"features",())))
        await it.response.defer(ephemeral=True, thinking=True)
        await offer(it, self.panel_id, self.key)

    @discord.ui.button(label="⭐ المفضلة")
    async def favorite(self, it, button):
        await self.toggle(it, "favorite")

    @discord.ui.button(label="♡ قائمة الأمنيات")
    async def wishlist(self, it, button):
        await self.toggle(it, "wishlist")

    @discord.ui.button(label="كوبون")
    @mark_manual_response
    async def coupon(self, it, button):
        if self.key == "personal":
            return await reply(it, "الشراء المخصص من زر الرتبة الشخصية.")
        await it.response.send_modal(Coupon(self.panel_id, self.key))

    @discord.ui.button(label="🎁 إهداء",row=1)
    async def gift(self,it,button):
        if self.key=="personal":
            return await reply(it,"الرتبة الشخصية لا تُهدى.")
        await reply(it,"اختر العضو المستلم؛ سيظهر السعر قبل الخصم.",
                    view=GiftPicker(it,self.panel_id,self.key))

    async def toggle(self, it, kind):
        try:
            await active(it,self.panel_id)
            added = await store.toggle_preference(it.guild_id,it.user.id,self.key,kind)
            await reply(it, "تمت الإضافة إلى القائمة." if added else "تمت الإزالة من القائمة.")
        except ShopError as exc:
            await reply(it,str(exc))


async def preview_product(it, panel_id, key):
    try:
        data = await active(it,panel_id)
        rule = data["items"].get(key)
        if not rule or not rule["enabled"]:
            raise ShopError("المنتج غير متاح.")
        owned = key in await store.inventory(it.guild_id,it.user.id)
        color = GOLD
        desc = f"**{RARITY.get(rule.get('rarity'), 'عادي')}** · " + ("ضمن مقتنياتك" if owned else "معاينة قبل الشراء")
        if key.isdecimal():
            code = store.color_code(key,rule)
            color = int(code[1:],16)
            desc += f"\nرقم {key} · `{code}`\nاسم الرتبة: **{color_role_name(key, rule)}**"
            if rule.get("secondary_hex"):
                desc += f" → `{rule['secondary_hex']}`"
        try:
            amount = await store.quote(it.guild_id,it.user.id,key,data["revision"],{str(r.id) for r in it.user.roles})
            desc += f"\nالسعر الحالي: **{amount:,} AG**"
        except ShopError as exc:
            desc += f"\n{exc}"
        remaining=await store.stock_remaining(it.guild_id,key,rule)
        if remaining is not None:
            desc += f"\nالمتبقي في المخزون: **{remaining}**"
        if rule.get("loyalty_after") and rule.get("loyalty_percent"):
            desc += f"\nخصم ولاء {rule['loyalty_percent']}% بعد شراء {rule['loyalty_after']} منتجات مدفوعة مختلفة."
        card = discord.Embed(title=product_title(it.guild,key,rule),description=desc,colour=color)
        if key.isdecimal():
            card.add_field(name="معاينة تقريبية لاسمك", value=discord.utils.escape_markdown(it.user.display_name), inline=False)
            try:
                from .swatches import name_preview
                output=await asyncio.to_thread(name_preview,it.user.display_name,key,rule)
                card.set_image(url="attachment://aigon-preview.png")
                return await reply(it,"",embed=card,view=Product(it,panel_id,key),
                                   file=discord.File(output,filename="aigon-preview.png"))
            except (OSError,ValueError):
                log.warning("AIGON name preview unavailable",exc_info=True)
        await reply(it,"",embed=card,view=Product(it,panel_id,key))
    except ShopError as exc:
        await reply(it,str(exc))


class GiftConfirm(discord.ui.View):
    def __init__(self,it,panel_id,key,recipient,revision,cost):
        super().__init__(timeout=90)
        self.owner,self.panel_id,self.key,self.recipient,self.revision,self.cost = it.user.id,panel_id,key,recipient,revision,cost
        self.used=False

    @discord.ui.button(label="تأكيد الهدية",style=discord.ButtonStyle.success)
    @mark_manual_response
    async def confirm(self,it,button):
        if it.user.id!=self.owner or self.used:
            return await reply(it,"الطلب انتهى أو ليس لك.")
        self.used=True
        self.stop()
        button.disabled = True
        await it.response.edit_message(view=self)
        try:
            await active(it,self.panel_id)
            cog=it.client.get_cog("Economy")
            result=await cog.market.checkout(it.guild,self.recipient,it.id,self.key,self.revision,self.cost,payer=it.user.id)
        except ShopError as exc:
            result=str(exc)
        except Exception:
            log.exception("AIGON gift %s",it.id)
            result="تعذّر تأكيد الهدية. سيُراجع الحجز المعلق تلقائيًا."
        await reply(it,result)


class GiftPicker(discord.ui.View):
    def __init__(self,it,panel_id,key):
        super().__init__(timeout=120)
        self.owner,self.panel_id,self.key=it.user.id,panel_id,key

    @discord.ui.select(cls=discord.ui.UserSelect,placeholder="اختر مستلم الهدية")
    async def recipient(self,it,select):
        if it.user.id!=self.owner:
            return await reply(it,"هذه الصفحة لصاحبها.")
        try:
            data=await active(it,self.panel_id)
            member=await it.guild.fetch_member(select.values[0].id)
            if member.bot or member.id==it.user.id:
                raise ShopError("اختر عضوًا آخر غير بوت.")
            if self.key in await store.inventory(it.guild_id,member.id):
                raise ShopError("العضو يمتلك هذا المنتج.")
            check_gradient(it.guild,data["items"].get(self.key,{}))
            cost=await store.quote(it.guild_id,member.id,self.key,data["revision"],{str(r.id) for r in member.roles})
            await reply(it,f"إهداء {discord.utils.escape_markdown(product_title(it.guild,self.key,data['items'][self.key]))} إلى {discord.utils.escape_markdown(member.display_name)} مقابل **{cost:,} AG** من رصيدك؟",
                        view=GiftConfirm(it,self.panel_id,self.key,member.id,data["revision"],cost))
        except (ShopError,discord.HTTPException) as exc:
            await reply(it,str(exc) if isinstance(exc,ShopError) else "تعذر التحقق من العضو.")


class BundleConfirm(discord.ui.View):
    def __init__(self,it,panel_id,group,revision,items):
        super().__init__(timeout=90)
        self.owner,self.panel_id,self.group,self.revision,self.items=it.user.id,panel_id,group,revision,items
        self.used=False

    @discord.ui.button(label="شراء الباقة",style=discord.ButtonStyle.success)
    @mark_manual_response
    async def confirm(self,it,button):
        if it.user.id!=self.owner or self.used:
            return await reply(it,"الطلب انتهى أو ليس لك.")
        self.used=True
        self.stop()
        button.disabled = True
        await it.response.edit_message(view=self)
        try:
            data=await active(it,self.panel_id)
            for key,_ in self.items:
                check_gradient(it.guild,data["items"].get(key,{}))
            member=await it.guild.fetch_member(it.user.id)
            count,total=await store.buy_bundle(it.id,it.guild_id,member.id,self.group,self.revision,
                                               {str(r.id) for r in member.roles},self.items)
            result=await it.client.get_cog("Economy").market.checkpoint_result(
                f"أُضيفت {count} ألوان إلى مقتنياتك مقابل {total:,} AG. فعّل اللون الذي تريده من مقتنياتي.")
        except ShopError as exc:
            result=str(exc)
        except Exception:
            log.exception("AIGON bundle %s",it.id)
            result="تعذّر تأكيد شراء الباقة. راجع سجل عملياتك قبل إعادة المحاولة."
        await reply(it,result)


class BundlePicker(discord.ui.Select):
    def __init__(self,panel_id,groups):
        super().__init__(placeholder="اختر باقة ألوان",row=1,options=[discord.SelectOption(label=g,value=g) for g in groups])
        self.panel_id=panel_id

    async def callback(self,it):
        try:
            data=await active(it,self.panel_id)
            group=self.values[0]
            items=await store.bundle_quote(it.guild_id,it.user.id,group,data["revision"],{str(r.id) for r in it.user.roles})
            for key,_ in items:
                check_gradient(it.guild,data["items"][key])
            await reply(it,f"**{discord.utils.escape_markdown(group)}** · {len(items)} ألوان جديدة\nالسعر الإجمالي: **{sum(cost for _,cost in items):,} AG**\nتُضاف للمقتنيات دون تفعيل رتبة حتى تختار لونًا.",
                        view=BundleConfirm(it,self.panel_id,group,data["revision"],items))
        except ShopError as exc:
            await reply(it,str(exc))


class Search(discord.ui.Modal):
    _interaction_runtime_private_submit = True

    def __init__(self, panel_id):
        super().__init__(title="البحث عن منتج",timeout=120)
        self.panel_id = panel_id
        self.query = discord.ui.TextInput(label="الاسم أو الرقم أو HEX",max_length=60)
        self.add_item(self.query)

    async def on_submit(self,it):
        await show_browse(it,self.panel_id,"search",query=self.query.value.strip())


class Browse(discord.ui.View):
    def __init__(self,it,panel_id,section="all",page=0,query=""):
        super().__init__(timeout=180)
        self.owner,self.panel_id,self.section,self.page,self.query = it.user.id,panel_id,section,page,query

    async def interaction_check(self,it):
        if it.user.id != self.owner:
            await reply(it,"هذه الصفحة لصاحبها فقط.")
            return False
        return True

    @discord.ui.select(placeholder="اختر قسم المتجر",row=0,options=[
        discord.SelectOption(label="كل المنتجات",value="all",emoji="🛍️"),
        discord.SelectOption(label="الألوان الأساسية",value="base",emoji="🎨"),
        discord.SelectOption(label="الألوان الإضافية والتدرجات",value="extras",emoji="🌈"),
        discord.SelectOption(label="الرتب والشخصية",value="roles",emoji="👑"),
        discord.SelectOption(label="العروض الحالية",value="deals",emoji="🔥"),
        discord.SelectOption(label="باقات الألوان",value="bundles",emoji="🎁"),
        discord.SelectOption(label="النادرة والأسطورية",value="rare",emoji="💎"),
        discord.SelectOption(label="مقتنياتي",value="owned",emoji="📦"),
        discord.SelectOption(label="المفضلة",value="favorite",emoji="⭐"),
        discord.SelectOption(label="قائمة الأمنيات",value="wishlist",emoji="💝"),
        discord.SelectOption(label="سجل عمليّاتي",value="history",emoji="🧾")])
    async def category(self,it,select):
        await show_browse(it,self.panel_id,select.values[0],edit=True)

    @discord.ui.button(label="السابق",row=2)
    async def previous(self,it,button):
        await show_browse(it,self.panel_id,self.section,max(self.page-1,0),self.query,edit=True)

    @discord.ui.button(label="التالي",row=2)
    async def next(self,it,button):
        await show_browse(it,self.panel_id,self.section,self.page+1,self.query,edit=True)

    @discord.ui.button(label="بحث",row=2,style=discord.ButtonStyle.primary)
    @mark_manual_response
    async def search(self,it,button):
        await it.response.send_modal(Search(self.panel_id))


class BrowseProducts(discord.ui.Select):
    def __init__(self,panel_id,options):
        super().__init__(placeholder="اختر منتجًا للمعاينة", options=options,row=1)
        self.panel_id = panel_id

    async def callback(self,it):
        await preview_product(it,self.panel_id,self.values[0])


async def show_browse(it,panel_id,section="all",page=0,query="",*,edit=False):
    try:
        data = await active(it,panel_id)
        owned = set(await store.inventory(it.guild_id,it.user.id))
        summary = await store.member_summary(it.guild_id,it.user.id)
        prefs = await store.preferences(it.guild_id,it.user.id,section) if section in ("favorite","wishlist") else set()
        roles = {str(r.id) for r in it.user.roles}
        products = []
        for key, rule in data["items"].items():
            if not rule["enabled"] or not store.eligible(rule,roles):
                continue
            if key.startswith("r") and not it.guild.get_role(int(key[1:])):
                continue
            if rule.get("secondary_hex") and not gradients_available(it.guild):
                continue
            name = product_title(it.guild,key,rule)
            if section == "base" and not (key.isdecimal() and int(key)<=90): continue
            if section == "extras" and not (key.isdecimal() and int(key)>90): continue
            if section == "roles" and key.isdecimal(): continue
            if section == "rare" and rule.get("rarity") not in ("rare","legendary"): continue
            if section == "deals" and not (rule.get("sale_until",0)>time.time()): continue
            if section == "owned" and key not in owned: continue
            if section in ("favorite","wishlist") and key not in prefs: continue
            if section == "search":
                haystack = f"{name} {key} {store.color_code(key,rule) if key.isdecimal() else ''}"
                if query.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹","01234567890123456789")).casefold() not in haystack.casefold(): continue
            products.append((key,rule,name))
        size=20
        last=max(0,(len(products)-1)//size)
        page=min(max(0,page),last)
        view=Browse(it,panel_id,section,page,query)
        view.previous.disabled=page==0 or section=="history"
        view.next.disabled=page==last or section=="history"
        card=discord.Embed(title="AIGON ✦ متجر هويتك",colour=GOLD,
            description=f"**رصيدك:** {summary['balance']:,} AG  ·  **مقتنياتك:** {len(owned)}\nاختر قسمًا أو ابحث عن منتج.")
        if section=="bundles":
            from collections import Counter
            groups=Counter(rule.get("bundle") for key,rule in data["items"].items() if key.isdecimal() and rule["enabled"] and rule.get("bundle"))
            groups=[group for group,n in groups.items() if n>=2]
            last=max(0,(len(groups)-1)//20)
            page=min(page,last)
            view.page=page
            view.previous.disabled=page==0
            view.next.disabled=page==last
            if groups:
                view.add_item(BundlePicker(panel_id,groups[page*20:(page+1)*20]))
                card.set_footer(text=f"صفحة {page+1} / {last+1}")
            else:
                card.add_field(name="لا توجد باقات",value="ستظهر هنا الباقات التي تضيفها الإدارة.",inline=False)
        elif section=="history":
            lines=[f"{row['product']} · {row['cost']:,} AG · { {'complete':'مكتمل','reserved':'محجوز','sending':'قيد التسليم','refunded':'مسترد'}[row['state']] }" for row in summary["history"]]
            card.add_field(name="آخر عملياتك",value="\n".join(lines)[:1024] or "لا توجد عمليات.",inline=False)
        elif products:
            options=[discord.SelectOption(label=(("✓ " if key in owned else "")+name)[:100],value=key,
                description=(RARITY.get(rule.get("rarity"),"عادي")+" · "+terms(rule))[:100])
                for key,rule,name in products[page*size:(page+1)*size]]
            view.add_item(BrowseProducts(panel_id,options))
            card.set_footer(text=f"صفحة {page+1} / {last+1} · {len(products)} منتج")
        else:
            card.add_field(name="لا توجد منتجات في هذا القسم",value="جرّب قسمًا آخر أو ابحث باسم المنتج.",inline=False)
        if edit:
            await it.response.edit_message(content=None,embed=card,view=view)
        else:
            await reply(it,"",embed=card,view=view)
    except ShopError as exc:
        await reply(it,str(exc))


class ConfirmReplacement(discord.ui.View):
    def __init__(self, it, panel_id, rid, revision, name, number):
        super().__init__(timeout=90)
        self.owner = (it.guild_id, it.channel_id, it.user.id)
        self.panel_id = panel_id
        self.args = (rid, name, number, revision)
        self.used = False

    @discord.ui.button(label="تأكيد الاستبدال وحذف القديمة", style=discord.ButtonStyle.danger)
    @mark_manual_response
    async def confirm(self, it, button):
        if self.used or self.owner != (it.guild_id, it.channel_id, it.user.id):
            return await reply(it, "هذا التأكيد لصاحبه فقط أو انتهت صلاحيته.")
        self.used = True
        self.stop()
        await it.response.edit_message(view=None, content="جارٍ تجهيز الرتبة البديلة…")
        try:
            await active(it, self.panel_id)
            result = await it.client.get_cog("Economy").market.replace_personal(
                it.guild, it.user.id, *self.args)
        except ShopError as exc:
            result = str(exc)
        except Exception:
            log.exception("AIGON personal replacement guild=%s owner=%s", it.guild_id, it.user.id)
            result = "تعذّر تأكيد الاستبدال. راجع رتبك قبل إعادة المحاولة."
        await it.edit_original_response(content=result, view=None, allowed_mentions=NONE)

    @discord.ui.button(label="إلغاء", style=discord.ButtonStyle.secondary)
    @mark_manual_response
    async def cancel(self, it, button):
        if self.used or self.owner != (it.guild_id, it.channel_id, it.user.id):
            return await reply(it, "هذا الطلب لصاحبه فقط أو انتهت صلاحيته.")
        self.used = True
        self.stop()
        await it.response.edit_message(content="أُلغي الاستبدال. بقيت رتبتك كما هي.", view=None)


class Pick(discord.ui.Modal):
    _interaction_runtime_private_submit = True

    def __init__(self, panel_id, personal=False, *, editing=False, icons=False, replacing=False):
        title = "تعديل رتبتي الشخصية" if editing is True else "رتبتي الشخصية" if personal else "اختر لونك"
        self.replacing = replacing
        super().__init__(title="استبدال رتبتي الشخصية" if replacing else title, timeout=150)
        self.panel_id, self.editing = panel_id, editing
        self.name_input = None
        if personal:
            self.name_input = discord.ui.TextInput(label="اسم الرتبة", max_length=60)
            self.add_item(self.name_input)
        number_label = "رقم اللون من لوحتك"
        self.number = discord.ui.TextInput(label=number_label, placeholder="1", max_length=3)
        self.add_item(self.number)
        self.icon = None
        if editing is not False and personal and icons:
            self.icon = discord.ui.TextInput(label="أيقونة إيموجي · - للإزالة", required=False,max_length=16)
            self.add_item(self.icon)

    async def on_submit(self, it):
        value = self.number.value.strip()
        if not value.isdecimal() or not 1 <= int(value) <= 999:
            return await reply(it, "أدخل رقم اللون الذي تريد اختياره.")
        if self.replacing:
            try:
                data = await active(it, self.panel_id)
                rid = (await store.roles(it.guild_id)).get(f"p{it.user.id}")
                if not rid or "personal" not in await store.inventory(it.guild_id, it.user.id):
                    raise ShopError("ما عندك رتبة شخصية. استخدم زر رتبة شخصية أولًا.")
                if not data["items"].get("personal", {}).get("enabled"):
                    raise ShopError("إدارة الرتب الشخصية متوقفة في السيرفر.")
                rule = personal_palette(data["items"], value)
                check_gradient(it.guild, rule)
                name, _ = personal_data(self.name_input.value.strip(), value, rule)
                return await reply(it, f"استبدال <@&{rid}> برتبة **{discord.utils.escape_markdown(name)}** "
                                   f"بلون رقم {int(value)} دون خصم؟ ستُحذف الرتبة القديمة وأيقونتها بعد تسليم الجديدة. "
                                   "لتغيير الاسم واللون مع الاحتفاظ بنفس الرتبة استخدم زر رتبة شخصية.",
                                   view=ConfirmReplacement(it, self.panel_id, rid, data["revision"], name, value))
            except ShopError as exc:
                return await reply(it, str(exc))
        editing = self.editing
        if editing is None:
            try:
                data = await active(it, self.panel_id)
                if not data["items"].get("personal", {}).get("enabled"):
                    raise ShopError("الرتب الشخصية غير مفعلة في هذا السيرفر.")
                editing = "personal" in await store.inventory(it.guild_id, it.user.id)
            except ShopError as exc:
                return await reply(it, str(exc))
        if editing:
            try:
                await active(it, self.panel_id)
                economy = it.client.get_cog("Economy")
                result = await economy.market.edit_personal(it.guild,it.user.id,self.name_input.value.strip(),value, **({"icon": self.icon.value} if self.icon is not None and self.icon.value.strip() else {}))
            except ShopError as exc:
                result = str(exc)
            except discord.HTTPException:
                result = "تعذّر تأكيد تعديل الرتبة في Discord."
            return await reply(it, result)
        if self.name_input is not None:
            return await offer(it, self.panel_id, "personal", (self.name_input.value.strip(), value))
        await offer(it, self.panel_id, str(int(value)))


class RolePick(discord.ui.Select):
    def __init__(self, panel_id, options):
        super().__init__(placeholder="اختر رتبة للشراء أو التجديد", options=options)
        self.panel_id = panel_id

    async def callback(self, it):
        await offer(it, self.panel_id, self.values[0])


SHOP_ART = {"aigon:"+k: "shop_"+k for k in ("browse","pick","roles","personal","owned","extras","clear")}
SHOP_ART["aigon:replace-personal"] = "shop_replace"


class Panel(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        art.decorate(self, SHOP_ART)
        if self.browse.emoji:
            self.browse.label = "تصفح المتجر"

    async def interaction_check(self, it):
        # The modal submissions validate the current saved panel before any
        # quote, edit or purchase. Open these forms immediately, without DB I/O.
        if getattr(it, "data", None) and it.data.get("custom_id") in {"aigon:pick", "aigon:personal", "aigon:replace-personal"}:
            return True
        try:
            it.extras["aigon"] = await active(it, it.message.id)
            return True
        except ShopError as exc:
            await reply(it, str(exc))
            return False

    @discord.ui.button(label="🛍️ تصفح المتجر", custom_id="aigon:browse", style=discord.ButtonStyle.primary)
    async def browse(self,it,button):
        await show_browse(it,it.message.id)

    @discord.ui.button(label="اختر رقم اللون", custom_id="aigon:pick", style=discord.ButtonStyle.primary)
    @mark_manual_response
    async def choose(self, it, button):
        await it.response.send_modal(Pick(it.message.id))

    @discord.ui.button(label="الرتب", custom_id="aigon:roles")
    async def roles(self, it, button):
        options = []
        for key, rule in it.extras["aigon"]["items"].items():
            if key.startswith("r") and rule["enabled"] and it.guild.get_role(int(key[1:])):
                options.append(discord.SelectOption(label=label(it.guild, key)[:100], value=key, description=terms(rule)))
        if not options:
            return await reply(it, "لا توجد رتب معروضة حاليًا.")
        await reply(it, "اختر الرتبة لعرض السعر قبل التأكيد.", view=discord.ui.View(timeout=90).add_item(RolePick(it.message.id, options)))

    @discord.ui.button(label="رتبة شخصية", custom_id="aigon:personal")
    @mark_manual_response
    async def personal(self, it, button):
        await it.response.send_modal(Pick(it.message.id, True, editing=None, icons="ROLE_ICONS" in getattr(it.guild,"features",())))

    @discord.ui.button(label="مقتنياتي", custom_id="aigon:owned")
    async def owned(self, it, button):
        owned = await store.inventory(it.guild_id, it.user.id)
        numbers = sorted(int(k) for k in owned if k.isdecimal())
        roles = [discord.utils.escape_markdown(label(it.guild,k))[:44] for k in owned if not k.isdecimal()]
        leases = await store.member_leases(it.guild_id, it.user.id)
        timed = [f"{discord.utils.escape_markdown(label(it.guild, 'r'+str(role)))[:60]} · <t:{expires}:R>"
                 for role, expires in leases[:15]]
        if timed:
            roles.extend(["\nالرتب المؤقتة · اختر الرتبة من القائمة للتجديد", *timed])
        text = "ألوانك · " + ("، ".join(map(str,numbers)) or "لم تقتنِ لونًا بعد")
        await reply(it, (text + "\n" + "، ".join(roles))[:1900])

    @discord.ui.button(label="الألوان الإضافية", custom_id="aigon:extras")
    async def extra_colors(self, it, button):
        roles = {str(role.id) for role in it.user.roles}
        items = it.extras["aigon"]["items"]
        keys = sorted((key for key, rule in items.items() if key.isdecimal() and rule["enabled"]
                       and (rule.get("hex") or rule.get("requires_role")) and store.eligible(rule, roles)
                       and (not rule.get("secondary_hex") or gradients_available(it.guild))), key=int)
        if not keys:
            return await reply(it, "لا توجد ألوان إضافية متاحة لرتبك حاليًا.")
        from .swatches import preview
        card = discord.Embed(title="الألوان الإضافية المتاحة لك", colour=GOLD)
        card.set_image(url="attachment://extra-colors.png")
        await reply(it, "اختر الرقم من زر «اختر رقم اللون».", embed=card,
                    file=discord.File(await asyncio.to_thread(preview, keys, items), filename="extra-colors.png"))

    @discord.ui.button(label="استبدال رتبتي الشخصية", custom_id="aigon:replace-personal")
    @mark_manual_response
    async def replace_personal(self, it, button):
        await it.response.send_modal(Pick(it.message.id, True, replacing=True))

    @discord.ui.button(label="إزالة اللون", custom_id="aigon:clear")
    async def clear_color(self, it, button):
        try:
            await it.client.get_cog("Economy").market.clear(it.guild, it.user.id)
            await reply(it, "أزيل لون المتجر مع الاحتفاظ بمقتنياتك.")
        except (ShopError, discord.HTTPException):
            await reply(it, "تعذرت إزالة اللون. راجع صلاحيات الرتبة.")


def terms(rule):
    amount = store.promotional_price(rule,rule["price"])
    text = f"{amount:,} AG" if amount else "مجانًا"
    if rule["level"]:
        track = {"text":"كتابي", "voice":"صوتي", "either":"كتابي أو صوتي"}[rule["track"]]
        text += (" · مجاني من " if rule["waive"] else " · يتطلب ") + f"{track} {rule['level']}"
    if rule.get("days"):
        text = f"{rule['days']} يومًا · " + text
    return text[:100]


PANEL_TITLE = "متجر الألوان والرتب  ✦  AIGON"
PANEL_IDS = {"aigon:browse", "aigon:pick", "aigon:roles", "aigon:personal", "aigon:owned", "aigon:extras", "aigon:clear", "aigon:replace-personal"}


def panel_card():
    card = discord.Embed(
        title=PANEL_TITLE, colour=GOLD,
        description="افتح المتجر لعرض رصيدك ومقتنياتك، أو اختر رقم لون من الصورة. "
                    "يظهر لك السعر والمستوى المطلوب قبل التأكيد.",
    )
    card.add_field(name="🎨 الألوان", value="بدّل بين الألوان التي اقتنيتها دون شراء مكرر، أو استكشف الألوان الإضافية المتاحة لك.", inline=False)
    card.add_field(name="💎 الرتب", value="اشترِ رتبة تجميلية أو جدّدها، رتبتك الشخصية فوق ألوان المتجر. يمكنك تعديلها أو استبدالها بعد التأكيد.", inline=False)
    card.set_footer(text="AIGON • المقتنيات محفوظة حتى عند إزالة اللون")
    card.set_image(url="attachment://aigon-colors.png")
    return card


def is_shop_panel(message, bot_id):
    """Never adopt a user message or unrelated bot post as a storefront."""
    return (
        getattr(getattr(message, "author", None), "id", None) == bot_id
        and any(embed.title == PANEL_TITLE for embed in message.embeds)
        and any(attachment.filename == "aigon-colors.png" for attachment in message.attachments)
    )


def panel_buttons_ready(message):
    ids = {getattr(component, "custom_id", None)
           for row in message.components for component in getattr(row, "children", ())
           if not getattr(component, "disabled", False)}
    for row in message.components:
        for item in getattr(row, "children", ()):
            expected = art.emoji(SHOP_ART.get(getattr(item, "custom_id", None)))
            if expected and str(getattr(item, "emoji", "")) != str(expected):
                return False
    return PANEL_IDS <= ids


async def publish(channel):
    # Nothing clickable until the new message ID and catalog are committed.
    return await channel.send(embed=panel_card(), file=discord.File(ASSETS/"aigon-colors.png"),
                              allowed_mentions=NONE)


async def activate_panel(message):
    await message.edit(view=Panel())


async def repair_published_panels(bot, market):
    """Retry incomplete activations using only message IDs in the shop database."""
    for guild_id in await store.published_guilds():
        guild = bot.get_guild(guild_id)
        if guild is None or guild.me is None:
            continue
        lock = market.locks[guild_id]
        if lock.locked():
            continue
        async with lock:
            data = await store.shop(guild_id)
            if not data["channel"] or not data["message"]:
                continue
            channel = guild.get_channel(int(data["channel"]))
            if not isinstance(channel, discord.TextChannel):
                continue
            try:
                message = await channel.fetch_message(int(data["message"]))
                if str(message.id) != data["message"] or not is_shop_panel(message, guild.me.id):
                    continue
                if panel_buttons_ready(message):
                    # Register this actual message explicitly; a global View can
                    # be displaced by a reload or an earlier message-specific View.
                    if hasattr(bot, "add_view"):
                        bot.add_view(Panel(), message_id=message.id)
                    continue
                persist = getattr(bot, "persist_guild_restore", None)
                if persist is not None:
                    await persist()
                await activate_panel(message)
                try:
                    await prioritize_personal(guild, await store.roles(guild_id), ceiling=data.get("color_ceiling"))
                except (ShopError, discord.HTTPException):
                    log.warning("AIGON personal ordering deferred guild=%s", guild_id, exc_info=True)
                log.info("AIGON restored panel buttons guild=%s message=%s", guild_id, message.id)
            except (discord.NotFound, discord.Forbidden):
                # The owner can move or republish the panel from the dashboard.
                continue
            except Exception:
                log.warning("AIGON automatic panel repair deferred guild=%s", guild_id, exc_info=True)

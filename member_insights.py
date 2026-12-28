"""Private follow-ups to existing commands. Read current guild data on every click."""

from datetime import datetime, timedelta, timezone
import logging
import math
import discord
import database
from command_policy_service import ensure_command_policy, CommandPolicyDenied
from interaction_runtime import mark_manual_response
from level_progression import text_progress

log = logging.getLogger(__name__)
SAFE = discord.AllowedMentions.none()


async def permitted(i, owner, guild, *commands):
    if i.guild_id != guild or i.user.id != owner:
        return False
    try:
        for key in commands:
            await ensure_command_policy(guild, key, i.user, i.channel_id)
    except CommandPolicyDenied:
        return False
    return True


async def deny(i):
    await i.response.send_message(
        "هذا الخيار غير متاح لك هنا. افتح الأمر من حسابك في قناة مسموحة.",
        ephemeral=True,
    )


def reset_hint(last, now=None):
    now = now or datetime.now(timezone.utc)
    if str(last) != now.date().isoformat():
        return "متاحة الآن عبر /daily"
    midnight = (now + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    return f"موعد المكافأة التالية <t:{int(midnight.timestamp())}:R>"


def seconds(value):
    minutes = int(value or 0) // 60
    return f"{minutes//60} س و{minutes%60} د"


async def activity(gid, uid, period):
    row = await database.get_user_level(gid, uid) or {}
    async with database.connect() as db:
        async with db.execute(
            """SELECT day_utc,text_xp,voice_xp FROM level_xp_daily
            WHERE guild_id=? AND user_id=? AND day_utc BETWEEN date('now',?) AND date('now')
            ORDER BY day_utc DESC""",
            (gid, uid, f"-{2*period-1} days"),
        ) as cur:
            days = await cur.fetchall()
    start = (datetime.now(timezone.utc).date() - timedelta(days=period - 1)).isoformat()
    current = [d for d in days if d[0] >= start]
    previous = sum(d[1] + d[2] for d in days if d[0] < start)
    text = sum(d[1] for d in current)
    voice = sum(d[2] for d in current)
    active = sum(d[1] + d[2] > 0 for d in current)
    best = max(current, key=lambda d: d[1] + d[2], default=None)
    card = discord.Embed(
        title=f"تقدّمي  •  آخر {period} أيام",
        color=0x62D3BA,
        description=f"**{active}** أيام نشاط  ·  **{text+voice:,}** نقطة خبرة",
    )
    card.add_field(name="الكتابة", value=f"{text:,} XP")
    card.add_field(name="الصوت", value=f"{voice:,} XP")
    card.add_field(
        name="مقارنة بالفترة السابقة",
        value=(
            f"{text+voice-previous:+,} XP"
            if previous
            else "لا توجد خبرة سابقة للمقارنة"
        ),
    )
    progress = text_progress(row.get("text_xp", 0))
    remaining = progress["xp_required"] - progress["progress_xp"]
    forecast = (
        f" · نحو {math.ceil(remaining*period/text)} يوم حسب معدلك" if text else ""
    )
    card.add_field(
        name=f"المستوى الكتابي {progress['level']} ← {progress['level']+1}",
        value=f"أنجزت {progress['percentage']:.1f}% · متبقي {remaining:,} XP{forecast}",
        inline=False,
    )
    if best and active:
        card.add_field(
            name="أقوى يوم", value=f"{best[0]} · {best[1]+best[2]:,} XP", inline=False
        )
    card.set_footer(
        text=f"إجمالي الرسائل {row.get('total_messages',0):,}  •  الصوت {seconds(row.get('total_voice_seconds'))}  •  UTC"
    )
    return card


async def statement(gid, uid, period):
    async with database.connect() as db:
        async with db.execute(
            """SELECT created_at,kind,delta FROM (
            SELECT created_at,CASE WHEN kind='aigon_purchase' THEN 'شراء من متجر آيغون'
            WHEN kind='aigon_fund' THEN 'تمويل خزينة آيغون'
            WHEN kind='aigon_reward' THEN 'مكافأة من الخزينة'
            WHEN kind='aigon_mission' THEN 'مكافأة مهمة آيغون'
            WHEN kind='aigon_refund' THEN 'استرداد آيغون' WHEN from_user_id=? THEN 'تحويل صادر' ELSE 'تحويل وارد' END kind,
            CASE WHEN from_user_id=? THEN -amount ELSE amount END delta FROM economy_transactions
            WHERE guild_id=? AND kind IN ('transfer','aigon_purchase','aigon_refund','aigon_fund','aigon_reward','aigon_mission') AND (from_user_id=? OR to_user_id=?)
            UNION ALL SELECT created_at,action,wallet_delta FROM economy_audit_logs
            WHERE guild_id=? AND user_id=? AND wallet_delta<>0)
            WHERE created_at>=date('now',?) ORDER BY created_at DESC LIMIT 12""",
            (uid, uid, gid, uid, uid, gid, uid, f"-{period-1} days"),
        ) as cur:
            rows = await cur.fetchall()
    names = {
        "daily": "راتب يومي",
        "work": "العمل",
        "deposit": "إيداع",
        "withdraw": "سحب",
        "collectible_sale": "بيع مقتنى",
        "collectible_buy": "شراء مقتنى",
        "prime_pass": "مكافأة موسم",
        "community_project": "مساهمة مشروع",
        "team_progress": "خزينة الفريق",
        "edition": "إصدار محدود",
        "level_automation": "مكافأة مستوى",
        "tournament_champion": "بطولة",
    }
    lines = [
        f"`{date[5:16]}`  {names.get(kind,kind)}  **{delta:+,}**"
        for date, kind, delta in rows
    ]
    card = discord.Embed(
        title=f"حركة محفظتي  •  آخر {period} أيام",
        color=0x62D3BA,
        description="\n".join(lines) or "لا توجد حركات مسجلة خلال هذه الفترة.",
    )
    card.set_footer(text="آخر 12 حركة مسجلة للكاش والتحويلات • UTC")
    return card


class PersonalView(discord.ui.View):
    def __init__(self, owner, guild, command):
        super().__init__(timeout=300)
        self.owner, self.guild, self.command = owner, guild, command
        for period in (7, 30):
            btn = discord.ui.Button(
                label=(
                    f"{'كشف' if command=='wallet' else 'تقدّمي خلال'} {period} أيام"
                    if period == 7
                    else (
                        "كشف 30 يومًا"
                        if command == "wallet"
                        else "تقدّمي خلال 30 يومًا"
                    )
                )
            )

            async def view(i, days=period):
                await report(i, self.owner, self.guild, self.command, days)

            btn.callback = mark_manual_response(view)
            self.add_item(btn)


async def report(i, owner, guild, command, period):
    if not await permitted(i, owner, guild, command):
        return await deny(i)
    await i.response.defer(ephemeral=True, thinking=True)
    try:
        if command != "wallet":
            from cogs.rank_commands import RankUnavailable

            ranks = i.client.get_cog("RankCommands")
            if not ranks or not await permitted(i, owner, guild, "rank"):
                return await i.followup.send(
                    "تقرير المستويات غير متاح هنا.", ephemeral=True
                )
            try:
                await ranks.settings_for(i, "rank")
            except RankUnavailable as error:
                return await i.followup.send(str(error), ephemeral=True)
        card = await (statement if command == "wallet" else activity)(
            guild, owner, period
        )
    except Exception:
        log.exception("Cannot load member report")
        return await i.followup.send("تعذر تحميل التقرير الآن.", ephemeral=True)
    await i.followup.send(embed=card, ephemeral=True, allowed_mentions=SAFE)


class HistoryView(discord.ui.View):
    def __init__(self, owner, guild, rows):
        super().__init__(timeout=300)
        from prime_games.registry import registry

        choices = discord.ui.Select(
            placeholder="اختر مباراة لاستعراض حركاتها",
            options=[
                discord.SelectOption(
                    label=f"{registry.get(r['game_key']).name} • #{r['id']}"[:100],
                    description=f"{r['updated_at']} UTC",
                    value=str(r["id"]),
                )
                for r in rows
            ],
        )

        async def show(i):
            if not await permitted(i, owner, guild, "game", "history", "replay"):
                return await deny(i)
            from community_os.replay import open_replay

            await i.response.defer(ephemeral=True, thinking=True)
            try:
                await open_replay(i, choices.values[0])
            except ValueError as error:
                await i.followup.send(str(error), ephemeral=True)

        choices.callback = mark_manual_response(show)
        self.add_item(choices)


def assets_view(asset):
    view = discord.ui.View(timeout=180)
    for fmt in ("png", "webp", "gif"):
        if fmt == "gif" and not asset.is_animated():
            continue
        url = str(asset.with_format(fmt).with_size(1024).url)
        view.add_item(discord.ui.Button(label=fmt.upper(), url=url))
    return view

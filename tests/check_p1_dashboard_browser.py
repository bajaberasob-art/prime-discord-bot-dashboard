"""Optional browser smoke test against real routes and an isolated database."""
import asyncio
import os
import tempfile
from pathlib import Path

os.environ["PRIME_AI_DISABLE_DURABLE_STORE"] = "1"

import discord
from aiohttp import web
from aiohttp.test_utils import TestServer
from playwright.async_api import async_playwright

import database
import web_server as ws
from cogs.ai_tools import AITools
from prime_games.engine import ensure_game_schema
from prime_games.lobbies import ensure_lobby_schema
from tests import dashboard_harness as harness
from tests.test_settings_api import TicketCommunityStub


class Bot(harness.FakeBot):
    def get_cog(self, name):
        if name == "AITools":
            return self.cog
        if name == "Community":
            return self.community
        return super().get_cog(name)


async def check_viewport(browser, server, output, width, previews):
    owner = width != 390
    harness.FakeGuild.owner_id = 100000000000000010 if owner else 99
    ws.RATE_BUCKETS.clear()
    page = await browser.new_page(viewport={"width": width, "height": 900}, service_workers="block")
    page.set_default_timeout(6000)
    errors = []
    base = str(server.make_url("/"))
    await page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(base) else r.abort())
    page.on("pageerror", lambda exc: (print(exc), errors.append(str(exc))))
    page.on("response", lambda r: errors.append((r.status, r.url)) if "/ai/" in r.url and r.status >= 400 else None)
    await page.add_init_script(
        f"sessionStorage.setItem('dashboard-guild','{harness.FakeGuild.id}');"
        f"sessionStorage.setItem('dashboard-view','{'talk' if width == 320 else 'ai'}')"
    )
    await page.goto(base + "__test_login")
    await page.locator(".p1-home .p1-metrics").first.wait_for(timeout=12000)
    assert await page.locator(".p1-tiles button").count() == 15
    await page.screenshot(path=output / f"overview{width}.png")
    picker = page.locator(".p1-picker")
    ids = await picker.locator("option").evaluate_all("rows=>rows.map(r=>r.value)")
    assert len(ids) == 16

    async def navigate(key):
        await picker.select_option(key)
        await page.locator(f'.p1-shell[data-destination="{key}"]').wait_for()

    for key in ids:
        await navigate(key)
        tabs = await page.locator(".p1-tabs button").evaluate_all("rows=>rows.map(r=>r.dataset.destination)")
        for tab in tabs or [key]:
            if tab != key:
                await page.locator(f'.p1-tabs button[data-destination="{tab}"]').click()
            await page.locator(".p1-content .p1-card, .p1-home").first.wait_for()
            extra = await page.evaluate("document.documentElement.scrollWidth-window.innerWidth")
            assert extra <= 1, (width, tab, extra)

    await navigate("security")
    instant = page.locator('[data-control-path="safety.instant_owner"]')
    assert await instant.count() == int(owner)
    if owner:
        before = await instant.is_checked()
        await instant.set_checked(not before)
        page.once("dialog", lambda dialog: dialog.accept())
        await page.locator('[data-action="save-control"]').click()
        await page.locator(".p1-dock").wait_for(state="hidden")
        assert await instant.is_checked() != before
        # Keep this extra write separate from the scripted burst of channel,
        # budget and build requests. Exercise the production limiter unchanged.
        await asyncio.sleep(ws.SAVE_LIMIT[1])
    await navigate("overview")
    await page.locator('[data-destination="general"]').click()
    await page.locator('[data-control-path="enabled"]').wait_for()
    await navigate("channels")
    for key in ("agent_routing",):
        await page.locator(f'[data-control-path="talk_channel.{key}"]').check()
    await page.locator('[data-control-path="talk_channel.channel_id"]').select_option(str(harness.CHANNELS[3].id))
    await page.locator('[data-control-path="activation.mention"]').set_checked(width != 1450)
    if width == 320:
        await page.locator('[data-control-path="activation.reply"]').uncheck()
    await page.screenshot(path=output / f"channels{width}.png")
    dock = await page.locator(".p1-dock").bounding_box()
    nav = await page.locator(".mobile-nav-wrap").bounding_box()
    assert dock and (not nav or dock["y"] + dock["height"] < nav["y"]), (dock, nav)
    await page.locator('[data-action="save-control"]').click()
    await page.locator(".p1-dock").wait_for(state="hidden")
    assert await page.locator('[data-control-path="talk_channel.agent_routing"]').is_checked()
    await navigate("personality")
    tone = page.locator('[data-control-path="personality.tone"]')
    previous = await tone.input_value()
    await tone.fill("ودود ومباشر")
    await picker.select_option("channels")  # Playwright dismisses unsaved-change confirmation.
    assert await tone.input_value() == "ودود ومباشر"
    await page.get_by_text("تراجع", exact=True).click()
    assert await tone.input_value() == previous
    await navigate("providers")
    cloudflare_toggle = page.locator('[data-control-path="agent.cloudflare"]')
    await cloudflare_toggle.wait_for()
    assert not await cloudflare_toggle.is_checked()
    await page.get_by_role("button", name="تحديث الإحصاءات").click()
    assert await page.get_by_role("button", name="اختبار Cloudflare Workers AI").is_disabled()
    assert not await page.locator('[data-control-path="agent.xkiro"]').is_checked()
    xkiro_model = page.locator('[data-control-path="provider.xkiro_model"]')
    assert await xkiro_model.input_value() == "qwen/qwen3.8-omni-flash:free"
    await xkiro_model.select_option("cohere/aya-expanse-32b")
    assert await xkiro_model.input_value() == "cohere/aya-expanse-32b"
    await page.get_by_text("تراجع", exact=True).click()
    assert await xkiro_model.input_value() == "qwen/qwen3.8-omni-flash:free"
    await page.locator('.p1-tabs [data-destination="budget"]').click()
    limit = page.locator('[data-control-path="monthly_limit_usd"]')
    await limit.fill(str(width))
    await page.locator('[data-action="save-control"]').click()
    await page.locator(".p1-dock").wait_for(state="hidden")
    assert await limit.input_value() == str(width)
    await navigate("jobs")
    await page.locator('.p1-tabs [data-destination="schedule"]').click()
    trigger = page.locator('select:has(option[value="join"])')
    await trigger.select_option("ticket_open")
    assert await page.get_by_text("اختر قناة خاصة.", exact=False).count()
    assert not await page.locator('.p1-content input[type="number"]').count()
    await trigger.select_option("application_new")
    assert await page.locator('.p1-content input[type="number"]').count() == 1
    await trigger.select_option("join")
    assert await page.locator('.p1-content input[type="number"]').count() == 3
    assert not await page.locator('.p1-content input[type="datetime-local"]').count()
    await page.locator('.p1-content textarea').first.wait_for()
    await navigate("build")
    await page.locator(".p1-layout-row input").first.fill("العاب")
    # Production accepts five dashboard build requests per minute per user.
    if len(previews) >= 5:
        await asyncio.sleep(max(0, previews[-5]+61-asyncio.get_running_loop().time()))
    await page.get_by_text("معاينة المخطط", exact=True).click()
    await page.locator("[data-review]").wait_for()
    previews.append(asyncio.get_running_loop().time())
    assert "العاب" in await page.locator(".p1-result").inner_text()
    await asyncio.sleep(ws.SAVE_LIMIT[1])
    await page.locator('select:has(option[value="manual"]):has(option[value="local"])').select_option("local")
    await page.locator('.p1-content textarea').first.fill("جهز نظام السجن كامل")
    # Production accepts five dashboard build requests per minute per user.
    if len(previews) >= 5:
        await asyncio.sleep(max(0, previews[-5]+61-asyncio.get_running_loop().time()))
    await page.get_by_text("معاينة المخطط", exact=True).click()
    await page.locator("[data-review]").wait_for()
    previews.append(asyncio.get_running_loop().time())
    assert "يقرؤون فقط" in await page.locator(".p1-result").inner_text()
    await navigate("commands")
    await page.locator('.p1-tabs button[data-destination="editor"]').click()
    options = page.locator(".p1-options")
    await options.get_by_text("إضافة رد", exact=True).click()
    await options.locator("input").first.fill("مواعيد الدعم")
    await options.locator("textarea").first.fill("كل مساء")
    preview = page.locator(".p1-preview")
    await preview.get_by_text("مواعيد الدعم", exact=True).click()
    await preview.get_by_text("كل مساء", exact=True).wait_for()
    await options.locator("select").select_option("menu")
    await preview.locator("select").select_option("0")
    await preview.get_by_text("كل مساء", exact=True).wait_for()
    assert await page.evaluate("document.documentElement.scrollWidth-window.innerWidth") <= 1
    await options.locator("select").select_option("lookup")
    await preview.locator("input").fill("مواعيد الدعم")
    await preview.get_by_text("بحث في الردود", exact=True).click()
    await preview.get_by_text("كل مساء", exact=True).wait_for()
    await preview.scroll_into_view_if_needed()
    await page.screenshot(path=output / f"editor{width}.png")
    await page.close()
    assert not errors, errors
    print(f"{width}px · 16 sections, saved channel policy, previewed build")


async def run():
    harness.Chan.permissions_for = lambda self, user: discord.Permissions.all()
    bot = Bot()
    bot.cog = AITools(bot)
    bot.community = TicketCommunityStub()
    ws.bot_ref = bot
    with tempfile.TemporaryDirectory() as folder:
        database.DB_NAME = str(Path(folder) / "bot.db")
        await database.init_db()
        await ensure_game_schema()
        await ensure_lobby_schema()
        await bot.cog.custom.store.init()
        await bot.cog.scheduler.store.init()
        app = web.Application(middlewares=[ws.private_responses], client_max_size=ws.MAX_BODY)
        app.add_routes(ws.routes)
        app.router.add_get("/__test_login", harness.test_login)
        async with TestServer(app) as server, async_playwright() as pw:
            browser = await pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH", "/usr/bin/chromium"))
            output = Path(os.getenv("P1_SCREENSHOTS", folder))
            output.mkdir(exist_ok=True)
            previews = []
            for width in (1450, 390, 320):
                await check_viewport(browser, server, output, width, previews)
            await browser.close()


if __name__ == "__main__":
    asyncio.run(run())

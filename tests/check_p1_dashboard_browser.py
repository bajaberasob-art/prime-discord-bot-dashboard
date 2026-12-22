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


async def check_viewport(browser, server, output, width):
    ws.RATE_BUCKETS.clear()
    page = await browser.new_page(viewport={"width": width, "height": 900}, service_workers="block")
    page.set_default_timeout(6000)
    errors = []
    base = str(server.make_url("/"))
    await page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(base) else r.abort())
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("response", lambda r: errors.append((r.status, r.url)) if "/ai/" in r.url and r.status >= 400 else None)
    await page.add_init_script(
        f"sessionStorage.setItem('dashboard-guild','{harness.FakeGuild.id}');"
        "sessionStorage.setItem('dashboard-view','ai')"
    )
    await page.goto(base + "__test_login")
    await page.locator(".p1-overview .prime-ai-island-tile").first.wait_for(timeout=12000)
    await page.wait_for_timeout(900)  # Let the optional counter animation settle for the capture.
    await page.screenshot(path=output / f"overview{width}.png")
    picker = page.locator(".p1-picker")
    ids = await picker.locator("option").evaluate_all("rows=>rows.map(r=>r.value)")
    assert len(ids) == 16

    async def navigate(key):
        if await picker.is_visible():
            await picker.select_option(key)
        else:
            await page.locator(f'.p1-rail [data-destination="{key}"]').click()
        await page.locator(f'.p1-shell[data-destination="{key}"]').wait_for()

    for key in ids:
        await navigate(key)
        tabs = await page.locator(".p1-tabs button").evaluate_all("rows=>rows.map(r=>r.dataset.destination)")
        for tab in tabs or [key]:
            if tab != key:
                await page.locator(f'.p1-tabs button[data-destination="{tab}"]').click()
            await page.locator(".prime-ai-content .prime-ai-card").first.wait_for()
            extra = await page.evaluate("document.documentElement.scrollWidth-window.innerWidth")
            assert extra <= 1, (width, tab, extra)

    await navigate("channels")
    for key in ("enabled", "agent_routing"):
        await page.locator(f'[data-control-path="talk_channel.{key}"]').check()
    await page.locator('[data-control-path="talk_channel.channel_id"]').select_option(str(harness.CHANNELS[3].id))
    await page.locator('[data-control-path="activation.mention"]').set_checked(width != 1450)
    if width == 320:
        await page.locator('[data-control-path="activation.reply"]').uncheck()
    await page.screenshot(path=output / f"channels{width}.png")
    dock = await page.locator(".prime-ai-save-dock").bounding_box()
    nav = await page.locator(".mobile-nav-wrap").bounding_box()
    assert dock and (not nav or dock["y"] + dock["height"] < nav["y"]), (dock, nav)
    await page.locator('[data-action="save-control"]').click()
    await page.locator(".prime-ai-save-dock").wait_for(state="hidden")
    await navigate("build")
    await page.locator(".p1-layout-row input").first.fill("العاب")
    await page.get_by_text("معاينة المخطط", exact=True).click()
    await page.locator("[data-review]").wait_for()
    assert "العاب" in await page.locator(".p1-result").inner_text()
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
            for width in (1450, 390, 320):
                await check_viewport(browser, server, output, width)
            await browser.close()


if __name__ == "__main__":
    asyncio.run(run())

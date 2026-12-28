"""Exercise the economy tab and actual owner routes without a Discord connection."""
import asyncio
import tempfile
from pathlib import Path
from types import SimpleNamespace

from aiohttp import web
from aiohttp.test_utils import TestServer
from playwright.async_api import async_playwright

import database
import web_server as ws
from tests import dashboard_harness as harness
from aigon import store, treasury
from aigon.market import Market


async def run():
    bot = harness.FakeBot()
    harness.FakeGuild.features = ["ENHANCED_ROLE_COLORS"]
    harness.FakeGuild.owner_id = 100000000000000010
    economy = SimpleNamespace(market=Market())
    original = bot.get_cog
    bot.get_cog = lambda name: economy if name == "Economy" else original(name)
    ws.bot_ref = bot
    with tempfile.TemporaryDirectory() as tmp:
        database.DB_NAME = str(Path(tmp)/"market.db")
        await database.init_db()
        from prime_games.engine import ensure_game_schema
        from prime_games.lobbies import ensure_lobby_schema
        await ensure_game_schema()
        await ensure_lobby_schema()
        await store.initialize()
        guild_id = harness.FakeGuild.id
        await store.save(guild_id, 100000000000000010, 0, store.defaults(), panel=(1, 2))
        await store.reserve(2026, guild_id, 100000000000000010, "1", 1, 0)
        await database.get_or_create_user(100000000000000010,guild_id)
        await treasury.move(2027,guild_id,100000000000000010,100000000000000010,50,True)
        await treasury.create(guild_id,2028,"text",3,20)
        app = web.Application(middlewares=[ws.private_responses])
        app.add_routes(ws.routes)
        app.router.add_get("/__test_login", harness.test_login)
        async with TestServer(app) as server, async_playwright() as pw:
            browser = await pw.chromium.launch(executable_path="/usr/bin/chromium")
            base = str(server.make_url("/"))
            for width in (1440,390):
                ws.RATE_BUCKETS.clear()
                page = await browser.new_page(viewport={"width":width,"height":920}, service_workers="block")
                page.set_default_timeout(5000)
                page.on("pageerror", lambda exc: print(str(exc)))
                await page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
                await page.add_init_script(f"sessionStorage.setItem('dashboard-guild','{harness.FakeGuild.id}'); sessionStorage.setItem('dashboard-view','economy')")
                await page.goto(base+"__test_login")
                await page.locator('[data-pc3-section-tab="market"]').click()
                panel = page.locator(".ag-market")
                await panel.locator(".ag-grid button").first.wait_for()
                assert await panel.locator(".ag-grid button").count() == (90 if width == 1440 else 91)
                await panel.get_by_text("تحديد الكل",exact=True).click()
                await panel.locator('.ag-editor input[type=number]').first.fill("500")
                await panel.get_by_text("حفظ الإعدادات",exact=True).click()
                await panel.get_by_text("حُفظت الإعدادات",exact=True).wait_for()
                assert (await store.shop(harness.FakeGuild.id))["items"]["90"]["price"] == 500
                assert await page.evaluate("document.documentElement.scrollWidth-window.innerWidth") <= 1
                if width == 1440:
                    await panel.locator(".ag-custom-colors summary").click()
                    await panel.locator(".ag-custom-colors input[type=number]").fill("91")
                    await panel.get_by_role("button", name="فيروزي وأزرق", exact=True).click()
                    await panel.get_by_role("button", name="إضافة لون خاص", exact=True).click()
                    await panel.get_by_label("رتبة الوصول للون").select_option(str(harness.ROLES[1].id))
                    await panel.get_by_text("حفظ الإعدادات",exact=True).click()
                    await panel.get_by_text("حُفظت الإعدادات",exact=True).wait_for()
                    color = (await store.shop(guild_id))["items"]["91"]
                    assert color["hex"] == "#65F4D0" and color["secondary_hex"] == "#5080FF"
                    assert color["requires_role"] == str(harness.ROLES[1].id)
                await panel.screenshot(path=f"aigon-{width}.png")
                await panel.get_by_text("سجل العمليات",exact=True).click()
                await panel.get_by_text("عملية 2026",exact=True).wait_for()
                await panel.locator(".ag-history .ag-board select").select_option("complete")
                await panel.get_by_text("لا توجد عمليات بهذه الحالة.",exact=True).wait_for()
                assert await page.evaluate("document.documentElement.scrollWidth-window.innerWidth") <= 1
                await panel.get_by_role("button",name="الخزينة والمهام",exact=True).click()
                await panel.get_by_text("رصيد الخزينة · 50 AG",exact=True).wait_for()
                await panel.get_by_text("مستوى كتابي 3",exact=True).wait_for()
                assert await page.evaluate("document.documentElement.scrollWidth-window.innerWidth") <= 1
                await page.close()
                print(width,"passed")
            await browser.close()


if __name__ == "__main__":
    asyncio.run(run())

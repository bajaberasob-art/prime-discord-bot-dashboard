"""Offline Chromium check of sold-out, owned and stale product cards."""
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


DASHBOARD = Path(__file__).resolve().parents[1] / "dashboard"


def serve(route):
    path = urlsplit(route.request.url).path
    if path == "/api/profile-store/state":
        items = [dict(item_id=i, name=f"لون {i}", item_type="card_color", rarity="common",
                      stock_remaining=qty, price=20, currency="moon", owned=i == 2)
                 for i, qty in enumerate((0, 0, 1, None), 1)]
        return route.fulfill(json={"items": items, "wallet": {"coins": 100}})
    if path == "/api/profile-store/purchase":
        return route.fulfill(status=409, json={"error": "out_of_stock"})
    files = {"/": "profile-store.html", "/profile-store/app.js": "profile-store.js",
             "/profile-store/app.css": "profile-store.css"}
    if path in files:
        return route.fulfill(path=DASHBOARD / files[path])
    route.abort()


def check(browser, width):
    page = browser.new_page(viewport={"width": width, "height": 844})
    page.set_default_timeout(4000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.route("**/*", serve)
    page.goto("https://store.test/")
    card = page.locator(".product-card")
    expect(card).to_have_count(4)
    action = page.locator("#primaryAction")
    for ident, label in [(1, "نفدت الكمية"), (2, "تجهيز العنصر"), (3, "شراء الآن"), (4, "شراء الآن")]:
        page.locator(f'.product-card[data-item-id="{ident}"]').click()
        expect(action).to_have_text(label)
        if ident == 1:
            expect(action).to_be_disabled()
        else:
            expect(action).to_be_enabled()
        if ident == 3:
            action.click()
            expect(action).to_have_text("نفدت الكمية")
            expect(action).to_be_disabled()
        page.keyboard.press("Escape")
    page.locator('[data-filter="affordable"]').click()
    expect(card).to_have_count(2)
    assert not errors, errors
    page.close()
    print(f"Stock UI passed at {width}px")


if __name__ == "__main__":
    import shutil
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=shutil.which("chromium"))
        for size in (390, 1440):
            check(browser, size)
        browser.close()

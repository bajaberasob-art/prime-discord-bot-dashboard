import asyncio
import io
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from aiohttp import CookieJar, FormData, web
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image

import aiosqlite
import database
import profile_store_admin
import profile_store_db
import profile_store_public


class PrimeProfilePublicStoreTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.original_db_name = database.DB_NAME
        self.original_routes_registered = profile_store_public._registered
        self.temp_dir = tempfile.TemporaryDirectory(prefix="prime_profile_public_store_")
        database.DB_NAME = os.path.join(self.temp_dir.name, "store.db")
        await database.init_db()
        await profile_store_db.ensure_profile_store_schema()
        self.session = {"guild_id": 99, "user_id": 1234, "expires_at": "2099-01-01T00:00:00Z"}

    async def asyncTearDown(self):
        profile_store_public._registered = self.original_routes_registered
        database.DB_NAME = self.original_db_name
        self.temp_dir.cleanup()

    async def _seed_coin_wallet(self, balance=100):
        async with database.connect() as db:
            await db.execute(
                """
                INSERT INTO users (user_id, guild_id, balance, bank)
                VALUES (?, ?, ?, 0)
                """,
                (self.session["user_id"], self.session["guild_id"], int(balance)),
            )
            await db.commit()

    async def _add_item(
        self, slug, *, item_type="background", price=20, currency="moon",
        name="Test item", asset_path=None, category="test", subcategory="demo",
    ):
        async with database.connect() as db:
            cursor = await db.execute(
                """
                INSERT INTO profile_store_items
                    (slug, name, description, item_type, category, subcategory,
                     rarity, price, currency, asset_path, is_active, is_featured)
                VALUES (?, ?, ?, ?, ?, ?, 'common', ?, ?, ?, 1, 0)
                """,
                (slug, name, "Item for storefront integration tests", item_type,
                 category, subcategory, price, currency, asset_path),
            )
            await db.commit()
            return int(cursor.lastrowid)

    async def test_category_admin_api_rejects_authenticated_non_owner(self):
        original_registered = profile_store_admin._registered
        profile_store_admin._registered = False

        async def authorize(_request, *, write=False, management_tier=None):
            return {"id": 555}, SimpleNamespace(id=99)

        routes = web.RouteTableDef()
        profile_store_admin.register_profile_store_admin_routes(routes, authorize)
        app = web.Application()
        app["bot"] = SimpleNamespace(owner_id=None, owner_ids=set(), application=None)
        app.add_routes(routes)
        client = TestClient(TestServer(app))
        try:
            with patch.dict(os.environ, {
                "PROFILE_STORE_ADMIN_IDS": "", "BOT_OWNER_IDS": "", "BOT_OWNER_ID": "",
            }):
                await client.start_server()
                response = await client.post(
                    "/api/guild/99/profile-store/categories",
                    json={"name": "forbidden-section", "parent_id": None, "sort_order": 0, "is_active": True},
                )
                self.assertEqual(response.status, 403, await response.text())
                self.assertIn("profile_store_owner_required", await response.text())
        finally:
            await client.close()
            profile_store_admin._registered = original_registered

    async def test_server_rejects_publishing_image_products_without_a_valid_file(self):
        original_registered = profile_store_admin._registered
        profile_store_admin._registered = False

        async def authorize(_request, *, write=False, management_tier=None):
            return {"_local_dev": True, "id": 777}, SimpleNamespace(id=99)

        routes = web.RouteTableDef()
        profile_store_admin.register_profile_store_admin_routes(routes, authorize)
        app = web.Application()
        app["bot"] = None
        app.add_routes(routes)
        client = TestClient(TestServer(app))
        try:
            await client.start_server()
            blocked_create = await client.post(
                "/api/guild/99/profile-store/items",
                json={
                    "slug": "missing-image-active", "name": "Missing image",
                    "item_type": "background", "category": "upload-tests",
                    "price": 0, "currency": "moon", "is_active": True,
                    "is_featured": False,
                },
            )
            self.assertEqual(blocked_create.status, 400, await blocked_create.text())
            self.assertIn("asset_required_before_publish", await blocked_create.text())

            created = await client.post(
                "/api/guild/99/profile-store/items",
                json={
                    "slug": "missing-image-hidden", "name": "Missing image hidden",
                    "item_type": "background", "category": "upload-tests",
                    "price": 0, "currency": "moon", "is_active": False,
                    "is_featured": False,
                },
            )
            self.assertEqual(created.status, 201, await created.text())
            item_id = (await created.json())["item"]["item_id"]
            publish = await client.put(
                f"/api/guild/99/profile-store/items/{item_id}",
                json={
                    "slug": "missing-image-hidden", "name": "Missing image hidden",
                    "item_type": "background", "category": "upload-tests",
                    "price": 0, "currency": "moon", "is_active": True,
                    "is_featured": False,
                },
            )
            self.assertEqual(publish.status, 409, await publish.text())
            self.assertIn("asset_required_before_publish", await publish.text())

            async with database.connect() as db:
                await db.execute(
                    "UPDATE profile_store_items SET asset_path = ? WHERE item_id = ?",
                    ("catalog/99/missing-file.png", item_id),
                )
                await db.commit()
            catalog = await client.get("/api/guild/99/profile-store")
            self.assertEqual(catalog.status, 200, await catalog.text())
            item = next(v for v in (await catalog.json())["items"] if v["item_id"] == item_id)
            self.assertFalse(item["has_asset"], "a DB path alone must not count as an existing image file")
        finally:
            await client.close()
            profile_store_admin._registered = original_registered


    async def test_legacy_empty_metadata_update_preserves_template_layout(self):
        original_registered = profile_store_admin._registered
        profile_store_admin._registered = False
        old_metadata = {
            "width": 1280, "height": 460, "layout": "wide",
            "avatar": {"x": 990, "y": 35, "size": 92},
            "stats": [{"key": "balance", "label": "الرصيد", "x": 30, "y": 330, "w": 280, "h": 55}],
        }
        async with database.connect() as db:
            cursor = await db.execute(
                """
                INSERT INTO profile_store_items
                    (slug, name, description, item_type, category, subcategory,
                     rarity, price, currency, style_json, metadata_json, is_active, is_featured)
                VALUES ('layout-preserve-test', 'Layout preserve', '', 'card_template',
                        'templates', '', 'common', 150, 'moon', '{}', ?, 0, 0)
                """,
                (json.dumps(old_metadata, ensure_ascii=False),),
            )
            await db.commit()
            item_id = int(cursor.lastrowid)

        async def authorize(_request, *, write=False, management_tier=None):
            return {"_local_dev": True, "id": 777}, SimpleNamespace(id=99)

        routes = web.RouteTableDef()
        profile_store_admin.register_profile_store_admin_routes(routes, authorize)
        app = web.Application()
        app["bot"] = None
        app.add_routes(routes)
        client = TestClient(TestServer(app))
        try:
            await client.start_server()
            response = await client.put(
                f"/api/guild/99/profile-store/items/{item_id}",
                json={
                    "slug": "layout-preserve-test", "name": "Layout preserve updated",
                    "description": "updated", "item_type": "card_template",
                    "category": "templates", "subcategory": "", "rarity": "common",
                    "price": 200, "currency": "moon", "style": {},
                    "is_active": False, "is_featured": False,
                },
            )
            self.assertEqual(response.status, 200, await response.text())
            async with database.connect() as db:
                async with db.execute(
                    "SELECT price, metadata_json FROM profile_store_items WHERE item_id = ?",
                    (item_id,),
                ) as cursor:
                    row = await cursor.fetchone()
            self.assertEqual(int(row[0]), 200)
            self.assertEqual(json.loads(row[1]), old_metadata)
        finally:
            await client.close()
            profile_store_admin._registered = original_registered

    async def test_admin_asset_upload_route_sanitizes_image_and_rejects_invalid_content(self):
        original_registered = profile_store_admin._registered
        profile_store_admin._registered = False

        async def authorize(_request, *, write=False, management_tier=None):
            return {"_local_dev": True, "id": 777}, SimpleNamespace(id=99)

        routes = web.RouteTableDef()
        profile_store_admin.register_profile_store_admin_routes(routes, authorize)
        app = web.Application()
        app["bot"] = None
        app.add_routes(routes)
        client = TestClient(TestServer(app))
        try:
            await client.start_server()
            created = await client.post(
                "/api/guild/99/profile-store/items",
                json={
                    "slug": "asset-upload-test", "name": "Upload test",
                    "item_type": "background", "category": "upload-tests",
                    "price": 0, "currency": "moon", "is_active": False,
                    "is_featured": False,
                },
            )
            self.assertEqual(created.status, 201, await created.text())
            item_id = (await created.json())["item"]["item_id"]

            buffer = io.BytesIO()
            Image.new("RGBA", (72, 48), (36, 180, 220, 180)).save(buffer, format="PNG")
            form = FormData()
            form.add_field("file", buffer.getvalue(), filename="test.png", content_type="image/png")
            uploaded = await client.post(
                f"/api/guild/99/profile-store/items/{item_id}/asset", data=form,
            )
            self.assertEqual(uploaded.status, 201, await uploaded.text())
            payload = await uploaded.json()
            self.assertTrue(payload["has_asset"])
            self.assertEqual(payload["format"], "PNG")

            preview = await client.get(
                f"/api/guild/99/profile-store/items/{item_id}/asset",
            )
            self.assertEqual(preview.status, 200)
            self.assertEqual(preview.headers.get("Content-Type"), "image/png")
            with Image.open(io.BytesIO(await preview.read())) as image:
                self.assertEqual(image.size, (72, 48))

            gif_buffer = io.BytesIO()
            gif_frames = [
                Image.new("RGB", (72, 48), (20, 140, 220)),
                Image.new("RGB", (72, 48), (220, 80, 140)),
            ]
            gif_frames[0].save(
                gif_buffer, format="GIF", save_all=True,
                append_images=gif_frames[1:], duration=[80, 120], loop=0,
            )
            gif_form = FormData()
            gif_form.add_field("file", gif_buffer.getvalue(), filename="motion.gif", content_type="image/gif")
            gif_upload = await client.post(
                f"/api/guild/99/profile-store/items/{item_id}/asset", data=gif_form,
            )
            self.assertEqual(gif_upload.status, 201, await gif_upload.text())
            gif_payload = await gif_upload.json()
            self.assertEqual(gif_payload["format"], "GIF")
            self.assertEqual(gif_payload["frames"], 2)
            self.assertTrue(gif_payload["animated"])

            gif_preview = await client.get(
                f"/api/guild/99/profile-store/items/{item_id}/asset",
            )
            self.assertEqual(gif_preview.status, 200)
            self.assertEqual(gif_preview.headers.get("Content-Type"), "image/gif")
            with Image.open(io.BytesIO(await gif_preview.read())) as image:
                self.assertEqual(image.n_frames, 2)
                image.seek(1)
                self.assertEqual(image.info.get("duration"), 120)

            invalid = FormData()
            invalid.add_field("file", b"not an image", filename="bad.png", content_type="image/png")
            rejected = await client.post(
                f"/api/guild/99/profile-store/items/{item_id}/asset", data=invalid,
            )
            self.assertEqual(rejected.status, 400)
            self.assertFalse((await rejected.json()).get("has_asset", False))

            async with database.connect(aiosqlite.Row) as db:
                async with db.execute(
                    "SELECT action, entity_type FROM profile_store_catalog_audit WHERE entity_id = ?",
                    (item_id,),
                ) as cursor:
                    audit = await cursor.fetchall()
            self.assertTrue(any(row["action"] == "asset_uploaded" and row["entity_type"] == "asset" for row in audit))
            self.assertTrue(any(row["action"] == "asset_replaced" and row["entity_type"] == "asset" for row in audit))
        finally:
            await client.close()
            profile_store_admin._registered = original_registered

    async def test_member_custom_background_upload_charges_safely_and_can_be_cleared(self):
        original_registered = profile_store_public._registered
        profile_store_public._registered = False
        async with database.connect() as db:
            await db.execute(
                """
                UPDATE profile_store_settings
                SET enabled = 1, custom_upload_enabled = 1,
                    custom_upload_price = 25, custom_upload_currency = 'moon',
                    max_custom_upload_bytes = 1048576
                WHERE settings_id = 1
                """
            )
            await db.commit()
        await self._seed_coin_wallet(balance=100)

        async def authorize(_request, *, write=False):
            return dict(self.session, session_hash="test-session"), None

        routes = web.RouteTableDef()
        profile_store_public.register_profile_store_public_routes(routes)
        app = web.Application(client_max_size=2 * 1024 * 1024)
        app["bot"] = None
        app.add_routes(routes)
        client = TestClient(TestServer(app))
        asset_root = os.path.join(self.temp_dir.name, "custom-assets")
        try:
            with patch.dict(os.environ, {"PROFILE_STORE_ASSET_DIR": asset_root, "DB_PATH": ""}):
                with patch.object(profile_store_public, "_authorize_request", new=authorize):
                    await client.start_server()
                    image_buffer = io.BytesIO()
                    Image.new("RGB", (120, 60), "#E85C36").save(image_buffer, format="PNG")
                    form = FormData()
                    form.add_field("file", image_buffer.getvalue(), filename="my-background.png", content_type="image/png")
                    uploaded = await client.post("/api/profile-store/custom-background", data=form)
                    self.assertEqual(uploaded.status, 200, await uploaded.text())
                    payload = await uploaded.json()
                    self.assertEqual(payload["price_paid"], 25)
                    self.assertEqual((payload["width"], payload["height"]), (120, 60))

                    wallet = await profile_store_db.get_profile_wallet(self.session["guild_id"], self.session["user_id"])
                    self.assertEqual(wallet["balance"], 75)
                    configuration = await profile_store_db.get_profile_card_configuration(
                        self.session["guild_id"], self.session["user_id"],
                    )
                    custom_background = configuration["background"]
                    self.assertEqual(custom_background["name"], "خلفية مخصصة")
                    custom_file = Path(asset_root) / custom_background["asset_path"]
                    self.assertTrue(custom_file.is_file())

                    # A second upload that cannot be paid must not replace the existing background.
                    async with database.connect() as db:
                        await db.execute(
                            "UPDATE profile_store_settings SET custom_upload_price = 500 WHERE settings_id = 1"
                        )
                        await db.commit()
                    second_form = FormData()
                    second_form.add_field("file", image_buffer.getvalue(), filename="replacement.png", content_type="image/png")
                    rejected = await client.post("/api/profile-store/custom-background", data=second_form)
                    self.assertEqual(rejected.status, 402, await rejected.text())
                    wallet = await profile_store_db.get_profile_wallet(self.session["guild_id"], self.session["user_id"])
                    self.assertEqual(wallet["balance"], 75)
                    configuration = await profile_store_db.get_profile_card_configuration(
                        self.session["guild_id"], self.session["user_id"],
                    )
                    self.assertEqual(configuration["background"]["asset_path"], custom_background["asset_path"])
                    self.assertTrue(custom_file.is_file())

                    cleared = await client.post("/api/profile-store/custom-background/clear", json={})
                    self.assertEqual(cleared.status, 200, await cleared.text())
                    self.assertFalse(custom_file.exists())
                    configuration = await profile_store_db.get_profile_card_configuration(
                        self.session["guild_id"], self.session["user_id"],
                    )
                    self.assertIsNone(configuration["background"])
                    wallet = await profile_store_db.get_profile_wallet(self.session["guild_id"], self.session["user_id"])
                    self.assertEqual(wallet["balance"], 75)
        finally:
            await client.close()
            profile_store_public._registered = original_registered


    async def test_custom_avatar_is_independent_and_member_private(self):
        profile_store_public._registered = False
        routes = web.RouteTableDef()
        profile_store_public.register_profile_store_public_routes(routes)
        app = web.Application()
        app["bot"] = None
        app.add_routes(routes)
        client = TestClient(TestServer(app))
        image = io.BytesIO()
        Image.new("RGB", (80, 60), "blue").save(image, format="PNG")
        identity = dict(self.session)
        async def authorize(_request, *, write=False):
            return dict(identity, session_hash="avatar-test"), None
        def form():
            data = FormData()
            # Mobile providers may send a generic MIME type for a valid image.
            data.add_field("file", image.getvalue(), filename="photo.png", content_type="application/octet-stream")
            return data
        try:
            with patch.dict(os.environ, {"PROFILE_STORE_ASSET_DIR": self.temp_dir.name + "/assets", "DB_PATH": ""}):
                with patch.object(profile_store_public, "_authorize_request", new=authorize):
                    await client.start_server()
                    background = await client.post("/api/profile-store/custom-background", data=form())
                    self.assertEqual(background.status, 200, await background.text())
                    avatar = await client.post("/api/profile-store/custom-avatar", data=form())
                    self.assertEqual(avatar.status, 200, await avatar.text())
                    self.assertTrue((await avatar.json())["has_avatar"])
                    state = await (await client.get("/api/profile-store/state")).json()
                    self.assertTrue(state["custom_upload"]["has_avatar"])
                    self.assertTrue(state["custom_upload"]["has_background"])
                    picture_path = state["custom_upload"]["avatar_url"]
                    picture = await client.get(picture_path)
                    self.assertEqual(picture.status, 200, await picture.text() if picture.status != 200 else "")
                    with Image.open(io.BytesIO(await picture.read())) as decoded:
                        self.assertEqual(decoded.size, (80, 60))
                    identity["user_id"] += 1
                    other = await client.get(picture_path)
                    self.assertEqual(other.status, 404)
                    identity["user_id"] -= 1
                    cfg = await profile_store_db.get_profile_card_configuration(identity["guild_id"], identity["user_id"])
                    self.assertTrue(cfg["custom_avatar"]["asset_path"].startswith("custom-avatars/"))
                    self.assertTrue(cfg["background"]["asset_path"].startswith("custom-backgrounds/"))
                    cleared = await client.post("/api/profile-store/custom-avatar/clear", json={})
                    self.assertEqual(cleared.status, 200)
                    cfg = await profile_store_db.get_profile_card_configuration(identity["guild_id"], identity["user_id"])
                    self.assertIsNone(cfg["custom_avatar"])
                    self.assertIsNotNone(cfg["background"])
        finally:
            await client.close()

    async def test_admin_category_crud_audits_changes_and_hidden_sections_disappear_from_store(self):
        original_registered = profile_store_admin._registered
        profile_store_admin._registered = False

        async def authorize(_request, *, write=False, management_tier=None):
            return {"_local_dev": True, "id": 777}, SimpleNamespace(id=99)

        async def read_json_body(request):
            return await request.json()

        routes = web.RouteTableDef()
        profile_store_admin.register_profile_store_admin_routes(routes, authorize, read_json_body)
        app = web.Application()
        app["bot"] = None
        app.add_routes(routes)
        client = TestClient(TestServer(app))
        try:
            await client.start_server()
            created_category = await client.post(
                "/api/guild/99/profile-store/categories",
                json={"name": "test-section", "parent_id": None, "sort_order": 20, "is_active": True},
            )
            self.assertEqual(created_category.status, 201, await created_category.text())
            category = (await created_category.json())["category"]
            self.assertTrue(category["is_active"])

            created_item = await client.post(
                "/api/guild/99/profile-store/items",
                json={
                    "slug": "test-section-free", "name": "Free section item",
                    "item_type": "card_color", "category": "test-section",
                    "subcategory": "", "price": 0, "currency": "moon",
                    "is_active": True, "is_featured": False,
                },
            )
            self.assertEqual(created_item.status, 201, await created_item.text())
            item = (await created_item.json())["item"]
            self.assertEqual(item["price"], 0)

            visible = await profile_store_public._store_state(
                SimpleNamespace(app={"bot": None}), self.session,
            )
            self.assertIn(item["item_id"], {entry["item_id"] for entry in visible["items"]})
            self.assertIn("test-section", {entry["name"] for entry in visible["categories"]})
            visible_category = next(entry for entry in visible["categories"] if entry["name"] == "test-section")
            self.assertEqual(visible_category["sort_order"], 20)
            empty_category_response = await client.post(
                "/api/guild/99/profile-store/categories",
                json={"name": "empty-section", "parent_id": None, "sort_order": 21, "is_active": True},
            )
            self.assertEqual(empty_category_response.status, 201, await empty_category_response.text())
            visible_with_empty = await profile_store_public._store_state(
                SimpleNamespace(app={"bot": None}), self.session,
            )
            self.assertIn("empty-section", {entry["name"] for entry in visible_with_empty["categories"]})
            admin_catalog = await client.get("/api/guild/99/profile-store")
            category_rows = (await admin_catalog.json())["categories"]
            ordered_ids = [row["category_id"] for row in category_rows]
            section_index = next(i for i, row in enumerate(category_rows) if row["name"] == "test-section")
            empty_index = next(i for i, row in enumerate(category_rows) if row["name"] == "empty-section")
            ordered_ids[section_index], ordered_ids[empty_index] = ordered_ids[empty_index], ordered_ids[section_index]
            reordered = await client.put(
                "/api/guild/99/profile-store/categories/reorder",
                json={"category_ids": ordered_ids},
            )
            self.assertEqual(reordered.status, 200, await reordered.text())
            reordered_state = await profile_store_public._store_state(
                SimpleNamespace(app={"bot": None}), self.session,
            )
            order_by_name = {row["name"]: row["sort_order"] for row in reordered_state["categories"]}
            self.assertLess(order_by_name["empty-section"], order_by_name["test-section"])

            hidden = await client.put(
                f"/api/guild/99/profile-store/categories/{category['category_id']}",
                json={"name": "test-section", "parent_id": None, "sort_order": 20, "is_active": False},
            )
            self.assertEqual(hidden.status, 200, await hidden.text())
            hidden_state = await profile_store_public._store_state(
                SimpleNamespace(app={"bot": None}), self.session,
            )
            self.assertNotIn(item["item_id"], {entry["item_id"] for entry in hidden_state["items"]})
            self.assertNotIn("test-section", {entry["name"] for entry in hidden_state["categories"]})
            with self.assertRaises(profile_store_public.StoreActionError) as purchase_error:
                await profile_store_public._purchase_item(self.session, item["item_id"])
            self.assertEqual(purchase_error.exception.code, "item_not_found")

            settings_response = await client.post(
                "/api/guild/99/profile-store/settings",
                json={"enabled": True},
            )
            self.assertEqual(settings_response.status, 200, await settings_response.text())

            async with database.connect(aiosqlite.Row) as db:
                async with db.execute(
                    "SELECT action, entity_type FROM profile_store_catalog_audit WHERE guild_id = 99 ORDER BY audit_id"
                ) as cursor:
                    audit = await cursor.fetchall()
            self.assertTrue(any(row["action"] == "category_created" for row in audit))
            self.assertTrue(any(row["action"] == "item_created" for row in audit))
            self.assertTrue(any(row["action"] == "category_updated" for row in audit))
            self.assertTrue(any(row["action"] == "settings_updated" and row["entity_type"] == "settings" for row in audit))
        finally:
            await client.close()
            profile_store_admin._registered = original_registered

    async def test_admin_gem_grant_is_scoped_and_audited(self):
        original_registered = profile_store_admin._registered
        profile_store_admin._registered = False

        async def authorize(_request, *, write=False, management_tier=None):
            return {"_local_dev": True, "id": 777}, SimpleNamespace(id=99)

        async def read_json_body(request):
            return await request.json()

        routes = web.RouteTableDef()
        profile_store_admin.register_profile_store_admin_routes(routes, authorize, read_json_body)
        app = web.Application()
        app.add_routes(routes)
        client = TestClient(TestServer(app))
        try:
            await client.start_server()
            granted = await client.post(
                "/api/guild/99/profile-store/users/1234/gems",
                json={"delta": 60, "reason": "launch_reward"},
            )
            self.assertEqual(granted.status, 200, await granted.text())
            self.assertEqual((await granted.json())["balance"], 60)

            async with database.connect(aiosqlite.Row) as db:
                async with db.execute(
                    "SELECT balance FROM user_profile_gem_wallets WHERE guild_id = 99 AND user_id = 1234"
                ) as cursor:
                    wallet = await cursor.fetchone()
                async with db.execute(
                    """
                    SELECT actor_user_id, target_user_id, action, delta, balance_after, reason
                    FROM profile_store_admin_audit
                    WHERE guild_id = 99 AND target_user_id = 1234
                    ORDER BY audit_id DESC LIMIT 1
                    """
                ) as cursor:
                    audit = await cursor.fetchone()
            self.assertEqual(wallet["balance"], 60)
            self.assertEqual(tuple(audit), (777, 1234, "gem_grant", 60, 60, "launch_reward"))

            wrong_scope = await client.post(
                "/api/guild/100/profile-store/users/1234/gems",
                json={"delta": 20, "reason": "wrong_scope"},
            )
            self.assertEqual(wrong_scope.status, 403)

            overdraw = await client.post(
                "/api/guild/99/profile-store/users/1234/gems",
                json={"delta": -100, "reason": "invalid_overdraw"},
            )
            self.assertEqual(overdraw.status, 409)
            async with database.connect(aiosqlite.Row) as db:
                async with db.execute(
                    "SELECT balance FROM user_profile_gem_wallets WHERE guild_id = 99 AND user_id = 1234"
                ) as cursor:
                    wallet = await cursor.fetchone()
            self.assertEqual(wallet["balance"], 60)
        finally:
            await client.close()
            profile_store_admin._registered = original_registered

    async def test_http_store_session_csrf_and_free_purchase_flow(self):
        profile_store_public._registered = False
        routes = web.RouteTableDef()
        profile_store_public.register_profile_store_public_routes(routes)
        app = web.Application()
        app["bot"] = None
        app.add_routes(routes)
        client = TestClient(TestServer(app), cookie_jar=CookieJar(unsafe=True))
        try:
            await client.start_server()

            page = await client.get("/profile-store")
            self.assertEqual(page.status, 200)
            self.assertIn("AIGES", await page.text())
            self.assertEqual(page.headers.get("Referrer-Policy"), "no-referrer")
            self.assertEqual(page.headers.get("X-Frame-Options"), "DENY")

            anonymous = await client.get("/api/profile-store/state")
            self.assertEqual(anonymous.status, 401)
            self.assertEqual((await anonymous.json())["error"], "store_session_expired")

            token, _expires_at = await profile_store_db.create_profile_store_session(99, 1234)
            exchange = await client.get(
                "/profile-store", params={"token": token}, allow_redirects=False,
            )
            self.assertEqual(exchange.status, 302)
            self.assertEqual(exchange.headers.get("Location"), "/profile-store")
            self.assertIn("prime_profile_store", exchange.headers.getall("Set-Cookie")[0])

            state_response = await client.get("/api/profile-store/state")
            self.assertEqual(state_response.status, 200)
            data = await state_response.json()
            self.assertEqual(data["user"]["id"], "1234")
            self.assertEqual(data["wallet"]["coins"], 0)
            async with database.connect(aiosqlite.Row) as db:
                async with db.execute(
                    "SELECT 1 FROM users WHERE user_id = 1234 AND guild_id = 99"
                ) as cursor:
                    self.assertIsNone(await cursor.fetchone())

            async with database.connect(aiosqlite.Row) as db:
                async with db.execute(
                    "SELECT item_id FROM profile_store_items WHERE slug = 'profile-neon-wide' AND is_active = 1"
                ) as cursor:
                    item = await cursor.fetchone()
            self.assertIsNotNone(item)
            item_id = int(item["item_id"])

            preview_without_bot = await client.get(f"/api/profile-store/preview/{item_id}")
            self.assertEqual(preview_without_bot.status, 503)
            self.assertEqual((await preview_without_bot.json())["error"], "bot_unavailable")

            rejected = await client.post(
                "/api/profile-store/purchase", json={"item_id": item_id},
            )
            self.assertEqual(rejected.status, 403)
            self.assertEqual((await rejected.json())["error"], "csrf")

            csrf_cookie = client.session.cookie_jar.filter_cookies(client.make_url("/"))["prime_profile_csrf"].value
            origin = str(client.make_url("/")).rstrip("/")
            wrong_origin = await client.post(
                "/api/profile-store/purchase",
                json={"item_id": item_id},
                headers={"Origin": "https://attacker.example", "X-CSRF-Token": csrf_cookie},
            )
            self.assertEqual(wrong_origin.status, 403)
            self.assertEqual((await wrong_origin.json())["error"], "csrf")

            oversized = await client.post(
                "/api/profile-store/purchase",
                data="x" * (profile_store_public.MAX_REQUEST_BODY + 1),
                headers={
                    "Content-Type": "application/json",
                    "Origin": origin,
                    "X-CSRF-Token": csrf_cookie,
                },
            )
            self.assertEqual(oversized.status, 400)
            self.assertEqual((await oversized.json())["error"], "request_too_large")

            purchased = await client.post(
                "/api/profile-store/purchase",
                json={"item_id": item_id},
                headers={"Origin": origin, "X-CSRF-Token": csrf_cookie},
            )
            self.assertEqual(purchased.status, 200, await purchased.text())
            payload = await purchased.json()
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["purchase"]["item_id"], item_id)

            duplicate = await client.post(
                "/api/profile-store/purchase",
                json={"item_id": item_id},
                headers={"Origin": origin, "X-CSRF-Token": csrf_cookie},
            )
            self.assertEqual(duplicate.status, 409)
            self.assertEqual((await duplicate.json())["error"], "already_owned")
        finally:
            await client.close()

    async def test_opening_store_does_not_mint_default_coins_for_missing_wallet(self):
        item_id = await self._add_item("free-item-no-wallet", price=0, currency="moon")
        state = await profile_store_public._store_state(SimpleNamespace(app={}), self.session)
        self.assertEqual(state["wallet"]["coins"], 0)
        async with database.connect(aiosqlite.Row) as db:
            async with db.execute(
                "SELECT 1 FROM users WHERE user_id = 1234 AND guild_id = 99"
            ) as cursor:
                self.assertIsNone(await cursor.fetchone())

        purchase = await profile_store_public._purchase_item(self.session, item_id)
        self.assertEqual(purchase["balance"], 0)
        async with database.connect(aiosqlite.Row) as db:
            async with db.execute(
                "SELECT 1 FROM users WHERE user_id = 1234 AND guild_id = 99"
            ) as cursor:
                self.assertIsNone(await cursor.fetchone())

    async def test_store_state_reads_existing_prime_wallet_and_owned_catalog(self):
        await self._seed_coin_wallet(100)
        await self._add_item("test-store-background", asset_path="assets/profile_templates/01_portrait_neon_pink.png")
        request = SimpleNamespace(app={})
        data = await profile_store_public._store_state(request, self.session)

        self.assertEqual(data["brand"], "AIGES")
        self.assertEqual(data["wallet"]["coins"], 100)
        self.assertEqual(data["wallet"]["gems"], 0)
        self.assertEqual(data["guild"]["id"], "99")
        self.assertEqual(data["user"]["id"], "1234")
        self.assertTrue(any(item["slug"] == "profile-neon-wide" for item in data["items"]))
        self.assertTrue(any(item["slug"] == "test-store-background" for item in data["items"]))
        self.assertTrue(all(item["currency"] in {"moon", "gem"} for item in data["items"]))

    async def test_one_paid_unit_across_two_guilds_charges_only_the_buyer(self):
        await self._seed_coin_wallet(100)
        item = await self._add_item("last-unit", price=20)
        async with database.connect() as db:
            await db.execute("INSERT INTO users (user_id, guild_id, balance, bank) VALUES (4567, 101, 100, 0)")
            await db.execute("UPDATE profile_store_items SET stock_remaining=1 WHERE item_id=?", (item,))
            await db.commit()
        results = await asyncio.gather(
            profile_store_public._purchase_item(self.session, item),
            profile_store_public._purchase_item({"guild_id": 101, "user_id": 4567}, item),
            return_exceptions=True)
        self.assertEqual([r.code for r in results if isinstance(r, profile_store_public.StoreActionError)],
                         ["out_of_stock"])
        self.assertEqual([r["balance"] for r in results if isinstance(r, dict)], [80])
        async with database.connect() as db:
            self.assertEqual(await db.execute_fetchall("SELECT balance FROM users ORDER BY balance"), [(80,), (100,)])
            self.assertEqual(await db.execute_fetchall("SELECT stock_remaining FROM profile_store_items WHERE item_id=?", (item,)), [(0,)])
            self.assertEqual(await db.execute_fetchall("SELECT delta FROM profile_store_transactions WHERE item_id=?", (item,)), [(-20,)])
            self.assertEqual(await db.execute_fetchall("SELECT COUNT(*) FROM user_profile_inventory WHERE item_id=?", (item,)), [(1,)])

    async def test_coin_purchase_is_atomic_and_duplicate_purchase_does_not_charge_twice(self):
        await self._seed_coin_wallet(100)
        item_id = await self._add_item("prime-coins-item", price=35, currency="moon")
        result = await profile_store_public._purchase_item(self.session, item_id)
        self.assertEqual(result["balance"], 65)
        self.assertEqual(result["currency"], "moon")

        with self.assertRaises(profile_store_public.StoreActionError) as caught:
            await profile_store_public._purchase_item(self.session, item_id)
        self.assertEqual(caught.exception.code, "already_owned")

        async with database.connect(aiosqlite.Row) as db:
            async with db.execute(
                "SELECT balance FROM users WHERE guild_id = 99 AND user_id = 1234"
            ) as cursor:
                wallet = await cursor.fetchone()
            async with db.execute(
                """
                SELECT COUNT(*) FROM user_profile_inventory
                WHERE guild_id = 99 AND user_id = 1234 AND item_id = ?
                """,
                (item_id,),
            ) as cursor:
                owned_count = (await cursor.fetchone())[0]
            async with db.execute(
                """
                SELECT COUNT(*) FROM profile_store_transactions
                WHERE guild_id = 99 AND user_id = 1234 AND item_id = ?
                  AND transaction_type = 'purchase'
                """,
                (item_id,),
            ) as cursor:
                transaction_count = (await cursor.fetchone())[0]
        self.assertEqual(wallet["balance"], 65)
        self.assertEqual(owned_count, 1)
        self.assertEqual(transaction_count, 1)

    async def test_gem_purchase_uses_separate_wallet_and_ledger(self):
        item_id = await self._add_item("prime-gem-item", price=30, currency="gem")
        async with database.connect() as db:
            await db.execute(
                """
                INSERT INTO user_profile_gem_wallets (guild_id, user_id, balance)
                VALUES (99, 1234, 55)
                """
            )
            await db.commit()

        result = await profile_store_public._purchase_item(self.session, item_id)
        self.assertEqual(result["balance"], 25)
        async with database.connect(aiosqlite.Row) as db:
            async with db.execute(
                "SELECT balance FROM user_profile_gem_wallets WHERE guild_id = 99 AND user_id = 1234"
            ) as cursor:
                wallet = await cursor.fetchone()
            async with db.execute(
                """
                SELECT currency, delta, balance_after FROM profile_store_transactions
                WHERE guild_id = 99 AND user_id = 1234 AND item_id = ?
                """,
                (item_id,),
            ) as cursor:
                ledger = await cursor.fetchone()
        self.assertEqual(wallet["balance"], 25)
        self.assertEqual(tuple(ledger), ("gem", -30, 25))

    async def test_insufficient_balance_does_not_create_inventory_or_ledger_entry(self):
        item_id = await self._add_item("too-expensive-prime-item", price=500, currency="moon")
        with self.assertRaises(profile_store_public.StoreActionError) as caught:
            await profile_store_public._purchase_item(self.session, item_id)
        self.assertEqual(caught.exception.code, "insufficient_coins")
        async with database.connect() as db:
            async with db.execute(
                "SELECT COUNT(*) FROM user_profile_inventory WHERE guild_id = 99 AND user_id = 1234 AND item_id = ?",
                (item_id,),
            ) as cursor:
                inventory_count = (await cursor.fetchone())[0]
            async with db.execute(
                "SELECT COUNT(*) FROM profile_store_transactions WHERE guild_id = 99 AND user_id = 1234 AND item_id = ?",
                (item_id,),
            ) as cursor:
                ledger_count = (await cursor.fetchone())[0]
        self.assertEqual(inventory_count, 0)
        self.assertEqual(ledger_count, 0)

    async def test_item_must_be_owned_before_equip_and_equipped_state_is_persisted(self):
        item_id = await self._add_item("equip-profile-template", item_type="card_template", price=0)
        with self.assertRaises(profile_store_public.StoreActionError) as caught:
            await profile_store_public._equip_item(self.session, item_id)
        self.assertEqual(caught.exception.code, "item_not_owned")

        await profile_store_public._purchase_item(self.session, item_id)
        result = await profile_store_public._equip_item(self.session, item_id)
        self.assertEqual(result["slot_key"], "template_item_id")
        configuration = await profile_store_db.get_profile_card_configuration(99, 1234)
        self.assertIsNotNone(configuration["template"])
        self.assertEqual(int(configuration["template"]["item_id"]), item_id)
        data = await profile_store_public._store_state(SimpleNamespace(app={}), self.session)
        item = next(item for item in data["items"] if item["item_id"] == item_id)
        self.assertTrue(item["owned"])
        self.assertTrue(item["equipped"])

        await profile_store_public._unequip_item(self.session, item_id)
        data = await profile_store_public._store_state(SimpleNamespace(app={}), self.session)
        item = next(item for item in data["items"] if item["item_id"] == item_id)
        self.assertTrue(item["owned"])
        self.assertFalse(item["equipped"])

    async def test_one_time_discord_link_token_cannot_be_replayed(self):
        token, expires_at = await profile_store_db.create_profile_store_session(99, 1234)
        exchange = await profile_store_public._exchange_link_token(SimpleNamespace(), token)
        self.assertIsNotNone(exchange)
        cookie_token, csrf_token, max_age = exchange
        self.assertTrue(cookie_token)
        self.assertTrue(csrf_token)
        self.assertGreater(max_age, 0)
        self.assertLessEqual(max_age, profile_store_db.DEFAULT_SESSION_TTL_SECONDS)

        self.assertIsNone(await profile_store_public._exchange_link_token(SimpleNamespace(), token))
        async with database.connect(aiosqlite.Row) as db:
            async with db.execute(
                "SELECT consumed_at FROM profile_store_sessions WHERE token_hash = ?",
                (profile_store_db.hash_session_token(token),),
            ) as cursor:
                source = await cursor.fetchone()
            async with db.execute(
                "SELECT guild_id, user_id, csrf_hash FROM profile_store_web_sessions WHERE session_hash = ?",
                (profile_store_db.hash_session_token(cookie_token),),
            ) as cursor:
                web_session = await cursor.fetchone()
        self.assertTrue(source["consumed_at"])
        self.assertEqual((web_session["guild_id"], web_session["user_id"]), (99, 1234))
        self.assertEqual(web_session["csrf_hash"], profile_store_db.hash_session_token(csrf_token))

    def test_asset_path_blocks_traversal_and_accepts_approved_png(self):
        approved = profile_store_public._resolve_asset_path(
            "assets/profile_templates/01_portrait_neon_pink.png"
        )
        self.assertIsNotNone(approved)
        self.assertTrue(approved.is_file())
        self.assertIsNone(profile_store_public._resolve_asset_path("../../web_server.py"))
        self.assertIsNone(profile_store_public._resolve_asset_path("/etc/passwd"))
        self.assertIsNone(profile_store_public._resolve_asset_path("assets/profile_templates/../profile_card_generator.py"))

    def test_preview_changes_are_temporary_and_do_not_mutate_equipped_configuration(self):
        original_template = {"item_id": 10, "item_type": "card_template", "name": "Default"}
        original_badges = [{"item_id": 20, "item_type": "badge"}]
        current = {"template": original_template, "badges": original_badges}
        selected_template = {
            "item_id": 11, "item_type": "card_template", "name": "Preview",
            "style": {"accent": "#43D9FF"}, "metadata": {"layout": "portrait"},
        }
        preview = profile_store_public._apply_preview_item(current, selected_template)
        self.assertEqual(preview["template"]["item_id"], 11)
        self.assertEqual(current["template"]["item_id"], 10)
        self.assertEqual(preview["preview_item_id"], 11)

        selected_badge = {"item_id": 21, "item_type": "badge"}
        badge_preview = profile_store_public._apply_preview_item(current, selected_badge)
        self.assertEqual([item["item_id"] for item in badge_preview["badges"]], [20, 21])
        self.assertEqual([item["item_id"] for item in current["badges"]], [20])

        color_preview = profile_store_public._apply_preview_item(
            {"color_style": {"accent": "#43D9FF"}}, 
            {"item_id": 33, "item_type": "card_color", "style": {"accent": "#8B72FF"}},
        )
        self.assertEqual(color_preview["color_style"]["accent"], "#8B72FF")

    def test_storefront_routes_and_brand_are_registered_without_lona_or_crescent_branding(self):
        original_registered = profile_store_public._registered
        try:
            profile_store_public._registered = False
            routes = web.RouteTableDef()
            profile_store_public.register_profile_store_public_routes(routes)
            app = web.Application()
            app.add_routes(routes)
            paths = {resource.canonical for resource in app.router.resources()}
            self.assertIn("/profile-store", paths)
            self.assertIn("/api/profile-store/state", paths)
            self.assertIn("/api/profile-store/purchase", paths)
            self.assertIn("/api/profile-store/equip", paths)
            self.assertIn("/api/profile-store/assets/{item_id}", paths)
            self.assertIn("/api/profile-store/preview/{item_id}", paths)

            root = Path(__file__).resolve().parents[1] / "dashboard"
            html = (root / "profile-store.html").read_text("utf-8")
            css = (root / "profile-store.css").read_text("utf-8")
            js = (root / "profile-store.js").read_text("utf-8")
            self.assertIn("AIGES", html)
            self.assertIn("--cyan: #f1c875", css)
            self.assertIn("--gold: #ffcf70", css)
            self.assertNotIn("#43d9ff", css.lower())
            self.assertIn('@media (max-width: 720px)', css)
            self.assertIn('@media (max-width: 560px)', css)
            self.assertIn('@media (max-width: 390px)', css)
            self.assertIn('name="viewport"', html)
            self.assertIn("بلورات AIGES", js)
            self.assertIn("updateLivePreview(item)", js)
            self.assertIn("previewTemplateArt", html + js)
            self.assertIn("/api/profile-store/preview/", js)
            self.assertIn("عرض البطاقة الفعلية", html)
            self.assertNotIn("Lona", html + css + js)
            self.assertNotIn("🌙", html + css + js)
        finally:
            profile_store_public._registered = original_registered

    def test_write_requests_require_matching_origin(self):
        good = SimpleNamespace(
            headers={"Origin": "https://prime-panel.discloud.app"},
            host="prime-panel.discloud.app",
            scheme="https",
        )
        bad = SimpleNamespace(
            headers={"Origin": "https://attacker.example"},
            host="prime-panel.discloud.app",
            scheme="https",
        )
        missing = SimpleNamespace(headers={}, host="prime-panel.discloud.app", scheme="https")
        self.assertTrue(profile_store_public._origin_matches(good))
        self.assertFalse(profile_store_public._origin_matches(bad))
        self.assertFalse(profile_store_public._origin_matches(missing))


    async def test_scheduled_sale_debits_effective_price_and_preserves_ledger(self):
        await self._seed_coin_wallet(100)
        item_id = await self._add_item(
            "scheduled-sale-purchase",
            item_type="card_color",
            price=80,
            currency="moon",
            name="Scheduled sale purchase",
            category="sale-tests",
            subcategory="",
        )
        now = datetime.now(timezone.utc)
        starts = (now - timedelta(minutes=2)).isoformat()
        ends = (now + timedelta(minutes=10)).isoformat()
        async with database.connect() as db:
            await db.execute(
                """
                UPDATE profile_store_items
                SET sale_price = 25, sale_starts_at = ?, sale_ends_at = ?
                WHERE item_id = ?
                """,
                (starts, ends, item_id),
            )
            await db.commit()

        receipt = await profile_store_public._purchase_item(self.session, item_id)
        self.assertEqual(receipt["price"], 25)
        self.assertEqual(receipt["base_price"], 80)
        self.assertTrue(receipt["is_on_sale"])
        self.assertEqual(receipt["balance"], 75)

        async with database.connect(aiosqlite.Row) as db:
            async with db.execute(
                "SELECT price_paid FROM user_profile_inventory WHERE guild_id = 99 AND user_id = 1234 AND item_id = ?",
                (item_id,),
            ) as cursor:
                inventory = await cursor.fetchone()
            async with db.execute(
                "SELECT delta, balance_after FROM profile_store_transactions WHERE guild_id = 99 AND user_id = 1234 AND item_id = ? AND transaction_type = 'purchase'",
                (item_id,),
            ) as cursor:
                transaction = await cursor.fetchone()
            async with db.execute(
                "SELECT balance FROM users WHERE guild_id = 99 AND user_id = 1234",
            ) as cursor:
                wallet = await cursor.fetchone()
        self.assertEqual(int(inventory["price_paid"]), 25)
        self.assertEqual(tuple(transaction), (-25, 75))
        self.assertEqual(int(wallet["balance"]), 75)

    async def test_scheduled_sale_admin_api_metrics_and_manual_product_order(self):
        original_registered = profile_store_admin._registered
        profile_store_admin._registered = False

        async def authorize(_request, *, write=False, management_tier=None):
            return {"_local_dev": True, "id": 777}, SimpleNamespace(id=99)

        routes = web.RouteTableDef()
        profile_store_admin.register_profile_store_admin_routes(routes, authorize)
        app = web.Application()
        app["bot"] = None
        app.add_routes(routes)
        client = TestClient(TestServer(app))
        try:
            await client.start_server()
            now = datetime.now(timezone.utc)
            starts = (now - timedelta(minutes=1)).isoformat()
            ends = (now + timedelta(minutes=15)).isoformat()
            created = await client.post(
                "/api/guild/99/profile-store/items",
                json={
                    "slug": "scheduled-sale-admin", "name": "Scheduled sale",
                    "description": "Limited offer", "item_type": "card_color",
                    "category": "sale-tests", "subcategory": "", "price": 40,
                    "currency": "moon", "sale_price": 5,
                    "sale_starts_at": starts, "sale_ends_at": ends,
                    "sort_order": 500, "is_active": True, "is_featured": False,
                },
            )
            self.assertEqual(created.status, 201, await created.text())
            sale_item = (await created.json())["item"]
            self.assertEqual(sale_item["sale_price"], 5)
            self.assertEqual(sale_item["effective_price"], 5)
            self.assertTrue(sale_item["is_on_sale"])

            await self._seed_coin_wallet(100)
            receipt = await profile_store_public._purchase_item(self.session, sale_item["item_id"])
            self.assertEqual(receipt["price"], 5)

            second = await client.post(
                "/api/guild/99/profile-store/items",
                json={
                    "slug": "scheduled-sale-order-second", "name": "Second",
                    "item_type": "card_color", "category": "sale-tests",
                    "subcategory": "", "price": 9, "currency": "moon",
                    "sort_order": 510, "is_active": True, "is_featured": False,
                },
            )
            self.assertEqual(second.status, 201, await second.text())

            before = await client.get("/api/guild/99/profile-store")
            self.assertEqual(before.status, 200, await before.text())
            catalog_before = await before.json()
            report = catalog_before["sales"]
            self.assertEqual(report["purchases"], 1)
            self.assertEqual(report["buyers"], 1)
            self.assertEqual(report["moon_revenue"], 5)
            product_sale = next(i for i in catalog_before["items"] if i["item_id"] == sale_item["item_id"])
            self.assertEqual(product_sale["purchase_count"], 1)
            self.assertEqual(product_sale["moon_revenue"], 5)

            ordered_ids = [int(i["item_id"]) for i in catalog_before["items"]]
            reversed_ids = list(reversed(ordered_ids))
            reordered = await client.put(
                "/api/guild/99/profile-store/items/reorder",
                json={"item_ids": reversed_ids},
            )
            self.assertEqual(reordered.status, 200, await reordered.text())
            after = await client.get("/api/guild/99/profile-store")
            catalog_after = await after.json()
            self.assertEqual(
                [int(i["item_id"]) for i in catalog_after["items"]],
                reversed_ids,
            )
        finally:
            await client.close()
            profile_store_admin._registered = original_registered

if __name__ == "__main__":
    unittest.main()
